"""Opt-in NX window checks. No window titles or control contents leave the worker."""

import json
import secrets
import subprocess
import sys
import time
from pathlib import Path


def inventory(root):
    if sys.platform != "win32" or not root:
        raise ValueError("Windows and an explicit trusted NX --root are required")
    import psutil
    import win32gui as ui
    import win32process

    base = Path(root).resolve()
    allowed = {base / sub / "ugraf.exe" for sub in ("NXBIN", "UGII")}
    allowed = {p for p in allowed if p.is_file() and p.resolve() == p}
    if not allowed:
        raise ValueError("missing trusted ugraf.exe")
    rows = []

    def collect(hwnd, _):
        if not ui.IsWindowVisible(hwnd):
            return True
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            proc = psutil.Process(pid)
            if (
                proc.name().lower() != "ugraf.exe"
                or Path(proc.exe()).resolve() not in allowed
            ):
                return True
            started = proc.create_time()
        except psutil.Error:
            return True
        rows.append((hwnd, pid, started, ui.GetClassName(hwnd) == "#32770"))
        return True

    ui.EnumWindows(collect, None)
    if len(rows) > 32:
        raise ValueError("too many visible NX windows")
    return rows


def target(rows, ui, process):
    dialogs = [r for r in rows if r[3]]
    if len(dialogs) != 1:
        return None
    hwnd, pid, started, _ = dialogs[0]
    if hwnd != ui.GetForegroundWindow() or ui.GetWindowText(hwnd).strip() not in (
        "Open",
        "打开",
    ):
        return None
    owner = ui.GetWindow(hwnd, 4)
    if (owner, pid, started, False) not in rows or ui.IsWindowEnabled(owner):
        return None
    buttons = []
    for control in (1, 2):
        button = ui.GetDlgItem(hwnd, control)
        if (
            not button
            or ui.GetClassName(button).lower() != "button"
            or ui.GetParent(button) != hwnd
            or process.GetWindowThreadProcessId(button)[1] != pid
            or not ui.IsWindowVisible(button)
        ):
            return None
        buttons.append(button)
    if not ui.IsWindowEnabled(buttons[1]):
        return None
    return (hwnd, pid, started, owner, *buttons)


def scan(root):
    rows = inventory(root)
    import win32gui as ui
    import win32process

    return rows, target(rows, ui, win32process)


def worker(root):
    rows = inventory(root)
    from pywinauto import Desktop

    desktop = Desktop(backend="uia")
    counts = []
    for hwnd, pid, _, dialog in rows:
        window = desktop.window(handle=hwnd).wrapper_object()
        if window.process_id() != pid:
            raise ValueError("window changed")
        counts.append({"dialog": dialog, "children": min(len(window.children()), 100)})
    return {"windows": counts}


def observe_worker(root):
    if sys.platform != "win32" or not root:
        raise ValueError(
            "configure Windows NX --root and install optional UI dependencies"
        )
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve()), str(root)],
            capture_output=True,
            timeout=30,
            check=True,
        )
        return json.loads(result.stdout.splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        raise RuntimeError("UIA worker unavailable or timed out") from None


def confirm():
    import win32api

    # Yes/No, default No, foreground prompt.
    return (
        win32api.MessageBox(
            0, "Cancel the foreground NX Open dialog?", "NXAK V2", 0x10124
        )
        == 6
    )


def cancel(root, expected):
    if scan(root)[1] != expected:
        raise ValueError("dialog changed")
    if not confirm():
        return {"state": "declined"}
    if scan(root)[1] != expected:
        raise ValueError("dialog changed after confirmation")
    import win32gui as ui

    hwnd = expected[0]
    try:
        ui.SendMessageTimeout(hwnd, 0x111, 2, expected[-1], 2, 1500)
        closed = not ui.IsWindow(hwnd) or not ui.IsWindowVisible(hwnd)
    except Exception:  # noqa: BLE001 - never retry a possibly delivered message
        closed = False
    return {"state": "closed" if closed else "unknown", "automatic_retry": False}


def register(server, root):
    pending = None

    @server.tool()
    def nx_gui_observe() -> dict[str, object]:
        """Count visible windows from the selected NX install. A unique foreground Open dialog may issue a 30s token."""
        nonlocal pending
        pending = None
        rows, candidate = scan(root)
        result = {"windows": len(rows), "dialogs": sum(1 for row in rows if row[3])}
        if candidate:
            token = secrets.token_hex(16)
            pending = (token, time.monotonic() + 30, candidate)
            result["dialog_token"] = token
        return result

    @server.tool()
    def nx_gui_observe_pywinauto() -> dict[str, object]:
        """Count direct UIA controls per NX window in an isolated read-only worker. Counts capped at 100."""
        return observe_worker(root)

    @server.tool()
    def nx_gui_cancel_open_dialog(dialog_token: str) -> dict[str, object]:
        """Consume a fresh observation once. Requires foreground NX Open dialog and local confirmation."""
        nonlocal pending
        if not pending or pending[0] != dialog_token or time.monotonic() > pending[1]:
            raise ValueError("observe the foreground NX Open dialog first")
        candidate = pending[2]
        pending = None
        return cancel(root, candidate)


if __name__ == "__main__":
    print(json.dumps(worker(sys.argv[1])))
