"""Small persistent background task prototype. No GUI bridge dependency."""
import argparse
import json
import math
import os
import subprocess
import sys
import uuid
from pathlib import Path

if __package__:
    from .journal_env import journal_environment
else:
    from journal_env import journal_environment

ROOT = Path(__file__).resolve().parents[1]
TASKS = Path(os.environ.get('NX_MCP_WORKSPACE') or ROOT / 'workspace') / 'background_tasks'
TASKS = TASKS.resolve()


def journal_runner():
    base = os.environ.get('UGII_BASE_DIR')
    if not base:
        raise RuntimeError('Set UGII_BASE_DIR to the Siemens NX installation directory')
    runner = Path(base) / 'NXBIN' / 'run_journal.exe'
    if not runner.is_file():
        raise RuntimeError('NX journal runner missing: %s' % runner)
    return runner


def directory(task_id):
    if len(task_id) != 32 or any(c not in '0123456789abcdef' for c in task_id):
        raise ValueError('Invalid task id')
    path = TASKS / task_id
    if not path.is_dir():
        raise ValueError('Unknown task')
    return path


def write(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, indent=2), encoding='utf-8')
    temp.replace(path)


CREATE_BREAKAWAY_FROM_JOB = getattr(subprocess, 'CREATE_BREAKAWAY_FROM_JOB', 0x01000000)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0x00000200)
DETACHED_PROCESS = getattr(subprocess, 'DETACHED_PROCESS', 0x00000008)
CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)


def _spawn_detached_worker(cmd, log_file):
    """Start worker detached from parent MCP session lifecycle."""
    common = dict(stdin=subprocess.DEVNULL, stdout=log_file, stderr=log_file, close_fds=True)
    if os.name == 'nt':
        base_flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        try:
            process = subprocess.Popen(
                cmd, creationflags=base_flags | CREATE_BREAKAWAY_FROM_JOB, **common
            )
            return process, True
        except OSError as exc:
            # Parent Job Object may forbid breakaway (ERROR_ACCESS_DENIED = 5).
            if getattr(exc, 'winerror', None) not in (5, 87):
                raise
            process = subprocess.Popen(cmd, creationflags=base_flags, **common)
            return process, False
    process = subprocess.Popen(cmd, start_new_session=True, **common)
    return process, True


def submit(length=40, width=30, height=20):
    dims = [float(n) for n in (length, width, height)]
    if not all(math.isfinite(n) and 0 < n <= 10000 for n in dims):
        raise ValueError('Dimensions must be finite and in (0,10000] mm')
    journal_runner()
    task_id = uuid.uuid4().hex
    path = TASKS / task_id
    path.mkdir(parents=True)
    write(path / 'state.json', dict(task_id=task_id, status='queued', dimensions=dims, detached=True))
    cmd = [sys.executable, str(Path(__file__).resolve()), 'worker', task_id]
    with (path / 'worker.log').open('wb') as log:
        process, breakaway = _spawn_detached_worker(cmd, log)
    return dict(task_id=task_id, status='queued', worker_pid=process.pid,
                detached=True, job_breakaway=breakaway)


def worker(task_id):
    path = directory(task_id)
    state = json.loads((path / 'state.json').read_text())
    state['status'] = 'running'
    state['worker_pid'] = os.getpid()
    write(path / 'state.json', state)
    try:
        script = '''import NXOpen, NXOpen.UF, json, traceback, os
out = %r
prt = %r
try:
    if os.path.exists(prt): raise RuntimeError('Refusing existing part')
    s = NXOpen.Session.GetSession()
    p = s.Parts.NewDisplay(prt, NXOpen.Part.Units.Millimeters)
    b = p.Features.CreateBlockFeatureBuilder(NXOpen.Features.Feature.Null)
    try:
        b.SetOriginAndLengths(NXOpen.Point3d(0.0,0.0,0.0), %r, %r, %r)
        b.CommitFeature()
    finally:
        b.Destroy()
    bodies = list(p.Bodies)
    assert len(bodies) == 1
    box = list(NXOpen.UF.UFSession.GetUFSession().ModlGeneral.AskBoundingBox(bodies[0].Tag))
    status = p.Save(NXOpen.BasePart.SaveComponents.TrueValue, NXOpen.BasePart.CloseAfterSave.FalseValue)
    if status: status.Dispose()
    p.Close(NXOpen.BasePartCloseWholeTree.TrueValue, NXOpen.BasePartCloseModified.CloseModified, None)
    p, load = s.Parts.OpenBaseDisplay(prt)
    if load: load.Dispose()
    reopened = list(p.Bodies)
    assert len(reopened) == 1
    reopened_box = list(NXOpen.UF.UFSession.GetUFSession().ModlGeneral.AskBoundingBox(reopened[0].Tag))
    assert all(abs(a-b)<1e-5 for a,b in zip(box,reopened_box))
    result = {'ok':True,'part':prt,'body_count':len(bodies),'bbox':box,
              'reopened_verified':True,'reopened_bbox':reopened_box}
except Exception:
    result = {'ok':False,'error':traceback.format_exc()}
with open(out, 'w') as f: json.dump(result, f)
''' % (str(path/'result.json'), str(path/'model.prt'),
       *(str(n) for n in state['dimensions']))
        (path / 'journal.py').write_text(script, encoding='utf-8')
        with (path / 'nx.log').open('wb') as log:
            run_kwargs = dict(cwd=path, env=journal_environment(path),
                              stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            if os.name == 'nt':
                run_kwargs['creationflags'] = CREATE_NO_WINDOW
            run = subprocess.run([str(journal_runner()), str(path/'journal.py')], **run_kwargs)
        state['exit_code'] = run.returncode
        if not (path/'result.json').is_file():
            raise RuntimeError('NX did not produce a result. Check nx.log locally, the selected '
                               'NX installation, license availability and temporary folder access.')
        result = json.loads((path/'result.json').read_text())
        expected = state['dimensions']
        box = result.get('bbox', [])
        valid = (result.get('ok') is True and len(box)==6 and
                 all(abs((box[i+3]-box[i])-expected[i])<1e-5 for i in range(3))
                 and (path/'model.prt').stat().st_size > 0)
        state['status'] = 'succeeded' if valid else 'failed'
        state['geometry_verified'] = valid
    except Exception as error:
        state.update(status='failed', error=str(error))
    write(path / 'state.json', state)


def status(task_id):
    state = json.loads((directory(task_id)/'state.json').read_text())
    if state['status'] == 'running' and state.get('worker_pid'):
        import ctypes
        from ctypes import wintypes as W
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        kernel.OpenProcess.restype = W.HANDLE
        kernel.GetExitCodeProcess.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD)]
        kernel.CloseHandle.argtypes = [W.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, state['worker_pid'])
        if handle:
            try:
                code = W.DWORD()
                if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != 259:
                    state.update(status='interrupted', execution_state='unknown',
                                 error='Worker exited before final state; inspect artifacts before retry')
            finally:
                kernel.CloseHandle(handle)
        elif ctypes.get_last_error() == 87:
            state.update(status='interrupted', execution_state='unknown',
                         error='Worker no longer exists; inspect artifacts before retry')
        else:
            state['liveness'] = 'unknown_access_denied_or_query_failed'
    return state


def result(task_id):
    state = status(task_id)
    path = directory(task_id)/'result.json'
    return dict(state=state, result=json.loads(path.read_text()) if path.exists() else None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['submit','status','result','worker'])
    parser.add_argument('task_id', nargs='?')
    args = parser.parse_args()
    if args.action == 'worker':
        worker(args.task_id)
    else:
        value = submit() if args.action == 'submit' else globals()[args.action](args.task_id)
        print(json.dumps(value, indent=2))
