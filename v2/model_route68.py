"""Opt-in background modeling bound to a live selection, never to an open part."""
from dataclasses import dataclass
from pathlib import Path

from pydantic import StrictFloat, StrictStr

import background
import bridge_route68
import serve
from job_ledger69 import Attempt, Ledger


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

    @classmethod
    def restore(cls, attempt):
        return cls(Path(attempt.root), attempt.fingerprint, attempt.version, attempt.runner, attempt.epoch)

    def check_installation(self, roots):
        # Never use a restored path to choose an executable. First require
        # membership in this server's configured or independently discovered roots.
        rows = [r for r in bridge_route68.model.dispatch.compat_inventory.scan(roots)
                if Path(r["root"]) == self.root]
        if (len(rows) != 1 or rows[0]["fingerprint"] != self.fingerprint
                or rows[0]["version"] != self.version or Path(rows[0]["root"]) != self.root
                or background.runner_binding(background.runner(self.root)) != self.runner):
            raise ValueError("original_model_installation_changed")


def _submit_fn(target=None, before_launch=None):
    """Use the real background menu, including its shape enum and strict recipe checks."""
    menu = serve.StrictMenu("nxak_model_recipes")
    background.register(menu, target.root if target else None,
                        expected_runner=target.runner if target else None, before_launch=before_launch)
    return menu._tool_manager.get_tool("nx_background_submit").fn


class Models:
    def __init__(self, roots, sessions, active, pending):
        self.roots = roots
        self.sessions = sessions
        self.active = active
        self.pending = pending
        self.target = None
        self.ledger = Ledger(background.job_home())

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

    @staticmethod
    def _request(args):
        dims = ("length", "width", "height")
        if args["shape"] == "box":
            if args["params"] is not None:
                raise ValueError("box uses length, width and height")
            for key, fallback in zip(dims, (40., 30., 20.)):
                if args[key] is None:
                    args[key] = fallback
            data = {key[0]: args[key] for key in dims}
        else:
            if any(args[key] is not None for key in dims):
                raise ValueError("non-box shapes use params only")
            data = dict(shape=args["shape"], params=args["params"])
        background.shapes.recipe(data)
        return data

    def submit(self, epoch, args, request_id=None):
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
        # Reject invalid arguments before claiming an ID. Both this path and
        # the actual launcher use the same strict recipe validator.
        request = self._request(args)
        if request.get("shape") in ("native_edit", "face_offset", "heal_hole"):
            background._edit_source(request["params"])
        expected = background.shapes.digest(request)
        attempt = Attempt.make(target, request, request_id)
        bound = None

        def before_launch(key, digest):
            nonlocal bound
            # Waiting on another process's durable transaction can outlive
            # the NX selection. Re-scan immediately before binding the worker.
            self.sessions.refresh(self.roots, **selectors, pending=self.pending())
            if (bound is not None or digest != expected or self.pending() is not False
                    or not self.sessions.current(report)):
                raise ValueError("changed_model_submission_do_not_replay")
            self._check_home()
            actual = background.shapes.read_json(background.folder(key) / "request.json")
            if background.shapes.digest(actual) != digest:
                raise ValueError("changed_model_request_do_not_replay")
            bound = self.ledger.bind(attempt, key, digest)

        submit = _submit_fn(target, before_launch)
        if self.pending() is not False or not self.sessions.current(report):
            raise ValueError("selection_changed_or_pending_review")
        self._check_home()
        if background.runner_binding(background.runner(target.root)) != target.runner:
            raise ValueError("runner_changed_reselect")
        old = self.ledger.reserve(attempt)
        if old is not None:
            status = self.read(old)
            if status["state"] in ("failed", "interrupted", "unknown"):
                raise ValueError("uncertain_or_rejected_submission_do_not_replay")
            return dict(status, duplicate=True)
        reply = submit(**args)
        if bound is None or reply.get("task_id") != bound.task_id:
            raise ValueError("invalid_receipt_do_not_replay")
        return target.describe(reply)

    def _check_home(self):
        if self.ledger.home != background.job_home():
            raise ValueError("changed_model_job_home")

    def read(self, item, details=False):
        self._check_home()
        target = Target.restore(item)
        if item.task_id is None:
            return target.describe(dict(state="unknown", task_id=None,
                                        next_action="review_unconfirmed_reservation"))
        try:
            path = background.folder(item.task_id)
            data = background.shapes.read_json(path / "request.json")
            if background.shapes.digest(data) != item.request_sha:
                raise ValueError("changed_model_request_do_not_replay")
            result = background.status(item.task_id, details)
        except (OSError, TypeError, KeyError, OverflowError, RecursionError) as exc:
            raise ValueError("review_model_job_files_do_not_replay") from exc
        if details and result["state"] == "completed":
            saved = result["dimensions_mm"]
            if result["shape"] != "box":
                saved = dict(shape=result["shape"], params=saved)
            if (result.get("artifact_integrity") != "matched"
                    or background.shapes.digest(saved) != item.request_sha):
                raise ValueError("changed_model_receipt_do_not_replay")
        return target.describe(result)

    def recent(self):
        self._check_home()
        rows = []
        for item in self.ledger.recent():
            try:
                rows.append(self.read(item))
            except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
                rows.append(Target.restore(item).describe(dict(
                    task_id=item.task_id, state="unknown", next_action="review_job_files")))
        return dict(tasks=rows, limit=20, retry_allowed=False)


def register(server, roots, sessions, lock, active, pending):
    """Return a selection hook; all operations share the host's lock."""
    models = Models(roots, sessions, active, pending)
    template = _submit_fn()
    Shape = template.__annotations__["shape"]

    def nxak_model_submit(
        epoch: StrictStr, shape: Shape = "box", params: dict[str, object] | None = None,
        length: StrictFloat | None = None, width: StrictFloat | None = None,
        height: StrictFloat | None = None, request_id: StrictStr | None = None,
    ) -> dict[str, object]:
        with lock:
            return models.submit(epoch, dict(shape=shape, params=params, length=length,
                                             width=width, height=height), request_id)

    # This endpoint uses the selection ledger. Never suggest dropping a
    # drawing or program binding to make a static submission fit it.
    description = template.__doc__.partition(" For nxak_plan_program")[0]
    nxak_model_submit.__doc__ = (
        "Require the current nxak_live_select epoch. A request_id (1..96 ASCII letters, digits, ._-; "
        "start with a letter or digit) identifies one intent in this jobs home across restarts. "
        "Without an ID, identical inputs on this installation reuse the original task. "
        "Use a new ID only for a deliberately new job. Never replay uncertain writes. "
        "For program_digest or drawing-bound plans use nx_background_submit instead, "
        "after checking its installation. Never strip the binding. Automatic engine selection. "
        "Box uses length, width, height. Other shapes use params in mm. " + description)
    server.add_tool(nxak_model_submit)

    @server.tool()
    def nxak_model_status(
        task_id: StrictStr | None = None, request_id: StrictStr | None = None,
    ) -> dict[str, object]:
        """Recover status by task_id or request_id across restarts. Omit both to list 20 recent tasks."""
        with lock:
            if task_id is None and request_id is None:
                return models.recent()
            return models.read(models.ledger.lookup(task_id=task_id, request_id=request_id))

    @server.tool()
    def nxak_model_result(task_id: StrictStr) -> dict[str, object]:
        """Read the original task and check its saved artifact, without launching NX."""
        with lock:
            return models.read(models.ledger.lookup(task_id=task_id), True)

    @server.tool()
    def nxak_model_inspect(task_id: StrictStr, survey: bool = False,
                           section: dict[str, object] | None = None) -> dict[str, object]:
        """Reopen a verified copy on the original installation. For a standalone solid
        use survey=true for feature and topology evidence, or section with origin,
        axis, up and offsets in mm for sampled material intervals. No edits.
        """
        from p9.inspect_job import inspect_job, section_job, survey_job
        if survey and section is not None:
            raise ValueError("choose either a survey or one section")
        with lock:
            item = models.ledger.lookup(task_id=task_id)
            models.read(item, True)
            target = Target.restore(item)
            target.check_installation(roots)
            if section is not None:
                result = section_job(target.root, task_id, section)
            elif survey:
                result = survey_job(target.root, task_id)
            else:
                result = inspect_job(target.root, task_id)
            target.check_installation(roots)
            return target.describe(result)

    return models
