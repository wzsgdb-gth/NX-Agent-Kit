"""Read-only verification of a finished background flange or stepped shaft. Never dispatch NX."""
import hashlib
import json
from pathlib import Path

if __package__:
    from . import build, plan, plan_receipt
    from .measure_background import _local, _regular, _snapshot
else:
    import build
    import plan
    import plan_receipt
    from measure_background import _local, _regular, _snapshot


def _small(path):
    if _regular(path).st_size > 16384:
        raise ValueError("oversized record")
    with path.open("rb") as stream:
        data = stream.read(16385)
    if len(data) > 16384:
        raise ValueError("oversized record")
    return data


def _validate(record, expected_fields, normalized):
    if type(record) is not dict or set(record) != set(expected_fields) | {"measured"}:
        raise ValueError("invalid receipt")
    for name, value in expected_fields.items():
        if type(record[name]) is not type(value) or record[name] != value:
            raise ValueError("unexpected receipt field")
    if normalized["operation"] not in ("flange", "shaft"):
        raise ValueError("unsupported operation")
    measured = record["measured"]
    if type(measured) is not dict or set(measured) != {
        "units", "solid_count", "bounds", "volume_mm3", "face_count", "cylinders"
    }:
        raise ValueError("invalid measurement")
    # build() already compared the original volume against the reopened volume.
    # Only the reopened value is retained in receipt.json. Recheck its agreement
    # with the independently derived expected geometry, never invent a saved value.
    if not build.matches(measured, normalized["expected"], normalized["params"],
                         measured["volume_mm3"]):
        raise ValueError("measurement mismatch")


def verify_item(folder: Path, raw: bytes, reply: dict) -> None:
    """Check the exact submitted bytes, returned and on-disk receipts and PRT digest."""
    try:
        _local(folder)
        submitted = plan.evaluate(raw)
        request = folder / "request.json"
        receipt = folder / "receipt.json"
        if submitted["status"] != "validated" or _small(request) != raw:
            raise ValueError("request mismatch")
        receipt_bytes = _small(receipt)
        disk = plan_receipt.parse(receipt_bytes)
        fields = dict(protocol="nxak.build/1", engine="background",
                      request_id=submitted["request_id"], status="verified",
                      retry_allowed=False, changes=["job_directory", "model.prt"],
                      error=None, recovery="none",
                      request_sha256=hashlib.sha256(raw).hexdigest(),
                      model_sha256=_snapshot(folder / "model.prt")[-1])
        for record in (reply, disk):
            _validate(record, fields, submitted["plan"])
        if (json.dumps(reply, sort_keys=True, allow_nan=False)
                != json.dumps(disk, sort_keys=True, allow_nan=False)):
            raise ValueError("receipt mismatch")
        if _small(request) != raw or _small(receipt) != receipt_bytes:
            raise ValueError("job changed during verification")
    except (OSError, TypeError, ValueError, OverflowError, RuntimeError, AttributeError, KeyError):
        raise ValueError("unverified_batch_item") from None
