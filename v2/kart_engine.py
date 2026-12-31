"""Reviewed Kart Master visual demonstration, not production machining data."""
import feature_plan
import kart_body
import kart_detail


def plan():
    return kart_body.build() + kart_detail.build()


def run(nx, session, progress):
    result = feature_plan.execute(nx, session, plan(), progress)
    bounds = result["bounds_mm"]
    if any(abs(a-b) > .002 for a, b in zip(bounds, [-49, 0, 0, 49, 148, 47.5])):
        raise ValueError("unexpected kart envelope")
    return result
