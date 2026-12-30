"""Optional V1 acceptance baseline for an already-open isolated part, Python 3.7."""
import ast
import os
from pathlib import Path


def _definitions(path, names, scope):
    # Keep the version-specific Module fields produced by the running interpreter.
    tree = ast.parse(path.read_bytes(), filename=str(path))
    tree.body = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    if (len(tree.body) != len(names) or {node.name for node in tree.body} != names
            or any(node.decorator_list for node in tree.body)):
        raise RuntimeError("unexpected V1 measurement definitions")
    exec(compile(tree, str(path), "exec", dont_inherit=True), scope)


def probe(part, uf):
    """Use trusted local V1 source. Never open, create, save or switch a part."""
    if part is None:
        raise ValueError("an open test part is required")
    root = Path(os.environ.get("NXAK_V1_ROOT", ""))
    if not root.is_absolute():
        raise ValueError("NXAK_V1_ROOT must be an absolute path to V1")
    source = root / "src" / "legacy_engine"
    # Seed the original part() getter to avoid its automatic creation branch.
    # No module-level session initialization, dispatcher or file operations.
    scope = {"STATE": {"part": part}, "UF": uf}
    _definitions(source / "nxl.py",
                 {"part", "bodies", "body_info", "_mass_of", "op_measure"}, scope)
    _definitions(source / "__init__.py", {"_fix_measure_total"}, scope)
    return scope["_fix_measure_total"](scope["op_measure"]({}))
