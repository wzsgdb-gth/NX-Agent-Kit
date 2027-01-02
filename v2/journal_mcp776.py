# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Standard MCP source review. Never submit a journal to NX from this role."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import journal_policy776
import journal_review776


def _diagnostics(raw, digest):
    # The isolated bootstrap requires -S. Pass no source in arguments or environment.
    denied = dict(status="rejected", execution_authorized=False, source_executed=False,
                  reason="compiler_unavailable_or_unverified")
    if sys.platform != "win32":
        return denied
    script = Path(__file__).absolute().with_name("journal_compile776.py")
    try:
        if script.resolve(strict=True) != script or script.stat().st_nlink != 1:
            return denied
        completed = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(script)], input=raw,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=35,
            cwd=str(script.parent), creationflags=subprocess.CREATE_NO_WINDOW)
        if len(completed.stdout) > 2048:
            return denied
        report = json.loads(completed.stdout)
        if (not isinstance(report, dict) or report.get("source_sha256") != digest
                or report.get("source_executed") is not False
                or report.get("execution_authorized") is not False
                or report.get("nx_started") is not False
                or report.get("worker_checks_passed") is not True
                or report.get("cleanup_verified") is not True
                or (completed.returncode, report.get("status")) not in
                ((0, "syntax_valid"), (1, "syntax_error"))):
            return denied
        return report
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return denied


def nxak_journal_review(language: str, source: str, python_version: str = "",
                        compile_check: bool = False) -> dict[str, object]:
    """Review local Python or C# text. language=python/csharp. No execution or NX launch.
    Optional compile_check uses an isolated host Python 3.12 syntax check only.
    Limit 64 KiB. Do not send secrets, production paths or proprietary source.
    """
    report = journal_review776.review(language, source, python_version=python_version or None)
    report["admission"] = journal_policy776.admit(language)
    if report["status"] == "limit_exceeded":
        return report
    raw = source.encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    report["source_sha256"] = digest
    if compile_check:
        if language == "python" and report["status"] not in ("unsupported_target", "syntax_error"):
            report["host_compile"] = _diagnostics(raw, digest)
            status = report["host_compile"]["status"]
            if status != "syntax_valid":
                report["static_status"] = report["status"]
                report["status"] = "host_syntax_error" if status == "syntax_error" else "compile_rejected"
        else:
            report["host_compile"] = dict(status="skipped", execution_authorized=False,
                                          reason="unsupported_language_or_invalid_target")
    return report
