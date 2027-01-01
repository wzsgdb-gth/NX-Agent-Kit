"""Index local .NET member IDs and C++ type hints; never infer Python calls."""

import re
import sqlite3
import nx_process
import runtime774
from pathlib import Path
from xml.parsers import expat

MAX_DOC = 96 * 1024 * 1024


def xml_members(raw, include=None):
    reader = expat.ParserCreate()
    names = set()

    def reject(*_):
        raise ValueError("XML DTD disabled")

    def collect(tag, attrs):
        if tag == "member":
            key = attrs.get("name", "").strip()
            if (
                2 < len(key) <= 2048
                and key[1] == ":"
                and (include is None or include(key))
            ):
                names.add(key)

    reader.StartDoctypeDeclHandler = reject
    reader.StartElementHandler = collect
    reader.Parse(raw, True)
    return sorted(names)


def cpp_types(raw):
    text = raw.decode("utf-8-sig", errors="replace")
    text = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', " ", text, flags=re.DOTALL)
    return sorted(
        set(
            re.findall(
                r"\b(?:class|struct)\s+(?:[A-Z_][A-Z_0-9]*\s+)*([A-Za-z_]\w*)\s*(?=[:;{]|final\b)",
                text,
            )
        )
    )


def documents(root):
    for subdir, pattern in [
        ("NXBIN/Managed", "NXOpen*.xml"),
        ("UGOPEN/NXOpen", "*.hxx"),
    ]:
        directory = root / subdir
        if directory.is_dir():
            for path in sorted(directory.rglob(pattern)):
                if path.is_file() and root in path.resolve().parents:
                    yield path


class Catalog:
    def __init__(self, root, db):
        self.root = Path(root).resolve(strict=True)
        self.db = Path(db)

    def environment(self):
        return {
            "installation": str(self.root),
            "box_runtime": runtime774.select(self.root),
            "runner": nx_process.runner_available(self.root),
            "index_exists": self.db.is_file(),
            "source_scope": "documentation only",
        }

    def rebuild(self):
        self.db.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        con = sqlite3.connect(self.db)
        count = files = 0
        try:
            with con:
                con.execute("BEGIN IMMEDIATE")
                con.execute("DROP TABLE IF EXISTS symbols")
                con.execute(
                    "CREATE TABLE symbols (name TEXT, kind TEXT, source TEXT, root TEXT)"
                )
                for path in documents(self.root):
                    if path.stat().st_size > MAX_DOC:
                        raise ValueError("oversized document: " + path.name)
                    xml = path.suffix.lower() == ".xml"
                    names = (xml_members if xml else cpp_types)(path.read_bytes())
                    source = path.relative_to(self.root).as_posix()
                    kind = "dotnet-member" if xml else "cpp-type-hint"
                    con.executemany(
                        "INSERT INTO symbols VALUES(?,?,?,?)",
                        ((name, kind, source, str(self.root)) for name in names),
                    )
                    count += len(names)
                    files += 1
                if not count:
                    raise ValueError(
                        "no usable NXOpen documentation; previous index retained"
                    )
                con.execute("CREATE INDEX names ON symbols(name COLLATE NOCASE)")
            return {"files": files, "symbols": count}
        finally:
            con.close()

    def search(self, query, limit=8, mode="contains"):
        term = query.strip()
        if not 1 <= len(term) <= 200 or not 1 <= limit <= 25:
            raise ValueError("expected 1..200 characters and limit 1..25")
        if not self.db.is_file():
            raise ValueError("run dev_api_index first")
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        try:
            con.execute("BEGIN")
            if con.execute("SELECT root FROM symbols LIMIT 1").fetchone()[0] != str(
                self.root
            ):
                raise ValueError("installation changed; rebuild index")
            if mode == "contains":
                predicate = "instr(lower(name),lower(?))>0"
            else:
                term = term.split("(", 1)[0]
                if term[1:2] == ":":
                    term = term[2:]
                if not term:
                    raise ValueError("missing symbol")
                if mode == "related":
                    term = term.rpartition(".")[0] or term
                    predicate = "instr(substr(name,3),? || '.')=1"
                elif mode == "detail":
                    predicate = "(CASE WHEN kind='dotnet-member' THEN substr(name,3,instr(name || '(', '(')-3) ELSE name END)=?"
                else:
                    raise ValueError("invalid lookup")
            rows = con.execute(
                "SELECT name,kind,source FROM symbols WHERE "
                + predicate
                + " ORDER BY length(name),name,source LIMIT ?",
                (term, limit),
            )
            return {"matches": [dict(row) for row in rows], "python_verified": False}
        finally:
            con.close()
