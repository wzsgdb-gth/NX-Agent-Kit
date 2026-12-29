"""Read-only local selector. No imports from upstream skill packages."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent


def norm(s):
    return re.sub(r"[\s_-]+", "", s.casefold())


def match(query, rows):
    key = norm(query)
    def score(row):
        name, tags, _ = row
        if key == norm(name):
            return 10000
        terms = [norm(v) for v in tags.split() + [name]]
        return sum(len(t)**2 if t in key else 1 if key in t else 0 for t in terms)
    return sorted((r for r in rows if key and score(r)), key=score, reverse=True)[:3]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--standards", action="store_true")
    g.add_argument("--outline", action="store_true")
    g.add_argument("--line", type=int)
    args = p.parse_args()
    if args.standards:
        data = json.loads((ROOT / "TKSBG/catalog/sources.json").read_text("utf-8"))
        rows = [(d["id"], d["title"]+" "+d.get("topic","")+" "+" ".join(d.get("tags",[])), d.get("url","")) for d in data]
    else:
        rows = [line.split("\t") for line in (ROOT / "topics.tsv").read_text("utf-8").splitlines()]
    if args.outline or args.line is not None:
        path = next((r[2] for r in rows if r[0] == args.query), None)
        if not path:
            p.error("Use the exact skill ID.")
        lines = (ROOT / path).read_text("utf-8").splitlines()
        if args.outline:
            print("Lines:", len(lines))
            print("\n".join(f"{i} {s[:90]}" for i,s in enumerate(lines,1) if re.match(r"^#{1,4} ",s))[:1400])
        else:
            if not 1 <= args.line <= len(lines):
                p.error("Line out of range.")
            i = args.line-1
            print("\n".join(lines[i:i+30])[:1800])
        return
    hits = match(args.query, rows)
    print("\n".join(" | ".join(row) for row in hits) or "无匹配，请换用更短的关键词。")


if __name__ == "__main__":
    main()
