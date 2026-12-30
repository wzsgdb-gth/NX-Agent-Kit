"""Inspect a prepared DLL for an already resolved local route, without preparing it."""
from pathlib import Path
import re

import preview_ready
import readonly_ready
from resident import build_key, candidates


def inspect(route: dict, store: Path, sha256: str) -> dict:
    """The caller supplies a fresh adapt_local.resolve report and pinned DLL digest."""
    try:
        if type(route) is not dict or route["status"] != "selected":
            raise ValueError()
        row, key, channel = route["installation"], route["build_key"], route["channel"]
        if (channel not in ("readonly", "preview") or type(row) is not dict
                or any(type(s) is not str or not re.fullmatch("[0-9a-f]{64}", s)
                       for s in (key, sha256))):
            raise ValueError()
        root = Path(row["root"])
        candidates._local(root)
        store_stamp = candidates._local(store)
        folder = store / (("ro-" if channel == "readonly" else "") + key)
        if store.is_relative_to(root) or folder.is_relative_to(root):
            raise ValueError()
        folder_stamp = candidates._local(folder)
        if channel == "readonly":
            dll, digest, build_id, _ = readonly_ready._validate(row, folder, key)
        else:
            if preview_ready.preview_build.identity(row) != key:
                raise ValueError()
            dll = folder / preview_ready.DLL
            marker = folder / "preview.json"
            before = (build_key._stamp(marker), build_key._stamp(dll))
            digest = preview_ready.validate(row, key, folder)["dll_sha256"]
            if before != (build_key._stamp(marker), build_key._stamp(dll)):
                raise ValueError()
            build_id = None
        if (digest != sha256 or candidates._local(folder) != folder_stamp
                or candidates._local(store) != store_stamp):
            raise ValueError()
        return dict(dll=str(dll), dll_sha256=digest, build_id=build_id)
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, OverflowError):
        raise ValueError("check_bridge_cache_and_digest") from None
