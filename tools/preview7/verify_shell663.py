"""Check a single directional shell using the fixed, isolated box and STEP probe."""
import argparse
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_workbuddy_shell as box


class LegacyShell(box.Shell):
    tool = "nx_legacy_shell"
    dynamic = (box.Shell.dynamic - {box.Shell.tool}) | {tool}

    async def stage(self, client, folder, proc):
        original = client.call_tool

        async def directional(name, arguments=None, *args, **kwargs):
            if name == self.tool:
                if (set(arguments) != {"body_id", "thickness", "remove_face_index", "inward"}
                        or arguments["inward"] is not True or arguments["thickness"] != 1):
                    raise RuntimeError("unexpected shell fixture")
                arguments = dict(body=arguments["body_id"], thickness=1,
                                 remove=["bottom" if self.bottom else "top"])
            return await original(name, arguments, *args, **kwargs)

        # Keep the original independent face selection and NX-side ticket comparison.
        with patch.object(client, "call_tool", directional):
            return await super().stage(client, folder, proc)


def run(package, root, bottom=False):
    with patch.object(box, "Shell", LegacyShell):
        result = box.run(package, root, bottom)
    return dict(result, tool=LegacyShell.tool)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--bottom", action="store_true")
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
