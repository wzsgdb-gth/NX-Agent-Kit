"""Offline migration schema comparison. No V1 or V2 service is started."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import migration_schema as schema


def inputs(**fields):
    return {"type": "object", "properties": fields}


class SchemaDiff(TestCase):
    def check(self, old, new, *, equal=False, changed=(), defaults=(), root=False):
        expected = dict(equal=equal, changed_fields=list(changed),
                        default_changes=list(defaults), root_changed=root)
        original = deepcopy((old, new))
        for left, right in ((old, new), (new, old)):
            result = schema.compare(left, right)
            self.assertEqual(result, expected)
            self.assertIs(result["equal"], equal)
            self.assertIs(result["root_changed"], root)
        self.assertEqual((old, new), original)

    def test_types_defaults_and_missing_null(self):
        old = inputs(z={}, width={"type": "number"}, a={"default": True})
        new = inputs(a={"default": 1}, width={"type": "string"}, z={"default": None})
        self.check(old, new, changed=("a", "width", "z"), defaults=("a", "z"))

    def test_membership_and_required_fields(self):
        old = dict(inputs(x={}, y={}), required=["x", "y"])
        self.check(old, dict(old, required=["y", "x"]), equal=True)
        self.check(old, dict(old, required=["x"]))
        self.check(inputs(x={}, y={}), inputs(x={}, z={}))

    def test_annotations_ignored_only_on_schema_nodes(self):
        old = inputs(title={"type": "number"}, description={"type": "boolean"})
        annotated = dict(inputs(title={"title": "Width", "type": "number"},
                                description={"description": "Note", "type": "boolean"}),
                         title="Tool")
        self.check(old, annotated, equal=True)
        self.check(old, inputs(title={}, description={}), changed=("description", "title"))
        self.check(inputs(x={"default": {"title": "first"}}),
                   inputs(x={"default": {"title": "second"}}), changed=("x",), defaults=("x",))
        self.check(inputs(x={"enum": [{"description": "first"}]}),
                   inputs(x={"enum": [{"description": "second"}]}), changed=("x",))

    def test_nested_schema_preserves_constraints(self):
        def spec(**kwargs):
            item = dict(inputs(length=dict(type="number", **kwargs)), required=["length"])
            return inputs(segments={"type": "array", "items": {"anyOf": [item, {"type": "null"}]}})
        self.check(spec(), spec(description="segment length"), equal=True)
        self.check(spec(), spec(minimum=0), changed=("segments",))
        self.check(spec(default=10), spec(default=20), changed=("segments",))

    def test_root_constraints_and_boolean_schemas(self):
        old = inputs(x=True)
        self.check(old, inputs(x=False), changed=("x",))
        self.check(old, dict(old, additionalProperties=False), root=True)

    def test_reference_text_and_values_are_never_returned(self):
        old = inputs(x={"$ref": "https://example.invalid/private", "default": "private"})
        new = inputs(x={"$ref": "file:///private", "default": "private"})
        with patch("socket.create_connection", side_effect=AssertionError("offline only")), \
             patch("builtins.open", side_effect=AssertionError("no reference loading")):
            self.check(old, new, changed=("x",))

    def test_invalid_schemas(self):
        valid = inputs(x={})
        for bad in (None, [], {}, {"type": "array", "properties": {}},
                    {"properties": []}, inputs(x=42), inputs(x={"default": float("nan")}),
                    dict(valid, required=["missing"]), dict(valid, required=["x", "x"]),
                    dict(valid, required="x")):
            with self.subTest(schema=bad), self.assertRaises(ValueError):
                schema.compare(bad, valid)
            with self.subTest(schema=bad), self.assertRaises(ValueError):
                schema.compare(valid, bad)
