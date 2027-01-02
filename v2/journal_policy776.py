# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Read-only Windows prerequisites and fail-closed policy for generated Journals.

The host is usually a normal MCP server. Its environment, including a token or
Job inherited from a client, never attests the NX worker or the compiler.
No code, executable, path, PID, approval bit or tool-supplied report is input.
Existing packaged, fixed-recipe Journals use their own trusted routing.
"""

import os
import sys


def _windows_host():
    import ctypes as c
    from ctypes.wintypes import BOOL, DWORD, HANDLE, LPVOID

    # LOAD_LIBRARY_SEARCH_SYSTEM32. Never resolve helpers from cwd or PATH.
    kernel, adv, env = (c.WinDLL(name, use_last_error=True, winmode=0x800)
                        for name in ("kernel32.dll", "advapi32.dll", "userenv.dll"))

    def api(dll, name, result, *types):
        fn = getattr(dll, name)
        fn.restype, fn.argtypes = result, types
        return fn

    def checked(result):
        if not result:
            raise c.WinError(c.get_last_error())

    open_token = api(adv, "OpenProcessToken", BOOL, HANDLE, DWORD, LPVOID)
    get_info = api(adv, "GetTokenInformation", BOOL, HANDLE, DWORD, LPVOID, DWORD, LPVOID)
    close = api(kernel, "CloseHandle", BOOL, HANDLE)
    in_job = api(kernel, "IsProcessInJob", BOOL, HANDLE, HANDLE, LPVOID)
    current = api(kernel, "GetCurrentProcess", HANDLE)()
    member = BOOL()
    checked(in_job(current, None, c.byref(member)))
    token = HANDLE()
    checked(open_token(current, 8, c.byref(token)))  # TOKEN_QUERY only
    try:
        def value(kind):
            # DWORD for scalar flags, first DWORD of TOKEN_GROUPS for capability count.
            data = c.create_string_buffer(65536 if kind == 30 else 4)
            actual = DWORD()
            checked(get_info(token, kind, data, len(data), c.byref(actual)))
            if not 4 <= actual.value <= len(data) or (kind != 30 and actual.value != 4):
                raise ValueError("incomplete token information")
            n = DWORD.from_buffer(data).value
            if kind == 30:
                # TOKEN_GROUPS entries are SID_AND_ATTRIBUTES. Do not resolve SIDs.
                if n * 2 * c.sizeof(LPVOID) > actual.value - 4:
                    raise ValueError("truncated capability list")
                return n
            if n not in (0, 1):
                raise ValueError("invalid token flag")
            return bool(n)

        elevated = value(20)  # TokenElevation
        container = value(29)  # TokenIsAppContainer
        count = value(30) if container else None  # TokenCapabilities
    finally:
        checked(close(token))

    # Check exports only. Do not create a profile, process, job or file.
    def exports(dll, names):
        return all(hasattr(dll, name) for name in names.split())

    return dict(
        elevated=elevated, in_job=bool(member.value), appcontainer=container,
        capability_count=count,
        profile_api=exports(env, "CreateAppContainerProfile DeleteAppContainerProfile"),
        launch_api=exports(kernel, "InitializeProcThreadAttributeList UpdateProcThreadAttribute "
                                  "DeleteProcThreadAttributeList CreateProcessW ResumeThread"),
        job_api=exports(kernel, "CreateJobObjectW SetInformationJobObject QueryInformationJobObject "
                               "AssignProcessToJobObject TerminateJobObject"),
        acl_api=exports(adv, "ConvertStringSecurityDescriptorToSecurityDescriptorW GetNamedSecurityInfoW"),
    )


def probe():
    """Return local diagnostics only. Never infer isolation from OS version or a host token."""
    report = dict(scope="generated_journal", host=None, execution_authorized=False,
                  nx_started=False, retry_allowed=False, isolation_verified=False)
    if sys.platform != "win32" or os.name != "nt":
        return dict(report, reason="windows_required")
    try:
        host = _windows_host()
    except (OSError, ImportError, AttributeError, ValueError, OverflowError, RuntimeError):
        return dict(report, reason="host_probe_failed")
    required = ("profile_api", "launch_api", "job_api", "acl_api")
    missing = [name for name in required if not host[name]]
    return dict(report, host=host, missing_apis=missing,
                reason="windows_apis_missing" if missing else "nx_worker_isolation_unverified")


def admit(language, target="background"):
    """Reject generated source until a trusted launcher can bind checks to the actual process.

    An eventual launcher must enforce separate source review, staged ACLs, verified
    suspended worker identity, Job limits, blocked network and audited output import.
    Never make a positive decision here based on a probe of the caller.
    """
    if type(language) is not str or language not in ("python", "csharp"):
        raise ValueError("expected python or csharp")
    if type(target) is not str or target not in ("background", "foreground"):
        raise ValueError("expected background or foreground")
    result = probe()
    if target == "foreground":
        result["reason"] = "interactive_session_not_isolated"
    return dict(result, language=language, target=target, status="denied",
                execution_authorized=False, isolation_verified=False, retry_allowed=False,
                next_action="use_reviewed_fixed_operations_or_stop")

def require_isolation(language, target="background"):
    """Mandatory barrier before compiling or running generated source.

    Keep this independent from the diagnostic result, which is mutable and must
    never be used as a grant. A future checked launcher should own both process
    creation and admission, without returning a reusable approval to the caller.
    """
    decision = admit(language, target)
    raise PermissionError(decision["reason"])
