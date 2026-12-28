"""Local, untrusted observations. No recorded code is imported by this module."""
import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path

if __package__:
    from .journal_env import _configured_license, journal_environment
else:
    from journal_env import _configured_license, journal_environment

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"


def context():
    key = os.getenv("NXAK_INSTALLATION_ID", "")
    if not re.fullmatch(r"nx-[a-zA-Z0-9.-]+", key):
        raise ValueError("Load setup environment first")
    return LOCAL / key / "learning"


def write(path, value):
    with path.open("x", encoding="utf8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)


def digest(data):
    return hashlib.sha256(data).hexdigest()


_LICENSE_PATTERNS = (
    re.compile(r"(?i)\b(?:flexlm|flexnet|splm_license_server|ugs_license_server)\b"),
    re.compile(r"(?i)cannot connect to license server|no such feature exists|license\s+(?:error|checkout|server|unavailable|denied|expired)"),
    re.compile(r"(?i)(?:error\s*code|license\s*error)\s*[:=]?\s*(-\d{1,3}|920\d{3})\b"),
    re.compile(r"许可|授权不可用|无法连接许可"),
)
_TEMP_PATTERNS = (
    re.compile(r"(?i)\b(?:ugii_tmp_dir|tmpdir)\b"),
    re.compile(r"(?i)(?:temp|tmp)\b.*(?:denied|readonly|read-only|not found|invalid|missing|failed)"),
    re.compile(r"(?i)cannot create temporary|failed to create temp"),
)
_API_PATTERNS = (
    re.compile(r"\b(AttributeError|TypeError|ImportError|ModuleNotFoundError|NXException|NotImplementedError)\b"),
    re.compile(r"(?i)no matching overload|no module named|missing\s+builder"),
)
_CODE_PATTERNS = (
    re.compile(r"(?i)(?:flexlm|flexnet|license).*?(-[1-9]\d{0,2})\b"),
    re.compile(r"\b(920\d{3}|352\d{4}|640\d{3})\b"),
    re.compile(r"\b(AttributeError|TypeError|ImportError|ModuleNotFoundError|NXException|AssertionError)\b"),
)


def classify_failure(state, nx_log="", result_data=None):
    """Classify a failed or interrupted background job without leaking raw logs or secrets."""
    status_val = (state or {}).get("status", "unknown")
    exit_code = (state or {}).get("exit_code")
    state_err = str((state or {}).get("error") or "")
    result_err = str((result_data or {}).get("error") or "")
    combined = "\n".join(part for part in (nx_log or "", result_err, state_err) if part)

    codes = []
    for pat in _CODE_PATTERNS:
        for match in pat.findall(combined):
            token = match if isinstance(match, str) else match[0]
            if token and token not in codes:
                codes.append(token)
    if exit_code not in (None, 0):
        code_tag = f"EXIT_{exit_code}"
        if code_tag not in codes:
            codes.append(code_tag)

    if status_val == "interrupted":
        return dict(
            category="worker_interrupted",
            error_codes=codes,
            summary="后台 worker 在写入终态前退出（常见于提交会话提前关闭或进程被外部终止）。",
            suggested_fix="先检查任务目录是否已生成 model.prt / result.json，避免重复建模；确认使用最新版 background_tasks.py（已启用独立脱离进程）后重新提交。",
        )

    if any(p.search(combined) for p in _LICENSE_PATTERNS):
        return dict(
            category="license_unavailable",
            error_codes=codes,
            summary="检测到 Siemens NX 许可证获取失败或授权不可用。",
            suggested_fix="请检查本机 Siemens 许可服务运行状态及系统环境变量 SPLM_LICENSE_SERVER（勿写入仓库或提示词），确认对应模块授权有效后重试。",
        )

    if any(p.search(combined) for p in _TEMP_PATTERNS):
        return dict(
            category="temp_dir_error",
            error_codes=codes,
            summary="检测到临时目录（TEMP/TMP）缺失或写入受限。",
            suggested_fix="检查当前用户对工作区及 TEMP/TMP 目录的写入权限，避免受限路径后重试。",
        )

    if any(p.search(combined) for p in _API_PATTERNS):
        return dict(
            category="api_or_version_mismatch",
            error_codes=codes,
            summary="检测到 NXOpen 接口签名、模块导入或版本差异错误。",
            suggested_fix="运行 `agent.py api <关键字>` 查询本机 NX 版本接口声明，并在独立副本（`agent.py init local1`）中修改与验证。",
        )

    if result_data is not None and (
        result_data.get("ok") is False
        or state.get("geometry_verified") is False
        or result_data.get("reopened_verified") is False
    ):
        return dict(
            category="geometry_verification_failed",
            error_codes=codes,
            summary="NX 已执行完成，但几何检查或重开验证未通过。",
            suggested_fix="核对建模参数、单位（mm）及生成 PRT 的实体数与包围盒，确认特征未自交或建模失败后复测。",
        )

    return dict(
        category="nx_init_or_runner_error",
        error_codes=codes,
        summary="NX 后台进程初始化失败或未产出 result.json。",
        suggested_fix="运行 `.\\setup.ps1 -CheckOnly` 核对 UGII_BASE_DIR 与 NXBIN\\run_journal.exe，并在本机查看该任务目录的 nx.log 进一步定位。",
    )


def _check_license_env_present():
    if os.environ.get("SPLM_LICENSE_SERVER", "").strip():
        return True
    if os.name == "nt":
        try:
            return bool(_configured_license())
        except Exception:
            return False
    return False


def _pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes as W
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        kernel.OpenProcess.restype = W.HANDLE
        kernel.GetExitCodeProcess.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD)]
        kernel.CloseHandle.argtypes = [W.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = W.DWORD()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == 259)
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _check_bridge():
    local_app = os.environ.get("LOCALAPPDATA")
    if not local_app:
        return dict(descriptor_present=False, alive=False)
    desc = Path(local_app) / "nx-mcp" / "bridge.json"
    if not desc.is_file():
        return dict(descriptor_present=False, alive=False)
    try:
        data = json.loads(desc.read_text("utf-8"))
    except (OSError, ValueError):
        return dict(descriptor_present=True, alive=False, error="invalid_descriptor")
    pid = data.get("pid")
    return dict(
        descriptor_present=True,
        alive=_pid_alive(pid) if isinstance(pid, int) else False,
        nx_version=data.get("nx_version"),
    )


def _diagnose_background_jobs(roots, limit=10):
    candidates = []
    seen = set()
    for base in roots:
        if not base.is_dir():
            continue
        for state_file in base.glob("*/state.json"):
            resolved = state_file.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                mtime = resolved.stat().st_mtime
            except OSError:
                mtime = 0
            candidates.append((mtime, resolved))
    candidates.sort(key=lambda item: item[0], reverse=True)

    rows = []
    for _, state_file in candidates[:limit]:
        job_dir = state_file.parent
        try:
            state = json.loads(state_file.read_text("utf-8"))
        except (OSError, ValueError):
            rows.append(dict(task_id=job_dir.name, status="unreadable_state"))
            continue
        raw_status = state.get("status", "unknown")
        worker_pid = state.get("worker_pid")
        if raw_status == "running" and worker_pid and not _pid_alive(worker_pid):
            raw_status = "interrupted"
            state = dict(state, status="interrupted")

        entry = dict(
            task_id=state.get("task_id", job_dir.name),
            status=raw_status,
            exit_code=state.get("exit_code"),
            geometry_verified=state.get("geometry_verified"),
            detached=state.get("detached"),
        )
        if entry["status"] not in ("succeeded", "queued", "running"):
            nx_log = ""
            log_file = job_dir / "nx.log"
            if log_file.is_file():
                try:
                    nx_log = log_file.read_text("utf-8", errors="replace")[-16000:]
                except OSError:
                    nx_log = ""
            result_data = None
            res_file = job_dir / "result.json"
            if res_file.is_file():
                try:
                    result_data = json.loads(res_file.read_text("utf-8"))
                except (OSError, ValueError):
                    result_data = None
            entry["diagnosis"] = classify_failure(state, nx_log=nx_log, result_data=result_data)
        rows.append(entry)
    return rows


def doctor():
    rows = []
    job_roots = [ROOT / "workspace" / "background_tasks"]
    ws_env = os.environ.get("NX_MCP_WORKSPACE")
    if ws_env:
        job_roots.append(Path(ws_env) / "background_tasks")

    seen_profiles = set()
    for pattern in ("nx-*/workbuddy.json", "nx-*/cursor.json"):
        for f in sorted(LOCAL.glob(pattern)):
            if f.parent.name in seen_profiles:
                continue
            seen_profiles.add(f.parent.name)
            env = json.loads(f.read_text("utf8"))["mcpServers"]["nx_api"]["env"]
            root = Path(env["UGII_BASE_DIR"])
            b = root / "NXBIN"
            rows.append(dict(profile=f.parent.name, build=env.get("NXAK_BUILD"),
                             executable=(b/"ugraf.exe").is_file(),
                             runner=(b/"run_journal.exe").is_file(),
                             xml=any((b/"managed").glob("NXOpen*.xml")),
                             headers=any((root/"UGOPEN/NXOpen").glob("*.hxx")),
                             cache_present=any(Path(env["NXAK_KNOWLEDGE_HOME"]).glob("*.sqlite*"))))
            if env.get("NX_MCP_WORKSPACE"):
                job_roots.append(Path(env["NX_MCP_WORKSPACE"]) / "background_tasks")

    license_configured = _check_license_env_present()
    bridge = _check_bridge()
    jobs = _diagnose_background_jobs(job_roots)

    recommendations = []
    if not rows:
        recommendations.append("运行 `.\\setup.ps1` 检测本机 Python 与 NX 并生成双服务配置。")
    if not license_configured:
        recommendations.append("未检测到 SPLM_LICENSE_SERVER 环境变量；若后台建模报许可错误，请确认本机 Siemens 许可配置。")
    for job in jobs:
        diag = job.get("diagnosis")
        if diag and diag["suggested_fix"] not in recommendations:
            recommendations.append(f"[{diag['category']}] {diag['suggested_fix']}")
    if not recommendations:
        recommendations.append("本机环境与近期后台任务状态正常；如需操作当前 UG 窗口，请在 NX 中按 Alt+F8 加载实时桥后运行 `agent.py probe`。")

    return dict(
        python=sys.version.split()[0],
        profiles=rows,
        license_env_configured=license_configured,
        bridge=bridge,
        background_jobs=jobs,
        recommendations=recommendations,
        next_action=recommendations[0],
        scope="Sanitized local paths, bridge liveness, license presence and recent background job diagnostics. No raw logs, license addresses or tokens included.",
    )


def analyze(path):
    raw = path.read_bytes()
    if len(raw)>4_000_000:
        raise ValueError("Split the recording first")
    tree = ast.parse(raw)
    calls = []
    for n in sorted((v for v in ast.walk(tree) if isinstance(v, ast.Call)),
                    key=lambda v:(v.lineno,v.col_offset)):
        names = []
        obj = n.func
        while isinstance(obj,ast.Attribute):
            names.insert(0,obj.attr)
            obj = obj.value
        if isinstance(obj,ast.Name):
            names.insert(0,obj.id)
        calls.append(dict(line=n.lineno, symbol=".".join(names) or "<dynamic>",
                          positional=len(n.args), keywords=[k.arg for k in n.keywords],
                          numeric_slots=[i for i,a in enumerate(n.args) if isinstance(a,ast.Constant)
                                         and type(a.value) in (int,float)]))
    return dict(sha256=digest(raw), calls=calls, scope="Source order only. Not executed.")


def candidate(name):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError("Use lowercase ASCII tool name")
    return context() / "candidates" / ("nx_local_"+name)


def learn(name, path):
    plan = analyze(path)
    dest = candidate(name)
    dest.mkdir(parents=True,exist_ok=False)
    write(dest/"plan.json",plan)
    (dest/"journal.py").write_text("raise RuntimeError('Replace with reviewed parameterized Journal')\n","utf8")
    write(dest/"params.json",{})
    (dest/"API_TRACE.md").write_text("# API evidence pending\n","utf8")
    return dict(candidate=str(dest),calls=len(plan["calls"]),activated=False)


def run(name, approval):
    src = candidate(name)
    code = (src/"journal.py").read_bytes()
    params = (src/"params.json").read_bytes()
    json.loads(params)
    fingerprint = digest(code+b"\0"+params)
    if approval != fingerprint:
        return dict(executed=False,review_sha256=fingerprint,review=str(src))
    runner = Path(os.environ["UGII_BASE_DIR"])/"NXBIN/run_journal.exe"
    if not runner.is_file():
        raise FileNotFoundError(runner)
    job = context()/"jobs"/uuid.uuid4().hex
    job.mkdir(parents=True)
    (job/"journal.py").write_bytes(code)
    (job/"params.json").write_bytes(params)
    record = dict(name=name,sha256=fingerprint,time=time.time(),job=job.name,
                  status="unknown",trusted=False)
    write(job/"started.json",record)
    try:
        with (job/"journal.log").open("xb") as log:
            result=subprocess.run([str(runner),str(job/"journal.py")],cwd=job,stdout=log,
                                  env=journal_environment(job), stderr=subprocess.STDOUT,timeout=600)
        record["exit_code"]=result.returncode
        record["status"]="error" if result.returncode else "unverified"
        if not result.returncode and (job/"result.json").is_file():
            info=json.loads((job/"result.json").read_text("utf-8-sig"))
            prt=job/"output.prt"
            if info.get("reopened_verified") is True and prt.is_file() and prt.stat().st_size:
                record.update(status="reported_success",part_sha256=digest(prt.read_bytes()))
    except (OSError,ValueError,subprocess.TimeoutExpired,AttributeError) as exc:
        record["reason"]=type(exc).__name__
    write(job/"observation.json",record)
    return dict(record=record,directory=str(job))


def history(query="", errors=False):
    hits=[]
    for start in (context()/"jobs").glob("*/started.json"):
        end=start.with_name("observation.json")
        row=json.loads((end if end.exists() else start).read_text("utf8"))
        if query.casefold() in row["name"].casefold() and (not errors or row["status"]!="reported_success"):
            row["trusted"]=False
            hits.append(row)
    return sorted(hits,key=lambda r:r["time"],reverse=True)[:25]


def export(name):
    src=candidate(name)
    files={f:(src/f).read_bytes() for f in ["journal.py","params.json","API_TRACE.md"]}
    archive=src.parent/(src.name+"-"+uuid.uuid4().hex[:8]+".zip")
    with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED) as z:
        for f,b in files.items():
            z.writestr(f,b)
        z.writestr("adapter.json",json.dumps(dict(name=src.name,build=os.getenv("NXAK_BUILD"),
                     trusted=False,sha256={f:digest(b) for f,b in files.items()}),indent=2))
    return dict(local_archive=str(archive),published=False)


def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("doctor")
    for action in ("learn","run-journal","export-adapter"):
        p=sub.add_parser(action)
        p.add_argument("name")
        if action=="learn":
            p.add_argument("recording",type=Path)
        if action=="run-journal":
            p.add_argument("--reviewed-sha256")
    sub.add_parser("history").add_argument("query",nargs="?",default="")
    a=parser.parse_args()
    result={"doctor":doctor,"learn":lambda:learn(a.name,a.recording),
            "run-journal":lambda:run(a.name,a.reviewed_sha256),
            "history":lambda:history(a.query),"export-adapter":lambda:export(a.name)}[a.action]()
    print(json.dumps(result,ensure_ascii=False,indent=2))

