"""Prepare a stamped read-only bridge in a local, installation-specific cache."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_check as bridge
from resident import build_key, candidates


def _key(row, compiler_key):
    fingerprint = row["fingerprint"]
    if type(fingerprint) is not str or not re.fullmatch("[0-9a-f]{64}", fingerprint):
        raise ValueError("invalid installation fingerprint")
    data = "nxak.readonly-ready/1:" + fingerprint + ":" + compiler_key
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def identity(row):
    """Bind the full installation fingerprint as well as the portable compiler key."""
    try:
        files = bridge.compiler.inputs(bridge.inputs(row), stamped=True)
        return _key(row, build_key.identity(files))
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        raise ValueError("check_readonly_inputs") from None


def _validate(row, folder, key):
    candidates._local(folder)
    marker = folder / "candidate.json"
    build_key._stamp(marker)
    data = bridge.read(marker)
    if (_key(row, data["build_key"]) != key
            or not re.fullmatch("ro-[a-f0-9]{8}-[a-z0-9_-]+", data["directory"])
            or not re.fullmatch("[a-f0-9]{32}", data["build_id"])):
        raise ValueError()
    sub = folder / data["directory"]
    candidates._local(sub)
    dll = sub / ("NxakReadOnly_" + data["build_id"] + ".dll")
    stamp = sub / "BuildStamp.cs"
    metadata = sub / "build.json"
    if set(folder.iterdir()) != {marker, sub} or set(sub.iterdir()) != {dll, stamp, metadata}:
        raise ValueError()
    stamps = [build_key._stamp(p) for p in (marker, stamp, metadata, dll)]
    source = ('internal static class NxakBuildStamp { internal const string Id = "'
              + data["build_id"] + '"; }').encode("ascii")
    if bridge.local.repair.read(stamp) != source:
        raise ValueError()
    expected = dict(measure=False, root=row["root"], version=row["version"],
                    inputs=data["original_inputs"], dll_sha256=data["dll_sha256"],
                    build_id=data["build_id"])
    if bridge.read(metadata) != expected or bridge.validate(row, folder) != (dll, data["build_id"]):
        raise ValueError()
    if stamps != [build_key._stamp(p) for p in (marker, stamp, metadata, dll)]:
        raise ValueError()
    return dll, data["dll_sha256"], data["build_id"], stamps


def prepare(row, store: Path, key: str, *, pid=None):
    """Compile once or verify an existing candidate. Never start NX or inspect grants."""
    try:
        if type(key) is not str or not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError()
        inventory = {k: v for k, v in row.items() if k != "executable"}
        root = Path(row["root"])
        candidates._local(root)
        store_id = candidates._local(store)[:2]
        folder = store / ("ro-" + key)
        if store.is_relative_to(root) or folder.is_relative_to(root):
            raise ValueError()
        bridge.local.assert_same(inventory)
        selected = bridge.inputs(row)
        files = bridge.compiler.inputs(selected, stamped=True)
        compiler_key = build_key.identity(files)
        if _key(row, compiler_key) != key:
            raise ValueError()
        process = bridge.target.select(selected, pid)
        created = not os.path.lexists(folder)
        if created:
            if candidates._local(store)[:2] != store_id:
                raise ValueError()
            bridge.local.output_folder(folder, root)
            folder_id = candidates._local(folder)[:2]
            built = bridge.compiler.build(selected, folder, stamped=True)
            dll = Path(built["dll"])
            bridge.local.assert_same(inventory)
            if (dll.parent.parent != folder or candidates._local(folder)[:2] != folder_id
                    or identity(row) != key or built["inputs"] != bridge.compiler.snapshot(files)):
                raise ValueError()
            bridge.local.write(folder / "candidate.json", dict(
                protocol=bridge.PROTOCOL, directory=dll.parent.name, build_id=built["build_id"],
                fingerprint=row["fingerprint"], dll_sha256=built["dll_sha256"],
                build_key=compiler_key, original_inputs=built["inputs"]))
        checked = _validate(row, folder, key)
        bridge.local.assert_same(inventory)
        if (candidates._local(store)[:2] != store_id or identity(row) != key
                or bridge.target.select(selected, pid) != process or _validate(row, folder, key) != checked):
            raise ValueError()
        dll, digest, build_id, _ = checked
        return dict(dll=str(dll), dll_sha256=digest, created=created, build_key=key,
                    build_id=build_id, automatic_load=False, heartbeat_checked=False,
                    write_authorized=False)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError):
        raise ValueError("check_readonly_inputs_store_or_process") from None
