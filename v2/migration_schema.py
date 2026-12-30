"""Conservative structural comparison of local tool inputs. Never resolve refs."""
import math
import re

_ANNOTATIONS = {"title", "description", "$comment", "examples"}
_MAPS = {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"}
_LISTS = {"allOf", "anyOf", "oneOf", "prefixItems"}
_SINGLE = {"not", "if", "then", "else", "contains", "propertyNames", "additionalItems",
           "additionalProperties", "unevaluatedItems", "unevaluatedProperties", "contentSchema"}
_TYPES = {"integer", "number", "string", "boolean", "null", "object", "array"}


def _require(test):
    if not test:
        raise ValueError("invalid input schema")


def _object(value):
    _require(type(value) is dict and all(type(key) is str for key in value))
    return value


def _literal(value):
    """Treat annotation-like keys and arrays inside defaults/const/enum as data."""
    if type(value) is dict:
        return {key: _literal(item) for key, item in _object(value).items()}
    if type(value) is list:
        return [_literal(item) for item in value]
    if type(value) is bool:
        return ("boolean", value)
    _require(value is None or type(value) in (str, int)
             or (type(value) is float and math.isfinite(value)))
    return value


def _names(value):
    _require(type(value) is list and all(type(item) is str for item in value))
    _require(len(value) == len(set(value)))
    return sorted(value)


def _schema(node):
    if type(node) is bool:
        return node
    out = {}
    for key, value in _object(node).items():
        if key in _ANNOTATIONS:
            if key == "examples":
                _require(type(value) is list)
                _literal(value)
            else:
                _require(type(value) is str)
            continue
        if key in _MAPS:
            out[key] = {name: _schema(child) for name, child in _object(value).items()}
        elif key in _LISTS or (key == "items" and type(value) is list):
            _require(type(value) is list and value)
            out[key] = [_schema(child) for child in value]
        elif key in _SINGLE or key == "items":
            out[key] = _schema(value)
        elif key == "required":
            if _names(value):
                out[key] = sorted(value)
        elif key in ("dependentRequired", "dependencies"):
            out[key] = {
                name: _names(child) if key == "dependentRequired" or type(child) is list
                else _schema(child) for name, child in _object(value).items()
            }
        elif key == "type":
            types = _names(value) if type(value) is list else [value]
            _require(types and all(type(t) is str and t in _TYPES for t in types))
            out[key] = types
        else:
            if key in ("$ref", "$dynamicRef", "$recursiveRef", "pattern", "format"):
                _require(type(value) is str)
            elif key in ("minItems", "maxItems", "minLength", "maxLength",
                         "maxProperties", "minProperties", "maxContains", "minContains"):
                _require(type(value) is int and value >= 0)
            elif key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"):
                _require(type(value) in (int, float) and (key != "multipleOf" or value > 0))
            elif key == "enum":
                _require(type(value) is list and value)
            elif key == "uniqueItems":
                _require(type(value) is bool)
            out[key] = _literal(value)
    return out


def _parts(spec):
    _require(_object(spec).get("type", "object") == "object")
    root = _schema(spec)
    fields = _object(root.pop("properties", None))
    _require(all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", key) for key in fields))
    required = root.pop("required", [])
    _require(set(required) <= fields.keys())
    return root, fields, required


_MISSING = object()


def _default(field):
    return field.get("default", _MISSING) if type(field) is dict else _MISSING


def compare(old, new):
    """Compare shapes only. Equal structures cannot establish behavioral parity."""
    try:
        left, previous, required = _parts(old)
        right, current, needed = _parts(new)
    except RecursionError:
        raise ValueError("invalid input schema") from None
    common = previous.keys() & current.keys()
    return dict(equal=left == right and required == needed and previous == current,
                changed_fields=sorted(k for k in common if previous[k] != current[k]),
                default_changes=sorted(k for k in common if _default(previous[k]) != _default(current[k])),
                root_changed=left != right)
