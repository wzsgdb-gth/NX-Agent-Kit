"""Offline review of a pinned preview and optional single-part background evidence."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_background
import dispatch_receipt as receipts
import model
import preview_history
import check_part


FLAGS = dict(protocol="nxak.model-review/1", historical_only=True, retry_allowed=False,
             execution_authorized=False, nx_started=False, remeasured=False)
ERRORS = (ValueError, TypeError, KeyError, OSError, RuntimeError, OverflowError, IndexError, AttributeError)


def _background(folder, raw):
    # Tie the full measurement used for comparison to the same on-disk
    # receipt verified by the background audit, including equal-volume edits.
    receipts._directory(folder)
    read = receipts.batch_audit._small
    path = folder / "receipt.json"
    before = read(path)
    audit = receipts.verify(folder, raw)
    item, = audit["items"]
    record = receipts.plan_receipt.parse(before)
    if (audit["status"] != "verified" or audit["batch"] is not False
            or audit["source_sha256"] != model.digest(raw) or read(path) != before):
        raise ValueError()
    receipts.batch_audit.verify_item(folder, raw, record)
    receipts._same(item, dict(request_id=record["request_id"], model_sha256=record["model_sha256"],
                              volume_mm3=record["measured"]["volume_mm3"]))
    return item, record["measured"]


def review(source, approval, build_key, output=None):
    stage = "check_original_single_plan"
    try:
        receipts._directory(source.parent)
        original = agent_background._source(source)
        raw = original[-1]
        plan = model.offline(raw, "preview")
        operation, = plan["operations"]
        stage = "check_original_preview_record_and_build"
        dispatch = preview_history.read(raw, approval, build_key)
        front = dispatch["receipt"]["measured"]
        result = dict(FLAGS, status="preview_record_verified", operation=operation,
                      source_sha256=model.digest(raw), sequence=dispatch["sequence"],
                      preview_mm3=front["volume_mm3"], expected_mm3=plan["expected_mm3"][0],
                      compared_background=False, next_action="none")
        if output is not None:
            stage = "check_saved_part_and_receipts"
            item, back = _background(output, raw)
            stage = "inspect_geometry_difference"
            match = check_part.compare(raw, back, front=front)
            if match["status"] != "verified" or match["compared_front"] is not True:
                raise ValueError()
            result.update(status="geometry_verified", compared_background=True,
                          model_sha256=item["model_sha256"], reopened_mm3=back["volume_mm3"],
                          absolute_difference_mm3=abs(front["volume_mm3"] - back["volume_mm3"]),
                          cylinder_count=len(front["cylinders"]))
            stage = "check_changed_evidence_do_not_replay"
            receipts._same(_background(output, raw), (item, back))
        stage = "check_changed_evidence_do_not_replay"
        receipts._same(preview_history.read(raw, approval, build_key), dispatch)
        if agent_background._source(source) != original:
            raise ValueError()
        return result
    except ERRORS:
        return dict(FLAGS, status="unverified", next_action=stage)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("source", type=Path)
    cli.add_argument("--preview-approval", required=True)
    cli.add_argument("--preview-key", required=True)
    cli.add_argument("--output", type=Path, help="existing single-part background job to compare")
    args = cli.parse_args()
    report = review(args.source.absolute(), args.preview_approval, args.preview_key,
                    args.output.absolute() if args.output is not None else None)
    print(json.dumps(report, allow_nan=False))
    return 2 if report["status"] == "unverified" else 0


if __name__ == "__main__":
    sys.exit(main())
