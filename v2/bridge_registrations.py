"""Strict offline resident registrations. Never open a socket or return credentials."""
import json
from pathlib import Path
import re
import stat

from resident import session


def _directory(path):
    if (not isinstance(path, Path) or not path.is_absolute() or str(path).startswith(("//", "\\"))
            or ":" in str(path)[len(path.drive):] or path.resolve(strict=True) != path
            or not path.is_dir()):
        raise ValueError()


def _entries(folder):
    # Unlike discover(), do not suppress directory access errors or malformed names.
    found = {}
    for file in folder.iterdir():
        if not file.name.lower().startswith("live-res"):
            continue
        match = re.fullmatch(r"live-(res[a-f0-9]{24})\.json", file.name)
        if not match or len(found) >= 32 or match[1] in found:
            raise ValueError()
        info = file.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 1024
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError()
        found[match[1]] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return found


def _registration(profile):
    # Validate even foreign registrations with the protocol's normal endpoint
    # parser before excluding them by installation and process identity.
    raw = session.read(session.channel.state_path(profile), 1024)
    data = json.loads(raw.decode("utf8"), object_pairs_hook=session.unique_object)
    installation = data["installation_id"]
    if (type(installation) is not str or not re.fullmatch("[a-f0-9]{16}", installation)
            or type(data["protocol"]) is not int or data["protocol"] != 2
            or type(data["pid"]) is not int or not 0 < data["pid"] <= 2147483647
            or session.endpoint(profile, installation) != data):
        raise ValueError()
    return installation, data["pid"]


def snapshot(root: Path, pid: int) -> tuple[str, ...]:
    """List matching protocol-2 profiles only when every resident entry is classifiable."""
    try:
        _directory(root)
        if type(pid) is not int or not 0 < pid <= 2147483647:
            raise ValueError()
        selected = session.installation(root), pid
        folder = session.channel.state_path("default").parent
        _directory(folder.parent)
        try:
            folder.lstat()
        except FileNotFoundError:
            return ()
        _directory(folder)
        before = _entries(folder)
        matches = tuple(sorted(profile for profile in before if _registration(profile) == selected))
        _directory(folder)
        if before != _entries(folder):
            raise ValueError()
        return matches
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, OverflowError):
        raise ValueError("unverified_resident_registrations") from None
