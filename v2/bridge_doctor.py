"""Recheck a prepared foreground route. Only --heartbeat contacts an existing grant."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapt_local
import bridge_cache
import bridge_heartbeat
import bridge_registrations

ERRORS = (OSError, RuntimeError, KeyError, TypeError, ValueError, OverflowError,
          EOFError, subprocess.SubprocessError)
FLAGS = dict(protocol="nxak.bridge-doctor/1", execution_authorized=False, automatic_load=False,
             nx_started=False, license_checked=False, write_requested=False, release_requested=False)


def diagnose(channel, roots, store, binding, sha256, *, pid=None, fingerprint=None, heartbeat=False,
             expected_profiles=None):
    stage = "rescan_installation_and_session"
    attempted = False
    try:
        if channel not in ("readonly", "preview") or type(heartbeat) is not bool:
            raise ValueError()
        opts = dict(pid=pid, fingerprint=fingerprint)
        route, rows = adapt_local.resolve(channel, roots, **opts)
        if route["binding"] != binding:
            raise ValueError()
        root = Path(route["installation"]["root"])
        selected = route["process"]["pid"]
        stage = "check_cache_and_dll_digest"
        if any(store.is_relative_to(Path(row["root"])) for row in rows):
            raise ValueError()
        candidate = bridge_cache.inspect(route, store, sha256)
        stage = "inspect_registrations_do_not_reload"
        profiles = bridge_registrations.snapshot(root, selected)
        if len(profiles) > 1 or (expected_profiles is not None and profiles != expected_profiles):
            raise ValueError()
        verified = False
        if not profiles:
            status = "no_registration"
            action = ("inspect_missing_grant_do_not_reload" if heartbeat else
                      "confirm_idle_session_before_manual_load")
        elif not heartbeat:
            status, action = "registered", "check_existing_grant_do_not_reload"
        else:
            stage = "check_grant_channel_and_build_do_not_reload"
            key = candidate["build_id"] if channel == "readonly" else route["build_key"]
            if not key:
                raise ValueError()
            attempted = True
            observation = bridge_heartbeat.check(root, selected, profiles[0], channel, key)
            status = channel + "_verified"
            if observation["status"] != status or observation["build_verified"] is not True:
                raise ValueError()
            verified = True
            action = "review_request_separately"
        stage = "rescan_changed_state_do_not_reload"
        if (adapt_local.resolve(channel, roots, **opts) != (route, rows)
                or bridge_cache.inspect(route, store, sha256) != candidate
                or bridge_registrations.snapshot(root, selected) != profiles):
            raise ValueError()
        report = dict(FLAGS, status=status, channel=channel, process=route["process"],
                      binding=binding, dll_sha256=sha256, heartbeat_attempted=attempted,
                      build_verified=verified, next_action=action)
        if not profiles and not heartbeat:
            report["dll"] = candidate["dll"]
        return report
    except ERRORS:
        return dict(FLAGS, status="unverified", heartbeat_attempted=attempted,
                    build_verified=False, next_action=stage)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("channel", choices=("readonly", "preview"))
    cli.add_argument("--root", type=Path, action="append", default=[])
    cli.add_argument("--pid", type=int)
    cli.add_argument("--fingerprint")
    cli.add_argument("--binding", required=True)
    cli.add_argument("--store", required=True, type=Path)
    cli.add_argument("--sha256", required=True)
    cli.add_argument("--heartbeat", action="store_true")
    args = cli.parse_args()
    result = diagnose(args.channel, args.root, args.store, args.binding, args.sha256,
                      pid=args.pid, fingerprint=args.fingerprint, heartbeat=args.heartbeat)
    print(json.dumps(result, allow_nan=False))
    return 2 if result["status"] == "unverified" or (args.heartbeat and not result["build_verified"]) else 0


if __name__ == "__main__":
    sys.exit(main())
