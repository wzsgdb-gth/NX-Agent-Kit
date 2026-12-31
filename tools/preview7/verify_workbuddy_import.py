"""Private NX + MCP roundtrip. Use the freshly exported STEP for two import workflows."""
import argparse
import json
from pathlib import Path
import sys

IMPORT = r"""
    original_source = source
    imports = []
    for immediate in (False, True):
        source = workspace / ("direct.prt" if immediate else "later.prt")
        perform("new")
        params = dict(path=step.name, digest=digest, fit=not immediate,
                      save_to=source.name if immediate else None)
        job = dict(op="workshop", kind="import_bound", params=params, snapshot=None)

        def fixed_import(candidate):
            return (candidate == job and tasks.workspace() == workspace
                    and not list(sole().Bodies) and not source.exists()
                    and workshop.step_digest(step) == digest)

        run_staged(folder, len(steps), job, fixed_import, session)
        steps.append("import_bound")
        if source.exists() != immediate:
            raise RuntimeError("unexpected save policy")
        imported = measured()
        if not immediate:
            perform("save")
        first = workshop._export_source(NXOpen, session, workspace)[2]
        perform("close")
        perform("open")
        restored = measured()
        if (workshop._export_source(NXOpen, session, workspace)[2] != first
                or workshop.step_digest(step) != digest):
            raise RuntimeError("source changed during import")
        perform("close")
        imports.append(dict(saved_on_import=immediate, before_close=imported,
                            reopened=restored, sha256=first[1]))
    source = original_source
"""


def once(text, before, after):
    if text.count(before) != 1:
        raise ValueError("unexpected cycle template")
    return text.replace(before, after)


class Imports:
    operation_index = 9
    pre_ops = ("new", "import_bound", "save", "close", "open", "close",
               "new", "import_bound", "close", "open")
    kind = "close"

    def configure(self, args, calls, extra):
        if len(calls) != 9:
            raise ValueError("unexpected initial sequence")
        for immediate in (False, True):
            name = "direct.prt" if immediate else "later.prt"
            calls.append(("nx_create_part", dict(path=name)))
            kw = dict(path="cycle.step")
            if immediate:
                kw.update(save_to=name, fit=False)
            calls.append(("nx_import", kw))
            if not immediate:
                calls.append(("nx_save_part", {}))
            calls.extend([("nx_close_part", dict(save=False)), ("nx_open_part", dict(path=name)),
                          ("nx_close_part", dict(save=False))])

    def initial(self, tools):
        return tools

    def journal(self, text):
        text = once(text, '        binding = tasks.file_binding(dict(op="save", path="cycle.prt"))',
                    '''        name = "cycle.prt" if index < 9 else "later.prt" if index < 15 else "direct.prt"
        if index == 16:
            wanted["track_file"] = True
        binding = tasks.file_binding(dict(op="save", path=name))''')
        text = once(text, 'dict(name="cycle.prt", binding=binding', 'dict(name=name, binding=binding')
        text = once(text, "    return dict(operations=steps,",
                    IMPORT + "    return dict(imports=imports, operations=steps,")
        # The NX UF bounding box for translated STEP planes can include 0.0025 mm padding.
        return once(text, "math.isclose(a, b, abs_tol=0.001)",
                    "math.isclose(a, b, abs_tol=0.005 if source.name != 'cycle.prt' else 0.001)")


def run(package, root):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import verify_file_cycle as cycle
    import verify_step_roundtrip as step

    def readback(capture, v2, install, source, digest):
        return step.readback(capture, v2, install, source, digest, reference=False)

    row = cycle.run(package, root, session=True, integrated=True, edit=Imports(), step_check=readback)
    if (row["verified_session_receipts"] != 20 or row["mcp_status_pairs"] != 20
            or not row["step_reopen"]["step_unchanged"]
            or [item["saved_on_import"] for item in row["imports"]] != [False, True]):
        raise RuntimeError("incomplete import verification")
    return dict(row, foreground_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
