"""Inspect an MCP candidate without executing it. Syntax checks do not establish trust."""
import ast
import hashlib
import json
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


def fingerprint(meta: dict, body: bytes) -> str:
    """Bind canonical metadata and the exact Python bytes to a single revision."""
    try:
        if type(meta) is not dict or set(meta) - {"additional_tools"} != FIELDS:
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
        text = body.decode("utf-8-sig")
        if not text.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text):
            raise ValueError()
        # Require a single UTF-8 source file. Inspect direct imports only.
        # Dynamic behavior still requires operator review before approval.
        for line in text.split("\n", 2)[:2]:
            cookie = re.match(r"^[ \t]*#.*?coding[:=][ \t]*([-\w.]+)", line)
            if cookie and cookie[1].lower() not in ("utf-8", "utf8", "utf_8"):
                raise ValueError()
        tree = ast.parse(text, "server.py")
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
            if any(name.partition(".")[0] not in sys.stdlib_module_names for name in names):
                raise ValueError()
        compile(tree, "server.py", "exec", dont_inherit=True)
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
        if path.name not in ("plugin.json", "server.py"):
            raise ValueError()
        files[path.name] = _entry(path, False)
    if len(files) != 2:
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
    """Inspect both files without importing code or following directory links."""
    try:
        folder = Path(folder)
        before = _snapshot(folder)
        files = before[1]
        raw = _read(folder / "plugin.json", files["plugin.json"], META_LIMIT)
        meta = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
        body = _read(folder / "server.py", files["server.py"], BODY_LIMIT)
        if _snapshot(folder) != before:
            raise ValueError()
        return meta, body, fingerprint(meta, body)
    except Exception:
        raise ValueError("invalid MCP candidate") from None
