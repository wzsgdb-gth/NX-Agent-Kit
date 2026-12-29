"""Console entry point. Exit status distinguishes a detection from an inconclusive scan."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from . import __version__
from .engine import inspect_pdf
from .report import html_report


def outcome(result):
    pages = result["pages"]
    if not pages or any(p["warnings"] for p in pages):
        return 3
    return int(any(p["stats"]["line_ink_hits"] + p["stats"]["text_ink_hits"] for p in pages))


def _write(path, data, force):
    if not force:
        with path.open("xb") as stream:
            stream.write(data)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
        except BaseException:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dimsift", description="Find visible ink overlaps in vector drawing PDFs.")
    ap.add_argument("--version", action="version", version="DimSift " + __version__)
    cmd = ap.add_subparsers(dest="command", required=True)
    run = cmd.add_parser("inspect", help="Inspect every page of a PDF locally")
    run.add_argument("pdf", type=Path)
    run.add_argument("--html", type=Path, help="Write a self-contained interactive HTML report")
    run.add_argument("--json", type=Path, help="Write measured hits and near misses in paper mm")
    run.add_argument("--dpi", type=int, default=480, help="Local ink comparison, 180 to 1600 (default 480)")
    run.add_argument("--lang", choices=["en", "zh"], default="en", help="Initial language of the interactive report")
    run.add_argument("--force", action="store_true", help="Allow replacement of named report files")
    a = ap.parse_args(argv)
    try:
        source = a.pdf.resolve(strict=True)
        if not source.is_file() or source.suffix.lower() != ".pdf":
            raise ValueError("Choose a regular .pdf file.")
        for path, ext in [(a.json, ".json"), (a.html, ".html")]:
            if path is None:
                continue
            if path.suffix.lower() != ext or path.is_symlink() or path.resolve() == source:
                raise ValueError(f"Choose a separate {ext} output file.")
            if path.exists() and (not a.force or not path.is_file() or path.samefile(source)):
                raise ValueError(f"Refusing to replace {path}. Choose another path or use --force for reports.")
            if not path.parent.is_dir():
                raise ValueError(f"Directory does not exist: {path.parent}")
        report = inspect_pdf(source, dpi=a.dpi)
        status = outcome(report)
        report["version"] = __version__
        report["exit_code"] = status
        if a.html:
            _write(a.html, html_report(source, report, a.lang).encode("utf-8"), a.force)
        if a.json:
            data = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
            _write(a.json, data.encode("utf-8"), a.force)
        for number, page in enumerate(report["pages"], 1):
            s = page["stats"]
            print(f"Page {number}: line/text {s['line_ink_hits']}, text/text {s['text_ink_hits']}")
            for warning in page["warnings"]:
                print("  Review: " + warning)
        print({0: "No confirmed ink collisions. Engineering review still required.",
               1: "Ink collisions found. Inspect the marked locations.",
               3: "Incomplete coverage. Review pages and warnings manually."}[status])
        return status
    except (OSError, ValueError, RuntimeError, OverflowError) as exc:
        print(f"dimsift: {exc}", file=sys.stderr)
        return 2
