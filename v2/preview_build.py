"""Compile the fixed 07.9 rollback-only bridge. Never load the DLL or start NX."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).absolute().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools/preview2")]
import bridge_probe
from resident import build_key


DLL = "NxakPreview079.dll"
_FLAGS = (
    "/define:NXAK_PREVIEW,NXAK_SHAFT_PREVIEW", "/nologo", "/noconfig",
    "/resource:preview.key,nxak.preview.key,private", "/platform:x64", "/target:library", "/reference:System.dll",
    "/reference:System.Core.dll", "/reference:System.Windows.Forms.dll",
)
_SOURCES = ("resident/Bridge.cs", "p9/Writer.cs", "p9/NxModel.cs", "p9/Plugin.cs")


def _executable(root, row):
    nxbin = root / "NXBIN/ugraf.exe"
    ugii = root / "UGII/ugraf.exe"
    if "executable" in row:
        if type(row["executable"]) is not str:
            raise ValueError("invalid NX executable")
        exe = Path(row["executable"])
    else:
        # Static discovery has no live process. Preserve the NXBIN default.
        exe = nxbin if os.path.lexists(nxbin) else ugii
    if not exe.is_absolute() or exe not in (nxbin, ugii) or not exe.is_file():
        raise ValueError("expected NXBIN or UGII ugraf.exe")
    return exe


def _recipe(row):
    root = Path(row["root"])
    fingerprint = row["fingerprint"]
    if type(fingerprint) is not str or not re.fullmatch("[a-f0-9]{64}", fingerprint):
        raise ValueError("invalid installation fingerprint")
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = _executable(root, row)
    flags = _FLAGS
    if exe == root / "UGII/ugraf.exe":
        flags = (_FLAGS[0] + ",NXAK_UGII", *_FLAGS[1:])
    refs = bridge_probe.managed(root, executable=exe, require_uf=True)
    refs.append(refs[0].with_name("NXOpen.UF.dll"))
    sources = tuple(HERE / name for name in _SOURCES)
    # Keep package paths relative. Only machine-specific inputs bind absolute locations.
    machine = (exe, compiler, *refs)
    implementation = (HERE / "preview_build.py", Path(bridge_probe.__file__), Path(build_key.__file__))
    paths = (*machine, *sources, *implementation)
    before = [build_key._stamp(path) for path in paths]
    labels = [os.path.normcase(str(p)) for p in machine] + list(_SOURCES) + [p.name for p in implementation]
    rows = [(name, build_key._digest(path, stamp)) for name, path, stamp in zip(labels, paths, before)]
    if before != [build_key._stamp(path) for path in paths]:
        raise ValueError("build inputs changed")
    payload = ["nxak.preview079/1", fingerprint, DLL, flags, rows]
    key = hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
    return key, compiler, flags, refs, sources


def identity(row):
    """Use the caller's current compat_inventory.scan row. No discovery or subprocess."""
    return _recipe(row)[0]


def _empty(folder, root):
    if (not folder.is_absolute() or folder.drive.startswith("\\\\") or ".." in folder.parts
            or ":" in str(folder)[len(folder.drive):] or folder.is_relative_to(root)
            or folder.resolve(strict=True) != folder):
        raise ValueError("expected local output outside NX")
    info = folder.lstat()
    if (not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or any(folder.iterdir())):
        raise ValueError("expected empty build directory")
    return info.st_dev, info.st_ino


def build(row, folder):
    """Build once in a private staging folder and publish without overwriting."""
    folder = Path(folder)
    root = Path(row["root"])
    target = _empty(folder, root)
    key, compiler, flags, refs, sources = _recipe(row)
    with tempfile.TemporaryDirectory(dir=folder, prefix="compile-") as tmp:
        (Path(tmp) / "preview.key").write_bytes(key.encode("ascii"))
        output = Path(tmp) / DLL
        args = [str(compiler), *flags, "/out:" + str(output),
                *("/reference:" + str(ref) for ref in refs), *map(str, sources)]
        result = subprocess.run(
            args, cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode or not output.is_file():
            raise ValueError("preview compilation failed")
        stamp = build_key._stamp(output)
        data = output.read_bytes()
        if len(data) != stamp[2] or build_key._stamp(output) != stamp:
            raise ValueError("unstable compiler output")
    if identity(row) != key or _empty(folder, root) != target:
        raise ValueError("build inputs or destination changed")
    dll = folder / DLL
    with dll.open("xb") as stream:
        stream.write(data)
    if build_key._digest(dll, build_key._stamp(dll)) != hashlib.sha256(data).hexdigest():
        raise ValueError("preview publication failed")
    return dll
