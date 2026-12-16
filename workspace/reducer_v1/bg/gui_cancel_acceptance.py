"""Cancel only a freshly identified NX Open dialog; never confirm a file."""
import ctypes
from ctypes import wintypes as W
import json
from pathlib import Path
import time
import uuid
from gui_observe import observe
from j_selftest import call


def cancel_open_dialog():
    before = observe()
    preflight = Path(__file__).with_name('gui_cancel_preflight_%s.json'%uuid.uuid4().hex)
    preflight.write_text(json.dumps(before,ensure_ascii=False,indent=2),encoding='utf-8')
    candidates = [w for w in before['windows'] if w['handle'] in before['modal_candidates']
                  and w['title'] in ('打开', 'Open')]
    if len(candidates) != 1:
        return {'status':'refused','action_sent':False,
                'reason':'Expected exactly one NX Open dialog', 'evidence':str(preflight)}
    dialog = candidates[0]
    buttons = [c for c in dialog['children'] if c['class_name']=='Button'
               and c['title'] in ('取消','Cancel') and c['visible'] and c['enabled']]
    if len(buttons) != 1:
        return {'status':'refused','action_sent':False,
                'reason':'Expected exactly one enabled Cancel button','evidence':str(preflight)}
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.IsWindow.argtypes = [W.HWND]
    user.IsWindowEnabled.argtypes = [W.HWND]
    user.IsChild.argtypes = [W.HWND, W.HWND]
    user.GetDlgCtrlID.argtypes = [W.HWND]
    user.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    user.PostMessageW.argtypes = [W.HWND,W.UINT,W.WPARAM,W.LPARAM]
    handle, button = dialog['handle'], buttons[0]['handle']
    pid = W.DWORD()
    user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    if not (pid.value in before['pids'] and user.IsWindow(handle)
            and user.IsChild(handle,button) and user.IsWindowEnabled(handle)
            and user.IsWindowEnabled(button) and user.GetDlgCtrlID(button)==2):
        return {'status':'refused','action_sent':False,
                'reason':'Live target validation failed','evidence':str(preflight)}
    # Post IDCANCEL once. No retries on uncertain completion.
    if not user.PostMessageW(handle,0x0111,2,button):
        raise ctypes.WinError(ctypes.get_last_error())
    deadline = time.monotonic()+8
    while user.IsWindow(handle) and time.monotonic()<deadline:
        time.sleep(0.1)
    closed = not bool(user.IsWindow(handle))
    enabled = bool(user.IsWindowEnabled(dialog['owner']))
    report = dict(dialog=dialog, cancel_button=buttons[0],
                  status='completed' if closed and enabled else 'uncertain', action_sent=True,
                  dialog_closed=closed, owner_enabled=enabled,
                  action='one WM_COMMAND IDCANCEL; no retry')
    if closed:
        try:
            report['after_status'] = call('nx_status',{})
        except Exception as error:
            report['bridge_check_error'] = str(error)
    path = Path(__file__).with_name('gui_cancel_acceptance_%s.json'%uuid.uuid4().hex)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    report['evidence'] = str(path)
    return report


def main():
    report = cancel_open_dialog()
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if report['status'] != 'completed':
        raise SystemExit(1)


if __name__=='__main__':
    main()
