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
                  chain_count=0, hole_count=1, stage_count=2)
    return dict(fields, **kwargs)


def completed(**kwargs):
    fields = base(state="completed", stages=2, stage="切孔", completed_operations=4,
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
