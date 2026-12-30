"""Preview 03.1 validation-only flange plans, no NX process or live session."""
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan


def request(**updates):
    return dict({
        "protocol": "nxak.plan/1", "request_id": "demo-1", "operation": "flange",
        "target": {"kind": "new_part", "revision": 0}, "units": "mm",
        "params": {"od": 80, "id": 30, "h": 10, "pcd": 60, "hole_d": 8, "count": 4},
        "scope": "validate", "preview": True,
    }, **updates)


def encode(obj):
    return json.dumps(obj, separators=(",", ":")).encode("utf8")


class Plan(unittest.TestCase):
    def setUp(self):
        for function in ("subprocess.Popen", "subprocess.run", "os.system",
                         "socket.create_connection"):
            self.enterContext(patch(function, side_effect=AssertionError("offline validation only")))

    def evaluate(self, raw, ok):
        out = plan.evaluate(raw)
        self.assertIsInstance(out, dict)
        json.dumps(out, allow_nan=False)
        self.assertEqual(out["status"], "validated" if ok else "rejected")
        self.assertIs(out["authorized"], False)
        self.assertEqual(out["changes"], [])
        self.assertIsNone(out["measured"])
        if ok:
            self.assertIsNone(out["error"])
            self.assertEqual(out["plan"]["units"], "mm")
        else:
            self.assertIsNone(out["plan"])
            self.assertIsInstance(out["error"], str)
            self.assertTrue(out["error"].strip())
        return out["plan"]

    def invalid(self, obj):
        self.evaluate(encode(obj), False)

    def test_reference_flange(self):
        raw = encode(request())
        result = self.evaluate(raw, True)
        self.assertEqual(result, self.evaluate(raw, True))
        self.assertEqual(result["params"], request()["params"])
        expected = result["expected"]
        self.assertEqual(expected["size_mm"], [80, 80, 10])
        self.assertAlmostEqual(expected["volume_mm3"], math.pi * 13110, places=5)
        centers = expected["hole_centers_mm"]
        self.assertEqual(len(centers), 4)
        for xy, ref in zip(centers, [(30, 0), (0, 30), (-30, 0), (0, -30)]):
            self.assertEqual(len(xy), 2)
            for value, wanted in zip(xy, ref):
                self.assertAlmostEqual(value, wanted, places=6)

    def test_inches_convert_lengths_once(self):
        dims = dict(od=4, id=1, h=0.5, pcd=3, hole_d=0.25, count=6)
        result = self.evaluate(encode(request(units="in", params=dims)), True)
        self.assertIs(type(result["params"]["count"]), int)
        self.assertEqual(result["params"]["count"], 6)
        for key in ("od", "id", "h", "pcd", "hole_d"):
            self.assertAlmostEqual(result["params"][key], dims[key] * 25.4)
        expected = result["expected"]
        volume = math.pi * (4**2 - 1 - 6 * 0.25**2) * 0.5 / 4
        self.assertTrue(math.isclose(expected["volume_mm3"], volume * 25.4**3,
                                     rel_tol=1e-9))
        self.assertEqual(len(expected["hole_centers_mm"]), 6)
        for x, y in expected["hole_centers_mm"]:
            self.assertAlmostEqual(math.hypot(x, y), 38.1, places=6)

    def test_reject_missing_fields(self):
        for path in (None, "params", "target"):
            for field in (request() if path is None else request()[path]):
                with self.subTest(path=path, field=field):
                    req = request()
                    del (req if path is None else req[path])[field]
                    self.invalid(req)

    def test_reject_authorization_and_routing_fields(self):
        for overrides in (dict(scope="execute"), dict(scope="write"), dict(preview=False),
                          dict(preview=1), dict(preview="true"), dict(authorized=True),
                          dict(channel="background"), dict(mode="foreground"),
                          dict(path="new.prt"), dict(expected={}), dict(token="key"),
                          dict(operation="save"), dict(protocol="nxak.plan/2"),
                          dict(units="cm"), dict(units="MM"), dict(params=[]), dict(target=None)):
            with self.subTest(fields=overrides):
                self.invalid(request(**overrides))

    def test_reject_nested_fields(self):
        for revision in (False, True, 1, -1, 0.0, "0", None):
            with self.subTest(revision=revision):
                self.invalid(request(target=dict(kind="new_part", revision=revision)))
        self.invalid(request(target=dict(kind="current_part", revision=0)))
        self.invalid(request(target=dict(kind="new_part", revision=0, path="target.prt")))
        self.invalid(request(params=dict(request()["params"], command="save")))

    def test_request_id(self):
        for value in ("A", "0", "z.Z_0-2", "A" * 64):
            self.evaluate(encode(request(request_id=value)), True)
        for value in (0, None, "", "a"*65, "_a", ".a", "-a", "a/1", "a b", "a\n", "零件"):
            with self.subTest(value=value):
                self.invalid(request(request_id=value))

    def test_bad_json(self):
        good = encode(request())
        for raw in (b"", b"{", b"[]", b"1", b"null", good + b"{}", b"\xff", good + b"\0",
                    b"[" * 1500 + b"]" * 1500,
                    good.replace(b'"h":10', b'"h":2,"h":10'),
                    good.replace(b'"revision":0', b'"revision":0,"revision":0'),
                    good.replace(b'"preview":true', b'"preview":false,"preview":true'),
                    *(good.replace(b'"h":10', b'"h":' + x) for x in
                      (b'NaN', b'Infinity', b'-Infinity', b'1e999', b'9'*5000))):
            with self.subTest(raw=raw[:72]):
                self.evaluate(raw, False)

    def test_dimensions(self):
        for key in ("od", "id", "h", "pcd", "hole_d"):
            for value in (True, None, -1, 0, "10", 0.00001, 1000001):
                with self.subTest(key=key, value=value):
                    req = request()
                    req["params"][key] = value
                    self.invalid(req)
        for count in (True, 1, 33, -4, 4.0, "4", None):
            with self.subTest(count=count):
                self.invalid(request(params=dict(request()["params"], count=count)))

    def test_hole_clearances(self):
        for overrides in (dict(id=52), dict(id=80), dict(pcd=72), dict(pcd=74),
                          dict(count=32), dict(od=100, pcd=60, hole_d=12, count=16)):
            with self.subTest(overrides=overrides):
                self.invalid(request(params=dict(request()["params"], **overrides)))


if __name__ == "__main__":
    unittest.main()
