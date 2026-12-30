"""JSON-safe differential cases and independent checks for ideal roller motion."""
import math


_DRIVES = ("direct", "chain", "open_belt", "external_gear_pair", "crossed_belt")
_SCALARS = ("roller_diameter_mm", "surface_speed_mm_s", "duration_s", "reduction_ratio")
_FIELDS = set(_SCALARS) | {"transmission", "sample_count"}
_RESULT = set("""scope roller_rpm roller_angular_speed_rad_s motor_rpm
    reduction_ratio_abs_motor_over_roller transmission rotation_sign_motor_relative_to_roller
    surface_speed_mm_s travel_mm samples coordinate_convention assumptions
    physical_conveying_verified not_checked""".split())


def cases() -> list[dict]:
    requests = [{}]
    for drive in _DRIVES:
        for speed in (120.75, -250, 0):
            requests.append(dict(transmission=drive, reduction_ratio=1 if drive == "direct" else 2.5,
                                 surface_speed_mm_s=speed, duration_s=0.125, sample_count=7))
    requests.extend([
        # One revolution per second and one revolution per minute.
        dict(roller_diameter_mm=100, surface_speed_mm_s=100*math.pi, duration_s=1, sample_count=2),
        dict(roller_diameter_mm=60, surface_speed_mm_s=math.pi, duration_s=60, sample_count=1000),
        dict(roller_diameter_mm="25.4", surface_speed_mm_s="-1.2e3", duration_s="0.01",
             reduction_ratio="0.25", sample_count=3),
        dict(roller_diameter_mm=1e-120, surface_speed_mm_s=1e-120, duration_s=1e120),
        dict(roller_diameter_mm=1e120, surface_speed_mm_s=1e120, duration_s=1e-120),
        dict(surface_speed_mm_s=1e-90, reduction_ratio=1e90),
        dict(roller_diameter_mm=1e-308), dict(surface_speed_mm_s=1e308),
        dict(reduction_ratio=1e308), dict(duration_s=1e308),
        dict(roller_diameter_mm=1e308, surface_speed_mm_s=1e200, duration_s=1e200),
        dict(transmission="direct"), dict(transmission="direct", reduction_ratio=1.0000001),
        dict(transmission="Chain"), dict(transmission=None), dict(transmission=[]),
        dict(roller_diameter_mm="50 mm"), dict(surface_speed_mm_s="1 m/s"),
        dict(duration_s="2s"), dict(transmission="bad", duration_s=0, sample_count=1),
    ])
    for key in _SCALARS:
        for value in (True, None, "NaN", "-Infinity", "1e999", []):
            requests.append({key: value})
        if key != "surface_speed_mm_s":
            requests.extend([{key: 0}, {key: -1}])
    requests.extend({"sample_count": n} for n in (1, 1001, True, 5.0, "5", None))
    return requests


def _same(a, b, path):
    if type(a) is dict and type(b) is dict and a.keys() == b.keys():
        for key in a:
            _same(a[key], b[key], f"{path}.{key}")
    elif type(a) is list and type(b) is list and len(a) == len(b):
        for i, pair in enumerate(zip(a, b)):
            _same(*pair, f"{path}[{i}]")
    elif type(a) in (float, int) and type(b) in (float, int):
        if not (math.isfinite(a) and math.isfinite(b) and math.isclose(a, b, rel_tol=1e-12)):
            raise ValueError(path)
    elif type(a) not in (str, bool) or type(a) is not type(b) or a != b:
        raise ValueError(path)


def _physical(args):
    drive = args.get("transmission", "chain")
    count = args.get("sample_count", 5)
    raw = [args.get(k, v) for k, v in zip(_SCALARS, (50, 500, 2, 10))]
    if (drive not in _DRIVES or type(count) is not int or not 2 <= count <= 1000
            or any(type(v) not in (str, int, float) for v in raw)):
        return None
    try:
        diameter, speed, duration, ratio = map(float, raw)
    except (ValueError, OverflowError):
        return None
    if (not all(map(math.isfinite, (diameter, speed, duration, ratio)))
            or min(diameter, duration, ratio) <= 0 or (drive == "direct" and ratio != 1)):
        return None
    sign = -1 if drive in ("external_gear_pair", "crossed_belt") else 1
    # Preserve V1's intermediate overflow limits. Compute rpm and angles via turns.
    omega = 2 * (speed / diameter)
    turns_s = (speed / diameter) / math.pi
    rpm = turns_s * 60
    travel = duration * speed
    motor = sign * ratio * rpm
    if not all(map(math.isfinite, (omega*60, omega*duration*180, motor, travel))):
        return None
    return dict(roller_rpm=rpm, roller_angular_speed_rad_s=omega, motor_rpm=motor,
                reduction_ratio_abs_motor_over_roller=ratio, transmission=drive,
                rotation_sign_motor_relative_to_roller=sign, surface_speed_mm_s=speed,
                travel_mm=travel, physical_conveying_verified=False,
                scope="ideal_kinematics_only_not_NX_motion_simulation",
                samples=[dict(time_s=duration*f, roller_angle_deg=turns_s*duration*360*f,
                              package_x_mm=travel*f) for f in (i/(count-1) for i in range(count))])


def compare(args, old, new):
    """Compare all fields, including diagnostics, then check both against the motion."""
    if type(args) is not dict or not args.keys() <= _FIELDS:
        raise ValueError("unexpected argument")
    try:
        _same(old, new, "reply")
        predicted = _physical(args)
        for reply in (old, new):
            if predicted is None:
                if (set(reply) != {"ok", "error"} or reply["ok"] is not False
                        or set(reply["error"]) != {"code", "message"}
                        or reply["error"]["code"] != "NX_INVALID_ARGUMENT"
                        or type(reply["error"]["message"]) is not str
                        or not reply["error"]["message"].strip()):
                    raise ValueError("expected argument error")
                continue
            if set(reply) != {"ok", "result"} or reply["ok"] is not True:
                raise ValueError("expected motion plan")
            data = reply["result"]
            if (set(data) != _RESULT or type(data["rotation_sign_motor_relative_to_roller"]) is not int
                    or type(data["coordinate_convention"]) is not str or not data["coordinate_convention"]):
                raise ValueError("invalid result")
            for field in ("assumptions", "not_checked"):
                if type(data[field]) is not list or not data[field] or not all(
                        type(v) is str and v for v in data[field]):
                    raise ValueError(field)
            for key, value in predicted.items():
                _same(value, data[key], key)
    except (KeyError, TypeError, OverflowError, RecursionError):
        raise ValueError("malformed motion reply") from None
