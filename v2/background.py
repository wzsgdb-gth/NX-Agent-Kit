"""Optional isolated solid task, launched only from an explicitly configured root."""

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Literal

import background_shapes as shapes
import compound69
import nx_process
import runtime774


Shape = Literal[
    "box",
    "sphere",
    "cylinder",
    "cone",
    "shaft",
    "tube",
    "vpulley",
    "keyed_pulley",
    "flange",
    "plate",
    "array_plate",
    "extrude",
    "revolve",
    "arc_extrude",
    "compound",
    "parametric",
    "native_hub",
    "native_shaft",
    "native_sketch",
    "native_bearing",
    "native_pattern",
    "native_nodes",
    "native_edit",
    "surface_patch",
    "face_offset",
    "heal_hole",
    "surface_thicken",
    "surface_trim",
    "surface_sew",
]

_home = None


def select_home(path):
    """Local launch option only. Keep NX's real Windows profile intact."""
    global _home
    from resident import candidates
    candidates._local(path)
    if (not path.is_absolute() or path.resolve(strict=True) != path or path == path.parent
            or not str(path).isascii() or _home is not None):
        raise ValueError("expected a fixed local ASCII job home")
    _home = path


def job_home():
    return _home if _home is not None else Path.home()


def folder(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("invalid task id")
    base = job_home() / ".nxak-v2" / "jobs"
    path = base / key
    if path.resolve() != path.absolute():
        raise ValueError("redirected job folder")
    return path


def runner(root):
    if not root:
        raise ValueError("configure a trusted --root first")
    root = Path(root).resolve()
    return nx_process.runner(root)


def runner_binding(exe):
    # The same executable bytes in the other layout are a different target.
    before = exe.stat()
    with exe.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    after = exe.stat()
    if (not os.path.samestat(before, after) or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns or runner(exe.parent.parent) != exe):
        raise ValueError("journal runner changed")
    # A queued request must not change execution channel when the installation changes.
    runtime = runtime774.detect(exe.parent.parent)
    binding = json.dumps(runtime, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(os.fsencode(os.path.normcase(str(exe))) + digest.encode() + binding).hexdigest()


def _channel(root, shape, engine="auto"):
    report = runtime774.select(root, shape)
    if engine == "python":
        if not report["python_candidate"]:
            raise ValueError("Python is unavailable for this installation or shape")
        return "python"
    if engine == "csharp":
        if shape not in report["csharp_shapes"] or not report["channel"]:
            raise ValueError("C# requires a managed NX runner and a supported shape")
        return "csharp"
    if engine != "auto" or report["channel"] not in ("python", "csharp"):
        raise ValueError("NX runtime unavailable for this shape: " + report["reason"])
    return report["channel"]


def _check_csharp(receipt, expected):
    if receipt.get("channel") != "csharp" or receipt.get("reopened") is not True:
        raise ValueError("C# reopen verification missing")
    shapes.verify_volume(receipt["volume_mm3"], expected)


def artifact(path, filename):
    out = path / filename
    if out.is_symlink() or not out.is_file():
        raise ValueError("missing or unsafe artifact")
    before = out.stat()
    if not before.st_size or before.st_nlink != 1:
        raise ValueError("missing or unsafe artifact")
    with out.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    after = out.stat()
    if (
        out.is_symlink()
        or not os.path.samestat(before, after)
        or before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or after.st_nlink != 1
    ):
        raise ValueError("artifact changed during verification")
    return digest


def _extended(plan):
    return bool(plan and plan.get("op") == "compound" and
                any(row["op"] in compound69.PYTHON_OPS for row in plan["steps"]))


def _block_channel(path, record, receipt):
    # A missing channel must not downgrade a measured block to a legacy one.
    channel = record.get("channel")
    python_proof = (os.path.lexists(path / "reopened.json") or
                    any(k in record for k in ("reopened_mm3", "expected_mm3", "bounds_mm", "reopened")))
    managed = ("channel" in receipt or "reopened" in receipt or os.path.lexists(path / "csharp.json"))
    measured = python_proof or managed or "volume_mm3" in receipt or "volume_mm3" in record
    if not measured:
        if channel not in (None, "python"):
            raise ValueError("unknown legacy block channel")
        return None
    required = "csharp" if managed else "python"
    if (channel != required or "artifact_sha256" not in record or (managed and python_proof)
            or not _same_json(record.get("volume_mm3"), receipt.get("volume_mm3"))
            or type(record.get("volume_mm3")) not in (int, float)):
        raise ValueError("missing or conflicting block verification")
    return required


def _block_proof(path, data, sha, receipt):
    import math
    proof = shapes.read_json(path / "reopened.json")
    row = proof.get("block")
    if (set(proof) != {"sha256", "request_digest", "block"} or type(row) is not dict
            or set(row) != {"bounds_mm", "volume_mm3", "area_mm2", "face_count", "edge_count"}
            or set(receipt) != {"request", "volume_mm3"}
            or proof["sha256"] != sha or proof["request_digest"] != shapes.digest(data)
            or shapes.digest(receipt["request"]) != proof["request_digest"]
            or shapes.digest(shapes.read_json(path / "request.json")) != proof["request_digest"]):
        raise ValueError("invalid block binding")
    length, width, height = (data[k] for k in ("l", "w", "h"))
    volume = length * width * height
    area = 2 * (length * width + length * height + width * height)
    bounds = row["bounds_mm"]
    if (type(row["face_count"]) is not int or row["face_count"] != 6
            or type(row["edge_count"]) is not int or row["edge_count"] != 12
            or type(bounds) is not list or len(bounds) != 6
            or any(type(a) not in (int, float) or not math.isclose(a, b, rel_tol=0, abs_tol=.0001)
                   for a, b in zip(bounds, [0, 0, 0, length, width, height]))
            or type(row["area_mm2"]) not in (int, float)
            or not compound69._same(row["area_mm2"], area)
            or any(type(v) not in (int, float) or not compound69._same(v, volume)
                   for v in (receipt["volume_mm3"], row["volume_mm3"]))
            or not compound69._same(row["volume_mm3"], receipt["volume_mm3"])):
        raise ValueError("invalid block evidence")
    return dict(reopened=True, reopened_mm3=row["volume_mm3"], volume_mm3=receipt["volume_mm3"],
                expected_mm3=volume, bounds_mm=bounds)


def _direct_proof(params, receipt, digest):
    import edit703
    import math
    if "heal" in params:
        p = edit703.direct_spec(params, "heal")
        proof = receipt["heal"]
        if (receipt["edited_sha256"] != digest or digest == params["source_sha256"]
                or set(proof) != {"verified","native_type","hole_removed","depth","diameter","volume_mm3","after_mm3"}
                or proof["native_type"] != "DELETE FACE" or proof["verified"] is not True
                or proof["hole_removed"] is not True
                or any(type(proof[k]) not in (int,float) or proof[k] != p[k] for k in ("depth","diameter"))
                or any(type(proof[k]) not in (int,float) or proof[k] != receipt["volume_mm3"]
                       for k in ("volume_mm3","after_mm3"))
                or not math.isclose(proof["volume_mm3"], p["after_mm3"], rel_tol=1e-6)):
            raise ValueError("invalid reopened hole repair")
        return dict(reopened=True, heal=proof)
    p = edit703.direct_spec(params, "offset")
    proof = receipt["offset"]
    point = [x+n*p["distance"] for x,n in zip(p["point"],p["normal"])]
    if (receipt["edited_sha256"] != digest or digest == params["source_sha256"]
            or set(proof) != {"verified","native_type","point","normal","distance_mm","volume_mm3","after_mm3"}
            or proof["native_type"] != "OFFSET" or proof["verified"] is not True
            or shapes.digest(proof["normal"]) != shapes.digest(p["normal"])
            or shapes.digest(proof["point"]) != shapes.digest(point)
            or type(proof["distance_mm"]) not in (int,float)
            or not math.isclose(proof["distance_mm"], p["distance"], abs_tol=.0001)
            or any(type(proof[k]) not in (int,float) or proof[k] != receipt["volume_mm3"]
                   for k in ("volume_mm3","after_mm3"))
            or not math.isclose(proof["volume_mm3"], p["after_mm3"], rel_tol=1e-6)):
        raise ValueError("invalid reopened offset")
    return dict(reopened=True, offset=proof)


def _sheet_proof(path, request, sha, receipt):
    import surface776
    evidence = shapes.read_json(path / "reopened.json")
    if evidence.get("sha256") != sha or evidence.get("request_digest") != shapes.digest(request):
        raise ValueError("changed surface binding")
    if request["shape"] in ("surface_thicken", "surface_sew"):
        if request["shape"] == "surface_sew":
            import sew776 as verifier
        else:
            import thicken776 as verifier
        first = verifier.check_report(request["params"], receipt["surface"])
        report = verifier.check_report(request["params"], evidence["surface"])
        if (first["volume_mm3"] != receipt["volume_mm3"] or
                not compound69._same(report["volume_mm3"], first["volume_mm3"])):
            raise ValueError("surface solid volume changed")
        return dict(surface=report, reopened=True, channel="python")
    if "volume_mm3" in receipt:
        raise ValueError("missing or changed sheet receipt")
    check = surface776.check_report
    if request["shape"] == "surface_trim":
        import trim776
        check = trim776.check_report
    check(request["params"], receipt["surface"])
    report = check(request["params"], evidence["surface"])
    return dict(surface=report, reopened=True, channel="python")


def _reopened(path, plan, data, sha, volume, *, allow_legacy_sketch=False):
    proof = shapes.read_json(path / "reopened.json")
    indices = [i for i, step in enumerate(plan["steps"], 1)
               if step["op"] in compound69.NATIVE_OPS]
    if (proof.get("sha256") != sha or proof.get("request_digest") != shapes.digest(data)
            or proof.get("verified") != indices or any(type(i) is not int for i in proof["verified"])):
        raise ValueError("missing or mismatched native verification")
    shapes.verify_volume(proof["volume_mm3"], volume)
    if not compound69._same(proof["volume_mm3"], volume):
        raise ValueError("reopened volume mismatch")
    result = dict(reopened=True, verified_native_steps=indices, reopened_mm3=proof["volume_mm3"])
    if plan["steps"][0]["op"] == "constrained_profile":
        check = proof.get("sketch")
        params = plan["steps"][0]["params"]
        if (not isinstance(check, dict) or type(check.get("dof")) is not int or check["dof"] != 0
                or type(check.get("dimensions")) is not int or check["dimensions"] < 3):
            raise ValueError("invalid sketch proof")
        if "prism_checked" in check or not allow_legacy_sketch:
            if check.get("prism_checked") is not (len(plan["steps"]) == 1):
                raise ValueError("invalid prism verification")
            result["prism_checked"] = check["prism_checked"]
        result.update(degrees_of_freedom=0, driving_dimensions=check["dimensions"],
                      regenerated="regenerate" in params)
    if plan["steps"][-1]["op"] == "detailed_thread":
        details = proof.get("thread")
        spec = plan["steps"][-1]["params"]
        pitch = spec["pitch"]
        direction = -1 if spec.get("hand") == "left" else 1
        if (type(details) is not dict or set(details) != {
                "backend", "measured_pitch_mm", "quarter_turn_mm", "roots_checked"}
                or details["backend"] not in ("ThreadBuilder", "ThroughCurves+Subtract")
                or type(details["roots_checked"]) is not int or details["roots_checked"] < 4
                or any(type(details[k]) not in (int,float) for k in ("measured_pitch_mm", "quarter_turn_mm"))
                or not abs(details["measured_pitch_mm"]/pitch-1) <= .02
                or not abs(details["quarter_turn_mm"]/pitch-direction*.25) <= .025):
            raise ValueError("invalid helical proof")
        result["helical_cut"] = dict(details, approximate=details["backend"] != "ThreadBuilder")
    return result


def status(key, details=False):
    path = folder(key)
    source = path / "status.json"
    if source.is_symlink() or not source.is_file():
        raise ValueError("unknown task")
    record = shapes.read_json(source)
    state = record["state"]
    if state not in ("queued", "running", "failed", "completed", "interrupted"):
        raise ValueError("unknown state")
    if state in ("queued", "running") and time.time() - record["time"] > 660:
        state = "unknown"
    result = {"task_id": key, "state": state}
    if record["state"] == "queued" and time.time() - record["time"] >= 15:
        # A missing marker does not prove that starting a second worker is safe.
        started = os.path.lexists(path / "started")
        result.update(stage="launch", retry_allowed=False,
                      diagnostic="worker_initializing" if started else "worker_start_unconfirmed",
                      next_action="inspect_worker_and_job_home_do_not_replay")
    if state in ("failed", "interrupted") and record.get("stage") in (
        "launch",
        "request",
        "runner",
        "receipt",
    ):
        result["stage"] = record["stage"]
    if state == "failed":
        code = record.get("diagnostic")
        if isinstance(code, str) and code in nx_process.DIAGNOSTICS:
            result.update(diagnostic=code, retry_allowed=False, next_action=nx_process.DIAGNOSTICS[code])
            if record.get("channel") in ("csharp", "python"):
                result["channel"] = record["channel"]
    if state == "failed" and result.get("stage") == "runner":
        try:
            detail = shapes.read_json(path / "geometry_failure.json")
            step = detail.get("step") if isinstance(detail, dict) else None
            ceiling = 128 if record.get("channel") == "python" else 64
            if type(step) is int and 1 <= step <= ceiling:
                result.update(failed_operation=step, retry_allowed=False)
        except (OSError, ValueError, TypeError, RecursionError):
            pass  # An optional diagnostic cannot change the recorded state.
    if details and state == "completed":
        shape = record.get("shape", "box")
        params = record["dimensions_mm"]
        request = params if shape == "box" else {"shape": shape, "params": params}
        job, _, expected = shapes.recipe(request)
        if _extended(job) and (record.get("channel") != "python" or "artifact_sha256" not in record):
            raise ValueError("missing extended plan verification binding")
        filename = "model.prt" if job else "block.prt"
        digest = artifact(path, filename)
        if "artifact_sha256" in record:
            if digest != record["artifact_sha256"]:
                raise ValueError("artifact changed since completion")
            receipt = shapes.read_json(path / "saved.json")
            if shapes.digest(receipt["request"]) != shapes.digest(request) or (
                job and shape not in ("surface_patch", "surface_trim") and not _same_json(receipt["volume_mm3"], record["volume_mm3"])
            ):
                raise ValueError("saved receipt changed since completion")
            result.update(artifact_integrity="matched", artifact_sha256=digest)
        else:
            result["artifact_integrity"] = "legacy_unverified"
        if shape == "box":
            if "artifact_sha256" not in record:
                receipt = shapes.read_json(path / "saved.json") if os.path.lexists(path / "saved.json") else {}
            if _block_channel(path, record, receipt) == "python":
                checks = _block_proof(path, request, digest, receipt)
                if any(not _same_json(record.get(k), v) for k, v in checks.items()):
                    raise ValueError("block evidence changed")
                result.update(checks)
        if "drawing_binding" in record:
            binding = record["drawing_binding"]
            if (type(binding) is not dict or set(binding) != {"image_sha256", "plan_digest"}
                    or not all(type(v) is str and re.fullmatch("[0-9a-f]{64}", v) for v in binding.values())):
                raise ValueError("invalid drawing binding")
            result["drawing_binding"] = binding
        if record.get("channel") == "csharp":
            if shape not in runtime774.CSHARP_SHAPES or "artifact_sha256" not in record:
                raise ValueError("unexpected C# artifact")
            _check_csharp(receipt, expected)
            import csharp774
            result.update(csharp774.native_proof(request, receipt, digest))
            if receipt["volume_mm3"] != record["volume_mm3"]:
                raise ValueError("saved receipt changed since completion")
            result.update(channel="csharp", reopened=True, volume_mm3=receipt["volume_mm3"],
                          expected_mm3=expected)
        elif record.get("channel") == "python":
            result["channel"] = "python"
            if _extended(job):
                # Only historical reads may omit the flag in both records. Never
                # infer that a saved part passed a check introduced after its build.
                checks = _reopened(path, job, request, digest, expected,
                                   allow_legacy_sketch="prism_checked" not in record)
                if (not compound69._same(checks["reopened_mm3"], record["volume_mm3"])
                        or any(not _same_json(record.get(name), value) for name,value in checks.items())):
                    raise ValueError("reopen evidence changed")
                result.update(checks)
                if job["steps"][0]["op"] == "constrained_profile" and "prism_checked" not in checks:
                    result.update(prism_checked=False, prism_evidence="legacy_unverified")
        if shape in ("face_offset", "heal_hole"):
            if record.get("channel") != "python" or "artifact_sha256" not in record:
                raise ValueError("missing copy verification")
            checks = _direct_proof(params, receipt, digest)
            if any(not _same_json(record.get(k), v) for k,v in checks.items()):
                raise ValueError("copy evidence changed")
            result.update(checks)
        if shape in ("surface_patch", "surface_thicken", "surface_trim", "surface_sew"):
            if (record.get("channel") != "python" or "artifact_sha256" not in record
                    or (shape not in ("surface_thicken", "surface_sew") and "volume_mm3" in record)):
                raise ValueError("missing sheet verification")
            checks = _sheet_proof(path, request, digest, receipt)
            if shapes.digest(checks) != shapes.digest({k:record.get(k) for k in checks}):
                raise ValueError("changed sheet proof")
            result.update(checks)
        if job and shape not in ("surface_patch", "surface_trim"):
            shapes.verify_volume(record["volume_mm3"], expected)
            result.update(volume_mm3=record["volume_mm3"], expected_mm3=expected)
        result.update(
            shape=shape,
            relative_path="jobs/" + key + "/" + filename,
            dimensions_mm=params,
        )
    return result


def write(path, state, **kwargs):
    tmp = path / "status.tmp"
    with tmp.open("x", encoding="utf8") as f:
        json.dump({"state": state, "time": time.time(), **kwargs}, f)
    tmp.replace(path / "status.json")


def _edit_source(params):
    import edit703
    if "offset" in params or "heal" in params:
        return edit703.direct_original(sys.modules[__name__], params)
    return edit703.original(sys.modules[__name__], params)


def _copy_for_edit(path, params):
    source = _edit_source(params)
    copy = path / "editing.prt"
    with source.open("rb") as src, copy.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    if artifact(path, copy.name) != params["source_sha256"]:
        raise ValueError("invalid edit copy")
    return source, copy


def _edit_worker(path, exe, job, env, pin, params):
    source, copy = _copy_for_edit(path, params)
    sha = params["source_sha256"]
    for phase in ("edit", "verify"):
        if artifact(path, copy.name) != sha or runner_binding(exe) != pin:
            raise ValueError("copy or runner changed")
        env.update(NXAK_EDIT_PHASE=phase, NXAK_EDIT_SHA=sha)
        nx_process.run_checked([str(exe), str(job)], env=env, cwd=path, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=290, check=True)
        after = artifact(path, copy.name)
        if (sha == after) != (phase == "verify"):
            raise ValueError("unexpected copy state")
        sha = after
    if _edit_source(params) != source or runner_binding(exe) != pin:
        raise ValueError("source or runner changed")
    if (path / "model.prt").exists():
        raise ValueError("output exists")
    copy.rename(path / "model.prt")


def worker(root, key, expected_digest=None, expected_runner=None, engine="auto", drawing=None):
    path = folder(key)
    with (path / "started").open("x"):
        pass
    write(path, "running")
    stage = "request"
    channel = None
    try:
        exe = runner(root)
        if expected_digest is not None:
            submitted = shapes.read_json(path / "request.json")
            shapes.recipe(submitted)
            if shapes.digest(submitted) != expected_digest:
                raise ValueError("request changed")
        job = Path(__file__).resolve().with_name("background_journal.py")
        env = nx_process.environment(exe.parent.parent, path)
        if _home is not None:
            env["NXAK_JOB_HOME"] = str(_home)
        env.pop("NXAK_REVERIFY776", None)
        env.update(NXAK_BLOCK_JOB=key, NXAK_REQUEST_DIGEST=expected_digest or "")
        stage = "runner"
        if expected_runner is not None and runner_binding(exe) != expected_runner:
            raise ValueError("journal runner changed")
        channel = _channel(exe.parent.parent, submitted.get("shape", "box"), engine) if expected_digest else "python"
        if channel == "csharp":
            import csharp774
            editing = submitted.get("shape") == "native_edit"
            if editing:
                params = submitted["params"]
                source, copy = _copy_for_edit(path, params)
            saved = csharp774.run(exe, path, env, expected_digest)
            if editing:
                if (_edit_source(params) != source or runner_binding(exe) != expected_runner
                        or artifact(path, copy.name) != saved["edited_sha256"]
                        or os.path.lexists(path / "model.prt")):
                    raise ValueError("source, runner or edited copy changed")
                copy.rename(path / "model.prt")
        elif expected_digest and submitted.get("shape") in ("native_edit", "face_offset", "heal_hole"):
            _edit_worker(path, exe, job, env, expected_runner, submitted["params"])
        else:
            nx_process.run_checked(
                [str(exe), str(job)],
                cwd=path,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=600,
                check=True,
            )
        if expected_runner is not None and runner_binding(exe) != expected_runner:
            raise ValueError("journal runner changed")
        stage = "receipt"
        data = shapes.read_json(path / "request.json")
        if expected_digest is not None and shapes.digest(data) != expected_digest:
            raise ValueError("request changed")
        plan, _, volume = shapes.recipe(data)
        receipt = shapes.read_json(path / "saved.json")
        if shapes.digest(receipt["request"]) != shapes.digest(data):
            raise ValueError("receipt mismatch")
        digest = artifact(path, "model.prt" if plan else "block.prt")
        sheet = bool(plan and plan["op"] in ("surface_patch", "surface_trim"))
        if sheet:
            details = dict(shape=data["shape"], dimensions_mm=data["params"])
        elif plan:
            shapes.verify_volume(receipt["volume_mm3"], volume)
            details = {
                "shape": data["shape"],
                "dimensions_mm": data["params"],
                "volume_mm3": receipt["volume_mm3"],
            }
        else:
            details = {"shape": "box", "dimensions_mm": data}
        if channel == "csharp":
            _check_csharp(receipt, volume)
            csharp774.native_proof(data, receipt, digest)
            details["volume_mm3"] = receipt["volume_mm3"]
        if data.get("shape") in ("face_offset", "heal_hole"):
            details.update(_direct_proof(data["params"], receipt, digest))
        surface = sheet or data.get("shape") in ("surface_thicken", "surface_sew")
        block = plan is None and channel == "python" and expected_runner is not None
        if block or surface or _extended(plan):
            if channel != "python" or not expected_digest or not expected_runner:
                raise ValueError("unbound verification")
            write(path, "running", stage="receipt")
            env["NXAK_REVERIFY776"] = digest
            nx_process.run_checked([str(exe), str(job)], env=env, cwd=path, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=290, check=True)
            if artifact(path, "block.prt" if block else "model.prt") != digest or runner_binding(exe) != expected_runner:
                raise ValueError("artifact or runner changed")
            if block:
                details.update(_block_proof(path, data, digest, receipt))
            elif surface:
                details.update(_sheet_proof(path, data, digest, receipt))
            else:
                details.update(_reopened(path, plan, data, digest, volume))
        details["channel"] = channel
        if drawing is not None:
            details["drawing_binding"] = drawing
    except subprocess.TimeoutExpired:
        write(path, "interrupted", stage=stage)
    except subprocess.CalledProcessError as error:
        write(path, "failed", stage=stage, channel=channel,
              request_digest=expected_digest, runner_pin=expected_runner,
              diagnostic=getattr(error, "nxak_diagnostic", "runner_failed"))
    except (
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        OverflowError,
        OSError,
        subprocess.SubprocessError,
        RuntimeError,
    ):
        geometry = stage == "runner" and channel == "csharp" and (path / "geometry_failure.json").is_file()
        write(path, "failed", stage=stage, request_digest=expected_digest, runner_pin=expected_runner,
              **(dict(channel=channel, diagnostic="runner_failed") if geometry else {}))
    else:
        write(path, "completed", artifact_sha256=digest, **details)


def _same_json(left, right):
    # A JSON round trip through a JS client can remove .0 from integral numbers.
    if type(right) in (int, float):
        return type(left) in (int, float) and left == right
    if type(left) is not type(right):
        return False
    if type(right) is dict:
        return left.keys() == right.keys() and all(_same_json(left[k], v) for k, v in right.items())
    if type(right) is list:
        return len(left) == len(right) and all(_same_json(x, y) for x, y in zip(left, right))
    return left == right


def bind_drawing(request, raw, digest):
    """Validate the declared source and recipe before allocating a job. Never store the image."""
    import drawing_review775 as review
    doc = review.parse_document(raw)
    model, actual = review.split(doc)
    if actual != digest or not doc.get("image_sha256"):
        raise ValueError("expected reviewed plan digest and source image SHA-256")
    _, _, candidate = review.compile_background(model, actual)
    if not candidate["ready"] or not _same_json(request, candidate["submit_arguments"]):
        raise ValueError("request differs from reviewed drawing")
    if ("angled" in doc and "reference_views" in doc
            and not review.projected_check(doc, candidate)["verified"]):
        raise ValueError("projection conflict in drawing")
    return {"plan_digest": actual, "image_sha256": doc["image_sha256"]}, candidate["submit_arguments"]


def register(server, root, *, expected_runner=None, before_launch=None):
    from pydantic import StrictFloat, StrictInt

    def nx_background_submit(
        length: StrictFloat | None = None,
        width: StrictFloat | None = None,
        height: StrictFloat | None = None,
        shape: Shape = "box",
        params: dict[str, object] | None = None,
        engine: Literal["auto", "csharp", "python"] = "auto",
        drawing_json: str = "",
        plan_digest: str = "",
        program_digest: str = "",
    ) -> dict[str, object]:
        """surface_sew requires 4..32 sheets (surface_patch params, at most 1728 poles total, subject to the JSON size limit), tolerance_mm and independent expected_mm3. Only closed connected full-edge solids. surface_trim extracts an independent UV rectangle using surface, u and v ranges. surface_thicken forms a solid from surface, thickness and direction positive/negative along du cross dv. heal_hole fills one cylindrical through hole on a copy. Supply source_task_id, source_sha256 and heal with origin, axis toward exit, diameter, depth, before_mm3, after_mm3. face_offset edits an isolated copy. Supply source_task_id, source_sha256 and offset with point inside a plane, outward normal, signed distance, before_mm3 and after_mm3. surface_patch creates one open sheet. Provide poles as rows along V with XYZ columns along U, optional weights, degree_u, degree_v, knots_u, knots_v. See COMPOUND.md. For nxak_plan_program pass the exact submit_arguments including program_digest. A repeated identical program on the same installation returns the original task; never retry an uncertain submission. For reviewed drawings pass both drawing_json (including image_sha256) and plan_digest with the exact reviewed recipe. Only digests are recorded. Use a separate licensed NX process. Leave engine=auto for local runtime selection. Check dev_discover_nx(shape) for C# support before choosing an explicit engine. Box uses length/width/height (40/30/20). Otherwise params in mm: sphere d, cylinder d/h, cone d1/d2/h, shaft segments [{d,l}], tube od/id/h, flange od/id/h/pcd/hole_d/count, vpulley outer_d/bore/grooves/angle/depth/pitch/margin. X-axis keyed_pulley requires pitch_d/bore/grooves/angle/hub_d/hub_w/key_w/key_h, optionally light_holes (2..32), light_r (pattern radius) and light_d (diameter) together. Centered array_plate uses l/w/h/rows/cols/pitch_x/pitch_y/hole_d/chamfer (top 45-degree setback), optional corner_r for four vertical edges. Use 2..32 total holes, zero pitch on singleton axes. Profile shapes: plate l/w/h/holes, extrude vertices/distance/optional holes, revolve vertices/axis_start/axis_end/angle, arc_extrude center/radius/start_deg/end_deg/closure/distance. XY pairs, holes [x,y,d], angles in degrees. Check dev_discover_nx for C# recipe availability. C# native_edit only edits verified copies of native_hub, native_shaft, native_sketch, native_bearing, native_pattern and native_nodes. Use native_nodes for feature-tree patterns and mirrors. compound takes steps (2..32 or single freeform, first a solid, then boolean, hole, array or edge operations). C# supports prism(origin,u,normal,vertices,distance), arc_extrude and first-step freeform(length,width,4x4 heights) and an independent positive expected_mm3. Python adds constrained_profile, section_loft, spring or path_sweep (first or alone), profile_hole, symbolic_thread, native_shell, face_draft, native_variable_blend, native_face_blend, detailed_thread and section_prism (up to 128 expanded steps, independent expected_mm3 and PRT reopen required). See COMPOUND.md. parametric takes variables, steps and expected_mm3, with optional derived and constraints. Use $name references, $pi and JSON arithmetic arrays such as ["mul","$width",2]. Rebuild a separate solid for each variant. See examples/parametric-parts.json. native_hub creates an editable NX stepped hub. Supply od, plate, hub, rise, bore in mm. Its overall height follows plate + rise. native_shaft uses decreasing diameters d1,d2,d3, segment lengths l1,l2,l3, through bore diameter bore, bottom counterbore diameter recess and depth. native_sketch uses length/width/height. native_bearing uses length/width/foot/span/web/boss/bore/bolt. native_pattern uses length/width/height/pitch/margin/d for six mirrored holes. native_nodes uses the same inputs with native pattern and mirror features. native_edit edits a fresh copy only. Supply source_task_id, source_sha256, kind, base (original dimensions), changes (numeric inputs). No filenames. Never retry an uncertain submission."""
        if shape == "box":
            if params is not None:
                raise ValueError("box uses length, width and height")
            request = {
                "l": 40 if length is None else length,
                "w": 30 if width is None else width,
                "h": 20 if height is None else height,
            }
        else:
            if any(v is not None for v in (length, width, height)):
                raise ValueError("non-box shapes use params only")
            request = {"shape": shape, "params": params}
        drawing_args = []
        if drawing_json or plan_digest:
            binding, request = bind_drawing(request, drawing_json, plan_digest)
            drawing_args = ["--drawing=" + binding["plan_digest"] + ":" + binding["image_sha256"]]
        shapes.recipe(request)
        if shape in ("native_edit", "face_offset", "heal_hole"):
            _edit_source(params)
        digest = shapes.digest(request)
        if shape in ("compound","parametric"):
            plan = shapes.recipe(request)[0]
            if _extended(plan):
                if engine not in ("auto", "python"):
                    raise ValueError("native profile operations require the Python channel")
                engine = "python"
            if any(row["op"] in ("prism","freeform","arc_extrude") for row in plan["steps"]):
                if engine == "python":
                    raise ValueError("compound prism, arc_extrude and freeform require the C# channel")
                engine = "csharp"
        runner_pin = runner_binding(runner(root))
        if _channel(root, shape, engine) == "csharp":
            import csharp774
            csharp774.validate(request)
        if expected_runner is not None and runner_pin != expected_runner:
            raise ValueError("journal runner changed")
        if sys.platform != "win32":
            raise RuntimeError("Windows runner required")
        if program_digest:
            if (shape != "compound" or program_digest != digest or drawing_args
                    or before_launch is not None):
                raise ValueError("program binding mismatch")
            # Reserve a stable directory before staging. Concurrent or interrupted
            # writers can only inspect this reservation; never launch twice.
            installation = os.path.normcase(str(Path(root).resolve()))
            key = hashlib.sha256(("nxak-program/1:"+installation+":"+digest).encode()).hexdigest()[:32]
        else:
            key = secrets.token_hex(16)
        path = folder(key)
        try:
            path.mkdir(parents=True, mode=0o700)
        except FileExistsError:
            if not program_digest:
                raise
            try:
                if shapes.digest(shapes.read_json(path / "request.json")) != digest:
                    raise ValueError("reserved request changed")
                prior = status(key)
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                prior = dict(task_id=key, state="unknown", next_action="inspect_existing_reservation")
            return dict(prior, reused=True, retry_allowed=False)
        with (path / "request.json").open("x", encoding="utf8") as f:
            json.dump(request, f, allow_nan=False)
        write(path, "queued")
        if before_launch is not None:
            try:
                before_launch(key, digest)
            except Exception:
                write(path, "failed", stage="launch")
                raise
        try:
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-E",
                    "-B",
                    str(Path(__file__).resolve()),
                    str(Path(root).resolve()),
                    runner_pin,
                    key,
                    digest,
                    *([str(_home)] if _home is not None else []),
                    *drawing_args,
                    *(["--" + engine] if engine != "auto" else []),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError:
            write(path, "failed", stage="launch")
            raise
        # Give the real worker a short window to acknowledge startup. A late
        # acknowledgement is not failure. Never relaunch an uncertain request.
        if type(getattr(child, "pid", None)) is int:
            deadline = time.monotonic() + 1.5
            while not os.path.lexists(path / "started"):
                if child.poll() is not None:
                    if not os.path.lexists(path / "started"):
                        write(path, "failed", stage="launch", diagnostic="worker_exited_before_start")
                        return status(key)
                    break
                if time.monotonic() >= deadline:
                    return dict(task_id=key, state="queued", diagnostic="worker_start_unconfirmed",
                                retry_allowed=False, next_action="poll_same_task")
                time.sleep(0.025)
        return {"task_id": key, "state": "queued"}

    # Advertise the actual shape subset on older installations. The worker
    # rechecks this independently even if a client caches an earlier schema.
    report = runtime774.select(root)
    available = report["supported_shapes"]
    if available and "*" not in available:
        nx_background_submit.__annotations__["shape"] = Literal[tuple(available)]
    server.tool()(nx_background_submit)

    @server.tool()
    def nx_background_status(task_id: str) -> dict[str, object]:
        """Read isolated model job status. Never retry an uncertain job automatically."""
        return status(task_id)

    @server.tool()
    def nx_background_result(task_id: str) -> dict[str, object]:
        """Return relative PRT path after file checks. Legacy artifacts lack a completion digest."""
        return status(task_id, True)

    @server.tool()
    def nx_background_inspect(
        task_id: str,
        diameter_mm: StrictFloat | None = None,
        expected_count: StrictInt | None = None,
        side: Literal["top", "bottom"] = "top",
        drawing_json: str = "",
        plan_digest: str = "",
        survey: bool = False,
        section: dict[str, object] | None = None,
        section_expected: dict[str, object] | None = None,
        section_matrix: list[dict[str, object]] | None = None,
        projection: list[dict[str, object]] | None = None,
    ) -> dict[str, object]:
        """For a reviewed drawing or angled extrusion, supply original drawing_json and plan_digest without rim selection.
        With task_id and projection only, supply 2..8 objects {image_sha256,frame,occupied}.
        frame uses section syntax with a coordinate axis for viewing. occupied is a boolean
        per offset from the original image (include both material and void in each frame).
        At most 64 initial distinct rays. To locate sampled boundaries, use reviewed edge_projection
        as projection (adds bands_mm to every frame). Compares bounded bidirectional ray brackets to
        registered stroke bands in mm. Check projection_sha256 against the reviewed edge_sha256.
        For edges sealed at review also pass drawing_json and plan_digest from that submission.
        Without them matching edges are diagnostic only. Neither mode verifies the whole image.
        Alternatively use task_id and section_matrix only. Supply 2..8 section_expected objects
        for one bound drawing, up to 64 sample lines total. Diagnoses sampled discrepancies only.
        With task_id only, pass section={origin:[x,y,z],axis:[1,0,0],up:[0,0,1],offsets:[1,2]}.
        Material intervals use origin + offset*up + t*axis (mm, unit directions).
        Optional section_expected is for drawing-bound jobs only: image_sha256, spec,
        tolerance_mm, rows of offset, intervals, evidence_id and estimated. Sampling only.
        Never treat uncertain rows as voids or infer between rows.
        Use survey=true alone with task_id for a checked copy, native feature types, face axes, edge bounds and adjacency.
        Inspect drawing_check.verified and reference_views for dimensions, bores and orthographic evidence.
        Reopen a verified job copy in a separate licensed NX process. Return counts,
        bounds, volume and a change fingerprint. Native hubs and shafts include verified NX expression values and derived formulas. Supply both diameter_mm and expected_count
        to resolve straight Z through-hole rims. IDs apply only to this report, never to edits.
        """
        from p9.inspect_job import inspect_job

        if projection is not None:
            if (survey or diameter_mm is not None or expected_count is not None
                    or side != "top" or section is not None or section_expected is not None or section_matrix is not None):
                raise ValueError("projection accepts only task_id and optional reviewed drawing pair")
            from p9.inspect_job import projection_job
            return projection_job(root, task_id, projection, drawing_json, plan_digest)
        if section_matrix is not None:
            if (survey or drawing_json or plan_digest or diameter_mm is not None or expected_count is not None
                    or side != "top" or section is not None or section_expected is not None):
                raise ValueError("section_matrix takes only task_id and section_matrix")
            from p9.inspect_job import section_matrix_job
            return section_matrix_job(root, task_id, section_matrix)
        if section_expected is not None and section is None:
            raise ValueError("section expected values require a measurement frame")
        if section is not None:
            if survey or drawing_json or plan_digest or diameter_mm is not None or expected_count is not None or side != "top":
                raise ValueError("section takes only task_id and section")
            from p9.inspect_job import section_job
            return section_job(root, task_id, section, section_expected)
        if survey:
            if drawing_json or plan_digest or diameter_mm is not None or expected_count is not None or side != "top":
                raise ValueError("survey takes only task_id")
            from p9.inspect_job import survey_job
            return survey_job(root, task_id)
        if drawing_json or plan_digest:
            if not drawing_json or not plan_digest or diameter_mm is not None or expected_count is not None or side != "top":
                raise ValueError("use drawing_json and plan_digest without rim selection")
            from p9.inspect_job import inspect_drawing
            return inspect_drawing(root, task_id, drawing_json, plan_digest)
        return inspect_job(root, task_id, diameter_mm, expected_count, side)

    @server.tool()
    def nx_background_compare_holes(
        before_id: str,
        after_id: str,
        diameter_mm: StrictFloat,
        expected_count: StrictInt,
        side: Literal["top", "bottom"] = "top",
    ) -> dict[str, object]:
        """Reopen two verified job copies serially and compare Z through-hole positions.
        Both must use the same coordinate frame and have the requested count and diameter.
        Removed and added coordinates do not establish feature identity.
        """
        from p9.inspect_job import compare_holes

        return compare_holes(root, before_id, after_id, diameter_mm, expected_count, side)

    @server.tool()
    def nx_background_select(
        task_id: str, expected_fingerprint: str, intent: dict[str, object]
    ) -> dict[str, object]:
        """Reopen a verified job copy, check the inspection fingerprint and resolve
        a read-only selection. Intent must be {"kind":"end_plane","side":"top"}
        or {"kind":"hole_rims","side":"bottom","diameter_mm":8,"expected_count":4}.
        Either side is allowed. No NX tags or edits.
        """
        from p9.inspect_job import inspect_job

        if not re.fullmatch("[a-f0-9]{64}", expected_fingerprint):
            raise ValueError("Expected the fingerprint from nx_background_inspect")
        return inspect_job(root, task_id, intent=intent, expected_fingerprint=expected_fingerprint)

    @server.tool()
    def nx_background_preview_chamfer(
        task_id: str, expected_fingerprint: str, diameter_mm: StrictFloat,
        expected_count: StrictInt, setback_mm: StrictFloat,
        side: Literal["top", "bottom"] = "top",
    ) -> dict[str, object]:
        """Preview symmetric 45 degree chamfers on all matching Z through-hole rims.
        Uses a verified job copy in a separate licensed NX process. Checks measured geometry
        and removal volume, then undoes. No save, no edits to the open part.
        """
        from p9.inspect_job import inspect_job

        if not re.fullmatch("[a-f0-9]{64}", expected_fingerprint):
            raise ValueError("Expected the fingerprint from nx_background_inspect")
        return inspect_job(root, task_id, diameter_mm, expected_count, side,
                           expected_fingerprint=expected_fingerprint, setback_mm=setback_mm)

    return nx_background_submit


if __name__ == "__main__":
    engine = {"--csharp": "csharp", "--python": "python"}.get(sys.argv[-1], "auto")
    if engine != "auto":
        sys.argv.pop()
    binding = None
    if sys.argv[-1].startswith("--drawing="):
        match = re.fullmatch(r"--drawing=([0-9a-f]{64}):([0-9a-f]{64})", sys.argv.pop())
        if not match:
            raise ValueError("invalid drawing digests")
        binding = dict(plan_digest=match[1], image_sha256=match[2])
    if len(sys.argv) == 6:
        select_home(Path(sys.argv[5]))
    worker(sys.argv[1], sys.argv[3], sys.argv[4], sys.argv[2], engine, binding)
