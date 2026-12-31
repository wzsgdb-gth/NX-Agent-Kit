"""Read-only discovery of approved historical sources. Never import a candidate."""
from pathlib import Path
import zipfile
import zlib

import core_versions as versions


def candidates(store: Path) -> list[tuple[str, Path]]:
    """Use the same parent directory as core_bundle.py --store."""
    return full_candidates(store / "nxak-core")


def full_candidates(store: Path) -> list[tuple[str, Path]]:
    """Use core_versions.py --store directly, independently of the selection."""
    try:
        root = versions._store(store)
        keys = sorted(item.name for item in (root / "approved").iterdir())
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        raise ValueError("invalid history store") from exc

    result = []
    for key in keys:
        try:
            # Compares the entire tree to the original zip, not today's file list.
            versions._approved(root, key)
        except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error):
            continue
        result.append((key, root / "versions" / key))
        if len(result) == 64:
            break
    return result
