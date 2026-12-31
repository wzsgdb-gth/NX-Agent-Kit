"""Prepare a local NX channel or explicitly verify and end a pinned foreground grant. Never load a bridge, approve a request or start NX."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapt_local
import agent_background
import agent_store
import bridge_cache
import bridge_doctor
import bridge_registrations
import bridge_repair
import bridge_slots
import preview_release
from resident import candidates, lifecycle

FLAGS = dict(protocol="nxak.agent-local/1", automatic_load=False, execution_authorized=False,
             nx_started=False, license_checked=False, retry_allowed=False)


class Stop(ValueError):
    pass


def _inventory(roots):
    rows = adapt_local.model.dispatch.compat_inventory.scan(roots)
    sessions = []
    unknown = []
    for row, process in adapt_local.session_route.sessions(rows, with_executable=True):
        if row is None:
            unknown.append(process)
            continue
        options = ["--fingerprint", row["fingerprint"], "--pid", str(process["pid"]),
                   "--started", process["started"]]
        for root in roots:
            options.extend(["--root", str(root)])
        sessions.append(dict(installation=row, process=process, args=options))
    return dict(installations=rows, sessions=sessions, unmatched_processes=unknown)


def sessions(roots):
    """Return stable identities only. No registration, bridge build or NX connection."""
    result = _inventory(roots)
    if _inventory(roots) != result:
        raise Stop("rescan_changed_target")
    result["unmatched_processes"] = len(result["unmatched_processes"])
    count = len(result["sessions"])
    action = ("select_session" if count > 1 else "review_session" if count
              else "check_running_nx_and_roots")
    return dict(FLAGS, **result, status="enumerated", next_action=action)


def _locate(route, base, sha256):
    """Find an existing pinned artifact only. Never build during a heartbeat."""
    for path in bridge_slots.locations(base, route):
        if not os.path.lexists(path):
            continue
        candidates._local(path)
        try:
            if bridge_slots.read(path, route) != sha256:
                continue
            bridge_cache.inspect(route, path, sha256)
        except ValueError:
            continue
        return path
    # Also support previously prepared 07.17-style direct cache layouts.
    bridge_cache.inspect(route, base, sha256)
    return base


def _grant(binding, sha256, profile):
    # Each grant receives a new random profile, even on the same NX process.
    return hashlib.sha256(f"preview/1:{binding}:{sha256}:{profile}".encode("ascii")).hexdigest()


def _end_preview(route, rows, roots, opts, path, sha256, profile, sequence):
    pid = route["process"]["pid"]
    root = Path(route["installation"]["root"])
    candidate = bridge_cache.inspect(route, path, sha256)
    if (any(path.is_relative_to(Path(row["root"])) for row in rows)
            or adapt_local.resolve("preview", roots, **opts) != (route, rows)):
        raise Stop("rescan_changed_target")
    try:
        # The normal heartbeat requires remaining capacity. Release also works
        # after the final attempt, using its own two pinned status reads.
        result = preview_release.check(root, pid, profile, route["build_key"], sequence)
        remaining = result["remaining"]
        expected = dict(sequence=sequence, remaining=remaining, bodies=0, consistent_reads=2,
                        endpoint_removed=True, new_request_rejected=True)
        if (type(remaining) is not int or not 0 <= remaining <= 150 or result != expected
                or any(type(result[k]) is not type(v) for k, v in expected.items())
                or adapt_local.resolve("preview", roots, **opts) != (route, rows)
                or bridge_cache.inspect(route, path, sha256) != candidate
                or bridge_registrations.snapshot(root, pid) != ()):
            raise ValueError()
        return dict(FLAGS, status="preview_released", channel="preview", binding=route["binding"],
                    build_verified=True, heartbeat_attempted=True, dll_sha256=sha256,
                    observation=expected, next_action="none")
    except bridge_doctor.ERRORS:
        raise Stop("inspect_release_outcome_do_not_replay") from None


def _release(route, rows, roots, opts, path, sha256, profile):
    """No retry after entering lifecycle, even if the final scan fails."""
    pid = route["process"]["pid"]
    root = Path(route["installation"]["root"])
    candidate = bridge_cache.inspect(route, path, sha256)
    build = candidate["build_id"]
    if type(build) is not str or not re.fullmatch("[0-9a-f]{32}", build):
        raise Stop("check_readonly_build_do_not_reload")
    try:
        result = lifecycle.check(root, pid, "release", build_id=build, expected_profile=profile)
        if (result["ok"] is not True or result["action"] != "release"
                or result["pid_matched"] is not True or result["consistent_reads"] != 2
                or result["endpoint_removed"] is not True or result["new_request_rejected"] is not True
                or adapt_local.resolve("readonly", roots, **opts) != (route, rows)
                or bridge_cache.inspect(route, path, sha256) != candidate
                or bridge_registrations.snapshot(root, pid) != ()):
            raise ValueError()
        summary = {k: result[k] for k in ("work_part", "units", "body_count", "feature_count",
                                          "consistent_reads", "endpoint_removed", "new_request_rejected")}
        return dict(FLAGS, status="readonly_released", channel="readonly", binding=route["binding"],
                    build_verified=True, heartbeat_attempted=True, dll_sha256=sha256,
                    observation=summary, next_action="none")
    except bridge_doctor.ERRORS:
        raise Stop("inspect_release_outcome_do_not_replay") from None


def run(channel, roots, *, store=None, pid=None, fingerprint=None, source=None, output=None,
        heartbeat=False, binding=None, sha256=None, started=None, verify_release=False,
        grant_binding=None, expected_sequence=None, expected_readonly_profile=None):
    if channel not in adapt_local.CHANNELS or type(heartbeat) is not bool:
        raise Stop("check_channel")
    if type(verify_release) is not bool or (verify_release and (channel == "background" or heartbeat)):
        raise Stop("check_release_mode")
    if verify_release and channel == "preview":
        if (type(grant_binding) is not str or not re.fullmatch("[a-f0-9]{64}", grant_binding)
                or type(expected_sequence) is not int or not 0 <= expected_sequence <= 255):
            raise Stop("supply_preview_grant_and_sequence")
    elif grant_binding is not None or expected_sequence is not None:
        raise Stop("pins_require_preview_release")
    check = heartbeat or verify_release
    if started is not None and (channel == "background" or pid is None or fingerprint is None
                                or type(started) is not str or not re.fullmatch("[1-9][0-9]{0,18}", started)):
        raise Stop("supply_session_pid_start_and_fingerprint")
    opts = dict(pid=pid, fingerprint=fingerprint)
    if channel == "background":
        if (source is None or output is None or heartbeat or any(
                arg is not None for arg in (binding, sha256, store, pid))):
            raise Stop("supply_only_plan_output_and_installation")
        try:
            job = agent_background.prepare(roots, source, output, fingerprint=fingerprint)
        except adapt_local.Stop:
            raise
        except ValueError:
            raise Stop("check_background_plan_installation_and_output") from None
        return dict(job, **FLAGS, next_action="review_background_plan_before_approval")
    if source is not None or output is not None:
        raise Stop("foreground_does_not_accept_jobs")
    if check:
        if not all(type(v) is str and re.fullmatch("[0-9a-f]{64}", v) for v in (binding, sha256)):
            raise Stop("supply_prior_binding_and_dll_digest")
    elif binding is not None or sha256 is not None:
        raise Stop("pins_require_heartbeat")

    route, rows = adapt_local.resolve(channel, roots, **opts)
    if started is not None and route["process"] != dict(pid=pid, started=started):
        raise Stop("rescan_changed_target")
    if check and binding != route["binding"]:
        raise Stop("rescan_changed_target")
    root = Path(route["installation"]["root"])
    selected = route["process"]["pid"]
    profiles = bridge_registrations.snapshot(root, selected)
    if expected_readonly_profile is not None and (
            channel != "readonly" or not verify_release or profiles != (expected_readonly_profile,)):
        raise Stop("inspect_changed_grant_do_not_release")
    if len(profiles) > 1:
        raise Stop("inspect_existing_grants_do_not_reload")
    common = dict(route, **FLAGS)
    if check:
        if not profiles:
            raise Stop("check_missing_grant_do_not_reload")
        if grant_binding is not None and grant_binding != _grant(binding, sha256, profiles[0]):
            raise Stop("inspect_changed_grant_do_not_release")
        base = agent_store.resolve(store, rows, create=False)
        path = _locate(route, base, sha256)
        if verify_release and channel == "preview":
            return _end_preview(route, rows, roots, opts, path, sha256, profiles[0], expected_sequence)
        report = bridge_doctor.diagnose(channel, roots, path, binding, sha256, **opts,
                                        heartbeat=True, expected_profiles=profiles)
        if report["status"] != channel + "_verified" or report["build_verified"] is not True:
            raise Stop("check_grant_and_build_do_not_reload")
        if verify_release:
            return _release(route, rows, roots, opts, path, sha256, profiles[0])
        if channel == "preview":
            common["grant_binding"] = _grant(binding, sha256, profiles[0])
        return dict(common, status=report["status"], build_verified=True, heartbeat_attempted=True,
                    dll_sha256=sha256, next_action="review_request_separately")
    if profiles:
        if (adapt_local.resolve(channel, roots, **opts) != (route, rows)
                or bridge_registrations.snapshot(root, selected) != profiles):
            raise Stop("rescan_changed_target")
        return dict(common, status="registered", heartbeat_attempted=False, build_verified=False,
                    next_action="check_existing_grant_do_not_reload")

    base = agent_store.resolve(store, rows, create=True)
    ready = bridge_repair.repair(channel, roots, base, route["binding"], **opts)
    path = Path(ready["store"])
    artifact = ready["artifact"]
    report = bridge_doctor.diagnose(channel, roots, path, route["binding"], artifact["dll_sha256"],
                                    **opts, expected_profiles=())
    if (report["status"] != "no_registration" or report.get("dll") != artifact["dll"]
            or report["heartbeat_attempted"] is not False):
        raise Stop("recheck_cache_and_grant_do_not_reload")
    return dict(common, status="prepared", heartbeat_attempted=False, build_verified=False,
                store=str(path), original_store=str(base), artifact=artifact,
                next_action="confirm_idle_session_before_manual_load")


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(dest="channel", required=True)
    listing = commands.add_parser("sessions", allow_abbrev=False)
    listing.add_argument("--root", type=Path, action="append", default=[])
    for name in adapt_local.CHANNELS:
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--root", type=Path, action="append", default=[])
        sub.add_argument("--fingerprint")
        if name == "background":
            sub.add_argument("--source", type=Path, required=True)
            sub.add_argument("--output", type=Path, required=True)
        else:
            sub.add_argument("--store", type=Path)
            sub.add_argument("--pid", type=int)
            sub.add_argument("--started", help="UTC start ticks from sessions, with PID and fingerprint")
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--heartbeat", action="store_true")
            mode.add_argument("--verify-and-release", dest="verify_release", action="store_true",
                              help="verify this pinned grant, read twice and end it")
            if name == "preview":
                sub.add_argument("--grant-binding", help="grant_binding from the original preview heartbeat")
                sub.add_argument("--expected-sequence", type=int, help="next sequence after confirmed rollback")
            sub.add_argument("--binding")
            sub.add_argument("--sha256")
    args = vars(cli.parse_args())
    args["roots"] = args.pop("root")
    try:
        result = sessions(args["roots"]) if args["channel"] == "sessions" else run(**args)
    except bridge_doctor.ERRORS as exc:
        action = (str(exc) if isinstance(exc, (Stop, adapt_local.Stop, bridge_repair.Stop))
                  else "check_installation_plan_or_local_cache")
        result = dict(FLAGS, status="rejected", next_action=action)
    print(json.dumps(result, allow_nan=False))
    return 2 if result["status"] == "rejected" else 0


if __name__ == "__main__":
    sys.exit(main())
