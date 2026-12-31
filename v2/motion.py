"""Local open-chain kinematics. This module never connects to NX."""

import math
import re
import secrets
from typing import Literal

from solid_ops import axis as unit
from solid_ops import scalar, tag, vector


def transform(point, joint, t):
    u = joint["axis"]
    q = joint["speed"] * t
    if joint["type"] == "prismatic":
        return [x + q * d for x, d in zip(point, u, strict=True)]
    o = joint["origin"]
    v = [x - y for x, y in zip(point, o, strict=True)]
    cross = [
        u[(i + 1) % 3] * v[(i + 2) % 3] - u[(i + 2) % 3] * v[(i + 1) % 3]
        for i in range(3)
    ]
    dot = sum(a * b for a, b in zip(u, v, strict=True))
    c = math.cos(math.radians(q))
    s = math.sin(math.radians(q))
    return [o[i] + v[i] * c + cross[i] * s + u[i] * dot * (1 - c) for i in range(3)]


def register(server):
    current = None
    links = {}
    joints = {}

    def state(key):
        if not current or key != current:
            raise ValueError("missing or stale local study")
        return {
            "study": key,
            "mode": "local_kinematics",
            "nx_executed": False,
            "links": len(links),
            "joints": len(joints),
        }

    @server.tool()
    def nx_motion_setup(reset: bool = False) -> dict[str, object]:
        """Open or inspect one in-memory study. Explicit reset discards it. No NX changes."""
        nonlocal current
        if not current or reset:
            current = secrets.token_hex(12)
            links.clear()
            joints.clear()
        return state(current)

    @server.tool()
    def nx_motion_link(
        study: str, name: str, bodies: list[str], fixed: bool = False
    ) -> dict[str, object]:
        """Group distinct decimal body labels locally. First link must be fixed. No live tag lookup."""
        state(study)
        if not re.fullmatch(r"[\w-]{1,40}", name) or name in links or len(links) >= 16:
            raise ValueError("use a unique link name, up to 16 links")
        if fixed != (not links):
            raise ValueError("only the first link must be fixed")
        if (
            not 1 <= len(bodies) <= 32
            or len(set(map(tag, bodies))) != len(bodies)
            or any(set(bodies).intersection(row) for row in links.values())
        ):
            raise ValueError("each body must belong to exactly one link")
        links[name] = tuple(bodies)
        return {**state(study), "link": name, "fixed": fixed}

    @server.tool()
    def nx_motion_joint(
        study: str,
        joint_type: Literal["revolute", "prismatic"],
        link1: str,
        link2: str,
        origin: list[float],
        axis: list[float],
    ) -> dict[str, object]:
        """Connect parent to child in local tree order. Axis and origin in initial world coordinates, mm."""
        state(study)
        base = next(iter(links), None)
        if (
            link1 not in links
            or link2 not in links
            or link1 == link2
            or link2 == base
            or link2 in joints
            or (link1 != base and link1 not in joints)
        ):
            raise ValueError("connect from the rooted tree to a new moving link")
        joints[link2] = {
            "parent": link1,
            "axis": unit(axis),
            "origin": vector(origin),
            "type": joint_type,
            "speed": None,
        }
        return {**state(study), "joint": link2}

    @server.tool()
    def nx_motion_driver(study: str, joint: str, value: float) -> dict[str, object]:
        """Set constant local speed in deg/s or mm/s. Zero explicitly holds the joint."""
        state(study)
        if joint not in joints:
            raise ValueError("unknown joint")
        item = joints[joint]
        item["speed"] = scalar(value)
        return {
            **state(study),
            "joint": joint,
            "speed": value,
            "unit": "deg/s" if item["type"] == "revolute" else "mm/s",
        }

    @server.tool()
    def nx_motion_solve(
        study: str, link: str, point: list[float], duration_s: float, steps: int = 10
    ) -> dict[str, object]:
        """Sample a point given in initial world mm. Local forward kinematics only. No NX solver, dynamics or collisions."""
        result = state(study)
        if (
            link not in joints
            or len(joints) != len(links) - 1
            or any(row["speed"] is None for row in joints.values())
        ):
            raise ValueError(
                "connect and drive all moving links, then select a moving link"
            )
        if not 1 <= steps <= 100 or not 0 < duration_s <= 3600:
            raise ValueError("use 1..100 intervals and up to 3600 seconds")
        start = vector(point)
        path = []
        node = link
        while node in joints:
            path.append(joints[node])
            node = joints[node]["parent"]
        samples = []
        for i in range(steps + 1):
            t = duration_s * i / steps
            pos = start
            for joint in path:
                pos = transform(pos, joint, t)
            samples.append({"t_s": t, "xyz_mm": pos})
        return {**result, "link": link, "samples": samples}
