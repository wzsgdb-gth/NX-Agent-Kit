# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Local, air-gapped bookkeeping for a witnessed blind run, never a release gate.

Use a fresh fixed-drive folder, containing only de-identified JSON. The independent
custodian retains originals, answers, observations and out-of-band hash anchors.
1. seal DIR reads inventory.json. Pin its printed seal externally BEFORE work.
   Cases have fixed IDs basic01..10, complex01..15, cnc01..10, surface01..10,
   edit01..05 plus three_slot_disk and radial_rib_disk. Each declares the exact
   drawing digest and an independently canonicalized design/family digest.
   Key commitment = SHA-256 of exact, salted answers.json bytes kept elsewhere.
2. lock DIR --seal HASH reads attempts.json. Pin the resulting lock externally
   BEFORE asking for answers. Record all attempts including failures in order.
   An independent observer compares the complete run log, native artifacts,
   reopened measurements and real client receipts, then supplies witness.json
   and its SHA-256 separately. Never derive a trusted pin from the grading folder.
3. score DIR --seal HASH --lock HASH --witness HASH checks those commitments
   before reading answers.json. Key ranges are inclusive, mm or degrees for
   dimensions, mm^3 for volume. Missing dimensions count against accuracy.

Accounting uses the full cohort for first/final rates. Each elapsed_ms
covers a single attempt through inspection. Totals are summed task time,
not parallel wall time. Failure counts count attempts once, but an attempt
can contribute to several reason codes. Round summaries never replace the
fixed denominators. The external witness must verify timing and omissions.

File schema (keys listed on each line, no extra keys). All hashes are
lowercase SHA-256 hex. IDs map to individual objects under "cases".
  inventory: answers_sha256, cases
    case: group (ID prefix or regression), drawing_sha256, family_sha256
  attempts: seal, cases
    case: drawing_sha256, attempts (ordered, 1..3)
    attempt: mode (initial then automatic), task_id (32 lowercase hex),
      engine (NXOpen), build (1872.1500 or 2612.1700), receipt_sha256,
      elapsed_ms, state (failed, uncertain, blocked, completed)
    incomplete: add reason from FAILURES. No retry after uncertain or timeout.
    completed: add artifact_sha256, reopen_sha256, inspection_sha256,
      artifact_integrity (matched), reopened (true), volume_mm3, dimensions
      (d001_mm, d002_deg, ... to numeric readings), checks (name to boolean).
  witness: lock, basis (independent_real_ug_mcp), all_attempts_observed (true),
    custody_sha256, audit_sha256. Preserve supporting files externally.
  answers: salt (fresh random 32 bytes as lowercase hex), cases
    case: volume_mm3 ([min,max]), dimensions (same keys to [min,max]),
      checks (names including solid, editable, three_views and features,
      plus surface_deviation for surface, original_preserved for edit).
Scores require every bound and check, without disregarding negative findings.

Hashes detect inconsistencies, not forged provenance, prior exposure to a
design, duplicate redrawn parts, or a dishonest operator. External custody,
novelty review, timestamping and direct NX inspection remain mandatory. No
model, image, private path, free text, credential or network is needed here.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat


TARGETS = {"basic": (10, 100), "complex": (15, 90), "cnc": (10, 80),
           "surface": (10, 70), "edit": (5, 80)}
REGRESSIONS = ("three_slot_disk", "radial_rib_disk")
CASES = {f"{group}{i:02}": group for group, (count, _) in TARGETS.items()
         for i in range(1, count + 1)}
CASES.update(dict.fromkeys(REGRESSIONS, "regression"))
REQUIRED = {"solid", "editable", "three_views", "features"}
OPTIONAL = {"section", "threads", "continuity", "original_preserved", "design_intent",
            "tolerances", "holes", "rounds", "draft", "surface_deviation"}
FAILURES = {"interpretation", "ambiguous", "unsupported", "planning", "license", "runner",
            "geometry", "reopen", "timeout", "verification", "unknown_state"}
_LIMIT = 2 * 1024 * 1024


def _check(condition, reason="invalid_record"):
    if not condition:
        raise ValueError(reason)


def _keys(obj, names):
    _check(type(obj) is dict and obj.keys() == set(names), "field_mismatch")


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _pin(value):
    _check(type(value) is str and re.fullmatch("[0-9a-f]{64}", value), "digest_required")
    _check(value != _digest(b"") and len(set(value)) > 1, "placeholder_digest")
    return value


def _unique(pairs):
    result = dict(pairs)
    _check(len(pairs) == len(result), "duplicate_key")
    return result


def _folder(path):
    path = Path(path)
    _check(path.is_absolute() and ".." not in path.parts and not str(path).startswith(("//", "\\")))
    if os.name == "nt":
        import ctypes
        _check(re.fullmatch("[A-Za-z]:", path.drive)
               and all(":" not in part and part == part.rstrip(". ") for part in path.parts[1:]))
        drive = ctypes.WinDLL("kernel32", winmode=0x800).GetDriveTypeW
        drive.argtypes = [ctypes.c_wchar_p]
        _check(drive(path.anchor) == 3, "local_drive_required")
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        _check(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0)
               & stat.FILE_ATTRIBUTE_REPARSE_POINT, "unsafe_folder")
    return path


def _read(folder, name, pin=None):
    path = folder / (name + ".json")
    info = path.lstat()
    _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= _LIMIT
           and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
           "unsafe_input")
    with path.open("rb") as stream:
        _check(os.path.samestat(info, os.fstat(stream.fileno())))
        data = stream.read(_LIMIT+1)
    _check(len(data) == info.st_size)
    digest = _digest(data)
    if pin is not None:
        _check(digest == _pin(pin), "digest_mismatch")
    return json.loads(data.decode("utf8"), object_pairs_hook=_unique), digest


def _freeze(folder, name, obj, pin):
    data = json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("ascii")
    digest = _digest(data)
    if pin is None:
        with (folder / (name + ".json")).open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    else:
        _check(_pin(pin) == digest, "anchor_mismatch")
        _read(folder, name, digest)
    return digest


def _manifest(folder, pin):
    spec, digest = _read(folder, "inventory")
    _keys(spec, ("answers_sha256", "cases"))
    _pin(spec["answers_sha256"])
    _keys(spec["cases"], CASES)
    unique = set()
    for case, group in CASES.items():
        item = spec["cases"][case]
        _keys(item, ("group", "drawing_sha256", "family_sha256"))
        _check(item["group"] == group, "wrong_group")
        for field in ("drawing_sha256", "family_sha256"):
            sha = _pin(item[field])
            _check(sha not in unique, "duplicate_sample")
            unique.add(sha)
    sealed = dict(protocol="nxak.blind776/1", inventory_sha256=digest, targets=TARGETS,
                  regressions=REGRESSIONS, attempts_max=3, score="all_checks_and_all_ranges")
    return spec, _freeze(folder, "sealed", sealed, pin)


def _number(value):
    _check(type(value) in (int, float) and abs(value) <= 1e17,
           "bad_measurement")
    return value


def _dimension(name):
    _check(re.fullmatch(r"d[0-9]{3}_(mm|deg)", name), "invalid_dimension")


def _attempt(row, index, seen):
    base = {"mode", "task_id", "engine", "build", "receipt_sha256", "elapsed_ms", "state"}
    complete = row.get("state") == "completed" if type(row) is dict else False
    proof = {"artifact_sha256", "reopen_sha256", "inspection_sha256", "volume_mm3",
             "dimensions", "checks", "artifact_integrity", "reopened"}
    _keys(row, base | (proof if complete else {"reason"}))
    _check(row["engine"] == "NXOpen" and row["build"] in ("1872.1500", "2612.1700"),
           "unverified_engine")
    _check(row["mode"] == ("initial" if index == 0 else "automatic"), "invalid_retry")
    _check(type(row["elapsed_ms"]) is int and 0 < row["elapsed_ms"] <= 86400000)
    task = row["task_id"]
    _check(type(task) is str and re.fullmatch("[0-9a-f]{32}", task)
           and len(set(task)) > 1 and task not in seen)
    seen.add(task)
    for key in ["receipt_sha256"] + (["artifact_sha256", "reopen_sha256", "inspection_sha256"]
                                     if complete else []):
        sha = _pin(row[key])
        _check(sha not in seen, "reused_evidence")
        seen.add(sha)
    if not complete:
        _check(row["state"] in ("failed", "uncertain", "blocked") and type(row["reason"]) is str
               and row["reason"] in FAILURES)
        _check((row["state"] == "uncertain") == (row["reason"] == "unknown_state"))
        return
    _check(row["reopened"] is True and row["artifact_integrity"] == "matched"
           and _number(row["volume_mm3"]) > 0, "unverified_artifact")
    dims, checks = row["dimensions"], row["checks"]
    _check(type(dims) is dict and 1 <= len(dims) <= 512)
    for key, value in dims.items():
        _dimension(key)
        _number(value)
    _check(type(checks) is dict and REQUIRED <= checks.keys() <= REQUIRED | OPTIONAL
           and all(type(flag) is bool for flag in checks.values()), "inspection_required")


def _ledger(folder, spec, seal, pin):
    doc, digest = _read(folder, "attempts")
    _keys(doc, ("seal", "cases"))
    _check(doc["seal"] == seal)
    _keys(doc["cases"], CASES)
    seen = set()
    for case, record in doc["cases"].items():
        _keys(record, ("drawing_sha256", "attempts"))
        _check(record["drawing_sha256"] == spec["cases"][case]["drawing_sha256"])
        rows = record["attempts"]
        _check(type(rows) is list and 1 <= len(rows) <= 3, "missing_or_excess_attempt")
        for i, row in enumerate(rows):
            _attempt(row, i, seen)
            if i:
                prev = rows[i-1]
                _check(prev["state"] in ("failed", "completed")
                       and prev.get("reason") != "timeout", "unsafe_retry")
                _check(row["build"] == rows[0]["build"], "build_changed")
    return doc["cases"], _freeze(folder, "locked", dict(seal=seal, attempts_sha256=digest), pin)


def _range(bounds):
    _check(type(bounds) is list and len(bounds) == 2 and _number(bounds[0]) <= _number(bounds[1]))
    return bounds


def _grade(group, key, record):
    _keys(key, ("volume_mm3", "dimensions", "checks"))
    low, high = _range(key["volume_mm3"])
    _check(low > 0)
    dims, checks = key["dimensions"], key["checks"]
    _check(type(dims) is dict and 1 <= len(dims) <= 512)
    for name, limits in dims.items():
        _dimension(name)
        _range(limits)
    _check(type(checks) is list and all(type(item) is str for item in checks)
           and len(checks) == len(set(checks)) and REQUIRED <= set(checks) <= REQUIRED | OPTIONAL)
    if group == "edit":
        _check("original_preserved" in checks)
    if group == "surface":
        _check("surface_deviation" in checks)
    results = []
    cumulative_ms = 0
    for row in record["attempts"]:
        _check(not results or not results[-1]["passed"], "attempt_after_pass")
        measured = row.get("dimensions", {})
        _check(measured.keys() <= dims.keys(), "unknown_dimension")
        hits = sum(n in measured and a <= measured[n] <= b for n, (a, b) in dims.items())
        if row["state"] != "completed":
            failed = [row["reason"]]
        else:
            failed = sorted(set(checks) - row["checks"].keys() |
                            {n for n, passed in row["checks"].items() if not passed})
            if hits != len(dims):
                failed.append("dimensions")
            if not low <= row["volume_mm3"] <= high:
                failed.append("volume")
        cumulative_ms += row["elapsed_ms"]
        results.append(dict(passed=not failed, reasons=failed, elapsed_ms=row["elapsed_ms"],
                            attempt=len(results)+1, mode="automatic" if results else "initial",
                            state=row["state"], cumulative_ms=cumulative_ms,
                            dimensions_hit=hits, dimensions_total=len(dims)))
    return results


def _attempt_totals(attempts):
    failed = [a for a in attempts if not a["passed"]]
    return dict(attempts=len(attempts), failures=len(failed),
                elapsed_ms=sum(a["elapsed_ms"] for a in attempts),
                failed_ms=sum(a["elapsed_ms"] for a in failed),
                failure_states=dict(Counter(a["state"] for a in failed)),
                reasons=dict(Counter(reason for a in failed for reason in a["reasons"])))


def _summary(cases, target=None):
    rows = list(cases.values())
    first = sum(row[0]["passed"] for row in rows)
    final = sum(row[-1]["passed"] for row in rows)
    dims = sum(row[0]["dimensions_total"] for row in rows)
    attempts = [a for r in rows for a in r]
    automatic = [a for r in rows for a in r[1:]]
    return dict(total=len(rows), first=first, final=final, recovered=final-first,
                retried_cases=sum(len(r)>1 for r in rows),
                first_failures=len(rows)-first, final_failures=len(rows)-final,
                all_attempts=_attempt_totals(attempts),
                automatic_attempts=_attempt_totals(automatic),
                final_attempts=_attempt_totals([r[-1] for r in rows]),
                by_round=[_attempt_totals([r[i] for r in rows if len(r)>i])
                          for i in range(max(map(len, rows)))],
                first_rate=first/len(rows), final_rate=final/len(rows),
                first_dimension_rate=sum(r[0]["dimensions_hit"] for r in rows)/dims,
                final_dimension_rate=sum(r[-1]["dimensions_hit"] for r in rows)/dims,
                first_ms=sum(r[0]["elapsed_ms"] for r in rows),
                elapsed_ms=sum(a["elapsed_ms"] for a in attempts),
                target_percent=target, threshold_met=final*100 >= target*len(rows) if target else None)


def run(action, directory, *, seal=None, lock=None, witness=None):
    """Require independent pins for every readback. Never infer them from the test folder."""
    folder = _folder(directory)
    _check(action in ("seal", "lock", "score"))
    if action != "score":
        _check(not os.path.lexists(folder / "answers.json"), "answer_custody_required")
    if action == "seal":
        _check(not any(os.path.lexists(folder / (n+".json")) for n in ("attempts", "locked", "witness")))
        return {"seal": _manifest(folder, None)[1]}
    spec, anchor = _manifest(folder, _pin(seal))
    if action == "lock":
        return {"lock": _ledger(folder, spec, anchor, None)[1]}
    cases, locked = _ledger(folder, spec, anchor, _pin(lock))
    proof, _ = _read(folder, "witness", _pin(witness))
    _keys(proof, ("lock", "basis", "all_attempts_observed", "custody_sha256", "audit_sha256"))
    _check(proof["lock"] == locked and proof["basis"] == "independent_real_ug_mcp"
           and proof["all_attempts_observed"] is True, "witness_required")
    _check(_pin(proof["custody_sha256"]) != _pin(proof["audit_sha256"]))
    key, _ = _read(folder, "answers", spec["answers_sha256"])
    _keys(key, ("salt", "cases"))
    _pin(key["salt"])
    _keys(key["cases"], CASES)
    return _report(cases, key, anchor, locked, witness)


def _report(cases, key, anchor, locked, witness):
    graded = {case: _grade(group, key["cases"][case], cases[case]) for case, group in CASES.items()}
    blind = {k: v for k, v in graded.items() if k not in REGRESSIONS}
    groups = {group: _summary({k:v for k,v in blind.items() if CASES[k] == group}, target)
              for group, (_, target) in TARGETS.items()}
    return dict(scope="offline_witnessed_accounting", release_authorized=False,
                provenance_verified_by_tool=False, seal=anchor, lock=locked, witness=witness,
                groups=groups, blind=_summary(blind), cases=blind,
                all_blind_thresholds_met=all(g["threshold_met"] for g in groups.values()),
                regressions_passed=all(graded[k][-1]["passed"] for k in REGRESSIONS),
                regressions={k: graded[k] for k in REGRESSIONS})


def main():
    class LocalParser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(2, "invalid arguments\n")

    if os.name != "nt":
        print('{"status":"windows_local_drive_required"}')
        return 2
    parser = LocalParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("seal", "lock", "score"))
    parser.add_argument("directory")
    for key in ("seal", "lock", "witness"):
        parser.add_argument("--"+key)
    args = parser.parse_args()
    try:
        result = run(**vars(args))
    except (ValueError, TypeError, OSError, RecursionError, OverflowError):
        print('{"status":"rejected"}')
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
