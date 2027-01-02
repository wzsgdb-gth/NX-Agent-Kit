# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Read only the custodian's evidence. No CAD parser, execution or network."""
import hashlib
import math
import os
import re
import stat

import blind776 as b


def inventory(folder, cases):
    """Require an exact set of reserved files, including failures. Never remove extras."""
    expected = set()
    for record in cases.values():
        for row in record["attempts"]:
            task = row["task_id"]
            expected.add("receipt-" + task + ".json")
            if row["state"] == "completed":
                expected.update(("model-" + task + ".prt", "reopen-" + task + ".json",
                                 "inspection-" + task + ".json"))
    with os.scandir(folder) as entries:
        for index, entry in enumerate(entries, 1):
            b._check(index <= 1024, "evidence_directory_limit")
            if entry.name.casefold().startswith(("receipt-", "model-", "reopen-", "inspection-")):
                b._check(entry.name in expected, "unregistered_evidence")
                expected.remove(entry.name)
    b._check(not expected, "missing_evidence")


def _receipt(receipt, case, record, row):
    b._check(type(receipt) is dict and receipt.get("task_id") == row["task_id"], "receipt_mismatch")
    state = receipt.get("state")
    # Preserve the native bytes. Neither of these terminal observations permits a replay.
    if state in ("unknown", "interrupted"):
        b._check(row["state"] == "uncertain" and row.get("reason") == "unknown_state"
                 and receipt.get("retry_allowed", False) is False, "unsafe_state_mapping")
    else:
        b._check(state == row["state"], "receipt_mismatch")
    expected = dict(case=case, drawing_sha256=record["drawing_sha256"],
                    build=row["build"], engine=row["engine"])
    for key, value in expected.items():
        b._check(key not in receipt or receipt[key] == value, "receipt_mismatch")
    if row["state"] != "completed":
        return
    b._check(receipt.get("artifact_sha256") == row["artifact_sha256"]
             and receipt.get("artifact_integrity") == "matched"
             and receipt.get("reopened", True) is True, "receipt_mismatch")
    for field in ("volume_mm3", "reopened_mm3"):
        if field in receipt:
            value = b._number(receipt[field])
            b._check(value > 0 and math.isclose(value, row["volume_mm3"], rel_tol=1e-9,
                                                 abs_tol=1e-6), "receipt_volume_mismatch")


def _artifact(path, expected):
    # A valid digest proves byte identity only. The witness must inspect in NX.
    info = path.lstat()
    b._check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
             and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
             and 0 < info.st_size <= 512 * 1024 * 1024, "unsafe_artifact")
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        b._check(os.path.samestat(info, os.fstat(stream.fileno())), "changed_artifact")
        remaining = info.st_size
        while remaining:
            block = stream.read(min(remaining, 1024 * 1024))
            b._check(block, "short_artifact")
            sha.update(block)
            remaining -= len(block)
        b._check(not stream.read(1) and os.path.samestat(info, path.lstat())
                 and info.st_mtime_ns == os.fstat(stream.fileno()).st_mtime_ns,
                 "changed_artifact")
    b._check(sha.hexdigest() == expected, "artifact_mismatch")


def _files(folder, case, record, row):
    # The public ledger has already passed blind776._ledger, including task format.
    task = row["task_id"]
    b._check(type(task) is str and re.fullmatch("[0-9a-f]{32}", task), "invalid_task")
    receipt, _ = b._read(folder, "receipt-" + task, row["receipt_sha256"])
    _receipt(receipt, case, record, row)
    if row["state"] != "completed":
        return
    digest = row["artifact_sha256"]
    _artifact(folder / ("model-" + task + ".prt"), digest)
    identity = dict(case=case, drawing_sha256=record["drawing_sha256"],
                    task_id=task, build=row["build"], artifact_sha256=digest)
    reopening, _ = b._read(folder, "reopen-" + task, row["reopen_sha256"])
    b._check(reopening == dict(identity, reopened=True, volume_mm3=row["volume_mm3"])
             and reopening["reopened"] is True
             and b._number(reopening["volume_mm3"]) > 0, "reopen_mismatch")
    inspection, _ = b._read(folder, "inspection-" + task, row["inspection_sha256"])
    b._check(inspection == dict(identity, reopen_sha256=row["reopen_sha256"],
                                dimensions=row["dimensions"], checks=row["checks"])
             and all(type(flag) is bool for flag in inspection["checks"].values())
             and all(type(v) in (int, float) for v in inspection["dimensions"].values()),
             "inspection_mismatch")


def verify(folder, seal, reference, cases, audit):
    """Match every witnessed event against the locked ledger before opening answers."""
    log, _ = b._read(folder, "audit", b._pin(audit))
    b._keys(log, ("protocol", "seal", "reference", "events"))
    events = log["events"]
    total = sum(len(record["attempts"]) for record in cases.values())
    b._check(log["protocol"] == "nxak.observation776/1" and log["seal"] == seal
             and log["reference"] == reference, "wrong_audit")
    b._check(type(events) is list and len(events) == total, "missing_attempt")
    inventory(folder, cases)
    offsets = dict.fromkeys(cases, 0)
    for seq, event in enumerate(events, 1):
        b._check(type(event) is dict and type(event.get("case")) is str
                 and event["case"] in cases, "unknown_case")
        case = event["case"]
        record, index = cases[case], offsets[case]
        b._check(index < len(record["attempts"]), "extra_attempt")
        row = record["attempts"][index]
        expected = dict(sequence=seq, case=case, attempt=index+1,
                        drawing_sha256=record["drawing_sha256"])
        # Independent observations pin the document bytes, not the submitted measurements.
        for name in ("mode", "task_id", "engine", "build", "state", "elapsed_ms",
                     "reason", "receipt_sha256", "artifact_sha256", "reopen_sha256",
                     "inspection_sha256"):
            if name in row:
                expected[name] = row[name]
        b._check(event == expected and all(type(event[k]) is type(v)
                                          for k, v in expected.items()), "observation_mismatch")
        _files(folder, case, record, row)
        offsets[case] += 1
    b._check(all(offsets[k] == len(c["attempts"]) for k, c in cases.items()), "missing_attempt")
    return total
