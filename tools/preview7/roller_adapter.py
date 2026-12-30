"""Offline V1 roller plan contract backed by V2 ideal kinematics."""
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE if (HERE / "v2/planning.py").is_file() else HERE.parents[1]
sys.path.insert(0, str(BASE / "v2"))
import planning


def _invalid(message):
    return {"ok": False, "error": {"code": "NX_INVALID_ARGUMENT", "message": message}}


def _plan(roller_diameter_mm=50.0, surface_speed_mm_s=500.0, duration_s=2.0,
          reduction_ratio=10.0, transmission="chain", sample_count=5):
    # V2 bounds dimensional inputs and supports up to 100 samples. A positive
    # unit run gives its signed drive convention and dimensionless trajectory
    # without narrowing V1's finite range or changing the native API.
    valid_count = type(sample_count) is int and 2 <= sample_count <= 1000
    count = sample_count if valid_count and sample_count <= 100 else 2
    try:
        if not isinstance(transmission, str):
            raise ValueError()
        unit = planning.nx_roller_conveyor_plan(
            roller_diameter_mm=1, surface_speed_mm_s=1, duration_s=1,
            reduction_ratio=1, transmission=transmission, sample_count=count)
    except ValueError:
        return _invalid("Unknown single-stage transmission type.")
    sign = 1 if unit["motor_rpm"] > 0 else -1
    inputs = (roller_diameter_mm, surface_speed_mm_s, duration_s, reduction_ratio)
    try:
        if any(isinstance(item, bool) for item in inputs):
            raise ValueError()
        diameter, speed, duration, ratio = map(float, inputs)
    except (ValueError, TypeError, OverflowError):
        return _invalid("Roller parameters must be finite numbers.")
    if not (math.isfinite(speed) and all(0 < item < math.inf for item in (duration, diameter, ratio))):
        return _invalid("Diameter, duration and reduction ratio must be positive and finite.")
    if not valid_count:
        return _invalid("sample_count must be an integer in 2..1000.")
    if transmission == "direct" and ratio != 1:
        return _invalid("Direct coupling requires reduction_ratio=1.")

    # Preserve the original operation order, including overflow at intermediate steps.
    omega = speed / diameter * 2.0
    rpm = omega * 60.0 / math.tau
    motor = rpm * ratio * sign
    degrees = omega * duration * 180.0 / math.pi
    travel = speed * duration
    if not all(map(math.isfinite, (omega, rpm, motor, degrees, travel))):
        return _invalid("Roller plan exceeds the supported numerical range.")

    trajectory = unit["trajectory"]
    if sample_count > count:
        end = trajectory[-1]
        trajectory = [{"time_s": end["time_s"] * i / (sample_count - 1),
                       "x_mm": end["x_mm"] * i / (sample_count - 1)} for i in range(sample_count)]
    samples = [{"time_s": row["time_s"] * duration, "roller_angle_deg": row["time_s"] * degrees,
                "package_x_mm": row["x_mm"] * travel} for row in trajectory]
    return {"ok": True, "result": {
        "scope": "ideal_kinematics_only_not_NX_motion_simulation",
        "roller_rpm": rpm, "roller_angular_speed_rad_s": omega,
        "motor_rpm": motor, "reduction_ratio_abs_motor_over_roller": ratio,
        "transmission": transmission, "rotation_sign_motor_relative_to_roller": sign,
        "surface_speed_mm_s": speed, "travel_mm": travel, "samples": samples,
        "coordinate_convention": "parallel axes +Y; top contact +Z; positive angular velocity produces +X surface velocity",
        "assumptions": [
            "constant speed; identical roller diameter; no slip",
            "ratio includes total speed reduction; transmission sets net direction only",
            "direct transmission requires reduction_ratio=1 for literal direct coupling",
            "package position starts at X=0; imposed trajectory, not friction-driven result",
        ],
        "physical_conveying_verified": False,
        "not_checked": ["drive_torque", "traction", "roller_spacing", "contact", "acceleration"],
    }}


def call(arguments: dict) -> dict:
    if type(arguments) is dict:
        try:
            return _plan(**arguments)
        except TypeError:
            pass
    return _invalid("Invalid roller planner arguments.")
