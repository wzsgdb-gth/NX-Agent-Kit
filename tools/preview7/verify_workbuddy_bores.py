"""Two fixed, coaxial cuts in the private WorkBuddy edit harness.

One new background NX process and one independent STEP importer per case.
There is no caller-selected file, task or listener. Dimensions are in mm.
"""
import argparse
import asyncio
import json
import math
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_file_cycle as cycle
import verify_step_roundtrip as step
import verify_workbuddy_edit as edit
from verify_workbuddy import call, require

KINDS = ("counterbore", "countersink")


# Shared by the two embedded NX Journals. Circumference survives edges split
# across a STEP seam. Group by surface and elevation, counting each edge once.
PROBE = r"""
def bore_data(body):
    import math
    uf = NXOpen.UF.UFSession.GetUFSession()
    groups = {}
    planes = []
    for face in body.GetFaces():
        kind, p, axis, box, radius, angle, sign = uf.Modeling.AskFaceData(face.Tag)
        if kind == 22:
            if abs(abs(axis[2]) - 1) < 1e-8:
                planes.append(p[2])
            continue
        if kind not in (16, 17) or max(abs(axis[0]), abs(axis[1]), abs(abs(axis[2])-1)) > 1e-8:
            raise RuntimeError("unexpected non-axial surface")
        if max(abs(p[0]-10), abs(p[1]-6)) > 0.001:
            raise RuntimeError("wrong bore axis")
        if kind == 16 and sign != -1:
            raise RuntimeError("expected an internal cylindrical face")
        group = groups.setdefault((kind, round(radius, 5) if kind == 16 else 0), {})
        for edge in face.GetEdges():
            if edge.SolidEdgeType != NXOpen.Edge.EdgeType.Circular:
                continue
            bounds = uf.ModlGeneral.AskBoundingBox(edge.Tag)
            if abs(bounds[5]-bounds[2]) > 0.01:
                raise RuntimeError("expected a horizontal rim")
            z = round((bounds[2]+bounds[5])/2, 5)
            group.setdefault(z, {})[edge.Tag] = edge.GetLength()
    surfaces = []
    for (kind, radius), levels in sorted(groups.items()):
        rims = [[z, sum(edges.values()) / math.pi] for z, edges in sorted(levels.items())]
        surfaces.append(dict(kind=kind, rims_z_d_mm=rims))
    return dict(horizontal_z_mm=sorted(planes), surfaces=surfaces)
"""


def replace_once(text, marker, replacement):
    require(text.count(marker) == 1, "unexpected acceptance template: " + marker)
    return text.replace(marker, replacement)


def close(values, expected, tolerance=0.001):
    return len(values) == len(expected) and all(
        math.isclose(a, b, abs_tol=tolerance, rel_tol=0) for a, b in zip(values, expected))


class Bore:
    def __init__(self, kind):
        require(kind in KINDS, "unsupported fixture")
        self.kind = kind
        self.tool = "nx_" + kind + "_hole"
        self.flat = kind == "counterbore"
        self.dynamic = {self.tool, "nx_release", "nx_list_bodies"}
        # Radius 2 through, radius 4 at z=5. Either a shoulder at z=3
        # or a conical frustum between those two horizontal planes.
        self.volume = 1200 - math.pi * (44 if self.flat else 92 / 3)
        self.area = 800 + math.pi * (20 if self.flat else 12 * math.sqrt(2) - 8)

    def journal(self, template):
        text = edit.journal(template)
        text = replace_once(text, "def cycle():", PROBE + "\ndef cycle():")
        text = replace_once(text, 'expected.get("kind") == "hole"',
                            'expected.get("kind") == "%s"' % self.kind)
        text = replace_once(text, 'op="solid", kind="hole"', 'op="workshop", kind="%s"' % self.kind)
        text = replace_once(text, "d=4, depth=5, offset=0",
                            "bore=4, depth=5, offset=0, outer=8, " +
                            ("recess=2" if self.flat else "angle=90"))
        text = replace_once(text, 'steps.append("hole")', 'steps.append("%s")' % self.kind)
        text = replace_once(text, "1200 - 20 * math.pi", repr(self.volume))
        text = replace_once(text, "800 + 12 * math.pi", repr(self.area))
        text = replace_once(text, "[(7, 14)]", "[(9, 16)]" if self.flat else "[(8, 15)]")
        return replace_once(text, '        del row["id"]',
                            '        if drilled:\n            row.update(bore_data(list(part.Bodies)[0]))\n'
                            '        del row["id"]')

    def configure(self, args, calls, extra):
        require(calls[1] == ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])),
                "unexpected box")
        args.extend(["--live", "--inspect", "--edit"])
        calls.insert(2, (self.tool, {}))
        extra.update(self.dynamic | {"nx_status"})

    def initial(self, tools):
        return sorted(set(tools) - self.dynamic)

    def arguments(self, body):
        args = dict(body_id=body["id"], center=dict(x=10, y=6), hole_diameter=4, hole_depth=5)
        if self.flat:
            args.update(counterbore_diameter=8, counterbore_depth=2)
        else:
            args.update(countersink_diameter=8, countersink_angle=90)
        return args

    async def stage(self, client, folder, proc):
        from core_migration import read_catalog
        from migration_schema import compare

        state = folder / ".nxak-v2/live-default.json"
        async with asyncio.timeout(10):
            while not state.exists() or not state.stat().st_size:
                require(proc.poll() is None, "test process stopped before live session")
                await asyncio.sleep(0.03)
        require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
                "unexpected listener file")
        async with asyncio.timeout(20):
            page = await client.list_tools()
            tools = {t.name: t.inputSchema for t in page.tools}
            catalog, _ = read_catalog(Path(__file__).resolve().parents[2] / "docs/tools.json")
            require(not page.nextCursor and self.dynamic <= tools.keys()
                    and compare(catalog[self.tool], tools[self.tool])["equal"], "wrong bore inputs")
            status = await call(client, "nx_status")
            require(status["connected"] is True and status["work_part"] is True, "missing work part")
            listing = await call(client, "nx_list_bodies")
            body, = listing["objects"]
            require(listing["status"] == "success" and body["kind"] == "body", "missing test solid")
            args = self.arguments(body)
            response = await client.call_tool(self.tool, args)
            require(not response.isError and response.structuredContent["kind"] == self.kind
                    and response.structuredContent["state"] == "pending_manual_review"
                    and response.structuredContent["model_modified"] is False and state.exists(),
                    "bore request not pending")
            released = await call(client, "nx_release")
            require(released["release_requested"] is True and released["model_modified"] is False,
                    "release rejected")
            while state.exists():
                require(proc.poll() is None, "NX stopped before release")
                await asyncio.sleep(0.02)
            require(not self.dynamic.intersection(t.name for t in (await client.list_tools()).tools),
                    "stale edit after release")
        return response

    def check(self, row, *_, blind=False):
        require(not blind, "unexpected blind fixture")
        require(close(row["bounds_mm"], [0, 0, 0, 20, 12, 5], 0.005)
                and close([row["volume_mm3"], row["area_mm2"]], [self.volume, self.area]),
                "unexpected volume, area or bounds")
        require(close(row["horizontal_z_mm"], [0, 3, 5] if self.flat else [0, 5]),
                "wrong shoulder elevation")
        lower, upper = row["surfaces"]
        require(lower["kind"] == 16 and upper["kind"] == (16 if self.flat else 17),
                "wrong bore surface types")
        for surface, numbers in ((lower, [0, 4, 3, 4]), (upper, [3, 8 if self.flat else 4, 5, 8])):
            require(close([v for pair in surface["rims_z_d_mm"] for v in pair], numbers),
                    "wrong circular rims: %s" % surface)
        lower_z, upper_z = upper["rims_z_d_mm"]
        require(close([upper_z[0] - lower_z[0]], [2]), "wrong recess depth")

    def readback(self, capture, v2, root, source, digest):
        # Reuse the independent file hashes, fresh session and AP214 importer.
        # Only replace the single-cylinder probe and its expected measurements.
        text = replace_once(step.JOURNAL, "import workshop", "import workshop\n" + getattr(self, "probe", PROBE))
        start = text.index("    if __TUBE__ or __PLATE__:")
        stop = text.index("    result = dict(measurement=", start)
        text = text[:start] + "    row.update(bore_data(body))\n" + text[stop:]
        with patch.object(step, "JOURNAL", text), patch.object(step, "check_geometry", self.check):
            return step.readback(capture, v2, root, source, digest, reference=False, plate=True)

    def run(self, package, root):
        result = cycle.run(package, root, session=True, integrated=True, edit=self, step_check=self.readback)
        require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 10,
                "missing receipts")
        self.check(result["before_save"])
        self.check(result["after_reopen"])
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--kind", choices=KINDS)
    args = parser.parse_args()
    for kind in (args.kind,) if args.kind else KINDS:
        result = Bore(kind).run(args.package, args.root)
        print(json.dumps(dict(kind=kind, result=result), allow_nan=False), flush=True)
