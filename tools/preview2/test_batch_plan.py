"""Standard-library tests for the isolated 03.4 batch decoder."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import call, patch

if __package__:
    from . import batch_plan
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import batch_plan


def request(key="flange-80"):
    return dict(protocol="nxak.plan/1", request_id=key, operation="flange",
                target=dict(kind="new_part", revision=0), units="mm",
                params=dict(od=80, id=30, h=10, pcd=60, hole_d=8, count=4),
                scope="validate", preview=True)


def batch(items, **changes):
    envelope = {"protocol": "nxak.batch/1", "items": items}
    envelope.update(changes)
    return json.dumps(envelope).encode()


class BatchPlan(unittest.TestCase):
    def test_preserves_original_units_order_and_fields(self):
        first = request("z")
        second = request("a")
        second["units"] = "in"
        rows = batch_plan.decode(batch([first, second]))
        self.assertEqual([json.loads(raw) for raw in rows], [first, second])
        self.assertEqual(rows[0], json.dumps(first, sort_keys=True, separators=(",", ":")).encode())
        self.assertEqual(rows, batch_plan.decode(batch([dict(reversed(list(first.items()))), second])))

    def test_background_preflight_per_item(self):
        items = [request(str(i)) for i in range(12)]
        with patch.object(batch_plan.prepare, "prepare", wraps=batch_plan.prepare.prepare) as check:
            rows = batch_plan.decode(batch(items))
        self.assertEqual(len(rows), 12)
        self.assertEqual(check.call_args_list, [call(raw, "background") for raw in rows])

    def test_exact_size_limit(self):
        raw = batch([request()]).ljust(16384, b" ")
        self.assertEqual(len(batch_plan.decode(raw)), 1)
        with self.assertRaises(ValueError):
            batch_plan.decode(raw + b" ")

    def test_bad_envelope(self):
        for raw in (batch([]), batch([request(str(i)) for i in range(13)]),
                    batch("wrong"), batch(None), batch([request()], protocol="nxak.batch/2"),
                    batch([request()], execute=True), b'{"items":[]}', b"[]"):
            with self.subTest(raw=raw[:40]), self.assertRaises(ValueError):
                batch_plan.decode(raw)

    def test_reject_duplicate_ids(self):
        second = request()
        second["params"]["od"] = 100
        with self.assertRaises(ValueError):
            batch_plan.decode(batch([request(), second]))

    def test_reject_bad_last_item(self):
        for item in (None, [], request(""), dict(request("b"), preview=False),
                     dict(request("b"), authorized=True),
                     dict(request("b"), params=dict(request()["params"], count=32)),
                     dict(request("b"), units="cm"), dict(request("b"), request_id=[])):
            with self.subTest(item=item), self.assertRaises(ValueError):
                batch_plan.decode(batch([request(), item]))

    def test_strict_json(self):
        raw = batch([request()])
        for bad in (raw.decode(), bytearray(raw), b"\xef\xbb\xbf"+raw, b"\xff", raw+raw,
                    raw.replace(b'"od": 80', b'"od": 80, "od": 80'),
                    raw.replace(b'"od": 80', b'"od": 1e999')):
            with self.assertRaises(ValueError):
                batch_plan.decode(bad)

    def test_adapter_error_maps_to_value_error(self):
        with patch.object(batch_plan.prepare, "prepare", side_effect=RuntimeError("unexpected")):
            with self.assertRaises(ValueError):
                batch_plan.decode(batch([request()]))


if __name__ == "__main__":
    unittest.main()
