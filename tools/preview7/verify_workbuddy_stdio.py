"""Synchronous stdio regression for an extracted WorkBuddy runtime package.

Run with the Python interpreter containing the packaged runtime dependencies.
Uses no NX installation, listener, client settings or real user queue.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
import secrets
import shutil
from tempfile import gettempdir
from threading import Thread
import time


DEFAULT = {"nx_status", "nx_toolbox", "nx_background_status", "nx_background_result"}
OFFLINE = DEFAULT | set((
    "nx_task_status nx_new_part nx_save nx_create_part nx_open_part nx_save_part "
    "nx_close_part nx_create_drawing_sheet nx_export nx_import nx_export_step nx_create_sketch nx_finish_sketch nx_extrude "
    "nx_revolve nx_sketch_new nx_sketch_status nx_sketch_solve nx_sketch_close "
    "nx_sketch_line nx_sketch_add_line nx_sketch_arc nx_sketch_add_arc "
    "nx_sketch_circle nx_sketch_add_circle nx_sketch_rectangle discard_draft "
    "nx_box nx_sphere nx_cylinder nx_cone nx_shaft nx_tube"
).split())
OPTIONS = ["--live", "--background", "--gui", "--inspect", "--model", "--edit", "--queries"]


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


class Client:
    """One in-flight JSON-RPC request. A blocking pipe reader bounds Windows waits."""
    def __init__(self, process):
        self.process = process
        self.sequence = 0
        self.lines = Queue()
        self.reader = Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        while True:
            line = self.process.stdout.readline(1 << 20)
            self.lines.put(line)
            if not line:
                return

    def send(self, method, params, *, notify=False):
        message = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            self.sequence += 1
            message["id"] = self.sequence
        self.process.stdin.write((json.dumps(message, allow_nan=False) + "\n").encode("utf8"))
        self.process.stdin.flush()
        if notify:
            return
        deadline = time.monotonic() + 30
        while True:
            try:
                line = self.lines.get(timeout=max(0, deadline - time.monotonic()))
            except Empty:
                raise RuntimeError("stdio timeout at " + method) from None
            require(line and line.endswith(b"\n"), "closed or oversized frame at " + method)
            reply = json.loads(line)
            require(reply.get("jsonrpc") == "2.0", "invalid JSON-RPC envelope")
            if "id" not in reply and reply.get("method", "").startswith("notifications/"):
                continue
            require(reply.get("id") == self.sequence and "error" not in reply
                    and isinstance(reply.get("result"), dict), "unexpected reply at " + method)
            return reply["result"]

    def menu(self):
        init = self.send("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                            clientInfo=dict(name="nxak-stdio-test", version="1")))
        require("tools" in init["capabilities"], "no MCP tools capability")
        self.send("notifications/initialized", {}, notify=True)
        page = self.send("tools/list", {})
        names = {item["name"] for item in page["tools"]}
        require(not page.get("nextCursor") and len(names) == len(page["tools"]), "incomplete menu")
        return names

    def call(self, name, *, rejected=False, **args):
        result = self.send("tools/call", dict(name=name, arguments=args))
        require(result.get("isError", False) is rejected, "unexpected call outcome: " + name)
        if not rejected:
            require(isinstance(result.get("structuredContent"), dict), "missing result: " + name)
            return result["structuredContent"]


@contextmanager
def isolated(script, home, root, options):
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH", "COMSPEC",
                                            "PATHEXT", "SYSTEMDRIVE") if key in os.environ}
    env.update(dict.fromkeys(("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TMP",
                              "TEMP", "TMPDIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"), str(home)))
    command = [sys.executable, "-I", "-B", str(script), "--root", str(root), *options]
    with subprocess.Popen(command, cwd=home, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        client = Client(proc)
        try:
            yield client
        finally:
            try:
                proc.stdin.close()
                proc.wait(timeout=10)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                client.reader.join(timeout=2)
        require(proc.returncode == 0 and not client.reader.is_alive(), "unclean stdio shutdown")


def verify_queue(client, home, root):
    folder = home / ".nxak-v2"
    ticket = folder / "pending-task.json"
    client.call("nx_save", rejected=True, filename="fixture.prt")
    client.call("nx_save_part", rejected=True)
    client.call("nx_create_drawing_sheet", rejected=True)
    client.call("nx_export", rejected=True, filename="fixture.stl", format="stl")
    client.call("nx_import", rejected=True, path="fixture.step")
    require(not ticket.exists(), "an unbound save staged a task")
    started = time.time()
    result = client.call("nx_new_part", label="fixture")
    key = result["task_id"]
    require(re.fullmatch("[0-9a-f]{32}", key) and result["state"] == "pending_manual_review"
            and result["operation"] == "new" and result["journal"] == "task_journal.py"
            and result["model_modified"] is False, "unexpected new-part result")
    require(ticket.is_file() and ticket.resolve() == ticket and ticket.stat().st_nlink == 1
            and ticket.stat().st_size <= 32768, "missing or unsafe test ticket")
    original = ticket.read_bytes()
    record = json.loads(original)
    binding = dict(operation="new", path=str(folder / "test-parts" / "fixture.prt"), exists=False)
    installation = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:16]
    require(started <= record["created"] <= time.time() and record == dict(
        id=key, created=record["created"], installation_id=installation,
        job=dict(op="new", path="fixture.prt"), file_binding=binding, track_file=True,
    ), "wrong job, installation or file binding")
    client.call("nx_new_part", rejected=True, label="second")
    client.call("nx_create_part", rejected=True, path="another.prt")
    client.call("nx_save", rejected=True, filename="fixture.prt", overwrite=True)
    status = client.call("nx_task_status", task_id=key)
    require(status == dict(task_id=key, state="pending_manual_review")
            and ticket.read_bytes() == original
            and [p for p in folder.rglob("*") if p.is_file()] == [ticket],
            "the sole review ticket changed or unexpected artifacts were created")


def run(package):
    script = package.resolve(strict=True) / "v2" / "workbuddy_runtime.py"
    require(script.resolve(strict=True) == script and script.is_file(), "expected extracted runtime")
    # On Windows, Python's special mkdir(0o700) ACL can deny access to
    # the sandbox's restricted token. Inherit the private temp parent ACL.
    base = Path(gettempdir()).resolve() / ("nxak-stdio-" + secrets.token_hex(16))
    base.mkdir(mode=0o777 if os.name == "nt" else 0o700)
    try:
        root = base / "empty-install"
        root.mkdir()
        for label, options, expected in (("default", [], DEFAULT), ("offline", OPTIONS, OFFLINE)):
            home = base / label
            home.mkdir()
            (home / ".nxak-v2").mkdir()
            with isolated(script, home, root, options) as client:
                actual = client.menu()
                require(actual == expected, label + " menu mismatch: " + str(sorted(expected ^ actual)))
                status = client.call("nx_status")
                require(status["connected"] is False, "unexpected live connection")
                if options:
                    verify_queue(client, home, root)
    finally:
        shutil.rmtree(base)
    return dict(default_tools=len(DEFAULT), offline_tools=len(OFFLINE), offline_edits_hidden=True,
                unbound_save_rejected=True, single_review_ticket=True, repeated_write_rejected=True,
                nx_started=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", required=True, type=Path)
    print(json.dumps(run(parser.parse_args().package), sort_keys=True))
