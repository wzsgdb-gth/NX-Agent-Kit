"""Offline all-or-nothing validation of an ordered NXAK background batch."""
import json

if __package__:
    from . import plan_receipt, prepare
else:
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import plan_receipt
    import prepare


def decode(raw: bytes) -> list[bytes]:
    """Return canonical original requests only after the entire batch passes."""
    try:
        batch = plan_receipt.parse(raw)
        if set(batch) != {"protocol", "items"} or batch["protocol"] != "nxak.batch/1":
            raise ValueError()
        items = batch["items"]
        if not isinstance(items, list) or not 1 <= len(items) <= 12:
            raise ValueError()

        requests = []
        seen = set()
        for item in items:
            encoded = json.dumps(item, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=True, allow_nan=False).encode("ascii")
            result = prepare.prepare(encoded, "background")
            if result["status"] != "prepared" or item["request_id"] in seen:
                raise ValueError()
            seen.add(item["request_id"])
            requests.append(encoded)
        return requests
    except Exception:
        # Keep parser, validation and adapter failures at a single public boundary.
        raise ValueError("invalid_batch") from None
