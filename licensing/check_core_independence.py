# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
# Copyright (c) 2026 火条猴
"""Audit the core allowlist in a trusted checkout. No NX, pip or network required."""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys

ROOT = Path(__file__).resolve().parents[1]
NOTICES = {"LICENSE", "LICENSE-GPL-3.0", "LICENSE-PERSONAL.md",
           "LICENSE-SCOPE.json", "THIRD_PARTY_NOTICES.md"}
ALLOWED_ROOTS = ("v2/", "tools/preview1_1/", "tools/preview2/", "tools/preview7/")
RETIRED = {"tools/preview7/" + x for x in (
    "roller.json", "sorting.json", "measure.json", "legacy_roller.py", "reference_probe.py")}
NX_JOURNALS = {"v2/solid_journal.py", "v2/binding_repair.py",
               "tools/preview2/build_journal.py", "tools/preview2/measure_journal.py"}
# Allowed only inside a function. These edition adapters belong to the full checkout.
OPTIONAL = {
    "v2/core_migration.py": {"optional_mcp", "core_contract", "serve"},
    "v2/core_recovery.py": {"background"},
    "v2/local_check.py": {"adapt", "manager_check", "binding_trial"},
    "v2/measure.py": {"planner_mcp"},
    "v2/planners.py": {"planner_mcp"},
    "v2/doctor.py": {"optional_mcp"},
    "v2/part_inspect.py": {"optional_mcp"},
    "v2/p9/client.py": {"optional_mcp"},
}
# LF-normalized SHA-256. A changed file needs source review before this list changes.
REVIEWED = {
    "v2/p9/NxModel.cs": "4a681e6bd394656a455f8fd200da0c7838dc8461f48c35c2dc31b45bc481da95",
    "v2/p9/Plugin.cs": "da1c21fddd02a69ed1e5f473d83fbe9a92d525646d0fee838eec79c71d5a956c",
    "v2/p9/TestHost.cs": "f4fa8a4d1e694e4a85939b746910d117074568cee125a2b5ba1e2a519e321d4e",
    "v2/p9/Writer.cs": "77eb0dcf076d52773cf9e754b54a6cc59e6f2e2651aed62796984fc31533d6ff",
    "v2/resident/Bridge.cs": "bfaa6dc1d6daa15973b9a296df30f260791f69590e18bd16d6aba1a7f2b04387",
    "v2/resident/NxPlugin.cs": "30d099f7998f7465dc41b742a66fd5927cb3b9197f3630fd0dab3d1274eab130",
    "v2/p9/build.ps1": "def21aa44035723c72ef6fd76cfb6e7f51ce7cb833f816a411063f8977c916e6",
    "tools/preview1_1/Discover-NX.ps1": "c0cfb3a6e819b0ed4f5857c9ec4c21e001df00e1958383b201f77b80e149d4ef",
    # This test loads two bundled test inputs by file path.
    "v2/tests/test_part_measure.py": "a938bf084d98dcb9200922b5ea5f7042047cbb27116f7443d0d423c5dbf88055",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_file(name, data):
    path = PurePosixPath(name)
    require(name.startswith(ALLOWED_ROOTS) and path.as_posix() == name
            and not any(c in name for c in "\\:") and ".." not in path.parts
            and name not in RETIRED, "outside core: " + name)
    if name in REVIEWED or path.suffix not in {".py", ".md", ".json"}:
        digest = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
        require(REVIEWED.get(name) == digest, f"review {name}: {digest}")


def modules(names):
    result = set()
    for name in names:
        if name.endswith(".py"):
            parts = PurePosixPath(name).with_suffix("").parts
            for i in range(len(parts)):
                result.add(".".join(parts[i:]))
    return result


def literal(node):
    """Resolve simple static path fragments, without evaluating source code."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = literal(node.left), literal(node.right)
        if a is not None and b is not None:
            return a + b
    return None


def check_python(name, data, bundled, selected):
    tree = ast.parse(data, filename=name)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    imports = set()
    optional = set()

    def nested(node):
        while node in parents:
            node = parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return True
        return False

    retired = {PurePosixPath(p).name for p in RETIRED}
    for node in ast.walk(tree):
        text = literal(node)
        if text is not None:
            require(text.casefold().replace("\\", "/").rsplit("/", 1)[-1] not in retired,
                    f"{name}:{node.lineno}: retired path {text}")
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                require(node.level == 1, f"{name}:{node.lineno}: parent import")
                base = (PurePosixPath(name).parent.as_posix().replace("/", ".") + "." + base).rstrip(".")
            if base in bundled or base.split(".")[0] in sys.stdlib_module_names:
                names = [base]
            elif any(part.startswith(base + ".") for part in bundled):
                names = [base + "." + a.name for a in node.names]
            else:
                names = [base]
        elif isinstance(node, ast.Call):
            func = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if func in {"exec_module", "spec_from_file_location"} and name == "v2/tests/test_part_measure.py":
                continue  # Reviewed bytes checked above.
            if func in {"CDLL", "WinDLL", "LoadLibrary"}:
                require(name == "v2/resident/target.py" and func == "WinDLL"
                        and node.args and isinstance(node.args[0], ast.Constant)
                        and node.args[0].value == "kernel32", f"{name}:{node.lineno}: native library")
            require(func not in {"__import__", "exec", "eval", "import_module", "exec_module",
                                 "spec_from_file_location", "load_module", "run_path", "run_module"},
                    f"{name}:{node.lineno}: review dynamic load {func}")
            continue
        else:
            continue
        for mod in names:
            root = mod.split(".")[0]
            location = f"{name}:{node.lineno}: {mod}"
            require(root not in {"nx_mcp", "nx_bootstrap", "legacy_roller", "reference_probe",
                                 "third_party", "mcp", "pydantic"}, location)
            if root == "NXOpen":
                require(name in NX_JOURNALS, location)
                imports.add(name)
            elif root not in sys.stdlib_module_names and mod not in bundled:
                require(mod in OPTIONAL.get(name, ()) and nested(node)
                        and f"v2/{mod}.py" in selected, location)
                optional.add(mod)
    return imports, optional


def audit(archive=None):
    sys.path.insert(0, str(ROOT / "v2"))
    import core_bundle
    files = set(core_bundle.FILES)
    require(len(files) == len(core_bundle.FILES) and NOTICES <= files, "invalid core allowlist")
    scope = json.loads((ROOT / "LICENSE-SCOPE.json").read_bytes())
    selected = set(scope["files"])
    excluded = {p for paths in scope["unchanged"].values() for p in paths}
    require(scope["license"] == "LicenseRef-NXAK-Personal-1.1" and scope["holder"] == "火条猴"
            and selected.isdisjoint(excluded), "review scope")
    unknown = files - NOTICES - selected
    require(not unknown, f"unreviewed paths: {sorted(unknown)}")
    bundled = modules(files)
    require(bundled.isdisjoint(set().union(*OPTIONAL.values())), "full-edition adapter bundled")
    require(bundled.isdisjoint(sys.stdlib_module_names), "standard library shadowed")
    imports, optional = set(), set()
    counts = Counter()
    for name in sorted(files - NOTICES):
        path = ROOT / name
        require(path.is_file() and path.resolve() == path and path.is_relative_to(ROOT), name)
        data = path.read_bytes()
        check_file(name, data)
        counts[path.suffix] += 1
        if path.suffix == ".py":
            nx, adapters = check_python(name, data, bundled, selected)
            imports.update(nx)
            optional.update(adapters)
    if archive:
        # Verifies the sidecar, allowlist and byte equality to a clean rebuild.
        core_bundle.checked(Path(archive).resolve())
    return {"files": len(files), "sources": dict(counts), "nxopen_paths": sorted(imports),
            "optional_modules": sorted(optional), "archive_checked": bool(archive)}


if __name__ == "__main__":
    if len(sys.argv) > 2:
        raise SystemExit("usage: check_core_independence.py [core.zip]")
    print(json.dumps(audit(*sys.argv[1:]), indent=2))
