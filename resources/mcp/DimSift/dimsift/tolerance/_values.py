"""Validate a small JSON vocabulary and keep dimensional comparisons exact."""

from decimal import Decimal
from fractions import Fraction


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fields(obj, required, optional=""):
    require(isinstance(obj, dict), "expected a JSON object")
    keys = set(required.split())
    require(keys <= obj.keys(), f"missing fields {sorted(keys - obj.keys())}")
    extra = obj.keys() - keys - set(optional.split())
    require(not extra, f"unexpected fields {sorted(extra)}")


def label(value):
    require(
        isinstance(value, str)
        and 0 < len(value) <= 64
        and value.isprintable()
        and value == value.strip(),
        "expected a nonempty label up to 64 characters",
    )
    return value


def array(value, low, high):
    require(
        isinstance(value, list) and low <= len(value) <= high,
        f"expected an array of length {low}..{high}",
    )
    return value


def flag(value):
    require(isinstance(value, bool), "expected true or false")
    return value


def number(value, *, minimum=None):
    require(type(value) in (float, int, Decimal), "expected a JSON number")
    decimal = Decimal(str(value))
    require(
        decimal.is_finite()
        and -12 <= decimal.as_tuple().exponent <= 12
        and decimal.copy_abs() <= 10**9,
        "expected a finite number up to 1e9 in magnitude with up to 12 decimal places",
    )
    q = Fraction(decimal)
    if minimum is not None:
        require(q >= minimum, f"expected a number >= {minimum}")
    return q


def band(value):
    lo, hi = map(number, array(value, 2, 2))
    require(lo <= hi, "lower bound exceeds upper bound")
    return lo, hi


def mapping(value, convert, maximum=64):
    require(
        isinstance(value, dict) and 1 <= len(value) <= maximum,
        f"expected 1..{maximum} named entries",
    )
    return {label(k): convert(v) for k, v in value.items()}


def plain(value):
    """Round only for transport. All comparisons precede JSON serialization."""
    if isinstance(value, Fraction):
        return float(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [plain(v) for v in value]
    return value
