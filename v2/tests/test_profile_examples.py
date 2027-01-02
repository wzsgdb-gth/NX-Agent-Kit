import asyncio
import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import background_batch as batch
from serve import create

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/profile-parts.json"


class ProfileExamples(TestCase):
    def test_preview_matches_hand_calculations(self):
        with TemporaryDirectory() as tmp:
            before = EXAMPLE.read_bytes()
            with (
                patch.object(Path, "home", return_value=Path(tmp)),
                patch.object(
                    subprocess,
                    "Popen",
                    side_effect=AssertionError("preview launched a process"),
                ),
            ):
                data = batch.preview(EXAMPLE)
            self.assertFalse(list(Path(tmp).iterdir()))
            self.assertEqual(EXAMPLE.read_bytes(), before)
        expected = [
            (100 * 60 - 4 * math.pi * 4**2) * 20,
            ((80 + 40) * 40 / 2 - math.pi * 5**2) * 15,
            math.pi * (20**2 - 10**2) * 30,
            math.pi * 30**2 * 12 / 4,
        ]
        for item, volume in zip(data["items"], expected, strict=True):
            self.assertAlmostEqual(volume, item["expected_mm3"], places=6)

    def test_preview_cli_is_portable(self):
        with TemporaryDirectory() as tmp:
            result = subprocess.run(
                [
                    sys.executable,
                    str(EXAMPLE.parents[1] / "background_batch.py"),
                    str(EXAMPLE),
                ],
                capture_output=True,
                check=True,
                cwd=tmp,
                timeout=30,
            )
            self.assertEqual(json.loads(result.stdout), batch.preview(EXAMPLE))

    def test_sample_shapes_reachable_in_mcp(self):
        tools = asyncio.run(create("background", None, None).list_tools())
        schema = next(t.inputSchema for t in tools if t.name == "nx_background_submit")
        choices = schema["properties"]["shape"]["enum"]
        self.assertCountEqual(choices, [
            "box", "sphere", "cylinder", "cone", "shaft", "tube", "vpulley",
            "keyed_pulley", "flange", "plate", "array_plate", "extrude", "revolve", "arc_extrude", "compound", "parametric", "native_hub", "native_shaft",
            "native_sketch", "native_bearing", "native_pattern", "native_nodes", "native_edit",
            "surface_patch", "face_offset", "heal_hole", "surface_thicken", "surface_trim", "surface_sew",
        ])
        for request in batch.read_input(EXAMPLE):
            self.assertIn(request["shape"], choices)

    def test_compound_design_volumes(self):
        path = EXAMPLE.with_name("compound-parts.json")
        pi = math.pi
        expected = [(736 - 0.5 - (4 - pi)) * 30, 57600 - 557 * pi,
                    9750 * pi, 13110 * pi, 30080, 11700 * pi]
        for row, target in zip(batch.preview(path)["items"], expected, strict=True):
            self.assertEqual(row["request"]["shape"], "compound")
            self.assertAlmostEqual(row["expected_mm3"], target)
