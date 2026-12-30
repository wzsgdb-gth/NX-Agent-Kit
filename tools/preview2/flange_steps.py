"""Metric, absolute +Z cylindrical operations shared by both flange executors."""
if __package__:
    from . import flange_spec
else:
    import flange_spec


def steps(params_mm):
    """Create the outer cylinder, then subtract the bore and through holes."""
    p = flange_spec.normalize(params_mm, "mm")
    centers = flange_spec.expected(p)["hole_centers_mm"]
    height = p["h"]

    def cutter(x, y, diameter):
        # One millimetre of excess at each end, regardless of input units.
        return {"op": "subtract", "origin_mm": [x, y, -1.0],
                "diameter_mm": diameter, "height_mm": height + 2.0}

    result = [{"op": "create", "origin_mm": [0.0, 0.0, 0.0],
               "diameter_mm": p["od"], "height_mm": height},
              cutter(0.0, 0.0, p["id"])]
    result.extend(cutter(x, y, p["hole_d"]) for x, y in centers)
    return result
