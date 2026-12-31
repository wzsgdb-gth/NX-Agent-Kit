"""Review a locally recorded rollback without opening NX or rediscovering the grant.

The target fingerprint includes ephemeral state. Check its recorded value against
the original claim, not a reconstructed or newly authorized session.
"""
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model
import front_checks
import hole_check
import shaft_spec


def _same(actual, expected):
    if model.encode(actual) != model.encode(expected):
        raise ValueError()


def _hex(value, size=64):
    if type(value) is not str or len(value) != size or not re.fullmatch("[0-9a-f]+", value):
        raise ValueError()


def _measurement(data, plan):
    # The public receipt no longer contains the transient body tag or the P9
    # envelope. Validate only retained measurements, with the live tolerances.
    if type(data) is not dict or set(data) != {"bounds_mm", "cylinders", "volume_mm3"}:
        raise ValueError()
    bounds, volume = data["bounds_mm"], data["volume_mm3"]
    expected = plan["expected"]
    target = expected["volume_mm3"]
    if (not front_checks._bounds(bounds) or not front_checks._finite(volume) or volume <= 0
            or abs(volume - target) > target * .001
            or any(abs(x-y) > .001 for x, y in zip(bounds, expected["bounds_mm"], strict=True))):
        raise ValueError()
    checker = {"shaft": shaft_spec, "flange": hole_check}[plan["operation"]]
    checker.verify(data["cylinders"], plan["params"])


def read(raw: bytes, approval: str, build_key: str) -> dict:
    """Return the historical dispatch only for a matching pinned single preview."""
    try:
        _hex(approval)
        _hex(build_key)
        if type(raw) is not bytes:
            raise ValueError()
        route = model.dispatch.route_plan.resolve(raw, "preview")
        folder = model.location(approval)
        model.dispatch_receipt._directory(folder)
        claim = model.read(folder / "claim.json")
        _hex(claim["target"])
        if model.digest(model.encode(claim)) != approval:
            raise ValueError()
        history = model.status(approval)
        dispatch = history["outcome"]["dispatch"]
        root, pid, seq = dispatch["root"], dispatch["pid"], dispatch["sequence"]
        if (type(root) is not str or str(Path(root)) != root
                or not front_checks._int(pid, 1, 2**31-1) or not front_checks._int(seq, 0, 254)):
            raise ValueError()
        path = Path(root)
        if (not path.is_absolute() or root.startswith(("//", chr(92))) or ".." in path.parts
                or ":" in root[len(path.drive):] or chr(0) in root):
            raise ValueError()
        receipt = dispatch["receipt"]
        _hex(receipt["operation_id"], 32)
        _measurement(receipt["measured"], model.dispatch.plan.evaluate(raw)["plan"])
        expected = dict(protocol="nxak.front/1", request_id=route["request_ids"][0],
                        engine="foreground", status="rolled_back", changes=[], error=None,
                        retry_allowed=False, recovery="none", seq=seq, operation_id=receipt["operation_id"],
                        measured=receipt["measured"])
        target = dict(route, protocol="nxak.dispatch/1", root=root, batch=False, pid=pid, sequence=seq,
                      preview_key=build_key, status="rolled_back", error=None, retry_allowed=False,
                      fingerprint=claim["target"], receipt=expected)
        _same(model.binding(raw, target), claim)
        outcome = model.result("rolled_back", approval=approval, engine="foreground", dispatch=target)
        _same(history, model.result("recorded", approval=approval, historical_only=True, outcome=outcome))
        _same(model.status(approval), history)
        _same(model.read(folder / "claim.json"), claim)
        _same(model.binding(raw, target), claim)
        return dispatch
    except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError, OverflowError, AttributeError):
        raise ValueError("unverified_preview_history") from None
