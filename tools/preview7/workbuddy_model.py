"""One-shot WorkBuddy 07.61 acceptance, scoped to a private NX 1872 box cycle."""
import argparse
import asyncio
import hashlib
import os
from pathlib import Path
import secrets
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import assess_cutover as evidence
import workbuddy_project as project
from workbuddy_project import encode, local, require, write

SERVICE = "nxak761_model"
TOOL = "nxak761_block_once"
BUILD = "1872.1500.0.0"
MANIFEST = "12bfc1884b97880d4a7bd963a47a30757d0eeb4756dfcbc60a7016561bd1c6c6"
ROOT = Path("D:/Program Files/Siemens/NX1872")
LAB = Path("D:/NXAK-Core-Lab-01")
PACKAGE = LAB / "accept0760/用户安装 V2"
OUT = LAB / "accept0761/model"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_install():
    require(sys.platform == "win32" and Path(sys.executable) == project.executable(PACKAGE))
    manifest = evidence.read(PACKAGE / "SHA256SUMS")
    require(digest(manifest) == MANIFEST)
    for line in manifest.decode("utf8").splitlines():
        sha, rel = line.split("  ", 1)
        if rel.startswith("v2/") and rel.endswith(".py"):
            require(digest(evidence.read(PACKAGE / rel, 4 * 1024**2)) == sha)
    sys.path.insert(0, str(PACKAGE / "v2"))
    import dc_mcp
    for exe in ("ugraf.exe", "run_journal.exe"):
        require(dc_mcp._build(local(ROOT / "NXBIN" / exe, True)) == BUILD)


def config(run):
    return encode({"mcpServers": {SERVICE: {
        "command": str(project.executable(PACKAGE)), "type": "stdio", "env": {},
        "args": ["-I", "-B", str(HERE), "host", "--run", run]}}})


def active(out, run):
    require(not os.path.lexists(out / "retired"))
    require(project.read(out / "mcp.json") == config(run))


def check(out, result):
    evidence.check_fields(result, operations=evidence.STEPS, empty_after_close=True,
                          file_session=True, step_solid_records=1, verified_session_receipts=9,
                          mcp_status_pairs=9, foreground_tickets_used=0)
    for field in ("before_save", "after_reopen"):
        evidence.geometry(result[field])
    for kind in ("prt", "step"):
        data = evidence.read(out / ("cycle." + kind), 4 * 1024**2)
        require(digest(data) == result[kind + "_sha256"] and len(data) == result[kind + "_bytes"])


def cycle(out):
    import verify_file_cycle

    def retain(capture, v2, root, step, sha):
        require(root == ROOT and v2 == PACKAGE / "v2" and step.name == "cycle.step")
        for ext in (".step", ".prt"):
            data = evidence.read(step.with_suffix(ext), 4 * 1024**2)
            if ext == ".step":
                require(digest(data) == sha)
            write(out / ("cycle" + ext), data)

    result = verify_file_cycle.run(PACKAGE, ROOT, session=True, integrated=True, step_check=retain)
    # This callback retains artifacts. Only the PRT is reopened.
    del result["step_reopen"]
    return result


def execute(out, run):
    require(project.workbuddy_parent())
    active(out, run)
    validate_install()
    # Exclusive create is the only admission point. Failure consumes this run too.
    write(out / "claimed", run.encode("ascii"))
    try:
        active(out, run)
        result = cycle(out)
        check(out, result)
        active(out, run)
        receipt = dict(run=run, tool=TOOL, build=BUILD, workbuddy_observed=True, result=result)
        write(out / "receipt.json", encode(receipt))
        return dict(ok=True, build=BUILD, workbuddy_observed=True, reopened=True,
                    volume_mm3=result["after_reopen"]["volume_mm3"], operations=9,
                    foreground_tickets_used=0, prt_sha256=result["prt_sha256"])
    except Exception as err:
        write(out / "failed", type(err).__name__.encode("ascii"))
        raise


def status(out):
    run = project.read(out / "run").decode("ascii")
    require(project.read(out / "mcp.json") == config(run))
    claimed = os.path.lexists(out / "claimed")
    failed = os.path.lexists(out / "failed")
    verified = os.path.lexists(out / "receipt.json")
    if claimed:
        require(project.read(out / "claimed") == run.encode("ascii"))
    if verified:
        require(claimed and not failed)
        receipt = evidence.decode(project.read(out / "receipt.json"))
        evidence.check_fields(receipt, run=run, tool=TOOL, build=BUILD, workbuddy_observed=True)
        check(out, receipt["result"])
    return dict(claimed=claimed, failed=failed, verified=verified,
                retired=os.path.lexists(out / "retired"), cutover_allowed=False)


def host(run):
    from mcp.server.fastmcp import FastMCP
    active(OUT, run)
    app = FastMCP(SERVICE)

    @app.tool(name=TOOL)
    async def block() -> dict[str, object]:
        """Once only. Start isolated NX 1872, create a 20x12x5 mm box, save, reopen, measure and export STEP. Never retry."""
        try:
            return await asyncio.to_thread(execute, OUT, run)
        except Exception:
            raise ValueError("Check local model acceptance status. Do not retry.") from None

    app.run(transport="stdio")


def main():
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("action", choices=["prepare", "host", "status", "retire"])
    cli.add_argument("--run")
    args = cli.parse_args()
    if args.action == "host":
        require(args.run)
        return host(args.run)
    if args.action == "prepare":
        validate_install()
        local(LAB)
        OUT.parent.mkdir(exist_ok=True)
        local(OUT.parent)
        OUT.mkdir(mode=0o700)
        run = secrets.token_hex(16)
        write(OUT / "run", run.encode("ascii"))
        write(OUT / "mcp.json", config(run))
    if args.action == "retire":
        write(OUT / "retired", b"retired")
    print(encode(status(OUT)).decode("ascii"))


if __name__ == "__main__":
    main()
