"""Rehearse one actual source profile and one generated fixture. Never switch a user client."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rehearse_workbuddy as wb


def exercise(package, root, alternate, config):
    python = Path(sys.executable)
    wb.require(python == package / "v2/.venv/Scripts/python.exe")
    wb.require(root.resolve(strict=True) != alternate.resolve(strict=True))
    before = wb.read(config)

    def check(path, installation):
        report = wb.rehearse(path, package, python, installation, integrated=True, verify_stdio=True)
        for key in ("stdio_verified", "source_unchanged", "rollback_byte_exact", "unrelated_preserved",
                    "selected_id_verified", "unbound_writes_rejected", "offline_reads_rejected", "scratch_removed"):
            wb.require(report[key] is True)
        wb.require(report["schemas_matched"] == 47 and not report["client_changed"] and not report["nx_started"])
        return report["schemas_matched"]

    try:
        actual = check(config, root)
        try:
            wb.candidate(wb.decode(before[1]), package, python, alternate, integrated=True)
        except ValueError:
            pass
        else:
            raise ValueError("unexpected cross-installation substitution")
        with TemporaryDirectory(prefix="nxak-migration-") as temp:
            fixture = Path(temp).resolve()
            servers = {"unrelated": {"disabled": True}}
            for name, args in (("nx_runtime", [str(fixture / "agent.py"), "serve"]),
                               ("nx_api", [str(fixture / "src/api_service.py")])):
                servers[name] = dict(command=str(python), args=["-B", *args],
                                     env={"UGII_BASE_DIR": str(alternate)})
            path = fixture / "mcp.json"
            path.write_bytes(json.dumps(dict(mcpServers=servers)).encode("utf8"))
            simulated = check(path, alternate)
    finally:
        wb.require(wb.read(config) == before)
    return dict(existing_copy=actual, alternate_synthetic=simulated, mismatched_root_rejected=True,
                rollback_byte_exact=True, client_changed=False, cutover_allowed=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--package", required=True, type=Path)
    cli.add_argument("--root", required=True, type=Path)
    cli.add_argument("--alternate", required=True, type=Path)
    cli.add_argument("--config", type=Path, default=Path.home() / ".workbuddy/mcp.json")
    try:
        print(json.dumps(exercise(**vars(cli.parse_args())), sort_keys=True))
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, OverflowError):
        cli.exit(2, "Migration rehearsal failed. Check the source binding and optional WorkBuddy dependencies.\n")
