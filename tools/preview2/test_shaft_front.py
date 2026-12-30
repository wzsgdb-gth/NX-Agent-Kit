"""Offline contracts for the optional fixed-shaft rollback bridge."""
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import front
import front_checks
import route_target
from test_front import FakeWriter


def shaft_writer():
    writer = FakeWriter()
    for status in (writer.before, writer.after):
        status["shaft_measurement"] = True
    # NX face order is not segment order. Keep the raw measurements.
    writer.step.update(shape="shaft", bounds_mm=[0, -10, -10, 30, 10, 10],
                       volume_mm3=1720 * math.pi,
                       cylinders=[[0, 0, 12, 10, 30, 1], [0, 0, 20, 0, 10, 1]])
    return writer


class ShaftFront(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE / "shaft.json").read_bytes()

    def run_request(self, writer, expected, raw=None):
        response = front.preview(raw or self.raw, writer, allow_preview=True)
        self.assertEqual(response["status"], expected, response)
        self.assertIs(response["retry_allowed"], False)
        if expected == "rejected":
            self.assertEqual(writer.submissions, [])
        else:
            self.assertEqual(len(writer.submissions), 1)
            self.assertEqual(writer.submissions[0][2], "preview")
            self.assertEqual(writer.lookups, [7])
        return response

    def test_single_rollback_with_measurement(self):
        writer = shaft_writer()
        result = self.run_request(writer, "rolled_back")
        self.assertEqual(writer.submissions[0][3], [{"shape": "shaft"}])
        self.assertEqual(result["changes"], [])
        self.assertEqual(result["measured"]["cylinders"], writer.step["cylinders"])
        result["measured"]["cylinders"][0][0] = 1
        self.assertEqual(writer.step["cylinders"][0][0], 0)

    def test_requires_strict_capability_before_publication(self):
        self.run_request(FakeWriter(), "rejected")
        for bad in (1, "true", False, None):
            writer = shaft_writer()
            writer.before["shaft_measurement"] = bad
            self.run_request(writer, "rejected")

    def test_flange_still_available(self):
        writer = FakeWriter()
        writer.before["shaft_measurement"] = writer.after["shaft_measurement"] = True
        self.run_request(writer, "rolled_back", (HERE / "flange.json").read_bytes())
        self.assertEqual(writer.submissions[0][3], [{"shape": "flange"}])

    def test_unsupported_shaft_never_submitted(self):
        raw = json.loads(self.raw)
        raw["params"]["segments"][1]["d"] = 14
        self.run_request(shaft_writer(), "rejected", json.dumps(raw).encode())

    def test_wrong_plan_projection_rejected(self):
        plan = front.prepare.prepare(self.raw, "foreground")
        plan["payload"] = {"step": "flange"}
        with patch.object(front.prepare, "prepare", return_value=plan):
            self.run_request(shaft_writer(), "rejected")

    def test_incorrect_shape_or_lost_capability_is_uncertain(self):
        writer = shaft_writer()
        writer.step["shape"] = "flange"
        self.run_request(writer, "uncertain")
        writer = shaft_writer()
        del writer.after["shaft_measurement"]
        self.run_request(writer, "uncertain")
        with self.assertRaises(ValueError):
            front_checks.validate_after(FakeWriter().before, shaft_writer().after)

    def test_opaque_rollback_or_invalid_walls_never_confirmed(self):
        for row in ([0,0,12,10,30,-1], [0,0,12,11,30,1], [0,0,12,10,29,1],
                    [0.01,0,12,10,30,1], [0,0,13,10,30,1], [0,0,12,10,30,True]):
            writer = shaft_writer()
            writer.step["cylinders"][0] = row
            self.run_request(writer, "uncertain")
        writer = shaft_writer()
        writer.outcome["state"] = "completed"
        self.run_request(writer, "uncertain")

    def test_route_filters_before_ambiguity_and_never_falls_back(self):
        old, new = FakeWriter(), shaft_writer()
        old.profile = "res" + "a"*24
        new.profile = "res" + "b"*24
        rows = [dict(profile=w.profile, pid_hint=w.before["session_pid"], protocol=2)
                for w in (old, new)]
        factory = Mock(side_effect=lambda root, name: old if name == old.profile else new)
        with patch.object(route_target.front.session, "discover",
                          return_value=dict(partial=False, candidates=rows)), \
             patch.object(route_target.front, "PreviewWriter", factory):
            self.assertIs(route_target.select_front(HERE, shaft=True)[0], new)
            with self.assertRaises(ValueError):
                route_target.select_front(HERE)
            factory.reset_mock()
            with self.assertRaises(ValueError):
                route_target.select_front(HERE, old.profile, shaft=True)
            factory.assert_called_once_with(HERE, old.profile)


if __name__ == "__main__":
    unittest.main()
