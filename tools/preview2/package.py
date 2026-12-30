"""Build the minimal Preview 03 source bundle without local state or NX files."""
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parents[2]
files = ["LICENSE", "THIRD_PARTY_NOTICES.md", "tools/preview1_1/Discover-NX.ps1",
         "v2/core_recovery.py", "v2/engineering.py", "v2/recovery.py", "v2/doctor.py", "v2/channel.py",
         "v2/resident/session.py", "v2/resident/Bridge.cs", "v2/resident/NxPlugin.cs"]
with zipfile.ZipFile(sys.argv[1], "x", zipfile.ZIP_DEFLATED) as bundle:
    for name in files:
        bundle.write(root / name, name)
    for name in ["measure.py", "measure_background.py", "measure_journal.py",
                 "test_measure.py", "test_measure_background.py", "experience.py", "test_experience.py", "repair.py", "remedies.py", "test_remedies.py", "test_repair.py",
                 "test_records.py", "local_profile.py", "test_local_profile.py", "diagnose.py", "test_diagnose.py", "bridge_probe.py", "test_probe.py", "README.md"]:
        bundle.write(Path(__file__).with_name(name), name)
