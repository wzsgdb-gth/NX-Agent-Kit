# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Inspect a completed job. Only an explicit, bound approval can create one corrected copy."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import background as bg
import drawing_mcp771
import drawing_review775 as dr
import plan771
from p9.inspect_job import inspect_drawing


def audit(root, key, doc, image, crops, *, source=False):
    plan = dict(doc)
    if source:
        # The original task predates the independent views. Keep every recipe field.
        bound = bg.status(key, True).get("drawing_binding")
        if not bound:
            raise ValueError("legacy recipe-only task cannot authorize a drawing rebuild")
        if bound["plan_digest"] != dr.split(doc)[1]:
            plan.pop("reference_views", None)
    data = inspect_drawing(root, key, plan771.canonical(plan), dr.split(plan)[1])
    if not data.get("submission_bound"):
        raise ValueError("legacy recipe-only task cannot authorize a drawing rebuild")
    if data["artifact_integrity"] != "matched" or data["image_sha256"] != hashlib.sha256(image).hexdigest():
        raise ValueError("source binding mismatch")
    model, digest = dr.split(doc)
    check = dr.check(doc, model, [], data["measurements"])
    contours = dr.outlines(image, crops, data["measurements"], model=model)
    return dict(task_id=key, artifact_sha256=data["artifact_sha256"], plan_digest=digest,
                drawing_binding=dict(plan_digest=data["plan_digest"], image_sha256=data["image_sha256"]),
                geometry=check, contours=contours, verified=check["verified"] and contours["verified"],
                recipe_verified=data["drawing_check"]["verified"])


def rebuild(root, key, raw, session, crops, approve=None):
    if not session.image or session.image[1] != "png":
        raise ValueError("select the source PNG")
    doc = plan771.parse(raw)
    if "angled" not in doc or "reference_views" not in doc:
        raise ValueError("require angled and independent reference_views")
    image = session.image[0]
    review = session.review(raw, batch_repair=True)
    original = audit(root, key, doc, image, crops, source=True)
    out = dict(original=original, submitted=False, retry_allowed=False, verified=original["verified"])
    if original["verified"] or not original["recipe_verified"]:
        return out
    repair = review.get("repair")
    if not repair or repair.get("scope") not in ("one_projected_axis","projected_through_bores","projected_outline"):
        return out
    outline_fix = repair["scope"] == "projected_outline"
    if outline_fix == original["contours"]["verified"]:
        return out
    fixed = repair["candidate_document"]
    renewed = session.review(plan771.canonical(fixed))
    if not renewed["reviewed"] or renewed["digest"] != repair["candidate_digest"]:
        raise ValueError("candidate did not pass fresh review")
    if outline_fix and not dr.outlines(image,crops,dr.projected_geometry(renewed["background"]))["verified"]:
        return out
    args = renewed["background"]["submit_arguments"]
    binding = dict(source=key, sha=original["artifact_sha256"], original=original["plan_digest"],
                   candidate=renewed["digest"], crops=crops, runner=bg.runner_binding(bg.runner(root)))
    token = hashlib.sha256(plan771.canonical(binding).encode("ascii")).hexdigest()
    out.update(changes=repair["changes"], approval_digest=token, candidate_document=fixed,
               evidence_scope=repair.get("evidence_scope", repair["scope"]))
    if approve is None:
        return out
    if approve != token:
        raise ValueError("approval mismatch")
    def claim(task, digest):
        current = bg.status(key, True)
        if (current.get("artifact_integrity") != "matched" or current.get("artifact_sha256") != binding["sha"]
                or current.get("drawing_binding") != original["drawing_binding"]):
            raise ValueError("original changed")
        path = bg.folder(key).parent / ("rebuild-"+key+".json")
        with path.open("x", encoding="ascii") as stream:
            json.dump(dict(task_id=task, approval=token, digest=digest), stream)
    from mcp.server.fastmcp import FastMCP
    submit = bg.register(FastMCP("NXAK-rebuild"), root, expected_runner=binding["runner"], before_launch=claim)
    result = submit(**args, engine="csharp", drawing_json=plan771.canonical(fixed),
                    plan_digest=renewed["digest"])
    new = result["task_id"]
    out.update(submitted=True, task_id=new, state=result["state"])
    print(json.dumps(dict(task_id=new, retry_allowed=False)), file=sys.stderr, flush=True)
    for _ in range(180):
        out["state"] = bg.status(new)["state"]
        if out["state"] not in ("queued","running"):
            break
        time.sleep(1)
    if out["state"] == "completed":
        out["rebuilt"] = audit(root,new,fixed,image,crops)
        out["verified"] = out["rebuilt"]["verified"]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--jobs-home", type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--crops", required=True, type=Path)
    parser.add_argument("--approve")
    args = parser.parse_args()
    if args.jobs_home:
        bg.select_home(args.jobs_home)
    def read(path):
        with path.open("rb") as stream:
            return stream.read(26001).decode("utf-8-sig")
    result = rebuild(args.root, args.task_id, read(args.plan), drawing_mcp771.Session(args.image),
                     plan771.parse(read(args.crops)), args.approve)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return 0 if result["verified"] else 2


if __name__ == "__main__":
    sys.exit(main())
