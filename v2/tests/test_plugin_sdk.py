import contextlib
import io
import json
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import adapt
import plugin_sdk as sdk
import task_journal


class PluginSDK(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "NX1872"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        self.file = self.home / "轴.json"
        self.data = sdk.example()

    def test_volume(self):
        report = sdk.preview(self.data)
        self.assertAlmostEqual(report["total_mm3"], 1720 * math.pi)
        self.assertEqual(report["job"]["kind"], "batch")
        self.assertFalse(report["model_modified"])
        self.assertFalse(task_journal.ticket().exists())
        self.assertEqual(self.data, sdk.example())
        self.data["max_total_mm3"] = 5000
        with self.assertRaises(ValueError):
            sdk.preview(self.data)

    def test_multiple(self):
        self.data["ops"].append(
            {
                "op": "box",
                "params": {"origin": [50, 0, 0], "l": "$tip_l", "w": 20, "h": 5},
            }
        )
        r = sdk.preview(self.data, {"tip_l": 30})
        self.assertEqual(r["expected_volumes_mm3"][1], 3000)
        self.assertAlmostEqual(r["total_mm3"], 2080 * math.pi + 3000)
        self.data["ops"] *= 7
        with self.assertRaises(ValueError):
            sdk.preview(self.data)

    def test_strict_input(self):
        for value in (True, None, "20", "__import__('os')", math.inf, math.nan, 13, 61):
            with self.subTest(value=value), self.assertRaises(ValueError):
                sdk.preview(self.data, {"main_d": value})
        for patch_data in (
            {"schema": True},
            {"version": "unversioned"},
            {"extra": "x"},
            {"name": "../path"},
            {"max_total_mm3": True},
            {"ops": []},
        ):
            with self.subTest(patch_data=patch_data), self.assertRaises(ValueError):
                sdk.preview({**self.data, **patch_data})
        with self.assertRaises(ValueError):
            sdk.preview(self.data, {"bad": 2})
        self.data["parameters"]["main_d"]["min"] = 10
        with self.assertRaises(ValueError):
            sdk.preview(self.data, {"main_d": 12})

    def test_operation_whitelist(self):
        for kind in ("script", "delete_note", "batch", "hole", "export", "$tip_l"):
            self.data["ops"][0]["op"] = kind
            with self.assertRaises(ValueError):
                sdk.preview(self.data)
        self.data = sdk.example()
        for val in ("$UNKNOWN", "$tip_l * 2", "import os", True):
            self.data["ops"][0]["params"]["origin"][1] = val
            with self.assertRaises(ValueError):
                sdk.preview(self.data)

    def test_explicit_stage(self):
        preview = sdk.preview(self.data, {"tip_l": 10})
        signature = preview["preview_id"]
        with self.assertRaises(ValueError):
            sdk.stage(self.data, self.root, signature)
        with self.assertRaises(ValueError):
            sdk.stage(self.data, self.home, signature, {"tip_l": 10})
        self.assertFalse(task_journal.ticket().exists())
        receipt = sdk.stage(self.data, self.root, signature, {"tip_l": 10})
        self.assertEqual(receipt["state"], "pending_manual_review")
        ticket = json.loads(task_journal.ticket().read_text())
        self.assertEqual(ticket["installation_id"], adapt.identifier(self.root))
        self.assertEqual(ticket["job"], preview["job"])
        with self.assertRaises(FileExistsError):
            sdk.stage(self.data, self.root, signature, {"tip_l": 10})
        self.assertIsNone(task_journal.bound_installation.get())
        self.assertEqual(json.loads(task_journal.ticket().read_text()), ticket)

    def test_duplicate_and_invalid_file(self):
        for data in ('{"schema":1,"schema":1}', " " * 32769):
            self.file.write_text(data)
            with self.assertRaises(ValueError):
                sdk.read_template(self.file)
        with self.assertRaises(FileExistsError):
            sdk.export_template(self.data, self.file)

    def cli(self, *args):
        buf = io.StringIO()
        with (
            patch.object(sys, "argv", ["plugin_sdk.py", *map(str, args)]),
            contextlib.redirect_stdout(buf),
        ):
            sdk.main()
        return json.loads(buf.getvalue())

    def test_cli_roundtrip(self):
        self.cli("init", self.file)
        saved = self.home / "out.json"
        self.cli("export", self.file, saved)
        self.assertEqual(self.data, sdk.read_template(saved))
        overrides = '{"main_d":35}'
        report = self.cli("preview", saved, "--values", overrides)
        result = self.cli(
            "stage",
            saved,
            "--values",
            overrides,
            "--root",
            self.root,
            "--preview-id",
            report["preview_id"],
        )
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertNotIn(str(self.home), saved.read_text())
