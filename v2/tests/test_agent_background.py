"""Offline preparation with synthetic NX installations and no process launches."""
import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_background as agent


class Background(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no launches")))
        self.root = home / "NX"
        self.output = home / "new"
        self.source = home / "plan.json"
        self.source.write_bytes((agent.model.dispatch.HERE / "mixed.json").read_bytes())
        bin_dir = self.root / "NXBIN"
        bin_dir.mkdir(parents=True)
        (bin_dir / "ugraf.exe").write_bytes(b"NX")
        (bin_dir / "run_journal.exe").write_bytes(b"runner")
        self.enterContext(patch.object(agent.model.dispatch.compat_inventory, "_discover",
                                       return_value=[dict(root=str(self.root), product_version="1872",
                                                          executable=str(bin_dir / "ugraf.exe"),
                                                          runner_present=True)]))

    def test_review_only(self):
        route, _ = agent.adapt_local.resolve("background", [])
        raw = self.source.read_bytes()
        expected = agent.model.submit(raw, "create", self.root, output=self.output)
        with patch.object(agent.model, "submit", wraps=agent.model.submit) as submit:
            report = agent.prepare([], self.source, self.output,
                                   fingerprint=route["installation"]["fingerprint"])
        for call in submit.call_args_list:
            self.assertNotIn("approval", call.kwargs)
        self.assertEqual(report, dict(route, status="prepared", artifact=expected,
                                      runner=str(self.root / "NXBIN/run_journal.exe"),
                                      source_sha256=hashlib.sha256(raw).hexdigest(),
                                      estimates_mm3=agent.model.offline(raw, "create")["expected_mm3"]))
        self.assertEqual(len(report["estimates_mm3"]), 3)
        self.assertFalse(self.output.exists())
        self.assertFalse(agent.model.location(expected["approval"]).exists())

    def test_ugii_only_and_approval_drift(self):
        primary = self.root / "NXBIN/run_journal.exe"
        alternate = self.root / "UGII/run_journal.exe"
        alternate.parent.mkdir()
        primary.rename(alternate)
        report = agent.prepare([], self.source, self.output)
        self.assertEqual(report["runner"], str(alternate))
        primary.write_bytes(alternate.read_bytes())
        result = agent.model.submit(self.source.read_bytes(), "create", self.root,
                                    output=self.output, approval=report["artifact"]["approval"])
        self.assertEqual(result["error"], "approval_mismatch")
        self.assertFalse(self.output.exists())
        self.assertEqual(agent.prepare([], self.source, self.output)["runner"], str(primary))

    def test_no_fallback_or_reuse(self):
        with self.assertRaises(ValueError):
            agent.prepare([], self.source, self.output, fingerprint="b" * 64)
        self.output.mkdir()
        with self.assertRaises(ValueError):
            agent.prepare([], self.source, self.output)

    def test_reject_bad_source_before_scan(self):
        with patch.object(agent.adapt_local, "resolve") as scan:
            for raw in (b"", b"{}", b" " * 16385):
                self.source.write_bytes(raw)
                with self.assertRaises(ValueError):
                    agent.prepare([], self.source, self.output)
            scan.assert_not_called()

    def test_changed_source_or_target(self):
        run = agent.adapt_local.run
        original = self.source.read_bytes()
        for mode in ("changed", "transient", "target", "binding", "approval"):
            self.source.write_bytes(original)

            def altered(*args, **kwargs):
                if mode == "transient":
                    self.source.write_bytes(original + b" ")
                if mode == "target":
                    kwargs["output"] = self.output.with_name("other")
                result = run(*args, **kwargs)
                if mode == "changed":
                    self.source.write_bytes(original + b" ")
                if mode == "transient":
                    self.source.write_bytes(original)
                if mode == "binding":
                    result["binding"] = "c" * 64
                if mode == "approval":
                    result["artifact"]["approval"] = "d" * 64
                return result

            with self.subTest(mode=mode), patch.object(agent.adapt_local, "run", side_effect=altered):
                with self.assertRaises(ValueError):
                    agent.prepare([], self.source, self.output)


if __name__ == "__main__":
    unittest.main()
