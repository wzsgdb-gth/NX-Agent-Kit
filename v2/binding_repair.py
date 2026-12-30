"""Offline, opt-in conversion of simple NXOpen Python wrappers. Never import user code."""

import argparse
import ast
import hashlib
import inspect
import json
import keyword
import os
import re
import stat
import tempfile
from pathlib import Path

METHODS = (
    "Features.CreateBlockFeatureBuilder",
    "Features.CreateExtrudeBuilder",
    "Features.CreateMoveFaceBuilder",
    "Features.CreateDatumPlaneBuilder",
    "Sketches.CreateNewSketchInPlaceBuilder",
    "SetUserAttribute",
    "GetUserAttributes",
)
KINDS = ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD")
LIMIT = 32768


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(root):
    if not root or not any(
        (Path(root) / entry).is_file()
        for entry in ("NXBIN/ugraf.exe", "UGII/ugraf.exe")
    ):
        raise ValueError("select an NX installation")
    return digest(os.path.normcase(str(Path(root).resolve())).encode())[:16]


def directory():
    root = Path.home()
    for name in (".nxak-v2", "binding-repairs"):
        root = root / name
        root.mkdir(mode=0o700, exist_ok=True)
        if not root.is_dir() or root.resolve() != root.absolute():
            raise ValueError("unsafe local directory")
    return root


def read(path):
    path = Path(path)
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or path.resolve() != path.absolute()
    ):
        raise ValueError("expected a regular local file")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if not raw or len(raw) > LIMIT:
        raise ValueError("file size outside limits")
    return raw


def valid_name(name):
    return (
        isinstance(name, str)
        and bool(re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,63}", name))
        and not keyword.iskeyword(name)
    )


def capture(method):
    """Call explicitly from a trusted, foreground NX Journal. No NX methods are invoked on the work part."""
    import NXOpen

    if method not in METHODS:
        raise ValueError("unsupported method")
    bound = NXOpen.Session.GetSession().Parts.Work
    if bound is None:
        raise ValueError("open a test part first")
    for field in method.split("."):
        bound = getattr(bound, field)
    if not callable(bound):
        raise TypeError("missing Python callable")
    params = list(inspect.signature(bound, follow_wrapped=False).parameters.values())
    evidence = {
        "source": "NXOpen.Python.inspect.signature.v1",
        "installation_id": identity(os.environ.get("UGII_BASE_DIR")),
        "method": method,
        "parameters": [[p.name, p.kind.name] for p in params],
    }
    signature(evidence, os.environ["UGII_BASE_DIR"])
    raw = json.dumps(evidence, sort_keys=True).encode()
    out = directory() / (digest(raw) + ".json")
    if not out.exists():
        with out.open("xb") as f:
            f.write(raw)
    if read(out) != raw:
        raise ValueError("unexpected evidence content")
    return str(out)


def signature(evidence, root):
    if (
        not isinstance(evidence, dict)
        or set(evidence) != {"source", "installation_id", "method", "parameters"}
        or evidence["source"] != "NXOpen.Python.inspect.signature.v1"
        or evidence["installation_id"] != identity(root)
        or evidence["method"] not in METHODS
    ):
        raise ValueError("expected same-installation Python signature evidence")
    rows = evidence["parameters"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 12:
        raise ValueError("need 1..12 explicit parameters")
    params = []
    for row in rows:
        if (
            not isinstance(row, list)
            or len(row) != 2
            or not valid_name(row[0])
            or row[1] not in KINDS
            or row[0] in ("self", "cls")
        ):
            raise ValueError("ambiguous parameter")
        params.append(inspect.Parameter(row[0], getattr(inspect.Parameter, row[1])))
    if len({p.name.casefold() for p in params}) != len(params):
        raise ValueError("ambiguous spelling")
    return inspect.Signature(params)


def wrapper(source, method):
    tree = ast.parse(source, feature_version=(3, 7))
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("expected a single wrapper")
    func = tree.body[0]
    args = func.args
    if (
        not valid_name(func.name)
        or func.decorator_list
        or func.returns
        or args.defaults
        or args.kwonlyargs
        or args.vararg
        or args.kwarg
        or args.posonlyargs
        or len(func.body) != 1
        or not isinstance(func.body[0], ast.Return)
        or not isinstance(func.body[0].value, ast.Call)
    ):
        raise ValueError("expected a plain function with one return call")
    names = [a.arg for a in args.args]
    if (
        not names
        or names[0] != "part"
        or len(set(names)) != len(names)
        or any(a.annotation or not valid_name(a.arg) for a in args.args)
    ):
        raise ValueError("expected simple arguments starting with part")
    call = func.body[0].value
    expected = ast.parse("part." + method, mode="eval").body
    if ast.dump(call.func) != ast.dump(expected):
        raise ValueError("target does not match captured member")
    values = call.args + [k.value for k in call.keywords]
    if any(not isinstance(v, ast.Name) or v.id not in names[1:] for v in values):
        raise ValueError("only forward local arguments")
    return tree, call


def rewrite(raw, evidence, root):
    sig = signature(evidence, root)
    tree, call = wrapper(raw.decode("utf-8-sig"), evidence["method"])
    args = [v.id for v in call.args]
    keys = [kw.arg for kw in call.keywords]
    if (
        not keys
        or len(args) + len(keys) != len(sig.parameters)
        or len(set(keys)) != len(keys)
    ):
        raise ValueError("expected all arguments with at least one explicit keyword")
    expected = list(sig.parameters)[len(args) :]
    if any(
        not valid_name(k) or k.casefold() != p.casefold()
        for k, p in zip(keys, expected)
    ):
        raise ValueError("keyword name or order is ambiguous")
    try:
        sig.bind(*args, **{kw.arg: kw.value.id for kw in call.keywords})
    except TypeError:
        pass
    else:
        raise ValueError("current call already binds")
    call.args.extend(k.value for k in call.keywords)
    call.keywords = []
    candidate = (ast.unparse(tree) + "\n").encode()
    checked, revised = wrapper(candidate.decode(), evidence["method"])
    if ast.dump(tree) != ast.dump(checked):
        raise ValueError("generated syntax mismatch")
    sig.bind(*(v.id for v in revised.args))
    compile(checked, "<offline candidate>", "exec")
    return candidate


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate evidence keys")
    return data


def _store(store):
    if store is None:
        return directory()
    folder = Path(store)
    if not folder.is_absolute() or not folder.is_dir() or folder.resolve() != folder:
        raise ValueError("select an existing local revision directory")
    return folder


def prepare(source, proof, root, save_id=None, *, store=None):
    raw = read(source)
    evidence = json.loads(read(proof).decode("utf-8-sig"), object_pairs_hook=unique)
    candidate = rewrite(raw, evidence, root)
    token = digest(
        raw + b"\0" + candidate + b"\0" + json.dumps(evidence, sort_keys=True).encode()
    )
    result = {
        "id": token,
        "method": evidence["method"],
        "signature_checked": True,
        "nx_executed": False,
        "saved": False,
        "candidate": candidate.decode(),
    }
    if save_id is not None:
        if token != save_id:
            raise ValueError("preview changed")
        folder = _store(store) / token
        folder.mkdir(mode=0o700)
        for name, data in (
            ("original.bin", raw),
            ("evidence.json", json.dumps(evidence, sort_keys=True).encode()),
            ("candidate.py", candidate),
        ):
            with (folder / name).open("xb") as f:
                f.write(data)
            if read(folder / name) != data:
                raise ValueError("readback failed")
        result["saved"] = True
    return result


def rollback(token, *, store=None):
    if not re.fullmatch("[a-f0-9]{64}", token):
        raise ValueError("bad revision")
    folder = _store(store) / token
    original = read(folder / "original.bin")
    candidate = folder / "candidate.py"
    current = read(candidate)
    if (
        digest(original + b"\0" + current + b"\0" + read(folder / "evidence.json"))
        != token
    ):
        raise ValueError("candidate or backup changed")
    fd, name = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(original)
            f.flush()
            os.fsync(f.fileno())
        if read(candidate) != current:
            raise ValueError("concurrent edit")
        os.replace(name, candidate)
    finally:
        Path(name).unlink(missing_ok=True)
    if read(candidate) != original:
        raise ValueError("restore failed")
    return {"restored_local_copy": True}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("rollback").add_argument("id")
    for name in ("preview", "save"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("proof", type=Path)
        cmd.add_argument("--root", required=True, type=Path)
        if name == "save":
            cmd.add_argument("--id", required=True)
    args = cli.parse_args()
    try:
        result = (
            rollback(args.id)
            if args.command == "rollback"
            else prepare(args.source, args.proof, args.root, getattr(args, "id", None))
        )
    except (OSError, RuntimeError, SyntaxError, ValueError, TypeError, OverflowError):
        cli.exit(2, "check Python evidence, wrapper, installation and local revision\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
