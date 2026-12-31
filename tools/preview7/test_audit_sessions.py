"""Offline historical evidence fixtures. Never access a real installation."""
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_sessions as audit


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf8")


class History(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp).resolve()
        self.install = "d"*16
        self.lab = self.root / "H-new"
        self.lease = self.root / "Expiry-new"
        cases = {}
        for key, ids, checks, measured in (
            ("G", ["EV-DLL", "EV-RESIDENT", "EV-EXPIRY"],
             "compiled denied_no_endpoint ui_responsive repeated_counts_match revoked_rejected expired_after_15min",
             dict(successful_queries=2)),
            ("H", ["EV-BATCHLAB", "EV-LEASE"],
             "read_only_no_writes changed_part_rejected expired_rejected reuse_rejected other_pid_rejected receipt_matches revoked_no_write stop_verified counts_match",
             dict(verified_steps=2, added_after_revoke=0)),
        ):
            cases[key] = dict(status="passed", evidence_ids=ids, measurements=measured,
                              checks=dict.fromkeys(checks.split(), True))
        write(self.root / "validation.json", dict(schema="nx1872-v1", cases=cases,
              operator_confirmed_live=True, environment=dict(source="windows_nx1872_live",
              commit="a"*40, nx_build="1872.0.0.1500")))
        write(self.root / "denied.json", dict(installation_id=self.install, candidates=[], partial=False))
        (self.root / "NxakReadOnly.dll").write_bytes(b"MZ"+bytes(58)+(64).to_bytes(4, "little")+b"PE\0\0BSJB")
        (self.root / "boundary.log").write_text("880 available True 87\n905 unavailable FileNotFoundError")
        for filename, event in (
            ("resident-release.log", "nx_release {'release_requested': True, 'model_modified': False}"),
            ("expiry.log", "elapsed 892"),
        ):
            rows = ["nx_status " + repr(dict(connected=True, work_part=True, work_part_tag="secret", session_pid=87))]
            rows += ["nx_part_info " + repr(dict(audit.EMPTY, body_count=1, feature_count=11))]*2
            rows += [event, "rejected FileNotFoundError", "remaining []"]
            (self.root / filename).write_text("\n".join(rows))

        events = ["/old/location/H-new", "read tools ['nx_status', 'nx_part_info']"]
        host = []
        self.tasks = {}
        for i, (case, receipt) in enumerate(audit.STATES.items()):
            folder = self.lease if case == "case" else self.lab
            approvals = folder / ".nxak-v2/approvals"
            approvals.mkdir(parents=True, exist_ok=True)
            receipts = approvals.parent / "receipts"
            receipts.mkdir(exist_ok=True)
            task = f"{i+1:032x}"
            self.tasks[case] = task
            ops = [dict(op="sphere", params=dict(center=[0, 0, 0], d=20))]
            if case == "case":
                ops = []
            for x in ([0] if case == "case" else range(30, 140 if case == "stop" else 40, 10)):
                ops.append(dict(op="box", params=dict(l=3, w=4, h=5, origin=[x, 0, 0])))
            write(folder / (case + ".json"), dict(ops=ops))
            review = dict(params=dict(part=str(i+1), ops=ops), session_pid=80, installation_id=self.install)
            raw = json.dumps(dict(review=review, session_pid=80))
            grant = hashlib.sha256(raw.encode()).hexdigest()
            write(approvals / (task+".staged"), dict(task_id=task, raw=raw, grant=grant))
            for suffix in (".claimed", ".executed"):
                (approvals / (grant+suffix)).touch()
            write(receipts / (task+".json"), receipt)
            if case == "case":
                continue
            events.append(case+" reuse denied")
            if case == "revoke":
                events.append(repr(dict(task_id=task, requested=case)))
                (approvals / (grant+".revoked")).touch()
            events.append(repr(audit.EMPTY))
            if case == "stop":
                events.append("stop "+repr(dict(task_id=task, requested=case)))
                (approvals / (task+".stop")).touch()
            events.append(case+" "+repr(receipt))
            n = 2 if case == "normal" else 0
            host.append(json.dumps([case, receipt, n, n, 90 if case == "foreign" else 80]))
        bodies = [dict(id="sphere", bounds_mm=[-10]*3+[10]*3, area_mm2=400*math.pi,
                       volume_mm3=4000*math.pi/3, face_count=1, edge_count=0),
                  dict(id="box", bounds_mm=[30,0,0,33,4,5], area_mm2=94,
                       volume_mm3=60, face_count=6, edge_count=12)]
        host.insert(1, json.dumps([dict(bodies=bodies)]))
        (self.lab / "second.log").write_text(host.pop())
        (self.lab / "first.log").write_text("\n".join(host))
        (self.lab / "started").write_text("1")
        (self.lab / "stopped").touch()
        (self.root / "batchlab2.log").write_text("\n".join(events+["finished"]))
        (self.root / "lease.log").write_text("\n".join(["/old/Expiry-new", "staged 1234",
            repr(audit.EMPTY), "elapsed 902", repr(audit.STATES["case"])]))
        (self.lease / "verified").write_text("expired before review, 0 bodies")

    def test_relocated_and_redacted(self):
        report = audit.audit(self.root)
        self.assertFalse(report["current_release_verified"])
        self.assertFalse(report["nx_started"])
        self.assertEqual(report["H"]["reuse_denied"], 5)
        for private in ("secret", self.install, self.tasks["stop"], self.lab.name, self.root.name):
            self.assertNotIn(private, json.dumps(report))

    def tamper(self, path, original, replacement):
        text = path.read_text()
        self.assertIn(original, text)
        path.write_text(text.replace(original, replacement))
        with self.assertRaises(ValueError):
            audit.audit(self.root)
        path.write_text(text)

    def test_grant_boundary_and_identity(self):
        for a, b in (("905", "899"), ("880", "900"), ("87", "99"), ("905", "inf")):
            self.tamper(self.root / "boundary.log", a, b)
        self.tamper(self.root / "denied.json", "false", "true")
        self.tamper(self.root / "resident-release.log", "False", "True")
        self.tamper(self.root / "expiry.log", "11", "10")

    def test_reuse_and_real_stop(self):
        self.tamper(self.root / "batchlab2.log", "stop reuse denied", "normal reuse denied")
        self.tamper(self.lab / "started", "1", "0")
        self.tamper(self.lab / "first.log", "60,", "100,")
        self.tamper(self.lab / "second.log", "90]", "80]")
        self.tamper(self.lab / "stop.json", "130", "140")

    def test_missing_receipt_and_changed_stamp(self):
        task = self.tasks["normal"]
        self.tamper(self.lab / ".nxak-v2/approvals" / (task+".staged"), self.install, "e"*16)
        (self.lab / ".nxak-v2/receipts" / (task+".json")).unlink()
        with self.assertRaises(ValueError):
            audit.audit(self.root)

    def test_lease_and_old_summary(self):
        self.tamper(self.root / "lease.log", "elapsed 902", "elapsed 899")
        self.tamper(self.lease / "verified", "0 bodies", "1 body")
        self.tamper(self.root / "validation.json", "passed", "blocked")


if __name__ == "__main__":
    unittest.main()
