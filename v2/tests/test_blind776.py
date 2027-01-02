# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline bookkeeping fixtures only. No real sample, answer or NX run."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import blind776 as b


def digest(token):
    return b._digest(str(token).encode("ascii"))


def record(case):
    return dict(engine="NXOpen", task_id=digest("task"+case)[:32], mode="initial",
                build="1872.1500", elapsed_ms=12, state="failed", reason="geometry",
                receipt_sha256=digest("receipt"+case))


class Bookkeeping(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()
        self.inventory = dict(answers_sha256=digest("placeholder"), cases={
            case: dict(group=group, drawing_sha256=digest("drawing"+case),
                       family_sha256=digest("family"+case)) for case, group in b.CASES.items()})

    def put(self, name, obj):
        raw = json.dumps(obj).encode("ascii")
        (self.path / (name+".json")).write_bytes(raw)
        return b._digest(raw)

    def seal(self):
        self.put("inventory", self.inventory)
        pin = b.run("seal", self.path)["seal"]
        self.rows = {case: dict(drawing_sha256=item["drawing_sha256"], attempts=[record(case)])
                     for case, item in self.inventory["cases"].items()}
        self.ledger = dict(seal=pin, cases=self.rows)
        return pin

    def lock(self, pin):
        self.put("attempts", self.ledger)
        return b.run("lock", self.path, seal=pin)["lock"]

    def test_counts_and_thresholds(self):
        self.assertEqual(len(b.CASES), 52)
        for group, expected in zip(b.TARGETS, [10, 14, 8, 7, 4]):
            n, target = b.TARGETS[group]
            for k in (expected-1, expected):
                rows = {i:[dict(passed=i<k, elapsed_ms=1, state="completed",
                                reasons=[] if i<k else ["dimensions"], dimensions_hit=0, dimensions_total=1)]
                        for i in range(n)}
                self.assertEqual(b._summary(rows, target)["threshold_met"], k == expected)

    def test_duplicate_family_even_with_distinct_images(self):
        items = self.inventory["cases"]
        for key in ("drawing_sha256", "family_sha256"):
            other = items[b.REGRESSIONS[0]]
            old = other[key]
            other[key] = items["complex01"][key]
            with self.assertRaisesRegex(ValueError, "duplicate_sample"):
                self.seal()
            other[key] = old

    def test_category_tamper(self):
        self.inventory["cases"]["edit01"]["group"] = "basic"
        with self.assertRaisesRegex(ValueError, "wrong_group"):
            self.seal()

    def test_early_key_refused(self):
        seal = self.seal()
        self.put("answers", {})
        with self.assertRaisesRegex(ValueError, "answer_custody"):
            self.lock(seal)

    def test_seal_and_lock_no_overwrite(self):
        seal = self.seal()
        with self.assertRaises(FileExistsError):
            b.run("seal", self.path)
        self.lock(seal)
        with self.assertRaises(FileExistsError):
            b.run("lock", self.path, seal=seal)

    def test_no_key_access_until_evidence_and_pins_verified(self):
        seal = self.seal()
        lock = self.lock(seal)
        fake = self.put("witness", dict(lock=lock, basis="simulated", all_attempts_observed=True,
                                        custody_sha256=digest("a"), audit_sha256=digest("b")))
        with patch.object(b, "_read", wraps=b._read) as reads:
            for pins in ((seal, lock, fake), (seal, None, fake), (seal, lock, None),
                         (digest("forged"), lock, fake), (seal, digest("forged"), fake)):
                with self.assertRaises(ValueError):
                    b.run("score", self.path, seal=pins[0], lock=pins[1], witness=pins[2])
            self.assertNotIn("answers", [call.args[1] for call in reads.call_args_list])

    def test_post_lock_rewrite_and_missing_cases(self):
        seal = self.seal()
        lock = self.lock(seal)
        self.rows["cnc10"]["attempts"][0]["elapsed_ms"] += 1
        self.put("attempts", self.ledger)
        with self.assertRaisesRegex(ValueError, "anchor_mismatch"):
            b.run("score", self.path, seal=seal, lock=lock, witness=digest("w"))
        del self.rows["basic02"]
        with self.assertRaisesRegex(ValueError, "field_mismatch"):
            self.lock(seal)

    def test_simulation_missing_proof_and_replay_rejected(self):
        seal = self.seal()
        rows = self.rows["basic01"]["attempts"]
        for change in (dict(engine="simulator"), dict(state="completed"), dict(elapsed_ms=True),
                       dict(receipt_sha256=digest("receiptbasic02")), dict(build="12.0.2.9"),
                       dict(mode="automatic"), dict(reason="private data"), dict(model_path="x")):
            rows[0] = dict(record("basic01"), **change)
            with self.assertRaises(ValueError):
                self.lock(seal)

    def test_unsafe_resubmission(self):
        seal = self.seal()
        rows = self.rows["edit01"]["attempts"]
        rows.append(dict(record("retry"), mode="automatic"))
        for status, reason in (("uncertain", "unknown_state"), ("failed", "timeout"), ("blocked", "license")):
            rows[0].update(state=status, reason=reason)
            with self.assertRaisesRegex(ValueError, "unsafe_retry"):
                self.lock(seal)

    def test_counter_math_only(self):
        key = dict(volume_mm3=[11, 13], dimensions={"d001_mm":[2,3], "d002_deg":[44,46]},
                   checks=sorted(b.REQUIRED))
        row = dict(state="completed", elapsed_ms=6, dimensions={"d001_mm":2},
                   volume_mm3=12, checks=dict.fromkeys(b.REQUIRED, True))
        result = b._grade("basic", key, dict(attempts=[row]))
        self.assertFalse(result[0]["passed"])
        self.assertEqual(result[0]["dimensions_hit"], 1)
        row["dimensions"]["d002_deg"] = 45
        corrected = b._grade("basic", key, dict(attempts=[record("x"), row]))
        stats = b._summary({"x": corrected})
        self.assertEqual((stats["first"], stats["final"], stats["recovered"]), (0,1,1))
        self.assertEqual((stats["first_ms"], stats["elapsed_ms"]), (12,18))
        self.assertEqual((stats["first_dimension_rate"], stats["final_dimension_rate"]), (0,1))
        with self.assertRaisesRegex(ValueError, "attempt_after_pass"):
            b._grade("basic", key, dict(attempts=[row, row]))
        for group in ("edit", "surface"):
            with self.assertRaises(ValueError):
                b._grade(group, key, dict(attempts=[row]))

    def test_every_attempt_counted_including_recovered_failures_and_time(self):
        # Pure accounting only. Do not create witness evidence or read a key.
        spec = dict(volume_mm3=[1, 2], dimensions={"d001_mm":[0, 1]},
                    checks=sorted(b.REQUIRED | {"surface_deviation", "original_preserved"}))
        key = dict(cases=dict.fromkeys(b.CASES, spec))
        ok = dict(state="completed", elapsed_ms=3, volume_mm3=1,
                  dimensions={"d001_mm":0.5}, checks=dict.fromkeys(spec["checks"], True))
        cases = {case: dict(attempts=[ok]) for case in b.CASES}
        cases["basic01"]["attempts"] = [
            dict(record("first"), elapsed_ms=5),
            dict(ok, elapsed_ms=7, volume_mm3=3, dimensions={}), ok]
        cases["complex01"]["attempts"] = [
            dict(record("retry"), elapsed_ms=11),
            dict(record("last"), elapsed_ms=13, reason="timeout")]
        cases["surface01"]["attempts"] = [
            dict(record("stop"), elapsed_ms=17, state="uncertain", reason="unknown_state")]
        cases[b.REGRESSIONS[0]]["attempts"] = [dict(record("regression"), elapsed_ms=200)]
        result = b._report(cases, key, None, None, None)
        blind = result["blind"]
        self.assertEqual((blind["first_rate"], blind["final_rate"]), (47/50, 48/50))
        self.assertEqual((blind["first_dimension_rate"], blind["final_dimension_rate"]), (47/50, 48/50))
        self.assertEqual((blind["retried_cases"], blind["recovered"]), (2, 1))
        self.assertEqual([r["attempts"] for r in blind["by_round"]], [50, 2, 1])
        self.assertEqual([r["failures"] for r in blind["by_round"]], [3, 2, 0])
        self.assertEqual(blind["all_attempts"]["failure_states"],
                         {"failed": 3, "uncertain": 1, "completed": 1})
        self.assertEqual(blind["automatic_attempts"]["reasons"],
                         {"dimensions":1, "volume":1, "timeout":1})
        self.assertEqual(blind["final_attempts"]["reasons"], {"timeout":1, "unknown_state":1})
        self.assertEqual(blind["first_ms"], 47*3+5+11+17)
        self.assertEqual(blind["automatic_attempts"]["elapsed_ms"], 7+3+13)
        self.assertEqual(blind["elapsed_ms"], blind["first_ms"]+23)
        self.assertEqual(blind["all_attempts"]["failed_ms"], 5+7+11+13+17)
        self.assertEqual([r["cumulative_ms"] for r in result["cases"]["basic01"]], [5, 12, 15])
        self.assertTrue(result["all_blind_thresholds_met"])
        self.assertFalse(result["regressions_passed"])
        self.assertFalse(result["release_authorized"])
        cases["complex02"]["attempts"] = [record("complex02")]
        repeated = b._report(cases, key, None, None, None)
        self.assertEqual(repeated["blind"]["final_rate"], 47/50)
        self.assertFalse(repeated["all_blind_thresholds_met"])

    def test_empty_inputs_and_placeholders(self):
        for fake in (digest(""), "0"*64, "f"*64, "XYZ", None):
            with self.assertRaises(ValueError):
                b._pin(fake)
        with self.assertRaises(ValueError):
            b._attempt(dict(record("case"), task_id="0"*32), 0, set())
        (self.path / "inventory.json").write_bytes(b'{"x":0,"x":1}')
        with self.assertRaisesRegex(ValueError, "duplicate_key"):
            b.run("seal", self.path)

    def test_regressions_cannot_raise_blind_score(self):
        # Accounting-only fixture. No drawings, NX receipts, witness or public grade.
        cases = {case: dict(attempts=[record(case)]) for case in b.CASES}
        spec = dict(volume_mm3=[1, 2], dimensions={"d001_mm":[0, 1]},
                    checks=sorted(b.REQUIRED | {"surface_deviation", "original_preserved"}))
        key = dict(cases=dict.fromkeys(b.CASES, spec))
        for case in b.REGRESSIONS:
            cases[case] = dict(attempts=[dict(state="completed", elapsed_ms=3, volume_mm3=1,
                dimensions={"d001_mm":0.5}, checks=dict.fromkeys(spec["checks"], True))])
        result = b._report(cases, key, None, None, None)
        self.assertEqual(result["blind"]["total"], 50)
        self.assertEqual(result["blind"]["final"], 0)
        self.assertEqual(result["blind"]["elapsed_ms"], 50*12)
        self.assertEqual(len(result["cases"]), 50)
        self.assertEqual(set(result["regressions"]), set(b.REGRESSIONS))
        self.assertTrue(all(row[0]["passed"] for row in result["regressions"].values()))
        self.assertFalse(result["release_authorized"])
        self.assertFalse(result["provenance_verified_by_tool"])
