"""Installation discovery with synthetic roots and an isolated Windows registry."""
import os
from pathlib import Path
from tempfile import gettempdir
from uuid import uuid4
from unittest import TestCase
from unittest.mock import patch

import adapt


class Registry:
    HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER = 1, 2
    KEY_READ, KEY_WOW64_64KEY, KEY_WOW64_32KEY = 4, 8, 16
    REG_SZ, REG_EXPAND_SZ = 1, 2

    def __init__(self, trees, prefix):
        self.trees = trees
        self.prefix = prefix

    def OpenKey(self, key, name, reserved, access):
        from contextlib import nullcontext
        if isinstance(key, int):
            if name != r"SOFTWARE\Siemens":
                raise AssertionError(name)
            node = self.trees.get((key, access))
        else:
            node = key[name]
        if node is None:
            raise OSError("unavailable")
        return nullcontext(node)

    def QueryInfoKey(self, vendor):
        return len(vendor), 0, 0

    def EnumKey(self, vendor, index):
        return list(vendor)[index]

    def QueryValueEx(self, product, field):
        if field not in product:
            raise FileNotFoundError()
        return product[field]

    def ExpandEnvironmentStrings(self, value):
        return value.replace("%APPS%", str(self.prefix))


class DiscoveryTests(TestCase):
    def setUp(self):
        self.base = Path(gettempdir()).resolve() / ("nxak-discovery-" + uuid4().hex)
        self.base.mkdir()
        self.addCleanup(self.base.rmdir)
        self.standard = self.base / "Program Files" / "Siemens"
        self.env = {"ProgramFiles": str(self.standard.parent)}
        self.other = self.base / "Other drive" / "Siemens"
        self.old = self.other / "NX1872"
        self.new = self.standard / "Designcenter2612"

    def install(self, folder, file="NXBIN/ugraf.exe"):
        exe = folder / file
        for parent in reversed(exe.parents):
            if not parent.exists():
                parent.mkdir()
                self.addCleanup(parent.rmdir)
        exe.touch()
        self.addCleanup(exe.unlink)

    def test_registry_views(self):
        self.install(self.old, "UGII/run_journal.exe")
        self.install(self.new)
        ignored = self.base / "unrelated"
        self.install(ignored)
        reg = Registry({
            (1, 12): {
                "NX 12": None,
                "NX 1872": {"UGII_BASE_DIR": (str(self.old), 1)},
                "NX 2406": {"INSTALLDIR": (str(ignored), 4)},
                "Other": {"INSTALLDIR": (str(ignored), 1)},
            },
            (2, 20): {
                "Designcenter 2612": {"INSTALLDIR": ("%APPS%/Designcenter2612", 2)},
                "NX1872": {"INSTALLDIR": (str(self.old / "UGII"), 1)},
                "NX 2212": {"INSTALLDIR": (str(self.base / "missing"), 1)},
            },
        }, self.standard)
        with (patch.dict(os.environ, {}, clear=True),
              patch.object(adapt, "_registry_roots", side_effect=lambda: adapt._windows_roots(reg))):
            self.assertEqual(adapt.discover(), sorted([self.old, self.new]))
            self.assertEqual(adapt.report()["selection"], "ambiguous")
            with self.assertRaises(ValueError):
                adapt.config()

    def test_standard_dirs_and_version_hints(self):
        self.install(self.new)
        self.install(self.standard / "Designcenter 2506")
        self.install(self.standard / "DesigncenterPhotos")
        self.install(self.standard / "NX-12.0")
        roots = adapt.discover(env=self.env)
        self.assertEqual({adapt.describe(x)["directory_version_hint"] for x in roots},
                         {"2612", "2506", "12.0"})
        self.assertEqual(len(roots), 3)

    def test_explicit_and_injected_environment_are_isolated(self):
        self.install(self.old)
        self.install(self.new)
        with (patch.dict(os.environ, self.env, clear=True),
              patch.object(adapt, "_registry_roots", side_effect=AssertionError("host registry"))):
            self.assertEqual(adapt.discover(self.old), [self.old])
            self.assertEqual(adapt.discover(self.base / "bad"), [])
            self.assertEqual(adapt.discover(""), [])
            self.assertEqual(adapt.discover(env={}), [])
            self.assertEqual(adapt.discover(env=self.env), [self.new])
            self.assertEqual(adapt.discover(env={"UGII_ROOT_DIR": f'"{self.old / "NXBIN"}"'}), [self.old])
            self.assertEqual(adapt.report(self.old)["selection"], "unique")
            with self.assertRaises(ValueError):
                adapt.config(self.base / "missing")

    def test_ignore_relative_and_remote_registry_candidates(self):
        with (patch.dict(os.environ, {}, clear=True), patch.object(adapt, "installed") as installed,
              patch.object(adapt, "_registry_roots", return_value=[
                  "", "../test", "relative", r"\\server\share\NX1872", "//server/share", "x\0y"])):
            self.assertEqual(adapt.discover(), [])
            installed.assert_not_called()

    def test_inaccessible_candidate_does_not_hide_another(self):
        self.install(self.new)
        with (patch.dict(os.environ, self.env, clear=True),
              patch.object(adapt, "_registry_roots", return_value=[str(self.old)]),
              patch.object(adapt, "installed", side_effect=[PermissionError(), True])):
            self.assertEqual(adapt.discover(), [self.new])
