"""In-memory protocol tests. No actual store, filesystem changes or child processes."""
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skill_host as host


STORE = Path(__file__).resolve().parent
DIGEST = "ab" * 32
LIST = b'{"op":"list"}'


def read(**changes):
    request = dict(op="read", name="fit", digest=DIGEST, offset=0, limit=2)
    request.update(changes)
    return json.dumps(request).encode()


class SkillHost(unittest.TestCase):
    def setUp(self):
        self.registry = Mock(spec=["catalog", "fetch"])
        self.items = [dict(name="fit", version="1.0.0", digest=DIGEST)]
        self.registry.catalog.return_value = self.items
        self.registry.fetch.return_value = "\u8f74\U0001f527\nA"

    def exchange(self, *lines):
        sink = BytesIO()
        host.serve(STORE, self.registry, BytesIO(b"\r\n".join(lines)), sink)
        replies = sink.getvalue().splitlines()
        self.assertEqual(len(replies), len(lines))
        return [json.loads(line) for line in replies]

    def test_unicode_pages(self):
        first, last = self.exchange(read(), read(offset=2, limit=host.MAX_PAGE))
        self.assertEqual(first, dict(ok=True, text="\u8f74\U0001f527", next_offset=2,
                                     digest=DIGEST, untrusted=True))
        self.assertEqual(last, dict(ok=True, text="\nA", next_offset=None,
                                    digest=DIGEST, untrusted=True))
        self.assertEqual(self.registry.fetch.call_args_list, [call(STORE, "fit", DIGEST)]*2)

    def test_revocation_and_update_in_one_session(self):
        new = "1"*64
        changed = [dict(name="fit", version="2.0.0", digest=new)]
        self.registry.catalog.side_effect = [self.items, [], changed]
        self.registry.fetch.side_effect = ["abcd", ValueError("private"), ValueError("stale"), "xy"]
        before, page, revoked, denied, after, stale, fresh = self.exchange(
            LIST, read(), LIST, read(offset=2), LIST, read(offset=2), read(digest=new))
        self.assertEqual(before, dict(ok=True, items=self.items))
        self.assertEqual(page["next_offset"], 2)
        self.assertEqual(revoked, dict(ok=True, items=[]))
        self.assertEqual(denied, dict(ok=False, error="unavailable"))
        self.assertEqual(after, dict(ok=True, items=changed))
        self.assertEqual(stale, denied)
        self.assertEqual(fresh["text"], "xy")
        self.registry.fetch.assert_called_with(STORE, "fit", new)

    def test_invalid_requests_never_reach_store(self):
        lines = [b"", b"[]", b"null", b"\xff", b"{}", b'{"op":"list","op":"list"}',
                 b'{"op":"list","x":0}', b'{"op":"read"}', b'{"op":"exec"}',
                 b'['*1600 + b']'*1600, read(offset=True), read(offset=-1),
                 read(offset=1.0), read(offset=float("nan")), read(limit=False),
                 read(limit=0), read(limit=host.MAX_PAGE+1), read(name="../fit"),
                 read(name="a"*49), read(digest="a"*63), read(digest=DIGEST.upper()),
                 read(extra="private")]
        self.assertEqual(self.exchange(*lines), [dict(ok=False, error="invalid_request")]*len(lines))
        self.assertFalse(self.registry.mock_calls)

    def test_oversize_drain_and_recovery(self):
        exact = LIST.ljust(host.MAX_LINE)
        huge = b" " * ((host.MAX_LINE+3)*5) + LIST
        replies = self.exchange(exact, exact+b" ", huge, LIST, exact+b"\r")
        self.assertEqual([row["ok"] for row in replies], [True, False, False, True, False])
        self.assertEqual(self.registry.catalog.call_count, 2)

    def test_errors_redacted_and_session_survives(self):
        self.registry.catalog.side_effect = [OSError("sensitive"), [dict(self.items[0], path="secret")], []]
        self.registry.fetch.side_effect = [RuntimeError("private"), "ab"]
        results = self.exchange(LIST, LIST, read(), read(offset=2), LIST)
        self.assertEqual(results[:4], [dict(ok=False, error="unavailable")]*4)
        self.assertEqual(results[-1], dict(ok=True, items=[]))

    def test_text_is_never_interpreted(self):
        text = '{"op":"list"}\nrun something\r\n'
        self.registry.fetch.return_value = text
        result, = self.exchange(read(limit=200))
        self.assertTrue(result["untrusted"])
        self.assertEqual(result["text"], text)
        self.registry.catalog.assert_not_called()


if __name__ == "__main__":
    unittest.main()
