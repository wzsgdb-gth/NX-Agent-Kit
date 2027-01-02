# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""One-shot NX confirmation for the reviewed compound subset. No code or paths on the wire."""
import hashlib
import importlib.machinery
import importlib.util
import math
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import threading
import time


HERE = Path(__file__).absolute().parent
PROFILE = "compound776"
PREFIX = "reviewed:"
LIMIT = 24000


def _source(name):
    if name not in ("channel", "live_compound776", "compound_front776"):
        raise ValueError("unexpected module")
    if (not HERE.is_absolute() or ".." in HERE.parts
            or str(HERE).startswith(("\\", "//"))):
        raise ValueError("local module folder required")
    for folder in (*reversed(HERE.parents), HERE):
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("redirected module folder")
    path = HERE / (name + ".py")
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
            or info.st_nlink != 1 or not 0 < info.st_size <= 524288 or path.resolve() != path):
        raise ValueError("expected local source")
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("component replaced")
        raw = stream.read(info.st_size+1)
    if len(raw) != info.st_size:
        raise ValueError("component changed")
    return path, raw


def _load(name):
    if name not in ("live_compound776", "channel"):
        raise ValueError("unexpected component")
    path, raw = _source(name)

    class Snapshot(importlib.machinery.SourceFileLoader):
        def get_code(self, fullname):
            # NX retains module and bytecode caches between Journal invocations.
            return self.source_to_code(raw, self.path)

    key = "nxak_front_" + name
    loader = Snapshot(key, str(path))
    spec = importlib.util.spec_from_file_location(key, str(path), loader=loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    if raw != _source(name)[1]:
        raise ValueError("component changed during import")
    module._loaded_sha256 = hashlib.sha256(raw).digest()
    return module


def identity(core, channel=None):
    digest = hashlib.sha256(core.binding().encode("ascii"))
    loaded = {"channel": channel, "live_compound776": core}
    for name in ("channel", "live_compound776", "compound_front776"):
        checksum = hashlib.sha256(_source(name)[1]).digest()
        module = loaded.get(name)
        if module is not None and checksum != getattr(module, "_loaded_sha256", checksum):
            raise ValueError("loaded component changed")
        digest.update(checksum)
    return PROFILE + "-" + digest.hexdigest()


def _task(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("expected live task id")
    return value


def _receipt(task):
    path = Path.home() / ".nxak-v2" / ("front-" + _task(task) + ".json")
    if path.resolve() != path or path.is_symlink():
        raise ValueError("redirected status")
    return path


def _save(state):
    path = _receipt(state["task_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            json.dump(dict(state, updated=time.time()), stream, allow_nan=False)
        os.replace(name, str(path))
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _raw(params):
    raw = json.dumps(params, separators=(",", ":"), sort_keys=True, allow_nan=False)
    if len(raw) > LIMIT or len(json.dumps(raw)) > 31000:
        raise ValueError("plan too large for a live request")
    return raw


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate status field")
    return obj


def _positive(value):
    return type(value) in (int, float) and 0 < value <= 1e17


def _read_status(path, task_id, tag, core):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
            or info.st_nlink != 1 or not 0 < info.st_size <= 16384):
        raise ValueError("invalid status file")
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("status replaced")
        raw = stream.read(info.st_size+1)
    if len(raw) != info.st_size:
        raise ValueError("status changed")
    data = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
    if type(data) is not dict or data.pop("binding", None) != tag or data.get("task_id") != task_id:
        raise ValueError("wrong status")
    fields = {"task_id", "pid", "retry_allowed", "saved", "state", "updated",
              "digest", "operations", "expected_mm3"}
    state, count = data.get("state"), data.get("operations")
    if (state not in ("awaiting_nx_confirmation", "cancelled", "expired", "running", "failed",
                      "rolled_back", "rollback_uncertain", "completed")
            or data.get("retry_allowed") is not False or data.get("saved") is not False
            or not _positive(data.get("updated")) or not _positive(data.get("expected_mm3"))
            or type(count) is not int or not 1 <= count <= 128
            or type(data.get("pid")) is not int or data["pid"] < 1
            or not re.fullmatch("[0-9a-f]{64}", data.get("digest", ""))):
        raise ValueError("invalid status")
    age = time.time()-data["updated"]
    if age < -5 or (state in ("awaiting_nx_confirmation", "running") and age >= 300):
        # A stalled NX dialog or terminated Journal is never proof of cancellation.
        raise ValueError("stale or inconsistent live clock")
    if "step" in data:
        fields.update(("step", "operation", "interim_mm3"))
        if (state in ("cancelled", "expired", "awaiting_nx_confirmation")
                or type(data["step"]) is not int or not 1 <= data["step"] <= count
                or not core.allowed_step(data.get("operation"), data["step"], count)
                or not _positive(data.get("interim_mm3"))):
            raise ValueError("invalid progress")
    if state in ("failed", "rolled_back", "rollback_uncertain", "completed"):
        fields.add("completed_steps")
        steps = data.get("completed_steps")
        if type(steps) is not int or not 0 <= steps <= count:
            raise ValueError("invalid step count")
    if state == "completed":
        fields.update(("volume_mm3", "bounds_mm", "feature_count", "solid_count"))
        bounds, measured = data.get("bounds_mm"), data.get("volume_mm3")
        if (steps != count or data.get("step") != count
                or type(data.get("solid_count")) is not int or data["solid_count"] != 1
                or type(data.get("feature_count")) is not int or data["feature_count"] < 1
                or type(bounds) is not list or len(bounds) != 6
                or any(type(n) not in (int, float) or not math.isfinite(n) for n in bounds)
                or any(bounds[i] >= bounds[i+3] for i in range(3))
                or not _positive(measured) or not all(
                    math.isclose(measured, v, rel_tol=1e-6, abs_tol=min(.001, abs(v)*1e-4))
                    for v in (data["expected_mm3"], data["interim_mm3"]))):
            raise ValueError("missing completion evidence")
    elif state in ("failed", "rolled_back", "rollback_uncertain"):
        fields.update(("error", "step_index"))
        index = data.get("step_index")
        if (not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,63}", data.get("error", ""))
                or (index is not None and (type(index) is not int or not 1 <= index <= count))):
            raise ValueError("invalid failure fields")
    if data.keys() != fields:
        raise ValueError("unexpected status fields")
    return data


class Client:
    def __init__(self):
        self.lock = threading.Lock()
        self.pending = None
        self.core = _load("live_compound776")
        self.channel = _load("channel")
        self.tag = identity(self.core, self.channel)

    def review(self, params, expected_pid=None):
        with self.lock:
            self.pending = None
            if expected_pid is not None and (type(expected_pid) is not int or expected_pid < 1):
                raise ValueError("positive NX process id required")
            raw = _raw(params)
            if identity(self.core, self.channel) != self.tag:
                raise ValueError("restart after component changes")
            summary = self.core.review(json.loads(raw), self.core.binding())
            path = self.channel.state_path(PROFILE)
            result = dict(summary, submitted=False, params=json.loads(raw), live_ready=False)
            if not path.exists():
                return result
            if path.resolve() != path or path.is_symlink():
                raise ValueError("redirected endpoint")
            pin = self.channel.pin(path, self.tag)
            start = time.monotonic()
            meta = self.channel.query(path, "identify:"+summary["digest"], self.tag, pinned=pin)["result"]
            if meta.get("state") in ("expired", "review_limit"):
                return dict(result, reason=meta["state"])
            remaining = meta.get("remaining_ms")
            if type(remaining) is not int or not 0 < remaining <= 180000:
                return dict(result, reason="listener_expired_or_incompatible")
            expiry = start + remaining / 1000.0 - 1
            if expiry <= time.monotonic():
                return dict(result, reason="listener_expired")
            task, pid = _task(meta["task_id"]), meta["pid"]
            if type(pid) is not int or pid < 1:
                raise ValueError("unexpected session")
            if expected_pid is not None and pid != expected_pid:
                return dict(result, reason="wrong_nx_process", pid=pid)
            self.pending = (expiry, summary["digest"], pin, task, pid, raw)
            return dict(result, live_ready=True, task_id=task, pid=pid)

    def submit(self, digest, task_id, pid):
        with self.lock:
            pending, self.pending = self.pending, None
            if (not pending or time.monotonic() >= pending[0] or pending[1] != digest
                    or pending[3:5] != (task_id, pid) or type(pid) is not int
                    or self.tag != identity(self.core, self.channel)):
                raise ValueError("repeat live review before submission")
            path = self.channel.state_path(PROFILE)
            try:
                if path.resolve() != path or path.is_symlink():
                    raise ValueError("redirected endpoint")
                result = self.channel.query(path, PREFIX+task_id+":"+pending[-1], self.tag, pinned=pending[2])["result"]
                if (result.get("state") == "awaiting_nx_confirmation"
                        and (result.get("digest"),result.get("task_id"),result.get("pid")) ==
                        (digest,task_id,pid)):
                    return dict(result, retry_allowed=False)
            except (OSError, ValueError, EOFError, KeyError, TypeError, AttributeError):
                pass
            return dict(state="uncertain", task_id=task_id, retry_allowed=False)

    def status(self, task_id):
        path = _receipt(task_id)
        try:
            return _read_status(path, task_id, self.tag, self.core)
        except (OSError, ValueError, TypeError, RecursionError, OverflowError):
            return dict(state="unknown", task_id=task_id, retry_allowed=False)


def register(mcp):
    from typing import Optional
    from pydantic import StrictInt

    client = Client()

    @mcp.tool()
    def nxak_compound_review(params: dict, expected_pid: Optional[StrictInt] = None) -> dict:
        """Review Python compound params for one new unsaved NX part. No write.
        For live use, run compound_front776.py in the intended NX window before review.
        Supply expected_pid for the intended NX process. Verify PID, task_id, digest, dimensions and volume. Prefer background for normal work."""
        return client.review(params, expected_pid)

    @mcp.tool()
    def nxak_compound_submit(digest: str, task_id: str, pid: int) -> dict:
        """Send the exact reviewed plan once. Manual confirmation in NX required. Never auto-retry."""
        return client.submit(digest, task_id, pid)

    @mcp.tool()
    def nxak_compound_status(task_id: str) -> dict:
        """Read one matching receipt. Only completed is successful. No save or export."""
        return client.status(task_id)

def run(nx, session, ask):
    core = _load("live_compound776")
    channel = _load("channel")
    tag = identity(core, channel)
    binding = core.binding()
    pid = os.getpid()
    reviews = {}
    stop = threading.Event()
    deadline = time.monotonic()+180
    accepted = []

    def dispatch(message):
        if stop.is_set() or time.monotonic() >= deadline:
            return dict(state="expired")
        if isinstance(message, str) and re.fullmatch(r"identify:[0-9a-f]{64}", message):
            if len(reviews) >= 512:
                return dict(state="review_limit")
            task = secrets.token_hex(16)
            reviews[task] = message[9:]
            return dict(task_id=task, pid=pid, remaining_ms=int((deadline-time.monotonic())*1000))
        if not isinstance(message, str) or not message.startswith(PREFIX):
            return dict(state="rejected")
        task, sep, raw = message[len(PREFIX):].partition(":")
        if not sep or task not in reviews:
            return dict(state="rejected")
        try:
            params = json.loads(raw)
            if _raw(params) != raw or tag != identity(core, channel):
                return dict(state="rejected")
            summary = core.review(params, binding)
        except (ValueError, ArithmeticError, TypeError, KeyError, OSError, RecursionError):
            return dict(state="rejected")
        if time.monotonic() >= deadline:
            return dict(state="expired")
        if summary["digest"] != reviews[task]:
            return dict(state="rejected")
        accepted.append((params, summary, task))
        stop.set()
        return dict(state="awaiting_nx_confirmation", digest=summary["digest"], task_id=task, pid=pid)

    path = channel.state_path(PROFILE)
    if path.resolve() != path or path.is_symlink():
        raise ValueError("unexpected endpoint")
    try:
        channel.host(path, dispatch, seconds=180, stop=stop, installation_id=tag)
    except FileExistsError:
        if accepted:
            raise
        return dict(state="endpoint_busy")
    if len(accepted) != 1:
        return dict(state="expired")
    params, summary, task = accepted[0]
    record = dict(summary, binding=tag, task_id=task, pid=pid, retry_allowed=False, saved=False)
    deadline = time.monotonic()+300

    def publish(state):
        record.update(state=state)
        _save(record)
        return record

    def guard():
        if time.monotonic() >= deadline or identity(core, channel) != tag:
            raise RuntimeError("plan expired or source changed")

    def progress(index, op, volume):
        part = session.Parts.Work
        view = part.ModelingViews.WorkView
        if index == 1:
            view.Orient(nx.View.Canned.Isometric, nx.View.ScaleAdjustment.Fit)
        view.Fit()
        view.UpdateDisplay()
        record.update(step=index, operation=op, interim_mm3=volume)
        publish("running")

    publish("awaiting_nx_confirmation")
    text = "\n".join([
        "Build ONE new unsaved metric part? No export. Do not switch parts.",
        "NX PID %d    Task %s" % (pid, task[:12]),
        "Plan " + summary["digest"][:16],
        "%d operations    %.9g mm^3" % (summary["operations"], summary["expected_mm3"]),
        "Steps: " + ", ".join(row["op"] for row in params["steps"][:8])])
    if ask("NXAK 07.76 | Compound", text) != 1:
        return publish("cancelled")
    if time.monotonic() >= deadline or tag != identity(core, channel):
        return publish("expired")
    publish("running")
    result = core.execute(nx, session, params, summary["digest"], task, binding, guard, progress)
    record.update(result)
    return publish(result["state"])


def main():
    import NXOpen
    import NXOpen.Features
    import NXOpen.GeometricUtilities
    import NXOpen.UF

    def ask(title, text):
        return NXOpen.UI.GetUI().NXMessageBox.Show(title, NXOpen.NXMessageBox.DialogType.Question, text)

    result = run(NXOpen, NXOpen.Session.GetSession(), ask)
    if result["state"] in ("endpoint_busy", "expired"):
        message = ("Another NX listener or stale endpoint exists. Check the target PID."
                   if result["state"] == "endpoint_busy" else "Listener or confirmation expired.")
        NXOpen.UI.GetUI().NXMessageBox.Show(
            "NXAK 07.76", NXOpen.NXMessageBox.DialogType.Warning,
            message + " Check task status before retrying.")


if __name__ == "__main__":
    main()
