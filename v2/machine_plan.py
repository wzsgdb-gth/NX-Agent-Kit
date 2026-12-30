"""Static local NX inventory and per-installation modelling next steps."""
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools/preview2")]
import compat_inventory


PROTOCOL = "nxak.machine-plan/1"
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _preview(row):
    # An incomplete preview toolchain must not hide a usable runner inventory.
    try:
        import preview_build

        key = preview_build.identity(row.copy())
        if type(key) is not str or not _DIGEST.fullmatch(key):
            raise ValueError()
    except Exception:
        return dict(status="inputs_unavailable", build_key=None, next_action=None)
    return dict(status="inputs_identified", build_key=key,
                next_action="preview_ready.py prepare --store <store> --build-key <build_key>")


def describe(rows):
    """Describe both channels independently. No licence, grant or live session probes."""
    if type(rows) is not list:
        raise ValueError("invalid_inventory")
    installations = []
    seen = set()
    for row in rows:
        if type(row) is not dict:
            raise ValueError("invalid_inventory")
        root, version = row.get("root"), row.get("version")
        fingerprint, runner = row.get("fingerprint"), row.get("runner_present")
        if (type(root) is not str or not root.strip() or not root.isprintable()
                or not Path(root).is_absolute() or Path(root) in seen
                or type(version) is not str or not version.strip() or not version.isprintable()
                or type(fingerprint) is not str or not _DIGEST.fullmatch(fingerprint)
                or type(runner) is not bool):
            raise ValueError("invalid_inventory")
        seen.add(Path(root))
        item = dict(root=root, version=version, fingerprint=fingerprint, runner_present=runner)
        preview = _preview(item)
        background = dict(status="runner_present" if runner else "runner_missing",
                          next_action="model.py plan <plan> --intent create" if runner else None)
        installations.append(dict(item, background=background, preview=preview))
    unique = len(installations) == 1
    return dict(protocol=PROTOCOL, static_only=True, license_checked=False, nx_started=False,
                execution_authorized=False, selection="unique" if unique else
                ("ambiguous" if installations else "missing"),
                selected_root=installations[0]["root"] if unique else None,
                installations=installations)


def inspect_machine(roots, *, approval=None, output=None):
    if (approval is None) != (output is None):
        raise ValueError("incomplete_evidence_request")
    if approval is not None and (
        type(approval) is not str or not _DIGEST.fullmatch(approval)
        or not isinstance(output, Path) or not output.is_absolute()
    ):
        raise ValueError("invalid_evidence_request")
    first = describe(compat_inventory.scan(roots))
    if approval is not None:
        if first["selection"] != "unique":
            raise ValueError("choose_one_installation")
        import background_ready

        item = first["installations"][0]
        row = {key: item[key] for key in ("root", "version", "fingerprint", "runner_present")}
        evidence = background_ready.review(row, output, approval)
        if type(evidence) is not dict:
            raise ValueError("invalid_history")
    if describe(compat_inventory.scan(roots)) != first:
        raise ValueError("inventory_changed")
    if approval is not None:
        first["installations"][0]["background"]["evidence"] = evidence
    return first


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", action="append", type=Path, default=[],
                     help="Absolute local NX directory. Repeat to compare, omit for discovery.")
    cli.add_argument("--approval", help="Historical background approval ID, paired with --output.")
    cli.add_argument("--output", type=Path, help="Absolute directory of the existing background job.")
    args = cli.parse_args()
    try:
        report = inspect_machine(args.root, approval=args.approval, output=args.output)
        text = json.dumps(report, allow_nan=False, indent=2)
    except (ValueError, TypeError, RuntimeError, OSError, ImportError, KeyError, OverflowError):
        print(json.dumps(dict(protocol=PROTOCOL, status="rejected", error="check_or_rescan_inventory",
                              static_only=True, execution_authorized=False)))
        return 2
    print(text)
    if args.approval is not None:
        evidence = report["installations"][0]["background"]["evidence"]
        if evidence.get("status") != "historical_verified":
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
