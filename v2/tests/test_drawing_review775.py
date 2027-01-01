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
