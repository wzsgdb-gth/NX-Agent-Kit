"""Mock discovery and heartbeats only; no local grant or NX installation needed."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

if __package__:
    from . import route_target
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import route_target


A, B = "res" + "a"*24, "res" + "b"*24
ROOT = Path("test-root")


def entry(name=A, pid=91):
    return dict(profile=name, pid_hint=pid, protocol=2)


def ready(pid=91):
    return dict(connected=True, work_part=True, session_pid=pid, work_part_tag="320",
                writer="p9-v2", seq=0, locked=False, remaining=150, bodies=0,
                undo=False, preview_only=True, hole_measurement=True)


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.found = dict(partial=False, candidates=[entry()])
        discover = patch.object(route_target.front.session, "discover", return_value=self.found)
        writer = patch.object(route_target.front, "PreviewWriter")
        self.discover = discover.start()
        self.factory = writer.start()
        self.addCleanup(discover.stop)
        self.addCleanup(writer.stop)
        self.writer = self.factory.return_value
        self.status = self.writer.status.return_value = ready()

    def reject(self, profile=None):
        with self.assertRaises(ValueError):
            route_target.select_front(ROOT, profile)

    def test_unique(self):
        writer, status = route_target.select_front(ROOT, None)
        self.assertIs(writer, self.writer)
        self.assertIs(status, self.status)
        self.discover.assert_called_once_with(ROOT)
        self.factory.assert_called_once_with(ROOT, A)
        self.assertEqual(writer.method_calls, [call.status()])

    def test_preview_key_checked_before_discovery(self):
        for key in ("", False, 1, b"a"*64, "a"*63, "a"*65, "A"*64, "g"*64, "a"*64+"\n"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                route_target.select_front(ROOT, A, preview_key=key)
        self.discover.assert_not_called()
        self.factory.assert_not_called()

    def test_pin_before_first_status_for_each_candidate(self):
        key = "a1"*32
        self.found["candidates"].insert(0, entry(B, 92))
        stale = Mock()
        self.factory.side_effect = [stale, self.writer]

        def heartbeat(candidate):
            self.assertEqual(candidate.expected_preview_key, key)
            if candidate is stale:
                raise ValueError("preview_key_mismatch")
            return dict(ready(), shaft_measurement=True)

        stale.status.side_effect = lambda: heartbeat(stale)
        self.writer.status.side_effect = lambda: heartbeat(self.writer)
        writer, status = route_target.select_front(ROOT, shaft=True, preview_key=key)
        self.assertIs(writer, self.writer)
        self.assertEqual(status, dict(ready(), shaft_measurement=True))
        stale.status.assert_called_once_with()
        self.writer.status.assert_called_once_with()

    def test_explicit_only(self):
        self.found["candidates"].insert(0, entry(B, 92))
        self.assertIs(route_target.select_front(ROOT, A)[0], self.writer)
        self.factory.assert_called_once_with(ROOT, A)
        self.writer.status.side_effect = OSError()
        self.reject(A)
        self.assertEqual(self.factory.call_args_list, [call(ROOT, A)]*2)

    def test_no_fallback(self):
        self.reject(B)
        self.reject("")
        self.found["candidates"].append(entry())
        self.reject(A)
        self.found["candidates"] = []
        self.reject()
        self.factory.assert_not_called()

    def test_partial(self):
        for flag in (True, 0, None):
            self.found["partial"] = flag
            self.reject()
            self.reject(A)
        self.factory.assert_not_called()

    def test_bad_metadata(self):
        for patch_fields in (dict(protocol=1), dict(protocol=2.0), dict(pid_hint=True),
                             dict(profile="../target"), dict(pid_hint=0)):
            self.found["candidates"] = [{**entry(), **patch_fields}]
            self.reject()
        self.factory.assert_not_called()

    def test_status_rejected(self):
        for patch_fields in (dict(session_pid=92), dict(hole_measurement=False), dict(preview_only=False), dict(locked=True),
                             dict(remaining=0), dict(bodies=1), dict(writer="p9-v1")):
            self.writer.status.return_value = {**ready(), **patch_fields}
            self.reject()

    def test_ambiguous(self):
        self.found["candidates"].append(entry(B, 92))
        other = Mock()
        other.status.return_value = ready(92)
        self.factory.side_effect = [self.writer, other]
        self.reject()

    def test_stale_then_live(self):
        self.found["candidates"].insert(0, entry(B, 92))
        self.factory.side_effect = [OSError(), self.writer]
        self.assertIs(route_target.select_front(ROOT, None)[0], self.writer)

    def test_discovery_failure(self):
        self.discover.side_effect = OSError()
        self.reject()
        self.factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
