# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Synthetic offline commitment tests. No actual samples, witness or NX work."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import blind776 as b
import blind_reference776 as ref


def digest(text):
    return b._digest(text.encode("ascii"))


def put(path, name, obj):
    raw = json.dumps(obj).encode("ascii")
    (path / (name + ".json")).write_bytes(raw)
    return b._digest(raw)


class ReferenceTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.public = Path(root.name).resolve() / "public"
        self.private = self.public.with_name("custodian")
        self.public.mkdir()
        self.private.mkdir()
        self.key = dict(salt=digest("answer"), cases={})
        self.refs = dict(salt=digest("ref"), cases={})
        self.items = {}
        self.rows = {}
        for case, group in b.CASES.items():
            checks = sorted(b.REQUIRED | {"holes", "surface_deviation", "original_preserved"})
            self.key["cases"][case] = dict(volume_mm3=[10, 11], dimensions={"d001_mm": [2, 3]},
                                           checks=checks)
            item = dict(drawing_sha256=digest("drawing"+case), family_sha256=digest("family"+case))
            self.items[case] = dict(group=group, **item)
            entry = dict(**item, image_sha256=digest("image"+case), step_sha256=digest("step"+case),
                         uncertainty_sha256=digest("unknown"+case), unresolved=0,
                         frame_sha256=digest("frame"+case), volume_method_sha256=digest("method"+case),
                         dimensions={"d001_mm": digest("dim"+case)},
                         checks={k: digest(k+case) for k in checks})
            if group == "edit":
                entry.update(original_sha256=digest("original"+case))
            self.refs["cases"][case] = entry
            row = dict(mode="initial", task_id=digest("task"+case)[:32], engine="NXOpen",
                       build="1872.1500", receipt_sha256=digest("receipt"+case), elapsed_ms=1,
                       state="failed", reason="verification")
            self.rows[case] = dict(drawing_sha256=item["drawing_sha256"], attempts=[row])
        pin = b._digest(json.dumps(self.key).encode("ascii"))
        put(self.public, "inventory", dict(answers_sha256=pin, cases=self.items))
        self.pins = b.run("seal", self.public)
        self.refs.update(self.pins)

    def commit(self):
        put(self.private, "references", self.refs)
        self.pins.update(ref.run("seal", self.public, self.private, **self.pins))

    def observe(self):
        events = []
        for case, record in self.rows.items():
            for i, row in enumerate(record["attempts"], 1):
                task = row["task_id"]
                receipt = dict(task_id=task, state=row["state"])
                if row["state"] == "completed":
                    data = ("synthetic bytes " + task).encode("ascii")
                    (self.private / ("model-" + task + ".prt")).write_bytes(data)
                    receipt.update(artifact_sha256=b._digest(data), artifact_integrity="matched")
                    core = dict(task_id=task, case=case, drawing_sha256=record["drawing_sha256"],
                                build=row["build"], artifact_sha256=b._digest(data))
                    reopen = put(self.private, "reopen-" + task,
                                 dict(core, reopened=True, volume_mm3=row["volume_mm3"]))
                    inspect = put(self.private, "inspection-" + task,
                                  dict(core, reopen_sha256=reopen, dimensions=row["dimensions"],
                                       checks=row["checks"]))
                    row.update(artifact_sha256=b._digest(data), reopen_sha256=reopen,
                               inspection_sha256=inspect, artifact_integrity="matched", reopened=True)
                row["receipt_sha256"] = put(self.private, "receipt-" + task, receipt)
                event = dict(sequence=len(events)+1, case=case, attempt=i,
                             drawing_sha256=record["drawing_sha256"])
                event.update((k, v) for k, v in row.items() if k not in
                             ("checks", "dimensions", "volume_mm3", "reopened", "artifact_integrity"))
                events.append(event)
        self.audit = dict(protocol="nxak.observation776/1", events=events,
                          seal=self.pins["seal"], reference=self.pins["reference"])
        self.audit_pin = put(self.private, "audit", self.audit)

    def attest(self, **override):
        if not hasattr(self, "audit_pin"):
            self.observe()
        put(self.public, "attempts", dict(seal=self.pins["seal"], cases=self.rows))
        self.pins.update(b.run("lock", self.public, seal=self.pins["seal"]))
        evidence = dict(**self.pins, custody_sha256=digest("chain"), audit_sha256=self.audit_pin,
                        references_verified=True)
        evidence.update(override)
        custody = put(self.private, "reference_witness", evidence)
        obs = dict(lock=self.pins["lock"], basis="independent_real_ug_mcp",
                   all_attempts_observed=True, custody_sha256=custody, audit_sha256=self.audit_pin)
        self.pins["witness"] = put(self.public, "witness", obs)
        self.pins["audit"] = self.audit_pin
        put(self.public, "answers", self.key)

    def score(self):
        return ref.run("score", self.public, self.private, **self.pins)

    def test_roundtrip_and_no_early_answer_reads(self):
        with patch.object(b, "_read", wraps=b._read) as reader:
            self.commit()
            self.assertNotIn("answers", [call.args[1] for call in reader.call_args_list])
        self.attest()
        result = self.score()
        self.assertEqual(result["reference"], self.pins["reference"])
        self.assertEqual(result["blind"]["final"], 0)
        self.assertFalse(result["release_authorized"])
        self.assertNotIn("step_sha256", json.dumps(result))

    def test_reject_missing_duplicate_or_unresolved(self):
        for case, key, value in (
                ("basic01", "unresolved", 1), ("complex02", "unresolved", False),
                ("cnc01", "image_sha256", digest("imagebasic01")),
                ("edit01", "original_sha256", None), ("surface01", "frame_sha256", "abcd"),
                ("basic01", "step_sha256", digest("stepedit01")),
                ("complex02", "family_sha256", digest("different")),
                ("basic01", "uncertainty_sha256", None), ("surface02", "dimensions", {})):
            entry = self.refs["cases"][case]
            original = entry[key]
            entry[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.commit()
            entry[key] = original

    def test_late_or_nested_seal(self):
        with self.assertRaisesRegex(ValueError, "separate_custody"):
            ref.run("seal", self.public, self.public.parent, **self.pins)
        put(self.public, "attempts", {})
        with self.assertRaisesRegex(ValueError, "pretest"):
            self.commit()

    def test_witness_rejection_before_answers(self):
        self.commit()
        self.attest(reference=digest("other"))
        with patch.object(b, "_read", wraps=b._read) as reader:
            with self.assertRaisesRegex(ValueError, "witness_mismatch"):
                self.score()
            self.assertNotIn("answers", [call.args[1] for call in reader.call_args_list])

    def test_key_and_private_rubric_must_match(self):
        del self.refs["cases"]["basic01"]["checks"]["holes"]
        self.commit()
        self.attest()
        with self.assertRaisesRegex(ValueError, "rubric_mismatch"):
            self.score()

    def test_tamper_rejected(self):
        self.commit()
        self.attest()
        for name in self.pins:
            pin = self.pins[name]
            self.pins[name] = digest("other")
            with self.subTest(pin=name), self.assertRaises(ValueError):
                self.score()
            self.pins[name] = pin
        self.refs["cases"]["cnc01"]["dimensions"]["d001_mm"] = digest("altered")
        put(self.private, "references", self.refs)
        with self.assertRaisesRegex(ValueError, "anchor_mismatch"):
            self.score()

    def observe_retry(self):
        self.commit()
        row = dict(mode="automatic", task_id=digest("retry")[:32], engine="NXOpen",
                   build="1872.1500", elapsed_ms=7, state="completed",
                   volume_mm3=10.5, dimensions={"d001_mm": 2.5},
                   checks={k: True for k in self.key["cases"]["basic01"]["checks"]})
        self.rows["basic01"]["attempts"].append(row)
        self.observe()
        return row

    def refused_before_answers(self):
        with patch.object(b, "_read", wraps=b._read) as read:
            with self.assertRaises((ValueError, OSError)):
                self.score()
            self.assertNotIn("answers", [call.args[1] for call in read.call_args_list])

    def test_evidence_bytes_and_recovery(self):
        row = self.observe_retry()
        self.attest()
        result = self.score()
        self.assertEqual(result["attempts_cross_checked"], 53)
        self.assertEqual(result["blind"]["first"], 0)
        self.assertEqual(result["blind"]["recovered"], 1)
        self.assertFalse(result["provenance_verified_by_tool"])
        self.assertFalse(result["release_authorized"])
        first = self.rows["basic01"]["attempts"][0]
        files = ["audit.json", "receipt-"+first["task_id"]+".json",
                 "model-"+row["task_id"]+".prt"] + [
                     k+"-"+row["task_id"]+".json" for k in ("receipt", "reopen", "inspection")]
        for name in files:
            with self.subTest(file=name):
                path = self.private / name
                original = path.read_bytes()
                path.unlink()
                self.refused_before_answers()
                path.write_bytes(original+b" ")
                self.refused_before_answers()
                path.write_bytes(original)

    def test_omitted_first_failure_with_new_public_lock(self):
        row = self.observe_retry()
        row["mode"] = "initial"
        self.rows["basic01"]["attempts"] = [row]
        self.attest()
        self.refused_before_answers()

    def test_falsified_dimensions_despite_valid_digest(self):
        row = self.observe_retry()
        row["dimensions"]["d001_mm"] = 2.6
        self.attest()
        self.refused_before_answers()

    def test_falsified_reopen_volume(self):
        row = self.observe_retry()
        row["volume_mm3"] = 10.7
        self.attest()
        self.refused_before_answers()

    def test_failed_attempt_reason_changed(self):
        self.observe_retry()
        self.rows["basic01"]["attempts"][0]["reason"] = "planning"
        self.attest()
        self.refused_before_answers()

    def test_order_must_be_consistent_even_if_resealed(self):
        self.observe_retry()
        events = self.audit["events"]
        events[0], events[1] = events[1], events[0]
        events[0]["sequence"], events[1]["sequence"] = 1, 2
        self.audit_pin = put(self.private, "audit", self.audit)
        self.attest()
        self.refused_before_answers()

    def test_existing_audit_prevents_seal(self):
        put(self.private, "audit", {})
        with self.assertRaisesRegex(ValueError, "pretest"):
            self.commit()

    def test_residual_evidence_prevents_seal_and_score(self):
        extra = self.private / ("receipt-" + digest("omitted")[:32] + ".json")
        extra.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "unregistered_evidence"):
            self.commit()
        extra.unlink()
        self.commit()
        self.attest()
        task = self.rows["basic01"]["attempts"][0]["task_id"]
        for path in (extra, self.private / ("MODEL-" + task + ".prt"),
                     self.private / ("reopen-" + task + ".json"),
                     self.private / ("inspection-" + task + ".json")):
            with self.subTest(name=path.name):
                path.write_bytes(b"orphan")
                self.refused_before_answers()
                self.assertEqual(path.read_bytes(), b"orphan")
                path.unlink()

    def _replace_receipt(self, row, **changes):
        name = "receipt-" + row["task_id"]
        receipt, _ = b._read(self.private, name)
        receipt.update(changes)
        row["receipt_sha256"] = put(self.private, name, receipt)
        for event in self.audit["events"]:
            if event["task_id"] == row["task_id"]:
                event["receipt_sha256"] = row["receipt_sha256"]
        self.audit_pin = put(self.private, "audit", self.audit)

    def test_contradictory_native_receipt_even_if_resealed(self):
        row = self.observe_retry()
        self._replace_receipt(row, reopened=False, volume_mm3=10.5)
        self.attest()
        self.refused_before_answers()

    def test_native_receipt_types_values_and_roundoff(self):
        row = self.observe_retry()
        record = self.rows["basic01"]
        receipt = dict(task_id=row["task_id"], state="completed", build=row["build"],
                       artifact_sha256=row["artifact_sha256"], artifact_integrity="matched",
                       volume_mm3=10.500000000001, reopened_mm3=10.5, reopened=True)
        ref.evidence._receipt(receipt, "basic01", record, row)
        for key, value in (("build", "2612.1700"), ("drawing_sha256", digest("different")),
                           ("engine", "other"), ("case", "edit01"), ("reopened", 1),
                           ("volume_mm3", False), ("volume_mm3", float("nan")),
                           ("volume_mm3", 10.6), ("reopened_mm3", True), ("reopened_mm3", 10.4)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                ref.evidence._receipt({**receipt, key: value}, "basic01", record, row)

    def test_native_unresolved_states_cannot_be_retried_or_graded_as_success(self):
        self.commit()
        for case in ("basic01", "basic02"):
            self.rows[case]["attempts"][0].update(state="uncertain", reason="unknown_state")
        self.observe()
        for case, state in (("basic01", "unknown"), ("basic02", "interrupted")):
            record = self.rows[case]
            row = record["attempts"][0]
            self._replace_receipt(row, state=state)
            raw = dict(task_id=row["task_id"], state=state)
            for bad in (dict(row, state="failed", reason="runner"), dict(row, state="completed")):
                with self.assertRaises(ValueError):
                    ref.evidence._receipt(raw, case, record, bad)
            for value in (True, 0):
                with self.assertRaises(ValueError):
                    ref.evidence._receipt(dict(raw, retry_allowed=value), case, record, row)
        self.attest()
        self.assertEqual(self.score()["blind"]["final"], 0)

    def _reused_original(self, case):
        row = self.rows[case]["attempts"][0]
        data = "synthetic bytes " + row["task_id"]
        self.refs["cases"]["edit01"]["original_sha256"] = digest(data)
        row.pop("reason")
        row.update(state="completed", volume_mm3=10.5, dimensions={"d001_mm": 2.5},
                   checks={k: True for k in self.key["cases"][case]["checks"]})
        self.commit()
        self.attest()
        with self.assertRaisesRegex(ValueError, "reused_input_artifact"):
            self.score()

    def test_original_cannot_be_edit_output(self):
        self._reused_original("edit01")

    def test_original_cannot_be_regression_output(self):
        self._reused_original("radial_rib_disk")
