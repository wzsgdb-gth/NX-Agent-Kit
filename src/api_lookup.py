"""Local-only NX API lookup. Run with the sidecar Python, never inside NX."""
import argparse
from xml.etree.ElementTree import ParseError
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "third_party"))
from nxopen_mcp.parser import parse_doc_xml
from nxopen_journal.api_index import load_headers


def build(root, cache, headers=False, refresh=False):
    managed = root / "NXBIN/managed"
    docs = sorted(managed.glob("NXOpen*.xml"))
    inc = root / "UGOPEN/NXOpen"
    if not docs:
        raise ValueError("No NXOpen*.xml in NXBIN/managed. Check --nx or UGII_BASE_DIR.")
    if headers and not inc.is_dir():
        raise ValueError("UGOPEN/NXOpen missing. Retry without --headers.")
    sources = list(docs)
    if headers:
        sources.extend(sorted(p for p in inc.rglob("*") if p.suffix in {".h", ".hxx"}))
    inputs = [(str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in sources]
    key = hashlib.sha256(json.dumps([1,headers,inputs]).encode()).hexdigest()[:24]
    cache.mkdir(parents=True, exist_ok=True)
    db = cache / (key + ".sqlite")
    if db.is_file() and not refresh:
        return db
    fd, tmp = tempfile.mkstemp(dir=cache, suffix=".tmp")
    os.close(fd)
    try:
        with closing(sqlite3.connect(tmp)) as con, con:
            con.execute("CREATE TABLE api (source,kind,full_name,name,signature,parameters,created,deprecated)")
            for doc in docs:
                con.executemany("INSERT INTO api VALUES(?,?,?,?,?,?,?,?)",
                    ((doc.name,m.kind,m.full_name,m.name,m.signature,
                      ",".join(p[0] for p in m.params),m.version,None)
                     for m in parse_doc_xml(doc)))
            if headers:
                info = load_headers(str(inc))
                deprecated = set(info["deprecated"])
                con.executemany("INSERT INTO api VALUES(?,?,?,?,?,?,?,?)",
                    (("C++ headers","class",c,c,None,None,None,int(c in deprecated))
                     for c in sorted(info["classes"])))
            con.execute("CREATE INDEX by_name ON api(name COLLATE NOCASE)")
        os.replace(tmp,db)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return db


def search(db, term, limit=12):
    if not term.strip() or not 1 <= limit <= 100:
        raise ValueError("Use a nonempty query and --limit 1..100.")
    with closing(sqlite3.connect(db)) as con:
        con.row_factory = sqlite3.Row
        totals = dict(con.execute("SELECT source,count(*) FROM api GROUP BY source"))
        rows = con.execute("""SELECT * FROM api WHERE instr(lower(full_name),lower(?))>0
          ORDER BY (name=? COLLATE NOCASE) DESC, length(full_name),full_name,signature LIMIT ?""",
          (term,term,limit))
        return {"scope":"Documentation candidates only. Verify Python bindings, license and geometry in NX.",
                "query":term,"indexed":totals,"matches":[dict(r) for r in rows]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("term")
    p.add_argument("--nx",default=os.environ.get("UGII_BASE_DIR"))
    p.add_argument("--headers",action="store_true")
    p.add_argument("--refresh",action="store_true")
    p.add_argument("--limit",type=int,default=12)
    args = p.parse_args()
    if not args.nx:
        p.error("Specify --nx INSTALL_ROOT or set UGII_BASE_DIR.")
    try:
        db = build(Path(args.nx).resolve(),ROOT / ".local/api",args.headers,args.refresh)
        print(json.dumps(search(db,args.term,args.limit),indent=2))
    except (ValueError,OSError,sqlite3.Error,ParseError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()

