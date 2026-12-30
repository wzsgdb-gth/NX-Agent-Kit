"""Match real dispatch preparation on synthetic NX files, without any NX process."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import background_binding as binding
import model


class BackgroundBinding(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.base))
        self.root = self.base / "模拟 NX"
        folder = self.root / "NXBIN"
        folder.mkdir(parents=True)
        for name in ("ugraf.exe", "run_journal.exe", "python37.dll"):
            (folder / name).write_bytes(b"synthetic only")
        for name in ("subprocess.run", "subprocess.Popen", "socket.create_connection"):
            self.enterContext(patch(name, side_effect=AssertionError("offline only")))
        inventory = model.dispatch.compat_inventory
        self.enterContext(patch.object(inventory, "_discover", return_value=[
            dict(root=str(self.root), product_version="1872.1500", runner_present=True,
                 executable=str(folder / "ugraf.exe"))]))
        self.row, = inventory.scan([self.root])
        self.output = self.base / "历史输出"
        self.raw = (model.dispatch.HERE / "shaft.json").read_bytes()

    def test_equivalent_to_preparation(self):
        for name in ("flange.json", "shaft.json", "flanges.json", "mixed.json"):
            with self.subTest(name=name):
                raw = (model.dispatch.HERE / name).read_bytes()
                output = self.base / ("历史 " + name)
                prepared = model.dispatch.dispatch(raw, "create", self.root, output=output)
                self.assertEqual(prepared["status"], "prepared")
                original = model.binding(raw, prepared)
                approval = model.submit(raw, "create", self.root, output=output)["approval"]
                output.mkdir()
                marker = output / "untouched"
                marker.write_bytes(b"test")
                with patch.object(model.dispatch, "dispatch", side_effect=AssertionError("no replay")):
                    claim = binding.reconstruct(raw, self.row, output)
                self.assertEqual(claim, original)
                self.assertEqual(model.digest(model.encode(claim)), approval)
                self.assertEqual(list(output.iterdir()), [marker])
                self.assertEqual(marker.read_bytes(), b"test")
        self.assertFalse((self.base / ".nxak-v2").exists())

    def test_request_bytes_output_and_grouping_bound(self):
        self.output.mkdir()
        other = self.base / "other"
        other.mkdir()
        single = binding.reconstruct(self.raw, self.row, self.output)
        grouped = json.dumps(dict(protocol="nxak.batch/1", items=[json.loads(self.raw)])).encode()
        for raw, folder in [(self.raw+b" ", self.output), (grouped, self.output), (self.raw, other)]:
            new = binding.reconstruct(raw, self.row, folder)
            self.assertEqual(new["request_ids"], single["request_ids"])
            self.assertNotEqual(new["target"], single["target"])

    def test_changed_installation(self):
        self.output.mkdir()
        for change in (dict(fingerprint="0"*64), dict(fingerprint="bad"), dict(runner_present=1)):
            with self.assertRaises(ValueError):
                binding.reconstruct(self.raw, dict(self.row, **change), self.output)
        (self.root / "NXBIN/python37.dll").write_bytes(b"updated")
        with self.assertRaises(ValueError):
            binding.reconstruct(self.raw, self.row, self.output)

    def test_invalid_output_or_request(self):
        for output in [Path("relative"), self.output, self.root / "NXBIN/ugraf.exe"]:
            with self.assertRaises(ValueError):
                binding.reconstruct(self.raw, self.row, output)
        self.output.mkdir()
        for raw in [b"{}", b"", self.raw.decode(), b'{"protocol":"nxak.model/1"}']:
            with self.assertRaises(ValueError):
                binding.reconstruct(raw, self.row, self.output)
