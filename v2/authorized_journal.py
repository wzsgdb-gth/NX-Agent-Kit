"""Run one staged, reviewed creation plan on the NX thread. Python 3.7."""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path


def sibling(name):
    path = Path(__file__).resolve().with_name(name + ".py")
    spec = importlib.util.spec_from_file_location("nxak2_authorized_" + name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tasks = sibling("task_journal")
geometry = sibling("solid_ops")
production = sibling("production")


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("duplicate field")
        data[key] = value
    return data


def local(path):
    if path.parent.resolve() != path.parent.absolute() or path.is_symlink():
        raise ValueError("redirected path")
    return path


def read(path):
    if not local(path).is_file() or path.stat().st_nlink != 1:
        raise ValueError("missing private file")
    with path.open("rb") as stream:
        raw = stream.read(32769)
    if len(raw) > 32768:
        raise ValueError("oversized approval data")
    return raw


def binding(task_id):
    tasks.receipt(task_id)
    folder = tasks.ticket().parent / "approvals"
    path = folder / (task_id + ".staged")
    raw = read(path)
    stamp = json.loads(raw, object_pairs_hook=unique)
    production.fields(stamp, "grant raw task_id")
    grant = stamp["grant"]
    data = stamp["raw"].encode("ascii")
    if stamp["task_id"] != task_id or hashlib.sha256(data).hexdigest() != grant:
        raise ValueError("approval mismatch")
    if read(folder / (grant + ".claimed")) != b"":
        raise ValueError("missing grant claim")
    reviewed = json.loads(data, object_pairs_hook=unique)
    return folder, grant, reviewed, raw


class Halt(RuntimeError):
    pass


def check(data, stamp, session, nx):
    task_id = data["id"]
    folder, grant, approval, raw = binding(task_id)
    if raw != stamp:
        raise Halt("approval_changed")
    if local(folder / (grant + ".revoked")).exists():
        raise Halt("revoked")
    if local(folder / (task_id + ".stop")).exists():
        raise Halt("stopped")
    now = time.time()
    if not all(
        type(t) in (int, float) and 0 <= now - t <= 900
        for t in (data["created"], approval["created"])
    ):
        raise Halt("expired")
    for record in (approval, approval["review"]):
        pid = record.get("session_pid")
        if type(pid) is not int or pid <= 0 or pid != os.getpid():
            raise Halt("wrong_session")
    tasks.verify_installation(data)
    part = session.Parts.Work
    if (
        part is None
        or str(part.Tag) != data["job"]["params"]["part"]
        or session.Parts.Display.Tag != part.Tag
        or part.PartUnits != nx.BasePart.Units.Millimeters
    ):
        raise Halt("wrong_part")


def finish(target, record):
    fd, name = tempfile.mkstemp(dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical(record))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, str(target))
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return record


def run(nx, session, approve):
    source = tasks.ticket()
    raw = read(source)
    data = json.loads(raw, object_pairs_hook=unique)
    production.fields(data, "job id installation_id created approval")
    job = data["job"]
    if job["op"] != "production" or job["kind"] != "script":
        raise ValueError("only reviewed creation plans accepted")
    volumes = production.validate(geometry, job)
    task_id = data["id"]
    folder, grant, approval, stamp = binding(task_id)
    if "resident" in approval["review"] and not re.fullmatch(
        r"res[0-9a-f]{24}", approval["review"]["resident"]
    ):
        raise ValueError("invalid resident id")
    if grant != data["approval"]:
        raise ValueError("wrong grant")
    reviewed = {"installation_id": data["installation_id"], "params": job["params"]}
    for field in ("resident", "session_pid"):
        if field in approval["review"]:
            reviewed[field] = approval["review"][field]
    if canonical(reviewed) != canonical(approval["review"]):
        raise ValueError("approved plan changed")
    target = local(tasks.receipt(task_id))
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(canonical({"state": "review_or_execution"}))
    mark = None
    index = 0
    try:
        if read(source) != raw:
            raise Halt("ticket_changed")
        local(folder / (grant + ".executed")).touch(mode=0o600, exist_ok=False)
        source.unlink()
        check(data, stamp, session, nx)
        before = production.check(geometry, nx, session, job)
        if approve(task_id, canonical(reviewed).decode("ascii"), volumes) is not True:
            raise Halt("declined")
        check(data, stamp, session, nx)
        if before != production.check(geometry, nx, session, job):
            raise Halt("model_changed")
        mark = session.SetUndoMark(
            nx.Session.MarkVisibility.Visible, "NXAK reviewed batch"
        )
        for index, item in enumerate(job["params"]["ops"], 1):
            check(data, stamp, session, nx)
            step = {"op": "production", "kind": item["op"], "params": item["params"]}
            production.apply(geometry, nx, session, step, mark)
            check(data, stamp, session, nx)
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 - NX exceptions require rollback and a receipt
        reason = str(exc) if isinstance(exc, Halt) else "execution_error"
        state = {
            "expired": "expired",
            "declined": "cancelled",
            "revoked": "cancelled",
            "stopped": "cancelled",
        }.get(reason, "failed")
        if mark is not None:
            state = "rollback_uncertain"
            try:
                if session.Parts.Work.Tag == session.Parts.Display.Tag == before[0]:
                    session.UndoToMark(mark, None)
                    if production.check(geometry, nx, session, job) == before:
                        state = "rolled_back"
            except Exception:  # noqa: BLE001 - never retry an uncertain undo
                state = "rollback_uncertain"
        result = {"state": state, "reason": reason}
        if index:
            result["failed_item"] = index
        return finish(target, result)
    return finish(target, {"state": "completed", "verified_steps": index})


def control(task_id, action):
    target = local(tasks.receipt(task_id))
    if action == "status":
        if target.exists():
            return json.loads(read(target), object_pairs_hook=unique)
        return tasks.task_status(task_id)
    if action not in ("stop", "revoke"):
        raise ValueError("invalid action")
    folder, grant, _, _ = binding(task_id)
    marker = local(
        folder / (grant + ".revoked" if action == "revoke" else task_id + ".stop")
    )
    try:
        marker.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        pass
    return {"task_id": task_id, "requested": action}


def cli():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    for action in ("stop", "revoke", "status"):
        mode.add_argument("--" + action)
    args = parser.parse_args()
    try:
        action, key = next((a, k) for a, k in vars(args).items() if k is not None)
        print(json.dumps(control(key, action)))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        parser.exit(
            2,
            "Check task id, staged approval and receipt. Do not retry an uncertain operation.\n",
        )


def main():
    import NXOpen
    import NXOpen.Features
    import NXOpen.UF

    session = NXOpen.Session.GetSession()

    def approve(task_id, review, volumes):
        listing = session.ListingWindow
        listing.Open()
        listing.WriteLine("NXAK reviewed batch " + task_id)
        listing.WriteLine("Work part: " + str(session.Parts.Work.Leaf))
        for line in json.dumps(json.loads(review), indent=2).splitlines():
            listing.WriteLine(line)
        listing.WriteLine("Expected volumes (mm3): " + json.dumps(volumes))
        return (
            NXOpen.UI.GetUI().NXMessageBox.Show(
                "NXAK batch",
                NXOpen.NXMessageBox.DialogType.Question,
                "Review all steps in Listing Window. If not visible, choose No.\nTask "
                + task_id
                + "\nWork part: "
                + str(session.Parts.Work.Leaf)
                + "\nExecute "
                + str(len(volumes))
                + " creation steps now?",
            )
            == 1
        )

    result = run(NXOpen, session, approve)
    session.ListingWindow.Open()
    session.ListingWindow.WriteLine(json.dumps(result))


if __name__ == "__main__":
    if any(
        arg in ("--stop", "--revoke", "--status", "--help", "-h")
        for arg in getattr(sys, "argv", [])[1:]
    ):
        cli()
    else:
        main()
