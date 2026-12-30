"""Recheck saved create receipts against the caller's exact source. No NX calls."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.preview2 import batch, batch_audit, build, plan, plan_receipt, route_plan
from tools.preview2.measure_background import _snapshot


def _directory(folder):
    if (not isinstance(folder, Path) or not folder.is_absolute()
            or str(folder).startswith(("//", "\\")) or ".." in folder.parts
            or ":" in str(folder)[len(folder.drive):]):
        raise ValueError()
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) not in (2, 3, 5, 6):
            raise ValueError()
    for path in (*reversed(folder.parents), folder):
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError()


def _same(actual, expected):
    if json.dumps(actual, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
        raise ValueError()


def verify(folder: Path, raw: bytes) -> dict:
    """Require verified records, matching PRT bytes and corroborated saved/reopen volumes.

    This checks consistency with trusted local receipts. It cannot remeasure a PRT
    or authenticate the process that originally produced these files.
    """
    try:
        route = route_plan.resolve(raw, "create")
        grouped = plan_receipt.parse(raw)["protocol"] == "nxak.batch/1"
        digest = hashlib.sha256(raw).hexdigest()
        _directory(folder)
        records = {}
        models = {}

        def record(file):
            data = batch_audit._small(file)
            records[file] = data
            return plan_receipt.parse(data)

        if grouped:
            requests, start = batch.summary(raw)
            manifest = folder / "batch.json"
            record(manifest)
            if records[manifest] != raw:
                raise ValueError()
            # batch.run persists this initial placeholder before the first job.
            start.update(status="uncertain", error="staging_failed")
            _same(record(folder / "start.json"), start)
            summary = record(folder / "batch-receipt.json")
            if summary["batch_sha256"] != digest:
                raise ValueError()
            for row in start["items"]:
                _directory(folder / row["folder"])
            _same(summary, batch.audit(folder))
        else:
            requests = [raw]
            if any(os.path.lexists(folder / name) for name in ("batch.json", "batch-receipt.json")):
                raise ValueError()

        items = []
        for index, source in enumerate(requests):
            label = f"{index+1:02d}"
            job = folder / label if grouped else folder
            reply = record(job / "receipt.json")
            request = job / "request.json"
            record(request)
            if records[request] != source or reply["request_id"] != route["request_ids"][index]:
                raise ValueError()
            if grouped:
                row = summary["items"][index]
                _same(record(folder / (label + "-started.json")), {"request_id": reply["request_id"]})
                _same(record(folder / (label + "-verified.json")), row)
                if reply["model_sha256"] != row["model_sha256"]:
                    raise ValueError()
            batch_audit.verify_item(job, source, reply)
            original = record(job / "saved.json")
            normalized = plan.evaluate(source)["plan"]
            if (len(records[job / "saved.json"]) > 2048 or set(original) != {"digest", "volume_mm3"}
                    or original["digest"] != reply["request_sha256"]
                    or not build.matches(reply["measured"], normalized["expected"], normalized["params"],
                                         original["volume_mm3"])):
                raise ValueError()
            models[job / "model.prt"] = reply["model_sha256"]
            items.append(dict(request_id=reply["request_id"], model_sha256=reply["model_sha256"],
                              volume_mm3=reply["measured"]["volume_mm3"]))

        # A later job must not invalidate a previously checked one.
        for path, expected in models.items():
            if _snapshot(path)[-1] != expected:
                raise ValueError()
        for path, data in records.items():
            if batch_audit._small(path) != data:
                raise ValueError()
        return dict(status="verified", engine="background", batch=grouped, source_sha256=digest,
                    count=len(items), items=items, retry_allowed=False, nx_started=False)
    except (ValueError, TypeError, OSError, RuntimeError, OverflowError, KeyError, IndexError, AttributeError):
        raise ValueError("unverified_dispatch_receipt") from None
