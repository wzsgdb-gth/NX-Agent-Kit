"""Build a local WorkBuddy 0.7.63 plugin with a fixed three-role Windows launcher."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

import workbuddy_full_plugin as full
from workbuddy_full_plugin import ENGINE, MANIFEST, NAME, checked_sources, require, wb

VERSION = "0.7.63"
EXE = "runtime/NxakLauncher.exe"
PATHS = full.PATHS | {EXE}
FOLDERS = full.FOLDERS | {"runtime"}
ROLES = ("api", "runtime", "background")


def direct_background(package, root):
    """Optional standalone entry for clients with an explicit MCP allowlist. Never edit it here."""
    home = wb.local(package.parent / "background-home")
    require(str(home).isascii() and home.is_dir())
    env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP"), str(home))
    env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
    entry = wb.local(package / "v2/serve.py", True)
    item = dict(type="stdio", command=str(wb.local(wb.executable(package), True)),
                args=["-I", "-B", str(entry), "background", "--root", str(wb.local(root))], env=env)
    return {"mcpServers": {"nxak762_bg": item}}


def source(package, root):
    """No shell or user-supplied launch arguments. Quote Windows argv at build time."""
    python = wb.local(wb.executable(package), True)
    wb.local(root)
    home = wb.local(package.parent / "background-home")
    require(str(home).isascii())
    cases = []
    for role in ROLES:
        if role == "background":
            entry = wb.local(package / "v2/serve.py", True)
            argv = ["-I", "-B", str(entry), role, "--root", str(root)]
        else:
            argv = full.migration.launch_args(package, root, "nx_" + role, False, True)
            require(argv[5:] == (full.FLAGS if role == "runtime" else []))
        args = json.dumps(subprocess.list2cmdline(argv))
        cases.append('case "' + role + '": command = ' + args + '; break;')
    return """using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
class NxakLauncher {
    static void Relay(Stream input, Stream output) {
        byte[] data = new byte[8192];
        int n;
        while ((n = input.Read(data, 0, data.Length)) > 0) {
            output.Write(data, 0, n);
            output.Flush();
        }
    }
    static int Main(string[] args) {
        if (args.Length != 1) return 2;
        string command;
        switch (args[0]) {
            """ + "\n            ".join(cases) + """
            default: return 2;
        }
        try {
            var start = new ProcessStartInfo(""" + json.dumps(str(python)) + """, command) {
                UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardInput = true, RedirectStandardOutput = true
            };
            if (args[0] == "background") {
                string home = """ + json.dumps(str(home)) + """;
                if (!Directory.Exists(home) || (File.GetAttributes(home) & FileAttributes.ReparsePoint) != 0) return 4;
                foreach (var key in new[] {"USERPROFILE", "HOME", "TEMP", "TMP"})
                    start.EnvironmentVariables[key] = home;
                start.EnvironmentVariables["HOMEDRIVE"] = Path.GetPathRoot(home).TrimEnd((char)92);
                start.EnvironmentVariables["HOMEPATH"] = home.Substring(2);
            }
            using (var child = Process.Start(start)) {
                var input = child.StandardInput.BaseStream;
                var pump = new Thread(() => {
                    try { using (input) { Relay(Console.OpenStandardInput(), input); } }
                    catch (IOException) {}
                    catch (ObjectDisposedException) {}
                });
                pump.IsBackground = true;
                pump.Start();
                Relay(child.StandardOutput.BaseStream, Console.OpenStandardOutput());
                child.WaitForExit();
                return child.ExitCode;
            }
        }
        catch (Exception) { Console.Error.WriteLine("NXAK launcher failed"); return 3; }
    }
}
"""


def compile_launcher(code):
    dotnet = Path(os.environ["ProgramFiles"]) / "dotnet"
    sdk = [d for d in (dotnet / "sdk").iterdir()
           if d.name.replace(".", "").isdecimal() and (d / "Roslyn/bincore/csc.dll").is_file()]
    require(sdk)
    compiler = max(sdk, key=lambda d: tuple(map(int, d.name.split(".")))) / "Roslyn/bincore/csc.dll"
    framework = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
    libs = ["-r:" + str(framework / x) for x in ("mscorlib.dll", "System.dll", "System.Core.dll")]
    with TemporaryDirectory(prefix="nxak-launch-") as temp:
        folder = Path(temp)
        (folder / "Launcher.cs").write_text(code, encoding="ascii")
        subprocess.run([str(dotnet / "dotnet.exe"), str(compiler), "-noconfig", "-nostdlib",
                        "-nologo", "-deterministic", "-optimize+", "-target:exe",
                        "-out:NxakLauncher.exe", *libs, "Launcher.cs"],
                       cwd=folder, check=True, timeout=60)
        return wb.read((folder / "NxakLauncher.exe").resolve())


def render(package, root, version=VERSION):
    require(version == VERSION)
    files = full.render(package, root)
    manifest = json.loads(files[MANIFEST])
    manifest["version"] = version
    files[MANIFEST] = wb.encode(manifest)
    config = json.loads(files["mcp.json"])
    require(set(config["mcpServers"]) == {"nxak2-" + r for r in ROLES})
    for role in ROLES:
        config["mcpServers"]["nxak2-" + role] = dict(
            type="stdio", command="./" + EXE, args=[role], cwd="${PLUGIN_ROOT}", env={})
    files["mcp.json"] = wb.encode(config)
    files[EXE] = compile_launcher(source(package, root))
    jobs = (package.parent / "background-home/.nxak-v2/jobs").as_posix()
    instructions = files[full.SKILL].decode("utf8")
    require("按原连接器的任务目录定位文件，核对自定义 jobs-home。" in instructions)
    files[full.SKILL] = (instructions.replace("按原连接器的任务目录定位文件，核对自定义 jobs-home。", f"任务目录为 `{jobs}`，relative_path 相对该目录的上一级解析。")
                        .replace("同名兼容入口只支持长方体。", "同名兼容入口只支持长方体，不要用它执行后台任务。")).encode()
    files["README.md"] = (files["README.md"].decode().replace(full.VERSION, version)
                          .replace("本次升级从两个只读工具扩展到", "本机编译的启动器连接 ")
                          + "\n启动器只接受 api、runtime 或 background，安装目录发生变化时需要重新生成。\n"
                          + f"后台任务只通过 nxak2-background 提交，保存在 `{jobs}`。"
                          "不要使用 nxak2-runtime 的同名兼容工具提交后台任务。\n").encode()
    return files


def verify(folder, files, *, installed=False):
    wb.local(folder)
    require(set(files) == PATHS)
    actual = set()
    for path in folder.rglob("*"):
        wb.local(path, not path.is_dir())
        rel = path.relative_to(folder)
        if installed and rel.parts[0] == ".in_use":
            require((len(rel.parts) == 1 and path.is_dir()) or
                    (len(rel.parts) == 2 and path.is_file() and path.stat().st_size <= 4096
                     and rel.name.isascii() and rel.name.isdecimal()))
            continue
        actual.add(rel.as_posix())
    require(actual == PATHS | FOLDERS)
    for name in PATHS:
        require(wb.read(folder / name) == files[name])


def build(dest, files):
    require(set(files) == PATHS)
    wb.local(dest.parent)
    dest.mkdir(mode=0o700)
    folder = dest / NAME
    folder.mkdir()
    archive = dest / (NAME + ".zip")
    with zipfile.ZipFile(archive, "x") as z:
        for name in sorted(PATHS):
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            wb.write(path, files[name])
            z.writestr(zipfile.ZipInfo(name), files[name])
    verify(folder, files)
    with zipfile.ZipFile(archive) as z:
        require(z.namelist() == sorted(PATHS) and all(z.read(k) == files[k] for k in PATHS))
    return hashlib.sha256(archive.read_bytes()).hexdigest()


async def smoke(folder, files, root, *, installed=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    import workbuddy_full_smoke as checker

    verify(folder, files, installed=installed)
    sys.path.insert(1, str(HERE.parents[1] / "v2"))
    expected, digest = checker.menus()
    counts = {}
    for role in ROLES:
        with TemporaryDirectory(prefix="nxak-native-") as tmp, open(os.devnull, "w") as err:
            home = Path(tmp).resolve()
            env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA",
                                 "LOCALAPPDATA", "UGII_USER_PROFILE_DIR"), str(home))
            env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
            server = StdioServerParameters(command=str(folder / EXE), args=[role], cwd=folder, env=env)
            async with asyncio.timeout(40), stdio_client(server, errlog=err) as pipes:
                async with ClientSession(*pipes) as client:
                    await client.initialize()
                    counts[role] = await checker.inspect_session(client, role, root, home, expected[role])
    verify(folder, files, installed=installed)
    require(counts == {"api": 7, "runtime": 40, "background": 7})
    return dict(counts=counts, catalog_sha256=digest, schemas_matched=sum(counts.values()),
                unbound_writes_rejected=True, offline_reads_rejected=True, client_verified=False)


def main():
    cli = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "archive", "root", "out"):
        cli.add_argument("--" + key, type=Path, required=True)
    a = cli.parse_args()
    checked_sources(a.package, a.archive)
    wb.local(a.out.parent)
    require(a.out.name and a.out.name not in (".", "..") and ":" not in a.out.name
            and not a.out.name.endswith((" ", ".")) and not a.out.is_reserved())
    for base in (a.package, a.root, Path.home() / ".workbuddy"):
        require(not a.out.is_relative_to(base))
    files = render(a.package, a.root)
    a.out.mkdir(mode=0o700)
    sha = build(a.out / VERSION, files)
    proof = asyncio.run(smoke(a.out / VERSION / NAME, files, a.root))
    report = dict(name=NAME, engine_sha256=ENGINE, plugin_sha256={VERSION: sha}, installed=False, **proof)
    wb.write(a.out / "bundles.json", wb.encode(report))
    wb.write(a.out / "direct-background.json", wb.encode(direct_background(a.package, a.root)))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
