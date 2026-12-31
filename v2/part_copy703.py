"""Local CLI only. Inspect/edit a trusted standalone PRT via disposable copies."""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import nx_process
import part_journal703 as journal


def phase(root, work, lab, mode, sha, changes, expected):
    folder = lab / mode
    folder.mkdir()
    env = nx_process.environment(root, folder)
    env.update(NXAK_COPY_LAB=str(lab), NXAK_COPY_PHASE=mode, NXAK_COPY_DIGEST=sha,
               NXAK_COPY_SPEC=json.dumps([changes, expected], allow_nan=False))
    with (work / (mode + ".log")).open("xb") as log:
        code = subprocess.run([str(nx_process.runner(root)), str(HERE / "part_journal703.py")],
                              cwd=folder, env=env, stdin=subprocess.DEVNULL,
                              stdout=log, stderr=subprocess.STDOUT, timeout=600).returncode
        error = folder / "error.txt"
        if error.exists():
            with journal.local(error).open("rb") as stream:
                log.write(stream.read(32768))
            raise RuntimeError("NX rejected the copy; see " + mode + ".log")
    if code:
        raise RuntimeError("NX process failed; see " + mode + ".log")
    with journal.local(folder / "receipt.json").open("rb") as stream:
        raw = stream.read(131073)
    if len(raw) > 131072:
        raise ValueError("oversized receipt")
    record = json.loads(raw)
    if (set(record) != {"editable_mm", "bounds_mm", "fixed_sha256", "volume_mm3"}
            or type(record["editable_mm"]) is not dict or not 0 < record["volume_mm3"] <= 1e17
            or len(record["bounds_mm"]) != 6 or not all(map(math.isfinite, record["bounds_mm"]))
            or not re.fullmatch("[0-9a-f]{64}", record["fixed_sha256"])):
        raise ValueError("invalid receipt")
    if mode != "inspect":
        journal.check(record, changes, expected)
    return record


def process(root, source, work, changes=None, sha=None, expected=None):
    if changes is not None:
        journal.validate(changes, expected)
        if type(sha) is not str or not re.fullmatch("[0-9a-f]{64}", sha):
            raise ValueError("source SHA-256 from inspection required")
    elif sha is not None or expected is not None:
        raise ValueError("unexpected edit arguments")
    if (source.suffix.lower() != ".prt" or not str(work).isascii()
            or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_. -]*[a-zA-Z0-9_-]|[a-zA-Z0-9_-]", work.name)
            or work.is_relative_to(root)):
        raise ValueError("use a PRT and new separate ASCII work directory")
    journal.local(work.parent, True)
    journal.local(source)
    nx_process.runner(root)
    work.mkdir(mode=0o700)
    journal.local(work, True)
    output = work / "model.prt"
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        lab = journal.local(Path(tmp), True)
        copy = lab / "input.prt"
        with copy.open("xb") as dst:
            original = journal.digest(source, dst)
        if (sha is not None and sha != original) or journal.digest(copy) != original:
            raise ValueError("input digest changed")
        if changes is None:
            report = phase(root, work, lab, "inspect", original, None, None)
            if journal.digest(copy) != original:
                raise ValueError("inspection copy changed")
        else:
            after = phase(root, work, lab, "edit", original, changes, expected)
            changed = journal.digest(copy)
            if changed == original:
                raise ValueError("no saved change")
            report = phase(root, work, lab, "verify", changed, changes, expected)
            if (after["editable_mm"] != report["editable_mm"]
                    or after["fixed_sha256"] != report["fixed_sha256"]
                    or not all(math.isclose(a, b, abs_tol=.002) for a, b in zip(
                        after["bounds_mm"], report["bounds_mm"], strict=True))
                    or journal.digest(copy) != changed):
                raise ValueError("reopened part differs")
        if journal.digest(source) != original:
            raise ValueError("source changed during processing")
        report.update(source_sha256=original, reopened=changes is not None)
        if changes is not None:
            pending = work / "verified.tmp"
            with pending.open("xb") as dst:
                if journal.digest(copy, dst) != changed:
                    raise ValueError("copy changed")
            if journal.digest(pending) != changed:
                raise ValueError("publication failed")
            report.update(artifact_sha256=changed, artifact="model.prt")
    if changes is not None:
        if sys.platform == "win32":
            pending.rename(output)  # Windows MoveFile refuses existing destinations.
        else:
            output.hardlink_to(pending)
            pending.unlink()
    with (work / "result.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream, allow_nan=False)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("inspect", "edit"))
    for key in ("root", "source", "work"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--sha256")
    parser.add_argument("--expected-mm3", type=float)
    parser.add_argument("--set", action="append", dest="edits")
    args = parser.parse_args()
    try:
        changes = None
        if args.mode == "edit":
            changes = {}
            for raw in args.edits or ():
                key, val = raw.split("=", 1)
                if key in changes or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", val):
                    raise ValueError("use unique name=number pairs")
                changes[key] = float(val)
        elif args.edits:
            raise ValueError("inspect takes no edits")
        print(json.dumps(process(args.root, args.source, args.work, changes,
                                 args.sha256, args.expected_mm3), allow_nan=False))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
