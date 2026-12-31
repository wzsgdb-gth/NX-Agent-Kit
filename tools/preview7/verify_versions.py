"""Serial read-only background probes for explicitly selected trusted local NX installs."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory


JOURNAL = r'''
import ctypes
import json
import os
from pathlib import Path
import sys

folder = Path(__file__).resolve().parent
if os.environ.pop("NXAK_EMPTY_PROBE", "") != "__TOKEN__":
    raise RuntimeError("private probe only")
import NXOpen
import NXOpen.UF

def main():
    session = NXOpen.Session.GetSession()
    if session.Parts.Work is not None or session.Parts.Display is not None:
        raise RuntimeError("empty session required")
    uf = NXOpen.UF.UFSession.GetUFSession()
    release = os.environ.get("UGII_FULL_VERSION") or os.environ.get("UGII_VERSION", "")
    dll = ctypes.create_unicode_buffer(32768)
    if not ctypes.windll.kernel32.GetModuleFileNameW(ctypes.c_void_p(sys.dllhandle), dll, len(dll)):
        raise RuntimeError("Python DLL unavailable")
    root = Path(os.environ["UGII_BASE_DIR"]).resolve()
    def local(path):
        return str(Path(path).resolve().relative_to(root))
    status = dict(token="__TOKEN__", release=release, python=list(sys.version_info[:3]),
                  python_dll=local(dll.value), nxopen=local(NXOpen.__file__),
                  root_ok=(root == Path(__ROOT__)),
                  ugii_ok=(Path(os.environ["UGII_ROOT_DIR"]).resolve() == root / "UGII"),
                  private_temp=all(Path(os.environ[k]).resolve() == folder / "temp"
                                   for k in ("TMP","TEMP")),
                  empty=(session.Parts.Work is None and session.Parts.Display is None),
                  capabilities={name: hasattr(session, name)
                                for name in ("Parts", "DexManager", "ListingWindow", "MeasureManager")})
    with (folder / "report.json").open("x", encoding="utf-8") as out:
        json.dump(status, out)

if __name__ == "__main__":
    main()
'''


def probe(nx_process, root, offline):
    runner = nx_process.runner(root)
    dlls = [p for p in runner.parent.glob("python*.dll") if re.fullmatch(r"python\d{2,3}\.dll", p.name, re.I)]
    if len(dlls) != 1:
        raise RuntimeError("ambiguous bundled Python")
    expected = dlls[0]
    with TemporaryDirectory(prefix="nxak-empty-") as work:
        folder = Path(work).resolve()
        env = nx_process.environment(root, folder)
        selected = [root/name for name in ("NXBIN","UGII") if (root/name).is_dir()]
        path = [Path(x.strip().strip('"')) for x in env["PATH"].split(os.pathsep)]
        if (path[:len(selected)] != selected or any(
                p.casefold() in ("nxbin","ugii") for entry in path[len(selected):] for p in entry.parts)
                or any(k in env for k in ("PYTHONHOME","PYTHONPATH","UGII_CUSTOM_DIRECTORY_FILE"))):
            raise RuntimeError("non-isolated environment")
        token = secrets.token_hex(16)
        journal = folder / "empty.py"
        code = JOURNAL.replace("__TOKEN__", token).replace("__ROOT__", ascii(str(root)))
        compile(code, "empty.py", "exec")
        report = dict(installation=root.name, bundled=expected.name, isolated_path=True, executed=False)
        if offline:
            return report
        journal.write_text(code, encoding="ascii")
        env["NXAK_EMPTY_PROBE"] = token
        proc = subprocess.run([str(runner), str(journal)], cwd=folder, env=env, timeout=120,
                              creationflags=subprocess.CREATE_NO_WINDOW,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        receipt = folder / "report.json"
        if proc.returncode or not receipt.is_file():
            lines = proc.stdout.decode("utf8", "replace").splitlines()
            if any("client newer than server" in line for line in lines):
                raise RuntimeError("license client newer than server")
            raise RuntimeError("journal result unavailable (exit %d)" % proc.returncode)
        result = json.loads(receipt.read_text(encoding="utf-8"))
        import dc_mcp
        version = dc_mcp._build(runner)
        module = root / result["nxopen"]
        allowed = [runner.parent / expected.name, runner.parent / "python" / expected.name]
        if (not version or dc_mcp._build(module) != version
                or dc_mcp._build(runner.parent / "ugraf.exe") != version
                or module.resolve(strict=True) != module or not module.is_relative_to(root)
                or module.name.lower() != "nxopen.pyd"):
            raise RuntimeError("NXOpen build mismatch")
        result["build"] = version
        result["release"] = result["release"] if re.fullmatch(r"[0-9.]{1,32}", result["release"]) else None
        if (result.pop("token") != token or not all(result[k] for k in ("empty","root_ok","ugii_ok","private_temp"))
                or root/result["python_dll"] not in allowed
                or expected.name.lower() != "python%d%d.dll" % tuple(result["python"][:2])
                or not result["nxopen"]):
            raise RuntimeError("runtime identity mismatch")
        report.update(result, executed=True)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True, action="append")
    parser.add_argument("--check-only", action="store_true")
    opts = parser.parse_args()
    source = opts.source.resolve(strict=True)
    sys.path.insert(0, str(source / "v2"))
    import nx_process
    if Path(nx_process.__file__).resolve() != source / "v2/nx_process.py":
        raise RuntimeError("wrong environment module")
    roots = [p.absolute() for p in opts.root]
    if len(set(roots)) != len(roots):
        parser.error("select distinct installations")
    errors = 0
    for root in roots:
        try:
            print(json.dumps(probe(nx_process, root, opts.check_only)), flush=True)
        except Exception as exc:
            errors += 1
            print(json.dumps(dict(installation=root.name, failure=type(exc).__name__,
                                  reason=str(exc) if type(exc) is RuntimeError else "probe failed")), flush=True)
            if isinstance(exc, subprocess.TimeoutExpired):
                break
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
