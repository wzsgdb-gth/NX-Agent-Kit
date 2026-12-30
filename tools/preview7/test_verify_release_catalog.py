"""Offline checks for the developer-only V1 listing client."""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, call

import verify_release_catalog as discover


def page(names, cursor=None):
    tools = [SimpleNamespace(name=name, inputSchema={"properties": {}}, description="omit")
             for name in names]
    return SimpleNamespace(tools=tools, nextCursor=cursor)


def client(*pages):
    return SimpleNamespace(initialize=AsyncMock(), list_tools=AsyncMock(side_effect=pages))


class ReleaseDiscovery(IsolatedAsyncioTestCase):
    async def test_read_every_page_without_invoking_tools(self):
        server = client(page(["b"], "second"), page(["a"]))
        result = await discover.collect(server, {"a", "b"})
        server.initialize.assert_awaited_once_with()
        self.assertEqual(server.list_tools.await_args_list, [call(cursor=None), call(cursor="second")])
        self.assertEqual(result, {"tools": [{"name": n, "inputSchema": {"properties": {}}}
                                            for n in ("a", "b")]})

    async def test_incomplete_extra_duplicate_and_repeated_cursor(self):
        for pages in ([page(["a"])], [page(["a", "b", "c"])],
                      [page(["a"], "more"), page(["a", "b"])],
                      [page([], "more"), page([], "more")], [page(["a", "b"], "")]):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                await discover.collect(client(*pages), {"a", "b"})

    def test_allowlist_is_explicit(self):
        for invalid in ('{}', '{"tools":[]}', '{"tools":["a","a"]}',
                        '{"tools":["a"],"tools":["b"]}', '{"tools":["a path"]}'):
            with self.subTest(raw=invalid), self.assertRaises(ValueError):
                discover.allowlist(invalid)
