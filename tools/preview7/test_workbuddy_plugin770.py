"""Regression tests for the v2.1.1 CLI and historical plugin interfaces."""
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_workbuddy_plugin767 as fixtures
import workbuddy_plugin770 as plugin


class Plugin770(unittest.TestCase):
    def setUp(self):
        fixtures.Plugin767.setUp(self)
        (self.package / "v2/live_agent68.py").touch()

    def test_fixed_identity_and_four_menus(self):
        files = plugin.render(self.package, self.root)
        manifest = json.loads(files[plugin.MANIFEST])
        self.assertEqual(manifest["version"], "0.7.75")
        self.assertEqual(manifest["name"], plugin.NAME)
        connectors = manifest["extensions"]["ai.workbuddy"]["connectors"]
        servers = json.loads(files["mcp.json"])["mcpServers"]
        self.assertEqual(len(servers), 4)
        self.assertCountEqual([c["id"] for c in connectors], [plugin.NAME+"."+k for k in servers])
        for name in ["nxak2-live", "nxak2-background"]:
            args = servers[name]["args"]
            self.assertIn("--jobs-home", args)
            self.assertNotIn("USERPROFILE", servers[name]["env"])
        self.assertIn("--loader", servers["nxak2-live"]["args"])
        self.assertIn("--store", servers["nxak2-live"]["args"])
        self.assertNotIn("--root", servers["nxak2-live"]["args"])
        self.assertIn("array_plate", files[plugin.direct.full.SKILL].decode())
        self.assertIn((self.package.parent / "background-home/.nxak-v2/jobs").as_posix(),
                      files[plugin.direct.full.SKILL].decode())
        self.assertNotIn("拒绝减重孔", files[plugin.direct.full.SKILL].decode())
        plugin.direct.build(self.base / "plugin", files)

    def test_diagnostic_requires_live_in_current_session(self):
        from test_workbuddy_load_diagnosis import line, START, diagnose
        rows = [line("api", 7), line("runtime", 45), line("background", 7)]
        self.assertEqual(diagnose(rows, START, version="0.7.72")["missing"], ["nxak2-live"])
        rows.append(line("live", 7))
        self.assertTrue(diagnose(rows, START, version="0.7.68")["menu_matches"])
        self.assertTrue(diagnose(rows, START, version="0.7.72")["menu_matches"])
        self.assertFalse(diagnose(rows, START, version="0.7.67")["menu_matches"])

    def test_candidate_render_only_adds_guide(self):
        old = plugin.render(self.package, self.root)
        files = plugin.render(self.package, self.root, candidate=True)
        manifest = json.loads(files[plugin.MANIFEST])
        self.assertEqual(manifest["version"], "0.7.76")
        self.assertEqual(manifest["name"], plugin.NAME)
        servers = json.loads(files["mcp.json"])["mcpServers"]
        self.assertCountEqual([c["id"] for c in manifest["extensions"]["ai.workbuddy"]["connectors"]],
                              [plugin.NAME+"."+k for k in servers])
        guide = servers.pop("nxak2-guide")
        self.assertEqual(servers, json.loads(old["mcp.json"])["mcpServers"])
        self.assertEqual(guide["command"], "./" + plugin.EXE)
        self.assertEqual(guide["env"], {})
        self.assertEqual(guide["args"][:6], ["-I", "-B", str(self.package / "v2/serve.py"),
                                            "guide", "--root", str(self.root)])
        self.assertEqual(guide["args"][6::2], ["--only"] * 4)
        self.assertEqual(guide["args"][7::2], list(plugin.GUIDE))
        for name in plugin.GUIDE:
            self.assertIn(name, files[plugin.direct.full.SKILL].decode())
        self.assertIn("nxak_operation_info", plugin.GUIDE)
        self.assertIn("surface_sew", files[plugin.direct.full.SKILL].decode())
        self.assertIn("7、45、7、7、4", files["README.md"].decode())
        for name in ("nxak2-guide", "nxak_operation_info", "surface_sew"):
            self.assertNotIn(name, old[plugin.direct.full.SKILL].decode())
        self.assertIn("nx_legacy_extrude", old[plugin.direct.full.SKILL].decode())
        plugin.direct.build(self.base / "candidate", files)

    def test_release_cli_uses_reviewed_776_with_or_without_preview_flag(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        archive = self.package / "engine.zip"
        for flags in ([], ["--candidate776"]):
            out = self.base / ("compat" if flags else "release")
            output = StringIO()
            with (self.subTest(flags=flags), redirect_stdout(output),
                  patch.object(plugin, "checked_sources") as check,
                  patch.object(plugin, "probe", return_value={}) as probe):
                plugin.main(["--package", str(self.package), "--archive", str(archive),
                             "--root", str(self.root), "--out", str(out), *flags])
                check.assert_called_once_with(self.package, archive, candidate=True)
                self.assertEqual(json.loads(output.getvalue())["version"], "0.7.76")
                files = probe.await_args.args[1]
                probe.assert_awaited_once_with(out / plugin.NAME, files, self.root, candidate=True)
                self.assertIn("nxak2-guide", json.loads(files["mcp.json"])["mcpServers"])
                for name in ("README.md", plugin.direct.full.SKILL):
                    self.assertIn("0.7.76 正式版插件", files[name].decode())
                    self.assertNotIn("候选插件", files[name].decode())

    def test_candidate_has_no_unpinned_cli_path(self):
        from unittest.mock import patch
        archive = self.package / "engine.zip"
        with patch.object(plugin, "_check_pinned") as check:
            for pin in (None, "", plugin.ENGINE, "x" * 64):
                with patch.object(plugin, "CANDIDATE_ENGINE", pin), self.assertRaises(ValueError):
                    plugin.checked_sources(self.package, archive, candidate=True)
            check.assert_not_called()
            plugin.checked_sources(self.package, archive)
            check.assert_called_once_with(self.package, archive, plugin.ENGINE)

    def test_candidate_requires_new_dependencies_before_build(self):
        from unittest.mock import patch
        import zipfile
        members = {"v2/" + p.name for p in (Path(__file__).resolve().parents[2] / "v2").glob("*.py")}
        with patch.object(plugin, "CANDIDATE_ENGINE", "a"*64), patch.object(plugin, "_check_pinned"):
            for omitted in ("operation_info776", "sew_plan776", "sew776", "continuity776", None):
                archive = self.base / ("candidate-" + str(omitted) + ".zip")
                with zipfile.ZipFile(archive, "x") as z:
                    for member in sorted(members - {"v2/" + str(omitted) + ".py"}):
                        z.writestr(member, b"")
                if omitted is None:
                    plugin.checked_sources(self.package, archive, candidate=True)
                else:
                    with self.subTest(omitted=omitted), self.assertRaises(ValueError):
                        plugin.checked_sources(self.package, archive, candidate=True)

    def test_guide_and_candidate_schema_against_local_services(self):
        import asyncio
        from unittest.mock import patch
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "v2"))
        self.addCleanup(sys.path.pop, 0)
        import serve
        import workbuddy_api
        import workbuddy_full_smoke
        from migration_schema import compare
        expected, _ = plugin._candidate_menus(self.root)
        self.assertNotIn("kind", workbuddy_full_smoke.menus()[0]["api"]["dev_api_search"]["properties"])
        guide = serve.restrict(serve.create("guide", self.root, None), list(plugin.GUIDE))
        _, details = asyncio.run(guide.call_tool("nxak_operation_info", {"operation": "profile_hole"}))
        self.assertIn("diameter", details["required"])
        self.assertTrue(details["synthetic_example"])
        self.assertFalse(details["model_modified"] or details["execution_verified"] or details["submitted"])
        services = dict(guide=guide, api=workbuddy_api.create(self.root, self.base / "unused.db"),
                        background=serve.create("background", self.root, None))
        for role, service in services.items():
            actual = {t.name: t.inputSchema for t in asyncio.run(service.list_tools())}
            self.assertEqual(actual.keys(), expected[role].keys())
            for name, schema in expected[role].items():
                self.assertTrue(compare(schema, actual[name])["equal"], name)
        with patch("runtime774.select", return_value={"supported_shapes": ["box", "sphere"]}):
            restricted = plugin._candidate_menus(self.root)[0]
            shape = restricted["background"]["nx_background_submit"]["properties"]["shape"]
            self.assertEqual(shape["enum"], ["box", "sphere"])
        import live_agent68
        live = live_agent68.create([], models=True, loader=True)
        tools = asyncio.run(live.list_tools())
        plugin._check_live(tools, True)
        inspect = next(t for t in tools if t.name == "nxak_model_inspect").inputSchema
        for key in ("section", "survey"):
            value = inspect["properties"].pop(key)
            with self.assertRaises(ValueError):
                plugin._check_live(tools, True)
            inspect["properties"][key] = value
        self.assertNotIn("surface_patch", plugin.SHAPES)
        self.assertEqual(len(plugin.CANDIDATE_SHAPES), 29)
        self.assertEqual(plugin.CANDIDATE_SHAPES[-1], "surface_sew")
        self.assertNotIn("surface_sew", plugin.SHAPES)
        self.assertIn("surface_patch", plugin.CANDIDATE_SHAPES)
        operation = expected["guide"]["nxak_operation_info"]
        self.assertFalse(compare(operation, dict(type="object", properties={}))["equal"])

    def test_missing_live_entry(self):
        (self.package / "v2/live_agent68.py").unlink()
        with self.assertRaises(FileNotFoundError):
            plugin.render(self.package, self.root)
