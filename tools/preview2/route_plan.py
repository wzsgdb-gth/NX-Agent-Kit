"""Resolve explicit user intent offline. A route grants no permission to execute."""
if __package__:
    from . import batch_plan, plan_receipt, prepare
else:
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import batch_plan
    import plan_receipt
    import prepare


def resolve(raw: bytes, intent: str) -> dict:
    """Validate the complete input for exactly one engine, preserving order."""
    try:
        if type(intent) is not str or intent not in ("preview", "create"):
            raise ValueError()
        engine = "foreground" if intent == "preview" else "background"
        protocol = plan_receipt.parse(raw)["protocol"]
        if protocol == "nxak.plan/1":
            requests = [raw]
        elif protocol == "nxak.batch/1" and intent == "create":
            requests = batch_plan.decode(raw)
        else:
            raise ValueError()

        ids, params = [], []
        for item in requests:
            result = prepare.prepare(item, engine)
            if result["status"] != "prepared" or result["engine"] != engine:
                raise ValueError()
            ids.append(result["request_id"])
            params.append(result["plan"]["params"])
        return {"intent": intent, "engine": engine, "request_ids": ids, "params_mm": params}
    except Exception:
        raise ValueError("invalid_route") from None
