"""Build and manage an optional Skill and MCP host, independently of NX."""
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bundle_cli
import core_versions as versions
import package_v2 as pack

FILES = tuple(sorted([
    "LICENSE", "LICENSE-GPL-3.0", "LICENSE-PERSONAL.md", "LICENSE-SCOPE.json", "THIRD_PARTY_NOTICES.md", *pack.HOT_FILES,
    *("v2/" + name for name in """
        bundle_cli.py core_versions.py package_v2.py plugin_bundle.py plugin_check.py
        plugins.py PLUGINS.md requirements.txt tests/test_plugin_suite.py
        tests/test_plugins.py tests/test_plugins_live.py
    """.split()),
]))
SUITE = dict(status="passed", total=96, skipped=0, default_denied=True, hot_switch=True,
             digest_pinning=True, worker_start_gate=True, windows_job_verified=(os.name == "nt"),
             windows_sandbox_verified=(os.name == "nt"))


def payload(root):
    return pack._encode({name: pack.source_bytes(root / name) for name in FILES}, FILES)


def checked(path):
    info = pack._verify(path, FILES)
    data = pack.regular(path, pack.ARCHIVE_LIMIT)
    if pack.digest(data) != info["sha256"] or data != payload(pack.ROOT):
        raise ValueError("expected the exact trusted plugin host sources")
    return data


def _passed(suite):
    return (type(suite) is dict and suite == SUITE
            and all(type(suite[k]) is type(v) for k, v in SUITE.items()))


def _run(data):
    info = pack._inspect_zip(data, FILES)
    with TemporaryDirectory(prefix="nxak-host-") as tmp:
        work = Path(tmp).resolve()
        home, code = work / "home", work / "package"
        home.mkdir()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in FILES + (pack.MANIFEST,):
                dest = code / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as out:
                    out.write(archive.read(name))
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "COMSPEC", "WINDIR", "SYSTEMDRIVE", "LANG", "PATHEXT",
            "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "PATH"}}
        env.update(HOME=str(home), USERPROFILE=str(home), TEMP=str(home), TMP=str(home),
                   TMPDIR=str(home), LOCALAPPDATA=str(home), APPDATA=str(home))
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "plugin_check.py"],
                              cwd=code / "v2", env=env, capture_output=True, timeout=300,
                              stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode:
            raise RuntimeError("check the optional SDK environment and plugin tests")
        suite = json.loads(proc.stdout, object_pairs_hook=versions._unique)
        if not _passed(suite) or payload(code) != data:
            raise ValueError("incomplete plugin host checks")
        return dict(schema=1, edition="plugins", package_sha256=info["sha256"], files=len(FILES),
                    offline_passed=True, production_ready=False, v1_cutover=False, suite=suite)


def check_sources(root):
    data = payload(root)
    if data != payload(pack.ROOT):
        raise ValueError("plugin sources differ from the trusted checkout")
    return _run(data)


def install(store, path):
    data = checked(path)
    return versions._install(store, path, FILES, expected=data)


def activate(store, key, report):
    evidence = versions._json(report)
    if (pack.digest(payload(pack.ROOT)) != key or evidence.get("files") != len(FILES)
            or evidence.get("edition") != "plugins" or not _passed(evidence.get("suite"))
            or evidence.get("package_sha256") != key):
        raise ValueError("expected plugin host evidence for this build")
    return versions.activate(store, key, report)


def detach(store, key):
    """Archive only the selection. Running sessions and plugin data remain untouched."""
    root = versions._store(store)
    with versions._mutation(root):
        if versions._pointer(root)["current"] != versions._id(key):
            raise ValueError("select the exact active host")
        saved = root / ("detached-" + uuid.uuid4().hex + ".json")
        (root / "selection.json").rename(saved)
        return dict(current=None, detached=key, running_sessions_stopped=False)


def serve(store, root, skills, grants):
    """Pin a checked host at process startup. Only explicitly listed tools are visible."""
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("run the host with -I -B")
    code = versions.active_root(store)
    if (not root.is_absolute() or root.anchor.startswith(chr(92)) or root.is_relative_to(store)
            or root.is_relative_to(pack.ROOT) or store.is_relative_to(root)):
        raise ValueError("use a separate local plugin data directory")
    versions._directory(root)
    cli = code / "plugins.py"
    pack.regular(cli, pack.FILE_LIMIT)
    args = [str(cli), "--root", str(root), "serve"]
    for option, values in (("--skill", skills), ("--allow", grants)):
        args.extend(option + "=" + value for value in values)
    sys.argv = args
    runpy.run_path(str(cli), run_name="__main__")


if __name__ == "__main__":
    bundle_cli.main(sys.modules[__name__], "nxak-plugins", __doc__)
