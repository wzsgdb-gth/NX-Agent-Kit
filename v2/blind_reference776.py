# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline supplement to blind776. Run as the independent custodian only.

After blind776 seal, before attempts, run "seal DIR PRIVATE --seal HASH".
PRIVATE must be separate and inaccessible to the modeler. It contains
references.json (salt, seal, cases). Salt is an independent random 32-byte
hex value. Each case binds the exact inventory drawing_sha256 and family_sha256,
plus image_sha256 (original drawing), step_sha256, frame_sha256 (registration,
axes and datum system), volume_method_sha256, uncertainty_sha256 (including a
signed empty finding if none), unresolved (0), dimensions and checks (maps
from every grading key to a digest of its signed definition, tolerances,
operator and pass criteria). Edit cases additionally bind original_sha256.
For multipart inputs, drawing_sha256 is the inventory digest of the original
input manifest. Verify its components manually. Keep actual files offline. See BLIND776.md for the private evidence layout.

Externally pin the returned reference hash AND the blind776 seal before
disclosing inputs. Do not transfer private files to the modeler. Before
locking the public ledger, independently pin the witness's PRIVATE/audit.json
and retain every task receipt, model, reopening and inspection. After
blind776 lock, the witness prepares PRIVATE/reference_witness.json with
seal, reference, lock, custody_sha256 (actual custody log), audit_sha256
(same as witness.json), and references_verified=true. Set the public
witness.json custody_sha256 to the SHA-256 of these exact private witness
bytes. Pin the public witness digest externally. After taking custody of DIR,
use "score DIR PRIVATE --seal ... --reference ... --lock ... --witness ... --audit ...".
The answers file is read only after all commitments and observations validate.
This checks evidence bytes and record consistency, not geometry, authorship,
independent chronology, ACLs or actual NX use.
"""
import argparse
import json
import os

if __name__ == "__main__":
    # Support isolated -I -S invocation without consulting the current directory.
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import blind776 as b
import blind_evidence776 as evidence


def _references(folder, spec, seal, reference):
    doc, digest = b._read(folder, "references")
    b._keys(doc, ("salt", "seal", "cases"))
    b._check(doc["seal"] == seal, "reference_seal_mismatch")
    b._pin(doc["salt"])
    b._keys(doc["cases"], b.CASES)
    seen = set()
    for case, group in b.CASES.items():
        item = doc["cases"][case]
        fields = {"drawing_sha256", "family_sha256", "image_sha256", "step_sha256",
                  "frame_sha256", "volume_method_sha256", "uncertainty_sha256"}
        if group == "edit":
            fields.add("original_sha256")
        b._keys(item, fields | {"unresolved", "dimensions", "checks"})
        for key in fields:
            b._pin(item[key])
        for key in ("drawing_sha256", "family_sha256"):
            b._check(item[key] == spec["cases"][case][key], "inventory_mismatch")
        for key in ("image_sha256", "step_sha256", "original_sha256"):
            if key in fields:
                b._check(item[key] not in seen, "duplicate_reference")
                seen.add(item[key])
        b._check(type(item["unresolved"]) is int and item["unresolved"] == 0,
                 "unresolved_reference")
        dims, checks = item["dimensions"], item["checks"]
        b._check(type(dims) is dict and 1 <= len(dims) <= 512)
        for name in dims:
            b._dimension(name)
        b._check(type(checks) is dict and b.REQUIRED <= checks.keys() <= b.REQUIRED | b.OPTIONAL)
        if group == "surface":
            b._check("surface_deviation" in checks)
        if group == "edit":
            b._check("original_preserved" in checks)
        for value in (*dims.values(), *checks.values()):
            b._pin(value)
    record = dict(protocol="nxak.reference776/1", seal=seal, references_sha256=digest)
    return doc, b._freeze(folder, "reference_sealed", record, reference)


def _witness(folder, private, seal, reference, lock, pin, audit):
    obs, _ = b._read(folder, "witness", b._pin(pin))
    b._keys(obs, ("lock", "basis", "all_attempts_observed", "custody_sha256", "audit_sha256"))
    b._check(obs["lock"] == lock and obs["basis"] == "independent_real_ug_mcp"
             and obs["all_attempts_observed"] is True, "witness_required")
    receipt, _ = b._read(private, "reference_witness", b._pin(obs["custody_sha256"]))
    b._keys(receipt, ("seal", "reference", "lock", "custody_sha256", "audit_sha256",
                      "references_verified"))
    b._check(receipt["references_verified"] is True and receipt["seal"] == seal
             and receipt["reference"] == reference and receipt["lock"] == lock
             and receipt["audit_sha256"] == obs["audit_sha256"] == b._pin(audit), "witness_mismatch")
    b._check(len({b._pin(receipt["custody_sha256"]), b._pin(receipt["audit_sha256"]),
                  obs["custody_sha256"], reference, seal, lock, pin}) == 7, "reused_evidence")


def run(action, directory, private, *, seal, reference=None, lock=None, witness=None, audit=None):
    """Never trust a pin inferred from a local record. No answer reads at seal time."""
    folder, custody = b._folder(directory), b._folder(private)
    b._check(not os.path.samefile(folder, custody)
             and folder not in custody.parents and custody not in folder.parents,
             "separate_custody_required")
    b._check(action in ("seal", "score"))
    spec, anchor = b._manifest(folder, b._pin(seal))
    if action == "seal":
        b._check(reference is None and lock is None and witness is None and audit is None)
        for root, names in ((folder, ("attempts", "locked", "answers", "witness")),
                            (custody, ("reference_witness", "audit"))):
            b._check(not any(os.path.lexists(root / (n + ".json")) for n in names),
                     "pretest_commitment_required")
        evidence.inventory(custody, {})
        return {"reference": _references(custody, spec, anchor, None)[1]}
    refs, ref = _references(custody, spec, anchor, b._pin(reference))
    cases, locked = b._ledger(folder, spec, anchor, b._pin(lock))
    _witness(folder, custody, anchor, ref, locked, witness, audit)
    # Compare across *all* inputs, including both historical regression cases.
    inputs = {item[field] for item in refs["cases"].values()
              for field in ("original_sha256", "step_sha256", "image_sha256", "drawing_sha256")
              if field in item}
    for record in cases.values():
        for row in record["attempts"]:
            b._check(row.get("artifact_sha256") not in inputs, "reused_input_artifact")
    count = evidence.verify(custody, anchor, ref, cases, audit)
    key, _ = b._read(folder, "answers", spec["answers_sha256"])
    b._keys(key, ("salt", "cases"))
    b._check(b._pin(key["salt"]) != refs["salt"], "independent_salt_required")
    b._keys(key["cases"], b.CASES)
    result = b._report(cases, key, anchor, locked, witness)
    for case, item in refs["cases"].items():
        answer = key["cases"][case]
        b._check(answer["dimensions"].keys() == item["dimensions"].keys()
                 and set(answer["checks"]) == item["checks"].keys(), "rubric_mismatch")
    return dict(result, reference=ref, audit=audit, attempts_cross_checked=count)


def main():
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(2, "invalid arguments\n")

    parser = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("seal", "score"))
    parser.add_argument("directory")
    parser.add_argument("private")
    for key in ("seal", "reference", "lock", "witness", "audit"):
        parser.add_argument("--" + key, required=key == "seal")
    try:
        b._check(os.name == "nt")
        result = run(**vars(parser.parse_args()))
    except (ValueError, TypeError, OSError, RecursionError, OverflowError):
        print('{"status":"rejected"}')
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
