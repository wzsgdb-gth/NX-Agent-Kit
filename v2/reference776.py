# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Local-only NX reference metadata. Do not execute or redistribute indexed material."""
from xml.parsers import expat
import re


def dotnet(raw, source):
    parser = expat.ParserCreate()
    parser.buffer_text = True
    current = None
    field = None
    chunks = []
    batch = []

    def reject(*_):
        raise ValueError("XML DTD disabled")

    def start(tag, attrs):
        nonlocal current, field
        if tag == "member":
            key = attrs.get("name", "").strip()
            if 2 < len(key) <= 2048 and key[1] == ":":
                current = dict(name=key, signature=key[2:], kind="dotnet-member",
                               source=source, line=parser.CurrentLineNumber)
        elif current is not None:
            if tag in ("summary", "param", "returns", "remarks"):
                chunks.clear()
                field = tag
                if tag == "param":
                    chunks.append(attrs.get("name", "")[:96] + ": ")
            if tag in ("see", "seealso") and "cref" in attrs:
                links = current.setdefault("references", [])
                ref = attrs["cref"][:256]
                if len(links) < 5 and ref not in links:
                    links.append(ref)

    def characters(text):
        if field and len(chunks) < 64:
            chunks.append(text[:700])

    def end(tag):
        nonlocal current, field
        if current is None:
            return
        if tag == "member":
            batch.append(current)
            current = field = None
        elif tag == field:
            value = " ".join("".join(chunks).split())[:600]
            if field == "param":
                params = current.setdefault("params", [])
                if len(params) < 48:
                    params.append(value[:180])
            elif value:
                current[field] = value
            if field in ("summary", "remarks") and re.search(r"obsolete|deprecated|replaced by", value, re.I):
                current["deprecated_notice"] = value
            field = None

    parser.StartDoctypeDeclHandler = reject
    parser.StartElementHandler = start
    parser.CharacterDataHandler = characters
    parser.EndElementHandler = end
    for pos in range(0, len(raw), 65536):
        parser.Parse(raw[pos:pos + 65536], False)
        yield from batch
        batch.clear()
    parser.Parse(b"", True)
    yield from batch


def build_id(root):
    import dc_mcp
    for folder in ("NXBIN", "UGII"):
        file = root / folder / "ugraf.exe"
        if file.is_file() and file.resolve() == file:
            return dc_mcp._build(file)
    return None


def inventory(root):
    def present(relative):
        path = root / relative
        return path.is_file() and path.resolve() == path

    return dict(build=build_id(root), ufun_header=present("UGOPEN/uf.h"),
                managed=present("NXBIN/Managed/NXOpen.dll"),
                managed_uf=present("NXBIN/Managed/NXOpen.UF.dll"),
                python_stubs=present("UGOPEN/pythonStubs/NXOpen/__init__.pyi"),
                execution_verified=False)


def compare(index, qualified, version):
    """Compare declarations by exact identity only, never execute a discovered binary."""
    from tempfile import TemporaryDirectory
    from pathlib import Path
    import adapt
    from catalog import Catalog

    target = adapt.select_build(version)
    if target == index.root:
        raise ValueError("select a different installation")
    with TemporaryDirectory(prefix="nxak-diff-") as tmp:
        peer = Catalog(target, Path(tmp) / "docs.sqlite")
        peer.rebuild()
        a = index.search(qualified, 25, "detail")
        b = peer.search(qualified, 25, "detail")

    def declarations(result):
        return {(item["kind"], item.get("signature") or item["name"])
                for item in result["matches"] if item["kind"] not in ("example", "obsolete")}

    left, right = declarations(a), declarations(b)
    def notices(result):
        return [{key: row[key] for key in ("name", "retired_in", "alternatives", "source", "line")}
                for row in result["matches"] if row["kind"] == "obsolete"]

    return dict(selected_notices=notices(a), peer_notices=notices(b),
                selected_build=a["build"], peer_build=b["build"],
                selected_only=sorted(left-right), peer_only=sorted(right-left),
                common_count=len(left & right), truncated=a["truncated"] or b["truncated"],
                scope="observed declarations only; missing documentation is not proof of absence",
                execution_verified=False)
