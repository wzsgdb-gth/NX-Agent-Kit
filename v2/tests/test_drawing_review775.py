# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import background
import drawing_mcp771 as bridge
from p9 import inspect_job


class RoundTrip(unittest.TestCase):
    def setUp(self):
        self.examples = Path(__file__).resolve().parents[1]/"examples"
        self.doc = json.loads((self.examples/"angled775.json").read_text("utf8"))
        self.session = bridge.Session()

    def request(self):
        return self.session.review(json.dumps(self.doc), batch_repair=True)

    def test_no_live_ticket(self):
        r = self.request()
        self.assertTrue(r["reviewed"] and r["background_only"] and r["plan_projection"]["verified"])
        with self.assertRaises(ValueError):
            self.session.submit(r["digest"])
        self.doc["reference_views"]["top"]["points_mm"][0][0] = 1
        newer = self.request()
        self.assertFalse(newer["reviewed"])
        self.assertIsNone(newer["repair"])
        self.assertNotIn("background", newer)

    def test_multiple_fields_also_need_batch(self):
        doc = json.loads((self.examples/"checked-mount771.json").read_text("utf8"))
        doc["steps"][2].update(radius=11, center=[0, 1])
        doc["hole_groups"][0]["diameter"] = ["mul", 2, "$boreR"]
        with self.assertRaisesRegex(ValueError, "batch_repair=true"):
            self.session.review(json.dumps(doc), suggest_repair=True)
        result = self.session.review(json.dumps(doc), batch_repair=True)
        self.assertEqual(len(result["repair"]["changes"]), 2)

    def test_literal_axis(self):
        self.doc["angled"]["holes"][0]["top"][0] += 1
        r = self.request()
        self.assertFalse(r["reviewed"])
        self.assertEqual(r["repair"]["changes"][0]["after"], [26,18])
        fixed = self.session.review(json.dumps(r["repair"]["candidate_document"]))
        self.assertTrue(fixed["reviewed"])
        self.assertEqual(r["repair"]["candidate_digest"], fixed["digest"])
        self.doc["reference_views"]["front"]["axes_mm"][0][2] = 25
        self.assertIsNone(self.request()["repair"])

    def test_axis_repair_limits(self):
        for field, value, allowed in (
            ("top", [29, 22], True),       # 3-4-5 offset
            ("bottom", [17, 11], True),
            ("diameter", 11, True),
            ("top", [30, 22], False),      # both components < 5, distance > 5
            ("bottom", [14, 15], False),
            ("diameter", 11.01, False),
        ):
            with self.subTest(field=field, value=value):
                hole = self.doc["angled"]["holes"][0]
                original = hole[field]
                hole[field] = value
                result = self.request()
                hole[field] = original
                self.assertFalse(result["reviewed"])
                self.assertEqual(result["repair"] is not None, allowed)

    def test_no_vertical_to_inclined_repair(self):
        # Both endpoints are within 5 mm of their individual targets.
        hole = self.doc["angled"]["holes"][0]
        hole["bottom"] = hole["top"] = [23, 16]
        result = self.request()
        self.assertFalse(result["reviewed"])
        self.assertIsNone(result["repair"])

    def test_protect_named_dimension(self):
        self.doc["drawing"]["dimensions"]["explicit"] = dict(mm=27,view="XY",source="marked")
        self.doc["angled"]["holes"][0]["top"][0] = "$explicit"
        self.assertIsNone(self.request()["repair"])

    def test_more_than_one_error(self):
        self.doc = json.loads((self.examples/"checked-fork771.json").read_text("utf8"))
        self.doc["steps"][2]["center"][0] = 1
        self.doc["steps"][3]["repeat"]["delta"][0] = 89
        r = self.request()
        self.assertFalse(r["reviewed"])
        self.assertEqual(len(r["repair"]["changes"]), 2)
        self.assertIsNone(self.session.pending)

    def test_verify_separate_projections(self):
        r = self.request()
        rows = r["background"]["submit_arguments"]["params"]
        pts = self.doc["angled"]["vertices"]
        data = dict(volume_mm3=r["background"]["predicted"]["volume_mm3"], body_count=1,
                    bounds_mm=[0,0,0,80,48,12], vertices_mm=[p+[z] for p in pts for z in (0,12)],
                    holes=[dict(point=[20,15,0],direction=[6,3,12],diameter=6,start_z=0,end_z=12)])
        result = dict(shape="compound", state="completed", dimensions_mm=rows,
                      artifact_integrity="matched", artifact_sha256="a"*64)
        def inspect():
            return inspect_job.inspect_drawing(Path("."), "b"*32, json.dumps(self.doc),r["digest"])["drawing_check"]
        with patch.object(background,"status",return_value=result), \
                patch.object(background,"folder",return_value=Path(".")), \
                patch.object(inspect_job,"_read_snapshot",return_value=data):
            self.assertTrue(inspect()["verified"])
            data["vertices_mm"][0][0] += 1
            self.assertFalse(inspect()["verified"])
            self.doc["reference_views"]["top"]["points_mm"][0][0] = 1
            with self.assertRaisesRegex(ValueError,"digest mismatch"):
                inspect()


class CompoundSource(unittest.TestCase):
    def setUp(self):
        import base64
        import hashlib
        from tests.test_section_matrix776 import fixture
        image = b"\x89PNG\r\n\x1a\nsource"
        self.encoded = base64.b64encode(image).decode()
        image_id = hashlib.sha256(image).hexdigest()
        sections = fixture()[1]
        for i, section in enumerate(sections):
            section["image_sha256"] = image_id
            section["rows"][0]["evidence_id"] = "section."+str(i)
            section["spec"]["origin"] = [0,1+10*i,2]
            section["rows"][0]["intervals"] = [[0,20]]
        self.doc = dict(drawing=dict(title="Two steps", units="mm", dimensions=[
            dict(id="width", value=12, estimated=False, refs=[[1,"w"]]),
            dict(id="bore", value=4, estimated=False, refs=[[2,"d"]])]),
            image_sha256=image_id, section_matrix=sections,
            compound=dict(steps=[dict(op="box", l=20, w=12, h=5),
                                 dict(op="cylinder", d=4, h=7, origin=[10,6,-1], dir=[0,0,1], mode="subtract")],
                          expected_mm3=1137.1681469282041))

    def test_image_review_and_binding(self):
        s = bridge.Session()
        raw = json.dumps(self.doc)
        with self.assertRaises(ValueError):
            s.review(raw)
        r = s.review(raw, image_base64=self.encoded)
        self.assertTrue(r["background_only"] and r["image_bound"] and r["reviewed"])
        self.assertFalse(r["whole_drawing_verified"])
        self.assertIsNone(s.pending)
        args = r["background"]["submit_arguments"]
        binding, request = background.bind_drawing(args, r["drawing_json"], r["digest"])
        self.assertEqual(binding["image_sha256"], self.doc["image_sha256"])
        self.assertEqual(request, args)
        self.doc["section_matrix"][0]["rows"][0]["intervals"][0][0] -= 1
        with self.assertRaises(ValueError):
            background.bind_drawing(args, json.dumps(self.doc), r["digest"])
        args["params"]["steps"][0]["l"] += 1
        with self.assertRaises(ValueError):
            background.bind_drawing(args, raw, r["digest"])

    def test_diameter_repair_preserves_registered_views(self):
        from unittest.mock import patch
        s = bridge.Session()
        doc = self.doc
        doc["compound"]["steps"][1]["d"] = 4.25
        doc["section_matrix"][0]["spec"]["origin"] = [0,6,2]
        doc["section_matrix"][0]["rows"][0]["intervals"] = [[0,8],[12,20]]
        opts = dict(image_base64=self.encoded, projection_scan={"views":[]})
        with patch.object(bridge,"_registered_views",return_value={"edge_sha256":"a"*64}):
            response = s.review(json.dumps(doc),suggest_repair=True,**opts)
            self.assertFalse(response["submitted"] or response["reviewed"] or response["nx_executed"])
            fix = response["repair"]
            candidate = fix["candidate_document"]
            self.assertEqual(candidate["projection_sha256"],"a"*64)
            self.assertEqual(candidate["compound"]["steps"][1]["d"],4)
            self.assertEqual(candidate["section_matrix"],doc["section_matrix"])
            self.assertEqual(fix["candidate_digest"],s.review(json.dumps(candidate),**opts)["digest"])
            with self.assertRaises(ValueError):
                s.review(json.dumps(candidate),image_base64=self.encoded)
        for bad in (4.5,0,True,"4"):
            doc["compound"]["steps"][1]["d"] = bad
            with self.assertRaises(ValueError):
                s.review(json.dumps(doc),suggest_repair=True,image_base64=self.encoded)
        doc["compound"]["steps"][1]["d"] = 4.25
        doc["section_matrix"][0]["rows"][0]["intervals"] = [[0,7.875],[12.125,20]]
        with self.assertRaises(ValueError):
            s.review(json.dumps(doc),suggest_repair=True,image_base64=self.encoded)

    def test_radial_repair_needs_review_and_original_dimensions(self):
        import math
        s = bridge.Session()
        drawing = self.doc["drawing"]
        drawing["levels"] = [dict(id="A", z_mm=0, tolerance_mm=.02, estimated=False)]
        drawing["radial_groups"] = [dict(id="circle", center=[10,6], diameter=10,
            phase_deg=0, kind="bore", estimated=False, members=[2,3], tolerance_mm=.02)]
        params = self.doc["compound"]
        first = params["steps"][1]
        first["origin"] = [14.6,6,-1]
        params["steps"].append(dict(first, origin=[5,6,-1]))
        params["expected_mm3"] = 1200 - 40*math.pi
        drawing["dimensions"][1]["refs"].append([3,"d"])
        raw = json.dumps(self.doc)
        with self.assertRaises(ValueError):
            s.review(raw, image_base64=self.encoded)
        r = s.review(raw, image_base64=self.encoded, suggest_repair=True)
        self.assertFalse(r["reviewed"] or r["submitted"] or r["nx_executed"])
        self.assertIsNone(s.pending)
        repair = r["repair"]
        fixed = repair["candidate_document"]
        self.assertEqual(fixed["compound"]["steps"][1]["origin"], [15,6,-1])
        self.assertEqual(fixed["section_matrix"], self.doc["section_matrix"])
        renewed = s.review(json.dumps(fixed), image_base64=self.encoded)
        self.assertEqual(renewed["digest"], repair["candidate_digest"])
        self.assertEqual((renewed["plane_levels"], renewed["radial_members"]), (1,2))
        self.assertIsNone(s.pending)
        args = renewed["background"]["submit_arguments"]
        with self.assertRaises(ValueError):
            background.bind_drawing(args, raw, renewed["digest"])
        fixed["drawing"]["levels"][0]["z_mm"] = 1
        with self.assertRaises(ValueError):
            background.bind_drawing(args, json.dumps(fixed), renewed["digest"])
        drawing["dimensions"].append(dict(id="X",value=14.6,refs=[[2,"origin",0]],estimated=False))
        with self.assertRaises(ValueError):
            s.review(json.dumps(self.doc), image_base64=self.encoded, suggest_repair=True)

    def test_radial_multiple_changes_require_explicit_batch(self):
        import math
        s = bridge.Session()
        self.doc["drawing"]["radial_groups"] = [dict(id="circle", center=[10,6], diameter=10,
            phase_deg=0, kind="bore", estimated=False, members=[2,3], tolerance_mm=.02)]
        params = self.doc["compound"]
        first = params["steps"][1]
        first["origin"] = [14.6,6,-1]
        params["steps"].append(dict(first, origin=[5.4,6,-1]))
        params["expected_mm3"] = 1200 - 40*math.pi
        self.doc["drawing"]["dimensions"][1]["refs"].append([3,"d"])
        raw = json.dumps(self.doc)
        with self.assertRaisesRegex(ValueError, "batch_repair=true"):
            s.review(raw, image_base64=self.encoded, suggest_repair=True)
        for invalid in ("true", 1, None):
            with self.assertRaisesRegex(ValueError, "boolean"):
                s.review(raw, image_base64=self.encoded, suggest_repair=True, batch_repair=invalid)
        self.assertIsNone(s.pending)
        self.assertIsNone(s.prepared)
        r = s.review(raw, image_base64=self.encoded, batch_repair=True)
        self.assertFalse(r["reviewed"] or r["submitted"] or r["nx_executed"])
        self.assertEqual([item["index"] for item in r["repair"]["changes"]], [2, 3])
        self.assertTrue(r["repair"]["requires_review"])
        self.assertIsNone(s.pending)
        fixed = r["repair"]["candidate_document"]
        renewed = s.review(json.dumps(fixed), image_base64=self.encoded)
        self.assertEqual(renewed["digest"], r["repair"]["candidate_digest"])

    def test_route_limits(self):
        import drawing_review775 as review
        import plan771
        raw = " "*26000 + json.dumps(self.doc)
        self.assertEqual(review.parse_document(raw), self.doc)
        with self.assertRaises(ValueError):
            plan771.parse(raw)
        for bad in [" "*26000+"{}", " "*65537+raw, " "*26000+'{"compound":1,"compound":2}']:
            with self.assertRaises(ValueError):
                review.parse_document(bad)
        with self.assertRaises(ValueError):
            review.split(dict(self.doc, reference_views={}))
