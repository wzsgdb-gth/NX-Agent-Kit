"""Offline checks for a trusted, unpacked core bundle. Run with python -I -S -B."""
import contextlib
import io
import json
import math
from pathlib import Path
import socket
import sys
import unittest


HERE = Path(__file__).resolve().parent
PREVIEW = HERE.parent / "tools" / "preview2"
LOCAL = (HERE, PREVIEW, PREVIEW.parent / "preview7")
FORBIDDEN = {
    "site", "sitecustomize", "usercustomize", "mcp", "pydantic", "anyio",
    "nxopen", "nx_mcp", "nx_bootstrap", "legacy_engine", "legacy_roller",
    "reference_probe", "third_party", "src",
}


def require(value):
    if not value:
        raise ValueError("core check failed")


def permitted(name):
    return not any(part.casefold() in FORBIDDEN for part in name.split("."))


def modules():
    """Permit built-ins, standard library files and the unpacked core only."""
    base = Path(sys.base_prefix).resolve()
    for name, mod in tuple(sys.modules.items()):
        if mod is None:
            continue
        require(permitted(name))
        origin = getattr(mod, "__file__", None)
        if not origin:
            continue
        path = Path(origin).resolve()
        require(not {"site-packages", "dist-packages"} & {p.casefold() for p in path.parts})
        if name.split(".")[0] in sys.stdlib_module_names:
            require(path.is_relative_to(base))
        else:
            require(any(path.is_relative_to(folder) for folder in LOCAL))


def guard(blocked):
    # Windows implements socketpair using a temporary loopback listener. Permit
    # only those two operations from the standard library's socketpair function.
    pair = getattr(socket.socketpair, "__code__", None)
    network = {"socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg",
               "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"}
    launch = {"subprocess.Popen", "os.system", "os.exec", "os.spawn",
              "os.posix_spawn", "os.startfile", "os.fork", "os.forkpty"}

    def check(event, args):
        if event in network:
            if (event in ("socket.bind", "socket.connect") and pair is not None
                    and sys._getframe(1).f_code is pair and args[1][0] in ("127.0.0.1", "::1")):
                return
        elif event == "import":
            if permitted(args[0]):
                return
        elif event not in launch:
            return
        blocked.add(event)
        raise RuntimeError("offline core operation blocked")

    sys.addaudithook(check)


def plans():
    import model

    plans = {}
    for name in ("flange", "shaft", "mixed"):
        plans[name] = (PREVIEW / (name + ".json")).read_bytes()
    for name, kinds, volumes in (
        ("flange", ["flange"], [13110 * math.pi]),
        ("shaft", ["shaft"], [1720 * math.pi]),
        ("mixed", ["shaft", "flange", "shaft"],
         [2812 * math.pi, 13110 * math.pi, math.pi / 4 * 25.4**3 * (0.5**2 + 0.75**2 * 0.5)]),
    ):
        for intent in (("create",) if name == "mixed" else ("create", "preview")):
            reply = model.offline(plans[name], intent)
            require(reply["status"] == "validated" and reply["operations"] == kinds)
            require(reply["execution_authorized"] is False and reply["retry_allowed"] is False)
            require(reply["engine"] == ("background" if intent == "create" else "foreground"))
            require(all(math.isclose(a, b, rel_tol=1e-12)
                        for a, b in zip(reply["expected_mm3"], volumes, strict=True)))
    invalid = json.loads(plans["shaft"])
    invalid["params"]["segments"][0]["d"] = 0
    for raw, intent in ((b"{}", "create"), (json.dumps(invalid).encode(), "create"),
                        (plans["mixed"], "preview"), (plans["flange"], "unknown")):
        try:
            model.offline(raw, intent)
        except ValueError:
            continue
        raise ValueError("invalid plan accepted")


class Result(unittest.TestResult):
    core_flow = False

    def addSuccess(self, test):
        super().addSuccess(test)
        if test.__class__.__module__.split(".")[-1] == "test_core_flow":
            self.core_flow = True


def main():
    result = Result()
    blocked = set()
    stage = "isolation"
    status = "failed"
    try:
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
        modules()
        guard(blocked)
        sys.path[:0] = [str(p) for p in LOCAL]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            stage = "offline_plans"
            plans()
            stage = "tests"
            tests = HERE / "tests"
            require((tests / "test_core_flow.py").is_file())
            suite = unittest.defaultTestLoader.discover(str(tests))
            count = suite.countTestCases()
            suite.run(result)
            require(result.testsRun == count > 0 and result.wasSuccessful() and result.core_flow
                    and not result.skipped and not result.expectedFailures)
            stage = "dependencies"
            modules()
            require(not blocked)
        status = "passed"
    except (Exception, SystemExit):
        pass
    report = dict(status=status, total=result.testsRun, skipped=len(result.skipped), nx_started=False)
    if status != "passed":
        report.update(stage=stage, blocked=sorted(blocked),
                      failed=[case.id() for case, _ in result.errors + result.failures])
    print(json.dumps(report, allow_nan=False))
    return 0 if status == "passed" else 2


if __name__ == "__main__":
    sys.exit(main())
