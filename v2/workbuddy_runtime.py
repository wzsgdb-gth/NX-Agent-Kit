"""Opt-in V2 stdio adapter for the seven local WorkBuddy nx_runtime inputs.

Only V2 task IDs are resolved. The saved artifact digest does not certify
reopened geometry. GUI observations and cancellation are bound to one session.
"""
import argparse
import importlib
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic import StrictFloat

import background as bg
import gui as windows
import serve


SUBMIT = "nx_background_submit"
OBSERVE = "nx_gui_observe"
CANCEL = "nx_gui_cancel_open_dialog"
NAMES = frozenset((SUBMIT, OBSERVE, CANCEL, "nx_background_status",
                   "nx_background_result", "nx_status", "nx_toolbox"))


def runner_pin(root):
    if sys.platform == "win32":
        try:
            return bg.runner_binding(bg.runner(root))
        except (OSError, ValueError, RuntimeError):
            pass
    return None


def gui_available(root):
    if sys.platform != "win32":
        return False
    try:
        for module in ("psutil", "win32gui", "win32process", "win32api"):
            importlib.import_module(module)
        for sub in ("NXBIN", "UGII"):
            exe = root / sub / "ugraf.exe"
            if exe.is_file() and exe.resolve(strict=True) == exe:
                return True
    except (ImportError, OSError, RuntimeError):
        pass
    return False


class Runtime(serve.BoundMenu):
    def __init__(self, root, background, gui):
        super().__init__("nxak_v2_workbuddy_runtime")
        self.root = root
        self.expected = serve.installation_id(root)
        self.background_enabled = background
        self.pin = runner_pin(root) if background else None
        self.gui_enabled = gui
        self.observation = None

    def unavailable(self):
        blocked = {}
        if not self.background_enabled:
            blocked[SUBMIT] = "requires --background"
        elif self.pin is None or self.pin != runner_pin(self.root):
            blocked[SUBMIT] = "runner unavailable or changed; verify installation and restart"
        if not self.gui_enabled or not gui_available(self.root):
            reason = "requires --gui" if not self.gui_enabled else "missing GUI dependencies or ugraf"
            blocked[OBSERVE] = blocked[CANCEL] = reason
            self.observation = None
        if self.selected is not None:
            blocked.update({name: "not selected" for name in NAMES - self.selected})
        if OBSERVE in blocked:
            blocked.setdefault(CANCEL, "requires observation in the same session")
        return blocked

    async def list_tools(self):
        blocked = self.unavailable()
        return [t for t in await super().list_tools() if t.name not in blocked]

    async def call_tool(self, name, arguments):
        if name not in NAMES or name in self.unavailable():
            raise ValueError("unavailable tool; refresh nx_toolbox")
        tool = self._tool_manager.get_tool(name)
        args = arguments or {}
        if tool is None or args.keys() - tool.parameters["properties"].keys():
            raise ValueError("unexpected arguments")
        if name == SUBMIT and any(type(value) not in (int, float) for value in args.values()):
            raise ValueError("expected numeric dimensions")
        return await super().call_tool(name, arguments)


def create(root, *, background=False, gui=False):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("select an NX installation directory")
    app = Runtime(root, background, gui)
    native = serve.BoundMenu("internal_runtime")
    bg.register(native, root, expected_runner=app.pin)
    windows.register(native, root)
    submit = native._tool_manager.get_tool(SUBMIT).fn
    observe = native._tool_manager.get_tool(OBSERVE).fn
    cancel = native._tool_manager.get_tool(CANCEL).fn

    def probe(method):
        try:
            reply = serve.query(serve.state_path("default"), method, app.expected)
            data = reply["result"]
            if ("error" in reply or not isinstance(data, dict)
                    or type(data.get("work_part")) is not bool
                    or (method == "nx_status" and data.get("connected") is not True)):
                raise ValueError("invalid listener response")
        except (ValueError, TypeError, KeyError, OSError, EOFError, OverflowError):
            return dict(state="offline", connected=False, work_part=None, nx_version=None,
                        hint="Start the V2 read-only Journal for the selected installation.")
        result = dict(state="connected", connected=True, work_part=data["work_part"], nx_version=None)
        if method == "nx_toolbox":
            result["api_checks"] = data.get("collections_present")
        return result

    @app.tool()
    def nx_status() -> dict[str, object]:
        """Check the selected V2 Journal. An absent listener does not prove NX is closed."""
        return probe("nx_status")

    @app.tool()
    def nx_toolbox() -> dict[str, object]:
        """Report available local tools and Journal state. No license or geometry test."""
        blocked = app.unavailable()
        return dict(probe("nx_toolbox"), visible=sorted(NAMES - blocked.keys()), hidden=blocked,
                    installation_id=app.expected, execution_verified=False)

    @app.tool()
    def nx_background_submit(
        length: StrictFloat = 40, width: StrictFloat = 30, height: StrictFloat = 20,
    ) -> dict[str, object]:
        """Start one licensed V2 block job, 0.001 to 10000 mm. Do not resubmit on uncertainty."""
        if not all(0.001 <= n <= 10000 for n in (length, width, height)):
            raise ValueError("invalid block dimensions")
        record = submit(length=length, width=width, height=height)
        return dict(record, status=record["state"])

    @app.tool()
    def nx_background_status(task_id: str) -> dict[str, object]:
        """Read a local V2 job state. Completed means saved, not reopened or verified."""
        record = bg.status(task_id)
        return dict(record, status=record["state"])

    @app.tool()
    def nx_background_result(task_id: str) -> dict[str, object]:
        """Read V2 receipt and relative path. Does not start NX. Check artifact_integrity."""
        record = bg.status(task_id, True)
        state = dict(task_id=task_id, status=record["state"])
        if "stage" in record:
            state["stage"] = record["stage"]
        return dict(state=state, result=record if record["state"] == "completed" else None,
                    reopened_verified=False)

    @app.tool()
    def nx_gui_observe() -> dict[str, object]:
        """Count matching windows and arm cancellation only for a unique foreground Open dialog."""
        app.observation = None
        info = observe()
        token = info.pop("dialog_token", None)
        if token and info["dialogs"] == 1:
            app.observation = (app.get_context().session, token)
        return dict(info, cancel_ready=app.observation is not None and CANCEL not in app.unavailable())

    @app.tool()
    def nx_gui_cancel_open_dialog() -> dict[str, object]:
        """Consume the last observation within 30 seconds. V2 rechecks and prompts locally."""
        seen, app.observation = app.observation, None
        if seen is None or seen[0] is not app.get_context().session:
            raise ValueError("observe a unique foreground Open dialog in this session first")
        return cancel(dialog_token=seen[1])

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--background", action="store_true")
    parser.add_argument("--gui", action="store_true")
    parser.add_argument("--only", action="append")
    args = parser.parse_args()
    server = create(args.root, background=args.background, gui=args.gui)
    serve.restrict(server, args.only)
    server.run(transport="stdio")
