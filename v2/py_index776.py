# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Read installed NX Python declarations and sample call locations, never load NX."""

import ast
from itertools import islice
import os
from pathlib import Path
import re
import stat
import warnings


_MAX_FILE = 6 << 20
_MAX_TOTAL = 80 << 20
_MAX_RECORDS = 400_000
_MAX_ITEMS = 16_384
_REDIRECT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_STUBS = "UGOPEN/pythonStubs"
_EXAMPLES = ("UGOPEN/SampleNXOpenApplications", "UGOPEN/NXOpenExamples")
_OBSOLETE = re.compile(r"\b(?:obsolete|deprecated|replaced by)\b", re.I)
_REPLACEMENT = re.compile(r"\b(?:use|replaced by)\s+(NXOpen(?:\.\w+)+)", re.I)


def _plain(path, directory):
    s = path.lstat()
    if getattr(s, "st_file_attributes", 0) & _REDIRECT:
        return False
    if directory:
        return stat.S_ISDIR(s.st_mode)
    return stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and 0 < s.st_size <= _MAX_FILE


def _inputs(root):
    remaining = _MAX_TOTAL
    for base in (_STUBS, *_EXAMPLES):
        folder = root / base
        pending = [folder]
        budget = _MAX_ITEMS
        while pending and budget:
            current = pending.pop()
            try:
                if not _plain(current, True) or current.resolve(strict=True) != current:
                    continue
                with os.scandir(current) as it:
                    entries = sorted(islice(it, budget), key=lambda e: e.name)
            except (OSError, RuntimeError):
                continue
            budget -= len(entries)
            for entry in entries:
                path = current / entry.name
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if len(path.parts) - len(folder.parts) <= 12:
                            pending.append(path)
                        continue
                    suffix = path.suffix.lower()
                    if suffix not in ((".pyi",) if base == _STUBS else (".py", ".cs")):
                        continue
                    if not _plain(path, False) or path.resolve(strict=True) != path:
                        continue
                    before = path.lstat()
                    if before.st_size > remaining:
                        continue
                    with path.open("rb") as stream:
                        actual = os.fstat(stream.fileno())
                        if (not os.path.samestat(before, actual) or actual.st_nlink != 1
                                or path.resolve(strict=True) != path):
                            continue
                        raw = stream.read(before.st_size + 1)
                    remaining -= len(raw)
                    if len(raw) != before.st_size or b"\0" in raw:
                        continue
                    yield path.relative_to(root), raw.decode("utf-8-sig")
                except (OSError, RuntimeError, UnicodeError):
                    continue


def _parse(src, stub=False):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        try:
            return ast.parse(src)
        except SyntaxError as exc:
            # Some installed stubs have Windows paths in their docstrings.
            if not stub or "unicodeescape" not in exc.msg:
                raise
            return ast.parse(src.replace("\\U", "\\\\U"))


def _declarations(nodes, module, source):
    for obj in nodes:
        if isinstance(obj, ast.AnnAssign) and isinstance(obj.target, ast.Name):
            name = module + "." + obj.target.id
            if len(name) <= 512:
                value_type = ast.unparse(obj.annotation)[:600]
                yield dict(kind="python", name=name, source=source, line=obj.lineno,
                           signature=name + ": " + value_type, returns=value_type,
                           summary="Annotated Python member; value not verified")
            continue
        if not isinstance(obj, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        name = module + "." + obj.name
        if len(name) > 512:
            continue
        doc = " ".join((ast.get_docstring(obj, clean=False) or "")[:4096].split())
        item = dict(kind="python", name=name, source=source, line=obj.lineno,
                    summary=doc[:600], signature=name)
        if _OBSOLETE.search(doc):
            item["deprecated_notice"] = doc[:600]
            item["alternatives"] = list(dict.fromkeys(_REPLACEMENT.findall(doc)))[:5]
        if isinstance(obj, ast.ClassDef):
            yield item
            yield from _declarations(obj.body, name, source)
            continue
        args = obj.args
        params = args.posonlyargs + args.args + args.kwonlyargs
        if args.vararg:
            params.append(args.vararg)
        if args.kwarg:
            params.append(args.kwarg)
        ret = ast.unparse(obj.returns) if obj.returns else ""
        sig = name + "(" + ast.unparse(args) + ")"
        if any(isinstance(d, ast.Name) and d.id == "property" for d in obj.decorator_list):
            sig = "@property " + name
        item.update(signature=(sig + (" -> " + ret if ret else ""))[:2048],
                    params=[ast.unparse(p)[:180] for p in params[:48]
                            if p.arg not in ("self", "cls")], returns=ret[:600])
        yield item


def _py_calls(src):
    tree = _parse(src)
    if not any((isinstance(n, ast.Import) and
                any(a.name.split(".")[0] == "NXOpen" for a in n.names))
               or (isinstance(n, ast.ImportFrom) and
                   (n.module or "").split(".")[0] == "NXOpen")
               for n in ast.walk(tree)):
        return
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            name = n.func.attr
            if name[:1].isupper() and len(name) <= 160:
                yield name, n.func.lineno


# Calls are lexical hints only. Keep file/line numbers, never sample code or arguments.
_CS_SKIP = re.compile(r'//[^\n]*|/\*.*?(?:\*/|\Z)|@"(?:""|[^"])*"|"(?:\\.|[^"\\\n])*"', re.S)
_CS_CALL = re.compile(r"\.\s*([A-Z][A-Za-z0-9_]{0,159})\s*\(")


def _cs_calls(src):
    text = _CS_SKIP.sub(lambda m: " " + "\n" * m[0].count("\n"), src)
    if re.search(r"\bNXOpen\b", text):
        for i, line in enumerate(text.splitlines(), 1):
            for name in _CS_CALL.findall(line):
                yield name, i


def iter_records(root: Path):
    """Yield installation-relative documentation evidence only, never execution evidence."""
    root = Path(root)
    if (not root.is_absolute() or root.drive.startswith("\\\\")
            or root.anchor.startswith("//") or ".." in root.parts):
        return
    try:
        if not all(_plain(p, True) for p in (*reversed(root.parents), root, root / "UGOPEN")):
            return
    except OSError:
        return
    yield from islice(_records(root), _MAX_RECORDS)


def _records(root):
    for relative, text in _inputs(root):
        source = relative.as_posix()
        try:
            if relative.suffix.lower() == ".pyi":
                parts = relative.relative_to(_STUBS).with_suffix("").parts
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                if parts[:1] != ("NXOpen",) or not all(p.isidentifier() for p in parts):
                    continue
                tree = _parse(text, stub=True)
                yield from _declarations(tree.body, ".".join(parts), source)
                del tree
            else:
                python = relative.suffix.lower() == ".py"
                calls = _py_calls(text) if python else _cs_calls(text)
                language = "Python" if python else "C#"
                for name, line in dict.fromkeys(islice(calls, 2048)):
                    yield dict(kind="example", name=name, signature="", source=source, line=line,
                               summary=language + " sample call candidate; receiver not verified")
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            continue
