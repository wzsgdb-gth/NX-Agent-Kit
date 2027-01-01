"""No NX required. Exercise the C# Journal boundary using fixed synthetic receipts."""

import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import csharp774 as cs


class SolidChannel(TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.exe = home / "NX" / "NXBIN" / "run_journal.exe"
        self.exe.parent.mkdir(parents=True)
        self.exe.touch()
        self.job = home / ".nxak-v2" / "jobs" / ("a" * 32)
        self.job.mkdir(parents=True)
        (self.job / "temp").mkdir()
        self.request = self.job / "request.json"
        self.saved = self.job / "saved.json"
        self.data = {"l": 12.5, "w": 10, "h": 4}
        self.request.write_text(json.dumps(self.data), encoding="utf8")
        self.digest = cs.shapes.digest(self.data)
        self.env = dict(NXAK_JOB_HOME=str(home), TEMP=str(self.job / "temp"),
                        NXAK_BLOCK_JOB=self.job.name, NXAK_REQUEST_DIGEST=self.digest)
        self.launch = self.enterContext(patch.object(cs.subprocess, "run"))
        self.report = dict(reopened=True, digest=self.digest, volume_mm3=500.0)
        self.launch.side_effect = self.simulate

    def simulate(self, argv, **kwargs):
        name = "block.prt" if kwargs["env"]["NXAK_SHAPE"] == "box" else "model.prt"
        (self.job / name).write_bytes(b"synthetic part")
        (self.job / "csharp.json").write_text(json.dumps(self.report), encoding="utf8")

    def execute(self):
        return cs.run(self.exe, self.job, self.env, self.digest)

    def test_one_fixed_journal(self):
        result = self.execute()
        self.assertEqual(result, dict(request=self.data, reopened=True,
                                      channel="csharp", volume_mm3=500.0))
        self.assertEqual(cs.shapes.read_json(self.saved), result)
        self.launch.assert_called_once()
        args, opts = self.launch.call_args
        self.assertEqual(args[0], [str(self.exe), str(Path(cs.__file__).resolve().with_name("Box774.cs"))])
        self.assertEqual(opts["cwd"], self.job)
        self.assertEqual(opts["env"]["NXAK_BOX_MM"], "12.5,10,4")
        self.assertNotIn("NXAK_BOX_MM", self.env)
        self.assertTrue(opts["check"])

    def test_no_overwrite(self):
        for name in ("csharp.json", "block.prt", "saved.json"):
            file = self.job / name
            file.write_bytes(b"old")
            with self.assertRaises(ValueError):
                self.execute()
            self.assertEqual(file.read_bytes(), b"old")
            file.unlink()
        self.launch.assert_not_called()

    def test_bad_request(self):
        for data in ({"shape": "sphere", "params": {"d": 10}},
                     dict(self.data, w=True), dict(self.data, h=5)):
            self.request.write_text(json.dumps(data), encoding="utf8")
            with self.assertRaises(ValueError):
                self.execute()
        self.launch.assert_not_called()

    def submit_shape(self, shape, params):
        self.data = {"shape": shape, "params": params}
        self.request.write_text(json.dumps(self.data), encoding="utf8")
        self.digest = cs.shapes.digest(self.data)
        self.env["NXAK_REQUEST_DIGEST"] = self.digest
        self.report["digest"] = self.digest

    def test_fixed_solid_dimensions(self):
        for shape, params, dims in (
            ("tube", {"id": 8, "h": 15, "od": 20}, "20,8,15"),
            ("flange", {"count": 4, "hole_d": 8, "pcd": 60, "od": 80, "h": 10, "id": 30},
             "80,30,10,60,8,4"),
            ("shaft", {"segments": [{"l": 6, "d": 20}, {"d": 12.5, "l": 30}]}, "20,6,12.5,30"),
            ("plate", {"l": 40, "w": 30, "h": 5, "holes": []}, "40,30,5"),
            ("plate", {"w": 30, "l": 40, "h": 5, "holes": [[5, 6, 4], [25, 23, 8.5]]},
             "40,30,5,5,6,4,25,23,8.5"),
            ("extrude", dict(vertices=[[0, 0], [18, 0], [0, 12]], distance=4), "4,0,0,3,0,0,18,0,0,12"),
            ("extrude", dict(vertices=[[-20, -10], [20, -10], [20, 10], [0, 10], [0, 20], [-20, 20]],
                             holes=[[-12, 6, 4], [7, -3, 5]], distance=5.5, offset=2, reverse=True),
             "5.5,2,1,6,-20,-10,20,-10,20,10,0,10,0,20,-20,20,-12,6,4,7,-3,5"),
            ("array_plate", dict(l=100, w=60, h=20, rows=2, cols=2, pitch_x=76, pitch_y=36,
                                 hole_d=8, chamfer=1), "100,60,20,2,2,76,36,8,1,0"),
            ("array_plate", dict(l=100, w=60, h=20, rows=1, cols=2, pitch_x=76, pitch_y=0,
                                 hole_d=8, chamfer=1, corner_r=5), "100,60,20,1,2,76,0,8,1,5"),
            ("revolve", dict(vertices=[[1, 1], [4, 1], [4, 6], [1, 6]],
                             axis_start=[0, 0], axis_end=[0, 1], angle=360),
             "360,0,0,0,0,1,4,1,1,4,1,4,6,1,6"),
            ("revolve", dict(vertices=[[-5, 1], [4, 1], [4, 8]],
                             axis_start=[-2, -2], axis_end=[3, -2], angle=72.5, reverse=True),
             "72.5,1,-2,-2,3,-2,3,-5,1,4,1,4,8"),
            ("sphere", {"d": 25.5}, "25.5"),
            ("cylinder", {"d": 8, "h": 3}, "8,3"),
            ("cone", {"d1": 16, "d2": 0, "h": 10}, "16,0,10"),
            ("cone", {"d1": 16, "d2": 4, "h": 10}, "16,4,10"),
        ):
            with self.subTest(params=params):
                self.submit_shape(shape, params)
                self.assertIsNone(cs.validate(self.data))
                self.report["volume_mm3"] = cs.shapes.recipe(self.data)[2]
                self.assertEqual(self.execute()["request"], self.data)
                child = self.launch.call_args.kwargs["env"]
                self.assertEqual(child["NXAK_SHAPE"], shape)
                self.assertEqual(child["NXAK_BOX_MM"], dims)
                self.assertFalse((self.job / "block.prt").exists())
                for name in ("saved.json", "model.prt", "csharp.json"):
                    (self.job / name).unlink()

    def test_managed_pulley_and_arc_wire_format(self):
        plain = dict(outer_d=80, bore=20, grooves=2, angle=40, depth=4, pitch=12, margin=3)
        keyed = dict(pitch_d=140, bore=42, grooves=7, angle=34, hub_d=90, hub_w=150, key_w=12, key_h=4.3)
        arc = dict(center=[-4, 8], radius=20, start_deg=-30, end_deg=200, closure="chord", distance=6)
        for shape, params, fields, name in (
            ("vpulley", plain, "80,20,2,40,4,12,3", "Pulley774.cs"),
            ("keyed_pulley", keyed, "140,42,7,34,90,150,12,4.3", "Pulley774.cs"),
            ("keyed_pulley", dict(keyed, light_holes=6, light_r=53, light_d=8),
             "140,42,7,34,90,150,12,4.3,6,53,8", "Pulley774.cs"),
            ("arc_extrude", arc, "6,0,0,-4,8,20,-30,200,0", "Box774.cs"),
            ("arc_extrude", dict(arc, closure="sector", offset=2, reverse=True),
             "6,2,1,-4,8,20,-30,200,1", "Box774.cs"),
        ):
            self.submit_shape(shape, params)
            self.report["volume_mm3"] = cs.shapes.recipe(self.data)[2]
            self.execute()
            self.assertEqual(Path(self.launch.call_args.args[0][1]).name, name)
            self.assertEqual(self.launch.call_args.kwargs["env"]["NXAK_BOX_MM"], fields)
            for filename in ("saved.json", "model.prt", "csharp.json"):
                (self.job / filename).unlink()
        for shape, params in (("keyed_pulley", dict(keyed, light_r=53)),
                              ("vpulley", dict(plain, grooves=True)),
                              ("arc_extrude", dict(arc, end_deg=330))):
            self.submit_shape(shape, params)
            with self.assertRaises(ValueError):
                self.execute()
        self.assertEqual(self.launch.call_count, 5)

    def test_bearing_expression_and_copy_checks(self):
        import bearing703
        p = dict(length=120, width=60, foot=12, span=64, web=32, boss=54, bore=32, bolt=10)
        self.submit_shape("native_bearing", p)
        self.assertEqual(",".join(cs._prepare(self.data)[1]), "120,60,12,64,32,54,32,10")
        values = dict(p, web=36)
        self.submit_shape("native_edit", dict(kind="native_bearing", base=p, changes=dict(web=36),
                                             source_task_id="b"*32, source_sha256="1"*64))
        self.assertEqual(",".join(cs._prepare(self.data)[1]), "120,60,12,64,36,54,32,10")
        rows = {"nxak_" + k: dict(mm=v) for k, v in values.items()}
        for key, formula, value in bearing703._derived(values):
            rows["nxak_" + key] = dict(mm=value, formula=formula)
        proof = dict(expressions=rows, source_sha256="1"*64, edited_sha256="2"*64, edit_verified=True)
        self.assertEqual(cs.native_proof(self.data, proof, "2"*64), proof)
        rows["nxak_reach"]["formula"] = "46"
        with self.assertRaises(ValueError):
            cs.native_proof(self.data, proof, "2"*64)
        self.launch.assert_not_called()

    def test_profile_limits(self):
        points = [[100 * math.cos(i * math.pi / 32), 100 * math.sin(i * math.pi / 32)] for i in range(64)]
        holes = [[5 * i, 0, 2] for i in range(-16, 16)]
        self.submit_shape("extrude", dict(vertices=points, holes=holes, distance=5))
        _, dimensions, name, expected = cs._prepare(self.data)
        self.assertEqual(dimensions[:4], ("5", "0", "0", "64"))
        self.assertEqual(len(dimensions), 4 + 2 * 64 + 3 * 32)
        self.assertEqual(dimensions[-3:], ("75", "0", "2"))
        self.assertEqual(name, "model.prt")
        self.assertAlmostEqual(expected, 5 * (320000 * math.sin(math.pi / 32) - 32 * math.pi))
        self.launch.assert_not_called()

    def test_reject_profiles_before_launch(self):
        plate = dict(l=100, w=60, h=20, rows=2, cols=2, pitch_x=76, pitch_y=36, hole_d=8, chamfer=1)
        prism = dict(vertices=[[0, 0], [20, 0], [20, 10], [0, 10]], distance=8)
        for shape, params in (
            ("revolve", dict(vertices=prism["vertices"], axis_start=[0, 0], axis_end=[1, 0], angle=361)),
            ("revolve", dict(vertices=prism["vertices"], axis_start=[0, 5], axis_end=[1, 5], angle=90)),
            ("extrude", dict(prism, holes=[[2, 5, 4]])),
            ("extrude", dict(prism, holes=[[5, 5, 3], [7, 5, 2]])),
            ("extrude", dict(prism, vertices=[[0, 0], [10, 10], [0, 10], [10, 0]])),
            ("extrude", dict(prism, reverse=1)),
            ("extrude", dict(prism, offset=-1)),
            ("extrude", dict(prism, offset="1,2")),
            ("array_plate", dict(plate, chamfer=0)),
            ("array_plate", dict(plate, corner_r=30)),
            ("array_plate", dict(plate, rows=True)),
            ("array_plate", dict(plate, cols=1)),
            ("array_plate", dict(plate, pitch_x=10)),
        ):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.submit_shape(shape, params)
                self.execute()
        self.launch.assert_not_called()

    def test_forbidden_solid(self):
        for shape, params in (
            ("sphere", {"d": 5, "center": [1, 0, 0]}),
            ("cylinder", {"d": 8, "h": 3, "dir": [1, 0, 0]}),
            ("cone", {"d1": 16, "d2": 16, "h": 10}),
            ("cone", {"d1": 16, "d2": -1, "h": 10}),
            ("tube", {"od": 20, "id": 19.99, "h": 15}),
            ("shaft", {"segments": [{"d": 10, "l": 15}, {"d": 10, "l": 12}]}),
            ("shaft", {"segments": [{"d": 10, "l": 50001}, {"d": 8, "l": 50000}]}),
            ("plate", {"l": 40, "w": 30, "h": 5, "holes": [[2, 5, 4]]}),
            ("plate", {"l": 40, "w": 30, "h": 5, "holes": [[5, 5, 4], [9, 5, 4]]}),
            ("flange", {"od": 80, "id": 30, "h": 10, "pcd": 60, "hole_d": 8, "count": 32}),
            ("flange", {"od": 80, "id": 30, "h": 10, "pcd": 36, "hole_d": 8, "count": 4}),
            ("flange", {"od": 80, "id": 30, "h": 10, "pcd": 72, "hole_d": 8, "count": 4}),
            ("flange", {"od": 80, "id": 30, "h": 10, "pcd": 60, "hole_d": 8, "count": True}),
            ("plate", {"l": 40, "w": 30, "h": 5, "holes": [[5, 5, "4,1"]]}),
        ):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.submit_shape(shape, params)
                self.execute()
        self.launch.assert_not_called()

    def test_no_io_validation(self):
        with patch.object(cs.shapes, "read_json", side_effect=AssertionError("no job IO")):
            self.assertIsNone(cs.validate(self.data))
            for data in (None, [], {"shape": []}, {"shape": "flange", "params": {}},
                         {"shape": "tube", "params": {"od": 20, "id": 22, "h": 12}},
                         {"shape": "shaft", "params": {"segments": [False]}},
                         {"shape": "plate", "params": {"l": 10, "w": 10, "h": 5,
                                                       "holes": [[0, 1, 2]]}}):
                with self.subTest(data=data), self.assertRaises(ValueError):
                    cs.validate(data)
        self.launch.assert_not_called()

    def test_compound_numeric_protocol(self):
        steps = [dict(op="box", l=10, w=12, h=3),
                 dict(op="cylinder", mode="unite", origin=[4, 5, 3], d=5, h=9, dir=[0, 0, 4]),
                 dict(op="hole", x=4, y=5, top=12, d=2, depth=12, through=True)]
        self.submit_shape("compound", dict(steps=steps, expected_mm3=360 + 44.25 * math.pi))
        self.assertEqual(",".join(cs._prepare(self.data)[1]),
                         "3,1,0,0,0,0,10,12,3,2,1,4,5,3,5,9,0,0,1,5,2,4,5,12,2,12,1")
        steps[1]["mode"] = "unite,2"
        with self.assertRaises(ValueError):
            cs.validate(self.data)
        self.launch.assert_not_called()

    def test_examples_expand_without_scripts_or_variable_names(self):
        for name in ("compound", "parametric"):
            source = Path(cs.__file__).with_name("examples") / (name + "-parts.json")
            for request in json.loads(source.read_text(encoding="utf8")):
                shape, fields, filename, volume = cs._prepare(request)
                self.assertEqual((shape, filename), (name, "model.prt"))
                self.assertGreater(volume, 0)
                self.assertGreaterEqual(int(fields[0]), 2)
                for field in fields:
                    self.assertRegex(field, r"^-?[0-9]+(?:[.][0-9]+)?$")
        self.launch.assert_not_called()

    def test_native_parameter_verification(self):
        hub = dict(od=60, plate=8, hub=30, rise=15, bore=12)
        self.submit_shape("native_hub", hub)
        self.assertEqual(cs._prepare(self.data)[1], ("60", "8", "30", "15", "12"))
        rows = {"nxak_" + k: {"mm": v} for k, v in hub.items()}
        rows["nxak_height"] = dict(mm=23, formula="nxak_plate+nxak_rise")
        self.report.update(expressions=rows, edit_verified=True, volume_mm3=cs.shapes.recipe(self.data)[2])
        result = self.execute()
        self.assertTrue(result["edit_verified"])
        self.assertEqual(result["expressions"], rows)
        self.assertTrue(self.launch.call_args.args[0][1].endswith("Native774.cs"))
        for field in (dict(edit_verified=1), dict(expressions={})):
            with self.assertRaises(ValueError):
                cs.native_proof(self.data, dict(result, **field))
        result["expressions"]["nxak_height"]["formula"] = "23"
        with self.assertRaises(ValueError):
            cs.native_proof(self.data, result)

    def test_native_shaft_order_and_clearance(self):
        shaft = dict(d1=50, d2=35, d3=22, l1=10, l2=20, l3=15, bore=8, recess=16, depth=5)
        self.submit_shape("native_shaft", shaft)
        self.assertEqual(",".join(cs._prepare(self.data)[1]), "50,35,22,10,20,15,8,16,5")
        shaft["recess"] = 4
        with self.assertRaises(ValueError):
            cs.validate(self.data)
        self.launch.assert_not_called()

    def test_managed_feature_tree_proof(self):
        import pattern703
        plate = dict(length=120, width=64, height=10, pitch=40, margin=12, d=8)
        self.submit_shape("native_nodes", plate)
        self.assertEqual(",".join(cs._prepare(self.data)[1]), "120,64,10,40,12,8")
        rows = {"nxak_" + k: dict(mm=v) for k, v in plate.items()}
        for key, value in pattern703._derived(plate).items():
            rows["nxak_" + key] = dict(mm=value, formula=pattern703.FORMULAS[key])
        rows["nxak_ycenter"] = dict(mm=32, formula="nxak_width/2")
        proof = dict(edit_verified=True, expressions=rows, holes_verified=6,
                     mirror_verified=True, pattern_verified=True)
        self.assertEqual(cs.native_proof(self.data, proof), proof)
        for field in (dict(holes_verified=5), dict(mirror_verified=1), dict(pattern_verified=False)):
            with self.assertRaises(ValueError):
                cs.native_proof(self.data, dict(proof, **field))
        del rows["nxak_ycenter"]
        self.submit_shape("native_pattern", plate)
        result = cs.native_proof(self.data, proof)
        self.assertNotIn("mirror_verified", result)
        self.assertNotIn("pattern_verified", result)
        self.launch.assert_not_called()

    def test_wrong_job(self):
        self.env["NXAK_BLOCK_JOB"] = "c" * 32
        with self.assertRaises(ValueError):
            self.execute()
        self.launch.assert_not_called()

    def test_invalid_receipt(self):
        for bad in (dict(digest="b" * 64), dict(reopened=1), dict(volume_mm3=5010)):
            with patch.dict(self.report, bad), self.assertRaises(ValueError):
                self.execute()
            self.assertFalse(self.saved.exists())
            (self.job / "block.prt").unlink()
            (self.job / "csharp.json").unlink()

    def test_no_receipt_on_zero_exit(self):
        self.launch.side_effect = None
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.saved.exists())

    def test_timeout_never_retried(self):
        self.launch.side_effect = subprocess.TimeoutExpired("runner", 600)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.execute()
        self.launch.assert_called_once()
        self.assertFalse(self.saved.exists())
