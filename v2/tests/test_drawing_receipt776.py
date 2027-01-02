# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import drawing_live771 as live
import drawing_receipt776 as receipt


TASK = "a"*32
BINDING = "drawing771-" + "1"*64
UNKNOWN = dict(state="unknown", task_id=TASK, retry_allowed=False)


def base(**kwargs):
    fields = dict(task_id=TASK, pid=123, binding=BINDING, stages=0, repairs=[],
                  retry_allowed=False, saved=False, state="running", updated=time.time(),
                  digest="a"*64, image_sha256="", operations=4, volume_checked=False,
                  chain_count=0, hole_count=1, stage_count=2, unchecked_cuts=[3])
    return dict(fields, **kwargs)


def completed(**kwargs):
    fields = base(state="completed", stages=2, stage="切孔", completed_operations=4,
                  hole_readings=[dict(index=2, axis="Z", center=[0,0], diameter=1, surfaces=1, spans=[[0,5]])],
                  measured_holes=1, solid_count=1, volume_mm3=1199,
                  bounds_mm=[-10, -6, 0, 10, 6, 5], feature_count=4)
    return dict(fields, **kwargs)


def repair(**kwargs):
    fields = dict(index=2, phase="boolean", error="NXException", reason="flush_boolean_cut",
                  strategy="extend_through", outcome="recovered")
    return dict(fields, **kwargs)


class Receipt(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / ("drawing771-" + TASK + ".json")

    def read(self, data):
        self.path.write_text(json.dumps(data), encoding="ascii")
        return receipt.read(self.path, TASK, BINDING)

    def test_publication_roundtrip_without_nx(self):
        with patch.object(live, "STATUS", self.root / "drawing771-status.json"):
            self.assertEqual(live.receipt_path(TASK), self.path)
            for record in (base(state="awaiting_nx_confirmation"), base(), completed()):
                record.pop("updated")
                live.publish(record)
                result = receipt.read(self.path, TASK, BINDING)
                result.pop("updated")
                record.pop("binding")
                self.assertEqual(record, result)

    def test_failure_and_idle_states_keep_no_retry(self):
        for state in ("cancelled", "expired", "plan_changed", "awaiting_nx_confirmation", "running"):
            self.assertEqual(self.read(base(state=state))["state"], state)
        for state in ("rolled_back", "rollback_uncertain", "failed"):
            data = base(state=state, error="RuntimeError", step_index=None)
            self.assertEqual(self.read(data)["state"], state)
            self.assertEqual(self.read(dict(data, step_index=True)), UNKNOWN)
            self.assertEqual(self.read(dict(data, error="private error text")), UNKNOWN)
        self.assertEqual(self.read(base(state="cancelled", stages=1, stage="x")), UNKNOWN)

    def test_incomplete_or_inconsistent_completion(self):
        for key in completed():
            data = completed()
            del data[key]
            with self.subTest(missing=key):
                self.assertEqual(self.read(data), UNKNOWN)
        for key, value in dict(binding="drawing771-"+"2"*64, task_id="f"*32, digest="?",
                               image_sha256="x", operations=201, stages=1, stage_count=3,
                               chain_count=True, hole_count=4, measured_holes=True, volume_checked=1,
                               retry_allowed=0, saved=True, pid=False, feature_count=0,
                               completed_operations=2, stage="x\n", solid_count=2,
                               extra="untrusted", updated=time.time()+60).items():
            with self.subTest(key=key):
                self.assertEqual(self.read(completed(**{key:value})), UNKNOWN)
        for volume in (0, -1, 1205, float("inf"), float("nan"), "100", True):
            self.assertEqual(self.read(completed(volume_mm3=volume)), UNKNOWN)
        for bounds in ([], [0]*6, [0,0,0,20,12,False], [0,0,0,-1,-2,3], [0,0,0,5,6,1e309]):
            self.assertEqual(self.read(completed(bounds_mm=bounds)), UNKNOWN)

    def test_expired_progress_is_not_failure_or_completion(self):
        for state in ("running", "awaiting_nx_confirmation"):
            self.assertEqual(self.read(base(state=state, updated=time.time()-301)), UNKNOWN)
        self.assertEqual(self.read(completed(updated=time.time()-600))["state"], "completed")

    def test_declared_and_ungrouped_cuts_are_distinct(self):
        for indices in ([2], [3,3], [1], [5], [True], [4,3]):
            self.assertEqual(self.read(completed(unchecked_cuts=indices)), UNKNOWN)
        row = completed()["hole_readings"][0]
        for invalid in (dict(diameter=0), dict(axis="other"), dict(center=[1]), dict(index=True),
                        dict(surfaces=0), dict(spans=[[1,7]]), dict(spans=[[2,1]]),
                        dict(spans=[[0,2],[1,4]],surfaces=2),dict(center=[0,70]),dict(diameter=100),
                        dict(diameter=float("nan")), dict(unknown="text")):
            self.assertEqual(self.read(completed(hole_readings=[dict(row, **invalid)])), UNKNOWN)
        self.assertEqual(self.read(completed(hole_readings=[])), UNKNOWN)
        many = [dict(row, index=i, center=[i/30.0, i/70.0]) for i in range(2,201)]
        data = completed(operations=200, completed_operations=200, hole_readings=many,
                         measured_holes=199, hole_count=199, unchecked_cuts=[])
        self.assertEqual(len(self.read(data)["hole_readings"]), 199)
        many[-1]["index"] = 2
        self.assertEqual(self.read(data), UNKNOWN)

    def test_repair_consistency(self):
        self.assertEqual(self.read(completed(repairs=[repair()]))["state"], "completed")
        for event in (repair(index=True), repair(phase="verify"), repair(strategy="none"),
                      repair(error="Exception"), repair(outcome="rollback_uncertain"),
                      repair(unexpected=True)):
            self.assertEqual(self.read(completed(repairs=[event])), UNKNOWN)
        self.assertEqual(self.read(completed(repairs=[repair(),repair()])), UNKNOWN)
        failed = repair(outcome="retry_failed", retry_error="NXException", retry_phase="boolean")
        self.assertEqual(self.read(completed(repairs=[failed])), UNKNOWN)
        data = base(state="rolled_back", repairs=[failed], error="RuntimeError", step_index=2)
        self.assertEqual(self.read(data)["state"], "rolled_back")

    def test_reject_wrong_file_duplicate_keys_and_links(self):
        self.assertEqual(receipt.read(self.path, TASK, BINDING), UNKNOWN)
        for raw in (b"\xff", b" "*16385, b"["*2000, b'{"pid":2,'+json.dumps(completed()).encode()[1:]):
            self.path.write_bytes(raw)
            self.assertEqual(receipt.read(self.path, TASK, BINDING), UNKNOWN)
        other = self.root / "other.json"
        other.write_text(json.dumps(completed()), encoding="ascii")
        self.assertEqual(receipt.read(other, TASK, BINDING), UNKNOWN)
        self.path.unlink()
        os.link(other, self.path)
        self.assertEqual(receipt.read(self.path, TASK, BINDING), UNKNOWN)


class VerifyReview(unittest.TestCase):
    def setUp(self):
        import plan771
        self.doc = plan771.parse((Path(__file__).resolve().parents[1] /
                                 "examples/checked-fork771.json").read_text("utf8"))
        self.feet = [("Z", 0, 10, x, y, 4) for x, y in self.doc["hole_groups"][1]["centers"]]
        self.ears = [("X", -32, -22, 0, 45, 7), ("X", 22, 32, 0, 45, 7)]
        self.data = self.fixture(self.ears + self.feet)

    def fixture(self, faces):
        import plan771
        steps, summary = plan771.compile_plan(self.doc)
        with patch.object(plan771, "_bore_faces", return_value=faces):
            rows = plan771.read_holes(None, None, self.doc, steps)
        fields = {k: summary[k] for k in ("digest", "image_sha256", "volume_checked", "chain_count",
                                         "operations", "hole_count", "unchecked_cuts")}
        count = len(summary["stages"])
        result = completed(**fields, stages=count, stage_count=count, stage=summary["stages"][-1],
                           hole_readings=rows, measured_holes=len(rows), completed_operations=len(steps),
                           volume_mm3=107289.38009881547, bounds_mm=[-55,-35,0,55,35,63])
        return receipt._checked(result, TASK, BINDING)

    def test_cannot_recover_a_through_cut_on_initial_stock(self):
        event = dict(index=1, phase="boolean", error="NXException", strategy="extend_through",
                     reason="flush_boolean_cut", outcome="recovered")
        with self.assertRaises(ValueError):
            receipt.verify_review(dict(self.data, repairs=[event]), self.doc, 123)

    def test_matches_without_mutating_inputs(self):
        before = json.dumps([self.doc, self.data])
        self.assertIs(receipt.verify_review(self.data, self.doc, 123), True)
        self.assertEqual(json.dumps([self.doc, self.data]), before)

    def test_wrong_review_fields_and_missing_target_proof(self):
        for key, value in dict(digest="c"*64, image_sha256="f"*64, pid=22, chain_count=63,
                               stage="another", stage_count=40, volume_checked=not self.data["volume_checked"],
                               bounds_mm=[-55,-35,0,55,35,62], operations=200, unchecked_cuts=[2]).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                receipt.verify_review(dict(self.data, **{key:value}), self.doc, 123)
        for pid in (True, None, 123.0, 0):
            with self.assertRaises(ValueError):
                receipt.verify_review(self.data, self.doc, pid)
        self.doc["target"]["volume_mm3"] = self.data["volume_mm3"]
        valid = self.fixture(self.ears + self.feet)
        self.assertTrue(receipt.verify_review(valid, self.doc, 123))
        with self.assertRaises(ValueError):
            receipt.verify_review(dict(valid, volume_mm3=1), self.doc, 123)

    def test_same_digest_and_counts_cannot_hide_missing_or_reassigned_walls(self):
        ear, *feet = self.data["hole_readings"]
        for change in (dict(spans=[[-32,-22]], surfaces=1), dict(spans=[[-32,32]], surfaces=1),
                       dict(spans=[[-32,-22],[22,31]]), dict(center=[0,44]), dict(diameter=13)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                data = dict(self.data, hole_readings=[dict(ear, **change)] + feet)
                receipt.verify_review(data, self.doc, 123)
        feet[1] = dict(feet[0], index=feet[1]["index"])
        with self.assertRaises(ValueError):
            receipt.verify_review(dict(self.data, hole_readings=[ear]+feet), self.doc, 123)
        with self.assertRaises(ValueError):
            receipt.verify_review(dict(self.data, hole_count=0, measured_holes=0, hole_readings=[]),
                                  self.doc, 123)

    def test_partial_declarations_still_check_every_declared_span(self):
        self.doc["hole_groups"].pop()
        partial = self.fixture(self.ears + self.feet)
        self.assertTrue(partial["unchecked_cuts"])
        self.assertTrue(receipt.verify_review(partial, self.doc, 123))
        partial["hole_readings"][0].update(surfaces=1, spans=[[22,32]])
        with self.assertRaises(ValueError):
            receipt.verify_review(partial, self.doc, 123)
        self.doc.pop("hole_groups")
        self.assertTrue(receipt.verify_review(self.fixture([]), self.doc, 123))

    def test_nonterminal_and_failed_states_are_bound_to_original_review(self):
        data = self.data.copy()
        for key in ("completed_operations", "measured_holes", "hole_readings", "solid_count",
                    "volume_mm3", "bounds_mm", "feature_count", "stage"):
            del data[key]
        for state in ("running", "awaiting_nx_confirmation", "cancelled", "expired", "plan_changed",
                      "failed", "rolled_back", "rollback_uncertain"):
            status = dict(data, state=state, stages=0)
            if state in ("failed", "rolled_back", "rollback_uncertain"):
                status.update(step_index=2, error="NXException")
            self.assertTrue(receipt.verify_review(status, self.doc, 123))
            with self.assertRaises(ValueError):
                receipt.verify_review(dict(status, digest="9"*64), self.doc, 123)
        with self.assertRaises(ValueError):
            receipt.verify_review(UNKNOWN, self.doc, 123)
