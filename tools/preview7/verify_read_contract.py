"""Developer-only offline comparison of two trusted NX source trees.

Uses executor and Journal functions directly, without NX, transport or MCP wrappers.
Run with python -I -S -B verify_read_contract.py --runtime ... --package ...
"""
import argparse
import os
import json
from pathlib import Path
import sys
from types import SimpleNamespace


def require(condition, check):
    if not condition:
        raise ValueError(check)


def verify(runtime, package):
    legacy = runtime / "third_party/nx12bridge/src"
    current = package / "v2"
    sys.path[:0] = [str(legacy), str(current)]
    try:
        from nx_mcp import nx_bridge
        from nx_mcp.runtime import NXToolError
        import nxak2_journal
        import solid_ops
    finally:
        del sys.path[:2]
    for module, path in ((nx_bridge, legacy / "nx_mcp/nx_bridge.py"),
                         (nxak2_journal, current / "nxak2_journal.py"),
                         (solid_ops, current / "solid_ops.py")):
        require(Path(module.__file__).resolve() == path, "unexpected module")

    session = SimpleNamespace(Parts=SimpleNamespace(Work=None))
    executor = nx_bridge.NXOpenExecutor(session, None, "simulated", None)

    def query(method):
        first = executor.execute(method, {})
        second = nxak2_journal.inspect_session(session, method)
        require(first == executor.execute(method, {}), "V1 repeated query")
        require(second == nxak2_journal.inspect_session(session, method), "V2 repeated query")
        return first, second

    def status(part):
        first, second = query("nx_status")
        require(first["connected"] is True and first["nx_version"] == "simulated"
                and first["bridge_protocol"] == 1, "legacy status")
        require(second == {"connected": True, "work_part": part is not None,
                           "work_pid": os.getpid(), "work_id": str(part.Tag) if part is not None else None}
                and second["work_part"] is (part is not None), "native status")
        ref = first["active_part"]
        if part is None:
            require(ref is None, "no active part")
        else:
            require(ref["kind"] == "part" and ref["name"] == part.Name and
                    executor.objects.resolve(ref["id"], expected_kind="part") is part,
                    "active part reference")

    status(None)
    try:
        executor.execute("nx_list_bodies", {})
    except NXToolError as exc:
        require(exc.code == "NX_NO_WORK_PART", "legacy no work part")
    else:
        raise ValueError("legacy accepted missing part")
    try:
        nxak2_journal.inspect_session(session, "nx_list_bodies")
    except RuntimeError as exc:
        require(str(exc) == "no work part", "native no work part")
    else:
        raise ValueError("native accepted missing part")

    counts = []
    for count in (0, 1, 50, 51):
        bodies = [SimpleNamespace(Tag=100+i, Name="body" + str(i)) for i in range(count)]
        if count == 1:
            bodies[0].Name = "test\n" + "长" * 40
        part = SimpleNamespace(Tag=count+1, Name="example", Bodies=bodies)
        session.Parts.Work = part
        status(part)
        first, second = query("nx_list_bodies")
        old, new = first["objects"], second["objects"]
        require(len(old) == count and len(new) == min(count, 50), "body count")
        require(second["status"] == ("partial" if count > 50 else "success"), "list status")
        require(len({r["id"] for r in old}) == count, "duplicate id")
        for body, ref in zip(bodies, old, strict=True):
            require(ref["name"] == body.Name and ref["part_id"] == "part_" + str(part.Tag)
                    and executor.objects.resolve(ref["id"], expected_kind="body",
                                                 part_id=ref["part_id"]) is body, "V1 identity")
        for body, ref, row in zip(bodies[:50], old[:50], new, strict=True):
            require(row["kind"] == "body" and row["part_id"] == str(part.Tag)
                    and solid_ops.tag(row["id"]) == str(body.Tag), "V2 identity")
            expected = "test" + "长" * 28 if count == 1 else body.Name
            require(row["name"] == expected, "V2 name handling")
            try:
                executor.objects.resolve(row["id"], expected_kind="body")
            except NXToolError as exc:
                require(exc.code == "NX_OBJECT_NOT_FOUND", "V1 foreign reference")
            else:
                raise ValueError("V1 accepted V2 tag")
            try:
                solid_ops.tag(ref["id"])
            except ValueError:
                pass
            else:
                raise ValueError("V2 accepted V1 reference")
        counts.append(dict(v1=len(old), v2=len(new), v2_status=second["status"]))
    return dict(status="verified_expected_differences", scope="simulated_session",
                tools=["nx_status", "nx_list_bodies"], nx_started=False, mcp_verified=False,
                cutover_allowed=False, references_interchangeable=False, repeated_queries=True,
                work_part_presence_matched=True, status_fields_differ=True, missing_part_errors_differ=True,
                name_filter_and_limit_verified=True, body_counts=counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.runtime.resolve(strict=True), args.package.resolve(strict=True))))
    except Exception as exc:
        print(json.dumps(dict(scope="simulated_session", status="unverified",
                              error_type=type(exc).__name__, cutover_allowed=False)))
        sys.exit(2)
