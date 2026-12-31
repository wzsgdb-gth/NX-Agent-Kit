import ast
import asyncio
import itertools
import socket
import struct
import sys
import tempfile
import threading
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from xml.parsers.expat import ExpatError

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import channel
from catalog import Catalog, cpp_types, xml_members
from nxak2_journal import inspect_session

ROOT = Path(__file__).resolve().parents[1]
XML = b'<doc><members><member name="M:Demo.Add(Int32)"/><member name="M:Demo.Add(Double)"/></members></doc>'


class Core(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve(strict=True)
        self.live = self.home / ".nxak-v2/live-default.json"
        self.root = self.home / "测试 NX"
        self.xml = self.root / "NXBIN/Managed/NXOpen.xml"
        self.xml.parent.mkdir(parents=True)
        self.xml.write_bytes(XML)
        self.index = Catalog(self.root, self.home / "docs.db")
        self.session = NS(Parts=NS(Work=NS(Bodies=[1], Features=[2, 3])))

    def test_docs(self):
        header = self.root / "UGOPEN/NXOpen/Demo.hxx"
        header.parent.mkdir(parents=True)
        header.write_bytes(b"class EXPORT Sample final {};")
        self.assertEqual(self.index.rebuild(), {"files": 2, "symbols": 3})
        self.assertEqual(len(self.index.search("add")["matches"]), 2)
        data = self.index.search("sample")
        self.assertFalse(data["python_verified"])
        self.assertEqual(data["matches"][0]["kind"], "cpp-type-hint")

    def test_comments(self):
        self.assertEqual(
            cpp_types(b'// class Ghost;\n/* struct Ghost; */ "class Fake;"'), []
        )

    def test_dtd(self):
        with self.assertRaises(ValueError):
            xml_members(b"<!DOCTYPE doc><doc/>")

    def test_rollback(self):
        self.index.rebuild()
        for raw, exc in [(b"<bad>", ExpatError), (b"<empty/>", ValueError)]:
            self.xml.write_bytes(raw)
            with self.assertRaises(exc):
                self.index.rebuild()
            self.assertEqual(len(self.index.search("add")["matches"]), 2)

    def test_selection(self):
        self.index.rebuild()
        with self.assertRaises(ValueError):
            Catalog(self.home, self.index.db).search("Add")

    def test_limit(self):
        self.index.rebuild()
        for q, n in [("", 1), ("x", 26), ("x", 0)]:
            with self.assertRaises(ValueError):
                self.index.search(q, n)
        self.assertEqual(self.index.search("%")["matches"], [])

    def test_status_tracks_current_work_part(self):
        for tag in (100, 101, None):
            self.session.Parts.Work = None if tag is None else NS(Tag=tag)
            status = inspect_session(self.session, "nx_status")
            self.assertEqual(status["work_id"], None if tag is None else str(tag))
            self.assertIs(status["work_part"], tag is not None)

    def test_no_work_part(self):
        self.session.Parts.Work = None
        self.assertEqual(
            inspect_session(self.session, "nx_part_info"),
            {"connected": True, "work_part": False},
        )

    def test_no_write(self):
        with self.assertRaises(ValueError):
            inspect_session(None, "execute")

    def test_state_exclusive(self):
        self.live.parent.mkdir()
        self.live.write_text("occupied")
        with self.assertRaises(FileExistsError):
            channel.host(self.live, None, 0)
        self.assertEqual(self.live.read_text(), "occupied")

    def test_expiry(self):
        channel.host(self.live, None, 0.02)
        self.assertFalse(self.live.exists())

    def test_limits(self):
        for raw, exc in [
            (struct.pack("!I", 32769), ValueError),
            (b"\0" * 4, ValueError),
            (b"\0", EOFError),
        ]:
            a, b = socket.socketpair()
            with a, b:
                a.sendall(raw)
                a.shutdown(socket.SHUT_WR)
                with self.assertRaises(exc):
                    channel.receive(b, b"k", b"")

    def test_authentication(self):
        for key, context in [(b"bad", b"nonce"), (b"k", b"other")]:
            a, b = socket.socketpair()
            with a, b:
                channel.transmit(a, b"k", b"nonce", {"x": 1})
                with self.assertRaises(ValueError):
                    channel.receive(b, key, context)

    def test_syntax(self):
        for name in ("nxak2_journal.py", "channel.py"):
            ast.parse((ROOT / name).read_text(encoding="utf8"), feature_version=(3, 7))

    @asynccontextmanager
    async def client(self, role):
        args = [str(ROOT / "serve.py"), role]
        if role == "api":
            args += ["--root", str(self.root)]
        config = StdioServerParameters(
            command=sys.executable,
            args=args,
            env={"HOME": str(self.home), "USERPROFILE": str(self.home)},
        )
        async with stdio_client(config) as streams, ClientSession(*streams) as client:
            await client.initialize()
            yield client

    def test_api_stdio(self):
        async def run():
            async with self.client("api") as client:
                self.assertEqual(
                    {t.name for t in (await client.list_tools()).tools},
                    {
                        "dev_environment",
                        "dev_api_index",
                        "dev_api_search",
                        "dev_api_detail",
                        "dev_api_related",
                    },
                )
                self.assertTrue((await client.call_tool("nx_status", {})).isError)
                self.assertFalse(
                    (await client.call_tool("dev_environment", {})).isError
                )
                self.assertEqual(
                    (await client.call_tool("dev_api_index", {})).structuredContent[
                        "symbols"
                    ],
                    2,
                )
                result = await client.call_tool("dev_api_search", {"query": "add"})
                self.assertEqual(len(result.structuredContent["matches"]), 2)
                for name in ("dev_api_detail", "dev_api_related"):
                    reply = await client.call_tool(
                        name, {"qualified_name": "M:Demo.Add(Int32)"}
                    )
                    self.assertEqual(len(reply.structuredContent["matches"]), 2)
                missing = await client.call_tool(
                    "dev_api_detail", {"qualified_name": "Ad"}
                )
                self.assertEqual(missing.structuredContent["matches"], [])

        asyncio.run(run())

    def test_runtime_stdio(self):
        async def run():
            async with self.client("runtime") as client:
                self.assertEqual(
                    {t.name for t in (await client.list_tools()).tools},
                    {"nx_status", "nx_part_info"},
                )
                self.assertTrue((await client.call_tool("nx_status", {})).isError)
                stop = threading.Event()
                worker = threading.Thread(
                    target=channel.host,
                    args=(
                        self.live,
                        lambda name: inspect_session(self.session, name),
                        10,
                        stop,
                    ),
                    daemon=True,
                )
                worker.start()
                try:
                    for _ in range(100):
                        if self.live.exists() and self.live.stat().st_size:
                            break
                        await asyncio.sleep(0.02)
                    self.assertTrue(
                        (await client.call_tool("nx_status", {})).structuredContent[
                            "connected"
                        ]
                    )
                    reply = await client.call_tool("nx_part_info", {})
                    self.assertEqual(
                        reply.structuredContent,
                        {
                            "connected": True,
                            "work_part": True,
                            "body_count": 1,
                            "feature_count": 2,
                        },
                    )
                finally:
                    stop.set()
                    worker.join(2)
                self.assertFalse(worker.is_alive())
                self.assertFalse(self.live.exists())

        asyncio.run(run())

    def test_probe(self):
        from probe import check

        async def run():
            async with self.client("runtime") as client:
                with self.assertRaises(TimeoutError):
                    await check(client, self.live, 0)
                self.live.parent.mkdir()
                self.live.touch()
                with self.assertRaises(RuntimeError):
                    await check(client, self.live, 1)
                self.live.unlink()

                async def start():
                    await asyncio.sleep(0.2)
                    await asyncio.to_thread(
                        channel.host,
                        self.live,
                        lambda method: inspect_session(self.session, method),
                        3,
                    )

                await asyncio.gather(check(client, self.live, 2), start())
                self.assertFalse(self.live.exists())

        asyncio.run(run())

    def test_inspect_stdio(self):
        from nxak2_journal import INSPECT

        async def run():
            async with self.client("inspect") as client:
                self.assertEqual(
                    {t.name for t in (await client.list_tools()).tools}, set(INSPECT)
                )
                part = self.session.Parts.Work
                part.Tag = 1
                part.Bodies = part.Features = part.Sketches = part.DrawingSheets = [
                    NS(Tag=5, Name="test", GetFeatureErrorMessages=lambda: ["failed"])
                ]
                stop = threading.Event()
                worker = threading.Thread(
                    target=channel.host,
                    args=(
                        self.live,
                        lambda name: inspect_session(self.session, name),
                        10,
                        stop,
                    ),
                    daemon=True,
                )
                worker.start()
                try:
                    for _ in range(100):
                        if self.live.exists() and self.live.stat().st_size:
                            break
                        await asyncio.sleep(0.02)
                    for name in INSPECT:
                        result = await client.call_tool(name, {})
                        self.assertFalse(result.isError, name)
                        if name == "nx_feature_health":
                            row = result.structuredContent["objects"][0]
                            self.assertEqual(row["errors"], 1)
                            self.assertIsNone(row["warnings"])
                finally:
                    stop.set()
                    worker.join(2)

        asyncio.run(run())

    def test_model_stdio(self):
        async def run():
            async with self.client("model") as client:
                args = {"length": 100, "width": 60, "height": 20}
                result = await client.call_tool("prepare_test_box", args)
                self.assertFalse(result.structuredContent["model_modified"])
                self.assertTrue(
                    (await client.call_tool("prepare_test_box", args)).isError
                )
                self.assertTrue(self.live.with_name("pending-box.json").exists())

        asyncio.run(run())

    def test_plan_stdio(self):
        async def run():
            async with self.client("plan") as client:
                result = await client.call_tool("nx_roller_conveyor_plan", {})
                self.assertEqual(
                    result.structuredContent["trajectory"][-1]["x_mm"], 1000
                )
                result = await client.call_tool("nx_sorting_cycle_plan", {})
                self.assertTrue(result.structuredContent["feasible"])

        asyncio.run(run())

    def test_files_stdio(self):
        async def run():
            async with self.client("files") as client:
                self.assertEqual(
                    {t.name for t in (await client.list_tools()).tools},
                    {
                        "nx_new_part",
                        "nx_legacy_open_part",
                        "nx_save",
                        "nx_close_part",
                        "nx_create_part",
                        "nx_open_part",
                        "nx_save_part",
                        "nx_task_status",
                    },
                )
                self.assertTrue(
                    (
                        await client.call_tool(
                            "nx_create_part", {"path": "../test.prt"}
                        )
                    ).isError
                )
                args = {"path": "底板.prt"}
                new = await client.call_tool("nx_create_part", args)
                self.assertFalse(new.isError)
                state = await client.call_tool(
                    "nx_task_status", {"task_id": new.structuredContent["task_id"]}
                )
                self.assertEqual(
                    state.structuredContent["state"], "pending_manual_review"
                )
                self.assertTrue((await client.call_tool("nx_save_part", args)).isError)

        asyncio.run(run())

    def test_sketch_stdio(self):
        import json

        async def run():
            async with self.client("sketch") as client:

                async def call(name, params):
                    result = await client.call_tool(name, params)
                    self.assertFalse(result.isError, result.content)
                    return result.structuredContent

                draft = await call("nx_create_sketch", {})
                key = {"sketch_id": draft["sketch_id"]}
                self.assertTrue(
                    (
                        await client.call_tool("nx_extrude", dict(key, distance=20))
                    ).isError
                )
                await call(
                    "nx_sketch_rectangle",
                    {
                        **key,
                        "corner1": {"x": 0, "y": 0},
                        "corner2": {"x": 100, "y": 60},
                    },
                )
                for x in (12, 88):
                    for y in (12, 48):
                        await call(
                            "nx_sketch_circle",
                            {**key, "center": {"x": x, "y": y}, "diameter": 8},
                        )
                await call("nx_finish_sketch", key)
                data = await call("nx_extrude", {**key, "distance": 20})
                self.assertAlmostEqual(data["expected_mm3"], 115978.7614034, places=6)
                self.assertFalse(data["model_modified"])
                task = json.loads(
                    (self.home / ".nxak-v2/pending-task.json").read_text(
                        encoding="utf8"
                    )
                )
                self.assertEqual(len(task["job"]["circles"]), 4)
                self.assertTrue(
                    (await client.call_tool("nx_finish_sketch", key)).isError
                )
                new = await call("nx_create_sketch", {})
                key = {"sketch_id": new["sketch_id"]}
                short = await client.call_tool(
                    "nx_sketch_line",
                    {**key, "start": {"x": 0, "y": 0}, "end": {"x": 0.001, "y": 0}},
                )
                self.assertTrue(short.isError)
                await call(
                    "nx_sketch_line",
                    {**key, "start": {"x": 0, "y": 0}, "end": {"x": 1, "y": 0}},
                )
                self.assertTrue(
                    (await client.call_tool("nx_finish_sketch", key)).isError
                )
                await call("discard_draft", key)

        asyncio.run(run())

    def test_primitive_stdio(self):
        async def run():
            async with self.client("primitive") as client:
                self.assertEqual(
                    {t.name for t in (await client.list_tools()).tools},
                    {"nx_box", "nx_cone", "nx_cylinder", "nx_sphere"},
                )
                self.assertTrue(
                    (
                        await client.call_tool(
                            "nx_cylinder", {"d": 10, "h": 5, "dir": [0, 0, 0]}
                        )
                    ).isError
                )
                self.assertTrue(
                    (
                        await client.call_tool(
                            "nx_sphere", {"d": 6, "operation": "subtract"}
                        )
                    ).isError
                )
                task = await client.call_tool(
                    "nx_box", {"l": 100, "w": 60, "h": 20, "center": True}
                )
                self.assertEqual(task.structuredContent["expected_mm3"], 120000)
                self.assertFalse(task.structuredContent["model_modified"])

        asyncio.run(run())

    def test_measure_and_edit_stdio(self):
        async def run():
            stop = threading.Event()

            def dispatch(method):
                if method == "nx_measure":
                    return {
                        "snapshot": "a" * 64,
                        "bodies": [{"id": "1", "volume_mm3": 100.0}],
                    }
                if method == "nx_list_edges:1":
                    return {"snapshot": "a" * 64, "edges": [{"index": 0, "tag": "2"}]}
                raise ValueError("bad selection")

            async with self.client("geometry") as client:
                worker = threading.Thread(
                    target=channel.host,
                    args=(self.live, dispatch, 10, stop),
                    daemon=True,
                )
                worker.start()
                try:
                    for _ in range(100):
                        if self.live.exists() and self.live.stat().st_size:
                            break
                        await asyncio.sleep(0.02)
                    result = await client.call_tool("nx_measure", {})
                    self.assertEqual(
                        result.structuredContent["total_volume_mm3"], 100.0
                    )
                    check = await client.call_tool(
                        "nx_check_body", {"body_id": "1", "expected_volume": 101}
                    )
                    self.assertFalse(check.structuredContent["within_tolerance"])
                    edge = await client.call_tool("nx_list_edges", {"body_id": "1"})
                    snapshot = edge.structuredContent["snapshot"]
                finally:
                    stop.set()
                    worker.join(2)
            async with self.client("edit") as client:
                self.assertEqual(
                    {t.name for t in (await client.list_tools()).tools},
                    {
                        "nx_unite",
                        "nx_boolean",
                        "nx_edge_blend",
                        "nx_chamfer",
                        "nx_hole",
                    },
                )
                task = await client.call_tool(
                    "nx_chamfer",
                    {
                        "body_id": "1",
                        "offset": 2,
                        "edge_indices": [0],
                        "snapshot": snapshot,
                    },
                )
                self.assertEqual(task.structuredContent["kind"], "chamfer")

        asyncio.run(run())

    def test_copy_and_revolve_stdio(self):
        async def run():
            async with self.client("copy") as client:
                self.assertEqual(
                    {t.name for t in (await client.list_tools()).tools},
                    {"nx_mirror", "nx_linear_pattern", "nx_circular_pattern"},
                )
                task = await client.call_tool(
                    "nx_linear_pattern",
                    {
                        "body_id": "1",
                        "direction": "X",
                        "count": 1,
                        "spacing": 10,
                        "snapshot": "a" * 64,
                    },
                )
                self.assertTrue(task.isError)
            async with self.client("sketch") as client:
                draft = await client.call_tool("nx_create_sketch", {})
                key = draft.structuredContent["sketch_id"]
                await client.call_tool(
                    "nx_sketch_rectangle",
                    {
                        "sketch_id": key,
                        "corner1": {"x": 0, "y": 2},
                        "corner2": {"x": 10, "y": 4},
                    },
                )
                await client.call_tool("nx_finish_sketch", {"sketch_id": key})
                task = await client.call_tool(
                    "nx_revolve",
                    {
                        "sketch_id": key,
                        "axis_start": {"x": 0, "y": 0},
                        "axis_end": {"x": 1, "y": 0},
                    },
                )
                self.assertAlmostEqual(
                    task.structuredContent["expected_mm3"], 376.99111843, places=6
                )

        asyncio.run(run())

    def test_workshop_stdio(self):
        async def run():
            cases = [
                (
                    "machining",
                    3,
                    "nx_countersink_hole",
                    {
                        "body_id": "1",
                        "center": {"x": 15, "y": 15},
                        "hole_diameter": 8,
                        "hole_depth": 20,
                        "countersink_diameter": 16,
                        "snapshot": "a" * 64,
                    },
                ),
                (
                    "surface",
                    5,
                    "nx_loft",
                    {"profiles": [{"x": 0, "y": 0, "z": z, "r": 15} for z in (0, 10)]},
                ),
                ("display", 4, "nx_fit_view", {}),
                (
                    "exchange",
                    2,
                    "nx_export_step",
                    {"path": "plate.stp", "snapshot": "a" * 64},
                ),
                (
                    "parameters",
                    3,
                    "nx_set_param",
                    {"feature": "123", "values": {"p1": 5}, "snapshot": "b" * 64},
                ),
                ("drafting", 8, "nx_create_drawing_sheet", {}),
            ]
            for role, count, tool, args in cases:
                async with self.client(role) as client:
                    self.assertEqual(len((await client.list_tools()).tools), count)
                    result = await client.call_tool(tool, args)
                    self.assertFalse(result.isError, result.content)
                    self.assertFalse(result.structuredContent["model_modified"])
                    if role == "machining":
                        self.assertAlmostEqual(result.structuredContent["recess_mm"], 4)
                    self.live.with_name("pending-task.json").unlink()

        asyncio.run(run())

    def test_production_menus(self):
        async def run():
            item = {
                "op": "box",
                "params": {"l": 20, "w": 10, "h": 4, "origin": [0, 0, 0]},
            }
            cases = [
                (
                    "rotary",
                    "nx_shaft",
                    {"segments": [{"d": 20, "l": 10}, {"d": 12, "l": 20}]},
                ),
                ("batch", "nx_batch", {"ops": [item]}),
                (
                    "reports",
                    "nx_export_pdf",
                    {"path": "drawing.pdf", "sheet_name": "TEST"},
                ),
                (
                    "drawings",
                    "nx_create_title_block",
                    {
                        "sheet_name": "TEST",
                        "title": "Plate",
                        "drawing_number": "100",
                        "revision": "B",
                        "pos_x": 10,
                        "pos_y": 5,
                    },
                ),
            ]
            for role, name, params in cases:
                async with self.client(role) as client:
                    task = await client.call_tool(name, params)
                    self.assertFalse(task.isError, task.content)
                    self.assertFalse(task.structuredContent["model_modified"])
                    if role == "batch":
                        recent = await client.call_tool("nx_task_history", {})
                        self.assertEqual(
                            recent.structuredContent["pending"]["task_id"],
                            task.structuredContent["task_id"],
                        )
                        self.assertEqual(
                            task.structuredContent["expected_volumes_mm3"], [800]
                        )
                    if role == "drawings":
                        self.assertEqual(
                            task.structuredContent["representation"], "plain_text"
                        )
                    self.live.with_name("pending-task.json").unlink()

        asyncio.run(run())

    def test_query_menu(self):
        import json

        async def run():
            async with self.client("analysis") as client:
                stop = threading.Event()

                def reply(name):
                    data = json.loads(name.removeprefix("query:"))
                    if data != {"op": "distance", "a": "1", "b": "2"}:
                        raise ValueError("unexpected method")
                    return {"distance_mm": 3.5}

                worker = threading.Thread(
                    target=channel.host, args=(self.live, reply, 10, stop), daemon=True
                )
                worker.start()
                try:
                    for _ in range(100):
                        if self.live.exists() and self.live.stat().st_size:
                            break
                        await asyncio.sleep(0.02)
                    result = await client.call_tool(
                        "nx_min_distance", {"tag1": 1, "tag2": 2}
                    )
                    self.assertEqual(result.structuredContent["distance_mm"], 3.5)
                finally:
                    stop.set()
                    worker.join(2)

        asyncio.run(run())

    def test_adaptation_menus(self):
        async def run():
            async with self.client("adapt") as client:
                result = await client.call_tool("dev_discover_nx", {})
                self.assertEqual(result.structuredContent["verified_actions"], [])
            async with self.client("background") as client:
                self.assertTrue(
                    (await client.call_tool("nx_background_submit", {})).isError
                )
            async with self.client("assembly") as client:
                self.assertEqual(len((await client.list_tools()).tools), 5)
            async with self.client("direct") as client:
                args = {"origin": [0, 0, 0], "normal": [0, 0, 0]}
                self.assertTrue(
                    (await client.call_tool("nx_datum_plane", args)).isError
                )
                args["normal"][2] = 1
                self.assertIn(
                    "task_id",
                    (await client.call_tool("nx_datum_plane", args)).structuredContent,
                )

        asyncio.run(run())

    def test_dimension_rollback_stdio(self):
        async def run():
            async with self.client("sketch") as client:
                key = (
                    await client.call_tool("nx_create_sketch", {})
                ).structuredContent["sketch_id"]
                await client.call_tool(
                    "nx_sketch_rectangle",
                    {
                        "sketch_id": key,
                        "corner1": {"x": 0, "y": 0},
                        "corner2": {"x": 40, "y": 30},
                    },
                )
                args = {"sketch": key, "kind": "horizontal", "ref1": 0, "value": 80}
                self.assertFalse(
                    (await client.call_tool("nx_sketch_add_dimension", args)).isError
                )
                for bad in (dict(args, ref1=False), dict(args, value=True)):
                    reply = await client.call_tool("nx_sketch_add_dimension", bad)
                    self.assertTrue(reply.isError)
                args.update(ref1=2, value=40)
                self.assertTrue(
                    (await client.call_tool("nx_sketch_add_dimension", args)).isError
                )
                result = await client.call_tool("nx_sketch_solve", {"sketch": key})
                self.assertEqual(result.structuredContent["vertices"][2]["x"], 80)

        asyncio.run(run())

    def test_u_sketch_retry(self):
        async def run():
            async with self.client("sketch") as client:
                draft = await client.call_tool("nx_create_sketch", {})
                key = draft.structuredContent["sketch_id"]

                async def line(a, b):
                    return await client.call_tool("nx_sketch_line", {
                        "sketch_id": key, "start": dict(x=a[0], y=a[1]),
                        "end": dict(x=b[0], y=b[1]),
                    })

                points = [(0, 0), (20, 0), (20, 15), (14, 15), (14, 5),
                          (6, 5), (6, 15), (0, 15), (0, 0)]
                for a, b in itertools.pairwise(points):
                    if a == (14, 15):
                        self.assertTrue((await line(a, (12, -1))).isError)
                    self.assertFalse((await line(a, b)).isError)
                hole = {"sketch_id": key, "diameter": 2, "center": dict(x=10, y=10)}
                self.assertTrue((await client.call_tool("nx_sketch_circle", hole)).isError)
                hole["center"] = dict(x=3, y=5)
                self.assertFalse((await client.call_tool("nx_sketch_circle", hole)).isError)
                self.assertFalse((await client.call_tool(
                    "nx_finish_sketch", {"sketch_id": key}
                )).isError)
                result = await client.call_tool("nx_extrude", {"sketch_id": key, "distance": 5})
                self.assertAlmostEqual(result.structuredContent["expected_mm3"], 1084.292036732)
                self.assertFalse(result.structuredContent["model_modified"])

        asyncio.run(run())

    def test_legacy_sketch_flow(self):
        async def run():
            async with self.client("sketch") as client:

                async def call(name, **kwargs):
                    result = await client.call_tool(name, kwargs)
                    self.assertFalse(result.isError, result.content)
                    return result.structuredContent

                key = (await call("nx_sketch_new"))["sketch_id"]
                pts = [(0, 0), (40, 0), (40, 20), (0, 20), (0, 0)]
                for a, b in itertools.pairwise(pts):
                    await call(
                        "nx_sketch_add_line",
                        sketch=key,
                        x1=a[0],
                        y1=a[1],
                        x2=b[0],
                        y2=b[1],
                    )
                await call("nx_sketch_add_circle", sketch=key, cx=20, cy=10, radius=3)
                state = await call("nx_sketch_status", sketch=key)
                self.assertEqual(state["circles_xy_d"][0][1], 6)
                await call("nx_sketch_close", sketch=key)
                task = await call("nx_extrude", sketch_id=key, distance=5)
                self.assertFalse(task["model_modified"])

        asyncio.run(run())

    def test_legacy_files(self):
        async def run():
            async with self.client("files") as client:
                for name, args in [
                    ("nx_new_part", {"label": "../a"}),
                    ("nx_save", {"filename": "a.prt", "overwrite": True}),
                    ("nx_legacy_open_part", {"filename": "missing.prt"}),
                ]:
                    self.assertTrue((await client.call_tool(name, args)).isError)
                self.assertFalse(
                    (await client.call_tool("nx_new_part", {"label": "底板"})).isError
                )

        asyncio.run(run())

    def test_compat_strict(self):
        async def run():
            async with self.client("compat") as client:
                args = {
                    "points": [{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 10, "y": 10}],
                    "distance": 5,
                }
                for extra in (
                    {"symmetric": True},
                    {"operation": "subtract"},
                    {"target": "123"},
                ):
                    self.assertTrue(
                        (
                            await client.call_tool("nx_legacy_extrude", args | extra)
                        ).isError
                    )
                    self.assertFalse(
                        (self.home / ".nxak-v2/pending-task.json").exists()
                    )
                task = await client.call_tool("nx_legacy_extrude", args)
                self.assertEqual(
                    task.structuredContent["state"], "pending_manual_review"
                )

        asyncio.run(run())

    def test_guide_menu(self):
        async def run():
            async with self.client("guide") as client:
                hits = await client.call_tool(
                    "dev_api_examples", {"query": "CreateBlockFeatureBuilder"}
                )
                self.assertFalse(hits.structuredContent["execution_verified"])
                self.assertIn(
                    "box_journal.py",
                    [row["source"] for row in hits.structuredContent["examples"]],
                )
                error = await client.call_tool(
                    "dev_api_errors", {"query": "timeout at D:/sensitive"}
                )
                self.assertEqual(error.structuredContent["category"], "uncertain")
                self.assertNotIn("sensitive", str(error.structuredContent))

        asyncio.run(run())

    def test_arc_menu(self):
        async def run():
            async with self.client("sketch") as client:
                key = (await client.call_tool("nx_sketch_new", {})).structuredContent[
                    "sketch_id"
                ]
                args = {
                    "cx": 0,
                    "cy": 0,
                    "radius": 10,
                    "start_deg": 0,
                    "end_deg": 90,
                    "sketch": key,
                }
                self.assertTrue(
                    (await client.call_tool("nx_sketch_add_arc", args)).isError
                )
                result = await client.call_tool(
                    "nx_sketch_add_arc", {**args, "closure": "sector"}
                )
                self.assertAlmostEqual(
                    result.structuredContent["area_mm2"], 78.53981634
                )
                self.assertTrue(
                    (await client.call_tool("nx_sketch_solve", {"sketch": key})).isError
                )
                self.assertFalse(
                    (await client.call_tool("nx_sketch_close", {"sketch": key})).isError
                )
                task = await client.call_tool(
                    "nx_extrude", {"sketch_id": key, "distance": 5}
                )
                self.assertAlmostEqual(
                    task.structuredContent["expected_mm3"], 392.6990817
                )

        asyncio.run(run())

    def test_radial_menu(self):
        async def run():
            async with self.client("drafting") as client:
                args = {
                    "view_id": "2",
                    "body_id": "3",
                    "edge_index": 1,
                    "pos_x": 10,
                    "pos_y": 20,
                    "snapshot": "a" * 64,
                    "expected_mm": 20,
                }
                name = "nx_create_diameter_dimension"
                self.assertTrue(
                    (
                        await client.call_tool(name, {**args, "upper_tolerance": 1})
                    ).isError
                )
                task = await client.call_tool(name, args)
                self.assertEqual(
                    task.structuredContent["state"], "pending_manual_review"
                )

        asyncio.run(run())

    def test_preview_window(self):
        import preview_journal as preview

        ast.parse(
            (ROOT / "preview_journal.py").read_text(encoding="utf8"),
            feature_version=(3, 7),
        )

        async def run():
            async with self.client("session") as client:
                key = "b" * 32
                state = self.live.with_name("live-preview.json")
                result = []

                def listen():
                    result.append(preview.review(channel, key, lambda x: x == key, 8))

                from unittest.mock import patch

                with patch.object(Path, "home", return_value=self.home):
                    worker = threading.Thread(target=listen, daemon=True)
                    worker.start()
                    try:
                        for _ in range(100):
                            if state.exists() and state.stat().st_size:
                                break
                            await asyncio.sleep(0.02)
                        self.assertTrue(
                            (
                                await client.call_tool("nx_undo", {"task_id": "a" * 32})
                            ).isError
                        )
                        self.assertTrue(
                            (
                                await client.call_tool(
                                    "nx_legacy_undo", {"task_id": key, "count": 2}
                                )
                            ).isError
                        )
                        reply = await client.call_tool("nx_undo", {"task_id": key})
                        self.assertEqual(reply.structuredContent["state"], "requested")
                    finally:
                        worker.join(9)
                    self.assertEqual(result, [True])
                    self.assertFalse(state.exists())
                    self.assertTrue(
                        (await client.call_tool("nx_undo", {"task_id": key})).isError
                    )

        asyncio.run(run())

    def test_session_release(self):
        async def run():
            async with self.client("session") as client:
                stop = threading.Event()
                worker = threading.Thread(
                    target=channel.host,
                    args=(
                        self.live,
                        lambda name: inspect_session(self.session, name),
                        8,
                        stop,
                    ),
                    daemon=True,
                )
                worker.start()
                try:
                    for _ in range(100):
                        if self.live.exists() and self.live.stat().st_size:
                            break
                        await asyncio.sleep(0.02)
                    reply = await client.call_tool("nx_release", {})
                    self.assertTrue(reply.structuredContent["release_requested"])
                    worker.join(1)
                    self.assertFalse(self.live.exists())
                finally:
                    stop.set()
                    worker.join(2)

        asyncio.run(run())

    def test_motion_local(self):
        async def run():
            async with self.client("motion") as client:

                async def call(operation, **kw):
                    result = await client.call_tool("nx_motion_" + operation, kw)
                    self.assertFalse(result.isError, result.content)
                    return result.structuredContent

                key = (await call("setup"))["study"]
                await call("link", study=key, name="base", bodies=["1"], fixed=True)
                await call("link", study=key, name="piston", bodies=["2"])
                await call(
                    "joint",
                    study=key,
                    joint_type="prismatic",
                    link1="base",
                    link2="piston",
                    origin=[0, 0, 0],
                    axis=[0, 0, 1],
                )
                await call("driver", study=key, joint="piston", value=10)
                result = await call(
                    "solve",
                    study=key,
                    link="piston",
                    point=[0, 0, 1],
                    duration_s=2,
                    steps=2,
                )
                self.assertEqual(result["samples"][-1]["xyz_mm"], [0, 0, 21])
                self.assertFalse(result["nx_executed"])
                self.assertFalse(self.live.exists())

        asyncio.run(run())

    def test_delete_requests(self):
        async def run():
            async with self.client("direct") as client:
                args = {"snapshot": "a" * 64, "body_tags": ["1", "2"]}
                self.assertTrue(
                    (await client.call_tool("nx_delete_body", args)).isError
                )
                args = {"snapshot": "a" * 64, "body_id": "1", "face_tags": ["2"]}
                self.assertTrue(
                    (
                        await client.call_tool(
                            "nx_delete_face", {**args, "heal": False}
                        )
                    ).isError
                )
                self.assertFalse(
                    (await client.call_tool("nx_delete_face", args)).isError
                )

        asyncio.run(run())

    def test_script_menu(self):
        async def run():
            async with self.client("scripts") as client:
                args = {
                    "expected_work_part_tag": "123",
                    "code": "sphere(d=6,center=[0,0,0])",
                }
                for extra in [{"code": "import sys"}, {"timeout_seconds": 15}]:
                    self.assertTrue(
                        (await client.call_tool("nx_exec", args | extra)).isError
                    )
                task = await client.call_tool("nx_script_execute", args)
                key = task.structuredContent["run_id"]
                report = await client.call_tool("nx_script_report", {"run_id": key})
                self.assertEqual(
                    report.structuredContent["state"], "pending_manual_review"
                )
            async with self.client("gui") as client:
                self.assertTrue((await client.call_tool("nx_gui_observe", {})).isError)

        asyncio.run(run())
