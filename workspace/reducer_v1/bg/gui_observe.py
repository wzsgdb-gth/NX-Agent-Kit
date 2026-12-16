"""Read-only Win32 enumeration; never focuses or operates windows."""
import ctypes
from ctypes import wintypes as W
import json
from pathlib import Path
import subprocess
import time


def observe():
    processes = subprocess.check_output(['tasklist', '/FI', 'IMAGENAME eq ugraf.exe',
                                         '/FO', 'CSV', '/NH']).decode(errors='replace')
    pids = set()
    import csv
    for row in csv.reader(processes.splitlines()):
        if len(row) > 1 and row[0].lower() == 'ugraf.exe':
            pids.add(int(row[1]))
    user = ctypes.WinDLL('user32', use_last_error=True)
    callback = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    user.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    user.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    user.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    user.IsWindowVisible.argtypes = [W.HWND]
    user.GetForegroundWindow.restype = W.HWND
    user.GetWindow.argtypes = [W.HWND, W.UINT]
    user.GetWindow.restype = W.HWND
    user.IsWindowEnabled.argtypes = [W.HWND]
    foreground = user.GetForegroundWindow()
    user.EnumWindows.argtypes = [callback, W.LPARAM]
    user.EnumChildWindows.argtypes = [W.HWND, callback, W.LPARAM]
    class GUIThreadInfo(ctypes.Structure):
        _fields_ = [('cbSize', W.DWORD), ('flags', W.DWORD),
                    ('hwndActive', W.HWND), ('hwndFocus', W.HWND),
                    ('hwndCapture', W.HWND), ('hwndMenuOwner', W.HWND),
                    ('hwndMoveSize', W.HWND), ('hwndCaret', W.HWND),
                    ('rcCaret', W.RECT)]
    user.GetGUIThreadInfo.argtypes = [W.DWORD, ctypes.POINTER(GUIThreadInfo)]
    windows = []
    def describe(hwnd):
        title, cls = ctypes.create_unicode_buffer(1024), ctypes.create_unicode_buffer(256)
        user.GetWindowTextW(hwnd, title, 1024)
        user.GetClassNameW(hwnd, cls, 256)
        return dict(handle=int(hwnd), title=title.value, class_name=cls.value,
                    visible=bool(user.IsWindowVisible(hwnd)),
                    enabled=bool(user.IsWindowEnabled(hwnd)),
                    owner=int(user.GetWindow(hwnd, 4) or 0),
                    foreground=int(hwnd)==int(foreground or 0))
    @callback
    def visit(hwnd, param):
        pid = W.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            row = describe(hwnd)
            row['pid'] = pid.value
            children = []
            @callback
            def child(handle, unused):
                children.append(describe(handle))
                return True
            user.EnumChildWindows(hwnd, child, 0)
            row['children'] = children
            windows.append(row)
        return True
    if not user.EnumWindows(visit, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    candidates = [w for w in windows if w['visible'] and
                  (w['class_name']=='#32770' or w['owner'])]
    thread_states = []
    for w in windows:
        if w['visible']:
            tid = user.GetWindowThreadProcessId(w['handle'], None)
            info = GUIThreadInfo()
            info.cbSize = ctypes.sizeof(info)
            if user.GetGUIThreadInfo(tid, ctypes.byref(info)):
                thread_states.append(dict(thread_id=tid, flags=info.flags,
                    active=int(info.hwndActive or 0), focus=int(info.hwndFocus or 0),
                    in_menu_mode=bool(info.flags & 4),
                    in_popup_menu_mode=bool(info.flags & 16)))
    visible = [w for w in windows if w['visible']]
    disabled_owners = {w['handle'] for w in windows if not w['enabled']}
    modal_candidates = [w for w in candidates if w['class_name']=='#32770'
                        and w['enabled'] and w['owner'] in disabled_owners]
    target = next((w for w in modal_candidates if w['foreground']), None)
    if target is None and modal_candidates:
        target = modal_candidates[0]
    if target is None:
        target = next((w for w in visible if w['foreground']), None)
    if target is None and visible:
        target = max(visible, key=lambda w:len(w['children']))
    uia = {'status':'no_visible_target'}
    if target:
        try:
            probe = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive',
                                    '-File',str(Path(__file__).with_name('uia_observe.ps1')),
                                    '-TargetHandle',str(target['handle'])],
                                   capture_output=True, timeout=20)
            if probe.returncode:
                uia = {'status':'failed', 'error':probe.stderr.decode(errors='replace')}
            else:
                uia = json.loads(probe.stdout.decode('utf-8-sig',errors='replace'))
            uia['target_handle'] = target['handle']
        except (subprocess.TimeoutExpired, ValueError) as error:
            uia = {'status':'failed_or_timeout','error':str(error)}
    return dict(pids=sorted(pids), windows=windows, uia=uia,
                foreground_handle=int(foreground or 0),
                nx_thread_states=thread_states,
                dialog_candidates=[w['handle'] for w in candidates],
                modal_candidates=[w['handle'] for w in modal_candidates],
                note='Dialog candidates are heuristic, not confirmed modal dialogs. Empty enumeration does not prove NX stopped.')


if __name__ == '__main__':
    result = observe()
    path = Path(__file__).with_name('gui_observe_%d.json' % time.time())
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(path)
    print('NX processes:', len(result['pids']), 'windows:', len(result['windows']))
