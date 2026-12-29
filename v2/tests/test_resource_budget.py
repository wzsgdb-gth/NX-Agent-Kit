import hashlib
import json
import re
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import resource_index as ri


class ResourceBudget(TestCase):
    def setUp(self):
        self.lib = ri.Library(Path(self.enterContext(TemporaryDirectory())))
        self.enterContext(
            patch.object(
                self.lib,
                "topics",
                return_value={"fit": ("fit", "Demo/skills/fit/SKILL.md")},
            )
        )

    def test_outline_stops_at_tenth_heading(self):
        text = ("# " + "偏差" * 100000 + "\n") + ("## 尺寸\n" * 40000)
        expected = [
            {"offset": m.start(), "heading": m.group()[:90]}
            for m in islice(re.finditer(r"^#{1,4} .+", text, re.MULTILINE), 10)
        ]
        count = 0
        original = re.finditer

        def track(*args):
            nonlocal count
            for match in original(*args):
                count += 1
                yield match

        with (
            patch.object(
                self.lib,
                "snapshot",
                return_value=(text, {"sha256": {}, "upstream": "demo"}),
            ),
            patch.object(ri.re, "finditer", side_effect=track),
        ):
            result = self.lib.read("skill:fit")
        self.assertEqual(count, 10)
        self.assertEqual(result["outline"], expected)
        self.assertEqual(result["characters"], len(text))
        self.assertEqual(result["revision"], hashlib.sha256(text.encode()).hexdigest())

    def test_references_stop_at_limit(self):
        def files():
            yield "skills/other/references/unrelated.md"
            for i in range(32):
                yield f"skills/fit/references/{i}.md"
            self.fail("scanned references beyond requested limit")

        with patch.object(
            self.lib,
            "snapshot",
            return_value=("# Fit", {"sha256": files(), "upstream": "demo"}),
        ):
            result = self.lib.read("skill:fit")
        self.assertEqual(
            result["references"], [f"references/{i}.md" for i in range(32)]
        )

    def test_lazy_line_endings_and_integrity(self):
        class Literal(bytes):
            def replace(self, *args):
                raise AssertionError("unnecessary normalization")

        raw = Literal(b"# Title\r\ntext")
        manifest = json.dumps(
            [
                {
                    "upstream": "https://github.com/Demo/repo",
                    "sha256": {"skills/fit/SKILL.md": hashlib.sha256(raw).hexdigest()},
                }
            ]
        )
        with patch.object(
            self.lib, "meta", side_effect=[manifest, raw, manifest, raw + b"edited"]
        ):
            result = self.lib.read("skill:fit")
            self.assertEqual(result["revision"], hashlib.sha256(raw).hexdigest())
            with self.assertRaises(ValueError):
                self.lib.read("skill:fit", offset=0)
