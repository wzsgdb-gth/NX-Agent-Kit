# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""V1 input adapters. Only a pinned preview can receive one undo request."""

import json
import math
import re
import threading
import time

from pydantic import StrictBool, StrictFloat, StrictInt

import channel
import production
import scripts
import solid_ops
import task_journal


def _review(ops, part=None, run_id=None):
    """Validate the exact V2 body operations, without a ticket or code execution."""
    if run_id is not None and not re.fullmatch("[a-f0-9]{32}", run_id):
        raise ValueError("expected a 32-character lowercase hex run_id")
    params = {"ops": ops}
    kind = "batch"
    if part is not None:
        kind = "script"
        params["part"] = solid_ops.tag(part)
    job = {"op": "production", "kind": kind, "params": params}
    if len(json.dumps(job, allow_nan=False)) > 24576:
        raise ValueError("review plan too large")
    volumes = production.validate(solid_ops, job)
    return {
        "state": "review_only",
        "executed": False,
        "submitted": False,
        "model_modified": False,
        "run_id": run_id,
        "persistent_report": False,
        "validated_job": job,
        "expected_volumes_mm3": volumes,
        "next_action": "Review the fixed operations and selected work part. "
                       "Staging and NX approval are separate. No V1 script was executed.",
    }


def _active(task_id):
    path = task_journal.receipt(task_id)
    if (not path.is_file() or path.is_symlink() or path.stat().st_size > 1024
            or task_journal.task_status(task_id)["state"] != "review_or_execution"):
        raise ValueError("expected a current preview task in review_or_execution")


def register(server):
    lock = threading.Lock()
    binding = None
    consumed = None

    @server.tool()
    def nx_script_execute(code: str, run_id: str | None = None,
                          expected_work_part_tag: str | None = None) -> dict[str, object]:
        """Review 1..12 fixed literal shape calls only. Never run Python, write a ticket or edit NX.

        Example sphere(d=6,center=[0,0,0]). run_id is a correlation label only.
        A supplied work-part tag is preserved in the validated V2 script plan.
        """
        return _review(scripts.parse(code), expected_work_part_tag, run_id)

    @server.tool()
    def nx_gui_script(code: str) -> dict[str, object]:
        """Convert fixed literal shape calls to a V2 review plan only. No GUI access or execution."""
        return _review(scripts.parse(code))

    @server.tool()
    def nx_exec(code: str, timeout_seconds: StrictFloat | None = None) -> dict[str, object]:
        """Review fixed literal shape calls. No execution, so no execution timeout is applied."""
        if timeout_seconds is not None and (not math.isfinite(timeout_seconds) or timeout_seconds <= 0):
            raise ValueError("expected positive finite timeout")
        return _review(scripts.parse(code))

    @server.tool()
    def nx_batch(ops: list[dict[str, object]], stop_on_error: StrictBool = True) -> dict[str, object]:
        """Validate a whole fixed batch for review only. Use op and params per body, no partial runs."""
        if stop_on_error is not True:
            raise ValueError("partial execution is unsupported")
        return _review(ops)

    @server.tool()
    def nxak_control_bind_preview(task_id: str) -> dict[str, object]:
        """Select one already-running preview_journal.py task before V1 undo.

        This checks the receipt and pins the listener. Only NX can confirm a task match
        upon request. A reviewed production batch is not a preview. Never infer the ID.
        """
        nonlocal binding
        with lock:
            binding = None
            _active(task_id)
            expected = server.expected
            endpoint = channel.pin(channel.state_path("preview"), expected)
            if consumed == endpoint:
                raise ValueError("already requested on this listener, check the receipt")
            binding = (task_id, expected, endpoint, time.monotonic() + 20)
        return {"state": "selected", "task_id": task_id, "executed": False,
                "preview_match_verified": False, "requires_nx_confirmation": True}

    def undo(count):
        nonlocal binding, consumed
        with lock:
            selected, binding = binding, None
            if type(count) is not int or count != 1 or not selected:
                raise ValueError("bind one active preview with nxak_control_bind_preview first, count=1 only")
            key, expected, endpoint, deadline = selected
            if time.monotonic() >= deadline or not expected or expected != server.expected:
                raise ValueError("expired preview selection or changed installation")
            _active(key)
            # Consume before transport. A lost response must never cause a retry.
            consumed = endpoint
            try:
                reply = channel.query(channel.state_path("preview"), "undo:" + key, expected,
                                      pinned=endpoint)
            except (OSError, EOFError, ValueError, KeyError, TypeError):
                raise ValueError("preview unavailable or outcome unknown, check receipt, do not retry") from None
            wanted = {"state": "requested", "task_id": key, "requires_nx_confirmation": True}
            if (not isinstance(reply, dict) or "error" in reply or reply.get("result") != wanted
                    or reply["result"]["requires_nx_confirmation"] is not True):
                raise ValueError("preview mismatch or unknown outcome, check receipt, do not retry")
            return dict(wanted, rollback_verified=False)

    @server.tool()
    def nx_undo() -> dict[str, object]:
        """Request undo only for the explicitly bound preview. Check NX confirmation and final receipt."""
        return undo(1)

    @server.tool()
    def nx_legacy_undo(count: StrictInt = 1) -> dict[str, object]:
        """Request one explicitly bound preview rollback. Never undo older edits or repeat."""
        return undo(count)
