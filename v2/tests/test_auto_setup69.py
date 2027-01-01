import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import auto_setup69 as auto


class Setup(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "NX1872"
        folder = self.root / "NXBIN"
        (folder / "python").mkdir(parents=True)
        (folder / "Managed").mkdir()
        for item in ("ugraf.exe", "run_journal.exe", "python312.dll", "python/NXOpen.pyd", "Managed/NXOpen.xml"):
            (folder / item).touch()
        self.roots = [self.root]
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.base)))
        self.enterContext(patch.object(auto.route.adapt, "discover",
                                       side_effect=lambda root=None: [Path(root)] if root else self.roots))
        self.enterContext(patch.object(auto.route.dc_mcp, "_build", return_value="1872.1500.0.0"))
        self.enterContext(patch.object(auto.route, "_bridge", return_value=None))
        self.verify = self.enterContext(patch.object(auto.profiles.doctor, "verify", return_value={
            "ok": True, "services": {k: {"tools": len(v)} for k, v in auto.profiles.COMPACT.items()}}))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no external calls")))

    def test_menu_prompts_on_ambiguity_and_pins_choice(self):
        self.roots.append(self.base / "missing")
        python = self.base / "python.exe"
        python.touch()
        with patch("bootstrap.location", return_value=(self.base, python)), \
                patch("bootstrap.run") as run, patch("builtins.print"), \
                patch("builtins.input", side_effect=["", "1"]):
            self.assertEqual(auto._menu(), 0)
            run.assert_not_called()
            self.assertEqual(auto._menu(), 0)
            self.assertEqual(run.call_args.args[0][-3:], ["--standard", "--root", str(self.root)])

    def test_installer_menu_reports_checked_profile_and_rejects_drift(self):
        with patch("bootstrap.location", return_value=(self.base, Path(auto.sys.executable))), \
                patch("builtins.print") as output:
            self.assertEqual(auto._menu(compact=True), 0)
            output.assert_any_call("Listed MCP tools:", 13)
            path, = [Path(call.args[1]) for call in output.call_args_list if call.args[0] == "Profile:"]
            self.assertTrue(path.is_file())
            path.write_bytes(b"changed")
            output.reset_mock()
            self.assertEqual(auto._menu(compact=True), 2)
            self.assertFalse(any(call.args[0] == "Profile:" for call in output.call_args_list))
            self.assertEqual(path.read_bytes(), b"changed")

    def test_standard_extensions_and_isolated_repair(self):
        verification = {"ok": True, "services": {"draft773": {"tools": 12, "status": "listed"}}}
        with patch("service_probe773.probe", return_value=verification) as probe, \
                patch("bootstrap.location", return_value=(self.base, Path(auto.sys.executable))), \
                patch("builtins.print") as output:
            self.assertEqual(auto._menu(), 0)
            standard = auto.setup(standard=True)
            self.assertEqual(standard["status"], "verified")
            config = probe.await_args.args[0]
            self.assertEqual(set(config["mcpServers"]),
                             set(auto.profiles.COMPACT) | {"nxak2_" + s for s in auto.profiles.EXTENSIONS})
            self.assertFalse(any("--only" in e["args"] for e in config["mcpServers"].values()))
            path = Path(standard["profile"])
            report = json.loads(path.with_name("nxak-capabilities.json").read_text())
            self.assertFalse(report["client_import_verified"])
            self.assertEqual(report["profile_sha256"], auto.hashlib.sha256(path.read_bytes()).hexdigest())
            reduced = auto.setup(standard=True, without=["drawing", "draft773"])
            extra = auto.setup(standard=True, packs=["solids", "sketch", "solids"])
            self.assertIn("nxak2_primitive", extra["servers"])
            self.assertIn("nxak2_sketch", extra["servers"])
            self.assertNotIn("nxak2_primitive", standard["servers"])
            self.assertNotEqual(standard["profile"], extra["profile"])
            self.assertNotIn("nxak2_drawing", reduced["servers"])
            self.assertNotIn("nxak2_draft773", reduced["servers"])
            self.assertNotEqual(reduced["profile"], standard["profile"])
            self.assertNotEqual(auto.setup(compact=True)["profile"], standard["profile"])
            path.write_bytes(b"untrusted")
            probe.reset_mock()
            self.assertEqual(auto.setup(standard=True)["status"], "drift")
            probe.assert_not_awaited()
            self.assertEqual(auto.setup(standard=True, repair=path.parent)["status"], "staged")
            self.assertEqual(path.read_bytes(), b"untrusted")
            probe.return_value = {"ok": False, "services": {}}
            bad = self.base / "failed"
            self.assertEqual(auto.setup(standard=True, out=bad)["status"], "handshake_failed")
            self.assertFalse(bad.exists())

    def test_non_ascii_profile_uses_only_pinned_job_home(self):
        with patch.object(Path, "home", return_value=self.base / "用户"):
            target = auto.profiles.local_jobs()
            self.assertEqual(target, auto.HERE.parent / ".local")
            config, binding = auto.profiles._expected(
                auto.route.plan(["background"], root=self.root), self.base, standard=True)
            self.assertEqual(config["mcpServers"]["nxak2_background"]["args"][-2:],
                             ["--jobs-home", str(target)])
            with self.assertRaises(ValueError):
                auto.profiles._prepare_jobs(self.base / "arbitrary", create=True)
        with patch.object(Path, "home", return_value=Path("ascii")):
            self.assertIsNone(auto.profiles.local_jobs())

    def test_custom_menu_and_client_drift(self):
        good = {"ok": True, "services": {}}
        with patch("service_probe773.probe", return_value=good), \
                patch("bootstrap.location", return_value=(self.base, Path(auto.sys.executable))), \
                patch("builtins.input", side_effect=["solids inspect", "drawing", "scripts", ""]), \
                patch("builtins.print") as output:
            self.assertEqual(auto._menu(custom=True), 0)
            self.assertEqual(auto._menu(custom=True), 2)
            path, = [Path(c.args[1]) for c in output.call_args_list if c.args[0] == "Profile:"]
            entries = json.loads(path.read_bytes())["mcpServers"]
            self.assertIn("nxak2_primitive", entries)
            self.assertNotIn("nxak2_drawing", entries)
            self.assertEqual(auto.main(["--client-json", str(path)]), 2)
            report = json.loads(output.call_args.args[0])
            self.assertIn("nxak2_drawing", report["client_audit"]["missing"])
            self.assertFalse(report["client_calls_verified"])
            self.assertNotIn("--write", report["client_audit"]["action"])
            self.assertEqual(auto.main(["--client-json", str(path), "--with-pack", "inspect",
                                        "--with-pack", "solids", "--without", "drawing"]), 0)

    def test_bad_extensions_rejected_before_staging(self):
        for kwargs in (dict(standard=True, compact=True), dict(without=["guide"]),
                       dict(standard=True, without=["background"]), dict(standard=True, packs=["scripts"])):
            with self.assertRaises(ValueError):
                auto.setup(**kwargs)

    def test_diagnose_read_only(self):
        result = auto.setup(diagnose=True)
        self.assertTrue(all(result["capabilities"].values()))
        self.assertFalse(result["cache"]["write_verified"])
        self.assertFalse(result["nx_started"] or result["execution_authorized"] or result["client_changed"])
        self.assertEqual(list(self.base.iterdir()), [self.root])
        self.verify.assert_not_awaited()

    def test_multiple_installations_including_broken_require_selection(self):
        self.roots.append(self.base / "missing")
        self.assertEqual(auto.setup()["status"], "ambiguous")
        self.assertEqual(auto.setup(version="2612")["status"], "unavailable")
        self.assertEqual(auto.setup(version="1872", diagnose=True)["status"], "diagnosed")
        self.assertEqual(auto.setup(root=self.root, diagnose=True)["status"], "diagnosed")
        self.roots.clear()
        self.assertEqual(auto.setup()["status"], "unavailable")
        self.verify.assert_not_awaited()

    def test_compact_reuse_and_repair_to_new_directory(self):
        result = auto.setup(compact=True)
        self.assertEqual(result["status"], "staged")
        self.assertEqual(result["verified_tools"], 13)
        profile = Path(result["profile"])
        servers = json.loads(profile.read_bytes())["mcpServers"]
        self.assertEqual(set(servers), set(auto.profiles.COMPACT))
        for name, entry in servers.items():
            args = entry["args"]
            self.assertEqual([args[i+1] for i, flag in enumerate(args) if flag == "--only"],
                             list(auto.profiles.COMPACT[name]))
        self.assertEqual(auto.setup(compact=True)["status"], "verified")
        self.assertEqual(auto.setup(check=profile.parent)["status"], "drift")
        profile.write_bytes(b"invalid")
        self.verify.reset_mock()
        drift = auto.setup(compact=True)
        self.assertEqual(drift["status"], "drift")
        self.assertIn("--compact", drift["repair_argv"])
        self.verify.assert_not_awaited()
        fixed = auto.setup(repair=profile.parent, compact=True)
        self.assertEqual(fixed["status"], "staged")
        self.assertNotEqual(fixed["profile"], str(profile))
        self.assertEqual(profile.read_bytes(), b"invalid")

    def test_managed_only_profile_limits_menu_and_pins_installation(self):
        from runtime774 import CSHARP_SHAPES
        folder = self.root / "NXBIN"
        (folder / "python312.dll").unlink()
        (folder / "python/NXOpen.pyd").unlink()
        for dll in ("NXOpen", "NXOpen.UF", "NXOpen.Utilities"):
            (folder / "Managed" / (dll + ".dll")).touch()
        # A different planner uses Python-only scripts and must not inherit this fallback.
        self.assertEqual(auto.route.plan(["background"], root=self.root)["status"], "unavailable")
        diagnose = auto.setup(root=self.root, diagnose=True)
        self.assertTrue(diagnose["capabilities"]["background"])
        self.assertEqual(diagnose["box_runtime"]["channel"], "csharp")
        with patch("service_probe773.probe", return_value={"ok": True, "services": {}}):
            stage = auto.setup(root=self.root, standard=True, out=self.base / "limited")
        self.assertEqual(stage["status"], "staged")
        profile = Path(stage["profile"])
        args = json.loads(profile.read_text())["mcpServers"]["nxak2_background"]["args"]
        allowed = list(auto.profiles.COMPACT["nxak2_background"][:3])
        self.assertEqual([args[i+1] for i, x in enumerate(args) if x == "--only"], allowed)
        snap = json.loads(profile.with_name("nxak-capabilities.json").read_text())
        self.assertEqual(snap["box_runtime"]["supported_shapes"], list(CSHARP_SHAPES))
        compact = auto.setup(root=self.root, compact=True, out=self.base / "compact")
        self.assertEqual(list(compact["tool_names"]["nxak2_background"]), allowed)
        (folder / "Managed/NXOpen.UF.dll").unlink()
        self.assertFalse(auto.setup(root=self.root, diagnose=True)["capabilities"]["background"])

    def test_machine_conflict_disables_only_background(self):
        def machine(path):
            return "x86" if path.suffix == ".pyd" else "x64"
        with patch.object(auto.runtime774, "_machine", side_effect=machine):
            reply = auto.setup(root=self.root, diagnose=True)
        self.assertFalse(reply["capabilities"]["background"])
        self.assertTrue(reply["capabilities"]["api"])
        self.assertEqual(reply["box_runtime"]["routing_state"], "conflict")
        self.assertEqual(reply["box_runtime"]["reason"], "architecture_conflict")

    def test_old_python_dll_conflict_blocks_profile(self):
        (self.root / "NXBIN/python/python35.dll").touch()
        result = auto.setup(root=self.root, diagnose=True)
        self.assertFalse(result["capabilities"]["background"])
        self.assertEqual(result["box_runtime"]["reason"], "ambiguous_python")

    def test_missing_components_omit_services(self):
        (self.root / "NXBIN/run_journal.exe").unlink()
        (self.root / "NXBIN/Managed/NXOpen.xml").unlink()
        result = auto.setup(compact=True)
        self.assertFalse(result["capabilities"]["background"])
        self.assertFalse(result["capabilities"]["api"])
        self.assertEqual(result["servers"], ["nxak2_adapt", "nxak2_runtime"])

    def test_failed_handshake_and_changed_build_do_not_stage(self):
        output = self.base / "tmp"
        self.verify.return_value = {"ok": False}
        self.assertEqual(auto.setup(out=output)["status"], "handshake_failed")
        with patch.object(auto.route, "plan", return_value=auto.route.plan(["background", "api", "readonly", "preview"])), \
                patch.object(auto.route, "_candidate", return_value={"build": "changed"}):
            self.assertEqual(auto.setup(out=output)["status"], "stale")
        self.assertFalse(output.exists())

    def test_reject_explicit_cache_without_fallback(self):
        for path in (self.base / "中文", self.root / "store", Path("relative"), self.base / "missing" / "store"):
            self.assertIsNone(auto.cache([dict(root=str(self.root))], path, probe=True)["path"])
            self.assertFalse(path.exists())

    def test_package_cache_for_non_ascii_and_unwritable_path(self):
        if not str(self.base).isascii() or len(str(self.base / "bridge-cache")) > 80:
            self.skipTest("requires a short ASCII system temp path")
        rows = [dict(root=str(self.root))]
        with patch.dict(os.environ, LOCALAPPDATA=str(self.base / "中文")), \
                patch.object(auto, "HERE", self.base / "engine" / "v2"):
            result = auto.cache(rows, probe=True)
        self.assertEqual(result["origin"], "package_sibling")
        self.assertTrue(result["write_verified"])
        self.assertEqual(result["rejected"][0]["origin"], "local")
        with patch.object(auto.tempfile, "TemporaryFile", side_effect=PermissionError()):
            self.assertIsNone(auto.cache(rows, result["path"], probe=True)["path"])

    def test_prepare_pins_selected_session_and_avoids_active_grant(self):
        target = dict(status="selected", installation=dict(root=str(self.root), fingerprint="a"*64),
                      process={"pid": 12, "started": "6388888"}, binding="b"*64)
        ready = dict(target, status="prepared", artifact=dict(dll_sha256="d"*64, created=True))
        launch = dict(journal="NxakReadOnly.vb", journal_sha256="c"*64, launch_window_seconds=300)
        with patch.object(auto.bridge_assist68, "run") as run, \
                patch.object(auto.loader68.bridge_registrations, "snapshot", return_value=()) as registrations, \
                patch.object(auto, "cache", return_value=dict(path=str(self.base))) as cache, \
                patch.object(auto.loader68, "attach", return_value=launch) as attach:
            run.side_effect = [target, ready, target, dict(ready, binding="x"), target]
            result = auto.setup(prepare_readonly=True, pid=12)
            self.assertEqual(result["status"], "prepared")
            self.assertIn("--verify-and-release", result["after_consent_argv"])
            self.assertIn(target["binding"], result["after_consent_argv"])
            self.assertFalse(result["automatic_load"] or result["execution_authorized"])
            self.assertEqual(auto.setup(prepare_readonly=True)["status"], "rejected")
            registrations.return_value = ("active",)
            cache.reset_mock()
            self.assertEqual(auto.setup(prepare_readonly=True)["status"], "registered")
            cache.assert_not_called()
            attach.assert_called_once()
