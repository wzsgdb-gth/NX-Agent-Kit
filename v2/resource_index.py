"""Metadata-first access to the repository snapshots and opt-in local notes."""

import hashlib
import json
import re
from itertools import islice
from pathlib import Path

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
PAGE = 1500


def blob(root, relative, limit=1048576):
    path = root / relative
    if (
        not path.is_relative_to(root)
        or path.resolve() != path
        or not path.is_file()
        or path.stat().st_nlink != 1
    ):
        raise ValueError("missing or redirected resource")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("resource exceeds local limit")
    return data


def norm(text):
    return re.sub(r"[\s_./-]+", "", text.casefold())


def score(q, key, tags):
    name = norm(key)
    if q == name:
        return 100000
    terms = {norm(t) for t in tags.split()} | {name}
    return sum(
        min(len(t), 30) ** 2 if t in q else 1 if q in t else 0 for t in terms if t
    )


def page(text, offset, digest=None):
    if not 0 <= offset < len(text):
        raise ValueError("offset outside document")
    revision = hashlib.sha256(text.encode()).hexdigest()
    if (offset and not digest) or (digest and revision != digest):
        raise ValueError("restart from the current revision")
    end = min(offset + PAGE, len(text))
    return {
        "excerpt": text[offset:end],
        "revision": revision,
        "next_offset": end if end < len(text) else None,
    }


class Library:
    def __init__(self, repo):
        self.repo = Path(repo).resolve()
        self.skills = self.repo / "resources/skills"

    def meta(self, path):
        return blob(self.repo, "resources/skills/" + path)

    def topics(self):
        rows = {}
        for line in self.meta("topics.tsv").decode("utf-8-sig").splitlines():
            key, tags, path = line.split("\t")
            if not ID.fullmatch(key) or key in rows:
                raise ValueError("invalid skill index")
            owner = path.split("/")[0]
            if not ID.fullmatch(owner) or path != f"{owner}/skills/{key}/SKILL.md":
                raise ValueError("unexpected snapshot location")
            rows[key] = (tags, path)
        return rows

    def snapshot(self, path):
        owner, relative = path.split("/", 1)
        packages = json.loads(self.meta("manifest.json"))
        matches = [
            m
            for m in packages
            if m["upstream"].startswith("https://github.com/" + owner + "/")
        ]
        if len(matches) != 1 or relative not in matches[0]["sha256"]:
            raise ValueError("not listed in snapshot manifest")
        package = matches[0]
        raw = self.meta(path)
        expected = package["sha256"][relative]
        if hashlib.sha256(raw).hexdigest() != expected and (
            b"\r\n" not in raw
            or hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != expected
        ):
            raise ValueError(
                "snapshot changed; keep custom copies in .local/extensions"
            )
        return raw.decode("utf-8-sig"), package

    def records(self):
        raw, package = self.snapshot("TKSBG/catalog/sources.json")
        return {row["id"]: row for row in json.loads(raw)}, package["upstream"]

    def notes(self):
        name = ".local/extensions/knowledge.json"
        if not (self.repo / name).exists():
            return {}
        rows = json.loads(blob(self.repo, name, 262144).decode("utf-8-sig"))
        if not isinstance(rows, list) or len(rows) > 500:
            raise ValueError("expected up to 500 local note entries")
        indexed = {}
        for row in rows:
            if (
                not isinstance(row, dict)
                or set(row) != {"id", "tags", "skill", "source", "version"}
                or not all(
                    isinstance(v, str) and v.isprintable() and 1 <= len(v) <= 160
                    for v in row.values()
                )
            ):
                raise ValueError("invalid local note metadata")
            if (
                not ID.fullmatch(row["id"])
                or not ID.fullmatch(row["skill"])
                or row["id"] in indexed
            ):
                raise ValueError("invalid note ID or skill")
            indexed[row["id"]] = row
        return indexed

    def candidates(self, kind):
        if kind == "skill":
            for key, (tags, _) in self.topics().items():
                yield key, tags, {}
        elif kind == "record":
            for key, row in self.records()[0].items():
                yield (
                    key,
                    " ".join(
                        [row["title"], row.get("topic", ""), *row.get("tags", [])]
                    ),
                    {"title": row["title"][:120]},
                )
        elif kind == "local":
            for key, row in self.notes().items():
                yield (
                    key,
                    row["tags"] + " " + row["skill"],
                    {"skill": row["skill"], "version": row["version"][:48]},
                )
        else:
            raise ValueError("unknown resource category")

    def read(self, resource_id, reference=None, offset=None, revision=None):
        kind, _, key = resource_id.partition(":")
        if kind != "skill" and reference is not None:
            raise ValueError("references require a skill")
        if kind == "record":
            rows, source = self.records()
            if key not in rows or offset is not None or revision:
                raise ValueError("use an exact record ID without paging")
            row = rows[key]
            return {
                "resource_id": resource_id,
                "source": source,
                "citation_only": True,
                "record": {
                    k: row[k]
                    for k in ("id", "title", "kind", "topic", "url", "checked", "use")
                    if k in row
                },
            }
        info = {"resource_id": resource_id, "content_is_data": True}
        if kind == "skill":
            _, path = self.topics()[key]
            prefix = path.removesuffix("SKILL.md")
            if reference is not None:
                if (
                    not re.fullmatch(r"references/[\w./-]+\.md", reference)
                    or ".." in reference
                ):
                    raise ValueError("use a listed Markdown reference")
                path = prefix + reference
            text, package = self.snapshot(path)
            info["source"] = package["upstream"]
            info["path"] = "resources/skills/" + path
            if offset is None and not reference:
                base = prefix.split("/", 1)[1]
                references = (
                    k[len(base) :]
                    for k in package["sha256"]
                    if k.startswith(base + "references/") and k.endswith(".md")
                )
                info["references"] = list(islice(references, 32))
        elif kind == "local":
            row = self.notes()[key]
            info.update(
                source=row["source"], version=row["version"], skill=row["skill"]
            )
            text = blob(self.repo, ".local/extensions/knowledge/" + key + ".md").decode(
                "utf-8-sig"
            )
        else:
            raise ValueError("choose a skill, record or local note")
        if offset is None:
            headings = re.finditer(r"^#{1,4} .{1,90}", text, re.MULTILINE)
            info["outline"] = [
                {"offset": m.start(), "heading": m.group()[:90]}
                for m in islice(headings, 10)
            ]
            info["revision"] = hashlib.sha256(text.encode()).hexdigest()
            info["characters"] = len(text)
        else:
            info.update(page(text, offset, revision))
        return info
