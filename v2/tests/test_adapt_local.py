"""Offline multi-installation routing through the actual inventory and planner."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import adapt_local as adapt
import agent_local


class Adapt(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no launches")))
        self.roots = [self.home / "NX A", self.home / "NX B"]
        for root in self.roots:
            (root / "NXBIN").mkdir(parents=True)
            (root / "NXBIN/ugraf.exe").write_bytes(b"NX")
        (self.roots[1] / "NXBIN/run_journal.exe").write_bytes(b"runner")
        inventory = adapt.model.dispatch.compat_inventory
        self.enterContext(patch.object(inventory, "_discover", side_effect=lambda roots: [
            dict(root=str(root), product_version=str(1872 + i), executable=str(root / "NXBIN/ugraf.exe"),
                 runner_present=i == 1) for i, root in enumerate(self.roots) if not roots or root in roots]))
        self.proc = dict(pid=11, started="101", path=str(self.roots[0] / "NXBIN/ugraf.exe"))
        self.processes = self.enterContext(patch.object(adapt.session_route.target, "_processes",
                                                       return_value=[self.proc]))
        self.store = self.home / "store"
        self.store.mkdir()
        self.ro = self.enterContext(patch.object(adapt.readonly_ready, "identity", return_value="a"*64))
        self.preview = self.enterContext(patch.object(adapt.preview_ready.preview_build, "identity",
                                                     return_value="b"*64))

    def test_background_prepares_only_for_runner(self):
        planned = adapt.run("background", [])
        root = self.roots[1]
        self.assertEqual(planned["installation"]["root"], str(root))
        src = adapt.model.dispatch.HERE / "mixed.json"
        output = self.home / "new"
        result = adapt.run("background", [], binding=planned["binding"], source=src, output=output)
        expected = adapt.model.submit(adapt.model.dispatch.plan.read_source(src), "create", root, output=output)
        self.assertEqual(result["artifact"], expected)
        self.assertFalse(output.exists())
        self.assertFalse(adapt.model.location(expected["approval"]).exists())
        self.processes.assert_not_called()
        self.ro.assert_not_called()
        self.preview.assert_not_called()

    def test_select_and_prepare_foreground(self):
        first = adapt.run("readonly", [])
        self.assertEqual(first["installation"]["root"], str(self.roots[0]))
        self.assertFalse(first["execution_authorized"])
        with patch.object(adapt.readonly_ready, "prepare", return_value=dict(build_key="a"*64)) as prepare:
            result = adapt.run("readonly", [], binding=first["binding"], store=self.store)
            prepare.assert_called_once_with(first["installation"], self.store, "a"*64, pid=11)
            self.assertFalse(result["automatic_load"])
        second = adapt.run("preview", [])
        with patch.object(adapt.preview_ready, "run", return_value=dict(build_key="b"*64)) as compile:
            with self.assertRaises(adapt.Stop):
                adapt.run("preview", [], binding=first["binding"], store=self.store)
            compile.assert_not_called()
            adapt.run("preview", [], binding=second["binding"], store=self.store)
            compile.assert_called_once_with("prepare", self.roots[0], self.store, "b"*64,
                                            executable=self.proc["path"])

    def test_pid_reused_or_inputs_changed(self):
        binding = adapt.run("readonly", [])["binding"]
        with patch.object(adapt.readonly_ready, "prepare") as prepare:
            self.proc["started"] = "102"
            with self.assertRaises(adapt.Stop):
                adapt.run("readonly", [], binding=binding, store=self.store)
            self.proc["started"] = "101"
            self.ro.return_value = "f"*64
            with self.assertRaises(adapt.Stop):
                adapt.run("readonly", [], binding=binding, store=self.store)
            prepare.assert_not_called()

    def test_changed_while_compiling(self):
        binding = adapt.run("preview", [])["binding"]
        def build(*args, executable):
            self.assertEqual(executable, self.proc["path"])
            self.proc["started"] = "222"
            return dict(build_key="b"*64)
        with patch.object(adapt.preview_ready, "run", side_effect=build), self.assertRaises(adapt.Stop):
            adapt.run("preview", [], binding=binding, store=self.store)

    def test_mixed_inputs_and_cross_install_cache(self):
        binding = adapt.run("preview", [])["binding"]
        for opts in (dict(store=self.store), dict(fingerprint="0"*64),
                     dict(binding=binding, store=self.roots[1]), dict(binding=binding, source=self.home)):
            with self.subTest(opts=opts), self.assertRaises(adapt.Stop):
                adapt.run("preview", [], **opts)
        with self.assertRaises(adapt.Stop):
            adapt.run("background", [], pid=11)

    def test_session_listing_and_pinned_route(self):
        other = dict(pid=12, started="123", path=str(self.roots[1] / "NXBIN/ugraf.exe"))
        self.processes.return_value.append(other)
        report = agent_local.sessions([])
        self.assertEqual(report["next_action"], "select_session")
        self.assertFalse(report["execution_authorized"])
        self.assertEqual(self.processes.call_count, 2)
        self.ro.assert_not_called()
        self.preview.assert_not_called()
        self.assertEqual(len(report["sessions"]), 2)
        row = report["sessions"][1]
        key = row["installation"]["fingerprint"]
        self.assertEqual(row["args"], ["--fingerprint", key, "--pid", "12", "--started", "123"])
        for channel in ("preview", "readonly"):
            self.assertEqual(adapt.run(channel, [], fingerprint=key)["process"], row["process"])
            with self.assertRaises(adapt.Stop):
                adapt.run(channel, [], pid=11, fingerprint=key)
        subset = agent_local.sessions(self.roots[1:])
        self.assertEqual(subset["unmatched_processes"], 1)
        self.assertEqual(subset["sessions"][0]["args"], row["args"] + ["--root", str(self.roots[1])])

    def test_session_inventory_rejects_reuse_or_changed_installation(self):
        self.processes.side_effect = [[self.proc], [dict(self.proc, started="102")]]
        with self.assertRaises(agent_local.Stop):
            agent_local.sessions([])
        self.processes.side_effect = None
        self.processes.return_value = []
        report = agent_local.sessions([])
        self.assertEqual(report["sessions"], [])
        self.assertEqual(len(report["installations"]), 2)
        self.assertEqual(report["next_action"], "check_running_nx_and_roots")
        with patch.object(adapt.model.dispatch.compat_inventory, "scan",
                          side_effect=[report["installations"], report["installations"][:1]]):
            with self.assertRaises(agent_local.Stop):
                agent_local.sessions([])

    def test_running_ugii_wins_even_when_both_launchers_exist(self):
        root = self.roots[0]
        legacy = root / "UGII/ugraf.exe"
        legacy.parent.mkdir()
        legacy.write_bytes(b"legacy")
        for channel in ("readonly", "preview"):
            self.proc["path"] = str(root / "NXBIN/ugraf.exe")
            first = adapt.run(channel, [])
            self.proc["path"] = str(legacy)
            second = adapt.run(channel, [])
            self.assertEqual(second["installation"]["executable"], str(legacy))
            self.assertNotEqual(first["binding"], second["binding"])
            with self.assertRaises(adapt.Stop):
                adapt.run(channel, [], binding=first["binding"], store=self.store)
        info = agent_local.sessions([])
        self.assertNotIn("executable", info["installations"][0])
        self.assertEqual(info["sessions"][0]["installation"]["executable"], str(legacy))

    def test_two_processes_require_exact_pid(self):
        other = dict(pid=12, started="123", path=str(self.roots[1] / "NXBIN/ugraf.exe"))
        self.processes.return_value.append(other)
        with self.assertRaises(adapt.Stop):
            adapt.run("preview", [])
        self.assertEqual(adapt.run("preview", [], pid=12)["installation"]["root"], str(self.roots[1]))
