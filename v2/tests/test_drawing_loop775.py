# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import drawing_loop775 as loop
import drawing_mcp771
import drawing_review775
import views775


class DrawingLoop(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((Path(__file__).resolve().parents[1]/"examples/angled775.json").read_text("utf8"))
        self.doc["angled"]["holes"][0]["top"][0] = 27
        self.session = drawing_mcp771.Session()
        digest = hashlib.sha256(b"png").hexdigest()
        self.session.image = (b"png", "png", digest)
        self.doc["image_sha256"] = digest
        self.binding = dict(plan_digest="e"*64, image_sha256=digest)
        self.before = dict(drawing_binding=self.binding, artifact_sha256="a"*64, plan_digest="b"*64, verified=False,
                           contours={"verified":True}, recipe_verified=True)

    def run_loop(self, approval=None):
        return loop.rebuild("test","1"*32,json.dumps(self.doc),self.session,{},approval)

    def test_legacy_prt_cannot_approve_rebuild(self):
        with patch.object(loop, "inspect_drawing", return_value=dict(submission_bound=False)):
            with self.assertRaisesRegex(ValueError, "recipe-only"):
                loop.audit("root", "1"*32, self.doc, b"png", {})

    def test_refuse_unbound_source_before_nx(self):
        with patch.object(loop.bg, "status", return_value={}), patch.object(loop, "inspect_drawing") as inspect:
            with self.assertRaisesRegex(ValueError, "recipe-only"):
                loop.audit("root", "1"*32, self.doc, b"png", {}, source=True)
            inspect.assert_not_called()

    def test_review_only_and_conflict(self):
        with patch.object(loop,"audit",return_value=self.before), patch.object(loop.bg,"register") as launch:
            self.before["contours"]["verified"] = False
            self.assertNotIn("approval_digest", self.run_loop())
            self.before["contours"]["verified"] = True
            self.doc["reference_views"]["right"]["axes_mm"][0][2] += 1
            self.assertNotIn("approval_digest", self.run_loop())
            launch.assert_not_called()

    def test_single_claim_and_reinspect(self):
        with tempfile.TemporaryDirectory() as base, patch.object(loop,"audit",return_value=self.before) as audit, \
             patch.object(loop.bg,"runner",return_value="runner"), patch.object(loop.bg,"runner_binding",return_value="pin"), \
             patch.object(loop.bg,"status",return_value=dict(state="completed",drawing_binding=self.binding,artifact_integrity="matched",artifact_sha256="a"*64)), \
             patch.object(loop.bg,"folder",return_value=Path(base)/"job"), patch.object(loop.bg,"register") as register:
            def make(server,root,expected_runner,before_launch):
                def submit(**args):
                    before_launch("new","digest")
                    return dict(task_id="new",state="queued")
                return submit
            register.side_effect = make
            token = self.run_loop()["approval_digest"]
            with self.assertRaises(ValueError):
                self.run_loop("bad")
            register.assert_not_called()
            with patch.object(loop.bg, "status", return_value=dict(state="completed", artifact_integrity="matched",
                                                                  artifact_sha256="a"*64)):
                with self.assertRaisesRegex(ValueError, "original changed"):
                    self.run_loop(token)
            audit.side_effect = [self.before,dict(verified=True),self.before]
            self.assertTrue(self.run_loop(token)["verified"])
            with self.assertRaises(FileExistsError):
                self.run_loop(token)

    def test_blind_projection(self):
        e = dict(bounds_mm=[0,0,0,20,20,10],body_count=1,vertices_mm=[],
                 holes=[dict(point=[5,5,0],direction=[.6,0,.8],diameter=4,start_z=4.8,end_z=10)])
        axis = views775._project(e,{})["front"]["axes_mm"][0]
        self.assertAlmostEqual(axis[1],6)
        self.assertAlmostEqual(axis[0],9.5)

    def test_inclined_corner(self):
        d = json.loads((Path(__file__).resolve().parents[1]/"examples/mixed775.json").read_text("utf8"))
        d["reference_views"] = self.doc["reference_views"]
        import angled775
        c = angled775.candidate(drawing_review775.split(d)[0])
        with patch.object(views775,"compare",side_effect=lambda ref, data:data):
            data = drawing_review775.projected_check(d,c)
        self.assertIn([80,32,0], data["vertices_mm"])
        self.assertTrue(any(0 < p[2] < 12 for p in data["vertices_mm"]))
