"""One-shot model command. Synthetic engine outcomes, never start NX."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

import model


class Model(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.raw = (model.HERE.parent / "tools/preview2/flange.json").read_bytes()
        self.calls = []
        self.audit = self.enterContext(patch.object(model.dispatch_receipt, "verify", return_value={"status":"verified"}))
        self.fake = self.enterContext(patch.object(model.dispatch, "dispatch", side_effect=self.handle))
        self.failure = False

    def handle(self, raw, intent, root, *, output=None, profile=None, approval=None):
        fingerprint = model.digest(model.encode([intent, str(root), str(output), profile]))
        row = dict(fingerprint=fingerprint, retry_allowed=False, intent=intent,
                   request_ids=["flange-80"], engine="foreground" if intent=="preview" else "background")
        if approval is None:
            return dict(row, status="prepared")
        self.assertEqual(fingerprint, approval)
        self.assertTrue(any(self.home.glob(".nxak-v2/dispatch/*/claim.json")))
        self.calls.append(intent)
        if self.failure:
            raise OSError()
        return dict(row, status="rolled_back" if intent=="preview" else "verified")

    def invoke(self, approval=None, intent="create", raw=None):
        return model.submit(self.raw if raw is None else raw, intent, self.home,
                            output=None if intent=="preview" else self.home / "out", approval=approval)

    def test_offline(self):
        for intent in ("preview", "create"):
            report = model.offline(self.raw, intent)
            self.assertAlmostEqual(report["expected_mm3"][0], 41186.28, places=3)
            self.assertFalse(report["execution_authorized"])
        self.fake.assert_not_called()

    def test_no_approval(self):
        p = self.invoke()
        self.assertNotIn("fingerprint", p["plan"])
        self.assertFalse(model.location(p["approval"]).exists())
        self.assertEqual(self.calls, [])

    def test_different_bytes_or_engine(self):
        key = self.invoke()["approval"]
        for args in (dict(intent="preview"), dict(raw=self.raw+b" ")):
            self.assertEqual(self.invoke(key, **args)["error"], "approval_mismatch")
        self.assertEqual(self.calls, [])

    def test_one_shot(self):
        key = self.invoke()["approval"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            states = list(pool.map(lambda _: self.invoke(key)["status"], range(2)))
        self.assertCountEqual(states, ["verified", "already_claimed"])
        self.assertEqual(self.calls, ["create"])
        self.assertEqual(model.status(key)["outcome"]["status"], "verified")
        self.audit.assert_called_once()
        self.fake.reset_mock()
        self.assertEqual(self.invoke(key)["status"], "already_claimed")
        self.fake.assert_not_called()

    def test_preview(self):
        key = self.invoke(intent="preview")["approval"]
        self.assertEqual(self.invoke(key, "preview")["status"], "rolled_back")
        self.assertTrue(model.status(key)["historical_only"])
        self.audit.assert_not_called()

    def test_ambiguous_job(self):
        key = self.invoke()["approval"]
        self.failure = True
        self.assertEqual(self.invoke(key)["status"], "uncertain")
        self.assertEqual(model.status(key)["status"], "uncertain")
        self.assertEqual(self.invoke(key)["status"], "already_claimed")
        self.assertEqual(self.calls, ["create"])

    def test_failed_audit(self):
        key = self.invoke()["approval"]
        self.audit.side_effect = ValueError()
        self.assertEqual(self.invoke(key)["status"], "uncertain")
        self.assertEqual(self.invoke(key)["status"], "already_claimed")

    def test_modified_outcome(self):
        key = self.invoke()["approval"]
        self.invoke(key)
        file = model.location(key) / "outcome.json"
        obj = json.loads(file.read_bytes())
        obj["record"]["status"] = "rolled_back"
        file.write_bytes(model.encode(obj))
        self.assertEqual(model.status(key)["status"], "uncertain")

    def test_no_record(self):
        self.assertEqual(model.status("a"*64)["status"], "no_local_record")
        with self.assertRaises(ValueError):
            model.status("../wrong")
