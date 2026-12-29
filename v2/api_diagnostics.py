"""Compare selected XML member IDs without inferring NX Python signatures."""

from xml.parsers.expat import ExpatError

from catalog import MAX_DOC, xml_members
from engineering import installation_id


def scan(root, paths):
    by_leaf = {p.split(".")[-1]: set() for p in paths}
    recognized = False

    def wanted(key):
        nonlocal recognized
        if not key.startswith(("P:NXOpen.", "M:NXOpen.")):
            return False
        recognized = True
        return key.partition("(")[0].split(".")[-1] in by_leaf

    status = "no_xml"
    try:
        folder = root / "NXBIN/Managed"
        for file in sorted(folder.rglob("NXOpen*.xml")):
            if not file.is_file() or root not in file.resolve().parents:
                continue
            with file.open("rb") as stream:
                raw = stream.read(MAX_DOC + 1)
            if len(raw) > MAX_DOC:
                raise ValueError("oversize XML")
            for key in xml_members(raw, wanted):
                leaf = key.partition("(")[0].split(".")[-1]
                by_leaf[leaf].add(key)
                if len(by_leaf[leaf]) > 128:
                    raise ValueError("too many signatures")
            del raw
            status = "scanned" if recognized else "no_member_ids"
    except (ValueError, OSError, ExpatError, RuntimeError):
        status = "incomplete"
    return status, by_leaf


def binding(report, path):
    live = report["live"]
    if isinstance(live, str):
        return live
    if not report.get("session_matches_selection"):
        return "installation_mismatch"
    if live.get("work_part") is not True:
        return "no_work_part"
    value = live["members_present"].get(path)
    return "present" if value is True else "missing" if value is False else "unknown"


def examples(keys):
    return [k[:180] for k in sorted(keys)[:2]]


def diagnose(report, root, role, paths, reference=None):
    status, current = scan(root, paths)
    rows = {}
    result = {
        "role": role,
        "target_xml": status,
        "members": rows,
        "execution_verified": False,
    }
    if reference:
        previous, old = scan(reference, paths)
        result.update(reference_id=installation_id(reference), reference_xml=previous)
    for path in paths:
        leaf = path.split(".")[-1]
        keys = current[leaf]
        state = binding(report, path)
        row = {"python": state, "dotnet_matches": len(keys), "examples": examples(keys)}
        rows[path] = row
        if reference:
            before = old[leaf]
            if status != "scanned" or previous != "scanned":
                row["delta"] = "inconclusive"
            elif not keys and not before:
                row["delta"] = "no_matches"
            elif keys == before:
                row["delta"] = "same_ids"
            else:
                row.update(
                    delta="different_ids",
                    target_only=examples(keys - before),
                    reference_only=examples(before - keys),
                )
        if state == "missing":
            row["next"] = "check_python_binding" if keys else "check_local_api"
        elif state == "unknown":
            row["next"] = "check_probe_and_license"
        elif state == "present":
            row["next"] = "verify_signature_on_test_part"
        else:
            row["next"] = "resolve_session_first"
    return result
