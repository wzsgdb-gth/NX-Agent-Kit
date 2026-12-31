"""Local client for an explicitly selected P9 test-part session. No automatic write retries."""
import argparse
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path
from typing import Literal

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from resident.session import Session, discover


def plan(mode, steps):
    if mode == "undo" and steps == []:
        return []
    if mode not in ("preview", "keep") or type(steps) is not list or not 1 <= len(steps) <= 12:
        raise ValueError("Expected 1..12 steps or undo with no steps")
    lines = []
    for step in steps:
        if type(step) is not dict:
            raise ValueError("Expected a step object")
        shape = step.get("shape")
        if shape in ("shaft", "flange") and set(step) == {"shape"}:
            lines.append(shape)
        elif shape == "box" and set(step) == {"shape", "l", "w", "h"}:
            values = [step[k] for k in ("l", "w", "h")]
            if not all(type(v) in (float, int) and 1 <= v <= 100 and round(v, 3) == v for v in values):
                raise ValueError("Box sizes must be 1..100 mm with <=3 decimals")
            lines.append("box " + " ".join(format(v, ".3f") for v in values))
        else:
            raise ValueError("Use box with l,w,h or fixed shaft/flange")
    return lines


def request_id(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{32}", value):
        raise ValueError("Expected 32 lowercase hex characters")
    return value


class Writer:
    def __init__(self, root, profile):
        self.live = Session(root, profile)
        self.folder = Path.home() / ".nxak-v2" / ("p9-" + profile)
        if not self.folder.is_dir() or self.folder.resolve() != self.folder.absolute():
            raise ValueError("No local P9 session directory")
        self.profile = profile

    def status(self):
        r = self.live.ask("nx_status").get("result", {})
        if not r.get("work_part") or r.get("writer") != "p9-v2":
            raise ValueError("Select the approved P9 test part and matching p9-v2 writer")
        return r

    def submit(self, key, seq, mode, steps):
        request_id(key)
        lines = plan(mode, steps)
        status = self.status()
        if type(seq) is not int or seq != status["seq"] or not 0 <= seq < 256:
            raise ValueError("Stale sequence. Check existing receipt first.")
        if status["locked"] or len(lines) > status["remaining"] or status["bodies"] + len(lines) > 32:
            raise ValueError("Locked session or plan exceeds the remaining grant")
        if mode == "undo" and not status["undo"]:
            raise ValueError("No eligible P9 undo mark")
        if os.name != "nt":
            raise RuntimeError("Windows required for exclusive publication")
        header = " ".join([key, self.profile, str(status["session_pid"]), status["work_part_tag"],
                           str(seq), str(int(time.time())), mode])
        payload = ("\n".join([header, *lines]) + "\n").encode("ascii")
        # Reserve this ID before publication. Ambiguous publication burns the ID.
        with (self.folder / (key + ".index")).open("x", encoding="ascii") as f:
            f.write(str(seq))
            f.flush()
            os.fsync(f.fileno())
        # Only the final, non-overwriting Windows rename publishes a sequence.
        # Private staging files may survive a crash but never occupy the queue.
        with (self.folder / (key + ".payload")).open("xb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        tmp = self.folder / (key + ".tmp")
        with tmp.open("xb") as f:
            f.write(key.encode("ascii"))
            f.flush()
            os.fsync(f.fileno())
        # Keep this pointer even after the reader claims the request. A delayed
        # producer with a stale status must lose even if execution has finished.
        tmp.rename(self.folder / f"{seq}.reserved")
        return {"id": key, "seq": seq, "state": "submitted"}

    def recover(self, seq):
        """Resolve the winning reservation locally, including after the grant closes."""
        if type(seq) is not int or not 0 <= seq < 256:
            raise ValueError("Invalid sequence")
        key = request_id((self.folder / f"{seq}.reserved").read_text(encoding="ascii"))
        if (self.folder / (key + ".index")).read_text(encoding="ascii") != str(seq):
            raise ValueError("Reservation mismatch. Inspect manually.")
        result = self.receipt(key)
        if result["seq"] != seq or result["id"] != key:
            raise ValueError("Receipt mismatch. Inspect manually.")
        return result

    def receipt(self, key, stop=False):
        key = request_id(key)
        seq = (self.folder / (key + ".index")).read_text(encoding="ascii")
        if not re.fullmatch("[0-9]{1,3}", seq):
            raise ValueError("Invalid sequence")
        reservation = self.folder / (seq + ".reserved")
        if reservation.exists() and request_id(reservation.read_text(encoding="ascii")) != key:
            raise ValueError("Another request owns this sequence. Check the winning receipt.")
        output = self.folder / (seq + ".json")
        if not output.is_file():
            if stop:
                (self.folder / (key + ".stop")).touch(exist_ok=True)
            return {"id": key, "seq": int(seq), "state": "unconfirmed", "stop_requested":
                    (self.folder / (key + ".stop")).exists()}
        data = json.loads(output.read_bytes())
        if data["id"] != key or data["seq"] != int(seq):
            raise ValueError("Sequence belongs to another request. Do not retry automatically.")
        return {"id": key, "seq": int(seq), **data["outcome"]}

    def release(self):
        return self.live.ask("nx_release")["result"]


def create(writer):
    from mcp.server.fastmcp import FastMCP
    app = FastMCP("nxak_p9_test_writer")

    @app.tool()
    def p9_status() -> dict[str, object]:
        """Check the selected session and get a fresh request_id and seq. Never retry an uncertain write."""
        return {**writer.status(), "request_id": secrets.token_hex(16)}

    @app.tool()
    def p9_submit(request_id: str, seq: int, steps: list[dict],
                  mode: Literal["preview", "keep", "undo"] = "preview") -> dict[str, object]:
        """Only in the approved new test part. 1..12 steps: {"shape":"box","l":40,"w":30,"h":20} or {"shape":"shaft"} or {"shape":"flange"}. Preview rolls back. Undo uses [] for last kept batch. Poll p9_receipt."""
        return writer.submit(request_id, seq, mode, steps)

    @app.tool()
    def p9_receipt(request_id: str) -> dict[str, object]:
        """Query by original ID, even after disconnect. Unconfirmed is not failure or permission to retry."""
        return writer.receipt(request_id)

    @app.tool()
    def p9_recover(seq: int) -> dict[str, object]:
        """Read the winning request by sequence in this profile. Check its ID. Never replay."""
        return writer.recover(seq)

    @app.tool()
    def p9_stop(request_id: str) -> dict[str, object]:
        """Request whole-plan rollback at the next checkpoint. Inspect the final receipt."""
        return writer.receipt(request_id, True)

    @app.tool()
    def p9_release() -> dict[str, object]:
        """Revoke this P9 session. Does not undo a completed batch."""
        return writer.release()

    return app


def profile_config(root, profile):
    return {"mcpServers": {"nxak_p9": {
        "command": sys.executable,
        "args": [str(Path(__file__).resolve()), "--root", str(root.resolve()),
                 "--profile", profile, "stdio"],
    }}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--profile")
    parser.add_argument("action", choices=["profile", "discover", "status", "stdio", "release", "receipt", "stop", "recover"])
    parser.add_argument("--id")
    parser.add_argument("--seq", type=int)
    a = parser.parse_args()
    if a.action == "discover":
        data = discover(a.root)
        data["candidates"] = [c for c in data["candidates"]
                              if (Path.home()/".nxak-v2"/("p9-"+c["profile"])).is_dir()]
    else:
        if not a.profile:
            parser.error("Select one P9 profile explicitly")
        w = Writer(a.root, a.profile)
        if a.action == "stdio":
            return create(w).run(transport="stdio")
        if a.action == "profile":
            if w.status()["locked"]:
                parser.error("Writer locked")
            data = profile_config(a.root, a.profile)
        elif a.action == "recover":
            if a.seq is None:
                parser.error("recover requires --seq")
            data = w.recover(a.seq)
        elif a.action in ("receipt", "stop"):
            data = w.receipt(a.id, a.action == "stop")
        else:
            data = w.release() if a.action == "release" else w.status()
    print(json.dumps(data))


if __name__ == "__main__":
    main()
