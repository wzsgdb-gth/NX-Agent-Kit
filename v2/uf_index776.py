# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Local UFUN C declarations and integer error macros, not binding/runtime evidence.

Only use top-level UF headers. Never run a preprocessor, follow includes or
evaluate arbitrary expressions. Conditional declarations can coexist.
"""
from bisect import bisect_left
import os
from pathlib import Path
import re
import stat


_MAX_FILE = 2 << 20
_MAX_TOTAL = 32 << 20
_MAX_ENTRIES = 4096
_MAX_RECORDS = 30000
_HEADER = re.compile(r"(?:uf[A-Za-z0-9_]{0,100}|error_bases)\.h", re.I | re.ASCII)


def _redirected(st):
    return stat.S_ISLNK(st.st_mode) or bool(
        getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _directory(path):
    for parent in (*reversed(path.parents), path):
        info = parent.lstat()
        if _redirected(info) or not stat.S_ISDIR(info.st_mode):
            return False
    return True


def _headers(root):
    folder = root / "UGOPEN"
    if (not root.is_absolute() or ".." in root.parts
            or root.drive.startswith("\\\\") or root.anchor.startswith("//")):
        return
    try:
        if not _directory(folder):
            return
        names = []
        with os.scandir(folder) as entries:
            for i, entry in enumerate(entries):
                if i >= _MAX_ENTRIES:
                    raise ValueError("too many UGOPEN directory entries")
                if _HEADER.fullmatch(entry.name):
                    names.append(entry.name)
    except OSError:
        return
    remaining = _MAX_TOTAL
    for name in sorted(names, key=lambda n: (not n.lower().endswith("error_bases.h"), n)):
        path = folder / name
        try:
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or _redirected(info) or not 0 < info.st_size <= _MAX_FILE):
                continue
            remaining -= info.st_size
            if remaining < 0:
                raise ValueError("UFUN header byte limit exceeded")
            with path.open("rb") as stream:
                opened = os.fstat(stream.fileno())
                if (not os.path.samestat(info, opened) or opened.st_nlink != 1
                        or not _directory(folder) or _redirected(path.lstat())):
                    continue
                raw = stream.read(info.st_size + 1)
                if (len(raw) != info.st_size or b"\0" in raw
                        or os.fstat(stream.fileno()).st_mtime_ns != info.st_mtime_ns):
                    continue
        except OSError:
            continue
        yield "UGOPEN/" + name, raw.decode("utf-8-sig", "replace").replace("\r\n", "\n")


_HIDE = re.compile(
    r"/\*.*?(?:\*/|\Z)|//[^\n]*|"
    r'"(?:[^"\\\n]|\\.)*(?:"|$)|'
    r"'(?:[^'\\\n]|\\.)*(?:'|$)", re.S | re.M
)
_DECL = re.compile(
    r"^[ \t]*(?:extern\s+)?(?:(?:UFUN\w*EXPORT|UGOPENINT\w*EXPORT|DllExport)\s+)?"
    r"(?P<ret>(?:(?:const|unsigned|signed|long|short)\s+){0,3}"
    r"(?!return\b|typedef\b)[A-Za-z_]\w*(?:\s*\*+\s*|\s+))"
    r"(?P<name>UF_[A-Za-z0-9_]{1,180})\s*\(", re.M | re.ASCII
)
_REPLACE = re.compile(
    r"\b(?:replaced by|superseded by|use instead|use(?=\s+UF_\w+(?:\(\))?\s+instead))"
    r"\s+(UF_\w{1,180})\b", re.ASCII | re.I
)
_DEFINE = re.compile(
    r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w{0,179})[ \t]+(\S[^\n]{0,511})$",
    re.M | re.ASCII,
)
_EXPR = re.compile(
    r"([a-zA-Z_]\w*|-?(?:0[xX][\da-fA-F]+|0|[1-9]\d*))(?:\s*([+-])\s*(0|[1-9]\d*))?",
    re.ASCII,
)
_ERROR = re.compile(r"(?:^|_)err(?:or)?(?:_|$)", re.I)


def _blank(match):
    return re.sub(r"[^\n]", " ", match[0])


def _clean(value):
    return " ".join(value.split())


def _params(value):
    if value in ("void", ""):
        return []
    result = []
    depth = start = 0
    for pos, char in enumerate(value + ","):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return None
        elif char == "," and not depth:
            result.append(value[start:pos].strip())
            start = pos + 1
    return result if not depth and len(result) <= 100 and all(result) else None


def _functions(text, code, lines, source):
    for decl in _DECL.finditer(code):
        end = code.find(";", decl.end(), decl.end() + 16384)
        if end < 0:
            continue
        rest = _clean(code[decl.end():end])
        if not rest.endswith(")") or any(ch in rest for ch in "#{}="):
            continue
        params = _params(rest[:-1].strip())
        if params is None:
            continue
        ret = _clean(decl["ret"])
        name = decl["name"]
        signature = f"{ret} {name}({', '.join(params) or rest[:-1].strip()})"
        if len(signature) > 2048:
            continue
        before = text[max(0, decl.start()-16384):decl.start()].rstrip()
        documentation = ""
        if before.endswith("*/") and "/*" in before:
            doc = before.rsplit("/*", 1)[1][:-2]
            documentation = _clean(re.sub(r"(?m)^[ \t]*\*+", "", doc))
        summary = re.split(r"\b(?:Environment|See Also|History|Return Value[s]?)\s*:",
                           documentation, 1, flags=re.I)[0].strip(" *-")[:400]
        alternatives = list(dict.fromkeys(
            alt for alt in _REPLACE.findall(documentation) if alt != name
        ))[:6]
        yield dict(kind="ufun", name=name, signature=signature, summary=summary,
                   source=source, line=1 + bisect_left(lines, decl.start()),
                   params=params, returns=ret, alternatives=alternatives)


def _errors(code, lines, source, bases):
    # A literal, base symbol or parenthesized base +/- decimal offset only.
    # Ambiguous, non-integer and unresolved expressions never become codes.
    for macro in _DEFINE.finditer(code):
        name, value = macro.groups()
        value = value.strip()
        if value.startswith("(") and value.endswith(")"):
            value = value[1:-1].strip()
        expr = _EXPR.fullmatch(value)
        if not expr or not (_ERROR.search(name) or _ERROR.search(expr[1])):
            continue
        first, op, delta = expr.groups()
        base = bases.get(first) if first[0].isalpha() or first[0] == "_" else int(first, 0)
        if base is None:
            continue
        number = base + (-1 if op == "-" else 1) * int(delta or "0")
        if not -(1 << 31) <= number < (1 << 31):
            continue
        if name.lower().endswith("_base"):
            bases[name] = number if bases.get(name, number) == number else None
            continue
        if name.lower().endswith(("_error_range", "_max_error")):
            continue
        yield dict(kind="error", name=name, signature=f"{name} = {number}",
                   summary=_clean(value), code=number, source=source,
                   line=1 + bisect_left(lines, macro.start()))


_NOTICE = re.compile(
    r"\b(UF_[A-Za-z0-9_]{1,180})\s*(?:\(\))?\s+(?:function\s+)?"
    r"(?:is\s+)?(?:now\s+)?(?:obsolete[d]?|deprecated)\s+(?:in|since)\s+(NX[0-9.]+)",
    re.ASCII | re.I,
)


def _notices(text, lines, source):
    for block in _HIDE.finditer(text):
        if not block[0].startswith(("/*", "//")):
            continue
        for match in _NOTICE.finditer(block[0]):
            name, version = match.groups()
            local = block[0][match.start():match.end()+350].split("*/")[0]
            following = local[match.end()-match.start():]
            replacement = re.match(
                r'[\s.*:]*["\x27]?(NXOpen(?:\.\w+)+)["\x27]?\s+(?:classes?|class|API)\s+'
                r'(?:have|has|was|is|can)\b', following, re.ASCII)
            alternatives = [replacement[1]] if replacement else []
            yield dict(kind="obsolete", name=name, source=source, signature="",
                       line=1 + bisect_left(lines, block.start()+match.start()),
                       retired_in=version.rstrip("."), alternatives=alternatives,
                       summary="Obsolescence notice only. Not a callable declaration.")


def iter_records(root: Path):
    """Yield bounded local documentation records for one selected installation."""
    count = 0
    bases = {}
    for source, text in _headers(Path(root)):
        code = _HIDE.sub(_blank, text)
        lines = [i.start() for i in re.finditer("\n", code)]
        for records in (_notices(text, lines, source), _errors(code, lines, source, bases), _functions(text, code, lines, source)):
            for row in records:
                count += 1
                if count > _MAX_RECORDS:
                    raise ValueError("UFUN record limit exceeded")
                yield row
