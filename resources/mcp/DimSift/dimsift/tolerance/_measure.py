"""Guarded interval checks and explicitly conditional process estimates."""

from math import sqrt

from ._values import array, band, fields, flag, number, require


def measurement(data):
    """Compare readings plus and minus one supplied expanded uncertainty with closed limits."""
    fields(data, "limits readings expanded_uncertainty")
    lo, hi = band(data["limits"])
    u = number(data["expanded_uncertainty"], minimum=0)
    readings = array(data["readings"], 1, 1024)
    counts = dict(inside=0, outside=0, undecided=0)
    rows = []
    for i, raw in enumerate(readings, 1):
        value = number(raw)
        a, b = value - u, value + u
        if lo <= a and b <= hi:
            state = "inside"
        elif b < lo or a > hi:
            state = "outside"
        else:
            state = "undecided"
        counts[state] += 1
        rows.append(dict(index=i, interval=[a, b], classification=state))
    guarded = [lo + u, hi - u] if lo + u <= hi - u else None
    return dict(guarded_limits=guarded, counts=counts, readings=rows)


def capability(data):
    """Estimate overall Pp and Ppk, with conditional Cp and Cpk from a supplied within sigma."""
    fields(data, "limits samples", "stable independent normal within_sigma")
    lo, hi = band(data["limits"])
    require(lo < hi, "specification must have positive width")
    samples = list(map(number, array(data["samples"], 2, 10000)))
    assumptions = {k: flag(data.get(k, False)) for k in ("stable", "independent", "normal")}
    n = len(samples)
    mean = sum(samples) / n
    sigma = sqrt(sum((x - mean) ** 2 for x in samples) / (n - 1))
    width = hi - lo
    distance = min(hi - mean, mean - lo)
    review = [k + "_unconfirmed" for k, confirmed in assumptions.items() if not confirmed]
    result = dict(
        n=n, mean=mean, sample_sd=sigma, review=review, pp=None, ppk=None, cp=None, cpk=None
    )
    if sigma:
        result.update(pp=width / (6 * sigma), ppk=distance / (3 * sigma))
    else:
        review.append("zero_observed_spread")
    if "within_sigma" in data:
        within = number(data["within_sigma"])
        require(within > 0, "within_sigma must be positive")
        if not review:
            result.update(cp=width / (6 * within), cpk=distance / (3 * within))
    else:
        review.append("within_sigma_missing")
    return result
