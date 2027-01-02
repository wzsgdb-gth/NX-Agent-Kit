"""Interactive NX Journal for one reviewed drawing plan. Python 3.7 compatible."""
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading
import time


HERE = Path(__file__).resolve().parent
ENGINE = ("solid_ops", "feature_plan", "drawing771", "operations771", "chains771", "holes771", "conflicts771", "repair771", "step_retry771", "outline776", "drawing_background775", "drawing_verify775", "plan771")
SOURCES = ("drawing_live771", "channel") + ENGINE
PROFILE = "drawing771"
REQUEST = "nxak_draw_once:"
STATUS = Path.home() / ".nxak-v2" / "drawing771-status.json"


def source(name):
    if name not in SOURCES:
        raise ValueError("unknown component")
    path = HERE / (name + ".py")
    if path.resolve() != path or not path.is_file():
        raise ValueError("missing local component")
    return path


def identity():
    digest = hashlib.sha256()
    for name in SOURCES:
        digest.update(hashlib.sha256(source(name).read_bytes()).digest())
    return PROFILE + "-" + digest.hexdigest()


def sibling(name):
    path = source(name)
    spec = importlib.util.spec_from_file_location("nxak2_draw_" + name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_engine():
    # NX may keep modules from a previous Journal in this interpreter.
    saved = {key: sys.modules[key] for key in ENGINE if key in sys.modules}
    try:
        for key in ENGINE:
            sys.modules[key] = sibling(key)
        return sys.modules["plan771"]
    finally:
        for key in ENGINE:
            sys.modules.pop(key, None)
        sys.modules.update(saved)


def receipt_path(task_id):
    if type(task_id) is not str or not re.fullmatch("[0-9a-f]{32}", task_id):
        raise ValueError("invalid drawing task id")
    path = STATUS.parent / ("drawing771-" + task_id + ".json")
    if path.resolve() != path or path.is_symlink():
        raise ValueError("redirected receipt")
    return path


def publish(record):
    path = receipt_path(record["task_id"])
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.resolve() != path.parent or path.is_symlink():
        raise ValueError("redirected state")
    fd, name = tempfile.mkstemp(dir=str(STATUS.parent))
    try:
        with os.fdopen(fd, "w", encoding="ascii") as out:
            json.dump(dict(record, updated=time.time()), out, allow_nan=False)
        if record["state"] == "awaiting_nx_confirmation":
            # Atomically claim a new receipt without replacing an earlier task.
            if os.name == "nt":
                os.rename(name, str(path))
            else:
                os.link(name, str(path))
        else:
            os.replace(name, str(path))
    finally:
        if os.path.exists(name):
            os.unlink(name)


def wait_for_request(engine, binding, task):
    channel = sibling("channel")
    stop = threading.Event()
    until = time.monotonic() + 180
    accepted = []
    reviews = {}

    def dispatch(method):
        if stop.is_set() or time.monotonic() >= until:
            return {"state": "rejected", "reason": "expired"}
        if isinstance(method, str) and re.fullmatch(r"identify:[0-9a-f]{64}", method):
            if len(reviews) >= 512:
                return dict(state="review_limit")
            ticket = task if not reviews else secrets.token_hex(16)
            if ticket in reviews or receipt_path(ticket).exists():
                return dict(state="rejected", reason="receipt_conflict")
            remaining = int((until-time.monotonic())*1000)
            if remaining <= 0:
                return dict(state="expired")
            reviews[ticket] = method[9:]
            return dict(task_id=ticket, pid=os.getpid(), remaining_ms=remaining)
        if not isinstance(method, str) or not method.startswith(REQUEST):
            return {"state": "rejected", "reason": "unknown_method"}
        ticket, sep, raw = method[len(REQUEST):].partition(":")
        if not sep or ticket not in reviews:
            return dict(state="rejected", reason="review_required")
        if not raw.isascii() or not 1 <= len(raw) <= 26000:
            return {"state": "rejected", "reason": "invalid_size_or_encoding"}
        try:
            document = engine.parse(raw)
            if engine.canonical(document) != raw:
                return dict(state="rejected", reason="noncanonical_plan")
            _, summary = engine.compile_plan(document)
        except (ValueError, TypeError, ArithmeticError, KeyError, RecursionError) as exc:
            return {"state": "rejected", "reason": "invalid_plan", "error": type(exc).__name__}
        if time.monotonic() >= until or identity() != binding:
            return {"state": "rejected", "reason": "expired_or_changed"}
        if summary["digest"] != reviews[ticket]:
            return dict(state="rejected", reason="wrong_plan")
        accepted.append((raw, summary, ticket))
        stop.set()
        return dict(state="awaiting_nx_confirmation", task_id=ticket, pid=os.getpid(),
                    digest=summary["digest"])

    endpoint = channel.state_path(PROFILE)
    if endpoint.resolve() != endpoint or endpoint.is_symlink():
        raise ValueError("unexpected endpoint")
    channel.host(endpoint, dispatch, seconds=180, stop=stop, installation_id=binding)
    return accepted[0] if accepted else None


def check(nx, session, part, target):
    if (session.Parts.Work.Tag != part.Tag or session.Parts.Display.Tag != part.Tag
            or part.PartUnits != nx.BasePart.Units.Millimeters or not part.FullPath
            or Path(part.FullPath) != target or target.exists() or target.is_symlink()):
        raise RuntimeError("expected only the generated unsaved metric work part")


def display(nx, part):
    view = part.ModelingViews.WorkView
    view.Orient(nx.View.Canned.Isometric, nx.View.ScaleAdjustment.Fit)
    view.Fit()
    view.UpdateDisplay()


def dialog(summary, task):
    missing = summary["unchecked_cuts"]
    warning = ("Unmeasured cylindrical cuts (steps): " +
               ", ".join(map(str, missing[:12])) + (" ..." if len(missing) > 12 else "")
               if missing else "No ungrouped cylindrical cuts.")
    size = " x ".join(format(value, ".8g") for value in summary["size_mm"])
    return "\n".join([
        "Build ONE new unsaved metric part from the Agent's plan?",
        "No save or export. Do not switch parts. Review dimensions before use.",
        "NX PID %d    Task " % os.getpid() + task[:12] + "    Plan " + summary["digest"][:16],
        "Size (mm) " + size + "    Operations " + str(summary["operations"]),
        "Stages " + str(len(summary["stages"])),
        "Equivalent retries after verified undo: once per step, up to 3 total.",
        warning,
        "Checks declared centers, diameters and axial wall spans. Threads and open cuts not certified.",
        "Drawing " + summary["title"],
        "Volume check " + ("yes" if summary.get("volume_checked") else "no")
        + "    Unused dimensions " + str(len(summary.get("unused", []))),
        "Chains %d    Hole locations %d" % (summary.get("chain_count", 0), summary.get("hole_count", 0)),
        "Assumptions (" + str(len(summary["assumptions"])) + ")",
    ] + ["- " + text for text in summary["assumptions"]])


def step_index(error, count):
    for _ in range(8):
        if error is None:
            break
        step = getattr(error, "step_index", None)
        match = re.match(r"step ([0-9]{1,3}) \(", str(error))
        if match:
            step = int(match.group(1))
        if type(step) is int and 1 <= step <= count:
            return step
        error = error.__cause__
    return None


def execute(nx, session, ask):
    binding = identity()
    engine = load_engine()
    if binding != identity():
        return dict(state="plan_changed")
    try:
        received = wait_for_request(engine, binding, secrets.token_hex(16))
    except FileExistsError:
        return dict(state="endpoint_busy")
    if received is None:
        return dict(state="expired")
    raw, summary, task = received
    record = dict(task_id=task, pid=os.getpid(), binding=binding, stages=0, repairs=[],
                  retry_allowed=False, saved=False)

    def report(state):
        record["state"] = state
        publish(record)
        return record

    record.update(digest=summary["digest"], operations=summary["operations"],
                  image_sha256=summary.get("image_sha256", ""),
                  volume_checked=summary.get("volume_checked", False),
                  chain_count=summary.get("chain_count", 0), hole_count=summary.get("hole_count", 0),
                  unchecked_cuts=summary["unchecked_cuts"],
                  stage_count=len(summary["stages"]))
    report("awaiting_nx_confirmation")
    until = time.monotonic() + 300
    mark = None
    try:
        if ask("NXAK Drawing | Confirm", dialog(summary, task)) != 1:
            return report("cancelled")
        if time.monotonic() >= until:
            return report("expired")
        document = engine.parse(raw)
        _, reviewed = engine.compile_plan(document)
        if binding != identity() or summary != reviewed:
            return report("plan_changed")
        target = STATUS.parent / ("NXAK_Drawing_" + task + ".prt")
        if target.exists() or target.is_symlink() or target.resolve() != target:
            raise ValueError("unexpected target")
        part = session.Parts.NewDisplay(str(target), nx.Part.Units.Millimeters)
        check(nx, session, part, target)
        if list(part.Features) or list(part.Bodies):
            raise ValueError("expected blank part")
        mark = session.SetUndoMark(nx.Session.MarkVisibility.Visible, "NXAK Drawing")
        report("running")

        def progress(stage):
            check(nx, session, part, target)
            if time.monotonic() >= until:
                raise TimeoutError("drawing time expired")
            record.update(stages=record["stages"] + 1, stage=str(stage)[:80])
            display(nx, part)
            report("running")
            time.sleep(1.0)

        def guard():
            check(nx, session, part, target)
            if time.monotonic() >= until or identity() != binding:
                raise RuntimeError("expired or changed plan")

        result = engine.execute(nx, session, document, progress, guard, record["repairs"])
        check(nx, session, part, target)
        if time.monotonic() >= until or identity() != binding:
            raise RuntimeError("expired or changed plan")
        bodies = list(part.Bodies)
        if (len(bodies) != 1 or not bodies[0].IsSolidBody
                or result["digest"] != summary["digest"]
                or result["operations"] != summary["operations"]
                or record["stages"] != record["stage_count"]):
            raise RuntimeError("execution did not match reviewed plan")
        volume = result["volume_mm3"]
        if type(volume) not in (int, float) or not math.isfinite(volume) or volume <= 0:
            raise RuntimeError("invalid measured volume")
        display(nx, part)
        readings = result.get("hole_readings", [])
        declared = [index for group in document.get("hole_groups", [])
                    for index in group["indices"]]
        if (len(readings) != record["hole_count"]
                or [row["index"] for row in readings] != declared):
            raise ValueError("incomplete hole readback")
        completed = dict(record, state="completed", completed_operations=result["operations"],
                         measured_holes=len(readings), hole_readings=readings,
                         solid_count=1, volume_mm3=volume,
                         bounds_mm=result["bounds_mm"], feature_count=sum(1 for _ in part.Features))
        publish(completed)
        return completed
    except (Exception, KeyboardInterrupt) as exc:
        state = "failed"
        if record["repairs"] and record["repairs"][-1]["outcome"] == "rollback_uncertain":
            state = "rollback_uncertain"
        elif mark is not None:
            state = "rollback_uncertain"
            try:
                check(nx, session, part, target)
                session.UndoToMark(mark, None)
                if not list(part.Bodies) and not list(part.Features):
                    state = "rolled_back"
            except Exception:
                pass
        record.update(error=type(exc).__name__, step_index=step_index(exc, summary["operations"]))
        report(state)
        raise


def main():
    import NXOpen
    import NXOpen.Features
    import NXOpen.GeometricUtilities
    import NXOpen.UF

    def ask(title, text):
        return NXOpen.UI.GetUI().NXMessageBox.Show(title, NXOpen.NXMessageBox.DialogType.Question, text)

    result = execute(NXOpen, NXOpen.Session.GetSession(), ask)
    if result["state"] == "endpoint_busy":
        NXOpen.UI.GetUI().NXMessageBox.Show(
            "NXAK Drawing", NXOpen.NXMessageBox.DialogType.Warning,
            "Another drawing listener or stale endpoint exists. No request accepted here. "
            "Check the intended NX PID before sending anything.")


if __name__ == "__main__":
    main()
