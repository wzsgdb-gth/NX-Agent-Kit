import contextlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import nx_capability_plan as route


class CapabilityRoute(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.old = self.base / "NX2612"  # Deliberately misleading directory name.
        self.new = self.base / "Other"
        self.roots = [self.old, self.new]
        for root in self.roots:
            folder = root / "NXBIN"
            (folder / "python").mkdir(parents=True)
            for name in ("ugraf.exe", "run_journal.exe", "python312.dll", "python/NXOpen.pyd"):
                (folder / name).touch()
        self.discover = self.enterContext(patch.object(route.adapt, "discover", return_value=self.roots))
        self.builds = {self.old: "1872.1500.0.0", self.new: "2612.1700.0.0"}
        self.overrides = {}

        def version(path):
            root = next(r for r in self.roots if r in path.parents)
            return self.overrides.get(path, self.builds[root])

        self.enterContext(patch.object(route.dc_mcp, "_build", side_effect=version))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline only")))

    def test_refuse_ambiguous(self):
        result = route.plan(["background"])
        self.assertEqual(result["status"], "ambiguous")
        self.assertFalse(result["execution_authorized"])
        self.assertIsNone(result["selected_root"])
        self.assertEqual(result["next_argv"], [])

    def test_exact_build_not_directory(self):
        result = route.plan(["background"], version="2612.1700")
        self.assertEqual(result["selected_root"], str(self.new))
        self.assertEqual(result["next_argv"], [["adapt_local.py", "background", "--root", str(self.new)]])
        self.assertFalse(result["nx_started"])
        partial = route.plan(["background"], version="261")
        self.assertIsNone(partial["selected_root"])
        self.assertCountEqual(partial["alternate_roots"], list(map(str, self.roots)))

    def test_no_cross_installation_fallback(self):
        self.overrides[self.new / "NXBIN/python/NXOpen.pyd"] = self.builds[self.old]
        result = route.plan(["background"], version="2612")
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["alternate_roots"], [str(self.old)])
        self.assertEqual(result["candidates"][1]["missing"]["background"], "nxopen_build_mismatch")
        self.assertEqual(route.plan(["background"])["selected_root"], str(self.old))

    def test_root_is_exclusive(self):
        self.overrides[self.new / "NXBIN/run_journal.exe"] = None
        result = route.plan(["background"], root=self.new)
        self.discover.assert_not_called()
        self.assertEqual(result["alternate_roots"], [])
        self.assertEqual(result["candidates"][0]["missing"]["background"], "runner_build_mismatch")
        self.assertEqual(result["status"], "unavailable")

    def test_multiple_python_runtimes(self):
        (self.old / "NXBIN/python37.dll").touch()
        result = route.plan(["background"], root=self.old)
        self.assertEqual(result["candidates"][0]["missing"]["background"], "check_bundled_python")

    def test_unreadable_build(self):
        self.builds[self.old] = None
        report = route.plan(["background"], version="1872")
        self.assertIsNone(report["selected_root"])
        self.assertIn("installation", report["candidates"][0]["missing"])

    def test_official_and_api_must_coexist(self):
        with patch.object(route.dc_mcp, "describe", side_effect=lambda r: dict(
                available=r == self.new, build=self.builds[r], reason="missing_component")), patch.object(
                route.adapt, "documents", side_effect=lambda root: iter([1] if root == self.old else [])):
            self.assertIsNone(route.plan(["api", "official-mcp"])["selected_root"])
            self.assertEqual(route.plan(["official-mcp"])["selected_root"], str(self.new))

    def test_bridge_checks(self):
        import preview_build
        csc = self.base / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        csc.parent.mkdir(parents=True)
        folder = self.new / "NXBIN/managed"
        folder.mkdir()
        refs = [folder / name for name in ("NXOpen.dll", "NXOpen.Utilities.dll")]
        uf = folder / "NXOpen.UF.dll"
        for path in [*refs, uf]:
            path.touch()
        with patch.dict(os.environ, SystemRoot=str(self.base)), patch.object(
                preview_build.bridge_probe, "managed", return_value=refs):
            before = route.plan(["readonly"], root=self.new)
            self.assertEqual(before["candidates"][0]["missing"]["readonly"], "check_framework64_compiler")
            csc.touch()
            self.overrides[refs[0]] = "2612.0.0.0"
            self.overrides[uf] = self.builds[self.old]
            self.assertEqual(route.plan(["readonly"], root=self.new)["status"], "selected")
            self.assertEqual(route.plan(["preview"], root=self.new)["status"], "unavailable")
            self.overrides[refs[0]] = "1872.0.0.0"
            self.assertEqual(route.plan(["readonly"], root=self.new)["status"], "unavailable")

    def test_unknown_capability_or_selector(self):
        for required, version in [([], None), (["other"], None), (["api"], "2612.*")]:
            with self.assertRaises(ValueError):
                route.plan(required, version=version)
        with self.assertRaises(ValueError):
            route.plan(["background"], version="1872", root=self.new)

    def test_cli_returns_machine_readable_stop(self):
        with patch("sys.argv", ["nx_capability_plan.py", "--require", "background"]), contextlib.redirect_stdout(
                io.StringIO()) as output:
            self.assertEqual(route.main(), 2)
        self.assertEqual(json.loads(output.getvalue())["next_action"], "specify_exact_root")
