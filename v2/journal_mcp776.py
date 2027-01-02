# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Standard MCP source review. Never submit a journal to NX from this role."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import csharp_compile776
import journal_compile776
import journal_policy776
import journal_review776


def _denied(reason="compiler_unavailable_or_unverified"):
    return dict(status="rejected", execution_authorized=False, source_executed=False,
                nx_started=False, retry_allowed=False, reason=reason)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate fields")
    return result


def _valid_diagnostic(item):
    return (type(item) is dict and set(item) == {"code", "line", "column"}
            and type(item["code"]) is str and re.fullmatch(r"CS[0-9]{4}", item["code"])
            and all(type(item[k]) is int and 1 <= item[k] <= 65537 for k in ("line", "column")))


def _decode(completed, digest, size, build):
    if len(completed.stdout) > 2048:
        return _denied()
    report = json.loads(completed.stdout, object_pairs_hook=_unique)
    scope = "framework64_csc_compile_only" if build else "cpython312_compile_only"
    expected = dict(scope=scope, source_sha256=digest, byte_count=size, source_executed=False,
                    execution_authorized=False, nx_started=False, retry_allowed=False,
                    worker_checks_passed=True, cleanup_verified=True)
    if build:
        expected["reference_build"] = build
    if type(report) is not dict or any(type(report.get(k)) is not type(v) or report[k] != v
                                       for k, v in expected.items()):
        return _denied()
    status = report.get("status")
    if build:
        if completed.returncode == 1 and status == "compile_error":
            issues = report.get("diagnostics")
            if type(issues) is not list or not 1 <= len(issues) <= 12 or not all(
                    _valid_diagnostic(item) for item in issues):
                return _denied()
            expected["diagnostics"] = issues
        elif (completed.returncode, status) != (0, "compile_valid"):
            return _denied()
    elif completed.returncode == 1 and status == "syntax_error":
        fields = [report.get(key) for key in ("reason", "line", "column")]
        expected.update(journal_compile776._parse(json.dumps(fields).encode("ascii")))
    elif (completed.returncode, status) != (0, "syntax_valid"):
        return _denied()
    expected["status"] = status
    return expected if expected == report else _denied()


def _diagnostics(raw, digest, *, csharp=False, root=None):
    # Only the server's configuration can bind an NX install. No environment
    # fallback, reference paths from source, compiler flags or fake grants.
    if csharp and root is None:
        return _denied("configured_nx_root_required")
    if sys.platform != "win32":
        return _denied()
    script = Path(__file__).absolute().with_name(
        "csharp_compile776.py" if csharp else "journal_compile776.py")
    try:
        if script.resolve(strict=True) != script or script.stat().st_nlink != 1:
            return _denied()
        args = [sys.executable, "-I", "-S", "-B", str(script)]
        build = None
        if csharp:
            path, build = csharp_compile776.installation(root)
            args.extend(["--nx-root", str(path)])
        completed = subprocess.run(
            args, input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=45,
            cwd=str(script.parent), creationflags=subprocess.CREATE_NO_WINDOW)
        return _decode(completed, digest, len(raw), build)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return _denied()


def bind_review(root):
    selected = Path(root) if root is not None else None

    def nxak_journal_review(language: str, source: str, python_version: str = "",
                            compile_check: bool = False) -> dict[str, object]:
        """Review UTF-8 Python or C# text (language=python/csharp), up to 64 KiB.
        Optional compile_check uses isolated CPython 3.12 syntax diagnostics or
        pinned Framework64 csc and configured NXOpen references. No execution or NX launch.
        Do not send secrets, production paths or proprietary source.
        """
        report = journal_review776.review(language, source, python_version=python_version or None)
        report["admission"] = journal_policy776.admit(language)
        if report["status"] == "limit_exceeded":
            return report
        raw = source.encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        report["source_sha256"] = digest
        if compile_check is True:
            if report["status"] in ("unsupported_target", "syntax_error"):
                report["host_compile"] = dict(status="skipped", execution_authorized=False,
                                              reason="invalid_source_or_target")
                return report
            if language == "csharp":
                try:
                    csharp_compile776._review(raw)
                except (ValueError, UnicodeError):
                    result = _denied("source_review")
                else:
                    result = _diagnostics(raw, digest, csharp=True, root=selected)
            else:
                result = _diagnostics(raw, digest)
            report["host_compile"] = result
            status = result["status"]
            if status not in ("syntax_valid", "compile_valid"):
                report["static_status"] = report["status"]
                report["status"] = {"syntax_error": "host_syntax_error",
                                    "compile_error": "host_compile_error"}.get(status, "compile_rejected")
        return report

    return nxak_journal_review


nxak_journal_review = bind_review(None)


def nxak_plan_program(source: str) -> dict[str, object]:
    """Expand a bounded modeling program offline, no Python execution or NX launch.

    Look up local references via the API connector's dev_api_index, dev_api_search
    and dev_api_detail. This planner accepts only supported emit operations.
    At most 16 KiB. Use variables, sin/cos (radians), sind/cosd (degrees),
    for i in range(n), emit("box",l=40,w=30,h=10) then more compound operations
    and final expect(volume_mm3). No imports, attributes or I/O. Review the
    expanded dimensions before passing submit_arguments to nx_background_submit.
    """
    import background_shapes
    import program776
    plan = program776.compile_plan(source)
    request = {"shape": "compound", "params": plan}
    digest = background_shapes.digest(request)
    return dict(scope="static_plan_only", source_executed=False, submitted=False,
                execution_verified=False, nx_started=False, step_count=len(plan["steps"]),
                source_sha256=hashlib.sha256(source.encode()).hexdigest(),
                submit_arguments=dict(request, program_digest=digest))
