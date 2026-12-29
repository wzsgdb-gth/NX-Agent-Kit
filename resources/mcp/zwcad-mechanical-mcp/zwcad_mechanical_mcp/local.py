"""Offline discovery and opt-in live counts. Never launch an application."""

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .files import read

ALIAS = re.compile(r"^\s*([\w.+-]+)\s*,\s*\*\s*([\w.+-]+)\s*(?:;.*)?$")
CLASS = re.compile(r"^\s*(?:class|struct)\s+(?:[A-Z_0-9]+\s+)?(\w+)\b")
METHOD = re.compile(r"\b([A-Za-z_]\w*)\s*\(")


def catalog(root: Path, files: list[str], query: str, limit: int) -> dict:
    """Find aliases or probable SDK identifiers without exposing source lines."""
    found = []
    aliases = defaultdict(set)
    for name in files:
        data = read(root, name, {".pgp", ".h", ".hpp", ".hxx"}, mib=2)
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("gb18030")
        for n, line in enumerate(text.splitlines(), 1):
            if len(line) > 2048:
                continue
            entry = dict(source=name, line=n)
            if name.lower().endswith(".pgp"):
                match = ALIAS.match(line)
                if match is None:
                    continue
                alias, command = (s.upper() for s in match.groups())
                entry.update(kind="command", name=command, alias=alias)
                aliases[alias].add(command)
            else:
                line = line.partition("//")[0].strip()
                if line.startswith(("#", "*", "/*")):
                    continue
                if match := CLASS.match(line):
                    entry.update(kind="type", name=match[1])
                elif match := METHOD.search(line):
                    if match[1] in {"if", "for", "return", "sizeof", "while", "switch"}:
                        continue
                    entry.update(kind="callable", name=match[1])
                else:
                    continue
            if query.casefold() in (entry["name"] + " " + entry.get("alias", "")).casefold():
                found.append(entry)
            if len(found) > 100000 or len(aliases) > 100000:
                raise ValueError("Use a narrower catalog input.")
    for entry in found[:limit]:
        if entry.get("alias"):
            entry["conflict"] = len(aliases[entry["alias"]]) > 1
    return dict(matches=len(found), entries=found[:limit], truncated=len(found) > limit)


def live_summary(document, expected: Path, limit: int):
    """Do not touch ModelSpace until a saved document matches the operator's selection."""
    if not expected.is_absolute() or not document.Path or Path(document.FullName) != expected:
        raise ValueError("Active document does not match the configured file.")
    space = document.ModelSpace
    total = int(space.Count)
    counts = Counter()
    for i in range(min(total, limit)):
        counts[str(space.Item(i).ObjectName)] += 1
    if int(space.Count) != total or Path(document.FullName) != expected:
        raise ValueError("Document changed. Retry when CAD is idle.")
    return dict(total=total, sampled=sum(counts.values()), truncated=total > limit, types=dict(counts))


def active_counts(expected: Path, year: int, limit: int) -> dict:
    if sys.platform != "win32":
        raise ValueError("The optional live adapter requires Windows.")
    try:
        import pythoncom
        from win32com.client import GetActiveObject
    except ImportError:
        raise ValueError("Install the live extra in the server environment.") from None

    pythoncom.CoInitialize()
    try:
        # GetActiveObject only. Never fall back to Dispatch on a ProgID.
        app = GetActiveObject(f"ZWCAD.Application.{year}")
        return live_summary(app.ActiveDocument, expected, limit)
    except ValueError:
        raise
    except Exception:
        raise ValueError("No accessible running session, or CAD is busy.") from None
    finally:
        pythoncom.CoUninitialize()
