"""Include the shipped measurement and historical evidence tests in the offline gate."""
import importlib.util
from pathlib import Path
import sys
import unittest


def load_tests(loader, tests, pattern):
    folder = Path(__file__).resolve().parents[2] / "tools" / "preview7"
    original = sys.path[:]
    try:
        sys.path.insert(0, str(folder))
        for name in ("shape_checks", "shape_probe", "solid_probe", "front_readback",
                     "audit_front", "audit_sessions"):
            target = folder / ("test_" + name + ".py")
            spec = importlib.util.spec_from_file_location("front_suite_" + name, str(target))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            batch = loader.loadTestsFromModule(module)
            if not batch.countTestCases():
                raise RuntimeError("missing front tests")
            tests.addTests(batch)
    finally:
        sys.path[:] = original
    return tests
