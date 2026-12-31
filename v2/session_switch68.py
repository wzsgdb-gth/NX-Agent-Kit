"""Process selection state for one local Agent. No loading, grants or write retries."""
from copy import deepcopy
from threading import Lock
from uuid import uuid4

import bridge_route68


class SessionSwitch:
    """Refresh with the actual pending-review flag on each observation.

    Omitting selectors follows the sole recognized session only when no other
    processes are present. An explicit selector applies to one observation.
    A generation identifies a continuous selection, never an NX authorization.
    """

    def __init__(self):
        self._lock = Lock()
        self._generation = 0
        self._active = None

    def refresh(self, roots, *, pid=None, fingerprint=None, pending=False):
        with self._lock:
            previous = self._active
            # Do not keep a usable selection if the scan itself raises.
            self._active = None
            if type(pending) is not bool:
                raise ValueError("supply a boolean review state")
            report = bridge_route68.inspect(roots, pid=pid, fingerprint=fingerprint)
            selected = report["status"] == "selected"
            same = bool(selected and previous and previous["binding"] == report["binding"])
            if pending and selected and not same:
                report = {key: value for key, value in report.items()
                          if key not in ("installation", "process", "binding")}
                report.update(status="pending_review", next_action="resolve_existing_review")
                selected = False

            invalidate = previous is not None and not same
            if invalidate or (selected and not same):
                self._generation += 1
            if selected:
                transition = "unchanged" if same else "switched" if previous else "acquired"
                report["epoch"] = previous["epoch"] if same else uuid4().hex
                self._active = deepcopy(report)
            else:
                transition = "lost" if previous else "unbound"
            return dict(report, generation=self._generation, transition=transition,
                        invalidate_references=invalidate, pending=pending)

    def _matches(self, report):
        return (self._active is not None and type(report) is dict
                and type(report.get("generation")) is int
                and report["generation"] == self._generation
                and all(report.get(k) == self._active[k]
                        for k in ("epoch", "status", "binding", "installation", "process")))

    def current(self, report):
        """Check the last refresh only. A live operation must still verify its pins."""
        with self._lock:
            return self._matches(report)

    def pin(self, report):
        """Return selected identity for agent_local.run, never a bridge binding."""
        with self._lock:
            if not self._matches(report):
                raise ValueError("rescan_changed_target")
            return dict(self._active["process"],
                        fingerprint=self._active["installation"]["fingerprint"])
