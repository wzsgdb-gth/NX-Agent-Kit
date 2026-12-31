"""Windows resource limits for a newly spawned worker waiting for its start byte."""
from contextlib import contextmanager
import os

PROCESS_MEMORY = 128 * 1024 * 1024
# Independent of the host's elapsed-time deadline. Windows measures per-process
# user-mode CPU time in 100 ns units, summed across the worker's threads.
PROCESS_CPU_MS = 8000

if os.name == "nt":
    import ctypes as c
    from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR, LPVOID

    _EXTENDED_LIMIT_INFORMATION = 9
    _PROCESS_TIME = 0x00000002
    _PRIORITY_CLASS = 0x00000020
    _BELOW_NORMAL = 0x00004000
    _ACTIVE_PROCESS = 0x00000008
    _PROCESS_MEMORY = 0x00000100
    _KILL_ON_JOB_CLOSE = 0x00002000
    _FLAGS = _ACTIVE_PROCESS | _PROCESS_MEMORY | _KILL_ON_JOB_CLOSE | _PROCESS_TIME | _PRIORITY_CLASS

    class _BasicLimits(c.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", c.c_int64),
            ("PerJobUserTimeLimit", c.c_int64),
            ("LimitFlags", DWORD),
            ("MinimumWorkingSetSize", c.c_size_t),
            ("MaximumWorkingSetSize", c.c_size_t),
            ("ActiveProcessLimit", DWORD),
            ("Affinity", c.c_size_t),
            ("PriorityClass", DWORD),
            ("SchedulingClass", DWORD),
        ]

    class _ExtendedLimits(c.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", c.c_uint64 * 6),
            ("ProcessMemoryLimit", c.c_size_t),
            ("JobMemoryLimit", c.c_size_t),
            ("PeakProcessMemoryUsed", c.c_size_t),
            ("PeakJobMemoryUsed", c.c_size_t),
        ]

    _kernel = c.WinDLL("kernel32", use_last_error=True)

    def _check(result, function, args):
        if not result:
            raise c.WinError(c.get_last_error())
        return result

    def _api(name, result, *args):
        fn = getattr(_kernel, name)
        fn.argtypes = args
        fn.restype = result
        fn.errcheck = _check
        return fn

    _create = _api("CreateJobObjectW", HANDLE, LPVOID, LPCWSTR)
    _set = _api("SetInformationJobObject", BOOL, HANDLE, c.c_int, LPVOID, DWORD)
    _assign = _api("AssignProcessToJobObject", BOOL, HANDLE, HANDLE)
    _query = _api("QueryInformationJobObject", BOOL, HANDLE, c.c_int, LPVOID, DWORD, c.POINTER(DWORD))
    _member = _api("IsProcessInJob", BOOL, HANDLE, HANDLE, c.POINTER(BOOL))
    _close = _api("CloseHandle", BOOL, HANDLE)

    def _configure(job, process):
        request = _ExtendedLimits()
        request.BasicLimitInformation.LimitFlags = _FLAGS
        request.BasicLimitInformation.ActiveProcessLimit = 1
        request.BasicLimitInformation.PerProcessUserTimeLimit = PROCESS_CPU_MS * 10_000
        request.BasicLimitInformation.PriorityClass = _BELOW_NORMAL
        request.ProcessMemoryLimit = PROCESS_MEMORY
        _set(job, _EXTENDED_LIMIT_INFORMATION, c.byref(request), c.sizeof(request))
        _assign(job, process)
        actual = _ExtendedLimits()
        member = BOOL()
        _member(process, job, c.byref(member))
        _query(job, _EXTENDED_LIMIT_INFORMATION, c.byref(actual), c.sizeof(actual), None)
        if (not member.value or actual.BasicLimitInformation.LimitFlags != _FLAGS
                or actual.BasicLimitInformation.ActiveProcessLimit != 1
                or actual.BasicLimitInformation.PerProcessUserTimeLimit != PROCESS_CPU_MS * 10_000
                or actual.BasicLimitInformation.PriorityClass != _BELOW_NORMAL
                or actual.ProcessMemoryLimit != PROCESS_MEMORY):
            raise OSError("worker job limits not confirmed")


@contextmanager
def limits(proc):
    """Only release the worker's startup gate after entering this context."""
    if os.name != "nt":
        yield
        return

    # Borrow Popen's original process handle. Never reopen a possibly reused PID.
    job = _create(None, None)
    try:
        _configure(job, int(proc._handle))
        yield
    finally:
        _close(job)
