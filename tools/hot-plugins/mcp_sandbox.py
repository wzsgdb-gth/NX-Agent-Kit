# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Start one zero-capability Windows AppContainer worker.

The host grants the per-launch package RX access to its fresh runtime only.
Normal AppContainer rules apply to OS and explicitly package-visible resources.
Delete the transient profile after exit. No changes to existing profiles, firewall,
Python installation or system policy. See
https://learn.microsoft.com/windows/win32/secauthz/implementing-an-appcontainer
"""
from contextlib import ExitStack
import ctypes as c
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR, LPVOID, WORD
from functools import lru_cache
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
import zipfile


def _api(dll, name, result, *types):
    f = getattr(dll, name)
    f.restype = result
    f.argtypes = types
    return f


def _check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


if os.name == "nt":
    import msvcrt
    import _winapi
    _kernel = c.WinDLL("kernel32", use_last_error=True)
    _adv = c.WinDLL("advapi32", use_last_error=True)
    _userenv = c.WinDLL("userenv", use_last_error=True, winmode=0x800)
    _free = _api(_kernel, "LocalFree", LPVOID, LPVOID)
    _free_sid = _api(_adv, "FreeSid", LPVOID, LPVOID)
    _create_profile = _api(_userenv, "CreateAppContainerProfile", c.c_long, LPCWSTR, LPCWSTR, LPCWSTR, LPVOID, DWORD, LPVOID)
    _delete_profile = _api(_userenv, "DeleteAppContainerProfile", c.c_long, LPCWSTR)
    _sid_text = _api(_adv, "ConvertSidToStringSidW", BOOL, LPVOID, LPVOID)
    _from_sddl = _api(_adv, "ConvertStringSecurityDescriptorToSecurityDescriptorW",
                      BOOL, LPCWSTR, DWORD, LPVOID, LPVOID)
    _token_info = _api(_adv, "GetTokenInformation", BOOL, HANDLE, DWORD, LPVOID, DWORD, LPVOID)
    _open_token = _api(_adv, "OpenProcessToken", BOOL, HANDLE, DWORD, LPVOID)
    _equal = _api(_adv, "EqualSid", BOOL, LPVOID, LPVOID)
    _mkdir = _api(_kernel, "CreateDirectoryW", BOOL, LPCWSTR, LPVOID)
    _init = _api(_kernel, "InitializeProcThreadAttributeList", BOOL, LPVOID, DWORD, DWORD, LPVOID)
    _update = _api(_kernel, "UpdateProcThreadAttribute", BOOL, LPVOID, DWORD, c.c_size_t,
                   LPVOID, c.c_size_t, LPVOID, LPVOID)
    _delete = _api(_kernel, "DeleteProcThreadAttributeList", None, LPVOID)
    _spawn = _api(_kernel, "CreateProcessW", BOOL, LPCWSTR, LPVOID, LPVOID,
                  LPVOID, BOOL, DWORD, LPVOID, LPCWSTR, LPVOID, LPVOID)
    _volume = _api(_kernel, "GetVolumeInformationW", BOOL, LPCWSTR, LPVOID, DWORD,
                   LPVOID, LPVOID, LPVOID, LPVOID, DWORD)
    _resume = _api(_kernel, "ResumeThread", DWORD, HANDLE)


class _SecurityAttributes(c.Structure):
    _fields_ = [("length", DWORD), ("descriptor", LPVOID), ("inherit", BOOL)]


class _Capabilities(c.Structure):
    _fields_ = [("sid", LPVOID), ("caps", LPVOID), ("count", DWORD), ("reserved", DWORD)]


class _Startup(c.Structure):
    _fields_ = [
        ("cb", DWORD), ("reserved", LPVOID), ("desktop", LPVOID), ("title", LPVOID),
        ("xy", DWORD * 7), ("flags", DWORD), ("show", WORD), ("cb_reserved", WORD),
        ("reserved2", LPVOID), ("stdin", HANDLE), ("stdout", HANDLE), ("stderr", HANDLE),
        ("attributes", LPVOID),
    ]


class _Info(c.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", DWORD), ("tid", DWORD)]


def _query(process, kind):
    token = HANDLE()
    _check(_open_token(process, 8, c.byref(token)))  # TOKEN_QUERY
    try:
        buffer = c.create_string_buffer(4 if kind == 29 else 1024)
        size = DWORD()
        _check(_token_info(token, kind, buffer, len(buffer), c.byref(size)))
        return buffer
    finally:
        _winapi.CloseHandle(token.value)


def _verify(process, sid):
    # TokenIsAppContainer, TokenCapabilities
    for kind, value in ((29, 1), (30, 0)):
        if DWORD.from_buffer(_query(process, kind)).value != value:
            raise OSError("AppContainer or zero-capability token not confirmed")
    app = _query(process, 31)  # TokenAppContainerSid
    if not _equal(LPVOID.from_buffer(app), sid):
        raise OSError("unexpected package identity")


def _sid_string(sid):
    ptr = LPVOID()
    _check(_sid_text(sid, c.byref(ptr)))
    try:
        return c.wstring_at(ptr)
    finally:
        _free(ptr)


def _create_private(path, sid):
    flags = DWORD()
    _check(_volume(path.anchor, None, 0, None, None, c.byref(flags), None, 0))
    if not flags.value & 8:  # FILE_PERSISTENT_ACLS
        raise OSError("staging requires a volume with persistent ACLs")
    user = _query(-1, 1)  # current process TokenUser
    owner = _sid_string(LPVOID.from_buffer(user))
    package = _sid_string(sid)
    sddl = f"D:P(A;OICI;FA;;;{owner})(A;OICI;FRFX;;;{package})"
    descriptor = LPVOID()
    _check(_from_sddl(sddl, 1, c.byref(descriptor), None))
    try:
        attrs = _SecurityAttributes(c.sizeof(_SecurityAttributes), descriptor, False)
        _check(_mkdir(str(path), c.byref(attrs)))
    finally:
        _free(descriptor)


@lru_cache(maxsize=1)
def _library(base):
    # Trusted base CPython only. No site-packages, venv, PYTHONPATH or local modules.
    buf = io.BytesIO()
    lib = base / "Lib"
    with zipfile.ZipFile(buf, "w") as archive:
        for name in sorted(sys.stdlib_module_names):
            src = lib / (name + ".py")
            if src.is_file():
                archive.write(src, src.name)
        for name in ("encodings", "collections", "re", "json", "importlib", "ctypes",
                     "urllib", "xml", "xml/etree", "xml/parsers", "html", "logging"):
            for src in sorted((lib / name).glob("*.py")):
                archive.write(src, src.relative_to(lib))
    return buf.getvalue()


def _runtime(folder, sid, modules):
    path = folder / "runtime"
    _create_private(path, sid)
    base = Path(sys._base_executable).resolve().parent

    def write(name, content):
        with (path / name).open("xb") as f:
            f.write(content)

    write("python.exe", (base / "python.exe").read_bytes())
    write("python312.dll", (base / "python312.dll").read_bytes())
    # Some Windows distributions rely on the system VC redistributable.
    for name in ("python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        if (base / name).is_file():
            write(name, (base / name).read_bytes())
    for name in ("_decimal.pyd", "_socket.pyd", "select.pyd", "_ctypes.pyd", "libffi-8.dll",
                 "unicodedata.pyd", "_elementtree.pyd", "pyexpat.pyd"):
        src = base / "DLLs" / name
        if src.is_file() or name in ("_socket.pyd", "select.pyd"):
            write(name, src.read_bytes())
    write("stdlib.zip", _library(base))
    write("python312._pth", b"stdlib.zip\n.\n")
    for name in ["server", *modules]:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", name) or name in sys.stdlib_module_names:
            raise ValueError("invalid staged module")
        source = folder / (name + ".py")
        if source.resolve(strict=True) != source or not source.is_file():
            raise ValueError("invalid staged source")
        write(source.name, source.read_bytes())
    return path


def _attributes(stack, sid, handles):
    size = c.c_size_t()
    _init(None, 2, 0, c.byref(size))
    attributes = c.create_string_buffer(size.value)
    _check(_init(attributes, 2, 0, c.byref(size)))
    stack.callback(_delete, attributes)
    attrs = ((0x20009, _Capabilities(sid, None, 0, 0)),
             (0x20002, (HANDLE * len(handles))(*handles)))
    for key, data in attrs:
        _check(_update(attributes, 0, key, c.byref(data), c.sizeof(data), None, None))
    return attributes, attrs


def _cleanup_profile(name):
    # Profile handles may outlive process exit briefly. Do not rerun the worker.
    for delay in (0, .02, .08, .2):
        if delay:
            time.sleep(delay)
        if _delete_profile(name) == 0:
            return
    raise OSError("temporary AppContainer profile cleanup failed")


class _Process:
    def __init__(self, info, stdin, stdout, args):
        self.stdin, self.stdout, self.args = stdin, stdout, args
        self._handle, self.pid, self.returncode = info.process, info.pid, None

    def wait(self, timeout=None):
        if self.returncode is None:
            ms = 0xffffffff if timeout is None else max(0, int(timeout * 1000))
            if _winapi.WaitForSingleObject(self._handle, ms) != 0:
                raise subprocess.TimeoutExpired(self.args, timeout)
            self.returncode = _winapi.GetExitCodeProcess(self._handle)
        return self.returncode

    def poll(self):
        try:
            return self.wait(0)
        except subprocess.TimeoutExpired:
            return None

    def kill(self):
        if self.poll() is None:
            try:
                _winapi.TerminateProcess(self._handle, 1)
            except PermissionError:
                self.wait(2)  # Job termination can precede signalling the handle.

    def close(self):
        if self._handle is not None:
            try:
                self.kill()
                self.wait(2)
            finally:
                _winapi.CloseHandle(self._handle)
                self._handle = None
                try:
                    self.stdout.close()
                    self.stdin.close()
                finally:
                    if hasattr(self, "name"):
                        _cleanup_profile(self.name)


def launch(folder, env, bootstrap, modules):
    """Return a verified Windows AppContainer process. Its first command must wait for the host gate."""
    if os.name != "nt" or sys.version_info[:2] != (3, 12):
        raise OSError("Windows CPython 3.12 required")
    folder = Path(folder).resolve(strict=True)
    with ExitStack() as owned, ExitStack() as stack:
        sid = LPVOID()
        name = "NXAK.MCP." + uuid.uuid4().hex
        if _create_profile(name, name, name, None, 0, c.byref(sid)) != 0 or not sid:
            raise OSError("package identity unavailable")
        owned.callback(_cleanup_profile, name)
        stack.callback(_free_sid, sid)
        cwd = _runtime(folder, sid, modules)
        # Ignore caller-supplied variables. Windows needs LOCALAPPDATA for profile setup.
        environment = {key: str(cwd) for key in
                       ("TMP", "TEMP", "TMPDIR", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA")}
        environment["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        block = c.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(environment.items())))
        exe = str(cwd / "python.exe")
        args = [exe, "-I", "-S", "-B", "-c", bootstrap, *modules]
        cmd = c.create_unicode_buffer(subprocess.list2cmdline(args))
        r, w = os.pipe()
        stack.callback(os.close, r)
        stdin = owned.enter_context(os.fdopen(w, "wb"))
        r_out, w_out = os.pipe()
        stack.callback(os.close, w_out)
        stdout = owned.enter_context(os.fdopen(r_out, "rb"))
        null = stack.enter_context(open(os.devnull, "wb"))
        handles = [msvcrt.get_osfhandle(fd) for fd in (r, w_out, null.fileno())]
        for handle in handles:
            os.set_handle_inheritable(handle, True)
        attrs, keepalive = _attributes(stack, sid, handles)
        spec = _Startup()
        spec.cb = c.sizeof(spec)
        spec.stdin, spec.stdout, spec.stderr = handles
        spec.flags = 0x100
        spec.attributes = c.addressof(attrs)
        info = _Info()
        # Extended startup, no window, Unicode environment, suspended for token verification.
        _check(_spawn(exe, cmd, None, None, True, 0x08080404, block, str(cwd),
                      c.byref(spec), c.byref(info)))
        stack.callback(_winapi.CloseHandle, info.thread)
        proc = _Process(info, stdin, stdout, args)
        owned.callback(proc.close)
        _verify(proc._handle, sid)
        if _resume(info.thread) != 1:
            raise OSError("cannot resume isolated worker")
        proc.name = name
        owned.pop_all()
        return proc
