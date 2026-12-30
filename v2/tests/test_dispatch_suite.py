"""Run the packaged two-engine dispatch tests in the V2 offline gate."""
import importlib.util
from pathlib import Path
import sys

from package_v2 import DISPATCH_TESTS


def load_tests(loader, tests, pattern):
    folder = Path(__file__).resolve().parents[2] / "tools" / "preview2"
    original = sys.path[:]
    try:
        sys.path.insert(0, str(folder))
        for name in DISPATCH_TESTS:
            source = folder / ("test_" + name + ".py")
            spec = importlib.util.spec_from_file_location("dispatch_suite_" + name, source)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            suite = loader.loadTestsFromModule(module)
            if not suite.countTestCases():
                raise RuntimeError("missing dispatch tests: " + name)
            tests.addTests(suite)
    finally:
        sys.path[:] = original
    return tests
