"""Select a background installation from a fresh scan without probing or launching NX."""
from pathlib import Path, PureWindowsPath
import re

_FIELDS = {"root", "version", "runner_present", "fingerprint"}


def _digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def _path(value):
    if type(value) is not str or not value.isprintable() or value.startswith(("//", "\\\\")):
        raise ValueError("invalid_installation_path")
    # Preserve Windows case and separator equivalence even in portable offline tests.
    path = PureWindowsPath(value) if re.match(r"^[A-Za-z]:", value) else Path(value)
    if (not path.is_absolute() or not path.name or ":" in value[len(path.drive):]
            or any(part == ".." or part.endswith((" ", ".")) for part in path.parts[1:])):
        raise ValueError("invalid_installation_path")
    return path


def select(rows, fingerprint=None):
    """Validate the entire inventory before accepting a unique runner or an exact pin."""
    if type(rows) is not list or (fingerprint is not None and not _digest(fingerprint)):
        raise ValueError("invalid_background_selection")
    roots, identities = set(), set()
    matches = []
    for row in rows:
        if type(row) is not dict or set(row) != _FIELDS:
            raise ValueError("invalid_inventory_row")
        root = _path(row["root"])
        version, key = row["version"], row["fingerprint"]
        if (type(version) is not str or not version.strip() or not version.isprintable()
                or type(row["runner_present"]) is not bool or not _digest(key)):
            raise ValueError("invalid_inventory_row")
        if root in roots or key in identities:
            raise ValueError("duplicate_installation")
        roots.add(root)
        identities.add(key)
        if row["runner_present"] and (fingerprint is None or key == fingerprint):
            matches.append(row)
    if len(matches) != 1:
        raise ValueError("select_one_background_installation")
    return matches[0].copy()
