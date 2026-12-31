"""Inspect running NX targets without preparing, loading or authorizing a bridge."""
import subprocess

import model
import session_route

PROTOCOL = "nxak.bridge-route/1"


def inspect(roots, *, pid=None, fingerprint=None, binding=None):
    """Resolve a single local process. A binding pins its installation and creation time.

    Pass the same selectors on recheck. The binding is for drift detection only.
    Bridge preparation must still verify its own channel-specific build inputs.
    """
    report = dict(protocol=PROTOCOL, status="invalid", candidates=[],
                  automatic_load=False, execution_authorized=False, nx_started=False)
    if ((pid is not None and not session_route.target._pid(pid))
            or any(x is not None and not session_route._digest(x)
                   for x in (fingerprint, binding))):
        return report
    try:
        rows = model.dispatch.compat_inventory.scan(roots)
        pairs = session_route.sessions(rows, with_executable=True)
        report["candidates"] = [
            dict(proc, version=row["version"] if row else None,
                 fingerprint=row["fingerprint"] if row else None)
            for row, proc in pairs
        ]
        # Keep unrecognized sessions in the count unless explicitly narrowed.
        matches = [(row, proc) for row, proc in pairs
                   if (pid is None or proc["pid"] == pid)
                   and (fingerprint is None or (row and row["fingerprint"] == fingerprint))]
        if len(matches) != 1 or matches[0][0] is None:
            if binding is not None:
                status = "stale"
            elif not pairs:
                status = "offline"
            elif len(matches) > 1:
                status = "ambiguous"
            else:
                status = "unknown"
            return dict(report, status=status)
        row, proc = matches[0]
        current = model.digest(model.encode([PROTOCOL, row, proc]))
        if binding is not None and current != binding:
            return dict(report, status="stale")
        return dict(report, status="selected", installation=row, process=proc, binding=current)
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, subprocess.SubprocessError):
        return report
