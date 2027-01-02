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

    def attest(self, **override):
        put(self.public, "attempts", dict(seal=self.pins["seal"], cases=self.rows))
        self.pins.update(b.run("lock", self.public, seal=self.pins["seal"]))
        evidence = dict(**self.pins, custody_sha256=digest("chain"), audit_sha256=digest("audit"),
                        references_verified=True)
        evidence.update(override)
        custody = put(self.private, "reference_witness", evidence)
        obs = dict(lock=self.pins["lock"], basis="independent_real_ug_mcp",
                   all_attempts_observed=True, custody_sha256=custody, audit_sha256=digest("audit"))
        self.pins["witness"] = put(self.public, "witness", obs)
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
