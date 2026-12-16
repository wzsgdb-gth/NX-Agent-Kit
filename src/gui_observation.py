"""Desktop-side isolated optional pywinauto observation."""
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]


def run_observer(command,timeout=30):
    try:
        result=subprocess.run(command,capture_output=True,timeout=timeout,
                              creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return dict(status='timeout',action_sent=False,
                    message='Observation worker killed; no control action was requested')
    if result.returncode:
        return dict(status='failed',action_sent=False,exit_code=result.returncode,
                    error=result.stderr.decode('utf-8',errors='replace')[-3000:])
    try:
        data=json.loads(result.stdout.decode('utf-8'))
    except (ValueError,UnicodeError) as error:
        return dict(status='failed',action_sent=False,error='Invalid worker JSON: '+repr(error))
    errors=[row['error'] for rows in data.get('backends',{}).values() for row in rows if 'error' in row]
    return dict(status='partial' if errors else ('observed' if data.get('pids') else 'no_nx_process'),
                action_sent=False,observation=data,errors=errors)


def observe():
    return run_observer([sys.executable,str(ROOT/'workspace/reducer_v1/bg/gui_pywinauto_observe.py'),'--json'])
