"""Read-only diagnosis of independent foreground and background NX capabilities."""
import argparse
import json
import tempfile
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_probe as probe
import runner_path
from measure_background import nx_process
from remedies import instructions


def documentation(root):
    answers = {"Part.Bodies": "unknown", "BasePart.PartUnits": "unknown"}
    try:
        path = probe.managed(root)[0].with_suffix(".xml")
        if not path.is_file():
            return answers
        markers = {k: ('name="P:NXOpen.' + k + '"').encode() for k in answers}
        with path.open("rb") as stream:
            tail = b""
            while chunk := stream.read(131072):
                data = tail + chunk
                for key, marker in markers.items():
                    if marker in data:
                        answers[key] = "documented"
                if "unknown" not in answers.values():
                    break
                tail = data[-64:]
    except (ValueError, OSError):
        pass
    return answers


def diagnose(row, pid, conflict=None):
    root = Path(row["root"])
    try:
        runner_path.select(root)
        runner = True
    except ValueError:
        runner = False
    background = {"runner_present": runner, "license": "unverified", "execution": "not_run",
                  "next_action": "verify_background_separately" if runner else "check_runner_path"}
    try:
        fg = {"next_action": conflict} if conflict else probe.status(root, pid, detail=True)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, EOFError, RecursionError):
        fg = {"next_action": "check_bridge_or_grant"}
    foreground = {"connected": False, "work_part": None, "units": None,
                  "bodies_api": "not_checked", "units_api": "not_checked", **fg}
    foreground["read_grant"] = "confirmed" if foreground["connected"] else "unconfirmed"
    return {"root": str(root), "version": row["product_version"], "foreground": foreground,
            "background": background, "documentation": documentation(root)}


def background_probe(root):
    """One explicit, independent NXOpen session test. No parts opened or saved."""
    try:
        exe = runner_path.select(root)
    except ValueError:
        return {"next_action": "check_runner_path"}
    try:
        with tempfile.TemporaryDirectory(prefix="nxak-check-") as tmp:
            path = Path(tmp).resolve()
            env = nx_process.environment(root, path)
            job = path / "session_check.py"
            job.write_text(
                "import NXOpen, os, sys, json\n"
                "s = NXOpen.Session.GetSession()\n"
                "if s is None or s.Parts.Work is not None: raise RuntimeError()\n"
                "with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'result.json'), 'x') as f:\n"
                "    json.dump({'session': True, 'python': list(sys.version_info[:3])}, f)\n",
                encoding="ascii")
            subprocess.run([str(exe), str(job)], cwd=path, env=env, timeout=90, check=True,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=subprocess.CREATE_NO_WINDOW)
            result = json.loads((path / "result.json").read_text(encoding="ascii"))
            version = result["python"]
            if (result["session"] is not True or not isinstance(version, list) or len(version) != 3
                    or not all(type(n) is int and n >= 0 for n in version)):
                raise ValueError()
            return {"execution": "empty_session_verified", "license": "session_only",
                    "embedded_python": result["python"], "next_action": "modeling_not_tested"}
    except subprocess.TimeoutExpired:
        return {"execution": "timeout", "next_action": "inspect_runner_no_auto_retry"}
    except subprocess.CalledProcessError:
        return {"execution": "runner_error", "next_action": "inspect_runner_no_auto_retry"}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return {"execution": "unconfirmed", "next_action": "inspect_runner_no_auto_retry"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--probe-background", action="store_true")
    args = parser.parse_args()
    if args.probe_background and (not args.root or not args.root.is_absolute()):
        parser.error("--probe-background requires an explicit trusted absolute --root")
    try:
        row, pid, problem = probe.detect(args.root, separate=True)
        data = {"next_action": problem} if not row else diagnose(row, pid, problem)
        if args.probe_background and row:
            if Path(row["root"]) != args.root.resolve():
                data = {"next_action": "check_explicit_root"}
            else:
                data["background"].update(background_probe(Path(row["root"])))
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError):
        data = {"next_action": "check_discovery_environment"}
    report = {"schema": 1, "preview": "02.3", "write_allowed": False, **data}
    report["instructions"] = instructions(report)
    if args.json:
        print(json.dumps(report))
    elif "foreground" in report:
        fg, bg = report["foreground"], report["background"]
        print("NXAK 02.3  |  NX", report["version"], report["root"])
        print("前台只读连接", "已确认" if fg["connected"] else "未确认")
        print("工作件", {None:"未知", True:"有", False:"无"}[fg["work_part"]],
              "  单位", fg["units"] or "未核实", "  实体数", fg.get("body_count", "未核实"))
        print("前台建议", fg["next_action"])
        print("后台执行器", "已找到" if bg["runner_present"] else "未找到")
        print("后台会话", bg["execution"], "  许可范围", bg["license"])
        print("未执行建模，无写入授权。")
    else:
        print("未确定唯一目标", data["next_action"])
    if not args.json:
        for item in report["instructions"]:
            print(item["message"])
    if args.probe_background and report.get("background", {}).get("execution") != "empty_session_verified":
        return 2
    return 0 if "foreground" in report else 2


if __name__ == "__main__":
    sys.exit(main())
