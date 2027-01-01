# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Opt-in V1 input adapter. Constant displacement preview only. Never calls NX Motion."""

import re

from pydantic import StrictBool, StrictFloat, StrictInt

import motion


class _Local:
    """One private V2 kinematic tree per server, independent of the native tools."""

    def tool(self):
        def collect(fn):
            setattr(self, fn.__name__, fn)
            return fn

        return collect


def _resolve(ref, names):
    if ref in names:
        return ref
    if re.fullmatch("[1-9][0-9]?", ref) and int(ref) <= len(names):
        return list(names)[int(ref) - 1]
    raise ValueError("expected a known name or a one-based index")


def register(server):
    local = _Local()
    motion.register(local)
    study = None
    links = []
    joints = {}
    drivers = {}

    def active():
        if study is None:
            raise ValueError("call nx_motion_setup first in this process")
        return study

    def report(**fields):
        return dict(mode="local_constant_displacement_preview", study=active(),
                    links=len(links), joints=len(joints), drivers=len(drivers),
                    nx_executed=False, model_modified=False, solver_returned=False,
                    solved=False, result_verified=False, **fields)

    @server.tool()
    def nx_motion_setup() -> dict[str, object]:
        """Create a new in-memory study, clearing this server's previous draft. No NX part is opened."""
        nonlocal study
        study = local.nx_motion_setup(reset=True)["study"]
        links.clear()
        joints.clear()
        drivers.clear()
        return report()

    @server.tool()
    def nx_motion_link(bodies: list[str] | None = None, fixed: StrictBool = False,
                       name: str = "", all_bodies: StrictBool = False) -> dict[str, object]:
        """Group explicit decimal body labels locally. Ground the first link only. No NX lookup."""
        key = active()
        if all_bodies or not bodies:
            raise ValueError("local preview needs explicit bodies, no automatic NX selection")
        name = name or f"link_{len(links) + 1}"
        if name.casefold() == "ground" or name.isdecimal():
            raise ValueError("ground and numeric link names are reserved")
        local.nx_motion_link(key, name, bodies, fixed)
        links.append(name)
        return report(link=name, link_index=len(links), fixed=fixed)

    @server.tool()
    def nx_motion_joint(joint_type: str = "revolute", link1: str = "1", link2: str = "2",
                        origin: list[StrictFloat] | None = None,
                        axis: list[StrictFloat] | None = None) -> dict[str, object]:
        """Add a revolute or slider joint to a local rooted open chain. Origin is in world mm."""
        key = active()
        kind = {"revolute": "revolute", "slider": "prismatic"}.get(joint_type)
        if not kind:
            raise ValueError("local preview supports revolute and slider only")
        parent, child = _resolve(link1, links), _resolve(link2, links)
        local.nx_motion_joint(key, kind, parent, child,
                              [0, 0, 0] if origin is None else origin,
                              [0, 0, 1] if axis is None else axis)
        label = f"joint_{len(joints) + 1}"
        joints[label] = (child, "deg" if kind == "revolute" else "mm")
        return report(joint=label, joint_index=len(joints), joint_type=joint_type,
                      link1=parent, link2=child)

    @server.tool()
    def nx_motion_driver(joint: str = "1", value: str = "360", name: str = "") -> dict[str, object]:
        """Set one constant displacement in degrees or mm. No expressions, time laws or NX changes."""
        key = active()
        label = _resolve(joint, joints)
        child, unit = joints[label]
        if len(value) > 48 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value.strip()):
            raise ValueError("expected a constant displacement in deg or mm")
        name = name or f"driver_{label}"
        if not re.fullmatch(r"[\w-]{1,40}", name) or any(
                other != label and assigned == name for other, assigned in drivers.items()):
            raise ValueError("expected a unique local driver name")
        displacement = float(value)
        # The V2 primitive computes speed * t. Evaluate at unit parameter only.
        # Never interpret the intermediate samples as physical time or velocity.
        local.nx_motion_driver(key, child, displacement)
        drivers[label] = name
        return report(driver=name, joint=label, displacement=displacement, unit=unit)

    @server.tool()
    def nx_motion_solve(steps: StrictInt = 100, solution_type: str = "normal",
                        analysis_type: str = "dynamic") -> dict[str, object]:
        """Preview static link poses only. No dynamic solve, NX solver, time history or .mres files."""
        key = active()
        if solution_type != "normal" or analysis_type not in ("dynamic", "kinematic"):
            raise ValueError("expected normal solution with dynamic or kinematic request")
        if type(steps) is not int or steps <= 0 or not joints:
            raise ValueError("expected positive steps and a driven open chain")
        poses = {}
        for child, _ in joints.values():
            def endpoint(point):
                row = local.nx_motion_solve(key, child, point, 1.0, 1)
                return row["samples"][-1]["xyz_mm"]

            origin = endpoint([0, 0, 0])
            axes = []
            for basis in ([1, 0, 0], [0, 1, 0], [0, 0, 1]):
                axes.append([a - b for a, b in zip(endpoint(basis), origin, strict=True)])
            poses[child] = dict(translation_mm=origin, transformed_xyz_axes=axes)
        return report(requested_steps=steps, requested_analysis=analysis_type,
                      executed_steps=0, solver_available=False, result_files=[], static_transforms=poses,
                      limitation="Constant displacement poses only. NX Motion solver not invoked.")
