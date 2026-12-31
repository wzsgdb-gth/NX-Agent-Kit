"""Verify six axial holes on the reopened 07.67 seven-groove fixture."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_pulley663 as base
from verify_workbuddy_bores import replace_once

replacement = base.replacement
initial = base.initial
cycle = base.cycle


def configure(args, calls, extra):
    base.configure(args, calls, extra)
    calls[1][1].update(light_holes=6, light_d=8, light_r=53)


def journal(template):
    text = base.journal(template)
    text = replace_once(text, "key_h=4.3))", "key_h=4.3, light_holes=6, light_d=8, light_r=53))")
    text = replace_once(text, "cylinders != [21,45,45]", "cylinders != [4]*6+[21,45,45]")
    text = replace_once(text, "1766591.20434614", repr(1766591.20434614 - 6*math.pi*16*139))
    return replace_once(text, "        key_top = ", r"""
        axes = sorted((round(f[1][1],4), round(f[1][2],4)) for f in faces
                      if f[0] == 16 and abs(f[4]-4) < 0.0001 and abs(f[2][0]) > 0.99999)
        if axes != [(-53,0),(-26.5,-45.8993),(-26.5,45.8993),(26.5,-45.8993),(26.5,45.8993),(53,0)]:
            raise RuntimeError("unexpected pulley through-hole axes %r" % (axes,))
        key_top = """)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    result = cycle.run(args.package, args.root, session=True, integrated=True, edit=sys.modules[__name__])
    if result["verified_session_receipts"] != 9 or result["mcp_status_pairs"] != 9:
        raise RuntimeError("missing pulley receipts")
    print(json.dumps(result, allow_nan=False))
