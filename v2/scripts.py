"""Translate a small Python call syntax to reviewed V2 operations, never eval."""

import ast

from production_tools import submit
from task_journal import task_status


def parse(code):
    if not 1 <= len(code) <= 4096:
        raise ValueError("expected 1..4096 characters")
    try:
        rows = ast.parse(code).body
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("invalid call syntax") from exc
    if not 1 <= len(rows) <= 12:
        raise ValueError("use 1..12 calls")
    ops = []
    for row in rows:
        if not isinstance(row, ast.Expr) or not isinstance(row.value, ast.Call):
            raise TypeError("only fixed modeling calls allowed")
        call = row.value
        if (
            not isinstance(call.func, ast.Name)
            or call.func.id
            not in ("box", "sphere", "cylinder", "cone", "shaft", "tube", "vpulley")
            or call.args
        ):
            raise ValueError("use an allowed shape with named literal arguments")
        params = {}
        for arg in call.keywords:
            if not arg.arg or arg.arg in params:
                raise ValueError("invalid keyword")
            for node in ast.walk(arg.value):
                if not isinstance(
                    node,
                    (
                        ast.List,
                        ast.Dict,
                        ast.Constant,
                        ast.UnaryOp,
                        ast.USub,
                        ast.UAdd,
                        ast.Load,
                    ),
                ):
                    raise TypeError("only literal parameters allowed")
                if isinstance(node, ast.Dict):
                    names = [
                        k.value
                        for k in node.keys
                        if isinstance(k, ast.Constant) and isinstance(k.value, str)
                    ]
                    if len(set(names)) != len(node.keys):
                        raise ValueError("use distinct string keys")
            params[arg.arg] = ast.literal_eval(arg.value)
        ops.append({"op": call.func.id, "params": params})
    return ops


def register(server):
    @server.tool()
    def nx_script_execute(code: str, expected_work_part_tag: str) -> dict[str, object]:
        """Stage 1..12 literal shape calls for task_journal.py review. No general Python. Example sphere(d=6,center=[0,0,0])."""
        result = submit("script", {"ops": parse(code), "part": expected_work_part_tag})
        return {**result, "run_id": result["task_id"]}

    @server.tool()
    def nx_gui_script(code: str, expected_work_part_tag: str) -> dict[str, object]:
        """Stage the same restricted shape calls for interactive NX approval. No UI automation."""
        return nx_script_execute(code, expected_work_part_tag)

    @server.tool()
    def nx_exec(code: str, expected_work_part_tag: str) -> dict[str, object]:
        """Stage restricted modeling calls only. No arbitrary code or automatic execution."""
        return nx_script_execute(code, expected_work_part_tag)

    @server.tool()
    def nx_script_report(run_id: str) -> dict[str, object]:
        """Read V2 task receipt and failed step, without running anything."""
        return {**task_status(run_id), "run_id": run_id}
