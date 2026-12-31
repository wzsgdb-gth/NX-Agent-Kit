"""Run a reviewed compute-only Python MCP server. Windows requires AppContainer."""
from concurrent.futures import Future
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time

if __package__:
    from . import mcp_format, mcp_job
else:
    import mcp_format, mcp_job

if os.name == "nt":
    if __package__:
        from . import mcp_sandbox
    else:
        import mcp_sandbox

# The trusted bootstrap must receive exactly one start byte before importing the
# staged candidate. EOF (including parent death before assignment) means stop.
_BOOT = """import sys
if sys.stdin.buffer.read(1) != b'G':
    raise SystemExit(2)
import os, runpy
# Windows rewrites AppContainer TEMP/TMP to a per-profile location on startup.
# Keep the previously documented computation-only environment under the
# read-only staging directory, including before loading any staged modules.
if os.name == 'nt':
    for key in ('TMP', 'TEMP', 'TMPDIR', 'HOME', 'USERPROFILE'):
        os.environ[key] = os.getcwd()
# Guard against accidental I/O by reviewed, computation-only Python plugins.
# This interpreter-level check is NOT a sandbox for hostile or native code.
def install_guard():
    cwd = os.getcwd()
    library = os.path.dirname(os.__file__)
    roots = tuple(os.path.normcase(os.path.abspath(path)) for path in
                  (cwd, library, *sys.path) if path)
    writes = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC | os.O_EXCL
    forbidden = (
        'socket.', 'subprocess.', 'ctypes.', 'winreg.', 'os.exec', 'os.spawn',
        'os.fork', 'os.posix_spawn', 'os.system', 'os.startfile', 'os.kill',
        'os.chdir', 'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir', 'os.truncate',
        'os.link', 'os.symlink', 'os.chmod', 'os.chown', 'os.utime', 'os.setxattr',
        'os.removexattr', 'shutil.', 'sqlite3.connect', '_winapi.CreateProcess',
    )
    def guard(event, args):
        if event == 'import' and args[0] in ('socket', '_socket', 'ctypes', '_ctypes'):
            os._exit(73)
        if event.startswith(forbidden):
            os._exit(73)
        if event in ('open', 'os.listdir', 'os.scandir'):
            if event == 'open' and args[2] & writes:
                os._exit(73)
            if not isinstance(args[0], (str, bytes)):
                os._exit(73)
            path = os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
            if not any(path == root or path.startswith(root + os.sep) for root in roots):
                os._exit(73)
            if event == 'open' and not path.endswith(('.py', '.pyc', '.zip')):
                os._exit(73)
    sys.addaudithook(guard)
install_guard()
if len(sys.argv) > 1:
    import importlib.util, os
    names = frozenset(sys.argv[1:])
    del sys.argv[1:]
    class LocalModules:
        def find_spec(self, fullname, path=None, target=None):
            if fullname in names:
                return importlib.util.spec_from_file_location(fullname, os.path.abspath(fullname + ".py"))
    sys.meta_path.append(LocalModules())
runpy.run_path('server.py', run_name='__main__')
"""

PROTOCOL = "2025-06-18"
MAX_FRAME = 65536
MAX_TEXT = 16384


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError()
    return result


def _check_json(value, depth=0):
    if depth > 32:
        raise ValueError()
    if type(value) is dict:
        for key, child in value.items():
            if type(key) is not str:
                raise ValueError()
            key.encode("utf-8")
            _check_json(child, depth + 1)
    elif type(value) is list:
        for child in value:
            _check_json(child, depth + 1)
    elif type(value) is str:
        value.encode("utf-8")
    elif type(value) is float:
        if not math.isfinite(value):
            raise ValueError()
    elif type(value) not in (bool, int, type(None)):
        raise ValueError()


def _frame(method, request_id=None, params=None):
    message = {"jsonrpc": "2.0", "method": method}
    if request_id is not None:
        message["id"] = request_id
    if params is not None:
        message["params"] = params
    return json.dumps(message, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf8") + b"\n"


def _request(proc, frame, request_id):
    proc.stdin.write(frame)
    proc.stdin.flush()
    line = proc.stdout.readline(MAX_FRAME + 1)
    if len(line) > MAX_FRAME or not line.endswith(b"\n"):
        raise ValueError()
    reply = json.loads(line.decode("utf8"), object_pairs_hook=_unique)
    _check_json(reply)
    if (type(reply) is not dict or set(reply) != {"jsonrpc", "id", "result"}
            or reply["jsonrpc"] != "2.0" or type(reply["id"]) is not int
            or reply["id"] != request_id or type(reply["result"]) is not dict):
        raise ValueError()
    return reply["result"]


def _exchange(proc, selection, call):
    tool, approved = selection
    init = _request(proc, _frame("initialize", 1, {
        "protocolVersion": PROTOCOL, "capabilities": {},
        "clientInfo": {"name": "nxak-worker", "version": "1.0.0"}}), 1)
    if (init["protocolVersion"] != PROTOCOL or type(init["capabilities"]["tools"]) is not dict
            or not all(type(init["serverInfo"][key]) is str and init["serverInfo"][key].strip()
                       for key in ("name", "version"))):
        raise ValueError()
    listing = _request(proc, _frame("notifications/initialized") + _frame("tools/list", 2, {}), 2)
    tools = listing["tools"]
    if "nextCursor" in listing or type(tools) is not list or len(tools) != len(approved):
        raise ValueError()
    schemas = {}
    for row in tools:
        name = row["name"]
        schema = row["inputSchema"]
        if name not in approved or name in schemas or schema["type"] != "object":
            raise ValueError()
        schemas[name] = schema
    if call is None:
        return schemas[tool]
    result = _request(proc, call, 3)
    content = result["content"]
    if (result.get("isError", False) is not False or type(content) is not list or len(content) != 1
            or content[0]["type"] != "text" or "structuredContent" in result):
        raise ValueError()
    text = content[0]["text"]
    if type(text) is not str or len(text.encode("utf8")) > MAX_TEXT:
        raise ValueError()
    return text


def _communicate(proc, selection, call, future):
    # Include pipe writes, response reads and graceful EOF shutdown in one deadline.
    try:
        with proc.stdout:
            with proc.stdin:
                text = _exchange(proc, selection, call)
            if proc.stdout.read(1):
                raise ValueError()
        future.set_result(text)
    except Exception:
        future.set_exception(ValueError())


def _run(folder, selection, call, deadline, modules):
    env = {key: str(folder) for key in ("TMP", "TEMP", "TMPDIR", "HOME", "USERPROFILE")}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    future = Future()
    if time.monotonic() >= deadline:
        raise TimeoutError()
    if os.name == "nt":
        # Never try Popen on a failed or unsupported AppContainer launch.
        proc = mcp_sandbox.launch(folder, env, _BOOT, modules)
    else:
        proc = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", _BOOT, *modules],
                                cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, shell=False, close_fds=True)
    try:
        return _dispatch(proc, selection, call, deadline, future)
    finally:
        if os.name == "nt":
            proc.close()


def _dispatch(proc, selection, call, deadline, future):
    io = None
    try:
        with mcp_job.limits(proc):
            if time.monotonic() >= deadline:
                raise TimeoutError()
            io = threading.Thread(target=_communicate, args=(proc, selection, call, future), daemon=True)
            proc.stdin.write(b"G")
            proc.stdin.flush()
            io.start()
            text = future.result(timeout=deadline - time.monotonic())
            if proc.wait(timeout=max(0, deadline - time.monotonic())):
                raise ValueError()
            return text
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)
        if io is not None and io.ident is not None:
            io.join(timeout=1)
        else:
            proc.stdin.close()
            proc.stdout.close()


def _cleanup(tmp, folder, original):
    # On Windows a terminated process can briefly retain its cwd (WinError 32).
    # Only repeat removal of our own temporary directory, never the MCP request.
    for delay in (0.01, 0.025, 0.05, 0.1, 0.2, None):
        try:
            tmp.cleanup()
            return
        except PermissionError as exc:
            if (delay is None or getattr(exc, "winerror", None) != 32
                    or not os.path.samestat(original, folder.lstat()) or folder.resolve() != folder):
                raise
            time.sleep(delay)


def _execute(body, tool, arguments, timeout, listing, approved):
    """Call exactly once. Failure may occur after dispatch and never permits automatic replay."""
    try:
        if (type(body) is not bytes or not 0 < len(body) <= 65536 or b"\x00" in body
                or not body.decode("utf-8-sig").strip() or type(tool) is not str
                or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", tool)
                or type(arguments) is not dict or type(timeout) not in (int, float)
                or not math.isfinite(timeout) or timeout <= 0):
            raise ValueError()
        if approved is None:
            approved = (tool,)
        if (type(approved) is not tuple or not 1 <= len(approved) <= 16 or tool not in approved
                or len(set(approved)) != len(approved)):
            raise ValueError()
        _check_json(arguments)
        raw = json.dumps(arguments, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        if len(raw.encode("utf8")) > 16384:
            raise ValueError()
        call = _frame("tools/call", 3, {"name": tool, "arguments": arguments})
        deadline = time.monotonic() + timeout
        tmp = tempfile.TemporaryDirectory(prefix="nxak-mcp-")
        folder = Path(tmp.name).resolve()
        original = folder.lstat()
        try:
            files = mcp_format.sources(body)
            for name, content in files.items():
                with (folder / name).open("xb") as stream:
                    stream.write(content)
            modules = [name[:-3] for name in files if name != "server.py"]
            return _run(folder, (tool, approved), None if listing else call, deadline, modules)
        finally:
            _cleanup(tmp, folder, original)
    except Exception:
        raise ValueError("mcp_call_failed_no_retry") from None

def invoke(body: bytes, tool: str, arguments: dict, *, timeout=8, approved=None) -> str:
    return _execute(body, tool, arguments, timeout, False, approved)


def probe(body: bytes, tool: str, *, timeout=8, approved=None) -> dict:
    """Launch reviewed code for a handshake and listing only."""
    return _execute(body, tool, {}, timeout, True, approved)
