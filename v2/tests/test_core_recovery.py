from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch

import core_recovery as recovery


class Recovery(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.profile = "res" + "a" * 24
        self.key = "b" * 32
        self.folder = self.home / ".nxak-v2" / ("p9-" + self.profile)
        self.folder.mkdir(parents=True)
        self.job = recovery.background.folder(self.key)
        self.job.mkdir(parents=True)

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as f:
            code = recovery.main(args)
        report = json.loads(f.getvalue())
        self.assertEqual(set(report), {"schema", "source", "state", "action",
                                      "manual_review", "retry_allowed"})
        self.assertNotIn(self.profile, f.getvalue())
        self.assertNotIn(self.key, f.getvalue())
        self.assertFalse(report["retry_allowed"])
        return code, report

    def p9(self, state, manual=True):
        result = recovery.p9(self.profile, 0)
        self.assertEqual(result["state"], state)
        self.assertIs(result["manual_review"], manual)
        self.assertFalse(result["retry_allowed"])

    def publish(self):
        (self.folder / "0.reserved").write_text(self.key)
        (self.folder / (self.key + ".index")).write_text("0")

    def receipt(self, **outcome):
        (self.folder / "0.claimed").touch()
        record = dict(id=self.key, seq=0, outcome=outcome)
        (self.folder / "0.json").write_text(json.dumps(record))

    def test_cli_never_echoes_invalid_arguments(self):
        for args in [
            ("job", "../secret"), ("p9", "other", "0"),
            ("p9", self.profile, "00"), ("p9", self.profile, "256"),
            ("p9", self.profile, "0", "--request-id", "secret"),
            ("job", self.key, "--extra", "secret"), (),
        ]:
            code, report = self.cli(*args)
            self.assertEqual((code, report["state"]), (2, "invalid_input"))
        for bad in [True, -1, "1", 256]:
            with self.assertRaises(ValueError):
                recovery.p9(self.profile, bad)

    def test_not_published_and_missing(self):
        self.p9("no_publication_seen")
        (self.folder / (self.key + ".index")).write_text("0")
        self.assertEqual(recovery.p9(self.profile, 0, self.key)["state"], "no_publication_seen")
        (self.folder / "0.claimed").touch()
        self.p9("inconsistent")
        self.assertEqual(recovery.p9("res" + "c" * 24, 0)["state"], "missing_session")

    def test_legacy_and_pending(self):
        self.publish()
        self.p9("reservation_only")
        ready = self.folder / "0.ready"
        ready.touch()
        self.p9("published")
        ready.rename(self.folder / "0.claimed")
        self.p9("claimed")
        (self.folder / "0.tmp").write_text('{"state":"completed"}')
        self.p9("claimed")
        (self.folder / (self.key + ".stop")).touch()
        self.p9("stop_requested")
        self.receipt(state="rolled_back_stopped", bodies=0, steps=[])
        self.p9("rolled_back_stopped")

    def test_competing_request_and_changed_part(self):
        self.publish()
        (self.folder / (self.key + ".payload")).touch()
        self.p9("published")
        self.receipt(state="completed", bodies=1, steps=[{}])
        code, r = self.cli("p9", self.profile, "0", "--request-id", "c"*32)
        self.assertEqual((code, r["state"]), (1, "different_request"))
        self.assertEqual(self.cli("p9", self.profile, "0", "--request-id", self.key)[0], 0)
        self.receipt(state="rollback_uncertain", locked=True, manual_review=True)
        result = recovery.p9(self.profile, 0)
        self.assertEqual(result["action"], "stop_and_check_original_part")
        self.p9("rollback_uncertain")
        self.receipt(state="changed")
        self.p9("changed")

    def test_receipt_never_leaks_payload_or_mutates_files(self):
        self.publish()
        self.receipt(state="rolled_back_preview", steps=[dict(data="sensitive")], bodies=0)
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        self.p9("rolled_back_preview", False)
        self.assertNotIn("sensitive", str(self.cli("p9", self.profile, "0")))
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})
        self.receipt(state="undone", steps=[], bodies=0)
        self.p9("undone", False)
        self.receipt(state="rolled_back_failed_PrivateException")
        self.p9("rolled_back_failed")
        self.assertNotIn("PrivateException", str(self.cli("p9", self.profile, "0")))

    def test_invalid_receipt_or_index(self):
        self.publish()
        self.receipt(state="completed", bodies=0, steps=[])
        self.p9("unverified")
        for data in ("{}", '{"id":"a","id":"b"}', "X"*33000,
                     json.dumps(dict(id=self.key, seq=False, outcome=dict(state="expired")))):
            (self.folder / "0.json").write_text(data)
            self.p9("unverified")
        (self.folder / (self.key + ".index")).write_text("2")
        self.p9("inconsistent")

    def test_job_states(self):
        self.assertEqual(recovery.job(self.key)["state"], "missing_status")
        for state in ("running", "queued", "failed", "interrupted"):
            recovery.background.write(self.job, state)
            self.assertEqual(recovery.job(self.key)["state"], state)
        for t, state in [(time.time() - 700, "unknown"), (float("nan"), "unverified")]:
            (self.job / "status.json").write_text(json.dumps(dict(state="running", time=t)))
            self.assertEqual(recovery.job(self.key)["state"], state)

    def test_job_completed_requires_artifact_and_receipt(self):
        data = dict(l=40, w=30, h=20)
        part = self.job / "block.prt"
        part.write_bytes(b"test")
        recovery.background.write(self.job, "completed", dimensions_mm=data)
        self.assertEqual(recovery.job(self.key)["state"], "legacy_unverified")
        digest = recovery.background.artifact(self.job, "block.prt")
        recovery.background.write(self.job, "completed", dimensions_mm=data, artifact_sha256=digest)
        self.assertEqual(recovery.job(self.key)["state"], "unverified")
        (self.job / "saved.json").write_text(json.dumps(dict(request=data)))
        self.assertEqual(self.cli("job", self.key)[0], 0)
        part.write_bytes(b"changed")
        self.assertEqual(recovery.job(self.key)["state"], "unverified")
