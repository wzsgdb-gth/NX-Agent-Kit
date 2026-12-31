"""Output audit must not promote generic dictionaries to verified compatibility."""
from pathlib import Path
import sys
import unittest

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parents[1] / "v2")]
from audit_workbuddy_outputs import compare_outputs
from migration_schema import _schema


class Outputs(unittest.TestCase):
    def test_generic(self):
        row = dict(type="object", additionalProperties=True)
        self.assertEqual(compare_outputs(row, dict(row, title="renamed"), _schema), "generic_object")

    def test_result(self):
        closed = dict(type="object", additionalProperties=False,
                      properties={"message": {"type":"string"}}, required=["message"])
        self.assertEqual(compare_outputs(closed, dict(type="object"), _schema), "different")
        self.assertEqual(compare_outputs(closed, dict(closed, title="x"), _schema), "same_structure")
        self.assertEqual(compare_outputs(closed, None, _schema), "undeclared")


if __name__ == "__main__":
    unittest.main()
