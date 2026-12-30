"""Offline comparison of V2 Python and C# with explicit local references. No source execution."""

import argparse
import ast
import hashlib
import json
import os
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

IGNORE = {"__pycache__", "bin", "obj", "node_modules", "venv", "build", "dist"}
LEGACY = {
    "third_party",
    "nx12bridge",
    "nx_mcp",
    "nxopen_journal",
    "nxopen_mcp",
    "legacy_engine",
    "nx_bootstrap",
    "api_lookup",
    "api_service",
    "background_tasks",
    "gui_observation",
    "journal_env",
    "launch_nx_mcp",
    "local_learning",
    "nxak_core",
    "nxak_knowledge",
    "nxak_runtime",
}
WIDTH = 10


def source(name, reference):
    return (
        name.suffix.lower() in (".py", ".cs")
        and not any(part.startswith(".") or part in IGNORE for part in name.parts[:-1])
        and not (reference and name.parts[0] == "v2")
    )


def read(stream):
    data = stream.read(2**22 + 1)
    if len(data) > 2**22:
        raise ValueError("oversized source")
    return data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def inputs(root, reference=True):
    root = Path(root).resolve(strict=True)
    if root.is_dir():

        def fail(error):
            raise error

        for folder, subdirs, names in os.walk(root, onerror=fail):
            here = Path(folder)
            subdirs[:] = sorted(
                d
                for d in subdirs
                if d not in IGNORE
                and not d.startswith(".")
                and not (reference and here == root and d == "v2")
            )
            if any((here / d).resolve() != here / d for d in subdirs):
                raise ValueError("redirected directory")
            for file in sorted(names):
                path = here / file
                rel = PurePosixPath(path.relative_to(root).as_posix())
                if source(rel, reference):
                    if path.resolve() != path or not path.is_file():
                        raise ValueError("redirected source")
                    with path.open("rb") as stream:
                        yield rel, read(stream)
        return
    with zipfile.ZipFile(root) as archive:
        entries = [f for f in archive.infolist() if not f.is_dir()]
        tops = {f.filename.split("/")[0] for f in entries}
        strip = (
            len(tops) == 1
            and next(iter(tops)) not in ("resources", "third_party", "src", "v2")
            and all("/" in f.filename for f in entries)
        )
        seen = set()
        for file in sorted(entries, key=lambda r: r.filename):
            path = PurePosixPath(file.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in file.filename:
                raise ValueError("invalid archive path")
            if strip:
                path = PurePosixPath(*path.parts[1:])
            if not source(path, reference):
                continue
            if path in seen or (file.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("duplicate or linked source")
            seen.add(path)
            with archive.open(file) as stream:
                yield path, read(stream)


def windows(path, text):
    comment = "#" if path.suffix.lower() == ".py" else "//"
    rows = [
        (i, "".join(line.split()))
        for i, line in enumerate(text.splitlines(), 1)
        if line.strip() and not line.lstrip().startswith(comment)
    ]
    for i in range(len(rows) - WIDTH + 1):
        data = "\n".join(s for _, s in rows[i : i + WIDTH])
        yield hashlib.sha256(data.encode()).digest(), rows[i][0]


def dependencies(path, text):
    if path.suffix.lower() == ".cs":
        for m in re.finditer(
            r"(?m)^[ \t]*(?:global\s+)?using\s+(?:static\s+)?(?:\w+\s*=\s*)?([\w.]+)\s*;",
            text,
        ):
            yield m[1].split(".")[0], text.count("\n", 0, m.start()) + 1
        return
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0], node.lineno
        elif isinstance(node, ast.ImportFrom):
            yield (node.module or ".").split(".")[0], node.lineno
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if (
                name == "run"
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "asyncio"
            ):
                continue
            if name in (
                "import_module",
                "__import__",
                "spec_from_file_location",
                "exec_module",
                "exec",
                "eval",
                "Popen",
                "run",
                "check_output",
            ):
                yield "@" + name, node.lineno
                if (
                    name in ("import_module", "__import__")
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                ):
                    module = node.args[0].value.split(".")[0]
                    if module.isidentifier():
                        yield module, node.lineno


def inventory(paths):
    return hashlib.sha256(
        json.dumps(sorted(paths.items()), separators=(",", ":")).encode()
    ).hexdigest()


def scan(target, references):
    if not references:
        raise ValueError("need V2 sources and references")
    return _inspect(target, references)


def audit_sources(target):
    """Review source imports and dynamic call sites without a comparison corpus."""
    return _inspect(target, ())


def _inspect(target, references):
    files = dict(inputs(target, False))
    if not files:
        raise ValueError("need V2 sources")
    local = {p.parts[0].split(".")[0] for p in files}
    markers = {}
    external = {}
    review = []
    imports = []
    for path, text in sorted(files.items()):
        for key, line in windows(path, text):
            markers.setdefault(key, {}).setdefault(path.as_posix(), line)
        for name, line in dependencies(path, text):
            if not name:
                continue
            location = {"file": path.as_posix(), "line": line}
            if name.startswith("@"):
                review.append({**location, "call": name[1:]})
            elif name in LEGACY:
                imports.append({**location, "module": name})
            elif (
                name not in local
                and name not in sys.stdlib_module_names
                and name not in ("System", "Nxak")
            ):
                external.setdefault(name, set()).add(path.as_posix())
    checks = []
    for root in references:
        counts = Counter()
        pairs = {}
        languages = Counter()
        hashes = {}
        for path, text in inputs(root):
            category = (
                path.parts[0]
                if path.parts[0] in ("third_party", "resources")
                else "other"
            )
            hashes[path.as_posix()] = hashlib.sha256(text.encode()).hexdigest()
            counts[category] += 1
            languages[path.suffix.lower()] += 1
            for key, line in windows(path, text):
                for dest, at in markers.get(key, {}).items():
                    pair = pairs.setdefault(
                        (dest, path.as_posix()),
                        {
                            "v2": dest,
                            "line": at,
                            "reference": path.as_posix(),
                            "reference_line": line,
                            "windows": 0,
                        },
                    )
                    pair["windows"] += 1
        if not counts:
            raise ValueError("reference contains no Python or C#")
        checks.append(
            {
                "label": Path(root).name,
                "files": dict(counts),
                "inventory_sha256": inventory(hashes),
                "languages": dict(languages),
                "matches": list(pairs.values()),
            }
        )
    return {
        "v2_files": dict(Counter(p.suffix.lower() for p in files)),
        "window_lines": WIDTH,
        "v2_inventory_sha256": inventory(
            {
                p.as_posix(): hashlib.sha256(text.encode()).hexdigest()
                for p, text in files.items()
            }
        ),
        "references": checks,
        "legacy_import_hints": imports,
        "external_names": {k: sorted(v) for k, v in external.items()},
        "dynamic_and_process_calls": review,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--reference",
        type=Path,
        required=True,
        action="append",
        help="repository folder or ZIP; repeat for historical archives",
    )
    cli.add_argument(
        "--packs", type=Path, help="also compare each ZIP in this local directory"
    )
    args = cli.parse_args()
    try:
        if args.packs:
            extra = sorted(args.packs.glob("*.zip"))
            if not extra:
                raise ValueError("no historical archives")
            args.reference.extend(extra)
        data = scan(Path(__file__).resolve().parent, args.reference)
    except (OSError, ValueError, SyntaxError, RuntimeError, zipfile.BadZipFile):
        cli.exit(
            2, "scan incomplete; check sources, archive integrity, encoding and paths\n"
        )
    print(json.dumps(data, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
