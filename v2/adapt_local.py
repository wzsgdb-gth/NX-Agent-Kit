"""Bind a local NX channel, then prepare its bridge or background request."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model
import background_route
import session_route
import readonly_ready
import preview_ready
from resident import candidates

FLAGS = dict(protocol="nxak.local-route/1", execution_authorized=False, automatic_load=False,
             nx_started=False, license_checked=False, retry_allowed=False)
CHANNELS = ("readonly", "preview", "background")


class Stop(ValueError):
    pass


def resolve(channel, roots, *, pid=None, fingerprint=None):
    if channel not in CHANNELS or (channel == "background" and pid is not None):
        raise Stop("check_channel_options")
    if fingerprint is not None and not re.fullmatch("[0-9a-f]{64}", fingerprint):
        raise Stop("check_fingerprint")
    rows = model.dispatch.compat_inventory.scan(roots)
    if channel == "background":
        try:
            row = background_route.select(rows, fingerprint)
        except ValueError as exc:
            raise Stop("check_runner_or_specify_fingerprint") from exc
        process = key = None
    else:
        try:
            row, process = session_route.select(rows, pid, fingerprint=fingerprint, with_executable=True)
        except ValueError as exc:
            raise Stop("check_running_nx_or_specify_pid") from exc
        if fingerprint is not None and row["fingerprint"] != fingerprint:
            raise Stop("check_fingerprint")
        key = (readonly_ready if channel == "readonly" else preview_ready.preview_build).identity(row)
        if not re.fullmatch("[0-9a-f]{64}", key):
            raise Stop("check_build_inputs")
    target = dict(channel=channel, installation=row, process=process, build_key=key)
    digest = model.digest(model.encode([FLAGS["protocol"], target]))
    return dict(FLAGS, **target, binding=digest, status="selected"), rows


def run(channel, roots, *, pid=None, fingerprint=None, binding=None, store=None,
        source=None, output=None):
    scan = binding is None
    if scan:
        if any(x is not None for x in (store, source, output)):
            raise Stop("scan_before_prepare")
    elif channel == "background":
        if store is not None or source is None or output is None:
            raise Stop("supply_plan_and_new_output")
    elif store is None or source is not None or output is not None:
        raise Stop("supply_bridge_store")
    opts = dict(pid=pid, fingerprint=fingerprint)
    report, rows = resolve(channel, roots, **opts)
    if not scan and binding != report["binding"]:
        raise Stop("rescan_changed_target")
    row = report["installation"]
    root = Path(row["root"])
    if not scan:
        dest = output if channel == "background" else store
        if not dest.is_absolute() or any(dest.is_relative_to(Path(r["root"])) for r in rows):
            raise Stop("choose_directory_outside_nx")
        if channel == "background":
            path = Path(os.path.abspath(source))
            if model._regular(path).st_size > 16384:
                raise Stop("check_plan")
            raw = model.dispatch.plan.read_source(path)
            artifact = model.submit(raw, "create", root, output=output)
            if artifact["status"] != "prepared" or artifact["execution_authorized"] is not False:
                raise Stop("inspect_plan_output_and_prior_claims")
        else:
            candidates._local(store)
            key = report["build_key"]
            if channel == "readonly":
                artifact = readonly_ready.prepare(row.copy(), store, key, pid=report["process"]["pid"])
            else:
                artifact = preview_ready.run("prepare", root, store, key, executable=row["executable"])
            if artifact["build_key"] != key:
                raise Stop("rescan_changed_target")
    if resolve(channel, roots, **opts) != (report, rows):
        raise Stop("rescan_changed_target")
    if scan:
        return report
    return dict(report, status="prepared", artifact=artifact)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("channel", choices=CHANNELS)
    cli.add_argument("--root", type=Path, action="append", default=[])
    cli.add_argument("--pid", type=int)
    cli.add_argument("--fingerprint")
    cli.add_argument("--binding", help="prepare only for the target returned by a previous scan")
    cli.add_argument("--store", type=Path)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    try:
        result = run(args.channel, args.root, pid=args.pid, fingerprint=args.fingerprint,
                     binding=args.binding, store=args.store, source=args.source, output=args.output)
    except (ValueError, TypeError, OSError, RuntimeError, KeyError, OverflowError,
            subprocess.SubprocessError) as exc:
        result = dict(FLAGS, status="rejected", next_action=str(exc) if isinstance(exc, Stop)
                      else "check_inventory_inputs_and_cache")
    print(json.dumps(result, allow_nan=False))
    return 2 if result["status"] == "rejected" else 0


if __name__ == "__main__":
    sys.exit(main())
