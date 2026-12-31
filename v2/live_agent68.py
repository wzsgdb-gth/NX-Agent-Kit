"""Optional local stdio MCP for one agent. No model writes or client configuration."""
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


def create(roots, store=None, *, pending=lambda: False):
    server = serve.StrictMenu("nxak_live68")
    sessions = SessionSwitch()
    lock = Lock()
    active = None
    verified_pins = {}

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
                result = bridge_connect68.run(roots, store=store, **pins, **verified_pins)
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

    return server


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", type=Path, action="append", default=[])
    cli.add_argument("--store", type=Path)
    args = cli.parse_args()
    create(args.root, args.store).run(transport="stdio")
