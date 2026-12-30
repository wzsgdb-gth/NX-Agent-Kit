"""Offline ideal pusher timing for the public nx_sorting_cycle_plan contract."""
import math

_DEFAULTS = {
    "belt_speed_mm_s": 500.0,
    "package_length_mm": 200.0,
    "gap_mm": 300.0,
    "sensor_distance_mm": 1000.0,
    "stroke_mm": 150.0,
    "extend_speed_mm_s": 500.0,
    "return_speed_mm_s": 500.0,
    "latency_s": 0.05,
    "hold_s": 0.1,
}
_POSITIVE = {"belt_speed_mm_s", "package_length_mm", "stroke_mm", "extend_speed_mm_s", "return_speed_mm_s"}


def _invalid(message):
    return {"ok": False, "error": {"code": "NX_INVALID_ARGUMENT", "message": message}}


def _timing(p, count):
    belt = p["belt_speed_mm_s"]
    length = p["package_length_mm"]
    delay = p["latency_s"]
    dwell = p["hold_s"]
    outward = p["stroke_mm"] / p["extend_speed_mm_s"]
    inward = p["stroke_mm"] / p["return_speed_mm_s"]
    period = (length + p["gap_mm"]) / belt
    # This contract reserves the actuator from command through return, including delay.
    occupied = delay + outward + dwell + inward
    arrival = (p["sensor_distance_mm"] + 0.5 * length) / belt
    command_offset = arrival - delay - outward
    spare = period - occupied
    pitch_needed = belt * occupied
    horizon = period * count
    if (period <= 0 or occupied <= 0 or not all(map(math.isfinite, (
            period, occupied, arrival, command_offset, spare, pitch_needed, horizon)))):
        return _invalid("Parameters exceed the supported numerical range.")

    throughput, capacity = 60.0 / period, 60.0 / occupied
    if not all(map(math.isfinite, (throughput, capacity, horizon + arrival + dwell + inward))):
        return _invalid("Schedule exceeds the supported numerical range.")

    def events(index):
        detected = period * index
        contact = detected + arrival
        retreat = contact + dwell
        return dict(package=index + 1, sensor_front_time_s=detected,
                    command_time_s=detected + command_offset,
                    extension_start_time_s=contact - outward,
                    full_extension_time_s=contact, return_start_time_s=retreat,
                    home_time_s=retreat + inward)

    limits = (
        (command_offset, "Sensor lead is too short to finish extension at the package centre arrival."),
        (spare, "Pusher cannot return home before the next command in an all-packages diversion run."),
    )
    issues = [warning for margin, warning in limits if margin < 0]
    result = dict(
        scope="ideal_constant_speed_timing_only_not_NX_motion_simulation",
        timing_feasible=not issues,
        warnings=issues,
        arrival_interval_s=period,
        pusher_cycle_s=occupied,
        sensor_lead_margin_s=command_offset,
        recovery_margin_s=spare,
        minimum_gap_mm=max(0.0, pitch_needed - length),
        minimum_sensor_distance_mm=max(0.0, belt * (delay + outward) - 0.5 * length),
        input_rate_per_min=throughput,
        ideal_pusher_capacity_per_min=capacity,
        schedule=[events(index) for index in range(count)],
        assumptions=[
            "identical packages, edge-to-edge gap, every package diverted",
            "sensor observes front edge; full extension at centre arrival",
            "instant speed changes; no acceleration, friction, impact or contact model",
        ],
        physical_sorting_verified=False,
    )
    return {"ok": True, "result": result}


def call(arguments: dict) -> dict:
    if type(arguments) is not dict or arguments.keys() - _DEFAULTS.keys() - {"package_count"}:
        return _invalid("Invalid sorting planner arguments.")
    numbers = {}
    try:
        for key, default in _DEFAULTS.items():
            value = arguments.get(key, default)
            if isinstance(value, bool):
                raise ValueError()
            numbers[key] = float(value)
    except (ValueError, TypeError, OverflowError):
        return _invalid("Sorting parameters must be finite numbers in mm and seconds.")
    if not all(map(math.isfinite, numbers.values())):
        return _invalid("Sorting parameters must be finite.")
    if any(v < 0 or (v == 0 and key in _POSITIVE) for key, v in numbers.items()):
        return _invalid("Speeds, package length and stroke must be positive; other values nonnegative.")
    count = arguments.get("package_count", 5)
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 1000:
        return _invalid("package_count must be an integer in 1..1000.")
    return _timing(numbers, count)
