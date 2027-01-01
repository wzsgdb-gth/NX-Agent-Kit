"""Build a WorkBuddy-local direct Python plugin. No client settings are changed."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import workbuddy_native_plugin as native
from workbuddy_native_plugin import full, wb, require, NAME, MANIFEST, ROLES

VERSION = "0.7.64"
EXE = "runtime/venv/Scripts/python.exe"
CFG = "runtime/venv/pyvenv.cfg"
PTH = "runtime/venv/Lib/site-packages/nxak.pth"
PATHS = full.PATHS | {EXE, CFG, PTH}
FOLDERS = full.FOLDERS | {p.as_posix() for k in (EXE, CFG, PTH)
                          for p in Path(k).parents if p != Path(".")}


def runtime_files(package):
    exe = wb.local(wb.executable(package), True)
    require(exe == Path(sys.executable) and 0 < exe.stat().st_size <= 2**20)
    venv = exe.parent.parent
    deps = str(wb.local(venv / "Lib/site-packages"))
    require(deps.isascii() and not any(ch in deps for ch in "\r\n"))
    cfg = wb.read(venv / "pyvenv.cfg")
    settings = dict(row.split(" = ", 1) for row in cfg.decode("utf8").splitlines() if " = " in row)
    require(settings["include-system-site-packages"] == "false")
    require(wb.local(Path(settings["home"])) == Path(sys.base_prefix))
    paths = b"".join((str(wb.local(Path(deps) / child)) + "\n").encode("ascii")
                     for child in ("", "win32", "win32/lib", "Pythonwin", "pywin32_system32"))
    return {EXE: exe.read_bytes(), CFG: cfg, PTH: paths}


def render(package, root):
    files = full.render(package, root)
    files.update(runtime_files(package))
    manifest = json.loads(files[MANIFEST])
    manifest["version"] = VERSION
    files[MANIFEST] = wb.encode(manifest)
    config = json.loads(files["mcp.json"])
    background = native.direct_background(package, root)["mcpServers"]["nxak762_bg"]
    for role in ROLES:
        item = config["mcpServers"]["nxak2-" + role]
        if role == "background":
            item.update(background)
        else:
            args = full.migration.launch_args(package, root, "nx_" + role, False, True)
            require(args[5:] == (full.FLAGS if role == "runtime" else []))
            item.update(args=args, env={})
        item.update(command="./" + EXE, cwd="${PLUGIN_ROOT}")
    files["mcp.json"] = wb.encode(config)
    jobs = (package.parent / "background-home/.nxak-v2/jobs").as_posix()
    require(files[full.SKILL].decode().count("按原连接器的任务目录定位文件，核对自定义 jobs-home。") == 1)
    files[full.SKILL] = files[full.SKILL].decode().replace(
        "按原连接器的任务目录定位文件，核对自定义 jobs-home。", f"任务目录为 `{jobs}`，relative_path 相对其上一级解析。").encode()
    files["README.md"] = (files["README.md"].decode().replace(full.VERSION, VERSION)
                          + f"\n本机 Python 直连，后台任务目录为 `{jobs}`。安装路径变化时需重新生成。\n").encode()
    return files


def verify(folder, files, installed=False):
    wb.local(folder)
    require(set(files) == PATHS)
    seen = set()
    for f in folder.rglob("*"):
        wb.local(f, not f.is_dir())
        rel = f.relative_to(folder)
        if installed and rel.parts[0] == ".in_use":
            require((len(rel.parts) == 1 and f.is_dir()) or
                    (len(rel.parts) == 2 and f.is_file() and f.stat().st_size <= 4096
                     and f.name.isascii() and f.name.isdecimal()))
            continue
        seen.add(rel.as_posix())
    require(seen == PATHS | FOLDERS)
    for key, content in files.items():
        file = wb.local(folder / key, True)
        require(file.stat().st_size == len(content) and file.read_bytes() == content)


def build(out, files):
    require(set(files) == PATHS)
    wb.local(out.parent)
    out.mkdir(mode=0o700)
    folder = out / NAME
    for key in sorted(files):
        path = folder / key
        path.parent.mkdir(parents=True, exist_ok=True)
        wb.write(path, files[key])
    verify(folder, files)
    archive = out / (NAME + ".zip")
    with zipfile.ZipFile(archive, "x") as z:
        for key in sorted(files):
            z.writestr(zipfile.ZipInfo(key), files[key])
    with zipfile.ZipFile(archive) as z:
        require(z.namelist() == sorted(files) and all(z.read(k) == files[k] for k in files))
    return hashlib.sha256(archive.read_bytes()).hexdigest()


async def probe(folder, files, root, installed=False, *, extra_runtime=(), background_shapes=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    import workbuddy_full_smoke as checker

    verify(folder, files, installed)
    sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "v2"))
    expected, digest = checker.menus()
    if background_shapes is not None:
        expected["background"]["nx_background_submit"]["properties"]["shape"]["enum"] = list(background_shapes)
    if extra_runtime:
        from core_migration import read_catalog
        catalog, current = read_catalog(checker.HERE.parents[1] / "docs/tools.json")
        require(current == digest and not set(extra_runtime).intersection(expected["runtime"]))
        expected["runtime"].update({name: catalog[name] for name in extra_runtime})
    servers = json.loads(files["mcp.json"])["mcpServers"]

    async def one(role):
        item = servers["nxak2-" + role]
        require(item["command"] == "./" + EXE)
        with TemporaryDirectory() as tmp, open(os.devnull, "w") as err:
            home = Path(tmp).resolve()
            env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA",
                                 "LOCALAPPDATA", "UGII_USER_PROFILE_DIR"), str(home))
            env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
            env.update(item["env"])
            params = StdioServerParameters(command=str(folder / EXE), args=item["args"], env=env, cwd=folder.parent)
            async with asyncio.timeout(40), stdio_client(params, errlog=err) as pipes:
                async with ClientSession(*pipes) as client:
                    await client.initialize()
                    return await checker.inspect_session(client, role, root, home, expected[role])

    counts = await asyncio.gather(*(one(role) for role in ROLES))
    verify(folder, files, installed)
    require(counts == [7, 40 + len(extra_runtime), 7])
    return dict(counts=dict(zip(ROLES, counts)), catalog_sha256=digest, client_verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "archive", "root", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    a = parser.parse_args()
    native.checked_sources(a.package, a.archive)
    for base in (a.package, a.root, Path.home() / ".workbuddy"):
        require(not a.out.is_relative_to(base))
    files = render(a.package, a.root)
    sha = build(a.out, files)
    print(json.dumps(dict(sha256=sha, **asyncio.run(probe(a.out / NAME, files, a.root)))))
