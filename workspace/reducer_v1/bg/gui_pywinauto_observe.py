"""Optional pywinauto adapter. Read only, no focus/click/type calls."""
import json
from pathlib import Path
import time
import csv
import subprocess
import sys


def observe_pywinauto():
    import pywinauto
    from pywinauto import Application
    output=subprocess.check_output(['tasklist','/FI','IMAGENAME eq ugraf.exe','/FO','CSV','/NH'],timeout=5)
    pids=[int(r[1]) for r in csv.reader(output.decode(errors='replace').splitlines())
          if len(r)>1 and r[0].lower()=='ugraf.exe']
    result=dict(version=pywinauto.__version__,
                pids=pids,backends={},scope='read_only_no_control_operations')
    for backend in ['win32','uia']:
        rows=[]
        for pid in pids:
            try:
                app=Application(backend=backend).connect(process=pid,timeout=5)
                for window in app.windows():
                    if not window.is_visible():continue
                    controls=[]
                    for child in window.descendants()[:200]:
                        try:
                            info=child.element_info
                            controls.append(dict(name=info.name,class_name=info.class_name,
                                                 control_type=getattr(info,'control_type',None),
                                                 automation_id=getattr(info,'automation_id',None),
                                                 enabled=child.is_enabled()))
                        except Exception as error:
                            controls.append(dict(error=repr(error)))
                    rows.append(dict(handle=window.handle,title=window.window_text(),
                                     controls=controls,control_sample_limit=200))
            except Exception as error:rows.append(dict(pid=pid,error=repr(error)))
        result['backends'][backend]=rows
    return result


def main():
    result=observe_pywinauto()
    if '--json' in sys.argv:
        sys.stdout.buffer.write(json.dumps(result,ensure_ascii=False).encode('utf-8'))
        return
    path=Path(__file__).with_name('gui_pywinauto_%d.json'%time.time())
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(path)
    for backend,rows in result['backends'].items():
        print(backend,'visible windows',sum('handle' in r for r in rows),
              'controls',sum(len(r.get('controls',[])) for r in rows),
              'errors',[r['error'] for r in rows if 'error' in r])


if __name__=='__main__':main()
