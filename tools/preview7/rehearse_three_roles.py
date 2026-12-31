"""Rehearse a V1 user-profile migration on a private clone. No command is applied."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workbuddy_cutover as cut
import workbuddy_native_plugin as native
from workbuddy_project import local, executable, require

BG = "nxak2-background"
ROLES = {"nx_api": "api", "nx_runtime": "runtime", BG: "background"}


def candidate(raw, package, root):
    parsed = cut.wb.decode(raw)
    names = [key.casefold().replace("-", "_") for key in parsed["mcpServers"]]
    require(len(names) == len(set(names)) and BG.replace("-", "_") not in names)
    python = local(executable(local(package)), True)
    require(cut.read(package / "v2/.venv/.nxak-managed-v2")[1] == b"NXAK2")
    result = cut.wb.candidate(parsed, package, python, local(root), integrated=True)
    servers = result["mcpServers"]
    require(servers["nx_runtime"]["args"][5:] == native.full.FLAGS)
    servers[BG] = native.direct_background(package, root)["mcpServers"]["nxak762_bg"]
    require(all(servers[k]["command"] == str(python) for k in ROLES))
    require(all(value == servers[key] for key, value in parsed["mcpServers"].items() if key not in ROLES))
    return result


async def probe(servers, root):
    """Probe only the fixed verified scripts. Never inherit legacy options or invoke a tool."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    import workbuddy_full_smoke as smoke
    from verify_workbuddy import check_menu

    sys.path.insert(1, str(HERE.parents[1] / "v2"))
    menus, _ = smoke.menus()
    distinct = set()
    counts = {}
    for name, role in ROLES.items():
        item = servers[name]
        with TemporaryDirectory() as temp, open(os.devnull, "w") as err:
            home = Path(temp).resolve()
            env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA",
                                 "LOCALAPPDATA", "UGII_USER_PROFILE_DIR"), str(home))
            env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
            env.update(item["env"])
            params = StdioServerParameters(command=sys.executable, args=item["args"], env=env, cwd=root)
            async with asyncio.timeout(40), stdio_client(params, errlog=err) as pipes:
                async with ClientSession(*pipes) as client:
                    await client.initialize()
                    tools = await check_menu(client, menus[role])
                    distinct.update(tools)
                    counts[role] = len(tools)
    require(counts == {"api": 7, "runtime": 40, "background": 7} and len(distinct) == 51)
    return dict(schemas_matched=sum(counts.values()), counts=counts, distinct_names=len(distinct))


def rehearse(source, package, root, archive=None):
    before = cut.read(source)
    try:
        original = before[1]
        proposed = cut.encode(candidate(original, package, root))
        require(cut.wb.decode(proposed) == candidate(original, package, root))
        checks = {}
        with TemporaryDirectory(prefix="nxak-three-") as temp:
            folder = Path(temp).resolve() / "transaction"
            require(not folder.is_relative_to(source.parent))
            folder.mkdir(mode=0o700)
            for key, data in ((cut.BACKUP, original), (cut.ACTIVE, original), (cut.NEXT, proposed)):
                cut.write_new(folder / key, data)
            manifest = cut.encode(dict(schema=1, folder=str(folder), original=cut.digest(original),
                                       proposed=cut.digest(proposed)))
            cut.write_new(folder / cut.MANIFEST, manifest)
            pin = cut.digest(manifest)
            require(cut.transition(folder, pin, "switch")["changed"])
            active = cut.read(folder / cut.ACTIVE)
            observed = cut.wb.decode(active[1])
            require(observed == candidate(original, package, root))
            if archive is not None:
                require(Path(sys.executable) == executable(package))
                native.checked_sources(package, archive)
                checks = asyncio.run(probe(observed["mcpServers"], root))
            cut.replace(folder, active, active[1] + b" ")
            try:
                cut.transition(folder, pin, "rollback")
            except ValueError:
                pass
            else:
                raise ValueError("rollback did not reject drift")
            drift = cut.read(folder / cut.ACTIVE)
            require(drift[1] == proposed + b" ")
            cut.replace(folder, drift, proposed)
            require(cut.transition(folder, pin, "rollback")["changed"])
            require(not cut.transition(folder, pin, "rollback")["changed"])
            require(cut.read(folder / cut.ACTIVE)[1] == original)
        return dict(roles=ROLES, stdio_verified=archive is not None, private_clone=True,
                    conflict_preserved=True, rollback_byte_exact=True, rollback_idempotent=True,
                    client_changed=False, cutover_allowed=False, nx_started=False, **checks)
    finally:
        require(cut.read(source) == before)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--package", type=Path, required=True)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--archive", type=Path, help="opt into pinned package stdio schema checks")
    try:
        print(json.dumps(rehearse(**vars(cli.parse_args())), sort_keys=True))
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, ExceptionGroup, ImportError):
        cli.exit(2, "Three-role rehearsal failed. No changes applied.\n")
