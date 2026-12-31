"""Fixed seven-groove keyed pulley, projecting hub. No user-selected part."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_file_cycle as cycle
from verify_workbuddy_bores import replace_once

replacement = "keyed_pulley"


def configure(args, calls, extra):
    if calls[1][0] != "nx_box":
        raise RuntimeError("unexpected fixture")
    args.append("--legacy-model")
    calls[1] = ("nx_vpulley", dict(hub_w=150))


def initial(tools):
    return tools


def journal(template):
    start = template.index("        bounds = [0, 0, 0, 20, 12, 5]")
    end = template.index('        del row["id"]', start)
    text = template[:start] + r"""
        # Cylindrical lands are separated by seven pairs of conical flanks.
        uf = NXOpen.UF.UFSession.GetUFSession()
        body, = part.Bodies
        faces = [uf.Modeling.AskFaceData(face.Tag) for face in body.GetFaces()]
        cylinders = sorted(round(f[4], 4) for f in faces if f[0] == 16)
        planes = sorted(round(f[1][0], 4) for f in faces if f[0] == 22 and abs(f[2][0]) > 0.9999)
        key_top = [f[1][2] for f in faces if f[0] == 22 and abs(f[2][2]) > 0.9999]
        key_sides = sorted(round(f[1][1], 4) for f in faces if f[0] == 22 and abs(f[2][1]) > 0.9999)
        if (sum(f[0] == 17 for f in faces) != 14 or cylinders != [21,45,45]+[61.5]*7+[73.5]*8
                or planes != [-75,-69.5,69.5,75] or key_sides != [-6,6]
                or len(key_top) != 1 or abs(key_top[0]-24.3) > 0.001
                or abs(row["volume_mm3"]-1766591.20434614) > 0.01):
            raise RuntimeError("wrong pulley %r" % ((row, cylinders, planes, key_top, key_sides),))
""" + template[end:]
    text = replace_once(text, 'job = dict(op="solid",kind="box",snapshot=None,params=dict(origin=[0,0,0],l=20,w=12,h=5))',
                        'job = dict(op="production",kind="keyed_pulley",params=dict(pitch_d=140, bore=42, '
                        'grooves=7, angle=34, hub_d=90, hub_w=150, key_w=12, key_h=4.3))')
    return replace_once(text, 'steps.append("box")', 'steps.append("keyed_pulley")')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    result = cycle.run(args.package, args.root, session=True, integrated=True, edit=sys.modules[__name__])
    if result["verified_session_receipts"] != 9 or result["mcp_status_pairs"] != 9:
        raise RuntimeError("missing pulley receipts")
    print(json.dumps(result, allow_nan=False))
