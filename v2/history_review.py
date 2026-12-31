"""Read historical NX background evidence against approved local packages."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import background_binding
import background_ready
import history_binding
import history_sources
import local_check
import model


def refused():
    return dict(protocol="nxak.background-evidence/1", status="unverified", historical_only=True,
                retry_allowed=False, execution_authorized=False, nx_started=False,
                license_checked=False, next_action="check_installation_code_and_records",
                matched_packages=[])


def review(row, output, approval, store, *, full=False):
    """Only substitute the model digest backed by a matching approved package."""
    find = history_sources.full_candidates if full else history_sources.candidates
    matched = []

    def reconstruct(raw, selected, directory):
        expected = background_binding.reconstruct(raw, selected, directory)
        saved = model.read(model.location(approval) / "claim.json")
        if model.digest(model.encode(saved)) != approval:
            raise ValueError("record changed")
        code = saved["code"]
        keys = [key for key, base in find(store) if history_binding.compatible(base, code)]
        if not keys or (matched and keys != matched):
            raise ValueError("no stable package match")
        matched[:] = keys
        expected["code"]["model.py"] = code["model.py"]
        return expected

    result = background_ready._review(row, output, approval, reconstruct)
    if result["status"] == "unverified":
        return refused()
    return dict(result, matched_packages=matched)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--review", required=True)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--store", type=Path, help="core_bundle.py store")
    group.add_argument("--full-store", type=Path, help="core_versions.py store")
    args = cli.parse_args()
    try:
        result = review(local_check.choose(args.root), args.output, args.review,
                        args.store or args.full_store, full=args.full_store is not None)
    except background_ready.ERRORS:
        result = refused()
    print(json.dumps(result, allow_nan=False))
    return {"historical_verified": 0, "incomplete": 3}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
