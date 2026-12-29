"""Optional isolated block task, launched only from an explicitly configured root."""

import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

from box_journal import dimensions


def folder(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("invalid task id")
    base = Path.home() / ".nxak-v2" / "jobs"
    path = base / key
    if path.resolve() != path.absolute():
        raise ValueError("redirected job folder")
    return path


def runner(root):
    if not root:
        raise ValueError("configure a trusted --root first")
    root = Path(root).resolve()
    exe = root / "NXBIN" / "run_journal.exe"
    if not exe.is_file() or exe.resolve() != exe:
        raise ValueError("missing journal runner")
    return exe


def status(key, details=False):
    path = folder(key)
    source = path / "status.json"
    if source.is_symlink() or not source.is_file():
        raise ValueError("unknown task")
    record = json.loads(source.read_text(encoding="utf8"))
    state = record["state"]
    if state not in ("queued", "running", "failed", "completed", "interrupted"):
        raise ValueError("unknown state")
    if state in ("queued", "running") and time.time() - record["time"] > 660:
        state = "unknown"
    result = {"task_id": key, "state": state}
    if details and state == "completed":
        artifact = path / "block.prt"
        if (
            not artifact.is_file()
            or artifact.is_symlink()
            or not artifact.stat().st_size
        ):
            raise ValueError("missing artifact")
        result.update(
            relative_path="jobs/" + key + "/block.prt",
            dimensions_mm=record["dimensions_mm"],
        )
    return result


def write(path, state, **kwargs):
    tmp = path / "status.tmp"
    with tmp.open("x", encoding="utf8") as f:
        json.dump({"state": state, "time": time.time(), **kwargs}, f)
    tmp.replace(path / "status.json")


def worker(root, key):
    path = folder(key)
    with (path / "started").open("x"):
        pass
    write(path, "running")
    try:
        exe = runner(root)
        job = Path(__file__).resolve().with_name("background_journal.py")
        env = {
            **os.environ,
            "NXAK_BLOCK_JOB": key,
            "UGII_BASE_DIR": str(exe.parent.parent),
            "UGII_ROOT_DIR": str(exe.parent.parent / "UGII") + os.sep,
        }
        subprocess.run(
            [str(exe), str(job)],
            cwd=path,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=600,
            check=True,
        )
        data = json.loads((path / "request.json").read_text(encoding="utf8"))
        dimensions(data)
        if (
            not (path / "block.prt").stat().st_size
            or json.loads((path / "saved.json").read_text(encoding="utf8")) != data
        ):
            raise ValueError("no completed block")
    except subprocess.TimeoutExpired:
        write(path, "interrupted")
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        write(path, "failed")
    else:
        write(path, "completed", dimensions_mm=data)


def register(server, root):
    @server.tool()
    def nx_background_submit(
        length: float = 40, width: float = 30, height: float = 20
    ) -> dict[str, object]:
        """Start one fixed block Journal in a separate Windows NX session, using a license."""
        request = {"l": length, "w": width, "h": height}
        dimensions(request)
        runner(root)
        if sys.platform != "win32":
            raise RuntimeError("Windows runner required")
        key = secrets.token_hex(16)
        path = folder(key)
        path.mkdir(parents=True, mode=0o700)
        (path / "request.json").write_text(json.dumps(request), encoding="utf8")
        write(path, "queued")
        try:
            subprocess.Popen(
                [
                    sys.executable,
                    "-E",
                    str(Path(__file__).resolve()),
                    str(Path(root).resolve()),
                    key,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError:
            write(path, "failed")
            raise
        return {"task_id": key, "state": "queued"}

    @server.tool()
    def nx_background_status(task_id: str) -> dict[str, object]:
        """Read isolated block job status. Never retry an uncertain job automatically."""
        return status(task_id)

    @server.tool()
    def nx_background_result(task_id: str) -> dict[str, object]:
        """Return the completed local block artifact relative to .nxak-v2."""
        return status(task_id, True)


if __name__ == "__main__":
    worker(sys.argv[1], sys.argv[2])
