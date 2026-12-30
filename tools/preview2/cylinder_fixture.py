"""Synthetic cylinder measurements for offline test cases only."""


def cylinders(h=10):
    return [[0, 0, 80, 0, h, 1], [0, 0, 30, 0, h, -1],
            [30, 0, 8, 0, h, -1], [0, 30, 8, 0, h, -1],
            [-30, 0, 8, 0, h, -1], [0, -30, 8, 0, h, -1]]


def for_plan(plan):
    p = plan["params"]
    return [[0, 0, p["od"], 0, p["h"], 1], [0, 0, p["id"], 0, p["h"], -1]] + [
        [x, y, p["hole_d"], 0, p["h"], -1] for x, y in plan["expected"]["hole_centers_mm"]]
