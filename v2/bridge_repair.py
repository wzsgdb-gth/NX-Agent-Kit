"""Recover an interrupted bridge cache in a fresh slot. Never load or replace a DLL."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import adapt_local
import bridge_cache
import bridge_lock
import bridge_registrations
import bridge_slots
from resident import candidates

ERRORS = (OSError, ValueError, RuntimeError, TypeError, KeyError, OverflowError,
          subprocess.SubprocessError)
FLAGS = dict(protocol="nxak.bridge-repair/1", execution_authorized=False, automatic_load=False,
             nx_started=False, heartbeat_attempted=False, retry_allowed=False)


class Stop(ValueError):
    pass


def _digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value)


def _find(route, store, sha256):
    if sha256 is not None:
        try:
            return store, bridge_cache.inspect(route, store, sha256)
        except ValueError:
            pass
    free = None
    for path in bridge_slots.locations(store, route):
        if not os.path.lexists(path):
            if free is None:
                free = path
            continue
        # Never enter a redirected slot, even to try reading a marker.
        candidates._local(path)
        try:
            digest = bridge_slots.read(path, route)
            return path, bridge_cache.inspect(route, path, digest)
        except (OSError, ValueError):
            continue
    if free is None:
        raise Stop("review_full_cache")
    return free, None


def repair(channel, roots, store, binding, sha256=None, *, pid=None, fingerprint=None):
    stage = "rescan_target"
    try:
        if (channel not in ("readonly", "preview") or not _digest(binding)
                or (sha256 is not None and not _digest(sha256))):
            raise Stop("check_channel_binding_and_digest")
        opts = dict(pid=pid, fingerprint=fingerprint)
        route, rows = adapt_local.resolve(channel, roots, **opts)
        if binding != route["binding"]:
            raise Stop("rescan_target")
        root = Path(route["installation"]["root"])
        selected = route["process"]["pid"]
        stage = "check_cache_location"
        store_id = candidates._local(store)[:2]
        if (store == store.parent or store.is_relative_to(HERE.parent)
                or re.fullmatch(r"(ro|pv)-[0-9a-f]{16}-[1-8]", store.name.lower())
                or os.path.lexists(store / bridge_slots.MARKER)
                or any(store.is_relative_to(Path(r["root"])) for r in rows)):
            raise Stop(stage)

        def clear():
            if bridge_registrations.snapshot(root, selected):
                raise Stop("inspect_existing_grant_do_not_reload")

        stage = "inspect_existing_grant_do_not_reload"
        clear()
        stage = "check_cache_or_concurrent_repair"
        with bridge_lock.exclusive(store):
            if candidates._local(store)[:2] != store_id:
                raise Stop(stage)
            path, found = _find(route, store, sha256)
            created = found is None
            if created:
                clear()
                stage = "check_build_and_preserve_partial_cache"
                path.mkdir(mode=0o700)
                identity = candidates._local(path)[:2]
                prepared = adapt_local.run(channel, roots, binding=binding, store=path, **opts)
                built = prepared["artifact"]
                if (prepared["status"] != "prepared" or built["created"] is not True
                        or built["build_key"] != route["build_key"]):
                    raise Stop(stage)
                found = bridge_cache.inspect(route, path, built["dll_sha256"])
                if found["dll"] != built["dll"]:
                    raise Stop(stage)
            else:
                identity = candidates._local(path)[:2]
            stage = "recheck_target_and_cache"
            if (adapt_local.resolve(channel, roots, **opts) != (route, rows)
                    or candidates._local(store)[:2] != store_id
                    or candidates._local(path)[:2] != identity):
                raise Stop(stage)
            clear()
            digest = found["dll_sha256"]
            if bridge_cache.inspect(route, path, digest) != found:
                raise Stop(stage)
            if created:
                bridge_slots.seal(path, route, digest)
            if path != store and bridge_slots.read(path, route) != digest:
                raise Stop(stage)
            return dict(FLAGS, status="prepared", binding=binding, channel=channel,
                        process=route["process"], store=str(path), original_store=str(store),
                        artifact=dict(found, build_key=route["build_key"], created=created),
                        next_action="diagnose_before_loading")
    except Stop:
        raise
    except ERRORS:
        raise Stop(stage) from None


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("channel", choices=("readonly", "preview"))
    cli.add_argument("--root", type=Path, action="append", default=[])
    cli.add_argument("--pid", type=int)
    cli.add_argument("--fingerprint")
    cli.add_argument("--binding", required=True)
    cli.add_argument("--store", type=Path, required=True)
    cli.add_argument("--sha256", help="previously recorded original DLL digest, if available")
    args = cli.parse_args()
    try:
        result = repair(args.channel, args.root, args.store, args.binding, args.sha256,
                        pid=args.pid, fingerprint=args.fingerprint)
    except Stop as exc:
        result = dict(FLAGS, status="rejected", next_action=str(exc))
    print(json.dumps(result, allow_nan=False))
    return 0 if result["status"] == "prepared" else 2


if __name__ == "__main__":
    sys.exit(main())
