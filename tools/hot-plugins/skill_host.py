"""Read approved Skill text as untrusted data over a bounded JSON Lines channel."""
import argparse
import json
from pathlib import Path
import re
import sys


MAX_LINE = 4096  # UTF-8 bytes, excluding LF or CRLF
MAX_PAGE = 4096  # Unicode code points
NAME = re.compile(r"[a-z][a-z0-9-]{0,47}")
DIGEST = re.compile(r"[a-f0-9]{64}")


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _identity(data):
    return (type(data["name"]) is str and NAME.fullmatch(data["name"])
            and type(data["digest"]) is str and DIGEST.fullmatch(data["digest"]))


def _parse(line):
    if len(line) > MAX_LINE:
        raise ValueError
    data = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
    if data == {"op": "list"}:
        return data
    if (type(data) is not dict or set(data) != {"op", "name", "digest", "offset", "limit"}
            or data["op"] != "read" or not _identity(data)
            or type(data["offset"]) is not int or data["offset"] < 0
            or type(data["limit"]) is not int or not 1 <= data["limit"] <= MAX_PAGE):
        raise ValueError
    return data


def _reply(store, registry, request):
    if request["op"] == "list":
        items = registry.catalog(store)
        if type(items) is not list or any(
            type(item) is not dict or set(item) != {"name", "version", "digest"}
            or type(item["version"]) is not str or not _identity(item) for item in items
        ):
            raise ValueError
        return {"ok": True, "items": items}

    # Revalidate approval and content on every page, even within one connection.
    text = registry.fetch(store, request["name"], request["digest"])
    start = request["offset"]
    if type(text) is not str or start >= len(text):
        raise ValueError
    end = start + request["limit"]
    return {"ok": True, "text": text[start:end],
            "next_offset": end if end < len(text) else None,
            "digest": request["digest"], "untrusted": True}


def serve(store, registry, source, sink):
    """Process binary streams. Drain oversized records without parsing their tails."""
    while True:
        line = source.readline(MAX_LINE + 3)
        if not line:
            break
        if len(line) > MAX_LINE + 2:
            while line and not line.endswith(b"\n"):
                line = source.readline(MAX_LINE + 3)
            response = b'{"ok":false,"error":"invalid_request"}'
        else:
            try:
                request = _parse(line.removesuffix(b"\r\n").removesuffix(b"\n"))
            except (ValueError, RecursionError):
                response = b'{"ok":false,"error":"invalid_request"}'
            else:
                try:
                    reply = _reply(store, registry, request)
                    response = json.dumps(reply, allow_nan=False, ensure_ascii=True).encode("ascii")
                except Exception:
                    response = b'{"ok":false,"error":"unavailable"}'
        sink.write(response + b"\n")
        sink.flush()


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--store", type=Path, required=True)
    args = parser.parse_args()
    if not args.store.is_absolute():
        parser.error("--store must be absolute")
    # -I omits the script directory. Never add the operator's data path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import skill_store
    serve(args.store, skill_store, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
