"""Offline artifact and measurement checks. No WorkBuddy installation or NX required."""
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_full_model as model


class FullModel(unittest.TestCase):
    def setUp(self):
        d = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=d))
        self.task = "a" * 32
        self.folder = d / ".nxak-v2/jobs" / self.task
        self.folder.mkdir(parents=True)
        self.digest = hashlib.sha256(b"test artifact").hexdigest()

    def prepare(self, fixture="flange"):
        flange = fixture == "flange"
        params = model.FLANGE if flange else model.BOX
        request = model.request(fixture)["arguments"] if flange else params
        data = dict(state="completed", shape=fixture, dimensions_mm=params,
                    artifact_sha256=self.digest)
        saved = dict(request=request)
        if flange:
            data["volume_mm3"] = saved["volume_mm3"] = 41186.279689
        for name, obj in (("request", request), ("saved", saved), ("status", data)):
            (self.folder / (name + ".json")).write_text(json.dumps(obj))
        (self.folder / ("model.prt" if flange else "block.prt")).write_bytes(b"test artifact")
        return dict(task_id=self.task, scope="reopened_copy", units="mm",
                    bounds_mm=list(model.BOUNDS[fixture]), volume_mm3=model.VOLUME[fixture],
                    faces=8 if flange else 6, edges=12, cylinders=6 if flange else 0,
                    side="top", bore_counts={"through": 5}, rims=[dict(center_mm=list(p), diameter_mm=8) for p in model.RIMS])

    def verify(self, fixture="flange", inspect=False):
        return model.verify(self.task, self.digest, fixture, inspect=inspect)

    def test_only_native_requests(self):
        box = model.request("box")
        self.assertEqual(box["arguments"], dict(length=24., width=16., height=8.))
        self.assertEqual(box["connector"], "nxak2-runtime")
        flange = model.request("flange")
        self.assertEqual(flange["arguments"], dict(shape="flange", params=dict(
            od=80, id=30, h=10, pcd=60, hole_d=8, count=4)))
        self.assertEqual(flange["connector"], "nxak2-background")
        for request in (box, flange):
            self.assertFalse(request["retry_allowed"])
            self.assertEqual(request["tool"], "nx_background_submit")

    def test_no_implicit_reopening_or_client_claim(self):
        for shape in ("box", "flange"):
            report = self.prepare(shape)
            with patch.object(model, "reopen", return_value=report) as probe:
                result = self.verify(shape)
                probe.assert_not_called()
                self.assertFalse(result["reopened_verified"] or result["client_origin_verified"])
                self.assertEqual(result["artifact_integrity"], "matched")
                self.assertTrue(self.verify(shape, True)["reopened_verified"])
                probe.assert_called_once_with(self.task, shape)

    def test_unknown_identity_or_wrong_shape(self):
        self.prepare()
        for task, digest, fixture in (("../" + self.task, self.digest, "flange"),
                                      (self.task, "b" * 64, "flange"),
                                      (self.task, self.digest, "box")):
            with self.assertRaises(ValueError):
                model.verify(task, digest, fixture)

    def test_reject_changed_prt(self):
        self.prepare()
        (self.folder / "model.prt").write_bytes(b"other")
        with self.assertRaises(ValueError):
            self.verify()

    def test_reject_changed_receipts(self):
        for filename, change in (("status", dict(state="failed")),
                                 ("saved", dict(volume_mm3=3072)),
                                 ("request", dict(shape="plate"))):
            self.prepare()
            path = self.folder / (filename + ".json")
            path.write_text(json.dumps(dict(json.loads(path.read_bytes()), **change)))
            with self.assertRaises(ValueError):
                self.verify()

    def test_reject_duplicate_json_keys(self):
        self.prepare("box")
        (self.folder / "request.json").write_text('{"l":12,"l":24,"w":16,"h":8}')
        with self.assertRaises(ValueError):
            self.verify("box")

    def test_reject_bad_reopened_geometry(self):
        for shape in ("box", "flange"):
            for field, value in (("units", "in"), ("volume_mm3", float("nan")),
                                 ("bounds_mm", [0, 0, 0, 2, 3, 4]), ("task_id", "b" * 32)):
                report = self.prepare(shape)
                report[field] = value
                with self.assertRaises(ValueError):
                    model.measured(self.task, shape, report)
        report = self.prepare()
        report["rims"][1]["center_mm"][1] += 1
        with self.assertRaises(ValueError):
            model.measured(self.task, "flange", report)

    def test_reject_flange_without_center_bore(self):
        report = self.prepare()
        report["bore_counts"]["through"] = 4
        with self.assertRaises(ValueError):
            model.measured(self.task, "flange", report)

    def test_reject_changes_during_reopen(self):
        report = self.prepare()

        def mutate(*_):
            (self.folder / "model.prt").write_bytes(b"replacement")
            return report

        with patch.object(model, "reopen", side_effect=mutate), self.assertRaises(ValueError):
            self.verify(inspect=True)


if __name__ == "__main__":
    unittest.main()
