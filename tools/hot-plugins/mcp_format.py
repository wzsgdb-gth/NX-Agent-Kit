"""Inspect an MCP candidate without executing it. Syntax checks do not establish trust."""
import ast
import hashlib
import json
import keyword
import os
from pathlib import Path
import re
import stat
import sys

META_LIMIT = 4096
BODY_LIMIT = 65536
FIELDS = {"name", "version", "source", "holder", "license", "changes", "tool", "capabilities", "dependencies"}


def tools(meta):
    """Return the complete operator-reviewed tool set, primary first."""
    extra = meta.get("additional_tools", [])
    if type(extra) is not list or len(extra) > 15:
        raise ValueError("invalid additional tools")
    names = (meta["tool"], *extra)
    if (any(type(name) is not str or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name)
            for name in names) or len(set(names)) != len(names)):
        raise ValueError("invalid tool names")
    return names


_PREFIX = b"!nxak.mcp.modules/1\n"


def _modules(meta):
    if "local_modules" not in meta:
        return ()
    names = meta["local_modules"]
    if type(names) is not list or not 1 <= len(names) <= 8:
        raise ValueError()
    for name in names:
        if (type(name) is not str or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", name)
                or name in sys.stdlib_module_names or keyword.iskeyword(name)
                or name in ("server", "sitecustomize", "usercustomize", "con", "prn", "aux", "nul")
                or re.fullmatch(r"(com|lpt)[1-9]", name)):
            raise ValueError()
    if len(set(names)) != len(names):
        raise ValueError()
    return tuple(names)


def _pack(sources):
    return _PREFIX + json.dumps(sources, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")).encode("utf8")


def sources(body):
    """Recover the reviewed flat source tree. Never trust paths in serialized data."""
    if not body.startswith(_PREFIX):
        return {"server.py": body}
    data = json.loads(body[len(_PREFIX):].decode("utf8"), object_pairs_hook=_unique)
    if (type(data) is not dict or "server.py" not in data or _pack(data) != body
            or any(not key.endswith(".py") or type(value) is not str for key, value in data.items())):
        raise ValueError()
    _modules({"local_modules": [name[:-3] for name in data if name != "server.py"]})
    return {name: text.encode("utf8") for name, text in data.items()}


def _validate_source(filename, content, allowed):
    text = content.decode("utf-8-sig")
    if not text.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text):
        raise ValueError()
    # Require UTF-8 source files. Inspect direct imports only.
    # Dynamic behavior still requires operator review before approval.
    for line in text.split("\n", 2)[:2]:
        cookie = re.match(r"^[ \t]*#.*?coding[:=][ \t]*([-\w.]+)", line)
        if cookie and cookie[1].lower() not in ("utf-8", "utf8", "utf_8"):
            raise ValueError()
    tree = ast.parse(text, filename)
    if not tree.body:
        raise ValueError()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise ValueError()
            names = [node.module]
        else:
            continue
        if any(name not in allowed and name.partition(".")[0] not in sys.stdlib_module_names for name in names):
            raise ValueError()
    compile(tree, filename, "exec", dont_inherit=True)


def fingerprint(meta: dict, body: bytes) -> str:
    """Bind canonical metadata and the exact Python bytes to a single revision."""
    try:
        if type(meta) is not dict or set(meta) - {"additional_tools", "local_modules"} != FIELDS:
            raise ValueError()
        for key in FIELDS - {"capabilities", "dependencies"}:
            text = meta[key]
            if type(text) is not str or not text.strip() or len(text) > 256 or not text.isprintable():
                raise ValueError()
        tools(meta)
        if (not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", meta["name"])
                or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", meta["version"])
                or type(meta["capabilities"]) is not list or meta["capabilities"] != ["stdio_tool"]
                or type(meta["dependencies"]) is not list or meta["dependencies"]):
            raise ValueError()
        if type(body) is not bytes or not 0 < len(body) <= BODY_LIMIT:
            raise ValueError()
        modules = _modules(meta)
        files = sources(body)
        if set(files) != {"server.py", *(name + ".py" for name in modules)}:
            raise ValueError()
        allowed = sys.stdlib_module_names.union(modules)
        for filename, content in files.items():
            _validate_source(filename, content, allowed)
        encoded = json.dumps(meta, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")
        if len(encoded) > META_LIMIT:
            raise ValueError()
        return hashlib.sha256(b"nxak.mcp/1\0" + encoded + b"\0" + body).hexdigest()
    except Exception:
        raise ValueError("invalid MCP content") from None


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError()
    return data


def _entry(path, directory):
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError()
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError()
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _snapshot(folder):
    if (not folder.is_absolute() or ".." in folder.parts or str(folder).startswith(("//", "\\\\"))
            or ":" in str(folder)[len(folder.drive):]):
        raise ValueError()
    if os.name == "nt":
        import ctypes
        # A mapped network drive can have an ordinary drive letter.
        if ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) not in (2, 3, 5, 6):
            raise ValueError()
    for parent in reversed(folder.parents):
        _entry(parent, True)
    directory = _entry(folder, True)
    if folder.resolve(strict=True) != folder:
        raise ValueError()
    files = {}
    for path in folder.iterdir():
        if len(files) >= 10 or (path.name != "plugin.json" and
                                not re.fullmatch(r"[a-z][a-z0-9_]{0,47}\.py", path.name)):
            raise ValueError()
        files[path.name] = _entry(path, False)
    if not {"plugin.json", "server.py"}.issubset(files):
        raise ValueError()
    return directory, files


def _read(path, expected, limit):
    if not 0 < expected[2] <= limit:
        raise ValueError()
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if (info.st_dev, info.st_ino) != expected[:2] or info.st_nlink != 1:
            raise ValueError()
        data = stream.read(limit + 1)
    if len(data) != expected[2]:
        raise ValueError()
    return data


def read_candidate(folder: Path) -> tuple[dict, bytes, str]:
    """Inspect all files without importing code or following directory links."""
    try:
        folder = Path(folder)
        before = _snapshot(folder)
        files = before[1]
        raw = _read(folder / "plugin.json", files["plugin.json"], META_LIMIT)
        meta = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
        modules = _modules(meta)
        if (set(files) != {"plugin.json", "server.py", *(name + ".py" for name in modules)}
                or sum(v[2] for k, v in files.items() if k != "plugin.json") > BODY_LIMIT):
            raise ValueError()
        if modules:
            body = _pack({name: _read(folder / name, stamp, BODY_LIMIT).decode("utf8")
                          for name, stamp in files.items() if name != "plugin.json"})
        else:
            body = _read(folder / "server.py", files["server.py"], BODY_LIMIT)
        if _snapshot(folder) != before:
            raise ValueError()
        return meta, body, fingerprint(meta, body)
    except Exception:
        raise ValueError("invalid MCP candidate") from None
