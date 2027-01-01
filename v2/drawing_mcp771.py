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
import drawing_background775


def read_image(path):
    path = Path(path).absolute()
    if (not path.is_file() or path.resolve() != path or path.is_symlink()
            or path.suffix.lower() not in (".png", ".jpg", ".jpeg")):
        raise ValueError("select a regular PNG/JPEG drawing")
    with path.open("rb") as stream:
        data = stream.read(8*1024*1024+1)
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

    def review(self, raw, suggest_repair=False):
        with self.lock:
            self.pending = None
            doc = plan771.parse(raw)
            if self.image and doc.get("image_sha256") != self.image[2]:
                raise ValueError("attach the SHA-256 returned with the selected drawing")
            try:
                steps, summary = plan771.compile_plan(doc)
            except ValueError as error:
                if suggest_repair is True:
                    from drawing_repair775 import suggest
                    repair = suggest(doc)
                    if repair is not None:
                        return dict(reviewed=False, diagnostic=str(error), repair=repair,
                                    submitted=False, nx_executed=False)
                raise
            background = drawing_background775.candidate(doc, steps, summary)
            self.pending = (summary["digest"], time.monotonic()+900, plan771.canonical(doc))
            return dict(summary, background=background, reviewed=True, image_bound=bool(self.image),
                        recovery=dict(per_step=1, total=3, requires_verified_undo=True),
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
    def nxak_drawing_review(document_json: str, suggest_repair: bool = False) -> dict[str, object]:
        """Validate your own JSON drawing interpretation and ordered features. Returns digest and expansion.
        Set suggest_repair=true for a single marked hole correction. Re-review any returned candidate_document.
        Check background.ready for optional compound submit_arguments. No NX call. Disclose all estimates. See nxak_drawing_read for the exact schema."""
        return agent.review(document_json, suggest_repair)

    @mcp.tool()
    def nxak_drawing_submit(digest: str) -> dict[str, object]:
        """Request one reviewed plan on a waiting drawing_live771.py. NX confirmation required.
        Do not retry on uncertain outcome. Preserve task_id and verify final receipt."""
        return agent.submit(digest)

    @mcp.tool()
    def nxak_drawing_status(task_id: str) -> dict[str, object]:
        """Read the matching live receipt. Inspect repairs and step_index. Only completed counts as success."""
        return agent.status(task_id)

    mcp.run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path)
    serve(parser.parse_args().image)
