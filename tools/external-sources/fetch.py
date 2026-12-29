"""Download pinned archives only. No extraction, installation or execution."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
CACHE = HERE.parents[1] / ".local" / "external-sources"


def check_archive(path, root):
    with zipfile.ZipFile(path) as archive:
        if not archive.namelist() or not all(
            name.startswith(root) for name in archive.namelist()
        ):
            raise ValueError("Unexpected archive root")


def download(repo, sha):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+", repo) or not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("Invalid source entry")
    root = repo.split("/")[1] + "-" + sha + "/"
    target = CACHE / (repo.replace("/", "--") + "-" + sha + ".zip")
    if target.exists():
        check_archive(target, root)
        return "cached"
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        part = Path(tmp) / "source.zip"
        url = f"https://codeload.github.com/{repo}/zip/{sha}"
        with urllib.request.urlopen(url, timeout=90) as src, part.open("xb") as out:
            shutil.copyfileobj(src, out)
        check_archive(part, root)
        part.rename(target)
    return "downloaded"


def main():
    sources = dict(json.loads((HERE / "sources.json").read_text(encoding="utf-8")))
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true")
    group.add_argument("--all", action="store_true")
    group.add_argument("--repo", choices=list(sources))
    args = parser.parse_args()
    if args.list:
        for repo, sha in sources.items():
            print(repo, sha)
        return 0
    CACHE.mkdir(parents=True, exist_ok=True)
    failed = []
    for repo in ([args.repo] if args.repo else sources):
        try:
            print(repo, download(repo, sources[repo]), flush=True)
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            print(repo, "failed:", error)
            failed.append(repo)
    print("Cache:", CACHE, "Failed:", failed)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
