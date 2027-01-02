# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Review declared drawing dimensions against original compound inputs, offline.

References use a one-based step and zero-based coordinate indices. Only direct
millimetre values are accepted. Matching a declaration does not establish that
the agent read the source correctly or that an NX model has passed inspection.
"""
from copy import deepcopy
import hashlib
import re

import background_shapes
import section_matrix776


# Length fields grouped by rank. No fallback for unknown operations or fields.
_FIELDS = {
    "box": ("l w h", "origin", ""),
    "cylinder": ("d h", "origin", ""),
    "cone": ("d1 d2 h", "origin", ""),
    "sphere": ("d", "center", ""),
    "section_prism": ("lo hi", "", "vertices"),
    "prism": ("distance", "origin", "vertices"),
    "symbolic_thread": ("major minor pitch length", "origin", ""),
    "hole": ("x y d top depth", "", ""),
    "grid": ("x y d top depth pitch_x pitch_y", "", ""),
    "circle": ("x y d top depth radius", "", ""),
    "chamfer": ("size", "", ""),
    "fillet": ("size", "", ""),
}


def _bounded(value, budget, depth=0):
    budget[0] -= 1
    if depth > 12 or budget[0] < 0:
        raise ValueError("drawing too large or nested")
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str or len(key) > 64:
                raise ValueError("expected short string keys")
            _bounded(item, budget, depth+1)
    elif type(value) is list:
        for item in value:
            _bounded(item, budget, depth+1)
    elif type(value) in (int, float):
        if not -1e17 <= value <= 1e17:
            raise ValueError("expected finite bounded number")
    elif type(value) is str:
        if len(value) > 256 or not value.isprintable():
            raise ValueError("expected short printable strings")
    elif type(value) is not bool:
        raise ValueError("expected drawing JSON values")


def _fields(value, names):
    if type(value) is not dict or set(value) != set(names.split()):
        raise ValueError("unexpected or missing drawing fields")


def _resolve(steps, ref):
    if type(ref) is not list or not 2 <= len(ref) <= 4:
        raise ValueError("invalid dimension reference")
    number, field = ref[:2]
    if type(number) is not int or not 1 <= number <= len(steps):
        raise ValueError("invalid one-based step number")
    step = steps[number-1]
    if (type(field) is not str or field not in step
            or field not in _FIELDS[step["op"]][len(ref)-2].split()):
        raise ValueError("expected a supported explicit millimetre field")
    value = step[field]
    for index in ref[2:]:
        if type(index) is not int or type(value) is not list or not 0 <= index < len(value):
            raise ValueError("invalid zero-based dimension index")
        value = value[index]
    if type(value) not in (int, float):
        raise ValueError("expected a numeric dimension")
    return value


def _dimensions(steps, dimensions):
    if type(dimensions) is not list or not 1 <= len(dimensions) <= 512:
        raise ValueError("expected 1..512 drawing dimensions")
    identifiers, assigned, covered = set(), set(), set()
    for dim in dimensions:
        _fields(dim, "id value estimated refs")
        name, value, refs = dim["id"], dim["value"], dim["refs"]
        if (type(name) is not str or not re.fullmatch(r"\w[\w.:-]{0,63}", name)
                or name in identifiers or type(value) not in (int, float)
                or dim["estimated"] is not False):
            raise ValueError("expected unique measured dimension")
        identifiers.add(name)
        if type(refs) is not list or not refs or len(assigned)+len(refs) > 2048:
            raise ValueError("expected nonempty bounded dimension references")
        for ref in refs:
            if _resolve(steps, ref) != value or tuple(ref) in assigned:
                raise ValueError("dimension mismatch or duplicate reference")
            assigned.add(tuple(ref))
            if value != 0:
                covered.add(ref[0])
    if len(covered) != len(steps):
        raise ValueError("each step requires a nonzero drawing dimension")


def compile_review(doc):
    """Return declared steps, review summary and a detached submission candidate."""
    _bounded(doc, [24000])
    _fields(doc, "drawing image_sha256 compound section_matrix")
    image = doc["image_sha256"]
    if (type(image) is not str or not re.fullmatch("[0-9a-f]{64}", image)
            or image in ("0"*64, "f"*64, hashlib.sha256(b"").hexdigest())):
        raise ValueError("invalid drawing image digest")
    drawing, compound = doc["drawing"], doc["compound"]
    if type(drawing) is not dict:
        raise ValueError("expected drawing")
    _fields({k:v for k,v in drawing.items() if k not in ("radial_groups", "levels")},
            "title units dimensions")
    title = drawing["title"]
    if type(title) is not str or not title.strip() or len(title) > 128 or drawing["units"] != "mm":
        raise ValueError("expected a drawing title and mm units")
    _fields(compound, "steps expected_mm3")
    steps = compound["steps"]
    if (type(steps) is not list or not 1 <= len(steps) <= 128 or any(
            type(s) is not dict or type(s.get("op")) is not str or s["op"] not in _FIELDS
            for s in steps)):
        raise ValueError("unsupported compound drawing operation")
    _dimensions(steps, drawing["dimensions"])
    request = dict(shape="compound", params=deepcopy(compound))
    sections = doc["section_matrix"]
    try:
        background_shapes.recipe(deepcopy(request))
        section_matrix776.validate_expectations(sections)
    except (TypeError, LookupError, ArithmeticError, AttributeError) as exc:
        raise ValueError("invalid compound or drawing sections") from exc
    for section in sections:
        if (section["image_sha256"] != image
                or any(row["estimated"] is not False for row in section["rows"])
                or not any(row["intervals"] for row in section["rows"])):
            raise ValueError("expected measured material evidence on the same drawing")
    summary = dict(title=title, image_sha256=image, operations=len(steps),
                   dimensions=len(drawing["dimensions"]), sections=len(sections))
    if "radial_groups" in drawing:
        from radial_plan776 import compile_groups
        rows = compile_groups(steps, drawing["radial_groups"])
        summary["radial_members"] = len(rows)
    if "levels" in drawing:
        import levels776
        summary["plane_levels"] = len(levels776.validate(drawing["levels"]))
    candidate = dict(ready=True, submit_arguments=request,
                     scope="declared_dimensions_and_sections", submitted=False,
                     execution_verified=False, drawing_verified=False)
    return deepcopy(steps), summary, candidate
