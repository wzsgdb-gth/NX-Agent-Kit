"""A single geometry-equivalent retry for a compiled 771 step, no NX imports.

The caller owns rollback, identity checks, retry budget and final measurements.
Only normalized diagnostics leave this module. NX messages can contain paths.
"""

# Match complete geometry diagnostics only. Never retry an unknown NX error
# just because it occurred in the boolean builder or mentions a section.
_BOOLEAN = frozenset((
    "boolean operation failed", "boolean operation has failed",
    "the boolean operation failed", "boolean operation unsuccessful",
    "布尔运算失败", "布尔操作失败", "布尔运算不成功",
))
_SECTION = frozenset((
    "invalid section", "section is invalid", "invalid profile",
    "failed to create section", "unable to create section",
    "截面无效", "无效的截面", "创建截面失败", "无法创建截面",
))


def _stop(reason):
    return dict(reason=reason, strategy="none", candidate=None)


def _span(op, axis):
    """Conservative stock projection on one axis of the approved cutter."""
    if op[3] == axis:
        return op[4:6]
    k = "XYZ".replace(op[3], "").index(axis)
    if op[2] == "cyl":
        return op[6+k] - op[8], op[6+k] + op[8]
    if any(len(p) != 2 for p in op[6]):
        # An arc can bulge beyond its endpoints AND its supplied through point.
        return None
    values = [p[k] for p in op[6]]
    return min(values), max(values)


def _through(steps, index, op):
    # Every intermediate body is contained in the union of prior additions.
    # Only lengthen an exactly flush cutter end OUTSIDE that union. No fuzzy
    # tolerances: a shortfall may be an intentional blind-hole floor.
    if op[1] != "cut":
        return _stop("boolean_not_subtractive")
    spans = [_span(old, op[3]) for old in steps[:index-1] if old[1] == "add"]
    if not spans or None in spans:
        return _stop("unknown_stock_extent")
    low = min(s[0] for s in spans)
    high = max(s[1] for s in spans)
    a, b = op[4:6]
    if not (a <= low < high <= b):
        return _stop("through_cut_unproven")
    if a < low and b > high:
        return _stop("already_clear")
    start = a - .25 if a == low else a
    end = b + .25 if b == high else b
    if not -10000 <= start < end <= 10000:
        return _stop("overtravel_out_of_bounds")
    return dict(reason="flush_boolean_cut", strategy="extend_through",
                candidate=(*op[:4], start, end, *op[6:]))


def _reversed(op):
    if op[2] != "poly":
        return _stop("section_not_profile")
    # Arc via points belong to the incoming edge. Start at the old last
    # vertex to keep the implicit closing edge straight after reversal.
    points = op[6]
    reverse = [tuple(points[-1][:2])]
    for j in range(len(points)-1, 0, -1):
        reverse.append((*points[j-1][:2], *points[j][2:]))
    return dict(reason="section_construction", strategy="reverse_profile",
                candidate=(*op[:6], reverse))


def diagnose(steps, index, error, phase):
    """Given validated steps and a 1-based index, suggest at most one retry."""
    if type(index) is not int or not 1 <= index <= len(steps):
        return _stop("invalid_index")
    if phase not in ("boolean", "create"):
        return _stop("unsupported_phase")
    if not isinstance(error, Exception) or type(error).__name__ != "NXException":
        return _stop("non_nx_error")
    message = " ".join(str(error).casefold().split()).rstrip(".。")
    op = steps[index-1]
    if phase == "boolean" and message in _BOOLEAN:
        return _through(steps, index, op)
    if phase == "create" and message in _SECTION:
        return _reversed(op)
    return _stop("unrecognized_nx_error")
