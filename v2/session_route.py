"""Route one process snapshot to installed NX versions without starting a session."""
import re
import subprocess

from resident import target


def _digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def sessions(rows, *, with_executable=False):
    """Pair each validated process with its inventory row or None, ordered by PID."""
    try:
        if type(rows) is not list:
            raise ValueError()
        roots = {}
        fingerprints = set()
        for row in rows:
            if type(row) is not dict:
                raise ValueError()
            root = target._local(row["root"])
            fingerprint = row["fingerprint"]
            if (not root.is_dir() or root in roots or not _digest(fingerprint)
                    or fingerprint in fingerprints):
                raise ValueError()
            roots[root] = row
            fingerprints.add(fingerprint)

        # Query once globally. Validate even processes outside the requested installation.
        processes = target._processes()
        if type(processes) is not list:
            raise ValueError()
        by_pid = {}
        for proc in processes:
            if type(proc) is not dict or set(proc) != {"pid", "started", "path"}:
                raise ValueError()
            key, ticks = proc["pid"], proc["started"]
            if (not target._pid(key) or key in by_pid or type(ticks) is not str
                    or not re.fullmatch("[1-9][0-9]{0,18}", ticks)
                    or int(ticks) > 3155378975999999999):
                raise ValueError()
            exe = target._local(proc["path"])
            root = exe.parent.parent
            if not exe.is_file() or exe not in (root / "NXBIN/ugraf.exe", root / "UGII/ugraf.exe"):
                raise ValueError()
            row = roots.get(root)
            if row is not None and "executable" in row and target._local(row["executable"]) != exe:
                raise ValueError()
            if row is not None and with_executable:
                row = dict(row, executable=str(exe))
            by_pid[key] = row, {"pid": key, "started": ticks}
        return [by_pid[key] for key in sorted(by_pid)]
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        raise ValueError("cannot validate installed NX sessions") from None


def select(rows, pid=None, *, fingerprint=None, with_executable=False):
    """Require a unique session within all explicit constraints. Never guess a target."""
    if (type(rows) is not list or not rows or (pid is not None and not target._pid(pid))
            or (fingerprint is not None and not _digest(fingerprint))):
        raise ValueError("invalid NX session selection")
    # Without an installation pin unknown processes also count towards ambiguity.
    matches = [
        (row, process) for row, process in sessions(rows, with_executable=with_executable)
        if (pid is None or process["pid"] == pid)
        and (fingerprint is None or (row is not None and row["fingerprint"] == fingerprint))
    ]
    if len(matches) != 1 or matches[0][0] is None:
        raise ValueError("cannot identify an unambiguous installed NX session")
    return matches[0]
