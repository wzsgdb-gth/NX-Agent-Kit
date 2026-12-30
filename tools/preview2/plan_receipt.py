"""Offline plan/1 input and receipts. Validation never authorizes execution."""
import json
import math
import re


def valid_id(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", value) is not None


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        key.encode("utf-8")  # Escaped lone surrogates are not Unicode scalar values.
        result[key] = value
    return result


def _check(value, depth=0):
    if isinstance(value, (dict, list)):
        if depth >= 16:
            raise ValueError("too_deep")
        for child in value.values() if isinstance(value, dict) else value:
            _check(child, depth + 1)
    elif isinstance(value, float) and not math.isfinite(value):
        # Handles both non-standard NaN/Infinity and valid syntax such as 1e999.
        raise ValueError("nonfinite")
    elif isinstance(value, str):
        value.encode("utf-8")


def parse(raw: bytes) -> dict:
    """Decode one strict UTF-8 JSON object, at most 16 KiB and 16 levels deep."""
    if type(raw) is not bytes or not 0 < len(raw) <= 16384:
        raise ValueError("invalid_json")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(data, dict):
            raise ValueError("object_required")
        _check(data)
        return data
    except (ValueError, RecursionError, OverflowError):
        raise ValueError("invalid_json") from None


def receipt(request_id, status, *, plan=None, error=None):
    """Only normalized plans and fixed error codes may cross this boundary."""
    if status == "validated":
        if type(plan) is not dict or error is not None:
            raise ValueError("invalid_receipt")
    elif status == "rejected":
        if plan is not None or error not in ("invalid_json", "invalid_request", "invalid_params"):
            raise ValueError("invalid_receipt")
    else:
        raise ValueError("invalid_receipt")
    return {
        "protocol": "nxak.plan/1",
        "request_id": request_id if valid_id(request_id) else None,
        "status": status,
        "plan": plan,
        "error": error,
        "changes": [],
        "measured": None,
        "retry_allowed": False,
        "recovery": "none" if status == "validated" else "correct_request",
        "authorized": False,
    }
