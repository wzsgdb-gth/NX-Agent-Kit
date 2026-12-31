"""Standalone ideal kinematics. No NX process or model required."""

import math


def positive(*values):
    if any(not math.isfinite(v) or not 1e-9 <= v <= 1e12 for v in values):
        raise ValueError("expected positive engineering values in [1e-9, 1e12]")


def nx_sorting_cycle_plan(
    belt_speed_mm_s: float = 500,
    package_length_mm: float = 200,
    gap_mm: float = 300,
    sensor_distance_mm: float = 1000,
    stroke_mm: float = 150,
    extend_speed_mm_s: float = 500,
    return_speed_mm_s: float = 500,
    latency_s: float = 0.05,
    hold_s: float = 0.1,
    package_count: int = 5,
) -> dict[str, object]:
    """Ideal pusher schedule from leading-edge detection to package centre. No simulation."""
    positive(
        belt_speed_mm_s,
        package_length_mm,
        stroke_mm,
        extend_speed_mm_s,
        return_speed_mm_s,
    )
    if not 1 <= package_count <= 100 or any(
        not 0 <= v <= 1e12 for v in (gap_mm, sensor_distance_mm, latency_s, hold_s)
    ):
        raise ValueError("invalid count, distance or delay")
    pitch = (package_length_mm + gap_mm) / belt_speed_mm_s
    arrival = (sensor_distance_mm + package_length_mm / 2) / belt_speed_mm_s
    extend = stroke_mm / extend_speed_mm_s
    retract = stroke_mm / return_speed_mm_s
    start = arrival - extend - latency_s
    cycle = extend + hold_s + retract
    return {
        "ideal_only": True,
        "pitch_s": pitch,
        "cycle_s": cycle,
        "sensor_margin_s": start,
        "cycle_margin_s": pitch - cycle,
        "feasible": start >= 0 and (package_count == 1 or pitch >= cycle),
        "targets": [
            {
                "detect_s": i * pitch,
                "command_s": i * pitch + start,
                "extended_s": i * pitch + arrival,
                "home_s": i * pitch + arrival + hold_s + retract,
            }
            for i in range(package_count)
        ],
    }


def nx_roller_conveyor_plan(
    roller_diameter_mm: float = 50,
    surface_speed_mm_s: float = 500,
    duration_s: float = 2,
    reduction_ratio: float = 10,
    transmission: str = "chain",
    sample_count: int = 5,
) -> dict[str, object]:
    """Ideal no-slip trajectory along X and signed motor and roller RPM. No simulation."""
    positive(roller_diameter_mm, duration_s, reduction_ratio)
    if not 2 <= sample_count <= 100 or not abs(surface_speed_mm_s) <= 1e12:
        raise ValueError("invalid sample count or speed")
    signs = {
        "direct": 1,
        "chain": 1,
        "open_belt": 1,
        "external_gear_pair": -1,
        "crossed_belt": -1,
    }
    if transmission not in signs:
        raise ValueError("unknown transmission")
    rpm = 60 * surface_speed_mm_s / (math.pi * roller_diameter_mm)
    times = [duration_s * i / (sample_count - 1) for i in range(sample_count)]
    return {
        "ideal_only": True,
        "roller_rpm": rpm,
        "motor_rpm": rpm * signs[transmission] * reduction_ratio,
        "trajectory": [{"time_s": t, "x_mm": surface_speed_mm_s * t} for t in times],
    }
