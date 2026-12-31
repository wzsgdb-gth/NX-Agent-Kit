"""Connect to a matching authorized read-only bridge, or stage it for manual consent."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapt_local
import agent_local
import agent_store
import bridge_assist68
import bridge_cache
import bridge_doctor
import bridge_registrations
import bridge_slots
from resident import candidates


def _slot(route, base, sha256):
    valid = []
    for slot in bridge_slots.locations(base, route):
        if not os.path.lexists(slot):
            continue
        candidates._local(slot)
        try:
            digest = bridge_slots.read(slot, route)
            if sha256 is None or sha256 == digest:
                bridge_cache.inspect(route, slot, digest)
                valid.append((slot, digest))
        except ValueError:
            # An interrupted build may have left an unsealed slot.
            continue
    if len(valid) != 1:
        raise agent_local.Stop("check_unique_sealed_cache_or_supply_prior_pins_do_not_reload")
    return valid[0]


def _args(route, roots, base, digest):
    proc = route["process"]
    args = ["--started", proc["started"], "--pid", str(proc["pid"]), "--fingerprint", route["installation"]["fingerprint"],
            "--store", str(base), "--binding", route["binding"], "--sha256", digest]
    for root in roots:
        args.extend(["--root", str(root)])
    return args


def run(roots, *, pid=None, fingerprint=None, store=None, started=None, binding=None, sha256=None,
        on_verified=None):
    """One attempt. Supplying both pins makes this strictly verify-only."""
    if (binding is None) != (sha256 is None):
        raise agent_local.Stop("supply_both_binding_and_digest")
    opts = dict(pid=pid, fingerprint=fingerprint)
    route = bridge_assist68.run("readonly", roots, **opts)
    if route["status"] != "selected":
        return dict(route, connected=False, retry_allowed=False)
    if binding is not None and route["binding"] != binding:
        raise agent_local.Stop("rescan_changed_target")
    proc = route["process"]
    if started is not None and (pid is None or fingerprint is None or proc["started"] != started):
        raise agent_local.Stop("supply_current_session_pid_start_and_fingerprint")
    root = Path(route["installation"]["root"])
    profiles = bridge_registrations.snapshot(root, proc["pid"])
    if not profiles:
        if binding is not None:
            raise agent_local.Stop("check_missing_grant_do_not_reload")
        ready = bridge_assist68.run("readonly", roots, **opts, binding=route["binding"], store=store)
        if ready["status"] != "prepared":
            raise agent_local.Stop("inspect_changed_registration_do_not_reload")
        args = _args(route, roots, ready["original_store"], ready["artifact"]["dll_sha256"])
        return dict(ready, connected=False, verify_args=args,
                    next_action="confirm_idle_session_load_dll_manually_then_verify")
    if len(profiles) != 1:
        raise agent_local.Stop("inspect_existing_grants_do_not_reload")
    current, rows = adapt_local.resolve("readonly", roots, **opts)
    if current["binding"] != route["binding"]:
        raise agent_local.Stop("rescan_changed_target")
    base = agent_store.resolve(store, rows, create=False)
    slot, digest = _slot(route, base, sha256)
    check = bridge_doctor.diagnose("readonly", roots, slot, route["binding"], digest,
                                  heartbeat=True, expected_profiles=profiles, **opts)
    if (check["status"] != "readonly_verified" or check["build_verified"] is not True
            or check["heartbeat_attempted"] is not True):
        return dict(check, connected=False, retry_allowed=False)
    if on_verified is not None:
        on_verified(profiles[0])
    release = ["readonly", "--verify-and-release"]
    release.extend(_args(route, roots, base, digest))
    return dict(route, connected=True, status="readonly_verified", build_verified=True,
                heartbeat_attempted=True, dll_sha256=digest, original_store=str(base),
                release_args=release, next_action="review_request_separately")


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", dest="roots", type=Path, action="append", default=[])
    cli.add_argument("--pid", type=int)
    cli.add_argument("--fingerprint")
    cli.add_argument("--started")
    cli.add_argument("--store", type=Path)
    cli.add_argument("--binding")
    cli.add_argument("--sha256")
    try:
        result = run(**vars(cli.parse_args()))
    except bridge_doctor.ERRORS as exc:
        action = str(exc) if isinstance(exc, (agent_local.Stop, adapt_local.Stop)) else (
            "inspect_local_cache_and_session_do_not_reload")
        result = dict(agent_local.FLAGS, connected=False, status="rejected", next_action=action)
    print(json.dumps(result, allow_nan=False))
    return 0 if result["status"] in ("prepared", "readonly_verified") else 2


if __name__ == "__main__":
    sys.exit(main())
