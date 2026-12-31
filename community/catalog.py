"""Offline index of manually reviewed, externally hosted NX extensions."""

import argparse
from datetime import date
import json
from pathlib import Path
import re

CATALOG = Path(__file__).with_name("catalog.json")
KINDS = ("adapter", "mcp", "skill", "knowledge", "workflow")
PERMISSIONS = ("read-nx", "write-nx", "read-files", "write-files", "process", "network")
FIELDS = {"id", "kind", "source", "license", "builds", "permissions", "review", "credit"}
BUILD = re.compile(r"[0-9]{1,5}(?:[.][0-9]{1,5}){3}")
SOURCE = re.compile(
    r"https://github[.]com/([a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?)/"
    r"([a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,99})/commit/[a-f0-9]{40}"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_object(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "duplicate JSON field")
    return data


def strings(values, check):
    return (isinstance(values, list) and len(values) <= 128
            and all(isinstance(v, str) and check(v) for v in values)
            and len(values) == len(set(values)))


def validate(entry):
    require(isinstance(entry, dict) and entry.keys() == FIELDS, "unknown or missing fields")
    require(isinstance(entry["id"], str) and re.fullmatch("[a-z][a-z0-9-]{0,63}", entry["id"]),
            "invalid id")
    require(entry["kind"] in KINDS, "invalid kind")
    source = entry["source"]
    match = isinstance(source, str) and SOURCE.fullmatch(source)
    require(match, "expected a GitHub permalink to a full commit")
    owner, repo = (s.lower() for s in match.groups())
    require("--" not in owner and ".." not in repo and not repo.endswith((".", ".git"))
            and repo != "nx-agent-kit", "expected an independent repository")
    require(isinstance(entry["license"], str)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+-]*(?:[.][0-9]+)*", entry["license"])
            and len(entry["license"]) <= 80, "invalid license id")
    require(strings(entry["builds"], BUILD.fullmatch)
            and (entry["kind"] != "adapter" or entry["builds"]), "invalid tested builds")
    require(strings(entry["permissions"], PERMISSIONS.__contains__), "invalid permissions")
    review = entry["review"]
    require(isinstance(review, dict) and review.keys() == {"status", "issue", "date"}
            and review["status"] == "accepted" and type(review["issue"]) is int
            and review["issue"] > 0 and isinstance(review["date"], str),
            "maintainer acceptance record required")
    try:
        reviewed = date.fromisoformat(review["date"])
    except ValueError:
        raise ValueError("invalid review date") from None
    require(reviewed.isoformat() == review["date"], "expected YYYY-MM-DD")
    credit = entry["credit"]
    require(credit is None or (isinstance(credit, str) and
            re.fullmatch(r"[a-zA-Z0-9_\u4e00-\u9fff-]{1,40}", credit)), "invalid display credit")
    return source.lower()


def load(path=CATALOG):
    with path.open("rb") as stream:
        raw = stream.read(1048577)
    require(len(raw) <= 1048576, "catalog exceeds 1 MiB")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("invalid UTF-8 JSON") from None
    require(isinstance(data, dict) and data.keys() == {"schema", "entries"}
            and type(data["schema"]) is int and data["schema"] == 1
            and isinstance(data["entries"], list), "expected catalog schema 1")
    ids, sources = set(), set()
    for position, entry in enumerate(data["entries"], start=1):
        try:
            source = validate(entry)
            require(entry["id"] not in ids and source not in sources, "duplicate id or commit")
        except ValueError as error:
            raise ValueError(f"entry {position}: {error}") from None
        ids.add(entry["id"])
        sources.add(source)
    return data["entries"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=KINDS)
    parser.add_argument("--build", help="exact four-component UG build")
    args = parser.parse_args()
    if args.build is not None and not BUILD.fullmatch(args.build):
        parser.error("expected four-component build")
    try:
        entries = load()
    except OSError:
        parser.error("cannot read catalog.json")
    except ValueError as error:
        parser.error(str(error))
    result = [entry for entry in entries if (not args.kind or entry["kind"] == args.kind)
              and (not args.build or args.build in entry["builds"])]
    print(json.dumps({"schema": 1, "entries": result}, indent=2))


if __name__ == "__main__":
    main()
