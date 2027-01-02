# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""One reviewed compound recipe on a new unsaved NX part, Python 3.7+.

The trusted Journal owns task generation, consent, single-use dispatch,
expiry and the package binding. It must never take callbacks, a module
directory or the expected binding from the model request.
"""
import builtins
import hashlib
import importlib.machinery
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from types import SimpleNamespace


SOURCES = ("live_compound776", "solid_ops", "production", "box_journal",
           "task_journal", "background_shapes", "compound69", "feature_plan",
           "outline776", "section776", "loft776", "path_sweep776", "spring776", "sketch703", "constrained776",
           "thread_ops776", "profile_ops776", "helix_ops776", "internal_thread776",
           "shell_ops776", "draft_ops776", "blend_ops776", "face_blend776")
_STD = ("math", "sys", "os", "pathlib", "hashlib", "json", "re", "contextlib",
        "contextvars", "secrets", "time", "struct", "tempfile")
_HERE = Path(__file__).absolute().parent


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _directory(path):
    _require(path.is_absolute() and ".." not in path.parts
             and not str(path).startswith(("\\", "//")), "local folder required")
    for folder in (*reversed(path.parents), path):
        info = folder.lstat()
        _require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0)
                 & 0x400, "redirected folder")
    _require(path.resolve() == path, "unexpected folder")


def _snapshot():
    _directory(_HERE)
    digest = hashlib.sha256()
    sources = {}
    for key in SOURCES:
        path = _HERE / (key + ".py")
        info = path.lstat()
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                 and not getattr(info, "st_file_attributes", 0) & 0x400
                 and 0 < info.st_size <= 524288, "untrusted component")
        with path.open("rb") as stream:
            _require(os.path.samestat(info, os.fstat(stream.fileno())), "component changed")
            raw = stream.read(info.st_size+1)
        _require(len(raw) == info.st_size, "component changed")
        sources[key] = raw
        digest.update(key.encode("ascii")+b"\0"+hashlib.sha256(raw).digest())
    return digest.hexdigest(), sources


def binding():
    return _snapshot()[0]


def _engine(expected):
    """Use only this immutable source snapshot, never NX's stale module cache.

    A private import table also serves the fixed sibling imports performed by
    background_shapes and task_journal. No process-global importer changes.
    """
    actual, sources = _snapshot()
    _require(type(expected) is str and expected == actual, "engine changed")
    modules = {}

    class Source(importlib.machinery.SourceFileLoader):
        def get_code(self, fullname):
            return self.source_to_code(sources[self.name], self.path)

        def exec_module(self, module):
            module.__builtins__ = dict(vars(builtins), __import__=local_import)
            super().exec_module(module)

    def spec_for(alias, path):
        path = Path(path)
        key = path.stem
        _require(key in sources and key != "live_compound776"
                 and path == _HERE / (key+".py"), "not a reviewed component")
        return importlib.util.spec_from_file_location(key, str(path), loader=Source(key, str(path)))

    private = SimpleNamespace(util=SimpleNamespace(spec_from_file_location=spec_for,
                                                   module_from_spec=importlib.util.module_from_spec))

    def local_import(name, globals=None, locals=None, fromlist=(), level=0):
        if not level and name in _STD:
            return builtins.__import__(name, globals, locals, fromlist, level)
        if not level and name == "importlib.util":
            return private
        _require(not level and name in sources and name != "live_compound776", "untrusted import")
        if name not in modules:
            spec = spec_for(name, _HERE / (name+".py"))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            modules[name] = module
        return modules[name]

    return local_import("compound69"), local_import("background_shapes")


def _data(params):
    pending, budget = [(params, 0)], 28000
    while pending:
        item, depth = pending.pop()
        budget -= 1
        _require(depth <= 12 and budget >= 0, "oversized plan")
        if type(item) in (dict, list):
            _require(len(item) <= 256, "oversized fields")
            if type(item) is dict:
                _require(all(type(k) is str and re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,47}", k)
                             for k in item), "invalid field")
                item = item.values()
            pending.extend((child, depth+1) for child in item)
        elif type(item) is str:
            _require(len(item) <= 128, "oversized label")
            budget -= len(item)
        else:
            _require(type(item) is bool or
                     (type(item) in (int, float) and abs(item) <= 1e17), "invalid value")


# Closed *expanded* operations. Grid and circle compile to individual holes.
# New engine features need explicit live approval before review or display.
_NATIVE_BASE = ("constrained_profile", "section_loft", "path_sweep", "spring")
_NATIVE_NEXT = ("profile_hole", "symbolic_thread", "native_shell", "face_draft")
_NATIVE_FINAL = ("native_variable_blend", "native_face_blend", "detailed_thread")
_SOLIDS = ("box", "cylinder", "cone", "sphere")


def allowed_step(op, index, count):
    if type(op) is not str or not 1 <= index <= count <= 128:
        return False
    if count == 1:
        return op in _NATIVE_BASE + ("section_prism",)
    if op in _SOLIDS + ("section_prism",):
        return True
    if index == 1:
        return op in _NATIVE_BASE + ("extrude", "revolve")
    return (op in _NATIVE_NEXT + ("hole", "fillet", "chamfer")
            or (index == count and op in _NATIVE_FINAL))


def _prepare(params, source_binding):
    _require(type(params) is dict and set(params) == {"steps", "expected_mm3"}
             and type(params["steps"]) is list and 1 <= len(params["steps"]) <= 128,
             "expected compound params")
    _data(params)
    encoded = json.dumps(params, sort_keys=True, allow_nan=False).encode("ascii")
    _require(len(encoded) <= 28000, "oversized plan")
    isolated = json.loads(encoded.decode("ascii"))
    for row in isolated["steps"]:
        _require(type(row) is dict and type(row.get("op")) is str
                 and row["op"] not in ("prism", "arc_extrude", "freeform"),
                 "unsupported live operation")
    compound, shapes = _engine(source_binding)
    job, cuts, volume = compound.compile_plan(shapes.ops, shapes.profile_recipe, isolated)
    _require(not cuts and job["op"] == "compound" and 1 <= len(job["steps"]) <= 128,
             "unexpected compiled plan")
    _require(all(allowed_step(step["op"], i, len(job["steps"]))
                 for i, step in enumerate(job["steps"], 1)), "unsupported compiled operation")
    digest = hashlib.sha256(source_binding.encode("ascii")+b"\0"+encoded).hexdigest()
    summary = dict(digest=digest, operations=len(job["steps"]), expected_mm3=volume)
    return summary, compound, shapes, job


def review(params, binding):
    """Review the exact data that will be recompiled after user confirmation."""
    return _prepare(params, binding)[0]


def _target(task_id):
    _require(type(task_id) is str and re.fullmatch("[0-9a-f]{32}", task_id), "invalid task")
    root = Path.home() / ".nxak-v2"
    _directory(root)
    return root / ("NXAK_Compound_"+task_id+".prt")


def _absent(target):
    _directory(target.parent)
    try:
        target.lstat()
    except FileNotFoundError:
        return
    raise ValueError("target exists")


def _active(nx, session, part, tag, target):
    _absent(target)
    _require(session.Parts.Work.Tag == tag == part.Tag == session.Parts.Display.Tag
             and part.PartUnits == nx.BasePart.Units.Millimeters
             and part.FullPath and Path(part.FullPath) == target
             and not part.ComponentAssembly.RootComponent, "work part changed")


def _inventory(part):
    # Include non-solid leftovers, e.g. a failed sketch or an expression.
    return tuple(tuple(sorted(item.Tag for item in collection)) for collection in
                 (part.Bodies, part.Features, part.Curves, part.Sketches, part.Expressions, part.Points))


def _verify_final(compound, nx, session, steps, check):
    # Validate native intent on the final unsaved body, including features
    # created before a later Boolean. No save/reopen evidence is implied.
    for index, step in enumerate(steps, 1):
        op = step["op"]
        if op not in compound.NATIVE_OPS:
            continue
        try:
            check()
            module = compound._native(op, step["params"])
            options = {"check_volume": len(steps) == 1} if op in compound.BASE_OPS else {}
            proof = module.verify(nx, session, step["params"], **options)
            _require(type(proof) is dict and proof.get("verified") is True, "missing native proof")
            check()
        except Exception as exc:
            error = RuntimeError("final native check failed")
            error.step_index = index
            raise error from exc


def execute(nx, session, params, reviewed_digest, task_id, binding, guard, progress):
    """Called on the NX thread after a single, matching interactive approval."""
    record = dict(state="failed", retry_allowed=False, completed_steps=0)
    mark = None
    try:
        _require(callable(guard) and callable(progress), "missing controls")
        summary, compound, shapes, job = _prepare(params, binding)
        _require(type(reviewed_digest) is str and reviewed_digest == summary["digest"],
                 "plan changed")
        record.update(summary)
        target = _target(task_id)
        _absent(target)
        _require(guard() is not False, "expired")
        record["state"] = "rollback_uncertain"
        part = session.Parts.NewDisplay(str(target), nx.Part.Units.Millimeters)
        tag = part.Tag

        def check():
            _require(guard() is not False, "expired")
            _active(nx, session, part, tag, target)

        def notify(index, op, volume):
            check()
            _require(index == record["completed_steps"]+1, "invalid step")
            record["completed_steps"] = index
            progress(index, op, volume)
            check()

        check()
        before = _inventory(part)
        _require(not any(before[:4]), "expected empty part")
        mark = session.SetUndoMark(nx.Session.MarkVisibility.Visible, "NXAK Compound")
        _require(mark is not None, "missing undo mark")
        actual = compound.execute(shapes.ops, shapes.journal, nx, session, job,
                                  summary["expected_mm3"], progress=notify, guard=check)
        check()
        _verify_final(compound, nx, session, job["steps"], check)
        body, = list(part.Bodies)
        features = sum(1 for _ in part.Features)
        _require(body.IsSolidBody and features > 0 and record["completed_steps"] == summary["operations"]
                 and math.isfinite(actual) and actual > 0, "incomplete compound")
        measured = compound.measure_body(shapes.ops, nx.UF.UFSession.GetUFSession(), body, job)
        _require(compound._same(measured["volume_mm3"], actual), "final measurement changed")
        check()
        record.update(state="completed", solid_count=1, feature_count=features,
                      volume_mm3=measured["volume_mm3"], bounds_mm=measured["bounds_mm"])
    except (Exception, KeyboardInterrupt) as exc:
        record.update(error=type(exc).__name__, step_index=getattr(exc, "step_index", None))
        if mark is not None:
            # Expiry disallows further work, not rollback on our own still-active part.
            try:
                _active(nx, session, part, tag, target)
                session.UndoToMark(mark, None)
                _active(nx, session, part, tag, target)
                if _inventory(part) == before:
                    record["state"] = "rolled_back"
            except (Exception, KeyboardInterrupt):
                pass
    return record
