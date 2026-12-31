"""Offline V1 comparison adapter. NXAK_V1_ROOT must point to trusted V1 source."""
import ast
from functools import lru_cache
import inspect
import os
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
_FUNCTION = "_nx_roller_conveyor_plan"


def _root():
    configured = os.environ.get("NXAK_V1_ROOT")
    path = HERE.parents[1] if configured is None else Path(configured)
    if not path.is_absolute():
        raise ValueError("NXAK_V1_ROOT must be absolute")
    return path.resolve(strict=True)


@lru_cache(maxsize=1)
def _load(root):
    # The surrounding module imports NXOpen. Compile only the actual planner
    # definition, preserving its defaults, local imports and source locations.
    source = root / "src/nx_bootstrap/nx_ext.py"
    tree = ast.parse(source.read_bytes(), filename=str(source))
    matches = [node for node in tree.body if isinstance(node, ast.FunctionDef)
               and node.name == _FUNCTION]
    if len(matches) != 1 or matches[0].decorator_list:
        raise RuntimeError("unexpected V1 roller planner")
    module = ast.Module(body=matches, type_ignores=[])
    namespace = {"__name__": "nx_bootstrap.nx_ext", "__file__": str(source)}
    exec(compile(module, str(source), "exec", dont_inherit=True), namespace)

    # The planner performs the same absolute import at call time.
    base = root / "third_party/nx12bridge/src"
    sys.path.insert(0, str(base))
    try:
        from nx_mcp import runtime
    finally:
        sys.path.pop(0)
    if Path(runtime.__file__).resolve() != base / "nx_mcp/runtime.py":
        raise RuntimeError("unexpected V1 runtime origin")
    return namespace[_FUNCTION], runtime.NXToolError


def call(arguments: dict) -> dict:
    """Only V1 argument errors become tool errors. Missing source must fail loudly."""
    planner, error_type = _load(_root())
    try:
        try:
            if type(arguments) is not dict:
                raise TypeError
            inspect.signature(planner).bind(None, **arguments)
        except TypeError:
            raise error_type("NX_INVALID_ARGUMENT", "Invalid roller planner arguments.") from None
        result = planner(None, **arguments)
    except error_type as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message}}
    return {"ok": True, "result": result}
