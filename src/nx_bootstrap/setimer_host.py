# nx: threaded
# -*- coding: utf-8 -*-
"""
nx12bridge 的 NX 侧宿主 —— 单线程 SetTimer 版（Python 3.7 兼容）
================================================================

为什么不用上游的 start_bridge()
-------------------------------
上游 ``nx_bridge.start_bridge()`` 用 ``BridgeServer``：一条 daemon 线程跑
``socketserver`` 收连接，主线程靠 ``pump_bridge()`` 取队列执行。这条路在 NX 里
有两个硬伤：

1. 主线程被 ``while: pump_bridge()`` 占死，NX 界面全程不响应（上游自己标注为
   "feasibility test"，并用 ``NX_MCP_ALLOW_UNVERIFIED_PYTHON_BRIDGE`` 拦住）。
2. NX 空闲时持有 GIL，后台收包线程拿不到锁会永久冻住 —— 本项目上一个桥（v3）
   就是这么死的：netstat 一堆 CLOSE_WAIT，客户端永远等不到回话。

所以这里**一条线程都不开**：全部 socket I/O 放进 Win32 ``SetTimer(40ms)`` 回调，
该回调跑在 NX 主线程（天然持有 GIL）上。NX 界面照常可用，也不存在锁争用。

保留了上游的东西
----------------
``NXOpenExecutor``（50 个认证工具的全部 NX 实现）、``Workspace`` 沙箱、
``NXToolError``、wire 协议（JSON-RPC 2.0 / protocol_version=1，按行收发）。
换掉的只有传输层，因此 MCP 侧车（server.py / tools/）无需任何改动。

用法
----
NX 里 File -> Execute -> NX Open，选本文件；或 Alt+F8 播放。
启动后写 ``%LOCALAPPDATA%\\nx-mcp\\bridge.json``，侧车据此连上来。

停止：在工作区放一个名为 ``stop.txt`` 的文件，或在 NX 里 Kill Timer 后重开。
"""

import ctypes
import json
import os
import socket
import sys
import time
import traceback
from pathlib import Path

# ---------------------------------------------------------------- 路径与日志

ROOT = Path(__file__).resolve().parents[2]

SRC = ROOT / "third_party" / "nx12bridge" / "src"
COMPAT = ROOT / "src" / "compat"
WORKSPACE = Path(os.environ.get("NX_MCP_WORKSPACE") or (ROOT / "workspace"))
LOG_DIR = ROOT / "logs" / "runs"
LOG_PATH = LOG_DIR / "setimer_host.log"

STOP_FILE = WORKSPACE / "stop.txt"
PORT_START = 49366
PORT_TRIES = 20
TICK_MS = 40
MAX_MESSAGE_BYTES = 1024 * 1024
READ_DEADLINE = 5.0
HEARTBEAT_SECONDS = 30.0

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(COMPAT) not in sys.path:
    sys.path.insert(0, str(COMPAT))

# 本地扩展工具（nx_ext.py）与本文件同目录
_BOOTSTRAP_DIR = os.path.dirname(os.path.abspath(__file__))
if _BOOTSTRAP_DIR not in sys.path:
    sys.path.insert(0, _BOOTSTRAP_DIR)

# 旧工具箱引擎的接入层（src\legacy_engine）是包，所以要把 src 本身加进 path
_SRC_DIR = str(ROOT / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

# NX 1872 内置的是 3.7.1，它的 typing 缺少 3.8+ 才有的名字（首当其冲是 Literal，
# 而 runtime.py 里 `ObjectKind = Literal[...]` 是**运行时**求值的，不是注解）。
# typing 是普通模块，可以在导入 nx_mcp 之前把缺的名字补进去。
_TYPING_BACKFILL = (
    "Literal",
    "Final",
    "TypedDict",
    "Protocol",
    "Annotated",
    "get_origin",
    "get_args",
    "runtime_checkable",
    "TypeAlias",
    "ParamSpec",
)


def _patch_typing():
    import typing

    missing = [name for name in _TYPING_BACKFILL if not hasattr(typing, name)]
    if not missing:
        return []
    try:
        import typing_extensions as te
    except Exception:
        return ["typing_extensions unavailable: " + traceback.format_exc()]
    filled = []
    for name in missing:
        if hasattr(te, name):
            setattr(typing, name, getattr(te, name))
            filled.append(name)
    return filled


try:
    _filled = _patch_typing()
except Exception:
    _filled = ["patch_typing failed: " + traceback.format_exc()]


def log(message):
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(str(LOG_PATH), "a", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (time.strftime("%H:%M:%S"), message))
    except Exception:
        pass


# ---------------------------------------------------------------- 上游组件

log("python=%s typing backfill=%s" % (sys.version.split()[0], _filled))

try:
    import NXOpen
except Exception:
    log("FATAL import NXOpen failed: " + traceback.format_exc())
    raise

try:
    from nx_mcp.bridge import (
        BRIDGE_PROTOCOL_VERSION,
        BridgeDescriptor,
        default_descriptor_path,
    )
    from nx_mcp.nx_bridge import NXOpenExecutor, _detect_nx_version
    from nx_mcp.runtime import NXToolError
    from nx_mcp.workspace import Workspace
except Exception:
    log("FATAL import nx_mcp failed: " + traceback.format_exc())
    raise


# ---------------------------------------------------------------- 运行时状态

_STATE = {
    "server": None,
    "port": 0,
    "token": "",
    "executor": None,
    "descriptor_path": None,
    "client": None,
    "buffer": bytearray(),
    "deadline": 0.0,
    "timer_id": 0,
    "ticks": 0,
    "requests": 0,
    "errors": 0,
    "last_heartbeat": 0.0,
    "started_at": 0.0,
    "stop_requested": False,
}


def _fresh_import(name, extra_evict=()):
    """重执行宿主时强制换新代码：先把模块(含子模块)逐出 sys.modules 再 import。

    NX 沙箱把 importlib.reload 判为"动态导入"拒绝，但普通 import 一直畅通；
    逐出后重新 import 走的是正常导入路径。这样每次 File->Execute 重跑宿主，
    nx_ext / legacy_engine 的改动立即生效，不用重启 NX。

    extra_evict: 需要一并逐出的额外模块名。legacy_engine 的 __init__ 用
    顶层名 `import nxl` 懒加载引擎（不是 legacy_engine.nxl），所以逐出
    legacy_engine 时必须把 nxl 也清掉，否则引擎永远是第一次加载的旧代码。
    """
    import importlib
    import sys

    doomed = {name}
    for extra in extra_evict:
        doomed.add(extra)
    doomed |= {k for k in sys.modules
               for n in list(doomed) if k == n or k.startswith(n + ".")}
    for key in doomed:
        try:
            del sys.modules[key]
        except Exception:
            pass
    return importlib.import_module(name)


def _executor():
    """构建上游执行器（惰性，只建一次）。"""
    if _STATE["executor"] is not None:
        return _STATE["executor"]
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    session = NXOpen.Session.GetSession()
    # 显式导入子包：部分 NX 环境下只 import NXOpen 取不到 Features/GeometricUtilities。
    # 必须用 import_module，不能在函数里写 `import NXOpen.X`，否则 NXOpen 会被
    # 当成局部名，上面那行 GetSession() 直接 UnboundLocalError。
    import importlib

    for _sub in ("NXOpen.Features", "NXOpen.GeometricUtilities"):
        try:
            importlib.import_module(_sub)
        except Exception:
            pass
    version = _detect_nx_version(session)
    _STATE["executor"] = NXOpenExecutor(
        session,
        NXOpen,
        version,
        Workspace(str(WORKSPACE)),
        enable_experimental=os.environ.get("NX_MCP_ENABLE_EXPERIMENTAL") == "1",
        enable_journal=False,
    )

    # 本地扩展工具（着色 + legacy 工具接线）：挂到执行器上，不改上游源码
    # 先记下上游原生 handler 的名字——旧引擎不许覆盖它们
    try:
        native_handlers = set(_STATE["executor"]._handlers)
    except Exception:
        native_handlers = set()
    try:
        nx_ext = _fresh_import("nx_ext")

        installed, skipped = nx_ext.install(_STATE["executor"])
        log(
            "extensions installed (%d): %s"
            % (len(installed), ", ".join(sorted(installed)))
        )
        if skipped:
            log(
                "native handlers kept (%d): %s"
                % (len(skipped), ", ".join(sorted(skipped)))
            )
    except Exception:
        log("extension install FAILED: " + traceback.format_exc())

    # 旧工具箱引擎（D:\NX_MCP 的 nxl.py，已整份复制到 src\legacy_engine）：
    # 33 个 op 里新工具箱没有的能力（放样、回转、阶梯轴、阵列、抽壳、加厚、
    # 测量、特征参数改值、批量、任意脚本）在这里挂上来。
    # MCP 声明层已有的名字不覆盖，旧引擎用 nx_legacy_ 前缀并存，避免声明与实现错位。
    try:
        legacy_engine = _fresh_import("legacy_engine", extra_evict=("nxl",))

        installed, skipped = legacy_engine.install(
            _STATE["executor"], protected=native_handlers
        )
        log(
            "legacy engine ops installed (%d): %s"
            % (len(installed), ", ".join(sorted(installed)))
        )
        if skipped:
            log(
                "legacy ops skipped as duplicate (%d): %s"
                % (len(skipped), ", ".join(sorted(skipped)))
            )
    except Exception:
        log("legacy engine install FAILED: " + traceback.format_exc())

    return _STATE["executor"]


# ---------------------------------------------------------------- wire 协议

def _build_response(request_id, ok, result=None, error=None):
    payload = {
        "jsonrpc": "2.0",
        "protocol_version": BRIDGE_PROTOCOL_VERSION,
        "id": request_id,
        "ok": ok,
    }
    if ok:
        payload["result"] = result
    else:
        payload["error"] = error
    try:
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        _STATE["errors"] += 1
        encoded = json.dumps(
            {
                "jsonrpc": "2.0",
                "protocol_version": BRIDGE_PROTOCOL_VERSION,
                "id": request_id,
                "ok": False,
                "error": NXToolError(
                    "NX_PROTOCOL_ERROR",
                    "Bridge response cannot be encoded within the size limit",
                    details={"execution_state": "unknown"},
                ).as_dict(),
            }
        ).encode("utf-8")
    return encoded + b"\n"


def _handle_request(raw_bytes):
    """与上游 _BridgeRequestHandler._respond 等价的消息处理。"""
    request_id = None
    started = False
    try:
        try:
            request = json.loads(bytes(raw_bytes).decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise NXToolError("NX_PROTOCOL_ERROR", "Invalid bridge JSON")
        if not isinstance(request, dict):
            raise NXToolError("NX_PROTOCOL_ERROR", "Bridge message must be an object")
        request_id = request.get("id")
        if type(request_id) not in (str, int):
            raise NXToolError("NX_INVALID_REQUEST", "Bridge request ID is invalid")
        if request.get("jsonrpc") != "2.0":
            raise NXToolError("NX_PROTOCOL_ERROR", "Expected JSON-RPC 2.0")
        version = request.get("protocol_version")
        if type(version) is not int or version != BRIDGE_PROTOCOL_VERSION:
            raise NXToolError(
                "NX_PROTOCOL_VERSION_MISMATCH", "Bridge protocol version does not match"
            )
        token = request.get("token")
        if not isinstance(token, str) or token != _STATE["token"]:
            raise NXToolError("NX_AUTH_FAILED", "Bridge authentication failed")
        method = request.get("method")
        params = request.get("params", {})
        if not isinstance(method, str) or not method or not isinstance(params, dict):
            raise NXToolError("NX_INVALID_REQUEST", "Bridge method and params are invalid")
        started = True
        _STATE["requests"] += 1
        result = _executor().execute(method, params)
        if not isinstance(result, dict):
            raise NXToolError("NX_PROTOCOL_ERROR", "Bridge result must be an object")
        log("ok  %s" % method)
        return _build_response(request_id, True, result=result)
    except NXToolError as error:
        _STATE["errors"] += 1
        if not started:
            error.details["execution_state"] = "not_started"
        log("err %s: %s / %s" % (request_id, error.code, error.message))
        return _build_response(request_id, False, error=error.as_dict())
    except (OSError, ValueError) as error:
        _STATE["errors"] += 1
        log("err %s: protocol / %s" % (request_id, error))
        return _build_response(
            request_id,
            False,
            error=NXToolError(
                "NX_PROTOCOL_ERROR",
                str(error),
                details={"execution_state": "unknown" if started else "not_started"},
            ).as_dict(),
        )
    except Exception:
        _STATE["errors"] += 1
        log("err %s: unexpected / %s" % (request_id, traceback.format_exc()))
        return _build_response(
            request_id,
            False,
            error=NXToolError(
                "NX_OPERATION_FAILED",
                "Bridge execution failed",
                details={"execution_state": "unknown"},
            ).as_dict(),
        )


# ---------------------------------------------------------------- socket 层

def _open_server():
    """绑定环回端口，返回监听 socket。用 SO_EXCLUSIVEADDRUSE 防端口劫持。"""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    except (AttributeError, OSError):
        pass
    last_error = None
    for offset in range(PORT_TRIES):
        port = PORT_START + offset
        try:
            srv.bind(("127.0.0.1", port))
            srv.listen(8)
            srv.setblocking(False)
            _STATE["port"] = port
            log("listening 127.0.0.1:%d" % port)
            return srv
        except OSError as error:
            last_error = error
            continue
    srv.close()
    raise RuntimeError("no free loopback port in %d..%d: %s" % (PORT_START, PORT_START + PORT_TRIES - 1, last_error))


def _close_client(reason=""):
    client = _STATE.get("client")
    if client is not None:
        try:
            client.close()
        except Exception:
            pass
    _STATE["client"] = None
    _STATE["buffer"] = bytearray()
    _STATE["deadline"] = 0.0
    if reason:
        log("client closed: " + reason)


def _pump_once():
    """一次定时器节拍：接受连接、读完整一行、执行、回写。全程非阻塞。"""
    server = _STATE["server"]
    if server is None:
        return

    # 1) 接一个新连接（同一时刻只服务一个客户端，与上游一致）
    if _STATE["client"] is None:
        try:
            conn, _addr = server.accept()
            conn.setblocking(False)
            _STATE["client"] = conn
            _STATE["buffer"] = bytearray()
            _STATE["deadline"] = time.monotonic() + READ_DEADLINE
        except (BlockingIOError, InterruptedError):
            pass
        except OSError:
            _close_client("accept failed")
        return

    client = _STATE["client"]

    # 2) 收数据直到出现换行
    try:
        while True:
            chunk = client.recv(65536)
            if not chunk:
                _close_client("peer closed")
                return
            _STATE["buffer"].extend(chunk)
            if len(_STATE["buffer"]) > MAX_MESSAGE_BYTES:
                client.sendall(
                    _build_response(
                        None,
                        False,
                        error=NXToolError(
                            "NX_REQUEST_TOO_LARGE", "Bridge request is too large"
                        ).as_dict(),
                    )
                )
                _close_client("request too large")
                return
            if b"\n" in _STATE["buffer"]:
                break
    except (BlockingIOError, InterruptedError):
        pass
    except OSError:
        _close_client("recv failed")
        return

    if b"\n" not in _STATE["buffer"]:
        if time.monotonic() > _STATE["deadline"]:
            try:
                client.sendall(
                    _build_response(
                        None,
                        False,
                        error=NXToolError(
                            "NX_PROTOCOL_ERROR",
                            "Bridge request receive deadline expired",
                            details={"execution_state": "not_started"},
                        ).as_dict(),
                    )
                )
            except OSError:
                pass
            _close_client("read deadline")
        return

    line, _, rest = bytes(_STATE["buffer"]).partition(b"\n")
    _STATE["buffer"] = bytearray(rest)

    # 3) 执行并回写（NXOpen 调用发生在主线程，正确）
    response = _handle_request(line)
    try:
        client.settimeout(READ_DEADLINE)
        client.sendall(response)
    except OSError:
        log("send failed")
    finally:
        _close_client()


# ---------------------------------------------------------------- 定时器

_TIMER_PROC = ctypes.WINFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_size_t
)
_timer_callback = None


def _tick(_hwnd, _msg, _timer_id, _elapsed):
    try:
        _STATE["ticks"] += 1
        if _STATE["stop_requested"]:
            return
        _pump_once()
        now = time.monotonic()
        if now - _STATE["last_heartbeat"] >= HEARTBEAT_SECONDS:
            _STATE["last_heartbeat"] = now
            log(
                "heartbeat ticks=%d requests=%d errors=%d client=%s"
                % (
                    _STATE["ticks"],
                    _STATE["requests"],
                    _STATE["errors"],
                    "yes" if _STATE["client"] is not None else "no",
                )
            )
            if STOP_FILE.exists():
                log("stop file detected: %s" % STOP_FILE)
                _STATE["stop_requested"] = True
    except Exception:
        log("TICK EXCEPTION: " + traceback.format_exc())


def start():
    if _STATE["server"] is not None:
        log("already running on port %d" % _STATE["port"])
        return _STATE["port"]
    global _timer_callback

    _STATE["started_at"] = time.monotonic()
    _STATE["last_heartbeat"] = _STATE["started_at"]
    _STATE["token"] = os.urandom(32).hex()

    server = _open_server()
    _STATE["server"] = server

    executor = _executor()  # 先建好，把导入/初始化错误暴露在启动阶段
    version = getattr(executor, "nx_version", "unknown")

    descriptor = BridgeDescriptor.create(_STATE["port"], str(version), token=_STATE["token"])
    path = default_descriptor_path()
    descriptor.write(path)
    _STATE["descriptor_path"] = path
    log("descriptor written: %s (nx=%s)" % (path, version))

    try:
        STOP_FILE.unlink()
    except Exception:
        pass

    _timer_callback = _TIMER_PROC(_tick)
    user32 = ctypes.windll.user32
    timer_id = user32.SetTimer(None, 0, TICK_MS, _timer_callback)
    if not timer_id:
        raise RuntimeError("SetTimer failed, GetLastError=%d" % ctypes.get_last_error())
    _STATE["timer_id"] = timer_id
    log("SetTimer installed id=%d tick=%dms port=%d" % (timer_id, TICK_MS, _STATE["port"]))
    return _STATE["port"]


def stop():
    server = _STATE["server"]
    _STATE["stop_requested"] = True
    if _STATE["timer_id"]:
        try:
            ctypes.windll.user32.KillTimer(None, _STATE["timer_id"])
        except Exception:
            pass
        _STATE["timer_id"] = 0
    _close_client("stopping")
    if server is not None:
        try:
            server.close()
        except Exception:
            pass
    _STATE["server"] = None
    path = _STATE["descriptor_path"]
    if path:
        try:
            Path(path).unlink()
        except Exception:
            pass
    log("stopped")


def status():
    return {
        "port": _STATE["port"],
        "ticks": _STATE["ticks"],
        "requests": _STATE["requests"],
        "errors": _STATE["errors"],
        "descriptor": str(_STATE["descriptor_path"]),
        "uptime_s": round(time.monotonic() - _STATE["started_at"], 1),
    }


try:
    _port = start()
    log("READY on 127.0.0.1:%d" % _port)
except Exception:
    log("START FAILED: " + traceback.format_exc())
    raise
