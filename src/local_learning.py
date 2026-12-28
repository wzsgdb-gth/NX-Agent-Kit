"""Local, untrusted observations. No recorded code is imported by this module."""
import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path

if __package__:
    from .journal_env import journal_environment
else:
    from journal_env import journal_environment

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"


def context():
    key = os.getenv("NXAK_INSTALLATION_ID", "")
    if not re.fullmatch(r"nx-[a-zA-Z0-9.-]+", key):
        raise ValueError("Load setup environment first")
    return LOCAL / key / "learning"


def write(path, value):
    with path.open("x", encoding="utf8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def doctor():
    rows = []
    for f in LOCAL.glob("nx-*/cursor.json"):
        env = json.loads(f.read_text("utf8"))["mcpServers"]["nx_api"]["env"]
        root = Path(env["UGII_BASE_DIR"])
        b = root / "NXBIN"
        rows.append(dict(profile=f.parent.name, build=env.get("NXAK_BUILD"),
                         executable=(b/"ugraf.exe").is_file(),
                         runner=(b/"run_journal.exe").is_file(),
                         xml=any((b/"managed").glob("NXOpen*.xml")),
                         headers=any((root/"UGOPEN/NXOpen").glob("*.hxx")),
                         cache_present=any(Path(env["NXAK_KNOWLEDGE_HOME"]).glob("*.sqlite*"))))
    return dict(python=sys.version.split()[0], profiles=rows,
                next_action="Run setup.ps1" if not rows else "Load selected environment, run agent.py probe",
                scope="Static paths only. NX connection, licence and geometry unknown.")


def analyze(path):
    raw = path.read_bytes()
    if len(raw)>4_000_000:
        raise ValueError("Split the recording first")
    tree = ast.parse(raw)
    calls = []
    for n in sorted((v for v in ast.walk(tree) if isinstance(v, ast.Call)),
                    key=lambda v:(v.lineno,v.col_offset)):
        names = []
        obj = n.func
        while isinstance(obj,ast.Attribute):
            names.insert(0,obj.attr)
            obj = obj.value
        if isinstance(obj,ast.Name):
            names.insert(0,obj.id)
        calls.append(dict(line=n.lineno, symbol=".".join(names) or "<dynamic>",
                          positional=len(n.args), keywords=[k.arg for k in n.keywords],
                          numeric_slots=[i for i,a in enumerate(n.args) if isinstance(a,ast.Constant)
                                         and type(a.value) in (int,float)]))
    return dict(sha256=digest(raw), calls=calls, scope="Source order only. Not executed.")


def candidate(name):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError("Use lowercase ASCII tool name")
    return context() / "candidates" / ("nx_local_"+name)


def learn(name, path):
    plan = analyze(path)
    dest = candidate(name)
    dest.mkdir(parents=True,exist_ok=False)
    write(dest/"plan.json",plan)
    (dest/"journal.py").write_text("raise RuntimeError('Replace with reviewed parameterized Journal')\n","utf8")
    write(dest/"params.json",{})
    (dest/"API_TRACE.md").write_text("# API evidence pending\n","utf8")
    return dict(candidate=str(dest),calls=len(plan["calls"]),activated=False)


def run(name, approval):
    src = candidate(name)
    code = (src/"journal.py").read_bytes()
    params = (src/"params.json").read_bytes()
    json.loads(params)
    fingerprint = digest(code+b"\0"+params)
    if approval != fingerprint:
        return dict(executed=False,review_sha256=fingerprint,review=str(src))
    runner = Path(os.environ["UGII_BASE_DIR"])/"NXBIN/run_journal.exe"
    if not runner.is_file():
        raise FileNotFoundError(runner)
    job = context()/"jobs"/uuid.uuid4().hex
    job.mkdir(parents=True)
    (job/"journal.py").write_bytes(code)
    (job/"params.json").write_bytes(params)
    record = dict(name=name,sha256=fingerprint,time=time.time(),job=job.name,
                  status="unknown",trusted=False)
    write(job/"started.json",record)
    try:
        with (job/"journal.log").open("xb") as log:
            result=subprocess.run([str(runner),str(job/"journal.py")],cwd=job,stdout=log,
                                  env=journal_environment(job), stderr=subprocess.STDOUT,timeout=600)
        record["exit_code"]=result.returncode
        record["status"]="error" if result.returncode else "unverified"
        if not result.returncode and (job/"result.json").is_file():
            info=json.loads((job/"result.json").read_text("utf-8-sig"))
            prt=job/"output.prt"
            if info.get("reopened_verified") is True and prt.is_file() and prt.stat().st_size:
                record.update(status="reported_success",part_sha256=digest(prt.read_bytes()))
    except (OSError,ValueError,subprocess.TimeoutExpired,AttributeError) as exc:
        record["reason"]=type(exc).__name__
    write(job/"observation.json",record)
    return dict(record=record,directory=str(job))


def history(query="", errors=False):
    hits=[]
    for start in (context()/"jobs").glob("*/started.json"):
        end=start.with_name("observation.json")
        row=json.loads((end if end.exists() else start).read_text("utf8"))
        if query.casefold() in row["name"].casefold() and (not errors or row["status"]!="reported_success"):
            row["trusted"]=False
            hits.append(row)
    return sorted(hits,key=lambda r:r["time"],reverse=True)[:25]


def export(name):
    src=candidate(name)
    files={f:(src/f).read_bytes() for f in ["journal.py","params.json","API_TRACE.md"]}
    archive=src.parent/(src.name+"-"+uuid.uuid4().hex[:8]+".zip")
    with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED) as z:
        for f,b in files.items():
            z.writestr(f,b)
        z.writestr("adapter.json",json.dumps(dict(name=src.name,build=os.getenv("NXAK_BUILD"),
                     trusted=False,sha256={f:digest(b) for f,b in files.items()}),indent=2))
    return dict(local_archive=str(archive),published=False)


def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("doctor")
    for action in ("learn","run-journal","export-adapter"):
        p=sub.add_parser(action)
        p.add_argument("name")
        if action=="learn":
            p.add_argument("recording",type=Path)
        if action=="run-journal":
            p.add_argument("--reviewed-sha256")
    sub.add_parser("history").add_argument("query",nargs="?",default="")
    a=parser.parse_args()
    result={"doctor":doctor,"learn":lambda:learn(a.name,a.recording),
            "run-journal":lambda:run(a.name,a.reviewed_sha256),
            "history":lambda:history(a.query),"export-adapter":lambda:export(a.name)}[a.action]()
    print(json.dumps(result,ensure_ascii=False,indent=2))

