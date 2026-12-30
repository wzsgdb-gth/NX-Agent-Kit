"""Repository-only regression against the existing engines. No session or NX calls."""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "v2")]
from p9 import client
import background_shapes
from prepare import prepare


class AdapterParity(unittest.TestCase):
    def test_p9_preview_line(self):
        front = prepare((HERE / "flange.json").read_bytes(), "foreground")
        line = front["payload"]["step"]
        self.assertEqual(client.plan("preview", [{"shape": line}]), ["flange"])
        self.assertIn("single_preview_step", front["requirements"])

    def test_background_recipe(self):
        request = json.loads((HERE / "flange.json").read_bytes())
        for count in range(2, 33):
            with self.subTest(count=count):
                request["params"].update(count=count, hole_d=4)
                result = prepare(json.dumps(request).encode(), "background")
                job, holes, volume = background_shapes.recipe(result["payload"])
                self.assertEqual(job["kind"], "tube")
                blank, bore, *cuts = result["steps"]
                self.assertEqual(job["params"]["od"], blank["diameter_mm"])
                self.assertEqual(job["params"]["id"], bore["diameter_mm"])
                self.assertEqual(job["params"]["h"], blank["height_mm"])
                self.assertAlmostEqual(volume, result["plan"]["expected"]["volume_mm3"], places=7)
                self.assertEqual(len(holes), count)
                for hole, cut in zip(holes, cuts, strict=True):
                    self.assertAlmostEqual(hole["x"], cut["origin_mm"][0])
                    self.assertAlmostEqual(hole["y"], cut["origin_mm"][1])
                    self.assertEqual(hole["d"], cut["diameter_mm"])
                    self.assertEqual(hole["depth"], cut["height_mm"])


if __name__ == "__main__":
    unittest.main()
