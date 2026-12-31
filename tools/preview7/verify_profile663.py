"""Fixed polygon replacements for the isolated file cycle with independent STEP readback."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_file_cycle as cycle
import verify_step_roundtrip as step


class Profile:
    def __init__(self, revolve):
        self.revolve = revolve
        self.replacement = "revolve" if revolve else "extrude"
        self.name = "nx_legacy_" + self.replacement
        self.dynamic = {self.name}

    def configure(self, args, calls, extra):
        if calls[1] != ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])):
            raise RuntimeError("unexpected integrated fixture")
        args.append("--legacy-model")
        calls[1] = (self.name, {})

    def initial(self, tools):
        return tools

    async def stage_named(self, name, client, folder, proc):
        if name != self.name:
            raise ValueError("unknown profile fixture")
        if self.revolve:
            args = dict(points=[[0, 3], [20, 3], [20, 6], [0, 6]],
                        axis_point=[0, 0, 0], axis_dir=[20, 0, 0])
        else:
            args = dict(points=[[0, 0], [20, 0], [20, 12], [0, 12]], distance=5)
        reply = await client.call_tool(name, args)
        if not reply.isError:
            result = reply.structuredContent
            expected = 540 * math.pi if self.revolve else 1200
            if result["operation"] != self.replacement or not math.isclose(result["expected_mm3"], expected):
                raise RuntimeError("unexpected polygon estimate")
        return reply

    def journal(self, template):
        if self.revolve:
            if template.count("__TUBE__") != 2:
                raise RuntimeError("unexpected tube fixture")
            return template.replace("__TUBE__", "True")
        # Use the extrusion job without the bore. Retain the original block measurements.
        for old, new in (("elif __SKETCH__:", "elif True:"),
                         ("circles=[[dict(x=10,y=6), 4]]", "circles=[]")):
            if template.count(old) != 1:
                raise RuntimeError("unexpected rectangular profile fixture")
            template = template.replace(old, new)
        return template

    def readback(self, capture, v2, root, source, digest):
        return step.readback(capture, v2, root, source, digest, reference=False, tube=self.revolve)

    def run(self, package, root):
        result = cycle.run(package, root, session=True, integrated=True, edit=self, step_check=self.readback)
        if result["verified_session_receipts"] != 9 or result["mcp_status_pairs"] != 9:
            raise RuntimeError("missing profile receipts")
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--revolve", action="store_true")
    args = parser.parse_args()
    print(json.dumps(Profile(args.revolve).run(args.package, args.root), allow_nan=False))
