"""Development only. Check one trusted MVP-001.1 runtime on a saved metric fixture.

Only selected V1 definitions are staged. NXOpenExecutor is constructed without
its command handlers, with an explicit version placeholder. Its actual status,
object registry, listing, and body check code run in the same NX session.
This does not test the MCP transport, protocol negotiation or loader backend.
"""
import argparse
import ast
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

V2 = Path(__file__).resolve().parents[2] / "v2"
sys.path.insert(0, str(V2))
import solid_capture as capture

files = capture.files


def definitions(path, names, methods=None):
    files._regular(path)
    tree = ast.parse(path.read_bytes(), filename=str(path))
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    if len(nodes) != len(names) or {n.name for n in nodes} != names:
        raise ValueError("unexpected V1 definitions")
    if methods:
        cls, = nodes
        cls.body = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in methods]
        if len(cls.body) != len(methods) or {n.name for n in cls.body} != methods:
            raise ValueError("unexpected V1 methods")
    return "\n".join(ast.unparse(n) for n in nodes) + "\n"


def stage(runtime, folder):
    lib = runtime / "third_party/nx12bridge/src/nx_mcp"
    target = folder / "nx_mcp"
    target.mkdir()
    (target / "__init__.py").touch(exist_ok=False)
    # Avoid importing typing.Literal in the NX 1872 Python 3.7 interpreter.
    header = "from __future__ import annotations\nfrom dataclasses import dataclass, asdict\n"
    types = header + definitions(lib / "runtime.py", {"ObjectRef", "NXToolError"})
    bridge = lib / "bridge.py"
    files._regular(bridge)
    constants = [n.value for n in ast.parse(bridge.read_bytes()).body
                 if isinstance(n, ast.Assign) and len(n.targets) == 1 and
                 getattr(n.targets[0], "id", None) == "BRIDGE_PROTOCOL_VERSION"]
    protocol, = map(ast.literal_eval, constants)
    if type(protocol) is not int:
        raise ValueError("unexpected bridge protocol")
    body = (header + "from uuid import uuid4\nfrom nx_mcp.runtime import ObjectRef, NXToolError\n"
            + "import NXOpen\nBRIDGE_PROTOCOL_VERSION = " + str(protocol) + "\n"
            + definitions(bridge, {"_ObjectEntry", "ObjectRegistry"})
            + definitions(lib / "nx_bridge.py", {"NXOpenExecutor"},
                          {"_work_part", "_name", "_part_id", "_reference", "_status", "_list_objects"})
            + definitions(runtime / "src/nx_bootstrap/nx_ext.py", {"_ufsession", "_nx_check_body"}))
    for path, code in ((target / "runtime.py", types), (folder / "baseline.py", body)):
        ast.parse(code, feature_version=(3, 7))
        with path.open("x", encoding="utf8") as stream:
            stream.write(code)
    for src in (V2 / "solid_journal.py", V2.parent / "tools/preview2/measure_journal.py"):
        capture._copy(src, folder / src.name)
    journal = folder / "read_v1.py"
    with journal.open("x", encoding="utf8") as stream:
        stream.write(JOURNAL)
    return journal


JOURNAL = """
import os, sys, json
from pathlib import Path
folder = Path(__file__).resolve().parent
sys.path.insert(0, str(folder))
import NXOpen
import NXOpen.UF
import solid_journal
import measure_journal
import baseline

source = folder / "input.prt"
solid_journal._check_input(source, os.environ["NXAK_PRT_HASH"])
session = NXOpen.Session.GetSession()
policy = measure_journal.no_components_value(NXOpen.LoadOptions.LoadComponents, os.environ["NXAK_LOAD_ENUM"])
part = solid_journal._open(session.Parts, source, policy, NXOpen.BasePart.Units.Millimeters)
executor = object.__new__(baseline.NXOpenExecutor)
executor.session = session
executor.nx_version = "fixture"
executor.objects = baseline.ObjectRegistry()
status = executor._status()
part_id = executor._part_id(part)
if status["connected"] is not True or status["active_part"]["part_id"] != part_id:
    raise ValueError("active part mismatch")
listing = executor._list_objects("Bodies", "body")
refs = listing["objects"]
bodies = list(part.Bodies)
if len(refs) != len(bodies) or len(refs) > 32 or len({r["id"] for r in refs}) != len(refs):
    raise ValueError("unexpected body count or duplicate references")
rows = []
for ref, body in zip(refs, bodies):
    if (ref["kind"] != "body" or ref["part_id"] != part_id or not body.IsSolidBody or
            executor.objects.resolve(ref["id"], expected_kind="body", part_id=part_id).Tag != body.Tag):
        raise ValueError("body reference mismatch")
    rows.append(dict(baseline._nx_check_body(executor, ref["id"]), name=ref["name"]))
if executor._status() != status or executor._list_objects("Bodies", "body") != listing:
    raise ValueError("part or references changed")
with (folder / "result.json").open("x", encoding="utf8") as stream:
    json.dump(dict(count=len(rows), bodies=rows), stream, allow_nan=False)
"""


def validate(result):
    if (set(result) != {"count", "bodies"} or type(result["bodies"]) is not list
            or type(result["count"]) is not int or not 0 <= result["count"] == len(result["bodies"]) <= 32):
        raise ValueError("invalid body count")
    for row in result["bodies"]:
        if (set(row) != {"name", "volume_mm3", "area_mm2", "bbox_mm", "size_mm", "face_count",
                         "edge_count", "expected_volume_mm3", "volume_matches", "scope"}
                or row["scope"] != "mass_and_bounds_only_not_feature_health"
                or row["expected_volume_mm3"] is not None or row["volume_matches"] is not None
                or type(row["name"]) is not str or type(row["face_count"]) is not int
                or type(row["edge_count"]) is not int or row["face_count"] < 1 or row["edge_count"] < 0
                or type(row["bbox_mm"]) is not list or len(row["bbox_mm"]) != 6
                or type(row["size_mm"]) is not list or len(row["size_mm"]) != 3
                or any(type(x) not in (int, float) or not math.isfinite(x)
                       for x in [row["area_mm2"], row["volume_mm3"], *row["bbox_mm"], *row["size_mm"]])
                or min(row["volume_mm3"], row["area_mm2"], *row["size_mm"]) <= 0):
            raise ValueError("invalid measurement")
    return result


def run(runtime, root, part):
    files._local(runtime)
    if part.suffix.lower() != ".prt":
        raise ValueError("expected trusted metric PRT")
    identity = files._snapshot(part)
    runner, stamp = files._runner_stamp(root)
    with TemporaryDirectory(prefix="nxak-v1-read-") as tmp:
        folder = Path(tmp).resolve()
        src = folder / "input.prt"
        capture._copy(part, src)
        copied = files._snapshot(src)
        journal = stage(runtime, folder)
        env = capture.nx_process.environment(root, folder)
        env.update(NXAK_LOAD_ENUM=files.load_enum(root), NXAK_PRT_HASH=identity[-1])

        def unchanged():
            if (copied[-1] != identity[-1] or files._snapshot(src) != copied or
                    files._snapshot(part) != identity or files._runner_stamp(root) != (runner, stamp)):
                raise ValueError("input changed")

        unchanged()
        subprocess.run([str(runner), str(journal)], cwd=folder, env=env, check=True, timeout=120,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        unchanged()
        output = folder / "result.json"
        if files._regular(output).st_size > capture.LIMIT:
            raise ValueError("oversize report")
        return validate(json.loads(output.read_bytes(), object_pairs_hook=files._unique))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for field in ("runtime", "root", "part"):
        parser.add_argument("--" + field, required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.runtime, args.root, args.part), allow_nan=False))
    except Exception as exc:
        parser.exit(2, "Unverified V1 baseline: " + type(exc).__name__ + "\n")
