"""Play with Alt+F8 in interactive NX. No arbitrary plans or file inputs. Python 3.7."""

import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time


HERE = Path(__file__).resolve().parent
SOURCES = ("kart_live", "channel", "kart_engine", "feature_plan", "solid_ops", "kart_body", "kart_detail")
PROFILE = "kart770"
REQUEST = "nxak_kart_once"
STATUS = Path.home() / ".nxak-v2" / "kart770-status.json"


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
    return "kart770-" + digest.hexdigest()


def sibling(name):
    spec = importlib.util.spec_from_file_location("nxak2_kart_" + name, str(source(name)))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_engine():
    # NX keeps a Python interpreter across plays. Avoid stale sibling imports.
    names = ("solid_ops", "feature_plan", "kart_body", "kart_detail")
    saved = {n: sys.modules[n] for n in names if n in sys.modules}
    try:
        for name in names:
            sys.modules[name] = sibling(name)
        return sibling("kart_engine")
    finally:
        for name in names:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


def publish(record):
    STATUS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if STATUS.parent.resolve() != STATUS.parent or STATUS.is_symlink():
        raise ValueError("redirected state")
    fd, name = tempfile.mkstemp(dir=str(STATUS.parent))
    try:
        with os.fdopen(fd, "w", encoding="ascii") as out:
            json.dump(dict(record, updated=time.time()), out, allow_nan=False)
        os.replace(name, str(STATUS))
    finally:
        if os.path.exists(name):
            os.unlink(name)


def wait_for_request(binding, task):
    channel = sibling("channel")
    stop = threading.Event()
    until = time.monotonic() + 90

    def accept(method):
        if method != REQUEST or stop.is_set() or time.monotonic() >= until:
            raise ValueError("unsupported request")
        stop.set()
        return dict(state="awaiting_nx_confirmation", task_id=task, pid=os.getpid())

    channel.host(channel.state_path(PROFILE), accept, seconds=90,
                 stop=stop, installation_id=binding)
    return stop.is_set()


def display(nx, part):
    view = part.ModelingViews.WorkView
    view.Orient(nx.View.Canned.Isometric, nx.View.ScaleAdjustment.Fit)
    view.Fit()
    view.UpdateDisplay()


def check(nx, session, part, target):
    if (session.Parts.Work.Tag != part.Tag or session.Parts.Display.Tag != part.Tag
            or part.PartUnits != nx.BasePart.Units.Millimeters or not part.FullPath
            or Path(part.FullPath) != target or target.exists() or target.is_symlink()):
        raise RuntimeError("expected only the generated unsaved metric work part")


def execute(nx, session, ask):
    binding = identity()
    task = secrets.token_hex(16)
    record = dict(task_id=task, pid=os.getpid(), binding=binding, stages=0)

    def report(state):
        record["state"] = state
        publish(record)
        return record

    mode = ask("Wait for MCP?", "YES: wait up to 90 seconds for nxak_kart_once (NX will be busy).\n"
               "NO: continue to the local demo confirmation.\nNo changes until you confirm.")
    if mode not in (1, 2):
        return report("cancelled")
    if mode == 1:
        if not wait_for_request(binding, task):
            return report("expired")
    report("awaiting_nx_confirmation")
    until = time.monotonic() + 300
    if ask("NXAK Kart | Confirm", "Create a NEW unsaved metric part and build the fixed kart demo?\n"
           "Chassis, bumpers, wheel hubs, cockpit and ribs. Approximate, not for manufacture.\n"
           "No save or export. Do not switch parts while running.\n"
           "Task " + task[:8] + "   Plan " + binding[-12:]) != 1:
        return report("cancelled")
    if time.monotonic() >= until:
        return report("expired")
    if binding != identity():
        return report("plan_changed")

    target = STATUS.parent / ("NXAK_Kart_" + task + ".prt")
    mark = None
    try:
        if target.exists() or target.is_symlink():
            raise ValueError("unexpected target")
        engine = load_engine()
        if binding != identity():
            return report("plan_changed")
        part = session.Parts.NewDisplay(str(target), nx.Part.Units.Millimeters)
        check(nx, session, part, target)
        before = [f.Tag for f in part.Features]
        if before or list(part.Bodies):
            raise ValueError("expected blank part")
        mark = session.SetUndoMark(nx.Session.MarkVisibility.Visible, "NXAK Kart")
        report("running")

        def progress(stage):
            check(nx, session, part, target)
            if time.monotonic() >= until:
                raise TimeoutError("kart live time expired")
            record.update(stages=record["stages"] + 1, stage=str(stage)[:80])
            display(nx, part)
            report("running")
            time.sleep(1.4)

        result = engine.run(nx, session, progress)
        check(nx, session, part, target)
        if time.monotonic() >= until or identity() != binding:
            raise RuntimeError("expired or changed plan")
        solids = [b for b in part.Bodies if b.IsSolidBody]
        if len(solids) != 1 or not isinstance(result, dict):
            raise RuntimeError("no solid or invalid result")
        display(nx, part)
        if not math.isclose(result.get("volume_mm3", 0), 181960.12, abs_tol=1.0):
            raise RuntimeError("kart volume differs from verified sample")
        record.update(bounds_mm=result["bounds_mm"], solid_count=len(solids), operations=result.get("operations"), feature_count=sum(1 for _ in part.Features))
        volume = result.get("volume_mm3")
        if type(volume) in (int, float) and math.isfinite(volume) and volume > 0:
            record["volume_mm3"] = volume
        return report("completed")
    except (Exception, KeyboardInterrupt) as exc:
        state = "failed"
        if mark is not None:
            state = "rollback_uncertain"
            try:
                check(nx, session, part, target)
                session.UndoToMark(mark, None)
                if not list(part.Bodies) and [f.Tag for f in part.Features] == before:
                    state = "rolled_back"
            except Exception:
                pass
        record.update(error=type(exc).__name__)
        report(state)
        raise


def main():
    import NXOpen
    import NXOpen.Features
    import NXOpen.GeometricUtilities
    import NXOpen.UF

    def ask(title, text):
        return NXOpen.UI.GetUI().NXMessageBox.Show(title, NXOpen.NXMessageBox.DialogType.Question, text)

    execute(NXOpen, NXOpen.Session.GetSession(), ask)


if __name__ == "__main__":
    main()
