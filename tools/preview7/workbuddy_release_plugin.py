"""Build and verify a local, read-only WorkBuddy plugin for a trusted V2 install.

The two plugin versions target the same 07.60 engine. No WorkBuddy state is
edited. Keep the generated files local because they include installation paths.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import workbuddy_project as wb
from workbuddy_check_plugin import label, SCHEMA

NAME = "nx-agent-kit-v2"
VERSIONS = ("0.7.60", "0.7.61")
ENGINE = "c0f604ee1be80d9dc93d0412a04f05c8a87bd02045db3f955fd2c04dfde50804"


def require(ok):
    if not ok:
        raise ValueError("WorkBuddy release plugin verification failed")


def checked_sources(package, archive):
    _check_pinned(package, archive, ENGINE)


def _check_pinned(package, archive, sha256):
    wb.local(package)
    wb.local(wb.executable(package), True)
    require(wb.read(package / "v2/.venv/.nxak-managed-v2") == b"NXAK2")
    require(wb.local(archive, True).stat().st_size <= 8 * 1024 * 1024)
    data = archive.read_bytes()
    require(hashlib.sha256(data).hexdigest() == sha256)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            if name.startswith("v2/") and name.endswith(".py"):
                source = wb.local(package / name, True)
                require(source.stat().st_size == z.getinfo(name).file_size
                        and source.read_bytes() == z.read(name))


def render(package, root, version):
    require(version in VERSIONS)
    wb.local(root)
    folder = next((d for d in ("NXBIN", "UGII") if (root / d / "ugraf.exe").is_file()), None)
    require(folder)
    wb.local(root / folder / "ugraf.exe", True)
    servers, connectors = {}, []
    for role, method in wb.ROLES.items():
        name = "nxak2-" + role
        script = wb.local(package / "v2" / ("workbuddy_" + role + ".py"), True)
        # WorkBuddy requires an executable basename. Treat local paths as data.
        invoke = ("& $env:NXAK_V2_PYTHON -I -B $env:NXAK_V2_ENTRY --root $env:NXAK_V2_ROOT "
                  "--only " + method + "; exit $LASTEXITCODE")
        servers[name] = dict(type="stdio", command="powershell.exe",
                             args=["-NoLogo", "-NoProfile", "-NonInteractive", "-Command", invoke],
                             cwd="${PLUGIN_ROOT}", env={"NXAK_PLUGIN_VERSION": version,
                                "NXAK_V2_PYTHON": str(wb.executable(package)),
                                "NXAK_V2_ENTRY": str(script), "NXAK_V2_ROOT": str(root)})
        connectors.append(dict(id=NAME + "." + name, name=name, provider=NAME,
                               displayName=label("NXAK V2 " + role.upper()),
                               description=label("Siemens NX • " + method)))
    desc = dict(zh="本机 UG 版本检查与运行状态查询", en="Local NX version and runtime checks")
    display = dict(displayName=dict(zh="NX 智能体工具包 V2", en="NX Agent Kit V2"), description=desc)
    ext = dict(schemaVersion="1.0.0", display=display, connectors=connectors)
    manifest = {"$schema": SCHEMA + "plugin.schema.json", "name": NAME, "version": version,
                "description": desc["en"], "author": {"name": "NXAK"},
                "extensions": {"ai.workbuddy": ext}}
    notes = (f"# NX Agent Kit V2 • {version}\n\n"
             "仅限本机，包含安装路径，请勿上传。依赖已安装的 V2 07.60 引擎。\n"
             "nxak2-api 仅提供 dev_environment，nxak2-runtime 仅提供 nx_toolbox。\n"
             "两个入口均不会启动 UG。无只读桥时运行时可显示 offline。\n"
             "升级后请核对插件版本和两个工具。回退时只移除 V2 并重新安装上一版插件。\n")
    return {".codebuddy-plugin/plugin.json": wb.encode(manifest),
            "mcp.json": wb.encode({"$schema": SCHEMA + "mcp.schema.json", "mcpServers": servers}),
            "ai.workbuddy/assets/icon.svg": (
                b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
                b'<rect width="64" height="64" rx="15" fill="#0C2441"/>'
                b'<path fill="#70EDCF" d="M9 19 32 7l23 12-23 12Z"/>'
                b'<path fill="#309ED7" d="M9 23l21 11v23L9 46Z"/>'
                b'<path fill="#1AB3A2" d="M34 34l21-11v23L34 57Z"/>'
                b'<ellipse cx="32" cy="19" rx="10" ry="5.4" fill="#0C2441"/>'
                b'<path d="M40 38v7l9-13" stroke="white" stroke-width="3" fill="none"/>'
                b'</svg>'),
            "README.md": notes.encode("utf-8")}


def verify(folder, files):
    wb.local(folder)
    actual = set()
    for entry in folder.rglob("*"):
        wb.local(entry, not entry.is_dir())
        actual.add(entry.relative_to(folder).as_posix())
    require(actual == set(files) | {".codebuddy-plugin", "ai.workbuddy", "ai.workbuddy/assets"})
    for name, content in files.items():
        require(wb.read(folder / name) == content)


def build(dest, files):
    wb.local(dest.parent)
    dest.mkdir(mode=0o700)
    folder = dest / NAME
    folder.mkdir()
    (folder / ".codebuddy-plugin").mkdir()
    (folder / "ai.workbuddy/assets").mkdir(parents=True)
    archive = dest / (NAME + ".zip")
    with zipfile.ZipFile(archive, "x") as z:
        for name, content in files.items():
            wb.write(folder / name, content)
            z.writestr(zipfile.ZipInfo(name), content)
    verify(folder, files)
    with zipfile.ZipFile(archive) as z:
        require(z.namelist() == list(files) and all(z.read(k) == v for k, v in files.items()))
    return hashlib.sha256(archive.read_bytes()).hexdigest()


def main():
    cli = argparse.ArgumentParser(allow_abbrev=False)
    for opt in ("package", "archive", "root", "out"):
        cli.add_argument("--" + opt, type=Path, required=True)
    a = cli.parse_args()
    checked_sources(a.package, a.archive)
    wb.local(a.out.parent)
    require(a.out.name and a.out.name not in (".", "..") and ":" not in a.out.name
            and not a.out.name.endswith((" ", ".")) and not a.out.is_reserved())
    for base in (a.package, a.root, Path.home() / ".workbuddy"):
        require(not a.out.is_relative_to(base))
    both = {v: render(a.package, a.root, v) for v in VERSIONS}
    a.out.mkdir(mode=0o700)
    digests = {v: build(a.out / v, files) for v, files in both.items()}
    report = dict(name=NAME, engine_sha256=ENGINE, plugin_sha256=digests, installed=False)
    wb.write(a.out / "bundles.json", wb.encode(report))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
