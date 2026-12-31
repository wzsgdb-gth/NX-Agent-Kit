import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, call

import acceptance
from catalog import Catalog


def reply(data):
    return SimpleNamespace(isError=False, structuredContent=data)


class Documentation(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "private installation"
        self.xml = self.root / "NXBIN/Managed/NXOpen.xml"
        self.hxx = self.root / "UGOPEN/NXOpen/Test.hxx"
        for path in (self.xml, self.hxx):
            path.parent.mkdir(parents=True)
        (self.root / "NXBIN/run_journal.exe").touch()
        self.xml.write_bytes(b'<doc><member name="M:NXOpen.TestBuilder"/></doc>')
        self.hxx.write_bytes(b"class TestBuilder; // class FalseBuilder;")
        self.index = Catalog(self.root, self.root / "db.sqlite")
        self.env = self.index.environment()
        self.info = self.index.rebuild()
        self.results = self.index.search("Builder")
        self.client = AsyncMock()

    async def inspect(self):
        self.client.call_tool.side_effect = [
            reply(self.env), reply(self.info), reply(self.results)
        ]
        return await acceptance.inspect_docs(self.client, self.root, "Builder")

    async def test_order_and_redacted_xml_and_hxx(self):
        result = await self.inspect()
        self.assertEqual(
            self.client.call_tool.await_args_list,
            [
                call("dev_environment", {}),
                call("dev_api_index", {}),
                call("dev_api_search", {"query": "Builder", "limit": 3}),
            ],
        )
        self.assertEqual(result["status"], "review")
        self.assertIs(result["environment_verified"], True)
        self.assertIs(result["runner"], True)
        self.assertEqual(result["verified_samples"], {"xml": 1, "hxx": 1})
        self.assertEqual(len(set(result["sample_ids"])), 2)
        for private in ("private installation", "NXOpen", "Test.hxx", "Builder"):
            self.assertNotIn(private, json.dumps(result))

    async def test_environment_must_match_before_rebuilding(self):
        for key, wrong in (
            ("runner", False),
            ("installation", str(self.root.parent)),
            ("source_scope", "other"),
            ("index_exists", True),
        ):
            with self.subTest(field=key):
                self.client.reset_mock()
                self.env = dict(self.index.environment(), index_exists=False)
                self.env[key] = wrong
                self.assertEqual((await self.inspect())["status"], "environment_mismatch")
                self.client.call_tool.assert_awaited_once_with("dev_environment", {})

    async def test_changed_local_sources(self):
        for path, data in (
            (self.hxx, b"// class TestBuilder;"),
            (self.xml, b'<doc><!-- <member name="M:NXOpen.TestBuilder"/> --></doc>'),
        ):
            original = path.read_bytes()
            path.write_bytes(data)
            self.assertEqual((await self.inspect())["status"], "source_mismatch")
            path.write_bytes(original)

    async def test_source_and_kind_must_belong_to_catalog(self):
        row = self.results["matches"][0]
        for update in (
            {"source": str(self.hxx)},
            {"source": "UGOPEN/NXOpen/../NXOpen/Test.hxx"},
            {"source": "outside/Test.hxx"},
            {"kind": "dotnet-member"},
            {"name": "FalseBuilder"},
            {"name": "Unrelated"},
        ):
            with self.subTest(change=update):
                self.results["matches"] = [dict(row, **update)]
                self.assertEqual((await self.inspect())["status"], "source_mismatch")

    async def test_no_matches_is_not_verified(self):
        self.results["matches"] = []
        self.assertEqual((await self.inspect())["status"], "no_match")
