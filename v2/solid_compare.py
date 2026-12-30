"""Compare saved metric solid measurements across NX runs without using session tags."""
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "preview7"))
import solid_values


_GEOMETRY = ("faces", "edges", "volume_mm3", "area_mm2")


def compare(left, right):
    """Compare reported values exactly. Equal metrics alone do not prove identical shapes."""
    solid_values.validate(left)
    solid_values.validate(right)

    def same(*extra):
        fields = _GEOMETRY + extra

        def records(report):
            return Counter(tuple(body[field] for field in fields) for body in report["bodies"])

        return records(left) == records(right)

    # For repeated geometry, matching both projections independently can miss a
    # mass swap between named solids. Keep the joint comparison authoritative.
    return dict(equal=same("mass_kg", "name"),
                left_count=left["count"], right_count=right["count"],
                geometry_equal=same(), mass_equal=same("mass_kg"), names_equal=same("name"))
