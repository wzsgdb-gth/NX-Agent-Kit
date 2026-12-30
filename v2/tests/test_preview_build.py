"""Preview compiler checks without installed NX, a real compiler or GUI."""
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import preview_build as pb


class PreviewBuild(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "NX"
        self.row = dict(root=str(self.root), fingerprint="a"*64, version="1872", runner_present=True)
        self.out = self.base / "output"
        self.out.mkdir()
        system = self.base / "windows"
        self.compiler = system / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        self.enterContext(patch.dict(os.environ, SystemRoot=str(system)))
        self.pkg = self.base / "package" / "v2"
        self.sources = [self.pkg / name for name in pb._SOURCES]
        self.refs = [self.root / "NXBIN/managed" / name for name in
                     ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll")]
        self.exe = self.root / "NXBIN/ugraf.exe"
        for path in [self.exe, self.compiler, *self.sources, *self.refs, self.pkg / "preview_build.py"]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(path.name.encode())
        self.enterContext(patch.object(pb, "HERE", self.pkg))
        self.process = self.enterContext(patch.object(pb.subprocess, "run", side_effect=self.compile))

    def compile(self, args, **kwargs):
        out, = [Path(arg[5:]) for arg in args if arg.startswith("/out:")]
        self.assertEqual(out.name, "NxakPreview079.dll")
        self.assertEqual(out.parent, Path(kwargs["cwd"]))
        self.assertIn("/resource:preview.key,nxak.preview.key,private", args)
        self.assertEqual((out.parent / "preview.key").read_bytes(), pb.identity(self.row).encode("ascii"))
        out.write_bytes(b"fixture")
        return pb.subprocess.CompletedProcess(args, 0)

    def test_only_fixed_preview_recipe(self):
        result = pb.build(self.row, self.out)
        self.assertEqual(result, self.out / "NxakPreview079.dll")
        self.assertEqual(result.read_bytes(), b"fixture")
        self.assertEqual(list(self.out.iterdir()), [result])
        self.process.assert_called_once()
        args = self.process.call_args.args[0]
        self.assertEqual(args[0], str(self.compiler))
        self.assertEqual([a for a in args if a.startswith("/define:")],
                         ["/define:NXAK_PREVIEW,NXAK_SHAFT_PREVIEW"])
        self.assertEqual([a for a in args if a.endswith(".cs")], list(map(str, self.sources)))
        for path in self.refs:
            self.assertIn("/reference:" + str(path), args)
        self.assertIn("/target:library", args)
        self.assertIn("/platform:x64", args)
        with self.assertRaises(ValueError):
            pb.build(self.row, self.out)
        self.process.assert_called_once()

    def test_dual_executables_bind_runtime_layout(self):
        ugii = self.root / "UGII/ugraf.exe"
        ugii.parent.mkdir()
        shutil.copyfile(self.exe, ugii)
        nxbin_key = pb.identity(self.row)
        self.assertEqual(pb.identity(dict(self.row, executable=str(self.exe))), nxbin_key)
        self.row["executable"] = str(ugii)
        self.assertNotEqual(pb.identity(self.row), nxbin_key)
        pb.build(self.row, self.out)
        args = self.process.call_args.args[0]
        self.assertEqual([a for a in args if a.startswith("/define:")],
                         ["/define:NXAK_PREVIEW,NXAK_SHAFT_PREVIEW,NXAK_UGII"])
        for path in self.refs:
            self.assertIn("/reference:" + str(path), args)

    def test_static_ugii_only_layout(self):
        self.exe.parent.rename(self.root / "UGII")
        ugii = self.root / "UGII/ugraf.exe"
        self.assertEqual(pb.identity(self.row), pb.identity(dict(self.row, executable=str(ugii))))
        pb.build(self.row, self.out)
        args = self.process.call_args.args[0]
        self.assertIn("/define:NXAK_PREVIEW,NXAK_SHAFT_PREVIEW,NXAK_UGII", args)
        for path in self.refs:
            self.assertIn("/reference:" + str(ugii.parent / "managed" / path.name), args)

    def test_reject_unrecognized_or_missing_executable(self):
        foreign = self.base / "elsewhere/NXBIN/ugraf.exe"
        foreign.parent.mkdir(parents=True)
        shutil.copyfile(self.exe, foreign)
        for value in (None, self.exe, "NXBIN/ugraf.exe", str(foreign), str(self.refs[0]),
                      str(self.root / "UGII/ugraf.exe"), str(self.root / "other/../NXBIN/ugraf.exe")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                pb.build(dict(self.row, executable=value), self.out)
        self.process.assert_not_called()

    def test_relocated_identical_package(self):
        key = pb.identity(self.row)
        self.assertRegex(key, "^[a-f0-9]{64}$")
        copy = self.base / "other package"
        shutil.copytree(self.pkg, copy)
        with patch.object(pb, "HERE", copy):
            self.assertEqual(pb.identity(self.row), key)
        self.process.assert_not_called()

    def test_migrated_or_changed_inputs(self):
        key = pb.identity(self.row)
        self.assertNotEqual(key, pb.identity(dict(self.row, fingerprint="b"*64)))
        with patch.object(pb, "_FLAGS", (*pb._FLAGS, "/debug")):
            self.assertNotEqual(key, pb.identity(self.row))
        for path in [self.exe, self.compiler, *self.refs, *self.sources, self.pkg / "preview_build.py"]:
            data = path.read_bytes()
            path.write_bytes(data + b"!")
            self.assertNotEqual(key, pb.identity(self.row))
            path.write_bytes(data)
        other = self.base / "relocated NX"
        shutil.copytree(self.root, other)
        self.assertNotEqual(key, pb.identity(dict(self.row, root=str(other))))
        self.process.assert_not_called()

    def test_unusable_inputs(self):
        for value in ("x", "A"*64, None, False):
            with self.assertRaises(ValueError):
                pb.build(dict(self.row, fingerprint=value), self.out)
        os.link(self.sources[0], self.base / "alias")
        with self.assertRaises(ValueError):
            pb.build(self.row, self.out)
        self.process.assert_not_called()

    def test_invalid_destinations(self):
        under_nx = self.root / "output"
        under_nx.mkdir()
        for path in (Path("relative"), self.base, self.base / "missing", under_nx):
            with self.assertRaises((OSError, ValueError)):
                pb.build(self.row, path)
        self.process.assert_not_called()

    def test_drift_during_compile(self):
        def change(*args, **kwargs):
            result = self.compile(*args, **kwargs)
            self.refs[-1].write_bytes(b"changed")
            return result
        self.process.side_effect = change
        with self.assertRaises(ValueError):
            pb.build(self.row, self.out)
        self.assertFalse(list(self.out.iterdir()))

    def test_no_overwrite_on_race(self):
        target = self.out / pb.DLL
        def race(*args, **kwargs):
            result = self.compile(*args, **kwargs)
            target.write_bytes(b"existing")
            return result
        self.process.side_effect = race
        with self.assertRaises(ValueError):
            pb.build(self.row, self.out)
        self.assertEqual(target.read_bytes(), b"existing")

    def test_compile_failure(self):
        self.process.side_effect = None
        self.process.return_value = pb.subprocess.CompletedProcess([], 1)
        with self.assertRaises(ValueError):
            pb.build(self.row, self.out)
        self.assertFalse(list(self.out.iterdir()))


if __name__ == "__main__":
    main()
