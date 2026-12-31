"""Closed synthetic plate fixture. Check the four axes after PRT and STEP round trips."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_workbuddy_bores import Bore, close, edit, replace_once, require


class Pattern(Bore):
    probe = r"""
def bore_data(body):
    uf = NXOpen.UF.UFSession.GetUFSession()
    centers = set()
    for face in body.GetFaces():
        kind, p, axis, box, radius, angle, sign = uf.Modeling.AskFaceData(face.Tag)
        if kind == 22:
            continue
        if kind != 16 or sign != -1 or abs(radius-1) > 0.001 or abs(abs(axis[2])-1) > 1e-8:
            raise RuntimeError("unexpected bore surface")
        centers.add((round(p[0], 4), round(p[1], 4)))
    return dict(holes_xy=sorted(centers))
"""

    def __init__(self, linear):
        self.linear = linear
        self.kind = "linear_through" if linear else "circular_through"
        self.tool = "nx_pattern"
        self.dynamic = {self.tool, "nx_release", "nx_list_bodies"}

    def arguments(self, body):
        params = dict(type="linear", step=[4, 0, 0]) if self.linear else dict(type="circular", center=[10, 6, 0])
        return dict(count=4, operation="subtract", target=body["id"],
                    shape=dict(kind="cyl", d=2, h=7, origin=[4 if self.linear else 14, 6, -1]), **params)

    def journal(self, template):
        text = edit.journal(template)
        spec = "x=4, y=6, d=2, dx=4, dy=0" if self.linear else "x=10, y=6, d=2, pcd=8, start_angle=0"
        for marker in ('expected.get("kind") == "hole"', 'op="solid", kind="hole"', 'steps.append("hole")'):
            text = replace_once(text, marker, marker.replace('"hole"', repr(self.kind)))
        text = replace_once(text, "def cycle():", self.probe + "\ndef cycle():")
        text = replace_once(text, "x=10, y=6, d=4, depth=5, offset=0", spec + ", count=4")
        text = replace_once(text, "800 + 12 * math.pi", "800 + 32 * math.pi")
        text = replace_once(text, "[(7, 14)]", "[(10, 20)]")
        return replace_once(text, '        del row["id"]',
                            '        if drilled:\n            row.update(bore_data(list(part.Bodies)[0]))\n'
                            '        del row["id"]')

    def check(self, row, *_, blind=False):
        centers = ([[4, 6], [8, 6], [12, 6], [16, 6]] if self.linear else
                   [[6, 6], [10, 2], [10, 10], [14, 6]])
        require(not blind and row["holes_xy"] == centers
                and close(row["bounds_mm"], [0, 0, 0, 20, 12, 5], 0.005)
                and close([row["volume_mm3"], row["area_mm2"]], [1200-20*math.pi, 800+32*math.pi]),
                "wrong four-hole geometry")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--linear", action="store_true")
    args = parser.parse_args()
    print(json.dumps(Pattern(args.linear).run(args.package, args.root), allow_nan=False))
