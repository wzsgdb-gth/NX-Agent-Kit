"""Build a separate, source-only plugin host with an explicit allowlist."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FILES = ("registry_admin.py", "snapshot_store.py", "skill_store.py", "skill_format.py", "skill_admin.py", "skill_host.py",
         "test_skill_store.py", "test_skill_format.py", "test_skill_host.py", "test_skill_live.py",
         "sample-flange/skill.json", "sample-flange/SKILL.md", "SKILLS.md")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination")
    parser.add_argument("--mcp", action="store_true")
    args = parser.parse_args()
    component = "nxak.skills/04"
    if args.mcp:
        component = "nxak.mcp/05"
        FILES = ("registry_admin.py", "snapshot_store.py", "mcp_store.py", "mcp_format.py",
                 "mcp_admin.py", "mcp_host.py", "mcp_worker.py", "test_mcp_worker.py",
                 "mcp_job.py", "test_mcp_job.py", "mcp_sandbox.py", "test_mcp_sandbox.py", "grant_policy.py", "test_grant_policy.py",
                 "test_mcp_format.py", "test_mcp_store.py", "test_mcp_live.py", "MCP.md",
                 "sample-volume/plugin.json", "sample-volume/server.py")
    sources = {name: ROOT / name for name in ("LICENSE", "LICENSE-GPL-3.0", "LICENSE-PERSONAL.md", "LICENSE-SCOPE.json", "THIRD_PARTY_NOTICES.md")}
    sources.update({name: HERE / name for name in FILES})
    if args.mcp:
        sources["requirements.txt"] = ROOT / "v2/requirements.txt"
    records = []
    with zipfile.ZipFile(args.destination, "x", zipfile.ZIP_DEFLATED) as archive:
        for name, source in sources.items():
            if not source.is_file() or source.resolve() != source or source.stat().st_nlink != 1:
                raise ValueError("expected local project file")
            data = source.read_bytes()
            archive.writestr(name, data)
            records.append({"name": name, "source": source.relative_to(ROOT).as_posix(),
                            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        archive.writestr("manifest.json", json.dumps({"component": component,
                         "license_file": "LICENSE-PERSONAL.md", "scope": "LICENSE-SCOPE.json", "notices": "THIRD_PARTY_NOTICES.md",
                         "files": records}, indent=2))
