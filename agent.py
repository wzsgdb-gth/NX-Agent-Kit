"""Local agent workflow. No LLM credentials or remote orchestration required."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / ".local"
PKG = "third_party/nx12bridge/src"
JOURNAL = "src/nx_bootstrap/setimer_host.py"
FILES = ["src", "third_party", "tests", "requirements.txt", "requirements-gui.txt",
         "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "docs"]
HELPERS = ["gui_cancel_acceptance.py", "gui_observe.py", "gui_pywinauto_observe.py", "j_selftest.py"]


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def variant(name):
    if name == "base":
        return ROOT
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", name):
        raise SystemExit("Use a short lowercase profile name.")
    return LOCAL / "variants" / name


def init(dest):
    dest.mkdir(parents=True, exist_ok=False)
    for item in FILES:
        source = ROOT / item
        if source.is_dir():
            shutil.copytree(source, dest / item, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(source, dest / item)
    bg = Path("workspace/reducer_v1/bg")
    (dest / bg).mkdir(parents=True)
    for helper in HELPERS:
        shutil.copy2(ROOT / bg / helper, dest / bg / helper)
    save(LOCAL / "mcp.json", {"mcpServers": {"nx_agent": {
        "command": sys.executable, "args": [str(ROOT / "agent.py"), "serve"],
        "env": {"NX_MCP_ENABLE_SCRIPT_EXECUTION": "0"}}}})
    print(dest)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources(dest):
    paths = [f for folder in ("src", "third_party", "tests")
             for f in (dest / folder).rglob("*") if f.is_file()
             and "__pycache__" not in f.parts and f.suffix != ".pyc"]
    paths += [dest / "workspace/reducer_v1/bg" / h for h in HELPERS]
    paths += [dest / s for s in ("requirements.txt", "requirements-gui.txt")]
    return {f.relative_to(dest).as_posix(): digest(f) for f in sorted(paths)}


def verify(dest, name):
    before = sources(dest)
    base = sources(ROOT)
    if any(before.get(f) != h for f, h in base.items() if f.startswith("tests/")):
        raise SystemExit("Restore upstream regression tests; add separate test_*.py files.")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONOPTIMIZE": ""}
    for script in [*sorted((dest / "tests").glob("test_*.py")), dest / "tests/smoke_stdio.py"]:
        subprocess.run([sys.executable, "-B", str(script)], check=True, cwd=dest,
                       env=env, timeout=90)
    if before != sources(dest):
        raise SystemExit("Sources changed during verification")
    changes = sorted(k for k in set(base) | set(before) if base.get(k) != before.get(k))
    save(LOCAL / "checks" / (name + ".json"), {"files": before, "changes": changes})
    print("Offline checks passed. Modified files:", changes)


def checked(name):
    dest = variant(name)
    if name != "base":
        receipt = LOCAL / "checks" / (name + ".json")
        if not receipt.exists() or json.loads(receipt.read_text("utf-8"))["files"] != sources(dest):
            raise SystemExit("Run verify after the last edit.")
    return dest


def selected():
    file = LOCAL / "active.json"
    return json.loads(file.read_text("utf-8"))["name"] if file.exists() else "base"


async def inspect_local(dest, catalog):
    sys.path.insert(0, str(dest / PKG))
    from nx_mcp.server import create_server
    from nx_mcp.bridge import DescriptorBridgeClient
    from mcp.server.mcpserver import MCPServer
    server = create_server(DescriptorBridgeClient())
    if catalog:
        data = [t.model_dump(mode="json", by_alias=True, exclude_none=True)
                for t in await MCPServer.list_tools(server)]
        save(LOCAL / "tools.json", data)
        print("Declared tools:", len(data))
        return
    _, report = await server.snapshot()
    ug = os.environ.get("UGII_BASE_DIR")
    report.update(system=platform.system(), machine=platform.machine(),
                  external_python=platform.python_version(),
                  journal_runner=bool(ug and (Path(ug) / "NXBIN/run_journal.exe").is_file()),
                  journal=str(dest / JOURNAL))
    save(LOCAL / "report.json", report)
    print(json.dumps({k: v for k, v in report.items() if k not in
                      ("visible", "hidden", "api_checks")}, ensure_ascii=True))
    print("Visible:", len(report["visible"]), "Hidden:", len(report["hidden"]))


def main():
    if sys.argv[1:2] and sys.argv[1] in {"doctor","learn","history","run-journal","export-adapter"}:
        from src.local_learning import main as manage
        return manage()
    if sys.argv[1:2] == ["api"]:
        raise SystemExit(subprocess.call([sys.executable, "-B", str(ROOT / "src/api_lookup.py"), *sys.argv[2:]]))
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "probe", "catalog", "verify", "activate",
                                           "rollback", "serve", "status"])
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    action = args.action
    if action in ("init", "verify", "activate") and not args.name:
        parser.error("profile name required")
    name = args.name or selected()
    dest = variant(name)
    if action == "init":
        init(dest)
    elif action in ("catalog", "probe"):
        if not (dest / JOURNAL).exists():
            parser.error("unknown profile")
        asyncio.run(inspect_local(dest, action == "catalog"))
    elif action == "verify":
        verify(dest, name)
    elif action in ("activate", "rollback"):
        name = "base" if action == "rollback" else name
        dest = checked(name)
        save(LOCAL / "active.json", {"name": name})
        print("Restart MCP and use this Journal in a fresh NX session:", dest / JOURNAL)
    elif action == "status":
        print(selected(), variant(selected()) / JOURNAL)
    else:
        dest = checked(selected())
        raise SystemExit(subprocess.call([sys.executable, "-B", str(dest / "src/launch_nx_mcp.py")]))


if __name__ == "__main__":
    main()



