"""Opt-in background modeling bound to a live selection, never to an open part."""
from dataclasses import dataclass
from pathlib import Path
import re

from pydantic import StrictFloat, StrictStr

import background
import bridge_route68
import serve


@dataclass(frozen=True)
class Target:
    root: Path
    fingerprint: str
    version: str
    runner: str
    epoch: str

    def describe(self, reply):
        return dict(reply, model_version=self.version, model_fingerprint=self.fingerprint,
                    model_epoch=self.epoch, retry_allowed=False)

    def check_installation(self):
        rows = bridge_route68.model.dispatch.compat_inventory.scan([self.root])
        if (len(rows) != 1 or rows[0]["fingerprint"] != self.fingerprint
                or rows[0]["version"] != self.version or Path(rows[0]["root"]) != self.root
                or background.runner_binding(background.runner(self.root)) != self.runner):
            raise ValueError("original_model_installation_changed")


def _submit_fn(target=None):
    """Use the real background menu, including its shape enum and strict recipe checks."""
    menu = serve.StrictMenu("nxak_model_recipes")
    background.register(menu, target.root if target else None,
                        expected_runner=target.runner if target else None)
    return menu._tool_manager.get_tool("nx_background_submit").fn


class Models:
    def __init__(self, roots, sessions, active, pending):
        self.roots = roots
        self.sessions = sessions
        self.active = active
        self.pending = pending
        self.target = None
        self.attempts = {}
        self.jobs = {}

    def select(self, report):
        """Called under the host's selection lock. A missing runner still allows read-only use."""
        old, self.target = self.target, None
        report["model_ready"] = False
        if report["status"] != "selected" or report["pending"] or not self.sessions.current(report):
            return
        row = report["installation"]
        if not row["runner_present"]:
            return
        root = Path(row["root"])
        try:
            runner = background.runner_binding(background.runner(root))
        except (OSError, ValueError, RuntimeError):
            return
        target = Target(root, row["fingerprint"], row["version"], runner, report["epoch"])
        if old and old.epoch == target.epoch and old != target:
            raise ValueError("runner_changed_reselect")
        self.target = target
        report["model_ready"] = True

    def submit(self, epoch, args):
        current = self.active()
        target = self.target
        if (not current or not target or epoch != target.epoch or current[0]["epoch"] != epoch
                or self.pending() is not False):
            raise ValueError("select_current_session_without_pending_review")
        report, selectors = current
        self.sessions.refresh(self.roots, **selectors, pending=False)
        pins = self.sessions.pin(report)
        if (pins["fingerprint"] != target.fingerprint
                or Path(report["installation"]["root"]) != target.root):
            raise ValueError("rescan_changed_target")
        if args["shape"] == "box" and args["params"] is None:
            for field, default in (("length", 40), ("width", 30), ("height", 20)):
                if args[field] is None:
                    args[field] = float(default)
        attempt = epoch, background.shapes.digest(args)
        if attempt in self.attempts:
            key = self.attempts[attempt]
            if key is None:
                raise ValueError("uncertain_or_rejected_submission_do_not_replay")
            return dict(target.describe(background.status(key)), duplicate=True)
        submit = _submit_fn(target)
        if self.pending() is not False or not self.sessions.current(report):
            raise ValueError("selection_changed_or_pending_review")
        # Mark before entering the launch path. A lost response must not trigger another job.
        self.attempts[attempt] = None
        reply = submit(**args)
        key = reply["task_id"]
        if type(key) is not str or not re.fullmatch("[a-f0-9]{32}", key) or key in self.jobs:
            raise ValueError("invalid_receipt_do_not_replay")
        self.jobs[key] = target
        self.attempts[attempt] = key
        return target.describe(reply)

    def lookup(self, key):
        if key not in self.jobs:
            raise ValueError("unknown_task_for_this_agent")
        return self.jobs[key]


def register(server, roots, sessions, lock, active, pending):
    """Return a selection hook; all operations share the host's lock."""
    models = Models(roots, sessions, active, pending)
    template = _submit_fn()
    Shape = template.__annotations__["shape"]

    def nxak_model_submit(
        epoch: StrictStr, shape: Shape = "box", params: dict[str, object] | None = None,
        length: StrictFloat | None = None, width: StrictFloat | None = None,
        height: StrictFloat | None = None,
    ) -> dict[str, object]:
        with lock:
            return models.submit(epoch, dict(shape=shape, params=params, length=length,
                                             width=width, height=height))

    nxak_model_submit.__doc__ = (
        "Require the current nxak_live_select epoch. Identical inputs within an epoch reuse "
        "the original task. Never retry an uncertain launch. " + template.__doc__)
    server.add_tool(nxak_model_submit)

    @server.tool()
    def nxak_model_status(task_id: StrictStr) -> dict[str, object]:
        """Check one task submitted by this same agent process, even after switching."""
        with lock:
            return models.lookup(task_id).describe(background.status(task_id))

    @server.tool()
    def nxak_model_result(task_id: StrictStr) -> dict[str, object]:
        """Read the original task and check its saved artifact, without launching NX."""
        with lock:
            return models.lookup(task_id).describe(background.status(task_id, True))

    @server.tool()
    def nxak_model_inspect(task_id: StrictStr) -> dict[str, object]:
        """Reopen a verified copy in a separate licensed process of the original installation."""
        from p9.inspect_job import inspect_job
        with lock:
            target = models.lookup(task_id)
            target.check_installation()
            result = inspect_job(target.root, task_id)
            target.check_installation()
            return target.describe(result)

    return models
