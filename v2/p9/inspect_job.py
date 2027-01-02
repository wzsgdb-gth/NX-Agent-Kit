"""Read-only, isolated topology inspection of a verified local background result."""
from collections import Counter
import json
import math
import tempfile
from pathlib import Path
import secrets
import shutil
import subprocess

import background_shapes as shapes
import nx_process
from p9.fingerprint import geometry_fingerprint
from p9.bore import classify_bores
from p9.intent import resolve_selection
from p9.topology_schema import validate_snapshot


def _read_snapshot(root, source, digest, preview=None, *, native=False, drawing=False, section=None):
    import background as bg

    exe = bg.runner(root)
    token = secrets.token_hex(16)
    folder = bg.job_home() / ".nxak-v2" / ("inspect-" + token)
    if folder.resolve() != folder.absolute():
        raise ValueError("Unexpected inspection path")
    folder.mkdir(mode=0o700)
    copy = folder / "input.prt"
    output = folder / "inspection.json"
    try:
        with source.open("rb") as src, copy.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        if bg.artifact(folder, copy.name) != digest:
            raise ValueError("Source changed before inspection")
        with tempfile.TemporaryDirectory(dir=folder) as scratch:
            env = nx_process.environment(exe.parent.parent, Path(scratch).resolve())
            if bg.job_home() != Path.home():
                env["NXAK_JOB_HOME"] = str(bg.job_home())
            env.update(NXAK_INSPECT_ID=token, NXAK_INSPECT_DIGEST=digest)
            journal = "topology_journal.py"
            env.pop("NXAK_SECTION776", None)
            if section is not None:
                env["NXAK_SECTION776"] = json.dumps(section, allow_nan=False, separators=(",",":"))
                if len(env["NXAK_SECTION776"]) > 8192:
                    raise ValueError("section frames too large")
                env["NXAK_INSPECT_DRAWING"] = "section776"
            if drawing:
                env["NXAK_INSPECT_DRAWING"] = drawing if drawing in ("angled","survey") else "1"
            if native:
                env["NXAK_INSPECT_NATIVE"] = "1"
            if preview is not None:
                journal = "chamfer_journal.py"
                env["NXAK_CHAMFER_PREVIEW"] = json.dumps(preview, allow_nan=False)
            try:
                subprocess.run(
                    [str(exe), str(Path(__file__).resolve().with_name(journal))],
                    env=env, cwd=folder, check=True, timeout=120,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise RuntimeError("NX inspection did not complete") from exc
        if output.is_symlink() or not output.is_file() or output.stat().st_nlink != 1:
            raise ValueError("Missing inspection result")
        with output.open("rb") as stream:
            raw = stream.read(4194305)
        size_limit = 262144 if isinstance(section, list) else 65536
        if type(section) is dict and "refine_projection" in section:
            size_limit = 1048576
        if section is not None and (len(raw) > size_limit or bg.artifact(folder, copy.name) != digest):
            raise ValueError("invalid section evidence or changed inspection copy")
        if len(raw) > 4194304:
            raise ValueError("Inspection result too large")
        return json.loads(raw.decode("utf8"), object_pairs_hook=shapes._unique)
    finally:
        # Only remove the two files created by this invocation.
        for path in (copy, output):
            path.unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            pass


def section_matrix_job(root, task_id, expectations, *, evidence=None):
    import section_matrix776 as matrix
    import section_probe776 as probe
    matrix.validate_expectations(expectations)
    frames = [probe.validate(item["spec"]) for item in expectations]
    receipts = _bound_sections(root, task_id, frames, expectations[0]["image_sha256"])
    summary = matrix.summarize(receipts, expectations)
    if evidence is not None:
        evidence.extend(r["section"] for r in receipts)
    return summary


def _edge_diagnostics(frame, observations, group):
    """Explain ambiguous probes only after the full acquisition schedule replays."""
    rows = [row for report in group for row in report["rows"]]
    offsets = frame["offsets"]
    details = []
    for index, transition in enumerate(observations):
        lo, hi = offsets[2*index:2*index+2]
        samples = [r for r in rows if lo <= r["offset"] <= hi]
        if not transition["uncertain"] and not any(r["uncertain"] for r in samples):
            continue
        details.append(dict(edge=index+1, unresolved=transition["uncertain"],
                            bracket_width_mm=transition["hi"]-transition["lo"],
                            probes=[dict(offset_mm=r["offset"], reason=r["reason"],
                                         material=None if r["uncertain"] else bool(r["intervals"]))
                                    for r in samples]))
    return dict(probe_count=len(rows), exceptions=details)


def projection_job(root, task_id, projection, drawing_json="", plan_digest=""):
    """Only fresh, drawing-bound solid measurements. No CAD writes."""
    import projection776
    import section_matrix776 as matrix

    if type(projection) is not list or not 2 <= len(projection) <= 8:
        raise ValueError("expected 2..8 projection frames")
    edges = any(type(s) is dict and "bands_mm" in s for s in projection)
    validate = projection776.validate_edges if edges else projection776.validate
    specs = [validate(s) for s in projection]
    frames = [s["frame"] for s in specs]
    image = specs[0]["image_sha256"]
    lines = []
    for frame in frames:
        axis = next(i for i,x in enumerate(frame["axis"]) if x)
        for offset in frame["offsets"]:
            xy = [o+offset*u for i,(o,u) in enumerate(zip(frame["origin"],frame["up"])) if i != axis]
            if any(axis == other and math.hypot(xy[0]-x,xy[1]-y) <= 1e-7 for other,x,y in lines):
                raise ValueError("duplicate projection ray")
            lines.append((axis,*xy))
    if len(lines) > 64 or any(s["image_sha256"] != image for s in specs):
        raise ValueError("expected one image and up to 64 distinct projection rays")
    expected_sha = shapes.digest(specs)
    bound = bool(drawing_json or plan_digest)
    if bound:
        import drawing_review775 as review
        doc = review.parse_document(drawing_json)
        _, digest = review.split(doc)
        if (not edges or not plan_digest or digest != plan_digest
                or doc.get("image_sha256") != image or doc.get("projection_sha256") != expected_sha):
            raise ValueError("projection differs from reviewed drawing")
    receipts = _bound_sections(root, task_id, frames, image, refine=edges, required_plan=plan_digest)
    identities = {matrix._identity(r, image) for r in receipts}
    if len(receipts) != len(frames) or len(identities) != 1 or receipts[0]["task_id"] != task_id:
        raise ValueError("mixed or missing projection receipts")
    if edges:
        import section_probe776 as probe
        groups = [r["section"] for r in receipts]
        if any(type(g) is not dict for g in groups):
            raise ValueError("invalid projection group")
        observations, guards = probe.verify_guarded(frames, [
            {k:v for k,v in g.items() if k != "cross"} for g in groups])
        checks = [dict(projection776.compare_edges(s, obs), frame=s["frame"],
                       transitions=obs, diagnostics=_edge_diagnostics(s["frame"], obs, r["section"]["edges"]),
                       guards=projection776.compare_guards(s, rows))
                  for s, obs, r, rows in zip(specs, observations, receipts, guards)]
        for check, group in zip(checks, groups):
            cross, links = probe.cross_plan(check["frame"], check["transitions"], group["edges"])
            if cross is None:
                if "cross" in group:
                    raise ValueError("unexpected cross section")
            else:
                probe.verify_report(cross, group.get("cross"))
                check["cross_sections"] = projection776.cross_diagnostics(
                    check["transitions"], links, group["cross"]["rows"])
            gc = check["guards"]["counts"]
            if gc["mismatch"]:
                check["status"] = "mismatch"
            elif gc["uncertain"] and check["status"] == "verified":
                check["status"] = "uncertain"
    else:
        checks = [projection776.compare(s, r) for s, r in zip(specs, receipts)]
    counts = {key: sum(c["counts"][key] for c in checks)
              for key in ("verified", "uncertain", "mismatch")}
    if sum(counts.values()) != (len(lines)//2 if edges else len(lines)):
        raise ValueError("incomplete projection comparison")
    guard_counts = {k: sum(c["guards"]["counts"][k] for c in checks) for k in counts} if edges else {}
    guard_ok = not edges or not (guard_counts["uncertain"] or guard_counts["mismatch"])
    unresolved = bool(counts["uncertain"] or guard_counts.get("uncertain"))
    status = ("mismatch" if counts["mismatch"] or guard_counts.get("mismatch")
              else "uncertain" if unresolved else "verified")
    return dict(task_id=task_id, artifact_sha256=receipts[0]["artifact_sha256"],
                drawing_binding=receipts[0]["drawing_binding"], artifact_integrity="matched",
                scope="sampled_projection_edges" if edges else "sampled_projection_occupancy",
                projection_sha256=expected_sha, counts=counts, reports=checks,
                reference_bound=bound, transitions_unique_verified=False,
                guard_counts=guard_counts, hypotheses=projection776.registration_hint(checks) if edges and guard_ok else [],
                status="sampled_match" if edges and not bound and status=="verified" else status,
                verified=status=="verified" and (not edges or bound), uncertain=unresolved,
                whole_drawing_verified=False, image_verified=False, submitted=False,
                auto_submit_allowed=False, retry_allowed=False)


def _bound_sections(root, task_id, frames, image, *, refine=False, required_plan=""):
    import background as bg
    result = bg.status(task_id, True)
    if (result.get("artifact_integrity") != "matched" or result["state"] != "completed"
            or result["shape"] in ("surface_patch", "surface_thicken", "surface_trim")
            or (required_plan and (result.get("drawing_binding") or {}).get("plan_digest") != required_plan)
            or (result.get("drawing_binding") or {}).get("image_sha256") != image):
        raise ValueError("expected a verified solid bound to the original drawing")
    sha = result["artifact_sha256"]
    source = bg.folder(task_id) / ("block.prt" if result["shape"] == "box" else "model.prt")
    reports = _read_snapshot(root, source, sha, section={"refine_projection":frames} if refine else frames)
    if (type(reports) is not list or len(reports) != len(frames) or bg.status(task_id, True) != result):
        raise ValueError("incomplete section matrix or source changed")
    receipts = [dict(task_id=task_id, artifact_sha256=sha, artifact_integrity="matched",
                     drawing_binding=result["drawing_binding"], scope="sampled_material_intervals",
                     section=report) for report in reports]
    return receipts


def section_job(root, task_id, section, expected=None):
    import background as bg
    import section_probe776 as probe
    spec = probe.validate(section)
    result = bg.status(task_id, True)
    if (result.get("artifact_integrity") != "matched" or result["state"] != "completed"
            or result["shape"] in ("surface_patch", "surface_thicken", "surface_trim")):
        raise ValueError("expected one verified standalone solid")
    if expected is not None:
        import section_compare776 as comparison
        comparison.validate_expected(spec, expected)
        if result.get("drawing_binding", {}).get("image_sha256") != expected["image_sha256"]:
            raise ValueError("section expectations require the original bound drawing")
    sha = result["artifact_sha256"]
    source = bg.folder(task_id) / ("block.prt" if result["shape"] == "box" else "model.prt")
    report = _read_snapshot(root, source, sha, section=spec)
    if not probe.verify_report(spec, report) or bg.status(task_id, True) != result:
        raise ValueError("invalid section or source changed")
    evidence = dict(task_id=task_id, artifact_sha256=sha, artifact_integrity="matched",
                    scope="sampled_material_intervals", section=report)
    if expected is not None:
        evidence.update(comparison=comparison.compare(spec, report, expected),
                        drawing_binding=result["drawing_binding"], whole_drawing_verified=False)
    return evidence


def survey_job(root, task_id):
    import background as bg
    result = bg.status(task_id, True)
    if result.get("artifact_integrity") != "matched" or result["state"] != "completed":
        raise ValueError("expected completed verified job")
    source = bg.folder(task_id) / ("block.prt" if result["shape"] == "box" else "model.prt")
    data = _read_snapshot(root, source, result["artifact_sha256"], drawing="survey")
    if bg.status(task_id, True) != result or data.get("consistency_faults") != 0 or data.get("body_count") != 1:
        raise ValueError("survey integrity error")
    shapes.verify_volume(data["volume_mm3"],result["volume_mm3"])
    if result["shape"] == "compound":
        steps = result["dimensions_mm"]["steps"]
        if len(steps) == 1 and steps[0]["op"] == "freeform":
            import freeform775 as ff
            p = steps[0]
            data["freeform_check"] = ff.comparison(ff.validate(p["length"],p["width"],p["heights"]),data)
    return dict(task_id=task_id,artifact_sha256=result["artifact_sha256"],scope="reopened_survey",
                artifact_integrity="matched",measurements=data)


def _rebuild_proposal(model, reports, matrix, projection_sha):
    """A failed comparison stays failed. Never enqueue or authorize a retry."""
    import drawing_review775 as review
    import radial_repair776
    if matrix["status"] != "mismatch" or matrix["uncertain"] or matrix["verified"]:
        return None
    proposal = radial_repair776.suggest_rebuild(model, reports)
    if not proposal:
        return None
    candidate = proposal["candidate_document"]
    if projection_sha:
        candidate["projection_sha256"] = projection_sha
    try:
        fixed, digest = review.split(candidate)
        _, _, ready = review.compile_background(fixed, digest)
    except ValueError:
        return None
    if not ready["ready"] or digest == matrix["plan_digest"]:
        return None
    result = dict(requires_review=True, submitted=False, retry_allowed=False,
                  auto_submit_allowed=False, source_task_id=matrix["task_id"],
                  source_artifact_sha256=matrix["artifact_sha256"],
                  source_plan_digest=matrix["plan_digest"], image_sha256=matrix["image_sha256"],
                  candidate_digest=digest, changes=proposal["changes"])
    result["candidate_omitted"] = len(json.dumps(candidate, allow_nan=False)) > 16384
    if not result["candidate_omitted"]:
        result["candidate_document"] = candidate
    return result


def _inspect_compound(root, task_id, model, result, plan_digest, projection_sha=None):
    """Check only the declared volume and the reviewed material intervals."""
    import background as bg
    import compound69

    binding = dict(plan_digest=plan_digest, image_sha256=model["image_sha256"])
    params = model["compound"]
    request = dict(shape="compound", params=params)
    request_sha = shapes.digest(request)
    request_file = bg.folder(task_id) / "request.json"
    if (result.get("task_id") != task_id or result.get("drawing_binding") != binding
            or result.get("shape") != "compound"
            or shapes.digest(dict(shape="compound", params=result["dimensions_mm"])) != request_sha
            or shapes.digest(shapes.read_json(request_file)) != request_sha):
        raise ValueError("compound inspection requires the original bound drawing and request")
    expected = params["expected_mm3"]
    volume = result.get("volume_mm3")
    shapes.verify_volume(volume, expected)
    if (result.get("expected_mm3") != expected or not compound69._same(volume, expected)):
        raise ValueError("compound drawing volume mismatch")
    sha = result["artifact_sha256"]
    original = json.dumps(result, sort_keys=True, allow_nan=False)
    drawing = model["drawing"]
    extra = {}
    if "reopened_mm3" in result:
        if result.get("reopened") is not True:
            raise ValueError("invalid compound reopen evidence")
        measured = result["reopened_mm3"]
        shapes.verify_volume(measured, expected)
        if not compound69._same(measured, volume):
            raise ValueError("reopened drawing volume mismatch")
        volume_source = "reopened_receipt"
    if "reopened_mm3" not in result or "radial_groups" in drawing or "levels" in drawing:
        survey = survey_job(root, task_id)
        if survey["artifact_sha256"] != sha or survey["task_id"] != task_id:
            raise ValueError("compound survey identity changed")
        observed = survey["measurements"]
        measured = observed["volume_mm3"]
        volume_source = "reopened_survey"
        if "radial_groups" in drawing:
            import radial_plan776
            import radial_verify776
            rows = radial_plan776.compile_groups(params["steps"], drawing["radial_groups"])
            extra["radial_groups"] = radial_verify776.verify(rows, observed, drawing["dimensions"])
        if "levels" in drawing:
            import levels776
            extra["levels"] = levels776.verify(drawing["levels"], observed)
    shapes.verify_volume(measured, expected)
    if not compound69._same(measured, expected) or not compound69._same(measured, volume):
        raise ValueError("reopened drawing volume mismatch")
    reports = []
    matrix = section_matrix_job(root, task_id, model["section_matrix"], evidence=reports)
    if (matrix["task_id"] != task_id or matrix["artifact_sha256"] != sha
            or matrix["image_sha256"] != binding["image_sha256"] or matrix["plan_digest"] != plan_digest
            or json.dumps(bg.status(task_id, True), sort_keys=True, allow_nan=False) != original
            or shapes.digest(shapes.read_json(request_file)) != request_sha):
        raise ValueError("compound drawing identity changed during inspection")
    ok = matrix["verified"] is True and matrix["status"] == "verified" and not matrix["uncertain"]
    issues = [] if ok else [dict(code="section_matrix_" + matrix["status"])]
    for name, report in extra.items():
        if report["verified"] is not True or report["issues"]:
            issues.append(dict(code=name + "_mismatch"))
    if not extra and not ok:
        repair = _rebuild_proposal(model, reports, matrix, projection_sha)
        if repair:
            extra["repair"] = repair
    check = dict(ok=not issues, verified=not issues, scope="sampled_section_matrix", section_matrix=matrix,
                 issues=issues, **extra,
                 image_verified=False, whole_drawing_verified=False,
                 reference_views=dict(verified=False, reason="no_independent_views"))
    return dict(task_id=task_id, artifact_sha256=sha, artifact_integrity="matched", **binding,
                scope="declared_dimensions_and_sections", submission_bound=True,
                source_scope="declared_digest", drawing_check=check, drawing_verified=False,
                measurements=dict(volume_mm3=measured, expected_mm3=expected, volume_source=volume_source),
                whole_drawing_verified=False, submitted=False, retry_allowed=False)


def _inspect_sew(root, task_id, model, result, plan_digest):
    """Check the reopened sewn solid and bound samples, not the interpolated skin."""
    import background as bg
    import compound69
    import sew776

    binding = dict(plan_digest=plan_digest, image_sha256=model["image_sha256"])
    params = model["surface_sew"]
    request_sha = shapes.digest(dict(shape="surface_sew", params=params))
    request_file = bg.folder(task_id) / "request.json"
    if (result.get("task_id") != task_id or result.get("drawing_binding") != binding
            or result.get("channel") != "python" or result.get("reopened") is not True
            or shapes.digest(shapes.read_json(request_file)) != request_sha):
        raise ValueError("sew inspection requires original bound request and reopen evidence")
    # bg.status(details=True) has verified saved.json and reopened.json against
    # this request and the actual PRT bytes. Check the returned report as well.
    proof = sew776.check_report(params, result.get("surface"))
    expected = params["expected_mm3"]
    measured = proof["volume_mm3"]
    shapes.verify_volume(result.get("volume_mm3"), expected)
    if result.get("expected_mm3") != expected or not compound69._same(measured, result["volume_mm3"]):
        raise ValueError("sew drawing volume mismatch")
    sha = result["artifact_sha256"]
    original = json.dumps(result, sort_keys=True, allow_nan=False)
    matrix = section_matrix_job(root, task_id, model["section_matrix"])
    if (matrix["task_id"] != task_id or matrix["artifact_sha256"] != sha
            or matrix["image_sha256"] != binding["image_sha256"] or matrix["plan_digest"] != plan_digest
            or json.dumps(bg.status(task_id, True), sort_keys=True, allow_nan=False) != original
            or shapes.digest(shapes.read_json(request_file)) != request_sha):
        raise ValueError("sew drawing identity changed during inspection")
    ok = matrix["verified"] is True and matrix["status"] == "verified" and matrix["uncertain"] is False
    scope = "reopened_sew_and_sampled_sections"
    check = dict(ok=ok, verified=ok, scope=scope, section_matrix=matrix,
                 issues=[] if ok else [dict(code="section_matrix_" + matrix["status"])],
                 surface=proof, assumptions=list(model["drawing"]["assumptions"]),
                 image_verified=False, whole_drawing_verified=False,
                 reference_views=dict(verified=False, reason="no_independent_views"))
    return dict(task_id=task_id, artifact_sha256=sha, artifact_integrity="matched", **binding,
                scope=scope, submission_bound=True, source_scope="declared_digest",
                drawing_check=check, drawing_verified=False, whole_drawing_verified=False,
                measurements=dict(volume_mm3=measured, expected_mm3=expected,
                                  volume_source="reopened_receipt"),
                submitted=False, retry_allowed=False)


def inspect_drawing(root, task_id, drawing_json, plan_digest):
    """Verify only the exact background request compiled from this reviewed plan."""
    import background as bg
    import drawing_review775

    doc = drawing_review775.parse_document(drawing_json)
    model, digest = drawing_review775.split(doc)
    if not plan_digest or digest != plan_digest:
        raise ValueError("drawing review digest mismatch")
    steps, summary, candidate = drawing_review775.compile_background(model, digest)
    if ("angled" in doc and "reference_views" in doc and
            not drawing_review775.projected_check(doc, candidate)["verified"]):
        raise ValueError("projection conflict in drawing")
    if not candidate["ready"]:
        raise ValueError("drawing not eligible: " + candidate["reason"])
    result = bg.status(task_id, True)
    if (result.get("artifact_integrity") != "matched" or result.get("shape") != candidate["submit_arguments"]["shape"]
            or result.get("state") != "completed"):
        raise ValueError("expected completed verified drawing job")
    bound = "drawing_binding" in result
    if bound and result["drawing_binding"] != dict(plan_digest=plan_digest, image_sha256=summary["image_sha256"]):
        raise ValueError("drawing differs from submission")
    request = candidate["submit_arguments"]
    if shapes.digest(request) != shapes.digest(dict(shape=result["shape"], params=result["dimensions_mm"])):
        raise ValueError("task parameters differ from reviewed drawing")
    if "surface_sew" in model:
        return _inspect_sew(root, task_id, model, result, plan_digest)
    if "compound" in model:
        return _inspect_compound(root, task_id, model, result, plan_digest, doc.get("projection_sha256"))
    source = bg.folder(task_id) / "model.prt"
    digest = result["artifact_sha256"]
    data = _read_snapshot(root, source, digest, drawing="angled" if "angled" in model else True)
    if bg.status(task_id, True) != result:
        raise ValueError("job changed during drawing inspection")
    check = drawing_review775.check(doc, model, steps, data)
    return dict(task_id=task_id, artifact_sha256=digest, plan_digest=plan_digest,
                artifact_integrity="matched", image_sha256=summary["image_sha256"],
                scope="declared_dimensions_and_bores", measurements=data,
                submission_bound=bound, source_scope="declared_digest" if bound else "recipe_only",
                drawing_check=check, drawing_verified=False, submitted=False,
                retry_allowed=False)


def inspect_job(root, task_id, diameter_mm=None, expected_count=None, side="top",
                *, intent=None, expected_fingerprint=None, setback_mm=None):
    """Return compact evidence only. Never return NX tags or reuse a prior selection."""
    import background as bg

    if side not in ("top", "bottom"):
        raise ValueError("Expected top or bottom")
    if diameter_mm is not None or expected_count is not None:
        if (type(diameter_mm) not in (float, int) or not 0 < diameter_mm <= 1e6
                or type(expected_count) is not int or not 1 <= expected_count <= 32):
            raise ValueError("Provide a positive diameter in mm and 1..32 expected holes")
    if intent is not None and diameter_mm is not None:
        raise ValueError("Use one selection method")
    result = bg.status(task_id, True)
    if result.get("artifact_integrity") != "matched":
        raise ValueError("Only completed jobs with verified artifacts can be inspected")
    source = bg.folder(task_id) / ("block.prt" if result["shape"] == "box" else "model.prt")
    preview = None
    if setback_mm is not None:
        if (diameter_mm is None or type(setback_mm) not in (float, int)
                or not .01 <= setback_mm <= 10 or not expected_fingerprint):
            raise ValueError("Preview requires a fingerprint, hole selection and 0.01..10 mm setback")
        preview = dict(intent=dict(kind="hole_rims", diameter_mm=diameter_mm,
                                   expected_count=expected_count, side=side),
                       fingerprint=expected_fingerprint, setback_mm=setback_mm)
    import edit703
    kind = result["shape"]
    dims = result["dimensions_mm"] if kind in edit703.KINDS or kind == "native_edit" else None
    if kind == "native_edit":
        kind, dims = edit703.validate(shapes.recipe, dims)
    native = preview is None and kind in edit703.KINDS
    data = _read_snapshot(root, source, result["artifact_sha256"], preview,
                          **({"native": True} if native else {}))
    if bg.status(task_id, True) != result:
        raise ValueError("Job changed during inspection")
    if preview and isinstance(data, dict) and data.get("denied") in (
        "selection_or_clearance", "stale_fingerprint"
    ):
        raise ValueError("Preview declined: " + data["denied"])
    fields = {"snapshot", "volume_mm3"}
    if native:
        fields.add("expressions")
    if preview:
        fields.add("preview")
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError("Invalid inspection response")
    snapshot = validate_snapshot(data["snapshot"])
    expected = (math.prod(result["dimensions_mm"].values()) if result["shape"] == "box"
                else result["expected_mm3"])
    shapes.verify_volume(data["volume_mm3"], expected)
    if diameter_mm is not None:
        intent = dict(kind="hole_rims", diameter_mm=diameter_mm,
                      expected_count=expected_count, side=side)
    selection = None
    if intent is not None:
        selection = resolve_selection(snapshot, intent, expected_fingerprint)
    elif expected_fingerprint is not None:
        raise ValueError("Selection required for a fingerprint check")
    bores = classify_bores(snapshot)
    cones = [row for row in bores if row["kind"] == "conical_entry"]
    report = {
        "task_id": task_id, "scope": "reopened_copy", "units": "mm",
        "schema": snapshot["schema"],
        "fingerprint": selection["fingerprint"] if selection else geometry_fingerprint(snapshot),
        "bore_counts": dict(Counter(row["kind"] for row in bores)),
        "bounds_mm": snapshot["bounds_mm"], "volume_mm3": data["volume_mm3"],
        "faces": len(snapshot["faces"]), "edges": len(snapshot["edges"]),
        "cylinders": sum(f["kind"] == "cylinder" for f in snapshot["faces"]),
    }
    if native:
        report["expressions"] = edit703.check_values(shapes, kind, dims, data["expressions"])
    if cones:
        report["conical_entries"] = cones[:32]
        report["entries_truncated"] = len(cones) > 32
    if selection and intent["kind"] == "end_plane":
        report["end_plane"] = selection["items"][0]
    elif selection:
        report["side"] = intent["side"]
        report["rims"] = selection["items"]
        for rim in report["rims"]:
            rim["center_mm"] = [round(value, 9) or 0.0 for value in rim["center_mm"]]
    if preview:
        receipt = data["preview"]
        if (receipt["state"] != "rolled_back_preview" or receipt["count"] != expected_count
                or receipt["side"] != side or receipt["setback_mm"] != setback_mm):
            raise ValueError("Preview receipt mismatch")
        removed = math.pi * setback_mm**2 * sum(
            rim["diameter_mm"]/2 + setback_mm/3 for rim in report["rims"])
        shapes.verify_volume(receipt["removed_mm3"], removed)
        report["preview"] = receipt
    return report


def _changes(left, right):
    """Report coordinate set differences, without inferring feature identity."""
    def same(a, b):
        return all(abs(x - y) <= .001 for x, y in zip(a, b))

    old = [row["center_mm"] for row in left["rims"]]
    new = [row["center_mm"] for row in right["rims"]]
    pairs = [(i, j) for i, a in enumerate(old) for j, b in enumerate(new) if same(a, b)]
    before, after = {i for i, _ in pairs}, {j for _, j in pairs}
    if len(before) != len(pairs) or len(after) != len(pairs):
        raise ValueError("Ambiguous correspondence within the position tolerance")
    return {
        "units": "mm", "axis_tolerance_mm": .001,
        "fingerprint_changed": left["fingerprint"] != right["fingerprint"],
        "bounds_changed": not same(left["bounds_mm"], right["bounds_mm"]),
        "volume_delta_mm3": right["volume_mm3"] - left["volume_mm3"],
        "removed_centers_mm": [point for i, point in enumerate(old) if i not in before],
        "added_centers_mm": [point for i, point in enumerate(new) if i not in after],
        "unchanged_centers": len(pairs),
    }


def compare_holes(root, before_id, after_id, diameter_mm, expected_count, side="top"):
    import background as bg

    if diameter_mm is None or expected_count is None:
        raise ValueError("Hole comparison requires diameter and count")
    if before_id == after_id:
        raise ValueError("Choose two distinct jobs")
    inputs = [bg.status(key, True) for key in (before_id, after_id)]
    if any(x.get("artifact_integrity") != "matched" for x in inputs):
        raise ValueError("Both jobs must have verified artifacts")
    left = inspect_job(root, before_id, diameter_mm, expected_count, side)
    right = inspect_job(root, after_id, diameter_mm, expected_count, side)
    if inputs != [bg.status(key, True) for key in (before_id, after_id)]:
        raise ValueError("Input changed during comparison")
    return dict(before_id=before_id, after_id=after_id, diameter_mm=diameter_mm,
                side=side, **_changes(left, right))
