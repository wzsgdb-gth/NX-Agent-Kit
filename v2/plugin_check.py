"""Isolated optional plugin acceptance. Run with the SDK interpreter and -I -B."""
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
MODULES = ("test_plugin_suite", "test_plugins", "test_plugins_live")
DEFAULT = "test_plugins_live.PluginsLive.test_default_denies_enabled_plugins"
SWITCH = "test_plugins_live.PluginsLive.test_shared_connection_hot_switch"


REQUIRED = {
    DEFAULT, SWITCH,
    "test_plugins.PluginCommands.test_profile_requires_explicit_dependencies",
    "test_plugins_live.PluginsLive.test_dependency_rechecked_on_same_connection",
    "test_plugins_live.PluginsLive.test_digest_pinned_session",
    "test_plugins.PluginCommands.test_pins_select_enabled_revisions",
    "plugin_suite_grant_policy.GrantTests.test_reject_conflicting_grants",
    "plugin_suite_mcp_job.JobTests.test_active_process_limit",
    "plugin_suite_mcp_job.JobTests.test_memory_limit",
    "plugin_suite_mcp_job.JobTests.test_close_terminates_active_worker",
    "plugin_suite_mcp_worker.Worker.test_failed_limits_never_release_server_or_retry",
    "plugin_suite_mcp_worker.Worker.test_cleanup_sharing_violation_does_not_replay",
}


if os.name == "nt":
    REQUIRED.update({
        "plugin_suite_mcp_sandbox.SandboxAcceptance.test_separate_worker_stages",
        "plugin_suite_mcp_sandbox.SandboxAcceptance.test_unconfirmed_token_never_resumed",
        "plugin_suite_mcp_worker.Worker.test_failed_container_never_releases_or_falls_back",
        "plugin_suite_mcp_sandbox.SandboxAcceptance.test_private_files_staged_files_and_ipv4",
        "plugin_suite_mcp_sandbox.SandboxAcceptance.test_private_files_staged_files_and_ipv6",
    })


class Result(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.passed = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.add(test.id())


def check():
    sys.path.insert(0, str(HERE))
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in MODULES:
        spec = importlib.util.spec_from_file_location(name, HERE / "tests" / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        tests = loader.loadTestsFromModule(module)
        if loader.errors or not tests.countTestCases():
            raise ValueError()
        suite.addTests(tests)
    count = suite.countTestCases()
    result = suite.run(Result())
    if (not result.wasSuccessful() or result.skipped or result.expectedFailures
            or result.testsRun != count or len(result.passed) != count
            or not REQUIRED <= result.passed):
        raise ValueError()
    return dict(status="passed", total=count, skipped=0, default_denied=True, hot_switch=True,
                digest_pinning=True, worker_start_gate=True, windows_job_verified=(os.name == "nt"),
                windows_sandbox_verified=(os.name == "nt"))


def main():
    try:
        with open(os.devnull, "w", encoding="utf8") as sink, redirect_stdout(sink), redirect_stderr(sink):
            report = check()
    except (Exception, SystemExit):
        report = dict(status="failed")
    print(json.dumps(report, separators=(",", ":")))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
