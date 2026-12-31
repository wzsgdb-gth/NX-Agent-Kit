"""Local session selection and read-only bridge, with optional isolated background jobs."""
import argparse
from pathlib import Path
import sys
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pydantic import StrictInt, StrictStr
import bridge_connect68
import bridge_doctor
import serve
from session_switch68 import SessionSwitch


def create(roots, store=None, *, pending=lambda: False, models=False, loader=False):
    server = serve.StrictMenu("nxak_live68")
    sessions = SessionSwitch()
    lock = Lock()
    active = None
    verified_pins = {}
    grants = []
    routing = None
    if models:
        import model_route68
        routing = model_route68.register(server, roots, sessions, lock, lambda: active, pending)

    @server.tool()
    def nxak_live_select(pid: StrictInt | None = None,
                         fingerprint: StrictStr | None = None) -> dict[str, object]:
        """Select the sole running NX or one explicit PID. No loading. Keep the returned epoch."""
        nonlocal active
        with lock:
            active = None
            report = sessions.refresh(roots, pid=pid, fingerprint=fingerprint, pending=pending())
            if report["transition"] != "unchanged":
                verified_pins.clear()
                grants.clear()
            if routing is not None:
                routing.select(report)
            if report["status"] == "selected":
                active = (report, dict(pid=pid, fingerprint=fingerprint))
            return report

    @server.tool()
    def nxak_live_connect(epoch: StrictStr) -> dict[str, object]:
        """Check one selected read-only bridge. If absent, prepare a local DLL for manual approval.
        After manual approval call once with the same epoch. Never auto-load or authorize."""
        nonlocal active
        with lock:
            if active is None or active[0]["epoch"] != epoch:
                raise ValueError("select_current_session")
            report, opts = active
            active = None
            try:
                sessions.refresh(roots, **opts, pending=pending())
                pins = sessions.pin(report)
                grants.clear()
                callback = {"on_verified": grants.append} if loader else {}
                result = bridge_connect68.run(roots, store=store, **pins, **verified_pins, **callback)
                if loader and result["status"] == "prepared":
                    import loader68
                    result = loader68.attach(roots, result)
                sessions.refresh(roots, **opts, pending=pending())
                if not sessions.current(report) or result.get("process") != report["process"]:
                    raise ValueError("changed_target_or_unverified")
                if result["status"] in ("prepared", "readonly_verified"):
                    digest = (result["artifact"]["dll_sha256"] if result["status"] == "prepared"
                              else result["dll_sha256"])
                    verified_pins.update(binding=result["binding"], sha256=digest)
                    active = (report, opts)
                return dict(result, epoch=epoch)
            except bridge_doctor.ERRORS:
                return dict(status="unverified", connected=False, retry_allowed=False,
                            next_action="inspect_grant_cache_and_reselect")

    if loader:
        @server.tool()
        def nxak_live_release(epoch: StrictStr) -> dict[str, object]:
            """Verify twice and end exactly the current confirmed read-only grant. Never retry."""
            nonlocal active
            with lock:
                if active is None or active[0]["epoch"] != epoch or len(grants) != 1:
                    raise ValueError("no_matching_verified_grant")
                report, opts = active
                active = None
                profile = grants.pop()
                try:
                    sessions.refresh(roots, **opts, pending=pending())
                    result = bridge_connect68.agent_local.run(
                        "readonly", roots, **sessions.pin(report), store=store,
                        verify_release=True, expected_readonly_profile=profile, **verified_pins)
                    verified_pins.clear()
                    return result
                except bridge_doctor.ERRORS:
                    return dict(status="unverified", retry_allowed=False,
                                next_action="inspect_release_outcome_do_not_replay")

    return server


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", type=Path, action="append", default=[])
    cli.add_argument("--store", type=Path)
    cli.add_argument("--models", action="store_true")
    cli.add_argument("--loader", action="store_true")
    cli.add_argument("--jobs-home", type=Path)
    args = cli.parse_args()
    if args.jobs_home:
        import background
        background.select_home(args.jobs_home)
    create(args.root, args.store, models=args.models, loader=args.loader).run(transport="stdio")
