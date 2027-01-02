"""Isolated drawing-driven MCP. A single explicitly chosen image, never a tool-supplied path."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import channel
import drawing_live771 as live
import plan771
import drawing_review775


def read_image(path):
    path = Path(path).absolute()
    if (not path.is_file() or path.resolve() != path or path.is_symlink()
            or path.suffix.lower() not in (".png", ".jpg", ".jpeg")):
        raise ValueError("select a regular PNG/JPEG drawing")
    with path.open("rb") as stream:
        data = stream.read(8*1024*1024+1)
    return image_bytes(data)


def image_bytes(data):
    if len(data) > 8*1024*1024:
        raise ValueError("image exceeds 8 MiB")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        fmt = "jpeg"
    else:
        raise ValueError("invalid PNG/JPEG header")
    return data, fmt, sha256(data).hexdigest()


def _jpeg_mask(data, crop, *, full_width=False):
    """Host-only JPEG adapter. No paths, auto-rotation, rescaling or re-encoding."""
    from io import BytesIO
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError("install standard host dependencies for JPEG projection") from exc
    if (len(crop) != 4 or not all(type(i) is int for i in crop)):
        raise ValueError("invalid JPEG crop")
    l,t,r,b = crop
    with Image.open(BytesIO(data), formats=["JPEG"]) as source:
        w,h = source.size
        if full_width and 0 <= l < r <= w:
            l,r = 0,w
        if (max(w,h) > 8192 or w*h > 8388608 or not 0 <= l < r <= w
                or not 0 <= t < b <= h or max(r-l,b-t) > 2048 or (r-l)*(b-t) > 2097152
                or source.getexif().get(274,1) != 1 or source.mode not in ("RGB","L")):
            raise ValueError("expected a bounded, upright JPEG view")
        gray = source.crop((l,t,r,b)).convert("L")
        return gray.tobytes().translate(bytes([1]*128+[0]*128)),r-l,b-t


def _check_repair_count(repair, batch_repair):
    if not batch_repair and len(repair["changes"]) != 1:
        raise ValueError("multiple corrections require explicit batch_repair=true")


def _registered_views(image, configs):
    import background_shapes
    import projection776
    if (type(configs) is not list or not 1 <= len(configs) <= 3
            or any(type(c) is not dict or type(c.get("view")) is not str for c in configs)
            or len({c["view"] for c in configs}) != len(configs)):
        raise ValueError("use one registration per orthographic view")
    scans, edges = [], []
    for cfg in configs:
        scan = (projection776.from_png(image[0], cfg) if image[1] == "png"
                else projection776._scan(image[0], cfg, _jpeg_mask))
        edges.extend(projection776.edge_specs(scan))
        scans.append(scan)
    if len(edges) > 8 or sum(len(e["occupied"]) for e in edges)>64:
        raise ValueError("registered views exceed projection budget")
    return dict(views=scans, format=image[1], edge_projection=edges,
                edge_sha256=background_shapes.digest(edges), requires_review=True,
                whole_drawing_verified=False, submitted=False)


class Session:
    def __init__(self, image=None):
        self.image = read_image(image) if image else None
        self.lock = threading.Lock()
        self.pending = None
        self.prepared = None
        self.binding = live.identity()
        self.reviews = {}

    def review(self, raw, suggest_repair=False, batch_repair=False, outline_crops=None, image_base64="", projection_scan=None):
        with self.lock:
            self.pending = None
            self.prepared = None
            if type(suggest_repair) is not bool or type(batch_repair) is not bool:
                raise ValueError("repair flags must be boolean")
            doc = drawing_review775.parse_document(raw)
            image = self.image
            if image_base64:
                import base64
                if image or type(image_base64) is not str or len(image_base64) > 11184812:
                    raise ValueError("provide one image up to 8 MiB, never override --image")
                image = image_bytes(base64.b64decode(image_base64, validate=True))
                if "image_sha256" not in doc:
                    doc["image_sha256"] = image[2]
            if image and doc.get("image_sha256") != image[2]:
                raise ValueError("attach the SHA-256 returned with the selected drawing")
            if outline_crops is not None and ("angled" not in doc or not image or image[1] != "png"):
                raise ValueError("outline_crops requires an angled plan and a selected PNG")
            if ("compound" in doc or "surface_sew" in doc) and not image:
                raise ValueError("supply the source image for a compound drawing review")
            registered = None
            if type(projection_scan) is dict and set(projection_scan)=={"views"}:
                if not image or not ("surface_sew" in doc or "compound" in doc):
                    raise ValueError("registered views require the original compound or sewn image")
                registered = _registered_views(image, projection_scan["views"])
                if doc.setdefault("projection_sha256",registered["edge_sha256"]) != registered["edge_sha256"]:
                    raise ValueError("registered projection changed")
            elif "projection_sha256" in doc:
                raise ValueError("re-review registered views with their original scan settings")
            model, digest = drawing_review775.split(doc)
            try:
                steps, summary, background = drawing_review775.compile_background(model, digest)
            except ValueError as error:
                if "surface_sew" in model:
                    raise
                if (suggest_repair or batch_repair) and "compound" in model:
                    import radial_repair776
                    repair = radial_repair776.suggest(model)
                    if repair:
                        _check_repair_count(repair, batch_repair)
                        if registered is not None:
                            repair["candidate_document"]["projection_sha256"] = doc["projection_sha256"]
                        fixed, renewed = drawing_review775.split(repair["candidate_document"])
                        drawing_review775.compile_background(fixed, renewed)
                        repair["candidate_digest"] = renewed
                        return dict(reviewed=False, diagnostic=str(error), repair=repair,
                                    submitted=False, nx_executed=False)
                if (suggest_repair or batch_repair) and "angled" not in model and "compound" not in model:
                    from drawing_repair775 import suggest, suggest_batch
                    repair = (suggest_batch if batch_repair else suggest)(model)
                    if repair is not None:
                        _check_repair_count(repair, batch_repair)
                        fixed = repair["candidate_document"]
                        if "reference_views" in doc:
                            fixed["reference_views"] = doc["reference_views"]
                        corrected, renewed = drawing_review775.split(fixed)
                        drawing_review775.compile_background(corrected, renewed)
                        repair["candidate_digest"] = renewed
                        return dict(reviewed=False, diagnostic=str(error), repair=repair,
                                    submitted=False, nx_executed=False)
                raise
            if registered is not None:
                summary["projection_samples"] = registered
            elif projection_scan is not None:
                if not image or not ("surface_sew" in model or "compound" in model):
                    raise ValueError("projection_scan requires a bound compound or sewn drawing")
                import projection776
                samples = (projection776.from_png(image[0], projection_scan) if image[1] == "png"
                           else projection776._scan(image[0], projection_scan, _jpeg_mask))
                summary["projection_samples"] = dict(samples, format=image[1])
                try:
                    edges = projection776.edge_specs(samples)
                except ValueError as exc:
                    summary["projection_samples"]["edge_diagnostic"] = str(exc)
                else:
                    import background_shapes
                    summary["projection_samples"].update(
                        edge_projection=edges, edge_sha256=background_shapes.digest(edges))
            if outline_crops is not None:
                contours = drawing_review775.outlines(image[0], outline_crops,
                                                       drawing_review775.projected_geometry(background))
                if not contours["verified"]:
                    return dict(reviewed=False, diagnostic="outline_conflict", plan_outlines=contours,
                                submitted=False, nx_executed=False)
                summary["plan_outlines"] = contours
            if "angled" in doc and "reference_views" in doc:
                projection = drawing_review775.projected_check(doc, background)
                if not projection["verified"]:
                    repair = None
                    if batch_repair:
                        import multifix775
                        repair = drawing_review775.propose_axis(doc) or multifix775.suggest(doc) or multifix775.outline(doc)
                    return dict(reviewed=False, diagnostic="projection_conflict", projection=projection,
                                repair=repair, submitted=False, nx_executed=False)
                summary["plan_projection"] = projection
            # Only a startup-selected image can authorize live review of a digest-bearing plan.
            live_allowed = ("compound" not in doc and "surface_sew" not in doc and not image_base64 and ("image_sha256" not in doc or self.image is not None)
                            and "angled" not in doc and "reference_views" not in doc)
            if live_allowed:
                self.pending = (digest, time.monotonic()+900, plan771.canonical(doc))
            if image_base64 or registered is not None:
                # Return only the normalized plan, never inline image bytes or a local path.
                normalized = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                drawing_review775.parse_document(normalized)
                summary["drawing_json"] = normalized
            if "compound" in model or "surface_sew" in model:
                return dict(summary, background=background, reviewed=True, image_bound=True,
                            background_only=True, nx_executed=False, submitted=False,
                            section_count=len(model["section_matrix"]), whole_drawing_verified=False)
            return dict(summary, background=background, reviewed=True, image_bound=bool(image),
                        reference_views_present="reference_views" in doc, background_only=not live_allowed,
                        recovery=dict(per_step=1, total=3, requires_verified_undo=True) if live_allowed else None,
                        nx_executed=False, dimensions=doc["drawing"]["dimensions"],
                        expanded_steps=steps, target=doc["target"],
                        chains=doc.get("chains", []), hole_groups=doc.get("hole_groups", []))

    def prepare(self, digest, expected_pid):
        with self.lock:
            self.prepared = None
            if type(expected_pid) is not int or expected_pid < 1:
                raise ValueError("positive PID required")
            if not self.pending or self.pending[0] != digest or time.monotonic() >= self.pending[1]:
                raise ValueError("review required in this session")
            path = channel.state_path(live.PROFILE)
            if not path.exists():
                return dict(state="offline", submitted=False)
            if live.identity() != self.binding or path.resolve() != path or path.is_symlink():
                raise ValueError("implementation or endpoint changed")
            pin = channel.pin(path, self.binding)
            start = time.monotonic()
            meta = channel.query(path, "identify:"+digest, self.binding, pinned=pin)["result"]
            remaining = meta.get("remaining_ms")
            if type(remaining) is not int or not 0 < remaining <= 180000:
                return dict(state="not_ready", submitted=False)
            expires = min(start + remaining/1000 - 1, self.pending[1])
            if time.monotonic() >= expires:
                return dict(state="expired", submitted=False)
            pid = meta.get("pid")
            if type(pid) is not int or pid < 1:
                return dict(state="not_ready", submitted=False)
            if pid != expected_pid:
                return dict(state="wrong_nx_process", submitted=False, pid=pid, expected_pid=expected_pid)
            task = meta["task_id"]
            live.receipt_path(task)  # Validate task format before binding.
            self.prepared = (digest, task, pid, pin, expires)
            return dict(state="prepared", submitted=False, digest=digest, task_id=task, pid=pid)

    def submit(self, digest, task_id=None, pid=None):
        with self.lock:
            grant, self.prepared = self.prepared, None
            if not self.pending:
                raise ValueError("review required in this session")
            if (not grant or type(pid) is not int
                    or grant[:3] != (digest, task_id, pid) or time.monotonic() >= grant[-1]
                    or self.pending[0] != digest or live.identity() != self.binding):
                raise ValueError("review and prepare in this session first")
            path = channel.state_path(live.PROFILE)
            raw = self.pending[-1]
            if task_id in self.reviews:
                raise ValueError("already submitted; query status only")
            if len(self.reviews) >= 64:
                del self.reviews[next(iter(self.reviews))]
            self.reviews[task_id] = (raw, pid)
            self.pending = None
            tracking = dict(digest=digest, task_id=task_id, pid=pid, retry_allowed=False)
            try:
                if path.resolve() != path or path.is_symlink():
                    raise ValueError("unexpected endpoint")
                result = channel.query(path, live.REQUEST+task_id+":"+raw,
                                       self.binding, pinned=grant[3])["result"]
                if (result.get("state") == "awaiting_nx_confirmation"
                        and type(result.get("pid")) is int
                        and (result.get("digest"), result.get("task_id"), result["pid"]) == grant[:3]):
                    return dict(tracking, state="awaiting_nx_confirmation")
            except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError):
                pass
            return dict(tracking, state="uncertain", retry=False)

    def status(self, task_id, document_json="", expected_pid=None):
        import drawing_receipt776
        import re
        if not isinstance(task_id, str) or not re.fullmatch("[0-9a-f]{32}", task_id):
            raise ValueError("invalid task id")
        try:
            with self.lock:
                reviewed = self.reviews.get(task_id)
            data = drawing_receipt776.read(live.receipt_path(task_id), task_id, self.binding)
            if data["state"] == "unknown":
                return data
            if document_json or expected_pid is not None:
                if type(expected_pid) is not int or expected_pid < 1:
                    raise ValueError("expected PID required with reviewed plan")
                supplied = (plan771.canonical(plan771.parse(document_json)), expected_pid)
                if reviewed and supplied != reviewed:
                    raise ValueError("session review mismatch")
                reviewed = supplied
            matched = False
            if reviewed:
                raw, pid = reviewed
                doc = plan771.parse(raw)
                if live.identity() != self.binding or (self.image and doc.get("image_sha256") != self.image[2]):
                    raise ValueError("current implementation or selected image differs from review")
                if not drawing_receipt776.verify_review(data, doc, pid):
                    raise ValueError("review mismatch")
                matched = True
            return dict(data, review_matched=matched)
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, OverflowError):
            return dict(state="unknown", task_id=task_id, retry_allowed=False)


def serve(image_path):
    from mcp.server.fastmcp import FastMCP, Image
    from pydantic import StrictBool, StrictInt
    mcp = FastMCP("nxak-drawing")
    agent = Session(image_path)

    @mcp.tool()
    def nxak_drawing_read() -> list:
        """Return the explicitly selected drawing to the vision agent with its image_sha256 and plan contract.
        Without a file use the user's attached image. Read every view, identify missing sizes, include independent hole_groups and review for background modeling."""
        contract = (Path(__file__).parent / "DRAWING771.md").read_text("utf8")
        if not agent.image:
            return ["Use an attached drawing in this conversation.\n"+contract]
        data, fmt, digest = agent.image
        return ["image_sha256="+digest+"\n"+contract, Image(data=data, format=fmt)]

    @mcp.tool()
    def nxak_drawing_review(document_json: str, suggest_repair: StrictBool = False, batch_repair: StrictBool = False,
                            outline_crops: dict[str, list[int]] | None = None,
                            image_base64: str = "", projection_scan: dict[str, object] | None = None) -> dict[str, object]:
        """Validate your own JSON drawing interpretation and ordered features. Returns digest and expansion.
        For a user-provided attachment, optional raw image_base64 (PNG/JPEG, <=8 MiB) binds this review only.
        No paths or URLs. Use returned drawing_json and digest for background submission. Never replace --image.
        For an angled plan with a bound PNG, outline_crops gives top/front/right [left,top,right,bottom] pixels.
        For a compound or sewn PNG/JPEG, projection_scan accepts crop, origin_px, px_per_mm, row_pixels, crossings, view (XY/XZ/YZ), min_width_px and clearance_px. For annotated multi-view drawings supply independent full view_span_px=[leftmost,rightmost] within crop and ignore_thin_px only for identified annotation columns. Review projection_samples before using background inspection. If edge_projection is available, preserve edge_sha256 before measuring.
        For new jobs pass projection_scan={"views":[one to three distinct scan configs]} to bind
        edge bands into drawing_json and digest before submission. Max 8 rows, 64 endpoints in total.
        For surface_sew supply the source image, drawing title, units mm, explicit assumptions and independent section_matrix. Background only.
        For background compound drawings supply the source image, dimension refs and section_matrix.
        Use reference_views for independent drawing checks. Angled plans and reference_views are background only.
        Set suggest_repair=true for one correction or batch_repair=true for independently marked hole groups. Re-review any returned candidate_document.
        Check background.ready for optional compound submit_arguments. No NX call. Disclose all estimates. See nxak_drawing_read for the exact schema."""
        return agent.review(document_json, suggest_repair, batch_repair, outline_crops, image_base64, projection_scan)

    @mcp.tool()
    def nxak_drawing_prepare(digest: str, expected_pid: StrictInt) -> dict[str, object]:
        """After review, identify the intended waiting NX PID. Retain task_id before submit. No modeling."""
        return agent.prepare(digest, expected_pid)

    @mcp.tool()
    def nxak_drawing_submit(digest: str, task_id: str, pid: StrictInt) -> dict[str, object]:
        """Request one reviewed plan on a waiting drawing_live771.py. NX confirmation required.
        Do not retry on uncertain outcome. Preserve task_id and verify final receipt."""
        return agent.submit(digest, task_id, pid)

    @mcp.tool()
    def nxak_drawing_status(task_id: str, document_json: str = "", expected_pid: StrictInt | None = None) -> dict[str, object]:
        """Read only. After restart supply original reviewed document_json and expected_pid together.
        Require completed and review_matched=true for verified completion. Never resubmit on uncertainty."""
        return agent.status(task_id, document_json, expected_pid)

    import compound_front776
    compound_front776.register(mcp)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path)
    serve(parser.parse_args().image)
