"""Offline eligibility check for small community adapter snapshots.

This is a publication policy, not a sandbox or proof of safety. The caller
must supply ordinary file blobs and separately enforce any execution boundary.
"""

import ast
import hashlib
import re
import warnings


POLICY = "nxak-community-pure-v1"
LICENSES = {"LICENSE", "LICENSE.txt", "LICENSE.md"}
_COMPONENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,79}")
_DEVICE = re.compile(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:[.].*)?")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_PRIVATE = re.compile(
    r"(?i)"
    r"-----BEGIN [A-Z ]{0,32}PRIVATE KEY-----"
    r"|(?:gh[pousr]_|github_pat_|sk-|AKIA)[0-9a-z_-]{12,}"
    r"|(?:password|passwd|secret|api[_-]?key|token|authorization|cookie|license_server)"
    r"""['"]?\s*[:=]"""
    r"|bearer\s+[a-z0-9._-]+|https?://[^/\s]{1,255}@"
    r"|[a-z]:[\\/](?!/)|/(?:home|Users)/|\\\\[a-z0-9._-]+\\"
    r"|[a-z0-9_.+-]{1,64}@[a-z0-9.-]{1,128}\.[a-z]{2,}"
)
# No imports, decorators, object access, calls, assignment into caller data,
# loops or comprehensions. Accept literal configuration and simple transforms.
_ALLOWED = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.If,
    ast.Assign, ast.Expr, ast.Constant, ast.Dict, ast.Tuple, ast.List, ast.Name,
    ast.Store, ast.Load, ast.Subscript, ast.Slice, ast.IfExp, ast.Compare,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn,
    ast.Is, ast.IsNot, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not,
    ast.UAdd, ast.USub, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
    ast.FloorDiv, ast.Mod,
)


def _check_text(text):
    if _CONTROL.search(text) or _PRIVATE.search(text):
        raise ValueError("possible private information or hidden characters")


def _check_python(text):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            tree = ast.parse(text, filename="<adapter>")
            # Validate e.g. return outside a function, without calling the code.
            compile(tree, "<adapter>", "exec", dont_inherit=True, optimize=0)
    except (SyntaxError, ValueError, RecursionError, OverflowError, Warning):
        raise ValueError("invalid Python in adapter snapshot") from None
    for index, node in enumerate(ast.walk(tree)):
        if index >= 8192 or not isinstance(node, _ALLOWED):
            raise ValueError("use simple calculations and data only")
        if isinstance(node, ast.FunctionDef) and (node.decorator_list or node.returns):
            raise ValueError("decorators and return annotations require manual review")
        if isinstance(node, ast.arg) and node.annotation:
            raise ValueError("annotations require manual review")
        if isinstance(node, ast.Assign) and any(not isinstance(t, ast.Name) for t in node.targets):
            raise ValueError("only simple variable assignments are accepted")
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                _check_text(node.value)
            elif type(node.value) not in (type(None), float, int, bool):
                raise ValueError("unsupported literal")
        if isinstance(node, (ast.Name, ast.FunctionDef, ast.arg)):
            name = node.id if isinstance(node, ast.Name) else (
                node.name if isinstance(node, ast.FunctionDef) else node.arg
            )
            if name.startswith("__"):
                raise ValueError("special names require manual review")
    return any(isinstance(n, (ast.Assign, ast.FunctionDef)) for n in tree.body)


def _check_paths(files):
    entries = {}
    for path in files:
        if type(path) is not str or len(path) > 180:
            raise ValueError("unsupported snapshot path")
        parts = path.split("/")
        if len(parts) > 8 or not (path in LICENSES or path.endswith((".py", ".md"))):
            raise ValueError("only Python, Markdown and license files are accepted")
        for index, part in enumerate(parts):
            if (not _COMPONENT.fullmatch(part) or part.endswith(".")
                    or _DEVICE.fullmatch(part) or _PRIVATE.search(part)):
                raise ValueError("unsupported snapshot path component")
            prefix = "/".join(parts[:index + 1])
            entry = (prefix, index == len(parts) - 1)
            if entries.setdefault(prefix.lower(), entry) != entry:
                raise ValueError("ambiguous snapshot path")


def review(files: dict[str, bytes]) -> dict:
    """Check exact bytes and bind the digest to ordered paths and file contents."""
    if type(files) is not dict or not 1 <= len(files) <= 64:
        raise ValueError("expected 1 to 64 files")
    files = files.copy()
    if (any(type(blob) is not bytes or len(blob) > 131072 for blob in files.values())
            or sum(map(len, files.values())) > 1048576):
        raise ValueError("expected bytes up to 128 KiB per file and 1 MiB total")
    _check_paths(files)
    digest = hashlib.sha256()
    license_found = has_adapter = False
    python_files = 0
    for name, blob in sorted(files.items()):
        try:
            text = blob.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("expected UTF-8 text") from None
        _check_text(text)
        if name in LICENSES and text.strip():
            license_found = True
        if name.endswith(".py"):
            has_adapter |= _check_python(text)
            python_files += 1
        for value in (name.encode("ascii"), blob):
            digest.update(len(value).to_bytes(8, "big"))
            digest.update(value)
    if not license_found or not has_adapter:
        raise ValueError("a nonempty root license and adapter data or functions are required")
    return dict(sha256=digest.hexdigest(), policy=POLICY, file_count=len(files),
                python_files=python_files, execution_verified=False)
