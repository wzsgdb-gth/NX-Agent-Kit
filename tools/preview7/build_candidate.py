"""Reproducible Windows candidate with fixed engine and a local WorkBuddy generator."""
from hashlib import sha256
from pathlib import Path
import io
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "v2"))
import package_v2 as pack

ENGINE = "1ee4b7da847f386914f1933dd5bb7eca4ab82c76c39c158da5cc9a7e099958ad"
NAME = "NX-Agent-Kit-v2.0.0.zip"
EXTRA = (
    "docs/V2-STANDARD-0773.md", "docs/V2-AUDIT-0773.md",
    "01-安装V2.cmd", "02-检查V2.cmd", "03-社区投稿.cmd", "CONTRIBUTING.md", "CONTRIBUTORS.md",
    "community/catalog.py", "community/catalog.json", "community/README.md", "community/test_catalog.py", "00-使用说明.txt", "README.md", "README.en.md",
    "tools/preview7/workbuddy_full_modeling.md", "docs/tools.json", "docs/V2-WORKBUDDY.md", "docs/LICENSE-AUDIT.md", "docs/V2-BETA3.md", "docs/EXTERNAL-SKILLS.md", "docs/CORE-INDEPENDENCE-0769.md",
    *("tools/preview7/" + module + ".py" for module in (
        "workbuddy_plugin770", "workbuddy_plugin767", "workbuddy_python_plugin", "workbuddy_native_plugin",
        "workbuddy_full_plugin", "workbuddy_release_plugin", "workbuddy_check_plugin",
        "workbuddy_project", "workbuddy_full_smoke", "rehearse_workbuddy", "verify_workbuddy",
        "verify_workbuddy_live", "verify_release_listener", "verify_workbuddy_sketch")),
)


def _target(candidate776):
    if not candidate776:
        return ENGINE, NAME
    # The WorkBuddy generator and the installer must pin the same reviewed
    # engine bytes. No command line, environment or archive supplied hashes.
    import re
    paths = sys.path[:]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from workbuddy_plugin770 import CANDIDATE_ENGINE, CANDIDATE_VERSION
    finally:
        sys.path[:] = paths
    if (CANDIDATE_VERSION != "0.7.76" or not isinstance(CANDIDATE_ENGINE, str)
            or not re.fullmatch("[a-f0-9]{64}", CANDIDATE_ENGINE) or CANDIDATE_ENGINE == ENGINE):
        raise ValueError("candidate engine review required")
    return CANDIDATE_ENGINE, "NX-Agent-Kit-v2-0.7.76-candidate.zip"


def build(out, *, candidate776=False):
    pin, filename = _target(candidate776)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp).resolve() / "engine.zip"
        pack.build(archive)
        engine = archive.read_bytes()
    if sha256(engine).hexdigest() != pin:
        raise ValueError("engine differs from the reviewed source snapshot")
    with zipfile.ZipFile(io.BytesIO(engine)) as z:
        payload = {name: z.read(name) for name in z.namelist()}
    payload["engine.zip"] = engine
    payload["engine.zip.sha256"] = pack.checksum(Path("engine.zip"), engine)
    for name in EXTRA:
        if name in payload:
            raise ValueError("duplicate release file")
        payload[name] = pack.source_bytes(ROOT / name)
    out.mkdir(exist_ok=True, parents=True)
    target = out / filename
    with zipfile.ZipFile(target, "x") as z:
        for name, data in sorted(payload.items()):
            z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(target) as z:
        if z.namelist() != sorted(payload) or any(z.read(k) != v for k, v in payload.items()):
            raise ValueError("release verification failed")
    line = sha256(target.read_bytes()).hexdigest() + "  " + filename
    with (out / "SHA256SUMS.txt").open("x", encoding="ascii", newline="\n") as f:
        print(line, file=f)
    print(len(payload), "files", line)


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("output", type=Path)
    cli.add_argument("--candidate776", action="store_true")
    args = cli.parse_args()
    build(args.output, candidate776=args.candidate776)
