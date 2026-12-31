"""Read local create evidence without dispatch, replay or a whole-job verdict."""
import hashlib
from pathlib import Path
import re

if __package__:
    from . import dispatch_receipt as receipts
else:
    import dispatch_receipt as receipts


def _require(ok):
    if not ok:
        raise ValueError()


def _exists(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _inspect(raw, output):
    route = receipts.route_plan.resolve(raw, "create")
    batch = receipts.plan_receipt.parse(raw)["protocol"] == "nxak.batch/1"
    folder = Path(output)
    _require(folder.is_absolute() and folder.name and ":" not in folder.name
             and not folder.name.endswith((" ", ".")) and folder.name != "..")
    receipts._directory(folder.parent)
    rows = [dict(request_id=key, status="no_record", retry_allowed=False)
            for key in route["request_ids"]]
    result = dict(status="partial_evidence", engine="background", batch=batch,
                  source_sha256=hashlib.sha256(raw).hexdigest(), items=rows,
                  retry_allowed=False, nx_started=False)
    if not _exists(folder):
        return result
    receipts._directory(folder)
    records = {}
    verified = []
    entries = {p.name for p in folder.iterdir()}

    def read(path):
        data = receipts.batch_audit._small(path)
        records[path] = data
        return data

    def check(path, expected):
        receipts._same(receipts.plan_receipt.parse(read(path)), expected)

    def inspect_item(job, source, row, marker=None):
        # An empty job directory can be the result of an interrupted write.
        row["status"] = "possibly_executed"
        if not _exists(job):
            return
        receipts._directory(job)
        request = job / "request.json"
        if not _exists(request):
            _require(not any(job.iterdir()))
            return
        _require(read(request) == source)
        if not _exists(job / "receipt.json"):
            return
        try:
            report = receipts.verify(job, source)
        except ValueError:
            return
        item, = report["items"]
        _require(report["status"] == "verified" and report["batch"] is False
                 and item["request_id"] == row["request_id"])
        if marker is not None:
            if not _exists(marker[0]):
                return
            check(marker[0], dict(marker[1], status="verified", model_sha256=item["model_sha256"]))
        row.update(item, status="verified")
        verified.append((job, source, report))

    if not batch:
        _require(not entries.intersection({"batch.json", "start.json", "batch-receipt.json"}))
        inspect_item(folder, raw, rows[0])
    elif entries:
        requests, start = receipts.batch.summary(raw)
        _require(read(folder / "batch.json") == raw)
        if entries != {"batch.json"}:
            start.update(status="uncertain", error="staging_failed")
            check(folder / "start.json", start)
            allowed = {"batch.json", "start.json", "batch-receipt.json", "STOP"}
            gap = False
            for source, expected, row in zip(requests, start["items"], rows, strict=True):
                label = expected["folder"]
                started, finished = label + "-started.json", label + "-verified.json"
                allowed.update((label, started, finished))
                if started not in entries:
                    _require(label not in entries and finished not in entries)
                    gap = True
                    continue
                _require(not gap)
                check(folder / started, {"request_id": row["request_id"]})
                if finished in entries:
                    _require(label in entries)
                    marker = receipts.plan_receipt.parse(read(folder / finished))
                    digest = marker["model_sha256"]
                    _require(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest))
                    receipts._same(marker, dict(expected, status="verified", model_sha256=digest))
                else:
                    gap = True
                inspect_item(folder / label, source, row, (folder / finished, expected))
            _require(entries <= allowed)
            # An aggregate receipt cannot establish individual completion. It
            # can contradict a missing start, so reject contradictory evidence.
            if "batch-receipt.json" in entries:
                summary = receipts.plan_receipt.parse(read(folder / "batch-receipt.json"))
                _require(summary["batch_sha256"] == result["source_sha256"])
                for item, expected, row in zip(summary["items"], start["items"], rows, strict=True):
                    _require(item["request_id"] == expected["request_id"]
                             and item["folder"] == expected["folder"])
                    if row["status"] == "no_record":
                        _require(item["status"] == "not_started")

    # A later check must not silently invalidate an earlier positive result.
    for job, source, report in verified:
        receipts._same(receipts.verify(job, source), report)
    for path, data in records.items():
        _require(receipts.batch_audit._small(path) == data)
    _require(entries == {p.name for p in folder.iterdir()})
    return result


def describe(raw, output):
    """No record means evidence is absent, never that execution is safe to repeat."""
    try:
        return _inspect(raw, output)
    except (OSError, TypeError, ValueError, KeyError, IndexError, RuntimeError, OverflowError, AttributeError):
        raise ValueError("invalid_background_progress") from None
