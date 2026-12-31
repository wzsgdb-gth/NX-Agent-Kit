"""Opt-in V2 stdio adapter for WorkBuddy local tools and optional live reads.

Only V2 task IDs are resolved. The saved artifact digest does not certify
reopened geometry. GUI observations and cancellation are bound to one session.
"""
import argparse
import asyncio
import importlib
import math
import secrets
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic import StrictFloat

import background as bg
import channel
import gui as windows
import serve


LIST = "nx_list_bodies"
CHECK = "nx_check_body"
RELEASE = "nx_release"
LIVE = frozenset((LIST, CHECK, RELEASE))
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
    def __init__(self, root, background, gui, live):
        super().__init__("nxak_v2_workbuddy_runtime")
        self.root = root
        self.expected = serve.installation_id(root)
        self.background_enabled = background
        self.pin = runner_pin(root) if background else None
        self.gui_enabled = gui
        self.observation = None

        self.live = live
        self.inspect_names = frozenset()
        self.needs_body = frozenset()
        self.model = {}
        self.owner = None
        self.write_lock = asyncio.Lock()
        self.pending = None
        self.submitted = set()
        self.names = NAMES | LIVE if live else NAMES
        self.binding = None
        self.references = {}

    def session(self):
        try:
            return self.get_context().session
        except ValueError:
            return self  # Direct in-process calls have no MCP request context.

    def bind(self, value):
        if value != self.binding:
            self.references.clear()
            self.binding = value

    def read(self, digest, name):
        reply = channel.query(channel.state_path("default"), name, self.expected, pinned=digest)
        if "error" in reply or not isinstance(reply.get("result"), dict):
            raise ValueError("Journal read failed; refresh nx_toolbox")
        return reply["result"]

    def status(self, digest):
        result = self.read(digest, "nx_status")
        work = result.get("work_id")
        if (result.get("connected") is not True or type(result.get("work_part")) is not bool
                or (result["work_part"] and (not isinstance(work, str) or not work))
                or (not result["work_part"] and work is not None)):
            raise ValueError("missing or inconsistent Journal status")
        return work

    def discover(self, *, refresh, toolbox=False):
        try:
            digest = channel.pin(channel.state_path("default"), self.expected)
            work = self.status(digest)
            binding = (self.session(), digest, work)
            report = dict(state="connected", connected=True, work_part=work is not None,
                          nx_version=None)
            if toolbox:
                data = self.read(digest, "nx_toolbox")
                if data.get("work_part") is not report["work_part"] or self.status(digest) != work:
                    raise ValueError("work part changed")
                report["api_checks"] = data.get("collections_present")
            if refresh or self.binding == binding:
                self.bind(binding)
            else:
                self.bind(None)
            return report
        except (ValueError, TypeError, KeyError, OSError, EOFError, OverflowError, RecursionError):
            self.bind(None)
            return dict(state="offline", connected=False, work_part=None, nx_version=None,
                        hint="Refresh tools after starting the matching V2 read-only Journal.")

    def live_read(self, method):
        if self.binding is None or self.binding[0] is not self.session():
            raise ValueError("refresh nx_toolbox in this session")
        _, digest, work = self.binding
        try:
            if self.status(digest) != work:
                raise ValueError("work part changed; refresh nx_toolbox")
            result = self.read(digest, method)
            if method != RELEASE and self.status(digest) != work:
                raise ValueError("work part changed; refresh nx_toolbox")
            return result
        except Exception:
            self.bind(None)
            raise
        finally:
            if method == RELEASE:
                self.bind(None)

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
        if self.live:
            if self.binding is None:
                blocked.update(dict.fromkeys(LIVE | self.inspect_names, "refresh after connecting the V2 Journal"))
            elif self.binding[2] is None:
                blocked[LIST] = blocked[CHECK] = "requires a work part"
                blocked.update(dict.fromkeys(self.inspect_names, "requires a work part"))
        if self.selected is not None:
            blocked.update({name: "not selected" for name in self.names - self.selected})
        if self.live and LIST in blocked:
            for name in self.needs_body | {CHECK}:
                blocked.setdefault(name, "requires nx_list_bodies")
        if OBSERVE in blocked:
            blocked.setdefault(CANCEL, "requires observation in the same session")
        return blocked

    async def list_tools(self):
        if self.live and (self.selected is None or self.selected & (LIVE | self.inspect_names)):
            self.discover(refresh=True)
        blocked = self.unavailable()
        return [t for t in await super().list_tools() if t.name not in blocked]

    async def call_tool(self, name, arguments):
        if name not in self.names or name in self.unavailable():
            raise ValueError("unavailable tool; refresh nx_toolbox")
        tool = self._tool_manager.get_tool(name)
        args = arguments or {}
        if tool is None or args.keys() - tool.parameters["properties"].keys():
            raise ValueError("unexpected arguments")
        if name in self.model:
            async with self.write_lock:
                return await self.call_model(name, args)
        if name in self.inspect_names:
            for field in ("limit", "max_depth"):
                if field in args and type(args[field]) is not int:
                    raise ValueError("expected integer")
            for field in ("body", "body_id"):
                if args.get(field) is not None and type(args[field]) is not str:
                    raise ValueError("expected body reference")
        if name == SUBMIT and any(type(value) not in (int, float) for value in args.values()):
            raise ValueError("expected numeric dimensions")
        if name == CHECK:
            if not isinstance(args.get("body_id"), str):
                raise ValueError("expected body reference")
            for value in (args.get("tolerance", 0.001), 0 if args.get("expected_volume") is None else args["expected_volume"]):
                if type(value) not in (int, float) or not 0 <= value < math.inf:
                    raise ValueError("expected nonnegative finite volume and tolerance")
        return await super().call_tool(name, arguments)


    async def call_model(self, name, args):
        import task_journal as tasks
        import workbuddy_shapes as shapes

        session = self.session()
        if self.owner is not None and self.owner is not session:
            raise ValueError("start a separate process for a new modeling session")
        if name == "nx_task_status":
            if not isinstance(args.get("task_id"), str) or args["task_id"] not in self.submitted:
                raise ValueError("expected a task issued by this modeling session")
        else:
            if self.pending:
                # A claimed ticket disappears before the Journal writes its final receipt.
                # Never replace an uncertain task with another request.
                status = tasks.task_status(self.pending)
                if status["state"] not in ("completed", "cancelled", "expired"):
                    raise ValueError("check nx_task_status and NX before continuing; do not retry")
                if not tasks.receipt(self.pending).is_file():
                    raise ValueError("missing final receipt; inspect NX")
                self.pending = None
            if name in shapes.NAMES:
                shapes.validate_inputs(name, args)
            self.owner = session
        result = await self.model[name].call_tool(name, args)
        if name != "nx_task_status":
            data = result[1] if isinstance(result, tuple) else result
            if not isinstance(data, dict):
                raise ValueError("unrecognized model result; inspect NX before retrying")
            if data.get("state") == "pending_manual_review":
                self.pending = data["task_id"]
                self.submitted.add(self.pending)
                self.bind(None)
        return result


def register_model(app):
    import workbuddy_sketch
    import workbuddy_shapes
    import task_journal

    drafts = workbuddy_sketch.create(app.root)
    shapes = serve.StrictMenu("nxak_model_shapes")
    shapes.expected = app.expected
    workbuddy_shapes.register(shapes, app.root, drafts.file_session)
    if {t.name for t in shapes._tool_manager.list_tools()} != workbuddy_shapes.NAMES:
        raise ValueError("inconsistent shape registrations")

    @shapes.tool()
    def nx_task_status(task_id: str) -> dict[str, object]:
        """Inspect this session's review or completion receipt. Never resubmit uncertain work."""
        return task_journal.task_status(task_id)

    for service in (drafts, shapes):
        for tool in service._tool_manager.list_tools():
            app.add_tool(tool.fn, name=tool.name, description=tool.description)
            app.model[tool.name] = service
    app.names = app.names | app.model.keys()


def register_live(app):
    @app.tool()
    def nx_list_bodies() -> dict[str, object]:
        """List up to 50 bodies. Use only the latest returned references in this session."""
        app.references.clear()
        data = app.live_read(LIST)
        rows = data.get("objects")
        if (data.get("status") not in ("success", "partial")
                or not isinstance(rows, list) or len(rows) > 50):
            raise ValueError("invalid body list")
        refs, objects = {}, []
        for row in rows:
            if (not isinstance(row, dict) or row.get("part_id") != app.binding[2]
                    or row.get("kind") != "body" or not isinstance(row.get("id"), str)
                    or not row["id"] or row["id"] in refs.values()):
                raise ValueError("invalid or stale body reference")
            ref = "body_" + secrets.token_hex(16)
            refs[ref] = row["id"]
            objects.append(dict(row, id=ref))
        app.references = refs
        return dict(data, objects=objects)

    @app.tool()
    def nx_check_body(
        body_id: str, expected_volume: StrictFloat | None = None, tolerance: StrictFloat = 0.001,
    ) -> dict[str, object]:
        """Measure one listed solid in the displayed metric work part (up to 32 solids)."""
        tag = app.references.get(body_id)
        if tag is None:
            raise ValueError("use a current nx_list_bodies reference")
        data = app.live_read("nx_measure")
        if data.get("part_id") != app.binding[2]:
            app.bind(None)
            raise ValueError("measurement belongs to a different work part")
        matches = [row for row in data["bodies"] if row["id"] == tag]
        if len(matches) != 1:
            app.references.clear()
            raise ValueError("expected one measured solid; refresh nx_list_bodies")
        row = matches[0]
        bounds, volume = row["bounds_mm"], row["volume_mm3"]
        return dict(volume_mm3=volume, area_mm2=row["area_mm2"], bbox_mm=bounds,
                    size_mm=[high - low for high, low in zip(bounds[3:], bounds[:3], strict=True)],
                    face_count=row["face_count"], edge_count=row["edge_count"],
                    expected_volume_mm3=expected_volume,
                    volume_matches=None if expected_volume is None else abs(volume - expected_volume) <= tolerance,
                    scope="mass_and_bounds_only_not_feature_health")

    @app.tool()
    def nx_release() -> dict[str, object]:
        """End the selected V2 read-only Journal listener without closing NX or saving."""
        result = app.live_read(RELEASE)
        if result.get("release_requested") is not True or result.get("model_modified") is not False:
            raise ValueError("release not confirmed")
        return dict(result, status="success", message="V2 read-only Journal release requested.")


def create(root, *, background=False, gui=False, live=False, inspect=False, model=False):
    if inspect and not live:
        raise ValueError("--inspect requires --live")
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("select an NX installation directory")
    app = Runtime(root, background, gui, live)
    if live:
        register_live(app)
    if inspect:
        import workbuddy_inspect as detail
        detail.register(app)
        app.inspect_names = frozenset(detail.NAMES)
        app.needs_body = frozenset(detail.NEEDS_BODY)
        if (not app.needs_body <= app.inspect_names or
                {t.name for t in app._tool_manager.list_tools()} != LIVE | app.inspect_names):
            raise ValueError("inconsistent inspection registrations")
        app.names |= app.inspect_names
    if model:
        register_model(app)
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
        return app.discover(refresh=False) if live else probe("nx_status")

    @app.tool()
    def nx_toolbox() -> dict[str, object]:
        """Report available local tools and Journal state. No license or geometry test."""
        report = app.discover(refresh=True, toolbox=True) if live else probe("nx_toolbox")
        blocked = app.unavailable()
        return dict(report, visible=sorted(app.names - blocked.keys()), hidden=blocked,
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
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--gui", action="store_true")
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--model", action="store_true")
    parser.add_argument("--only", action="append")
    args = parser.parse_args()
    server = create(args.root, background=args.background, gui=args.gui, live=args.live,
                    inspect=args.inspect, model=args.model)
    serve.restrict(server, args.only)
    server.run(transport="stdio")
