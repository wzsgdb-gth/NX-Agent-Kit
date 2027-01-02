import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import drawing_mcp771 as bridge
import drawing_live771 as live
import plan771

HERE = Path(__file__).resolve().parents[1]


class DrawingPlan(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE/"examples/drawing771.json").read_text("utf8")
        self.doc = plan771.parse(self.raw)

    def test_execution_modules_and_compiler(self):
        for name in live.SOURCES:
            ast.parse(live.source(name).read_bytes(), feature_version=(3, 7))
        steps, summary = live.load_engine().compile_plan(self.doc)
        self.assertEqual(len(steps), 9)
        self.assertEqual(summary["operations"], 9)
        self.assertEqual(summary["hole_count"], 0)
        self.assertEqual(summary["unchecked_cuts"], list(range(3, 10)))
        self.assertTrue(summary["volume_checked"])
        self.assertEqual(summary["unused"], [])
        self.assertEqual(summary["digest"], plan771.compile_plan(self.doc)[1]["digest"])
        self.doc["drawing"]["dimensions"]["spacing"]["mm"] = 35
        moved, new = plan771.compile_plan(self.doc)
        self.assertNotEqual(summary["digest"], new["digest"])
        self.assertNotEqual(steps[-1], moved[-1])

    def test_refuse_bad_document(self):
        for raw in ('{"a":3,"a":2}', '{"x":NaN}', '[]', ' '*26001):
            with self.assertRaises(ValueError):
                plan771.parse(raw)
        with self.assertRaises(ValueError):
            plan771.compile_plan(dict(self.doc, path="user.prt"))
        with self.assertRaises(ValueError):
            plan771.compile_plan(dict(self.doc, target={"size_mm":[120,120,24]}))
        with self.assertRaises(ValueError):
            plan771.compile_plan(dict(self.doc, steps=[dict(self.doc["steps"][0], radius=48, end=24)]))

    def test_geometry_changes_without_part_name(self):
        self.doc["steps"] = [
            dict(stage="Web",mode="add",axis="Y",start=0,end="$foot",
                 shape="poly",points=[[0,0],[40,0],[0,20]])]
        self.doc["target"] = dict(size_mm=[40,10,20],volume_mm3=4000)
        ops, report = plan771.compile_plan(self.doc)
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0][2:6], ("poly","Y",0,10))
        self.assertEqual(report["linked"],["foot"])

    def test_review_is_one_use_and_rejected_review_resets(self):
        s = bridge.Session()
        key = s.review(self.raw)["digest"]
        with self.assertRaises(ValueError):
            s.review("{}")
        with self.assertRaises(ValueError):
            s.submit(key)
        s.review(self.raw)
        with patch.object(bridge.channel,"state_path",return_value=Path(__file__)), \
                patch.object(bridge.channel,"pin",return_value="pin"), \
                patch.object(bridge.channel,"query",side_effect=[{"result":dict(task_id="a"*32, pid=111, remaining_ms=50000)}, EOFError]) as send:
            prepared = s.prepare(key, 111)
            task = prepared["task_id"]
            reply = s.submit(key, task, 111)
            self.assertEqual(reply, dict(state="uncertain",retry=False, retry_allowed=False,
                                         pid=111, task_id=task, digest=key))
            with self.assertRaises(ValueError):
                s.submit(key, task, 111)
            self.assertEqual(send.call_count, 2)

    def test_target_change_and_stale_prepare(self):
        session = bridge.Session()
        key = session.review(self.raw)["digest"]
        task = "b"*32
        meta = {"result":dict(task_id=task, pid=101, remaining_ms=50000)}
        with patch.object(bridge.channel,"state_path",return_value=Path(__file__)), \
                patch.object(bridge.channel,"pin",return_value="pin"), \
                patch.object(bridge.channel,"query",return_value=meta) as query:
            self.assertEqual(session.prepare(key, 102),
                             dict(state="wrong_nx_process", submitted=False, expected_pid=102, pid=101))
            with self.assertRaises(ValueError):
                session.submit(key, task, 101)
            session.prepare(key, 101)
            session.review(self.raw)
            with self.assertRaises(ValueError):
                session.submit(key, task, 101)
            session.prepare(key, 101)
            with self.assertRaises(ValueError):
                session.submit(key, task, 102)
            self.assertEqual(query.call_count, 3)

    def test_real_drawing_transport_reconnect_after_lost_ack(self):
        from concurrent.futures import ThreadPoolExecutor
        import os
        import time

        with TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp).resolve()), \
                patch.object(live, "STATUS", Path(tmp).resolve()/".nxak-v2"/"status.json"), \
                ThreadPoolExecutor(1) as pool:
            path = bridge.channel.state_path(live.PROFILE)
            self.assertEqual(path.parent, live.STATUS.parent)
            client = bridge.Session()
            key = client.review(self.raw)["digest"]
            original = live.sibling
            channel = original("channel")
            host = channel.host

            def bounded(path, dispatch, **kw):
                kw["seconds"] = 5
                return host(path, dispatch, **kw)

            channel.host = bounded
            with patch.object(live, "sibling", side_effect=lambda n: channel if n=="channel" else original(n)):
                listener = pool.submit(live.execute, None, None, lambda *args: 2)
                until = time.monotonic()+3
                while time.monotonic()<until:
                    try:
                        if bridge.channel.pin(path, client.binding):
                            break
                    except (ValueError, OSError):
                        time.sleep(.01)
                prepared = client.prepare(key, os.getpid())
                task = prepared["task_id"]
                query = bridge.channel.query

                def lost_ack(*args, **kwargs):
                    query(*args, **kwargs)
                    raise EOFError("response lost")

                with patch.object(bridge.channel, "query", side_effect=lost_ack):
                    result = client.submit(key, task, os.getpid())
                self.assertEqual(result["state"], "uncertain")
                self.assertFalse(result["retry_allowed"])
                self.assertEqual(listener.result(timeout=6)["state"], "cancelled")
                receipt = bridge.Session().status(task)
                self.assertEqual(receipt["state"], "cancelled")
                self.assertEqual(receipt["digest"], key)
                self.assertFalse(receipt["review_matched"])
                self.assertTrue(client.status(task)["review_matched"])
                self.assertTrue(bridge.Session().status(task, self.raw, os.getpid())["review_matched"])
                self.assertEqual(client.status(task, self.raw, os.getpid()+1)["state"], "unknown")
                self.assertEqual(bridge.Session().status(task, self.raw)["state"], "unknown")
                other = Path(tmp).resolve()/"other.png"
                other.write_bytes(b"\x89PNG\r\n\x1a\nother")
                self.assertEqual(bridge.Session(other).status(task, self.raw, os.getpid())["state"], "unknown")
                with patch.object(live, "identity", return_value="changed"):
                    self.assertEqual(client.status(task)["state"], "unknown")
                with self.assertRaises(ValueError):
                    client.submit(key, task, os.getpid())

    def test_image_binding(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp).resolve()/"drawing.png"
            p.write_bytes(b"not a png")
            with self.assertRaises(ValueError):
                bridge.Session(p)
            p.write_bytes(b"\x89PNG\r\n\x1a\n"+"test".encode())
            s = bridge.Session(p)
            with self.assertRaises(ValueError):
                s.review(self.raw)
            self.doc["image_sha256"] = s.image[2]
            self.assertTrue(s.review(json.dumps(self.doc))["image_bound"])

    def test_no_cross_task_status(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp).resolve()/"status.json"
            s = bridge.Session()
            p.write_text(json.dumps(dict(binding=s.binding, task_id="one",state="completed")))
            with patch.object(bridge.live, "STATUS", p):
                for key in ["a"*32, "b"*32]:
                    self.assertEqual(s.status(key)["state"], "unknown")
                with self.assertRaises(ValueError):
                    s.status("../escape")

    def test_layout_missed_circular_array_and_tangency(self):
        hole = self.doc["steps"][-1]
        # The bolt is inside the square bounding box but outside the disk.
        hole["center"] = [39, 39]
        with self.assertRaisesRegex(ValueError, "expanded step 4 .*cut misses"):
            plan771.compile_plan(self.doc)
        hole["center"] = [0, 0]
        del hole["repeat"]
        hole["start"], hole["end"] = -1, 0
        with self.assertRaisesRegex(ValueError, "cut misses"):
            plan771.compile_plan(self.doc)

    def test_detached_addition_and_face_contact(self):
        pilot = self.doc["steps"][1]
        pilot["start"] = 10.5
        with self.assertRaisesRegex(ValueError, "expanded step 2 .*detached addition"):
            plan771.compile_plan(self.doc)
        pilot["start"] = 10
        plan771.compile_plan(self.doc)

    def test_cuts_between_ears_and_refill(self):
        def box(mode, z, rect, end=10):
            return ("Body", mode, "poly", "Z", z, end, rect)
        base = box("add", 0, [(0,0),(40,0),(40,20),(0,20)], 2)
        left = box("add", 2, [(0,0),(6,0),(6,20),(0,20)])
        right = box("add", 2, [(34,0),(40,0),(40,20),(34,20)])
        hole = ("Bore", "cut", "cyl", "Z", 3, 12, 20, 10, 2)
        with self.assertRaisesRegex(ValueError, "cut misses"):
            plan771._check_layout([base,left,right,hole], [40,20,10])
        bore = ("Bore", "cut", "cyl", "Z", 3, 12, 3, 10, 2)
        with self.assertRaisesRegex(ValueError, "repeated cut"):
            plan771._check_layout([base,left,bore,bore], [40,20,10])
        plan771._check_layout([base,left,bore,left,bore], [40,20,10])

    def test_axis_mapping_and_arc_conservatism(self):
        stock = ("Stock","add","poly","X",1,3,[(0,0),(5,2),(5,5,7,4)])
        plan771._check_layout([stock,("Cut","cut","cyl","Z",-1,10,2,6,1)], [2,7,5])
        with self.assertRaisesRegex(ValueError, "cut misses"):
            plan771._check_layout([stock,("Cut","cut","cyl","Y",-1,10,9,4,1)], [2,7,5])

class DrawingBackground(unittest.TestCase):
    def setUp(self):
        self.doc = plan771.parse((HERE/"examples/checked-mount771.json").read_text("utf8"))

    def review(self):
        return bridge.Session().review(json.dumps(self.doc))["background"]

    def test_mount(self):
        import csharp774
        from background_shapes import recipe
        candidate = self.review()
        self.assertTrue(candidate["ready"], candidate)
        self.assertFalse(candidate["execution_verified"] or candidate["submitted"])
        args = candidate["submit_arguments"]
        self.assertEqual(len(args["params"]["steps"]), 9)
        self.assertAlmostEqual(recipe(args)[2], 83842.8247390044)
        csharp774.validate(args)

    def test_partial_hole_checks_report_expanded_indices(self):
        import drawing_background775
        _, summary = plan771.compile_plan(self.doc)
        self.assertEqual((summary["hole_count"], summary["unchecked_cuts"]), (7, []))
        group = self.doc["hole_groups"][1]
        for key in ("indices", "centers"):
            group[key].pop(2)
        steps, summary = plan771.compile_plan(self.doc)
        self.assertEqual((summary["hole_count"], summary["unchecked_cuts"]), (6, [6]))
        summary["unchecked_cuts"].clear()
        result = drawing_background775.candidate(self.doc, steps, summary)
        self.assertFalse(result["ready"])
        self.assertEqual(result["unchecked_cuts"], [6])
        self.assertNotIn("submit_arguments", result)

    def test_open_notch_is_an_unchecked_cut_not_a_declared_bore(self):
        self.doc.pop("hole_groups")
        self.doc["target"].pop("volume_mm3")
        self.doc["steps"][2:] = [dict(stage="Notch", mode="cut", shape="cyl", axis="Z",
                                     start=-1, end=11, center=[48, 0], radius=4)]
        result = bridge.Session().review(json.dumps(self.doc))
        self.assertEqual((result["hole_count"], result["unchecked_cuts"]), (0, [3]))
        self.assertFalse(result["background"]["ready"])
        self.assertEqual(result["background"]["unchecked_cuts"], [3])

    def read_walls(self, faces):
        steps, _ = plan771.compile_plan(self.doc)
        with patch.object(plan771, "_bore_faces", return_value=faces):
            return plan771.read_holes(None, None, self.doc, steps)

    def test_live_mount_wall_spans_and_extra_cut(self):
        bolts = [("Z", 0, 10, x, y, 4) for x, y in self.doc["hole_groups"][1]["centers"]]
        valid = [("Z", 0, 24, 0, 0, 12)] + bolts
        rows = self.read_walls(valid)
        self.assertIsInstance(rows, list)
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0]["spans"], [[0, 24]])
        for name, faces in (
            ("short bore", [("Z", 0, 23, 0, 0, 12)] + bolts),
            ("extra bore", valid + [("Z", 0, 10, 0, 36, 2)]),
        ):
            with self.subTest(case=name), self.assertRaises(ValueError):
                self.read_walls(faces)

    def test_live_fork_requires_both_ear_walls(self):
        self.doc = plan771.parse((HERE/"examples/checked-fork771.json").read_text("utf8"))
        feet = [("Z", 0, 10, x, y, 4) for x, y in self.doc["hole_groups"][1]["centers"]]
        ears = [("X", -32, -22, 0, 45, 7), ("X", 22, 32, 0, 45, 7)]
        rows = self.read_walls(ears + feet)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["spans"], [[-32, -22], [22, 32]])
        for ear in ears:
            with self.subTest(remaining=ear), self.assertRaises(ValueError):
                self.read_walls([ear] + feet)

    def test_live_no_declared_group_skips_readback(self):
        self.doc.pop("hole_groups")
        steps, _ = plan771.compile_plan(self.doc)
        with patch.object(plan771, "_bore_faces") as read:
            self.assertEqual(plan771.read_holes(None, None, self.doc, steps), [])
            read.assert_not_called()

    def test_no_hole_checks(self):
        self.doc.pop("hole_groups")
        result = self.review()
        self.assertFalse(result["ready"])
        self.assertNotIn("submit_arguments", result)
        self.assertEqual(result["unchecked_cuts"], list(range(3,10)))

    def test_bad_hole(self):
        self.doc["hole_groups"][0]["centers"][0] = [100, 100]
        with self.assertRaisesRegex(ValueError, "deviation"):
            self.review()

    def test_estimate_and_unused(self):
        self.doc["drawing"]["dimensions"]["extra"] = dict(mm=3, view="Plan", source="marked")
        self.assertFalse(self.review()["ready"])
        del self.doc["drawing"]["dimensions"]["extra"]
        self.doc["drawing"]["assumptions"] = ["estimate"]
        self.doc["drawing"]["dimensions"]["foot"]["source"] = "estimated"
        self.assertFalse(self.review()["ready"])

    def test_wrong_volume(self):
        self.doc["target"]["volume_mm3"] = 123
        self.assertIn("volume", self.review()["reason"])

    def test_no_volume(self):
        self.doc["target"].pop("volume_mm3")
        self.assertAlmostEqual(self.review()["predicted"]["volume_mm3"], 83842.8247390044)

    def test_side_profile(self):
        self.doc = dict(drawing=dict(title="Offset", units="mm", views=["Side"],
                        dimensions=dict(t=dict(mm=8, view="Side", source="marked")),
                        assumptions=[], unresolved=[]), target=dict(size_mm=[8,20,30]),
                        steps=[dict(stage="Plate", mode="add", shape="box", axis="X",
                                    start=-2, end=["sub","$t",2], rect=[-5,1,15,31]),
                               dict(stage="Pocket", mode="cut", shape="box", axis="X",
                                    start=3, end=7, rect=[1,3,6,13])])
        result = self.review()
        self.assertEqual(result["predicted"]["volume_mm3"], 4650)
        self.assertEqual(result["submit_arguments"]["params"]["steps"][0]["origin"], [-2,-5,1])
        self.doc["steps"][1]["rect"][0] = -6
        self.assertFalse(self.review()["ready"])
        self.doc["steps"][1]["rect"] = [1,3,6,13]
        self.doc["target"]["size_mm"][1] = 18
        self.assertIn("span", self.review()["reason"])

    def test_overlaps_and_later_fill(self):
        from drawing_background775 import _measure
        block = (0,8,(0,0,20,20),True)
        cuts = [(1,9,(8,8,3),False), (1,9,(12,8,3),False)]
        with self.assertRaisesRegex(ValueError,"crossing"):
            _measure([block]+cuts, "Z")
        import math
        result = _measure([block, cuts[0], (3,6,(8,8,1),True)], "Z")
        self.assertAlmostEqual(result["volume_mm3"], 3200-60*math.pi)

    def test_arc_stock_and_clearance(self):
        import math
        import drawing_verify775
        self.doc = dict(drawing=dict(title="Arc bracket",units="mm",views=["Front"],dimensions={"h":{"mm":8,"view":"Front","source":"marked"}},assumptions=[],unresolved=[]),target=dict(size_mm=[55,30,8]),steps=[dict(stage="Base",shape="poly",mode="add",axis="Z",start=0,end="$h",points=[[0,0],[40,0],[40,30,55,15],[0,30]]),dict(stage="Hole",shape="cyl",mode="cut",axis="Z",start=-1,end=9,center=[44,15],radius=2)],hole_groups=[dict(name="Bore",axis="Z",indices=[2],centers=[[44,15]],diameter=4,tolerance_mm=.01)])
        result = self.review()
        self.assertTrue(result["ready"], result)
        self.assertEqual(result["predicted"]["min_edge_margin_mm"], 9)
        self.assertEqual(result["submit_arguments"]["params"]["steps"][1]["depth"], 8)
        steps, _ = plan771.compile_plan(self.doc)
        evidence = dict(body_count=1, bounds_mm=[0,0,0,55,30,8],
                        volume_mm3=8*(1200+math.pi*(112.5-4)),
                        holes=[dict(axis="Z",center=[44,15],diameter=4,start=0,end=8)])
        self.assertTrue(drawing_verify775.verify(self.doc, steps, evidence)["verified"])
        evidence["holes"][0]["start"] = .5
        self.assertFalse(drawing_verify775.verify(self.doc, steps, evidence)["verified"])
        self.doc["steps"][1]["center"][0] = 53
        self.doc["hole_groups"][0]["centers"][0][0] = 53
        self.assertFalse(self.review()["ready"])

    def test_mixed_fork(self):
        import csharp774
        from background_shapes import recipe
        self.doc = plan771.parse((HERE/"examples/checked-fork771.json").read_text("utf8"))
        result = self.review()
        self.assertTrue(result["ready"], result)
        self.assertFalse(result["submitted"])
        self.assertEqual(result["source_steps"], [1,2,2,3,3,4,5,6,7,8])
        args = result["submit_arguments"]
        rows = args["params"]["steps"]
        self.assertEqual(rows[2]["dir"], [1,0,0])
        self.assertEqual(rows[4]["origin"], [-32,0,45])
        self.assertEqual(rows[5]["mode"], "subtract")
        self.assertEqual(rows[6]["dir"], [0,0,1])
        self.assertEqual(result["predicted"]["bounds_mm"], [-55,-35,0,55,35,63])
        self.assertAlmostEqual(recipe(args)[2], self.doc["target"]["volume_mm3"])
        csharp774.validate(args)
        self.doc["steps"][1]["points"][-1][-1] = 64
        self.assertFalse(self.review()["ready"])

    def test_three_directions(self):
        import math
        from drawing_background775 import _mixed
        box = ("Stock", "add", "poly", "Z", 0,20, [(0,0),(20,0),(20,20),(0,20)])
        x = ("X bore", "cut","cyl","X",-1,22, 4,4, 1)
        y = ("Y bore", "cut","cyl","Y",10,23, 5,14, 2)
        z = ("Z bore", "cut","cyl","Z",0,20, 15,15, 3)
        predicted, rows, _ = _mixed([box,x,y,z])
        self.assertAlmostEqual(predicted["volume_mm3"], 8000-240*math.pi)
        self.assertEqual(rows[2]["origin"], [5,10,14])
        self.assertEqual(rows[2]["dir"], [0,1,0])
        with self.assertRaisesRegex(ValueError,"intersecting"):
            _mixed([box,x,(*z[:6],15,4,2)])
        with self.assertRaisesRegex(ValueError,"partial"):
            _mixed([box,(*x[:6],1,4,2)])

    def test_box_overlap_with_side_pocket(self):
        from drawing_background775 import _mixed
        box = ("Base", "add", "poly", "Z", 0,5, [(0,0),(20,0),(20,20),(0,20)])
        ledge = ("Post", "add", "poly","X",4,12, [(1,4),(9,4),(9,12),(1,12)])
        pocket = ("Slot", "cut", "poly","Y",2,10,[(5,6),(9,6),(9,9),(5,9)])
        predicted, rows, _ = _mixed([box,ledge,pocket])
        self.assertEqual(predicted["volume_mm3"], 2000+8*8*7-4*7*3)
        self.assertEqual(rows[2]["mode"], "subtract")
        with self.assertRaisesRegex(ValueError,"additions before"):
            _mixed([box,ledge,pocket,ledge])

    def test_axial_boss_and_side_cut(self):
        import math
        from drawing_background775 import _mixed
        base = ("Stock", "add","poly","Z",0,12, [(0,0),(24,0),(24,24),(0,24)])
        boss = ("Boss","add","cyl","X",24,32, 12,6, 4)
        cut = ("Bore","cut","cyl","X",20,33, 12,6, 2)
        predicted, _, _ = _mixed([base,boss,cut])
        self.assertAlmostEqual(predicted["volume_mm3"], 24*24*12+(16*8-4*12)*math.pi)
        with self.assertRaisesRegex(ValueError,"overlapping cylinder"):
            _mixed([base,(*boss[:4],23,*boss[5:])])

    def test_mixed_no_change_or_edge_only(self):
        from drawing_background775 import _mixed
        block = ("Base","add","poly","Z",0,5, [(0,0),(10,0),(10,10),(0,10)])
        inner = ("Post","add","poly","Y",1,3, [(0,1),(5,1),(5,4),(0,4)])
        with self.assertRaisesRegex(ValueError,"no measurable"):
            _mixed([block,inner])
        corner = ("Post","add","poly","Y",1,3, [(10,5),(15,5),(15,7),(10,7)])
        with self.assertRaisesRegex(ValueError,"edge-only"):
            _mixed([block,corner])
