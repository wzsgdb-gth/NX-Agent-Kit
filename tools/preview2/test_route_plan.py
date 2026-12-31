"""Offline intent and engine selection tests."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
if __package__:
    from . import route_plan
else:
    import sys
    sys.path.insert(0, str(HERE))
    import route_plan


def encode(data):
    return json.dumps(data).encode("utf-8")


def batch(*items):
    return encode({"protocol": "nxak.batch/1", "items": items})


class Routing(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE / "flange.json").read_bytes()
        self.part = json.loads(self.raw)
        self.inch = dict(self.part, request_id="inch", units="in",
                         params=dict(od=4, id=1, h=0.5, pcd=3, hole_d=0.25, count=6))

    def test_single(self):
        for intent, engine in (("preview", "foreground"), ("create", "background")):
            self.assertEqual(route_plan.resolve(self.raw, intent), {
                "intent": intent, "engine": engine, "request_ids": [self.part["request_id"]],
                "params_mm": [self.part["params"]]})

    def test_batch_in_order(self):
        result = route_plan.resolve(batch(self.inch, self.part), "create")
        self.assertEqual(result, {"intent": "create", "engine": "background",
                                  "request_ids": ["inch", self.part["request_id"]],
                                  "params_mm": [route_plan.resolve(encode(self.inch), "create")["params_mm"][0],
                                                self.part["params"]]})
        self.assertAlmostEqual(result["params_mm"][0]["od"], 101.6)
        self.assertEqual(result["params_mm"][0]["count"], 6)
        self.assertEqual(route_plan.resolve(batch(self.part), "create"),
                         route_plan.resolve(self.raw, "create"))

    def test_no_fallback(self):
        with patch.object(route_plan.prepare, "prepare", wraps=route_plan.prepare.prepare) as call:
            with self.assertRaises(ValueError):
                route_plan.resolve(batch(self.part), "preview")
            call.assert_not_called()
            raw = encode(self.inch)
            with self.assertRaises(ValueError):
                route_plan.resolve(raw, "preview")
            call.assert_called_once_with(raw, "foreground")
        with patch.object(route_plan.prepare, "prepare", side_effect=RuntimeError()) as call:
            with self.assertRaises(ValueError):
                route_plan.resolve(self.raw, "create")
            call.assert_called_once_with(self.raw, "background")

    def test_unknown_intent(self):
        for intent in ("", "auto", "foreground", "Preview", "create ", True, None, []):
            with self.subTest(intent=intent), self.assertRaises(ValueError):
                route_plan.resolve(self.raw, intent)

    def test_invalid_input_rejects_whole_route(self):
        invalid = dict(self.part, target=dict(kind="existing_part", revision=0))
        for raw in (self.raw.decode(), b"", b" " * 16384 + self.raw,
                    b'{"protocol":"nxak.plan/1","protocol":"nxak.batch/1","items":[]}',
                    batch(), batch(self.part, self.part), batch(self.inch, invalid), encode(invalid),
                    encode(dict(self.part, engine="background")), encode(dict(self.part, preview=False)),
                    encode(route_plan.prepare.prepare(self.raw, "foreground")),
                    encode(route_plan.resolve(self.raw, "create"))):
            for intent in ("preview", "create"):
                with self.subTest(raw=repr(raw)[:48], intent=intent), self.assertRaises(ValueError):
                    route_plan.resolve(raw, intent)


if __name__ == "__main__":
    unittest.main()
