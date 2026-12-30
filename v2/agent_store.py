"""Choose a local bridge cache outside package, installations and repair slots."""
import os
from pathlib import Path
import re

from bridge_slots import MARKER
from resident import candidates

PACKAGE = Path(__file__).resolve().parents[1]


def _check(path):
    candidates._local(path)
    if path.resolve(strict=True) != path:
        raise ValueError()
    for folder in (path, *path.parents):
        try:
            (folder / MARKER).lstat()
        except FileNotFoundError:
            continue
        raise ValueError()


def resolve(store: Path | None, rows: list, *, create: bool) -> Path:
    """Validate a cache location. Read-only checks require an existing directory."""
    try:
        if store is None:
            store = Path(os.environ["LOCALAPPDATA"]) / "NXAK-Local"
        if (not isinstance(store, Path) or not store.is_absolute() or store == store.parent
                or type(create) is not bool or type(rows) is not list or not rows
                or store.is_relative_to(PACKAGE)
                or ":" in str(store)[len(store.drive):] or ".." in store.parts
                or any(re.fullmatch(r"(ro|pv)-[0-9a-f]{16}-[1-8]", part.lower())
                       for part in store.parts)
                or (os.name == "nt" and (store.is_reserved() or store.name.endswith((" ", "."))))):
            raise ValueError()
        for row in rows:
            root = Path(row["root"])
            if not root.is_absolute() or store.is_relative_to(root):
                raise ValueError()
        _check(store.parent)
        if create:
            try:
                store.mkdir(mode=0o700)
            except FileExistsError:
                pass
        _check(store)
        return store
    except (KeyError, ValueError, TypeError, OSError, RuntimeError):
        raise ValueError("check_cache_location") from None
