"""Build a separate, source-only skill host with an explicit allowlist."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FILES = ("skill_store.py", "skill_format.py", "skill_admin.py", "skill_host.py",
         "test_skill_store.py", "test_skill_format.py", "test_skill_host.py", "test_skill_live.py",
         "sample-flange/skill.json", "sample-flange/SKILL.md", "SKILLS.md")

if __name__ == "__main__":
    sources = {name: ROOT / name for name in ("LICENSE", "THIRD_PARTY_NOTICES.md")}
    sources.update({name: HERE / name for name in FILES})
    records = []
    with zipfile.ZipFile(sys.argv[1], "x", zipfile.ZIP_DEFLATED) as archive:
        for name, source in sources.items():
            if not source.is_file() or source.resolve() != source or source.stat().st_nlink != 1:
                raise ValueError("expected local project file")
            data = source.read_bytes()
            archive.writestr(name, data)
            records.append({"name": name, "source": source.relative_to(ROOT).as_posix(),
                            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        archive.writestr("manifest.json", json.dumps({"component": "nxak.skills/04",
                         "license_file": "LICENSE", "notices": "THIRD_PARTY_NOTICES.md",
                         "files": records}, indent=2))
