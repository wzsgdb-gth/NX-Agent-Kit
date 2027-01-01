"""Opt-in V2 stdio adapter for WorkBuddy local tools and optional live reads.

Only V2 task IDs are resolved. The saved artifact digest does not certify
reopened geometry. GUI observations and cancellation are bound to one session.
"""
import argparse
from contextlib import contextmanager, nullcontext
import asyncio
import importlib
import math
import secrets
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic import StrictBool, StrictFloat, StrictStr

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


class _ProcessChanged(ValueError):
    """Keep the original listener pinned but discard all object references."""


class Runtime(serve.BoundMenu):
    def __init__(self, root, background, gui, live, v1_results=False):
        super().__init__("nxak_v2_workbuddy_runtime")
        self.root = root
        self.expected = serve.installation_id(root)
        self.background_enabled = background
        self.pin = runner_pin(root) if background else None
        self.gui_enabled = gui
        self.observation = None

        self.live = live
        self.v1_results = v1_results
        self.inspect_names = frozenset()
        self.needs_body = frozenset()
        self.model = {}
        self.queries = frozenset()
        self.edit_names = frozenset()
        self.multi = frozenset()
        self.edge_sets = {}
        self.fillet_refs = {}
        self.face_refs = {}
        self.feature_refs = {}
        self.dimension_state = {}
        self.plane_refs = {}
        self.edit_validators = {}
        self.legacy_validators = {}
        self.attribute_snapshot = None
        self.selection = None
        self.owner = None
        self.write_lock = asyncio.Lock()
        self.pending = None
        self.submitted = set()
        self.names = NAMES | LIVE if live else NAMES
        self.binding = None
        self.references = {}
        self.numeric_refs = {}

    def session(self):
        try:
            return self.get_context().session
        except ValueError:
            return self  # Direct in-process calls have no MCP request context.

    def invalidate(self):
        self.references.clear()
        self.numeric_refs.clear()
        self.edge_sets.clear()
        self.fillet_refs.clear()
        self.face_refs.clear()
        self.feature_refs.clear()
        self.dimension_state.clear()
        self.plane_refs.clear()
        self.attribute_snapshot = None
        self.selection = None

    def bind(self, value):
        if value != self.binding or (value is not None and value[0] is not self.binding[0]):
            self.invalidate()
            self.binding = value

    def read(self, digest, name):
        reply = channel.query(channel.state_path("default"), name, self.expected, pinned=digest)
        if not isinstance(reply, dict) or "error" in reply or not isinstance(reply.get("result"), dict):
            raise ValueError("Journal read failed; refresh nx_toolbox")
        return reply["result"]

    @staticmethod
    def identity(result):
        work = result.get("work_id")
        if (result.get("connected") is not True or type(result.get("work_part")) is not bool
                or (result["work_part"] and (not isinstance(work, str) or not work))
                or (not result["work_part"] and work is not None)):
            raise ValueError("missing or inconsistent Journal status")
        pid = result.get("work_pid")
        if "work_pid" in result and (type(pid) is not int or pid <= 0):
            raise ValueError("invalid Journal process")
        return work, pid

    def discover(self, *, toolbox=False):
        try:
            digest = channel.pin(channel.state_path("default"), self.expected)
            work, pid = self.identity(self.read(digest, "nx_status"))
            binding = (self.session(), digest, work, pid)
            report = dict(state="connected", connected=True, work_part=work is not None,
                          nx_version=None)
            if toolbox:
                data = self.read(digest, "nx_toolbox")
                if (data.get("work_part") is not report["work_part"]
                        or self.identity(self.read(digest, "nx_status")) != (work, pid)):
                    raise ValueError("work part changed")
                report["api_checks"] = data.get("collections_present")
            self.bind(binding)
            return report
        except (ValueError, TypeError, KeyError, OSError, EOFError, OverflowError, RecursionError):
            self.bind(None)
            return dict(state="offline", connected=False, work_part=None, nx_version=None,
                        hint="Refresh tools after starting the matching V2 read-only Journal.")

    def live_read(self, method):
        if self.binding is None or self.binding[0] is not self.session():
            raise ValueError("refresh nx_toolbox in this session")
        _, digest, work, pid = self.binding

        def ensure_bound(status):
            current, process = self.identity(status)
            if current != work:
                raise ValueError("work part changed; refresh nx_toolbox")
            if process != pid:
                raise _ProcessChanged("listener is not the bound work part; refresh nx_toolbox")

        try:
            ensure_bound(self.read(digest, "nx_status"))
            result = self.read(digest, method)
            if method == "nx_status":
                ensure_bound(result)
            if method != RELEASE:
                ensure_bound(self.read(digest, "nx_status"))
            return result
        except _ProcessChanged:
            self.invalidate()
            raise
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
        if "nx_list_features" in blocked and "nx_params" in self.names:
            blocked.setdefault("nx_params", "requires nx_list_features")
        if "nx_list_edges" in blocked:
            for name in self.edit_names.intersection({"nx_edge_blend", "nx_chamfer"}):
                blocked.setdefault(name, "requires nx_list_edges")
        for read, write in (("nx_list_faces", "nx_set_face_color"),
                            ("nx_list_faces", "nx_move_face"),
                            ("nx_list_faces", "nx_delete_face"),
                            ("nx_list_planes", "nx_trim"),
                            ("nx_params", "nx_set_param"),
                            ("nx_list_faces", "nx_shell"),
                            ("nx_edges", "nx_fillet"),
                            ("nx_edges", "nx_legacy_chamfer"),
                            ("nx_list_attributes", "nx_set_attribute")):
            if read in blocked and write in self.edit_names:
                blocked.setdefault(write, "requires " + read)
        if self.v1_results:
            if "nx_mirror_body" in self.edit_names:
                blocked["nx_mirror_body"] = "numeric body tags are unavailable with --v1-results"
            for name in self.multi & {"nx_min_distance", "nx_interference"}:
                blocked[name] = "numeric body tags are unavailable with --v1-results"
        if OBSERVE in blocked:
            blocked.setdefault(CANCEL, "requires observation in the same session")
        return blocked

    async def list_tools(self):
        if self.live and (self.selected is None or self.selected & (LIVE | self.inspect_names)):
            self.discover()
        blocked = self.unavailable()
        tools = [t for t in await super().list_tools() if t.name not in blocked]
        if self.v1_results:
            from workbuddy_outputs import convert_tools
            return convert_tools(tools)
        return tools

    async def call_tool(self, name, arguments):
        if name not in self.names or name in self.unavailable():
            raise ValueError("unavailable tool; refresh nx_toolbox")
        tool = self._tool_manager.get_tool(name)
        args = arguments or {}
        if tool is None or args.keys() - tool.parameters["properties"].keys():
            raise ValueError("unexpected arguments")
        if name in ("nx_new_part", "nx_save"):
            if "overwrite" in args and type(args["overwrite"]) is not bool:
                raise ValueError("expected a JSON boolean for overwrite")
            for field in ("label", "filename"):
                if field in args and type(args[field]) is not str:
                    raise ValueError("expected a simple part name")
        if name == "nx_params":
            import workbuddy_parameters
            workbuddy_parameters.validate_inputs(name, args)
        if name in self.multi:
            import workbuddy_multi
            workbuddy_multi.validate_inputs(name, args)
        if name == "nx_pattern_plan":
            # Planning never claims a modeling session or stages a ticket.
            self.edit_validators[name](name, args)
            return await self.model[name].call_tool(name, args)
        if name in self.model:
            async with self.write_lock:
                return await self.call_model(name, args)
        if name in self.queries:
            import workbuddy_queries
            workbuddy_queries.validate_inputs(name, args)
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
        result = await super().call_tool(name, arguments)
        if name == "nx_list_edges" and self.edit_names:
            data = result[1] if isinstance(result, tuple) else result
            ref = data["body_id"]
            self.edge_sets[ref] = (data["snapshot"], {r["index"]: r["tag"] for r in data["edges"]})
        if self.v1_results:
            from workbuddy_outputs import convert_call
            try:
                return convert_call(name, result)
            except ValueError:
                if name in (LIST, "nx_list_features"):
                    self.invalidate()
                raise
        return result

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
            import workbuddy_drawing
            if name in workbuddy_drawing.NAMES:
                workbuddy_drawing.validate_inputs(name, args)
            if name == "nx_import":
                if (type(args.get("path")) is not str
                        or (args.get("save_to") is not None and type(args["save_to"]) is not str)
                        or type(args.get("overwrite", False)) is not bool
                        or type(args.get("fit", True)) is not bool):
                    raise ValueError("expected simple filenames and JSON boolean flags")
            if name == "nx_export":
                import workbuddy_exchange
                workbuddy_exchange.validate_inputs(name, args)
            if name in shapes.NAMES:
                shapes.validate_inputs(name, args)
            if name in self.legacy_validators:
                self.legacy_validators[name](name, args)
            if name in self.edit_names and name not in self.multi:
                self.edit_validators[name](name, args)
            self.owner = session
        result = await self.model[name].call_tool(name, args)
        if name != "nx_task_status":
            data = result[1] if isinstance(result, tuple) else result
            if not isinstance(data, dict):
                raise ValueError("unrecognized model result; inspect NX before retrying")
            if data.get("state") == "pending_manual_review":
                self.pending = data["task_id"]
                self.submitted.add(self.pending)
                # Preserve the ability to release the listener. Object IDs expire.
                self.invalidate()
        return result


def register_model(app, *, constraints=False, legacy_model=False):
    import workbuddy_sketch
    import workbuddy_shapes
    import task_journal

    drafts = workbuddy_sketch.create(app.root, constraints=constraints)
    app.tracker = drafts.file_session
    shapes = serve.StrictMenu("nxak_model_shapes")
    shapes.expected = app.expected
    workbuddy_shapes.register(shapes, app.root, drafts.file_session)
    if {t.name for t in shapes._tool_manager.list_tools()} != workbuddy_shapes.NAMES:
        raise ValueError("inconsistent shape registrations")

    if legacy_model:
        import workbuddy_profile663
        import workbuddy_pulley663
        for adapter in (workbuddy_profile663, workbuddy_pulley663):
            adapter.register(shapes, app.root, drafts.file_session)
            for name in adapter.NAMES:
                app.legacy_validators[name] = adapter.validate_inputs

    @shapes.tool()
    def nx_task_status(task_id: str) -> dict[str, object]:
        """Inspect this session's review or completion receipt. Never resubmit uncertain work."""
        return task_journal.task_status(task_id)

    def part_name(value):
        filename = value if value.lower().endswith(".prt") else value + ".prt"
        task_journal.part_path(filename)
        return filename

    @shapes.tool()
    def nx_new_part(label: StrictStr = "nx_mcp_v2") -> dict[str, object]:
        """Stage a new metric test part. Review in NX before using it. No replacement."""
        name = part_name(label)
        app.tracker.refresh()
        if app.tracker.part is not None:
            raise ValueError("close the current part before starting a new one")
        return app.tracker.stage("new", name)

    @shapes.tool()
    def nx_save(filename: StrictStr, overwrite: StrictBool = False) -> dict[str, object]:
        """Stage a reviewed save of the exact bound test part. No Save As or path changes."""
        name = part_name(filename)
        app.tracker.refresh()
        if app.tracker.part != name or app.tracker.binding is None:
            raise ValueError("save only the exact bound part")
        if app.tracker.binding["exists"] and not overwrite:
            raise ValueError("existing part requires explicit overwrite=true")
        return app.tracker.stage("save")

    import workbuddy_exchange
    workbuddy_exchange.register(app, shapes, app.root)
    import workbuddy_drawing
    workbuddy_drawing.register_sheet(app, shapes, app.root)
    if app.live and app.inspect_names:
        workbuddy_drawing.register_live(app, shapes, app.root)
        app.inspect_names |= workbuddy_drawing.LIVE

    @shapes.tool()
    def nx_import(
        path: StrictStr, save_to: StrictStr | None = None, overwrite: StrictBool = False,
        fit: StrictBool = True,
    ) -> dict[str, object]:
        """Review a local STEP into a new empty mm part. Optional first save to its exact .prt name."""
        import workshop
        if overwrite:
            raise ValueError("import cannot overwrite an existing part")
        source = workshop.step_path(path)
        with app.tracker.selected():
            tracker = app.tracker
            if (not app.expected or task_journal.bound_installation.get() != app.expected
                    or not tracker.work_id or tracker.binding["exists"]):
                raise ValueError("complete a new part task for this installation first")
            if save_to is not None and save_to != tracker.part:
                raise ValueError("save_to must match the exact new part name")
            params = dict(path=path, digest=workshop.step_digest(source), fit=fit, save_to=save_to)
            answer = task_journal.stage(dict(op="workshop", kind="import_bound", params=params,
                                             snapshot=None), track_file=save_to is not None)
            if save_to is not None:
                tracker.pending = answer["task_id"], "save", save_to
            return dict(answer, kind="import_bound")

    for service in (drafts, shapes):
        for tool in service._tool_manager.list_tools():
            app.add_tool(tool.fn, name=tool.name, description=tool.description)
            app.model[tool.name] = service
    app.names = app.names | app.model.keys()


@contextmanager
def resolve_selection(app, refs, *, write):
    """Bind all requested solids to one measured state and preserve operand order."""
    if not app.selection or not refs or len(refs) != len(set(refs)):
        raise ValueError("list the current bodies and select distinct references")
    tags = [app.references.get(ref) for ref in refs]
    if not all(tags) or len(tags) != len(set(tags)):
        raise ValueError("unknown or duplicate body reference")
    with app.tracker.selected() if write else nullcontext():
        identity = app.live_read("nx_status")
        current = [identity.get("work_pid"), identity.get("work_id")]
        if (type(current[0]) is not int or current[0] <= 0 or current != app.selection[0]
                or (write and current != app.tracker.work_id)):
            app.invalidate()
            raise ValueError("listener is not the bound work part")
        measured = app.live_read("nx_measure")
        snapshot = measured.get("snapshot")
        solids = measured["bodies"]
        by_id = {row["id"]: row for row in solids}
        if (not snapshot or snapshot != app.selection[1] or len(by_id) != len(solids)
                or not set(tags) <= by_id.keys() or measured.get("part_id") != current[1]):
            app.invalidate()
            raise ValueError("geometry changed; refresh the body list")
        yield tags, snapshot, by_id


def register_multi(app, *, edit, queries):
    import workbuddy_multi as adapter

    @contextmanager
    def resolve(refs, *, write):
        if (write and not edit) or (not write and not queries):
            raise ValueError("multi-body operation disabled")
        if not write:
            if any(type(i) is not int or i not in app.numeric_refs for i in refs):
                raise ValueError("use the temporary integer tags in the latest body list")
            refs = [app.numeric_refs[i] for i in refs]
        with resolve_selection(app, refs, write=write) as (tags, snapshot, _):
            yield tags, snapshot
            if not write and app.live_read("nx_measure").get("snapshot") != snapshot:
                app.invalidate()
                raise ValueError("geometry changed during query")

    service = serve.StrictMenu("nxak_multi")
    service.expected = app.expected
    service.live_read = app.live_read
    adapter.register(service, app.root, resolve)
    enabled = {name for name in adapter.NAMES if (edit if name in adapter.WRITES else queries)}
    if {t.name for t in service._tool_manager.list_tools()} != adapter.NAMES:
        raise ValueError("inconsistent multi-body registrations")
    for tool in service._tool_manager.list_tools():
        if tool.name in enabled:
            app.add_tool(tool.fn, name=tool.name, description=tool.description)
            if tool.name in adapter.WRITES:
                app.model[tool.name] = service
    app.multi = frozenset(enabled)
    app.names |= app.multi
    app.inspect_names |= app.multi
    app.needs_body |= app.multi
    app.edit_names |= app.multi & adapter.WRITES


def register_edit(app):
    import workbuddy_edit as adapter

    @contextmanager
    def resolve(body_id, *, edges=None):
        with resolve_selection(app, [body_id], write=True) as (tags, snapshot, by_id):
            tag = tags[0]
            if edges is not None:
                stamp, indices = app.edge_sets.get(body_id, (None, {}))
                if snapshot != stamp or not set(edges) <= indices.keys():
                    raise ValueError("use explicitly listed edges from this selection")
                check = app.live_read("nx_list_edges:" + tag)
                fresh = {r["index"]: r["tag"] for r in check["edges"]}
                if (check.get("body_id") != tag or check.get("snapshot") != stamp or
                        any(fresh.get(i) != indices[i] for i in edges)):
                    app.invalidate()
                    raise ValueError("edges changed; refresh the body list")
            yield tag, snapshot, by_id[tag]["bounds_mm"]

    service = serve.StrictMenu("nxak_review_edits")
    service.expected = app.expected
    adapter.register(service, app.root, resolve)
    import workbuddy_copy
    workbuddy_copy.register(service, app.root, resolve)
    import workbuddy_mirror66
    import workbuddy_hole66
    import workbuddy_pattern66
    import workbuddy_cut66
    import workbuddy_surface66
    import workbuddy_shell663
    additions = (workbuddy_mirror66, workbuddy_hole66, workbuddy_pattern66, workbuddy_cut66, workbuddy_surface66, workbuddy_shell663)
    for module in additions:
        module.register(service, app.root, app)
    import workbuddy_selection as selection
    selection.register(app, service, resolve_selection)
    for module in (adapter, workbuddy_copy, *additions, *selection.ADAPTERS):
        for name in module.NAMES:
            if name in app.edit_validators:
                raise ValueError("duplicate edit validator")
            app.edit_validators[name] = module.validate_inputs
    app.edit_names = frozenset(app.edit_validators)
    if {t.name for t in service._tool_manager.list_tools()} != app.edit_names:
        raise ValueError("inconsistent edit registrations")
    for tool in service._tool_manager.list_tools():
        app.add_tool(tool.fn, name=tool.name, description=tool.description)
        app.model[tool.name] = service
    app.names |= app.edit_names
    app.inspect_names |= app.edit_names
    app.names |= {"nx_params"}
    app.inspect_names |= {"nx_params"}
    app.needs_body |= app.edit_names - workbuddy_pattern66.NAMES - workbuddy_surface66.NAMES - {"nx_view", "nx_set_attribute", "nx_datum_plane", "nx_set_param"}


def register_live(app):
    @app.tool()
    def nx_list_bodies() -> dict[str, object]:
        """List up to 50 bodies. Use only the latest returned references in this session."""
        app.invalidate()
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
        if (app.edit_names or (app.multi and not app.v1_results)) and refs:
            identity = app.live_read("nx_status")
            measured = app.live_read("nx_measure")
            if measured.get("part_id") != app.binding[2] or not measured.get("snapshot"):
                raise ValueError("cannot establish editing snapshot")
            app.selection = ([identity.get("work_pid"), identity.get("work_id")], measured["snapshot"])
        if app.multi and not app.v1_results:
            for item in objects:
                # Exactly representable in JSON clients and outside native tag range.
                number = (1 << 48) + secrets.randbits(48)
                if number in app.numeric_refs:
                    app.invalidate()
                    raise ValueError("refresh the body list")
                app.numeric_refs[number] = item["id"]
                item["tag"] = number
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
            app.invalidate()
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


def create(root, *, background=False, gui=False, live=False, inspect=False, model=False,
           edit=False, queries=False, v1_results=False, constraints=False, legacy_model=False):
    if legacy_model and not model:
        raise ValueError("--legacy-model requires --model")
    if constraints and not model:
        raise ValueError('--constraints requires --model')
    if edit and not (live and inspect and model):
        raise ValueError("--edit requires --live --inspect --model")
    if queries and not (live and inspect):
        raise ValueError("--queries requires --live --inspect")
    if inspect and not live:
        raise ValueError("--inspect requires --live")
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("select an NX installation directory")
    app = Runtime(root, background, gui, live, v1_results)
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
    if queries:
        import workbuddy_queries
        workbuddy_queries.register(app)
        app.queries = frozenset(workbuddy_queries.NAMES)
        app.inspect_names |= app.queries
        app.needs_body |= workbuddy_queries.NEEDS_BODY
        app.names |= app.queries
    if model:
        register_model(app, constraints=constraints, legacy_model=legacy_model)
    if edit:
        register_edit(app)
    if edit or queries:
        register_multi(app, edit=edit, queries=queries)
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
        return app.discover() if live else probe("nx_status")

    @app.tool()
    def nx_toolbox() -> dict[str, object]:
        """Report available local tools and Journal state. No license or geometry test."""
        report = app.discover(toolbox=True) if live else probe("nx_toolbox")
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
                    reopened_verified=record.get("reopened") is True)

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
    parser.add_argument("--legacy-model", action="store_true")
    parser.add_argument("--constraints", action="store_true")
    parser.add_argument("--edit", action="store_true")
    parser.add_argument("--queries", action="store_true")
    parser.add_argument("--v1-results", action="store_true",
                        help="Strict V1 envelopes for eight reads. Partial reads fail and numeric body queries are hidden.")
    parser.add_argument("--only", action="append")
    args = parser.parse_args()
    server = create(args.root, background=args.background, gui=args.gui, live=args.live,
                    inspect=args.inspect, model=args.model, edit=args.edit, queries=args.queries,
                    v1_results=args.v1_results, constraints=args.constraints, legacy_model=args.legacy_model)
    serve.restrict(server, args.only)
    server.run(transport="stdio")
