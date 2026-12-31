"""V2 declarations for local calculations and saved-part measurements.

Units, defaults and limits follow the V2 adapters. Each call builds a fresh
dictionary so clients cannot change another session's tool descriptions.
"""


def _tool(name, description, fields, result_fields):
    return {
        "name": name,
        "description": description,
        "inputSchema": dict(type="object", properties=fields, additionalProperties=False),
        "outputSchema": dict(type="object", required=result_fields),
    }


def _positive(default):
    return dict(type="number", exclusiveMinimum=0, default=default)


def _count(low):
    return dict(type="integer", minimum=low, maximum=1000, default=5)


def roller():
    return _tool(
        "nx_roller_conveyor_plan",
        "Estimate roller and motor speeds and sample a constant-speed path. "
        "Use mm and seconds. A negative surface speed reverses travel. "
        "Direct coupling requires a ratio of 1. No NX simulation is run.",
        dict(roller_diameter_mm=_positive(50.0),
             surface_speed_mm_s=dict(type="number", default=500.0),
             duration_s=_positive(2.0),
             reduction_ratio=_positive(10.0),
             transmission=dict(type="string", default="chain",
                               enum=["chain", "direct", "open_belt", "crossed_belt", "external_gear_pair"]),
             sample_count=_count(2)),
        ["roller_rpm", "motor_rpm", "travel_mm", "samples"],
    )


def sorting():
    return _tool(
        "nx_sorting_cycle_plan",
        "Check ideal pusher timing for continuous diversion. Use mm and seconds. "
        "The cycle includes actuator delay. This does not run a motion simulation.",
        dict(belt_speed_mm_s=_positive(500.0),
             package_length_mm=_positive(200.0),
             gap_mm=dict(type="number", minimum=0, default=300.0),
             sensor_distance_mm=dict(type="number", minimum=0, default=1000.0),
             stroke_mm=_positive(150.0),
             extend_speed_mm_s=_positive(500.0),
             return_speed_mm_s=_positive(500.0),
             latency_s=dict(type="number", minimum=0, default=0.05),
             hold_s=dict(type="number", minimum=0, default=0.1),
             package_count=_count(1)),
        ["timing_feasible", "recovery_margin_s", "sensor_lead_margin_s", "schedule"],
    )


def measurement():
    return _tool(
        "nx_measure",
        "读取本次毫米零件快照的体积、面积、质量和面边数。省略 tags 或传空列表时返回所有实体。"
        "只能使用当前快照内的编号。各实体独立计量，重叠区域会重复计入总量。",
        dict(tags=dict(type=["array", "null"], default=None, maxItems=32, uniqueItems=True,
                       items=dict(type="string", pattern="^[1-9][0-9]{0,19}$"))),
        ["count", "bodies"],
    )
