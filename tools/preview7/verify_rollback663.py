"""Fixed failed pattern + preview cancellation inside a private four-hole plate cycle."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_pattern66 import Pattern, replace_once


TRIAL = r"""
    # Only two fixed, in-memory journal probes. No second listener or external ticket.
    original = measured()["holes_xy"]
    if original != [(6, 6), (10, 2), (10, 10), (14, 6)]:
        raise RuntimeError("unexpected initial pattern")

    def probe(collision):
        sole()
        record = solid_ops.inspect(NXOpen, session, "nx_measure")
        target, = record["bodies"]
        params = dict(target=target["id"], count=2, x=3, y=6 if collision else 3,
                      dx=3.5 if collision else 14, dy=0, d=2)
        trial = dict(op="solid", kind="linear_through", snapshot=record["snapshot"], params=params)
        binding = tasks.file_binding(dict(op="save", path="cycle.prt"))
        data = dict(job=trial, created=time.time(), id=os.urandom(16).hex(),
                    installation_id=engineering.installation_id(),
                    bound_work=dict(name="cycle.prt", binding=binding, id=tasks.work_id(session)))

        def fixed(candidate):
            sole()
            return (candidate == trial and tasks.workspace() == workspace and not tasks.ticket().exists()
                    and not (workspace.parent / "live-default.json").exists()
                    and measured()["holes_xy"] == original)

        def cancel(key):
            part = sole()
            body, = list(part.Bodies)
            positions = bore_data(body)["holes_xy"]
            if key != data["id"] or positions != sorted(original + [(3, 3), (17, 3)]):
                raise RuntimeError("expected six holes before preview rollback")
            return True

        if collision:
            # The first cut is clear. The second partially overlaps the original (6,6) hole.
            try:
                tasks.execute(NXOpen, session, fixed, data)
            except RuntimeError as exc:
                if str(exc) != "expected one complete, isolated through hole":
                    raise
            else:
                raise RuntimeError("overlapping cut was not rejected")
        elif tasks.execute(NXOpen, session, fixed, data, preview=cancel) != "rolled_back":
            raise RuntimeError("preview rollback not confirmed")
        if measured()["holes_xy"] != original:
            raise RuntimeError("lost the committed holes or retained temporary ones")

    probe(True)
    probe(False)
"""


class Rollback(Pattern):
    def journal(self, template):
        text = super().journal(template)
        marker = "    initial = measured()"
        text = replace_once(text, marker, TRIAL + marker)
        return replace_once(text, "return dict(operations=steps,",
                            "return dict(rollback_probes=['intersection', 'preview'], operations=steps,")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(Rollback(False).run(args.package, args.root), allow_nan=False))
