import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import acceptance


class Acceptance(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "模拟 NX"
        managed = self.root / "NXBIN/Managed"
        managed.mkdir(parents=True)
        (managed.parent / "ugraf.exe").touch()
        (managed / "NXOpen.xml").write_text(
            '<doc><member name="M:NXOpen.Demo.CreateBlockFeatureBuilder"/></doc>',
            encoding="utf8",
        )

    def test_real_stdio_ephemeral_index(self):
        data = asyncio.run(
            acceptance.assess(self.root, "CreateBlockFeatureBuilder", False)
        )
        self.assertEqual(data["api"]["status"], "review")
        self.assertEqual(data["api"]["symbols"], 1)
        self.assertNotIn(str(self.root), json.dumps(data, ensure_ascii=False))
        self.assertNotIn("runtime", data)
        self.assertFalse(list(self.root.rglob("*.sqlite")))

    def test_independent_runtime(self):
        with patch.object(
            acceptance,
            "run_service",
            side_effect=[TimeoutError(), {"status": "no_work_part"}],
        ) as service:
            result = asyncio.run(acceptance.assess(self.root, "demo", True))
        self.assertEqual(result["api"]["status"], "timeout")
        self.assertEqual(result["runtime"]["status"], "no_work_part")
        self.assertEqual(
            [call.args[1] for call in service.await_args_list], ["api", "runtime"]
        )

    def test_missing_install(self):
        with self.assertRaises(ValueError):
            asyncio.run(acceptance.assess(self.root.parent, "demo", True))
