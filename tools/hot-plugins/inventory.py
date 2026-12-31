"""NXAK plugin inventory. Python standard library only. No imports from plugins."""
import hashlib
import json
from pathlib import Path
import re

ID = re.compile(r"[a-z][a-z0-9_-]{0,63}")
TOOL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")


def unique(items):
    out = dict(items)
    if len(out) != len(items):
        raise ValueError("duplicate field")
    return out


def read_file(path, limit):
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("missing or redirected file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("invalid size")
    return raw


def valid_id(key):
    return (isinstance(key, str) and ID.fullmatch(key)
            and not key.startswith(("nxak", "nx_"))
            and not re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", key))


def check(key, row):
    base = {"kind", "version", "source", "license", "enabled"}
    if not valid_id(key) or not isinstance(row, dict):
        raise ValueError("invalid plugin")
    if type(row.get("enabled")) is not bool:
        raise ValueError("explicit switch required")
    for field in ("source", "license", "version"):
        value = row.get(field)
        if (not isinstance(value, str) or not value.strip() or len(value) > 256
                or not value.isprintable() or value.strip().lower() in {"unknown", "none", "noassertion"}):
            raise ValueError("missing provenance")
    if row.get("kind") == "skill" and set(row) == base | {"sha256"}:
        if isinstance(row["sha256"], str) and re.fullmatch("[a-f0-9]{64}", row["sha256"]):
            return
    if row.get("kind") == "mcp" and set(row) == base | {"tools"}:
        tools = row["tools"]
        if (isinstance(tools, list) and 0 < len(tools) <= 64
                and all(isinstance(t, str) and TOOL.fullmatch(t) for t in tools)
                and len(set(tools)) == len(tools)):
            return
    raise ValueError("invalid plugin descriptor")


class Inventory:
    def __init__(self, root):
        self.root = Path(root).absolute()

    def snapshot(self):
        path = self.root / "active.json"
        try:
            path.lstat()
        except FileNotFoundError:
            return {}
        data = json.loads(read_file(path, 65536).decode("utf-8-sig"), object_pairs_hook=unique)
        if not isinstance(data, dict) or len(data) > 128:
            raise ValueError("invalid registry")
        active = {}
        for key, row in data.items():
            check(key, row)
            if row["enabled"]:
                active[key] = row
        return active

    def skill(self, key, revision):
        row = self.snapshot().get(key)
        if not row or row["kind"] != "skill" or row["sha256"] != revision:
            raise ValueError("disabled or changed skill")
        raw = read_file(self.root / key / "SKILL.md", 1048576)
        if hashlib.sha256(raw).hexdigest() != revision:
            raise ValueError("skill changed")
        return raw.decode("utf-8-sig")
