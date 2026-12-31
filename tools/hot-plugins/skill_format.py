"""Read a local, data-only skill. Provenance fields are declarations, not proof."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

META_LIMIT = 4096
BODY_LIMIT = 65536
FIELDS = {"name", "version", "source", "holder", "license", "changes", "capabilities", "dependencies"}


def fingerprint(meta: dict, body: bytes) -> str:
    """Bind canonical metadata and the exact Markdown bytes to a single revision."""
    try:
        if type(meta) is not dict or set(meta) != FIELDS:
            raise ValueError()
        for key in FIELDS - {"capabilities", "dependencies"}:
            text = meta[key]
            if type(text) is not str or not text.strip() or len(text) > 256 or not text.isprintable():
                raise ValueError()
        if (not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", meta["name"])
                or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", meta["version"])
                or type(meta["capabilities"]) is not list or meta["capabilities"] != ["read_text"]
                or type(meta["dependencies"]) is not list or meta["dependencies"]):
            raise ValueError()
        if type(body) is not bytes or not 0 < len(body) <= BODY_LIMIT:
            raise ValueError()
        text = body.decode("utf-8-sig")
        if not text.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text):
            raise ValueError()
        encoded = json.dumps(meta, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")
        if len(encoded) > META_LIMIT:
            raise ValueError()
        return hashlib.sha256(b"nxak.skill/1\0" + encoded + b"\0" + body).hexdigest()
    except Exception:
        raise ValueError("invalid skill content") from None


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


def _directory(folder):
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
    return directory


def _snapshot(folder):
    directory = _directory(folder)
    files = {}
    for path in folder.iterdir():
        if path.name not in ("skill.json", "SKILL.md"):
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


def _frontmatter(body):
    """Parse a bounded text-only subset. Never resolve YAML tags or load adjacent assets."""
    lines = body.decode("utf-8-sig").splitlines()
    if not lines or lines[0] != "---":
        raise ValueError()
    end = lines.index("---", 1)
    if len("\n".join(lines[:end]).encode()) > META_LIMIT or not any(x.strip() for x in lines[end+1:]):
        raise ValueError()
    fields = {}
    current = None
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith(" "):
            if current is None:
                raise ValueError()
            fields[current].append(line.strip())
            continue
        key, sep, value = line.partition(":")
        if not sep or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key) or key in fields:
            raise ValueError()
        fields[key] = [value.strip()]
        current = key

    def scalar(key, fallback=""):
        first, *more = fields.get(key, [fallback])
        if key == "description" and first in ("|", "|-", "|+", ">", ">-", ">+"):
            return " ".join(more).strip()
        if more and key != "description":
            raise ValueError()
        value = " ".join([first, *more]).strip()
        if value.startswith('"'):
            value = json.loads(value)
        elif value.startswith("'"):
            if not re.fullmatch(r"'(?:[^']|'')*'", value):
                raise ValueError()
            value = value[1:-1].replace("''", "'")
        elif value.startswith(("!", "*", "&", "[", "{", ">", "|")):
            raise ValueError()
        return value.strip()

    name = scalar("name")
    description = scalar("description")
    if (not description or len(description) > 1024 or not description.isprintable()
            or name.endswith("-") or "--" in name):
        raise ValueError()
    # Only this Markdown text is available to the host. No grants from allowed-tools.
    return dict(name=name, version=scalar("version", "0.0.0"), source="local SKILL.md",
                holder="unspecified", license=scalar("license", "unspecified"),
                changes="Read-only Markdown snapshot", capabilities=["read_text"], dependencies=[])


def _markdown(path):
    parent = _directory(path.parent)
    before = _entry(path, False)
    body = _read(path, before, BODY_LIMIT)
    if _directory(path.parent) != parent or _entry(path, False) != before:
        raise ValueError()
    meta = _frontmatter(body)
    return meta, body, fingerprint(meta, body)


def read_candidate(folder: Path) -> tuple[dict, bytes, str]:
    """Inspect a standalone SKILL.md or a two-file NXAK directory without importing code or following directory links."""
    try:
        folder = Path(folder)
        if folder.name == "SKILL.md":
            return _markdown(folder)
        before = _snapshot(folder)
        files = before[1]
        raw = _read(folder / "skill.json", files["skill.json"], META_LIMIT)
        meta = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
        body = _read(folder / "SKILL.md", files["SKILL.md"], BODY_LIMIT)
        if _snapshot(folder) != before:
            raise ValueError()
        return meta, body, fingerprint(meta, body)
    except Exception:
        raise ValueError("invalid skill candidate") from None
