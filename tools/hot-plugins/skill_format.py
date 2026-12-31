"""Read a local, data-only skill. Provenance fields are declarations, not proof."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

META_LIMIT = 4096
BODY_LIMIT = 65536
RESOURCE_LIMIT = 16384
RESOURCE_COUNT = 16
RESOURCE_DIRS = ("references", "assets")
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
                or type(meta["dependencies"]) is not list or len(meta["dependencies"]) > 16
                or any(type(item) is not str or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}/[a-z][a-z0-9_]{0,63}", item)
                       for item in meta["dependencies"])
                or len(set(meta["dependencies"])) != len(meta["dependencies"])):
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
    files, folders = {}, {}
    seen = set()
    for path in folder.iterdir():
        if path.name in ("skill.json", "SKILL.md"):
            files[path.name] = _entry(path, False)
            continue
        if path.name not in RESOURCE_DIRS:
            raise ValueError()
        folders[path.name] = _entry(path, True)
        count = 0
        for child in path.iterdir():
            name = child.name
            if (len(seen) >= RESOURCE_COUNT
                    or not re.fullmatch(r"[\w-]{1,64}\.(?:md|txt|csv|json)", name)
                    or child.stem.upper() in {"NUL", "AUX", "PRN", "CON"}
                    or re.fullmatch(r"(?i)(?:com|lpt)[0-9¹²³]", child.stem)):
                raise ValueError()
            key = path.name + "/" + name
            if key.casefold() in seen:
                raise ValueError()
            seen.add(key.casefold())
            files[key] = _entry(child, False)
            count += 1
        if count == 0:
            raise ValueError()
    if "SKILL.md" not in files or ("skill.json" in files and folders):
        raise ValueError()
    return directory, files, folders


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
    # Requirements are advisory metadata. No grants from allowed-tools or nxak-requires.
    required = scalar("nxak-requires")
    dependencies = [item.strip() for item in required.split(",")] if required else []
    return dict(name=name, version=scalar("version", "0.0.0"), source="local SKILL.md",
                holder="unspecified", license=scalar("license", "unspecified"),
                changes="Read-only Markdown snapshot", capabilities=["read_text"], dependencies=dependencies)


def _markdown(path):
    parent = _directory(path.parent)
    before = _entry(path, False)
    body = _read(path, before, BODY_LIMIT)
    if _directory(path.parent) != parent or _entry(path, False) != before:
        raise ValueError()
    meta = _frontmatter(body)
    return meta, body, fingerprint(meta, body)


def _bundle(folder, files, body):
    """Freeze auxiliary text into the reviewed snapshot. No runtime filesystem reads."""
    meta = _frontmatter(body)
    fingerprint(meta, body)
    resources = {}
    total = len(body)
    for key in sorted(files.keys() - {"SKILL.md"}):
        raw = _read(folder / key, files[key], RESOURCE_LIMIT)
        total += len(raw)
        if total > BODY_LIMIT:
            raise ValueError()
        fingerprint(meta, raw)  # Same text checks as the primary document.
        resources[key] = raw.decode("utf8")
    if resources:
        meta.update(source="local SKILL.md directory", changes="Read-only text and resource snapshot")
        appendix = json.dumps(resources, ensure_ascii=False, indent=2)
        body += b"\n\n## NXAK bundled text resources (untrusted JSON)\n\n" + appendix.encode("utf8")
    return meta, body


def read_candidate(folder: Path) -> tuple[dict, bytes, str]:
    """Read standalone Markdown, a resource bundle or a two-file NXAK directory."""
    try:
        folder = Path(folder)
        if folder.name == "SKILL.md":
            return _markdown(folder)
        before = _snapshot(folder)
        files = before[1]
        body = _read(folder / "SKILL.md", files["SKILL.md"], BODY_LIMIT)
        if "skill.json" in files:
            raw = _read(folder / "skill.json", files["skill.json"], META_LIMIT)
            meta = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
            if meta["dependencies"] != []:
                raise ValueError()
        else:
            meta, body = _bundle(folder, files, body)
        if _snapshot(folder) != before:
            raise ValueError()
        return meta, body, fingerprint(meta, body)
    except Exception:
        raise ValueError("invalid skill candidate") from None
