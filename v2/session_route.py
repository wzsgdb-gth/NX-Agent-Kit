"""Route one process snapshot to an installed NX without starting a session."""
import re
import subprocess

from resident import target


def select(rows, pid=None):
    """Return the original inventory row and PID/start ticks, or refuse ambiguity."""
    try:
        if type(rows) is not list or not rows or (pid is not None and not target._pid(pid)):
            raise ValueError()
        roots = {}
        for row in rows:
            if type(row) is not dict:
                raise ValueError()
            root = target._local(row["root"])
            if not root.is_dir() or root in roots:
                raise ValueError()
            roots[root] = row

        # target.select queries per installation; use its primitives once globally.
        processes = target._processes()
        if type(processes) is not list or (pid is None and len(processes) != 1):
            raise ValueError()
        seen = set()
        choice = None
        for proc in processes:
            if type(proc) is not dict or set(proc) != {"pid", "started", "path"}:
                raise ValueError()
            key, ticks = proc["pid"], proc["started"]
            if (not target._pid(key) or key in seen or type(ticks) is not str
                    or not re.fullmatch("[1-9][0-9]{0,18}", ticks)
                    or int(ticks) > 3155378975999999999):
                raise ValueError()
            seen.add(key)
            exe = target._local(proc["path"])
            if not exe.is_file() or exe.name.lower() != "ugraf.exe":
                raise ValueError()
            if pid is not None and key != pid:
                continue
            root = exe.parent.parent
            if exe not in (root / "NXBIN/ugraf.exe", root / "UGII/ugraf.exe"):
                raise ValueError()
            row = roots[root]
            if "executable" in row and target._local(row["executable"]) != exe:
                raise ValueError()
            choice = row, {"pid": key, "started": ticks}
        if choice is None:
            raise ValueError()
        return choice
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        raise ValueError("cannot identify an unambiguous installed NX session") from None
