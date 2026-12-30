"""Offline side-by-side V2 source candidates. No service starts or profile edits."""
import argparse
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import zipfile

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import package_v2 as pack

MARKER = ".nxak-v2-versions"
SIGNATURE = b"NXAK V2 candidate store 1\n"


def _id(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("expected a full lowercase package SHA-256")
    return value


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _json(path):
    raw = pack.regular(path, 2 * 1024 * 1024)
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    if type(data) is not dict:
        raise ValueError("expected JSON object")
    return data


def _directory(path):
    if not path.is_dir() or path.resolve(strict=True) != path or path.is_junction():
        raise ValueError("missing or redirected candidate directory")


def _store(path, create=False):
    root = Path(path)
    if (not root.is_absolute() or root.anchor.startswith("\\\\") or root == root.parent
            or ".." in root.parts or root.resolve() != root):
        raise ValueError("expected a dedicated absolute local directory")
    if create:
        root.mkdir(parents=True, exist_ok=True)
    _directory(root)
    if create and not any(root.iterdir()):
        (root / "versions").mkdir()
        (root / "approved").mkdir()
        with (root / MARKER).open("xb") as stream:
            stream.write(SIGNATURE)
    if pack.regular(root / MARKER, 128) != SIGNATURE:
        raise ValueError("unrecognized store")
    for name in ("versions", "approved"):
        _directory(root / name)
    return root


@contextmanager
def _mutation(root):
    lock = root / ".operation"
    lock.mkdir()  # exclusive even on Windows
    try:
        yield
    finally:
        lock.rmdir()


def _pointer(root):
    path = root / "selection.json"
    if not os.path.lexists(path):
        return {"current": None, "previous": None}
    data = _json(path)
    if set(data) != {"current", "previous"}:
        raise ValueError("invalid selection")
    _id(data["current"])
    if data["previous"] is not None:
        _id(data["previous"])
    if data["current"] == data["previous"]:
        raise ValueError("duplicate selection")
    return data


def _check_tree(folder, key):
    """Compare against the exact artifact admitted by the original installer."""
    _directory(folder)
    data = pack.regular(folder / ".package.zip", pack.ARCHIVE_LIMIT)
    if pack.digest(data) != _id(key):
        raise ValueError("original package changed")
    # Later releases may change their allowlist. Never substitute today's list
    # for a previously accepted package. No archive name is used to open a path.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        expected = set(archive.namelist())
        if (pack.MANIFEST not in expected or ".package.zip" in expected
                or len(expected) != len(archive.infolist())):
            raise ValueError("invalid stored package")
        directories = {parent.as_posix() for name in expected
                       for parent in Path(name).parents if parent != Path(".")}
        pending = [folder]
        total = 0
        while pending:
            for item in pending.pop().iterdir():
                name = item.relative_to(folder).as_posix()
                if name == ".package.zip":
                    continue
                if name in directories:
                    _directory(item)
                    pending.append(item)
                elif name in expected:
                    raw = pack.regular(item, pack.FILE_LIMIT)
                    total += len(raw)
                    if (total > pack.ARCHIVE_LIMIT or archive.getinfo(name).file_size != len(raw)
                            or archive.read(name) != raw):
                        raise ValueError("installed files changed")
                    expected.remove(name)
                else:
                    raise ValueError("unexpected installation entry")
        if expected:
            raise ValueError("missing installation entry")


def _approved(root, key):
    _check_tree(root / "versions" / _id(key), key)
    expected = (key + "\n").encode("ascii")
    if pack.regular(root / "approved" / key, 128) != expected:
        raise ValueError("no matching offline approval")


def _switch(root, current, previous):
    data = {"current": current, "previous": previous}
    with NamedTemporaryFile(dir=root, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(json.dumps(data).encode("ascii"))
        stream.flush()
        os.fsync(stream.fileno())
    try:
        tmp.replace(root / "selection.json")
    finally:
        tmp.unlink(missing_ok=True)
    return data


def install(store, path):
    return _install(store, path, pack.FILES)


def _install(store, path, files, *, expected=None):
    path = Path(path).absolute()
    info = pack._verify(path, files)
    data = pack.regular(path, pack.ARCHIVE_LIMIT)
    if (expected is not None and data != expected) or pack._inspect_zip(data, files) != info:
        raise ValueError("package changed since verification")
    key = info["sha256"]
    root = _store(store, create=True)
    with _mutation(root):
        state = _pointer(root)
        dest = root / "versions" / key
        if os.path.lexists(dest):
            raise FileExistsError("version already installed")
        with TemporaryDirectory(dir=dest.parent) as staging:
            stage = Path(staging)
            with (stage / ".package.zip").open("xb") as stream:
                stream.write(data)
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for name in (*files, pack.MANIFEST):
                    target = stage / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as stream:
                        stream.write(archive.read(name))
            _check_tree(stage, key)
            stage.rename(dest)
        return dict(state, package_sha256=key)


def activate(store, key, report):
    key = _id(key)
    evidence = _json(Path(report).absolute())
    if (type(evidence.get("schema")) is not int or evidence["schema"] != 1
            or evidence.get("package_sha256") != key
            or evidence.get("offline_passed") is not True):
        raise ValueError("expected passing evidence for this package")
    root = _store(store)
    with _mutation(root):
        old = _pointer(root)
        if old["current"] == key:
            _approved(root, key)
            return old
        if old["current"]:
            _approved(root, old["current"])
        _check_tree(root / "versions" / key, key)
        approval = root / "approved" / key
        if not os.path.lexists(approval):
            with approval.open("xb") as stream:
                stream.write((key + "\n").encode("ascii"))
        _approved(root, key)
        return _switch(root, key, old["current"])


def rollback(store):
    root = _store(store)
    with _mutation(root):
        old = _pointer(root)
        target = old["previous"]
        if target is None:
            raise ValueError("no previous approved version")
        _approved(root, target)
        # A damaged current tree must never block recovery to a good version.
        return _switch(root, target, None)


def status(store):
    root = _store(store)
    state = _pointer(root)
    for key in state.values():
        if key is not None:
            _approved(root, key)
    return state


def active_root(store):
    """Resolve the current approved, unmodified V2 source directory."""
    root = _store(store)
    key = _pointer(root)["current"]
    if key is None:
        raise ValueError("no active version")
    _approved(root, key)
    path = root / "versions" / key / "v2"
    _directory(path)
    return path


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--store", required=True, type=Path)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("install").add_argument("zip", type=Path)
    select = sub.add_parser("activate")
    select.add_argument("sha256")
    select.add_argument("--report", type=Path, required=True)
    sub.add_parser("status")
    sub.add_parser("rollback")
    args = cli.parse_args()
    try:
        if args.action == "install":
            result = install(args.store, args.zip)
        elif args.action == "activate":
            result = activate(args.store, args.sha256, args.report)
        elif args.action == "rollback":
            result = rollback(args.store)
        else:
            result = status(args.store)
    except (ValueError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
        cli.exit(2, "Candidate operation refused. Check version, store and evidence (%s).\n"
                 % type(exc).__name__)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
