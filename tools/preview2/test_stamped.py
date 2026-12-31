"""Offline build-contract checks using a simulated compiler, no NX dependencies."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import bridge_probe as probe
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import bridge_probe as probe


PLUGIN = probe.BASE / "v2/resident/NxPlugin.cs"


class StampedBuild(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, SystemRoot=str(self.base)))
        self.enterContext(patch.object(probe, "BASE", self.base))
        for name in ("NXBIN/ugraf.exe", "NXBIN/managed/NXOpen.dll",
                     "NXBIN/managed/NXOpen.Utilities.dll", "NXBIN/managed/NXOpen.UF.dll",
                     "Microsoft.NET/Framework64/v4.0.30319/csc.exe",
                     "v2/resident/Bridge.cs", "v2/resident/NxPlugin.cs"):
            path = self.base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
        self.row = dict(root=str(self.base), executable=str(self.base / "NXBIN/ugraf.exe"),
                        product_version="1872")
        self.out = self.base / "out"
        self.compiler = self.enterContext(patch.object(probe.subprocess, "run", side_effect=self.compile))

    def compile(self, args, **kwargs):
        dll, = [Path(flag[5:]) for flag in args if flag.startswith("/out:")]
        self.assertEqual(kwargs["cwd"], dll.parent)
        dll.write_bytes(b"dummy output")
        return probe.subprocess.CompletedProcess(args, 0)

    def test_stamped_build(self):
        inputs = probe.inputs(self.row, stamped=True)
        self.assertEqual(inputs, probe.inputs(self.row))
        ids = set()
        for _ in range(2):
            result = probe.build(self.row, self.out, stamped=True)
            key = result["build_id"]
            self.assertRegex(key, r"^[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}$")
            ids.add(key)
            dll = Path(result["dll"])
            self.assertEqual(dll.name, "NxakReadOnly_" + key + ".dll")
            stamp = dll.with_name("BuildStamp.cs")
            self.assertEqual(stamp.read_text(encoding="ascii"),
                             'internal static class NxakBuildStamp { internal const string Id = "'
                             + key + '"; }')
            args = self.compiler.call_args.args[0]
            self.assertIn("/define:NXAK_STAMP", args)
            self.assertIn(str(stamp), args)
            self.assertFalse(any("NXOpen.UF" in flag or "NXAK_MEASURE" in flag for flag in args))
            record = json.loads(dll.with_name("build.json").read_bytes())
            self.assertEqual(record, dict(build_id=key, measure=False, version="1872",
                                          root=str(self.base), inputs=probe.snapshot(inputs),
                                          dll_sha256=probe.digest(dll)))
            self.assertEqual(result, dict(record, dll=str(dll), next_action="load_in_matching_nx_and_confirm"))
        self.assertEqual(len(ids), 2)

    def test_existing_modes(self):
        for measure, name in ((False, "NxakReadOnly.dll"), (True, "NxakMeasure.dll")):
            result = probe.build(self.row, self.out, measure=measure)
            dll = Path(result["dll"])
            self.assertEqual(dll.name, name)
            self.assertFalse(dll.with_name("BuildStamp.cs").exists())
            self.assertNotIn("build_id", result)
            self.assertNotIn("build_id", json.loads(dll.with_name("build.json").read_bytes()))
            args = self.compiler.call_args.args[0]
            self.assertNotIn("/define:NXAK_STAMP", args)
            self.assertEqual("/define:NXAK_MEASURE" in args, measure)

    def test_no_measurement_combination(self):
        with self.assertRaises(ValueError):
            probe.inputs(self.row, measure=True, stamped=True)
        with self.assertRaises(ValueError):
            probe.build(self.row, self.out, measure=True, stamped=True)
        self.compiler.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_stamp_changed_during_compile(self):
        def change(args, **kwargs):
            result = self.compile(args, **kwargs)
            (kwargs["cwd"] / "BuildStamp.cs").write_bytes(b"changed")
            return result
        self.compiler.side_effect = change
        with self.assertRaisesRegex(ValueError, "inputs_changed_rebuild"):
            probe.build(self.row, self.out, stamped=True)
        self.assertFalse(list(self.out.rglob("build.json")))

    def test_csharp_status_only(self):
        text = PLUGIN.read_text(encoding="utf8")
        before, rest = text.split("#if NXAK_STAMP")
        section, after = rest.split("#endif", 1)
        self.assertIn('if (method == "nx_status")', before)
        self.assertIn("bridge_build", section)
        self.assertIn("NxakBuildStamp.Id", section)
        self.assertNotIn("NxakBuildStamp", before + after)


if __name__ == "__main__":
    unittest.main()
