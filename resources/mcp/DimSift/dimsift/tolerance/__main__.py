"""One JSON request in, one JSON report out."""

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import calculate, descriptions


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _read(stream):
    raw = stream.read(1_048_577)
    if len(raw) > 1_048_576:
        raise ValueError("input exceeds 1 MiB")
    return json.loads(raw.decode("utf-8-sig"), parse_float=Decimal, object_pairs_hook=_unique)


def main():
    parser = argparse.ArgumentParser(description="Review a tolerance model, in mm.")
    parser.add_argument("input", nargs="?", help="UTF-8 JSON request, or - for stdin")
    parser.add_argument("--list", action="store_true", help="describe supported tools")
    parser.add_argument("--pretty", action="store_true", help="indent the JSON report")
    args = parser.parse_args()
    if args.list == bool(args.input):
        parser.error("choose a JSON input or --list")
    try:
        if args.list:
            report = descriptions()
        elif args.input == "-":
            report = calculate(_read(sys.stdin.buffer))
        else:
            with Path(args.input).open("rb") as stream:
                report = calculate(_read(stream))
        print(json.dumps(report, indent=2 if args.pretty else None, allow_nan=False))
    except (ValueError, OSError, RecursionError, InvalidOperation) as exc:
        print(f"Invalid request: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
