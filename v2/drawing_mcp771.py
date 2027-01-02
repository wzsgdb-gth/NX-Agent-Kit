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


class Session:
    def __init__(self, image=None):
        self.image = read_image(image) if image else None
        self.lock = threading.Lock()
        self.pending = None
        self.binding = live.identity()

    def review(self, raw, suggest_repair=False, batch_repair=False, outline_crops=None, image_base64=""):
        with self.lock:
            self.pending = None
            doc = plan771.parse(raw)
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
            model, digest = drawing_review775.split(doc)
            try:
                steps, summary, background = drawing_review775.compile_background(model, digest)
            except ValueError as error:
                if (suggest_repair or batch_repair) and "angled" not in model:
                    from drawing_repair775 import suggest, suggest_batch
                    repair = (suggest_batch if batch_repair else suggest)(model)
                    if repair is not None:
                        fixed = repair["candidate_document"]
                        if "reference_views" in doc:
                            fixed["reference_views"] = doc["reference_views"]
                        corrected, renewed = drawing_review775.split(fixed)
                        drawing_review775.compile_background(corrected, renewed)
                        repair["candidate_digest"] = renewed
                        return dict(reviewed=False, diagnostic=str(error), repair=repair,
                                    submitted=False, nx_executed=False)
                raise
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
            live_allowed = (not image_base64 and ("image_sha256" not in doc or self.image is not None)
                            and "angled" not in doc and "reference_views" not in doc)
            if live_allowed:
                self.pending = (digest, time.monotonic()+900, plan771.canonical(doc))
            if image_base64:
                # Return only the normalized plan, never inline image bytes or a local path.
                normalized = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                plan771.parse(normalized)
                summary["drawing_json"] = normalized
            return dict(summary, background=background, reviewed=True, image_bound=bool(image),
                        reference_views_present="reference_views" in doc, background_only=not live_allowed,
                        recovery=dict(per_step=1, total=3, requires_verified_undo=True) if live_allowed else None,
                        nx_executed=False, dimensions=doc["drawing"]["dimensions"],
                        expanded_steps=steps, target=doc["target"],
                        chains=doc.get("chains", []), hole_groups=doc.get("hole_groups", []))

    def submit(self, digest):
        with self.lock:
            if not self.pending or self.pending[0] != digest or time.monotonic() >= self.pending[1]:
                raise ValueError("review required in this session")
            path = channel.state_path(live.PROFILE)
            if not path.exists():
                return dict(state="offline", submitted=False)
            if live.identity() != self.binding:
                raise ValueError("implementation changed, restart session")
            pin = channel.pin(path, self.binding)
            _, _, raw = self.pending
            self.pending = None
            try:
                result = channel.query(path, live.REQUEST+raw, self.binding, pinned=pin)["result"]
                if result["state"] == "awaiting_nx_confirmation" and result.get("digest") != digest:
                    raise ValueError("wrong plan")
                return result
            except (OSError, EOFError, ValueError, KeyError, TypeError):
                return dict(state="uncertain", retry=False)

    def status(self, task_id):
        p = live.STATUS
        if not p.exists():
            return dict(state="offline")
        if p.resolve() != p or p.is_symlink() or not p.is_file() or p.stat().st_size > 16384:
            raise ValueError("unexpected status file")
        data = json.loads(p.read_bytes())
        if data.pop("binding", None) != self.binding or not task_id or data.get("task_id") != task_id:
            return dict(state="no_matching_receipt")
        return data


def serve(image_path):
    from mcp.server.fastmcp import FastMCP, Image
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
    def nxak_drawing_review(document_json: str, suggest_repair: bool = False, batch_repair: bool = False,
                            outline_crops: dict[str, list[int]] | None = None,
                            image_base64: str = "") -> dict[str, object]:
        """Validate your own JSON drawing interpretation and ordered features. Returns digest and expansion.
        For a user-provided attachment, optional raw image_base64 (PNG/JPEG, <=8 MiB) binds this review only.
        No paths or URLs. Use returned drawing_json and digest for background submission. Never replace --image.
        For an angled plan with a bound PNG, outline_crops gives top/front/right [left,top,right,bottom] pixels.
        Use reference_views for independent drawing checks. Angled plans and reference_views are background only.
        Set suggest_repair=true for one correction or batch_repair=true for independently marked hole groups. Re-review any returned candidate_document.
        Check background.ready for optional compound submit_arguments. No NX call. Disclose all estimates. See nxak_drawing_read for the exact schema."""
        return agent.review(document_json, suggest_repair, batch_repair, outline_crops, image_base64)

    @mcp.tool()
    def nxak_drawing_submit(digest: str) -> dict[str, object]:
        """Request one reviewed plan on a waiting drawing_live771.py. NX confirmation required.
        Do not retry on uncertain outcome. Preserve task_id and verify final receipt."""
        return agent.submit(digest)

    @mcp.tool()
    def nxak_drawing_status(task_id: str) -> dict[str, object]:
        """Read the matching live receipt. Inspect repairs and step_index. Only completed counts as success."""
        return agent.status(task_id)

    import compound_front776
    compound_front776.register(mcp)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path)
    serve(parser.parse_args().image)
