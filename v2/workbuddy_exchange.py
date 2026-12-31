"""WorkBuddy export requests for a confirmed, saved file-session part."""
from typing import Literal

from pydantic import StrictStr

import production
import production_tools
import serve
import task_journal as tasks
import workshop
import workshop_tools


NAMES = frozenset({"nx_export"})


def _destination(filename, fmt):
    if type(filename) is not str or type(fmt) is not str or fmt not in ("step", "stl"):
        raise ValueError("expected filename and step or stl")
    name = filename if "." in filename else filename + "." + fmt
    path = workshop.step_path(name) if fmt == "step" else production.export_path(name, fmt)
    if path.exists():
        raise ValueError("choose an unused export filename")
    return name


def validate_inputs(name, args):
    if name not in NAMES or type(args) is not dict or args.keys() - {"filename", "format"}:
        raise ValueError("unsupported export request")
    _destination(args.get("filename"), args.get("format", "step"))


def register(app, service, root):
    expected = serve.installation_id(root)

    @service.tool()
    def nx_export(filename: StrictStr, format: Literal["step", "stl"] = "step") -> dict[str, object]:
        """Queue manual export of a saved test part. Simple unused test-parts filename only.
        Omit the suffix to append .step or .stl. Save again after any model changes.
        """
        tracker = app.tracker
        if tasks.bound_installation.get() != expected or tracker.installation != expected:
            raise ValueError("expected the same NX installation as the file session")
        with tracker.selected():
            identity = tracker.work_id
            snapshot = tracker.snapshot
            if (not tracker.binding.get("exists") or not isinstance(identity, list)
                    or len(identity) != 2 or type(identity[0]) is not int or identity[0] <= 0
                    or not isinstance(identity[1], str) or not identity[1].isdigit()
                    or not isinstance(snapshot, str) or not workshop.DIGEST.fullmatch(snapshot)
                    or tasks.bound_work.get() != dict(name=tracker.part, binding=tracker.binding, id=identity)):
                raise ValueError("confirm open/save of a measured test part before export")
            name = _destination(filename, format)
            if format == "step":
                return workshop_tools.submit("export_step", {"path": name}, snapshot)
            return production_tools.submit("stl", {"filename": name, "snapshot": snapshot})
