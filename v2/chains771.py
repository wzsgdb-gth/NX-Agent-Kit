"""Offline nominal dimension-chain closure checks in millimetres (Python 3.7)."""
import operations771


def _has_ref(value):
    # Resolver has already checked all leaves, operators, depth and total cost.
    if type(value) is list:
        return _has_ref(value[1]) or _has_ref(value[2])
    return type(value) is str


def check_chains(chains, dims):
    """Check every declared equality under its explicit absolute tolerance."""
    if type(chains) is not list or len(chains) > 64:
        raise ValueError("expected a list of up to 64 dimension chains")
    if not chains:
        return 0
    resolve = operations771._resolver(dims)
    seen = set()
    for index, row in enumerate(chains, 1):
        label = "dimension chain %d" % index
        if type(row) is not dict or set(row) != {"name", "left", "right", "tolerance_mm"}:
            raise ValueError(label + ": expected name, left, right, tolerance_mm")
        name = row["name"]
        if (type(name) is not str or not 1 <= len(name) <= 64 or not name.isprintable()
                or not name.strip() or name.strip().casefold() in seen):
            raise ValueError(label + ": invalid or duplicate name")
        seen.add(name.strip().casefold())
        label += " (" + name + ")"
        tolerance = row["tolerance_mm"]
        if type(tolerance) not in (int, float) or not 0 <= tolerance <= 10000:
            raise ValueError(label + ": expected tolerance_mm in [0,10000]")
        try:
            left = resolve(row["left"])
            right = resolve(row["right"])
        except ValueError as exc:
            raise ValueError(label + ": " + str(exc)) from exc
        if not (_has_ref(row["left"]) or _has_ref(row["right"])):
            raise ValueError(label + ": link a drawing dimension using $name")
        delta = abs(left - right)
        # Same absolute round-off allowance as the drawing envelope check.
        if delta > tolerance + 1e-11:
            raise ValueError(
                "%s: left=%.15g mm, right=%.15g mm, delta=%.15g mm exceeds tolerance=%.15g mm"
                % (label, left, right, delta, tolerance)
            )
    return len(chains)
