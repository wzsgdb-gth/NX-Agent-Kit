import ast
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import binding_repair as br


class BindingRepair(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "NX1872"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        self.source = self.home / "wrapper.py"
        self.raw = b"def build(part, item):\r\n    return part.Features.CreateBlockFeatureBuilder(feature=item)\r\n"
        self.source.write_bytes(self.raw)
        self.proof = self.home / "evidence.json"
        self.evidence = {
            "source": "NXOpen.Python.inspect.signature.v1",
            "method": "Features.CreateBlockFeatureBuilder",
            "installation_id": br.identity(self.root),
            "parameters": [["feature", "POSITIONAL_ONLY"]],
        }
        self.proof.write_bytes(json.dumps(self.evidence).encode())

    def test_fake_capture(self):
        def builder(feature, /):
            raise AssertionError("never call the builder")

        p = SimpleNamespace(Features=SimpleNamespace(CreateBlockFeatureBuilder=builder))
        session = SimpleNamespace(Parts=SimpleNamespace(Work=p))
        module = SimpleNamespace(Session=SimpleNamespace(GetSession=lambda: session))
        with (
            patch.dict(sys.modules, {"NXOpen": module}),
            patch.dict(os.environ, {"UGII_BASE_DIR": str(self.root)}),
        ):
            proof = Path(br.capture(self.evidence["method"]))
        self.assertEqual(json.loads(proof.read_bytes()), self.evidence)
        ast.parse(Path(br.__file__).read_text(encoding="utf8"), feature_version=(3, 7))

    def test_save_and_restore(self):
        plan = br.prepare(self.source, self.proof, self.root)
        self.assertFalse(plan["saved"])
        self.assertFalse((self.home / ".nxak-v2").exists())
        self.assertIn("CreateBlockFeatureBuilder(item)", plan["candidate"])
        result = br.prepare(self.source, self.proof, self.root, plan["id"])
        self.assertTrue(result["saved"])
        candidate = br.directory() / plan["id"] / "candidate.py"
        self.assertEqual(candidate.read_bytes(), result["candidate"].encode())
        self.assertEqual(self.source.read_bytes(), self.raw)
        br.rollback(plan["id"])
        self.assertEqual(candidate.read_bytes(), self.raw)
        with self.assertRaises(ValueError):
            br.rollback(plan["id"])

    def test_untrusted_source(self):
        for source in [
            b"import os\n" + self.raw,
            b"@f()\n" + self.raw,
            self.raw.replace(b"=item", b"=item()"),
            self.raw.replace(b"feature=", b"unknown="),
            self.raw.replace(b"part.Features", b"part.Other"),
        ]:
            with self.assertRaises(ValueError):
                br.rewrite(source, self.evidence, self.root)

    def test_reject_weak_evidence(self):
        for changes in (
            {"source": "dotnet-member"},
            {"installation_id": "stale"},
            {"parameters": [["args", "VAR_POSITIONAL"]]},
            {"parameters": [["self", "POSITIONAL_ONLY"]]},
            {"parameters": [["feature", "POSITIONAL_OR_KEYWORD"]]},
            {
                "parameters": [
                    ["feature", "POSITIONAL_ONLY"],
                    ["extra", "POSITIONAL_ONLY"],
                ]
            },
        ):
            with self.assertRaises(ValueError):
                br.rewrite(self.raw, {**self.evidence, **changes}, self.root)

    def test_stale_candidate(self):
        plan = br.prepare(self.source, self.proof, self.root)
        self.source.write_bytes(self.raw + b"\n")
        with self.assertRaises(ValueError):
            br.prepare(self.source, self.proof, self.root, plan["id"])
        self.source.write_bytes(self.raw)
        br.prepare(self.source, self.proof, self.root, plan["id"])
        path = br.directory() / plan["id"] / "candidate.py"
        path.write_bytes(b"edited")
        with self.assertRaises(ValueError):
            br.rollback(plan["id"])
        self.assertEqual(path.read_bytes(), b"edited")

    def test_case_only_keyword(self):
        self.evidence["parameters"] = [["Feature", "POSITIONAL_OR_KEYWORD"]]
        self.assertIn(
            b"CreateBlockFeatureBuilder(item)",
            br.rewrite(self.raw, self.evidence, self.root),
        )
