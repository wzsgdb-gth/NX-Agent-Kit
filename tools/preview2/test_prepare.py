"""Offline Preview 03.2 adapter preparation tests. No NX environment needed."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import plan
import prepare


ENGINES = ("foreground", "background")


def encode(data):
    return json.dumps(data, allow_nan=False, separators=(",", ":")).encode("utf8")


class Prepare(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE / "flange.json").read_bytes()
        for path in ("socket.create_connection", "subprocess.run", "subprocess.Popen",
                     "os.system", "os.startfile" if sys.platform == "win32" else "os.fork"):
            self.enterContext(patch(path, side_effect=AssertionError("dry run must stay offline")))

    def check(self, raw, engine, error=None):
        result = prepare.prepare(raw, engine)
        self.assertIsInstance(result, dict)
        encode(result)
        self.assertEqual(result["protocol"], "nxak.prepare/1")
        self.assertIs(result["authorized"], False)
        self.assertIs(result["retry_allowed"], False)
        self.assertEqual(result["changes"], [])
        self.assertIsNone(result["measured"])
        self.assertEqual(result["error"], error)
        self.assertIn("request_id", result)
        self.assertIn("engine", result)
        validated = plan.evaluate(raw)
        if engine in ENGINES:
            self.assertEqual(result["engine"], engine)
            self.assertEqual(result["request_id"], validated["request_id"])
        if error is not None:
            self.assertEqual(result["status"], "rejected")
            self.assertIsNone(result["plan"])
            self.assertIsNone(result["payload"])
            self.assertEqual(result["steps"], [])
            self.assertEqual(result["requirements"], [])
        else:
            self.assertEqual(result["status"], "prepared")
            self.assertEqual(result["plan"], validated["plan"])
            self.assertIsInstance(result["steps"], list)
            required = result["requirements"]
            self.assertIn("explicit_write_grant", required)
            self.assertIn("new_empty_mm_part", required)
            if engine == "foreground":
                self.assertIn("single_preview_step", required)
                self.assertNotIn("reopen_and_measure", required)
            else:
                self.assertIn("reopen_and_measure", required)
                self.assertNotIn("single_preview_step", required)
            params = result["plan"]["params"]
            self.assertEqual(len(result["steps"]), params["count"] + 2)
            self.assertEqual(result["payload"], {"step": "flange"} if engine == "foreground"
                             else {"shape": "flange", "params": params})
        return result

    def test_same_geometry_only_payload_changes(self):
        front = self.check(self.raw, "foreground")
        back = self.check(self.raw, "background")
        self.assertEqual(front["plan"], back["plan"])
        self.assertEqual(front["steps"], back["steps"])
        self.assertNotEqual(front["payload"], back["payload"])

    def test_repeat_prepare_is_deterministic_without_shared_state(self):
        for engine in ENGINES:
            first = self.check(self.raw, engine)
            pristine = encode(first)
            first["steps"].clear()
            first["plan"]["params"]["od"] = -1
            first["payload"].clear()
            self.assertEqual(encode(self.check(self.raw, engine)), pristine)

    def test_prepared_or_validated_receipts_never_become_requests(self):
        validated = plan.evaluate(self.raw)
        for source in ENGINES:
            result = self.check(self.raw, source)
            for item in (result, result["plan"], result["payload"], validated):
                for target in ENGINES:
                    with self.subTest(source=source, target=target):
                        self.check(encode(item), target, "invalid_request")

    def test_no_embedded_engine_or_permission_override(self):
        for extra in ({"engine": "foreground"}, {"mode": "background"},
                      {"channel": "background"}, {"authorized": True},
                      {"scope": "execute"}, {"preview": False}, {"retry_allowed": True}):
            for engine in ENGINES:
                with self.subTest(engine=engine, extra=extra):
                    self.check(encode({**json.loads(self.raw), **extra}), engine, "invalid_request")

    def test_unknown_engine_has_no_default(self):
        for engine in ("auto", "FOREGROUND", "background ", "", None, True, ["background"]):
            with self.subTest(engine=engine):
                self.check(self.raw, engine, "invalid_engine")

    def test_each_parameter_outside_fixed_template_fails_without_fallback(self):
        for key, value in (("od", 82), ("id", 28), ("h", 11), ("pcd", 61),
                           ("hole_d", 7), ("count", 6)):
            with self.subTest(key=key):
                data = json.loads(self.raw)
                data["params"][key] = value
                raw = encode(data)
                self.check(raw, "foreground", "unsupported_geometry")
                self.check(raw, "background")

    def test_metric_payload_from_inches(self):
        data = json.loads(self.raw)
        data.update(request_id="inch-test", units="in",
                    params=dict(od=4, id=1, h=0.5, pcd=3, hole_d=0.25, count=6))
        raw = encode(data)
        result = self.check(raw, "background")
        self.assertAlmostEqual(result["payload"]["params"]["od"], 101.6)
        self.assertEqual(result["payload"]["params"]["count"], 6)
        self.check(raw, "foreground", "unsupported_geometry")

    def test_preserve_validation_errors_before_adapter_selection(self):
        data = json.loads(self.raw)
        data["params"]["count"] = True
        for raw in (b"", b"\xff", b"[" * 1500, b'{"x":0,"x":1}', b"x"*16385,
                    encode(data), encode(dict(data, request_id=".."))):
            error = plan.evaluate(raw)["error"]
            self.assertIsNotNone(error)
            for engine in ENGINES:
                with self.subTest(raw=raw[:32], engine=engine):
                    self.check(raw, engine, error)


if __name__ == "__main__":
    unittest.main()
