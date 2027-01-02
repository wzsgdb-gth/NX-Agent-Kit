"""Expand a bounded numeric template into plain compound dimensions (NX Python 3.7+).

Only scalar arithmetic and named dimensions are permitted. The ordinary
compound compiler still validates the expanded operation order and geometry.
"""

import math
import re


_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
_OPERATORS = ("add", "sub", "mul", "div")


def _number(value):
    if type(value) not in (int, float) or not -10**17 <= value <= 10**17:
        raise ValueError("expected a finite parameter of magnitude at most 1e17")
    return value


def _calculate(op, a, b):
    if op == "add":
        return _number(a + b)
    if op == "sub":
        return _number(a - b)
    if op == "mul":
        return _number(a * b)
    if b == 0:
        raise ValueError("division by zero in parameter expression")
    return _number(a / b)


def expand(params):
    """Resolve $name and $pi in a fresh steps/expected_mm3 mapping."""
    required = {"variables", "steps", "expected_mm3"}
    if (type(params) is not dict or len(params) > 5
            or not required <= params.keys() <= required | {"derived", "constraints"}):
        raise ValueError("invalid parametric fields")
    variables = params["variables"]
    derived = params.get("derived", {})
    constraints = params.get("constraints", [])
    steps = params["steps"]
    if (type(variables) is not dict or not variables or type(derived) is not dict
            or len(variables) + len(derived) > 64 or variables.keys() & derived.keys()):
        raise ValueError("use 1..64 unique names including at least one variable")
    for name in variables.keys() | derived.keys():
        if type(name) is not str or not _NAME.fullmatch(name) or name == "pi":
            raise ValueError("invalid or reserved parameter name")
    if type(steps) is not list or not 2 <= len(steps) <= 32:
        raise ValueError("expected 2..32 parametric steps")
    if type(constraints) is not list or len(constraints) > 32:
        raise ValueError("expected a list of up to 32 constraints")

    values = {k: _number(v) for k, v in variables.items()}
    values["pi"] = math.pi
    resolving = set()
    remaining = 4096

    def resolve(value, depth=0, vector=False):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > 24:
            raise ValueError("parameter expression too complex")
        if type(value) is str and len(value) <= 33 and value.startswith("$"):
            name = value[1:]
            if name not in values:
                if name not in derived:
                    raise ValueError("unknown parameter reference")
                if name in resolving:
                    raise ValueError("cyclic parameter definitions")
                resolving.add(name)
                values[name] = resolve(derived[name], depth + 1)
                resolving.remove(name)
            return values[name]
        if type(value) is not list:
            return _number(value)
        if value and type(value[0]) is str and value[0] in ("sin_deg", "cos_deg", "tan_deg", "sqrt"):
            if len(value) != 2:
                raise ValueError("expected one operand")
            scalar = resolve(value[1], depth+1)
            if value[0] == "sqrt":
                return math.sqrt(scalar)
            if abs(scalar) > 36000 or (value[0] == "tan_deg" and abs(scalar % 180 - 90) < 1e-8):
                raise ValueError("invalid angle")
            fn = {"sin_deg": math.sin, "cos_deg": math.cos, "tan_deg": math.tan}[value[0]]
            return _number(fn(math.radians(scalar)))
        if value and type(value[0]) is str and value[0] in _OPERATORS:
            op = value[0]
            if not 3 <= len(value) <= (33 if op in ("add", "mul") else 3):
                raise ValueError("wrong operand count for " + op)
            result = resolve(value[1], depth + 1)
            for operand in value[2:]:
                result = _calculate(op, result, resolve(operand, depth + 1))
            return result
        if not vector or len(value) > 64:
            raise ValueError("invalid expression or oversized vector")
        return [resolve(item, depth + 1, True) for item in value]

    # Validate unused definitions as well. Sorting makes the traversal
    # independent of key order across JSON serialization and worker restart.
    for name in sorted(derived):
        resolve("$" + name)
    for index, rule in enumerate(constraints, 1):
        if type(rule) is not list or len(rule) != 3 or rule[0] not in ("lt", "le"):
            raise ValueError("expected [lt|le, left, right]")
        a, b = resolve(rule[1]), resolve(rule[2])
        if not (a < b if rule[0] == "lt" else a <= b):
            raise ValueError("parameter constraint %d failed" % index)
    expected = resolve(params["expected_mm3"])
    if expected <= 0:
        raise ValueError("expected a positive design volume")
    result = []
    for step in steps:
        if type(step) is not dict or "op" not in step or len(step) > 32:
            raise ValueError("expected a parametric operation")
        out = {}
        for key, value in step.items():
            if type(key) is not str or not _NAME.fullmatch(key):
                raise ValueError("invalid operation field")
            if key in ("faces", "walls") and step["op"] in ("face_draft", "native_shell"):
                allowed = {"point", "normal"} if key == "faces" else {"origin", "axis"}
                if (type(value) is not list or not 1 <= len(value) <= 32
                        or any(type(row) is not dict or set(row) != allowed for row in value)):
                    raise ValueError("invalid surface selectors")
                out[key] = [{k: resolve(v, vector=True) for k,v in row.items()} for row in value]
            elif key in ("op", "mode", "form", "hand") or (key == "axis" and step["op"] == "section_prism"):
                if type(value) is not str or not _NAME.fullmatch(value):
                    raise ValueError("expected a literal operation or mode")
                out[key] = value
            elif key in ("through", "reverse", "internal"):
                if type(value) is not bool:
                    raise ValueError("expected a boolean flag")
                out[key] = value
            else:
                out[key] = resolve(value, vector=True)
        result.append(out)
    return dict(steps=result, expected_mm3=expected)
