"""Offline checks of V1 release inventory scope."""
from copy import deepcopy
from unittest import TestCase

from release_scope import compare


class ReleaseScope(TestCase):
    def setUp(self):
        self.schema = {"properties": {"x": {"default": "private value"}}}
        self.inventory = dict.fromkeys(["z", "a", "c", "b"])
        self.allowed = dict.fromkeys(["a", "b"])
        self.observed = {"b": self.schema, "a": self.schema}

    def test_subset_ready_for_review(self):
        data = self.inventory, self.allowed, self.observed
        before = deepcopy(data)
        result = compare(*data)
        self.assertEqual(before, data)
        self.assertEqual(result, dict(
            inventory_count=4, allowed_count=2, observed_count=2,
            inventory_only=["c", "z"], allowed_outside_inventory=[],
            missing=[], unexpected=[], schemas_missing=[],
            names_match=True, ready_for_review=True))

    def test_inventory_must_cover_policy_even_with_matching_listing(self):
        result = compare({"a": None}, self.allowed, self.observed)
        self.assertEqual(result["allowed_outside_inventory"], ["b"])
        self.assertTrue(result["names_match"])
        self.assertFalse(result["ready_for_review"])

    def test_same_count_with_different_tools(self):
        result = compare(self.inventory, self.allowed, {"c": None, "A": self.schema})
        self.assertEqual(result["unexpected"], ["A", "c"])
        self.assertEqual(result["missing"], ["a", "b"])
        self.assertEqual(result["schemas_missing"], ["c"])
        self.assertFalse(result["names_match"])
        self.assertFalse(result["ready_for_review"])

    def test_reject_unexpected_or_missing_alone(self):
        for observed in (dict(self.observed, c=self.schema), {"a": self.schema}):
            result = compare(self.inventory, self.allowed, observed)
            self.assertFalse(result["names_match"])
            self.assertFalse(result["ready_for_review"])

    def test_never_infer_observed_schema(self):
        result = compare(self.observed, self.observed, self.allowed)
        self.assertEqual(result["schemas_missing"], ["a", "b"])
        self.assertTrue(result["names_match"])
        self.assertFalse(result["ready_for_review"])

    def test_malformed_catalogs(self):
        for bad in ({}, None, ["a"], {"": None}, {"a.b": None}, {"9x": None},
                    {"a"*129: None}, {"x\n": None}, {2: None}, {"a": False}):
            for index in range(3):
                catalogs = [self.inventory, self.allowed, self.observed]
                catalogs[index] = bad
                with self.subTest(bad=bad, index=index), self.assertRaises(ValueError):
                    compare(*catalogs)
