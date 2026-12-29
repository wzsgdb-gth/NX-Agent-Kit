import asyncio
import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import adapt
from serve import create

PATH = "Features.CreateExtrudeBuilder"
NAME = "M:NXOpen.Features.FeatureCollection.CreateExtrudeBuilder"


class Diagnostics(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "NX新"
        self.old = self.root.parent / "NX旧"
        for root in (self.root, self.old):
            (root / "NXBIN/Managed").mkdir(parents=True)
            (root / "NXBIN/ugraf.exe").touch()
        self.live = {
            "installation_id": adapt.identifier(self.root),
            "work_part": True,
            "members_present": {PATH: False},
        }
        self.enterContext(
            patch.object(adapt, "query", return_value={"result": self.live})
        )

    def xml(self, root, *ids):
        doc = root / "NXBIN/Managed/NXOpen.xml"
        doc.write_text(
            "<doc>" + "".join('<member name="' + i + '"/>' for i in ids) + "</doc>"
        )
        return doc

    def compare(self):
        return adapt.report(self.root, True, "sketch", self.old)["api_diagnostics"][
            "members"
        ][PATH]

    def test_overload_and_missing(self):
        self.xml(
            self.root,
            NAME + "(NXOpen.Body)",
            NAME + "(NXOpen.Body)",
            NAME + "Extra",
            NAME.replace("NXOpen.", "Other."),
        )
        self.xml(self.old, NAME + "(NXOpen.Face)")
        row = self.compare()
        self.assertEqual(row["delta"], "different_ids")
        self.assertEqual(row["target_only"], [NAME + "(NXOpen.Body)"])
        self.assertEqual(row["reference_only"], [NAME + "(NXOpen.Face)"])
        self.assertEqual(row["python"], "missing")
        self.assertEqual(row["next"], "check_python_binding")
        self.assertNotIn(
            "sketch", adapt.report(self.root, True, "sketch")["candidate_roles"]
        )

    def test_undetermined(self):
        self.xml(self.old, NAME)
        self.assertEqual(self.compare()["delta"], "inconclusive")
        file = self.xml(self.root, "T:NXOpen.Test")
        self.assertEqual(self.compare()["delta"], "inconclusive")
        for text in ("<bad", "<!DOCTYPE doc><doc/>"):
            file.write_text(text)
            self.assertEqual(self.compare()["delta"], "inconclusive")
            self.assertEqual(
                adapt.report(self.root, True, "sketch")["api_diagnostics"][
                    "target_xml"
                ],
                "incomplete",
            )

    def test_probe_states(self):
        self.live["members_present"][PATH] = None
        self.assertEqual(self.compare()["python"], "unknown")
        self.live["members_present"][PATH] = True
        self.assertEqual(self.compare()["python"], "present")
        self.live["work_part"] = False
        self.assertEqual(self.compare()["python"], "no_work_part")
        self.live["installation_id"] = "other"
        self.assertEqual(self.compare()["python"], "installation_mismatch")

    def test_unchanged_and_no_matches(self):
        for root in (self.root, self.old):
            self.xml(root, NAME)
        rows = adapt.report(self.root, False, "sketch", self.old)["api_diagnostics"][
            "members"
        ]
        self.assertEqual(rows[PATH]["delta"], "same_ids")
        self.assertEqual(rows[PATH]["python"], "not_requested")
        self.assertEqual(rows[adapt.REQUIRED["sketch"][1]]["delta"], "no_matches")

    def test_mcp(self):
        self.xml(self.root, NAME)
        server = create("adapt", self.root, None)
        with patch.object(adapt, "query", side_effect=OSError):
            data = asyncio.run(
                server.call_tool("nx_live_capabilities", {"diagnose_role": "sketch"})
            )[1]
        row = data["api_diagnostics"]["members"][PATH]
        self.assertEqual(row["python"], "unavailable")
        self.assertEqual(row["dotnet_matches"], 1)
        self.assertNotIn("api_diagnostics", adapt.report(self.root, True))

    def test_cli(self):
        buf = io.StringIO()
        with (
            patch(
                "sys.argv",
                [
                    "adapt.py",
                    "--root",
                    str(self.root),
                    "--diagnose-api",
                    "sketch",
                    "--compare-root",
                    str(self.old),
                ],
            ),
            contextlib.redirect_stdout(buf),
        ):
            adapt.main()
        self.assertNotIn(str(self.root.parent), buf.getvalue())
        self.assertEqual(
            json.loads(buf.getvalue())["api_diagnostics"]["reference_xml"], "no_xml"
        )
        with self.assertRaises(ValueError):
            adapt.report(self.root, False, "model", self.root)
        with self.assertRaises(ValueError):
            adapt.report(self.root, False, "model", self.root / "unknown")

    def test_examples_bounded(self):
        self.xml(
            self.root, *(NAME + "(" + ("a" * 200) + str(i) + ")" for i in range(9))
        )
        row = self.compare()
        self.assertEqual(row["dotnet_matches"], 9)
        self.assertEqual(len(row["examples"]), 2)
        self.assertEqual(len(row["examples"][0]), 180)
