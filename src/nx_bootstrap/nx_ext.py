# -*- coding: utf-8 -*-
"""nx12bridge 的本地扩展工具（不属于上游仓库）。

现有的 NX 引擎里没有的能力，在这里以「往 executor 上挂方法」的方式补齐，
不改动 third_party 里的任何源码（便于以后重新拉取上游）。

已实现
------
nx_set_color    给实体 / 面带颜色（NX 颜色索引 1..216）

实现依据（NX 1872 自带官方示例，版本精确匹配，不是猜的）
--------------------------------------------------------
    UGOPEN\\SampleNXOpenApplications\\Python\\BlockStyler\\ChangeFaceColor\\ChangeFaceColor.py
    UGOPEN\\SampleNXOpenApplications\\Python\\BlockStyler\\ColoredBlock\\ColoredBlock.py

两处都用同一个套路：

    dm = session.DisplayManager.NewDisplayModification()
    dm.ApplyToAllFaces = True          # 改整个实体的所有面，而不是只改选中的面
    dm.NewColor = <int 1..216>
    dm.Apply([<NXObject>...])
    dm.Dispose()

参数名与上游保持一致（body_id 走 ObjectRegistry 的 id，例如 nx_list_bodies 返回的
``body_<tag>``），避免出现两套对象标识体系。
"""

from __future__ import annotations

import types

import NXOpen  # 几何扩展纯函数直接用 Point3d/Vector3d/SmartObject; NX 内与 journal 里都可导入

# NX 调色板共 216 个有效索引
_COLOR_MIN = 1
_COLOR_MAX = 216


def _nx_set_color(self, color=1, body_id=None, all_bodies=True, all_faces=True):
    """Set the display color of solid bodies.

    Args:
        color: NX palette index in 1..216.
        body_id: object id from nx_list_bodies; omitted means every body.
        all_bodies: when body_id is omitted, color all bodies of the work part.
        all_faces: True colors every face of the body, False only selected faces
            (which requires face-level targeting, currently not supported).
    """
    from nx_mcp.runtime import NXToolError

    part = self._work_part()

    try:
        color_value = int(color)
    except (TypeError, ValueError):
        raise NXToolError("NX_INVALID_ARGUMENT", "color must be an integer in 1..216")
    if color_value < _COLOR_MIN or color_value > _COLOR_MAX:
        raise NXToolError(
            "NX_INVALID_ARGUMENT",
            "color must be in %d..%d (NX palette index)" % (_COLOR_MIN, _COLOR_MAX),
        )

    if body_id is not None and str(body_id).strip():
        target = self.objects.resolve(
            str(body_id), expected_kind="body", part_id=self._part_id(part)
        )
        targets = [target]
    elif all_bodies:
        targets = list(part.Bodies)
    else:
        raise NXToolError(
            "NX_INVALID_ARGUMENT",
            "Provide body_id, or leave all_bodies=True to color every body.",
        )

    if not targets:
        raise NXToolError("NX_NO_TARGET", "The work part has no solid body to color.")

    applied = 0
    failures = []
    observed = []
    for body in targets:
        modification = None
        try:
            modification = self.session.DisplayManager.NewDisplayModification()
            modification.ApplyToAllFaces = bool(all_faces)
            modification.NewColor = color_value
            # 必须传 body 本身：实测传 face 列表只改面颜色，body.Color 不变
            modification.Apply([body])
            applied += 1
            try:
                observed.append(getattr(body, "Color", None))
            except Exception:
                pass
        except Exception as error:
            failures.append("%s: %s" % (self._name(body, "body"), error))
        finally:
            if modification is not None:
                try:
                    modification.Dispose()
                except Exception:
                    pass

    if applied == 0:
        raise NXToolError(
            "NX_OPERATION_FAILED",
            "Color could not be applied to any body.",
            details={"failures": failures[:5]},
        )

    result = {
        "colored": applied,
        "requested": len(targets),
        "color": color_value,
        "color_after": observed[0] if len(observed) == 1 else observed,
        "all_faces": bool(all_faces),
        "message": "Colored %d of %d body(ies) with palette index %d."
        % (applied, len(targets), color_value),
    }
    if failures:
        result["failures"] = failures[:5]
    return result


# ---------------------------------------------------------------- 运动仿真
#
# 这一段的每一个「必须这样写」都来自 1872 真机实测，不是照抄文档。
#
# 最关键的一条：**Link 的几何必须传 occurrence，不能传 prototype body**
#     body    = master part 里的实体（原型）
#     occ     = sim part 里那个组件的同名实体（出现体）
#                 component = sim_part.ComponentAssembly.RootComponent.GetChildren()[0]
#                 occ       = component.FindOccurrence(body)
# 传原型 body 时 Commit() 报 "Incorrect object for this operation."；
# 换成 occ 一次通过。此外 sim_part.Bodies 是 0 个 —— 几何全在组件里。
#
# 其它实测结论：
#   * JointDefine.OrientationType / DriverOperation.IntegrationType 都是**只读**的。
#     第74轮已核实：IntegrationType是枚举类型，选择速度模式应写IntegrationTypeOption。
#   * 关节的两端连杆用**直接赋值** JointDefine.FirstLink = link（SelectObject 那条路也
#     能走通，但 FirstLink 更短）。
#   * 专用driver接口目前只写DisplacementExpression.RightHandSide。第74轮核实
#     VelocityExpression.RightHandSide可写；Polynomial+Velocity模式已求解验证。
#     "360*time"不是有效的普通零件表达式；不能据此推断Motion不支持时间驱动。
#   * 求解走 MotionSolution.SolveNormalRunSolution()，返回 None 仅代表调用返回；
#     还需核对本次新增/更新的非空 .mres，不能拿历史结果文件当作本次成功。

_MOTION_JOINT_TYPES = (
    "Revolute",
    "Slider",
    "Cylindrical",
    "Spherical",
    "Screw",
    "Fixed",
    "Planar",
    "Orientation",
    "Parallel",
    "Perpendicular",
    "Inplane",
    "Inline",
    "Atpoint",
    "Constantvelocity",
)


def _motion(self):
    """取（必要时初始化）本执行器的 Motion 状态字典。"""
    state = getattr(self, "_motion_state", None)
    if state is None:
        state = {}
        setattr(self, "_motion_state", state)
    return state


def _motion_import(self):
    """导入 NXOpen.Motion 并返回模块（1872 里必须单独 import 子模块）。"""
    from nx_mcp.runtime import NXToolError

    try:
        import NXOpen.Motion as MT

        return MT
    except Exception as error:  # pragma: no cover - 取决于 NX 安装
        raise NXToolError(
            "NX_MOTION_UNAVAILABLE",
            "This NX installation does not expose NXOpen.Motion: %s" % (error,),
        )


def _motion_parts(self):
    """返回 (master_part, sim_part, component)。未初始化时给出明确报错。"""
    from nx_mcp.runtime import NXToolError

    state = _motion(self)
    master = state.get("master")
    sim_part = state.get("sim_part")
    if master is None or sim_part is None:
        raise NXToolError(
            "NX_MOTION_NOT_READY",
            "No motion simulation in this session. Call nx_motion_setup first.",
        )
    component = state.get("component")
    try:
        loaded = {int(part.Tag) for part in self.session.Parts}
        if int(master.Tag) not in loaded or int(sim_part.Tag) not in loaded:
            raise ValueError("A motion part was closed.")
    except Exception as error:
        state.clear()
        raise NXToolError("NX_MOTION_NOT_READY",
                          "Motion references expired; initialise a new simulation: %s" % error)
    if component is None:
        try:
            component = sim_part.ComponentAssembly.RootComponent.GetChildren()[0]
            state["component"] = component
        except Exception as error:
            raise NXToolError(
                "NX_MOTION_FAILED",
                "The simulation part has no linked component: %s" % (error,),
            )
    return master, sim_part, component


def _motion_occurrence(self, component, body):
    """把 master 的实体换成 sim part 里对应的出现体。"""
    from nx_mcp.runtime import NXToolError

    try:
        occurrence = component.FindOccurrence(body)
    except Exception as error:
        raise NXToolError(
            "NX_MOTION_FAILED",
            "Body %s has no occurrence under component %s: %s"
            % (self._name(body, "body"), getattr(component, "DisplayName", "?"), error),
        )
    if occurrence is None:
        raise NXToolError(
            "NX_MOTION_FAILED",
            "Body %s is not linked into the simulation part."
            % (self._name(body, "body"),),
        )
    return occurrence


# NX Motion 数据库里 "ground" 是保留名（老 Motion+ 的机架对象），
# 拿它当连杆名 Commit() 会抛「字符串中有无效字符」，且大小写不敏感（GROUND / ground 一样）。
# 这个报错完全不提名字，坑过一轮，所以在这里提前拦掉。
_MOTION_RESERVED_NAMES = ("ground",)


def _motion_safe_name(self, name, index):
    """给连杆起名，避开 NX Motion 的保留名。"""
    from nx_mcp.runtime import NXToolError

    if not name:
        return "Link%02d" % (index,)
    candidate = str(name)
    if candidate.strip().lower() in _MOTION_RESERVED_NAMES:
        raise NXToolError(
            "NX_INVALID_ARGUMENT",
            "%r is reserved by NX Motion (it means the ground body). "
            "Use another name such as 'Base' or 'Frame'." % (candidate,),
        )
    return candidate


def _body_key(body):
    """实体的稳定标识（用在 Motion 状态里避免重复挂连杆）。"""
    try:
        return int(body.Tag)
    except Exception:
        return str(getattr(body, "JournalIdentifier", "") or id(body))


def _nx_motion_setup(self, sim_name=None):
    """为当前工作部件新建一个运动仿真场景并初始化。

    Args:
        sim_name: 期望的场景名（形如 motion_1）。1872 由 NX 自己编号，这里仅作提示。
    """
    from nx_mcp.runtime import NXToolError

    MT = _motion_import(self)
    state = _motion(self)

    master = state.get("master")
    if master is None:
        master = self._work_part()
    else:
        master = self._work_part() if not _looks_like_sim_part(master) else master

    try:
        name = self.session.MotionSession.CreateSimulation(master)
    except Exception as error:
        raise NXToolError(
            "NX_MOTION_FAILED", "CreateSimulation failed: %s" % (error,)
        )

    sim_part = None
    for candidate in self.session.Parts:
        try:
            if str(name).lower() in str(candidate.FullPath).lower():
                sim_part = candidate
                break
        except Exception:
            continue
    if sim_part is None:
        raise NXToolError(
            "NX_MOTION_FAILED",
            "Simulation %r was created but its part could not be located." % (name,),
        )

    try:
        self.session.MotionSession.InitializeSimulation(sim_part)
    except Exception as error:
        raise NXToolError(
            "NX_MOTION_FAILED", "InitializeSimulation failed: %s" % (error,)
        )

    component = None
    try:
        component = sim_part.ComponentAssembly.RootComponent.GetChildren()[0]
    except Exception:
        pass

    state.clear()
    state.update(
        {
            "master": master,
            "sim_part": sim_part,
            "sim_name": name,
            "component": component,
            "solution": None,
        }
    )

    bodies = list(master.Bodies)
    return {
        "sim": name,
        "sim_part": str(sim_part.Name),
        "sim_path": str(getattr(sim_part, "FullPath", "")),
        "master": str(master.Name),
        "component": getattr(component, "DisplayName", None),
        "bodies": len(bodies),
        "work_part": str(getattr(self.session.Parts.Work, "Name", "")),
        "message": "Simulation %s created and initialized." % (name,),
    }


def _looks_like_sim_part(part):
    try:
        return bool(getattr(part, "MotionManager", None)) and str(part.Name).lower().startswith(
            "motion"
        )
    except Exception:
        return False


def _nx_motion_link(self, bodies=None, fixed=False, name=None):
    """把 master 的实体挂成一个运动连杆（Link）。

    Args:
        bodies: 实体 id 列表（nx_list_bodies 返回的 body_xxx）；
            留空 = 下一个还没挂过的实体；"all" = 全部实体挂成一个连杆。
        fixed: True 表示这个连杆是机架（ground），整机至少要有一个。
        name: 连杆名，留空自动生成。
    """
    from nx_mcp.runtime import NXToolError

    MT = _motion_import(self)
    master, sim_part, component = _motion_parts(self)
    manager = sim_part.MotionManager
    state = _motion(self)
    linked = state.setdefault("linked", [])

    all_bodies = list(master.Bodies)
    if bodies == "all" or bodies is True:
        targets = all_bodies
    elif bodies:
        targets = [
            self.objects.resolve(
                str(value), expected_kind="body", part_id=self._part_id(master)
            )
            for value in bodies
        ]
    else:
        remaining = [
            body for body in all_bodies if _body_key(body) not in linked
        ]
        if not remaining:
            raise NXToolError(
                "NX_NO_TARGET",
                "Every body is already in a link. Pass bodies=[...] explicitly "
                "to build a multi-body link.",
            )
        targets = [remaining[0]]
    if not targets:
        raise NXToolError("NX_NO_TARGET", "The master part has no solid body to link.")

    builder = None
    try:
        builder = manager.Links.CreateLinkBuilder(MT.Link.Null)
        builder.Name = _motion_safe_name(self, name, len(list(manager.Links)) + 1)
        for body in targets:
            # 关键：occurrence，不是 prototype
            builder.Geometries.Add(_motion_occurrence(self, component, body))
        builder.Fixed = bool(fixed)
        link = builder.Commit()
    except NXToolError:
        raise
    except Exception as error:
        raise NXToolError("NX_MOTION_FAILED", "Create link failed: %s" % (error,))
    finally:
        if builder is not None:
            try:
                builder.Destroy()
            except Exception:
                pass

    for body in targets:
        key = _body_key(body)
        if key not in linked:
            linked.append(key)

    return {
        "link": str(getattr(link, "Name", "") or ""),
        "bodies": len(targets),
        "fixed": bool(fixed),
        "links_total": len(list(manager.Links)),
    }


def _nx_motion_joint(
    self,
    joint_type="revolute",
    link1=1,
    link2=2,
    origin=None,
    axis=None,
    origin2=None,
    axis2=None,
):
    """建一个运动副。link1/link2 是连杆序号（1 起）或连杆名。

    Args:
        joint_type: revolute / slider / cylindrical / spherical / screw / fixed / planar。
        origin, axis: 关节位置与方向，默认 (0,0,0) 与 (0,0,1)。
        origin2, axis2: 第二侧的位置与方向，默认与第一侧相同。
    """
    from nx_mcp.runtime import NXToolError

    MT = _motion_import(self)
    master, sim_part, component = _motion_parts(self)
    manager = sim_part.MotionManager

    links = list(manager.Links)
    if len(links) < 2:
        raise NXToolError(
            "NX_MOTION_NOT_READY",
            "Need at least two links before creating a joint (currently %d)." % (len(links),),
        )
    first = _pick_link(links, link1)
    second = _pick_link(links, link2)
    if first.Tag == second.Tag:
        raise NXToolError("NX_INVALID_ARGUMENT", "A joint requires two different links.")

    member = None
    for candidate in _MOTION_JOINT_TYPES:
        if candidate.lower() == str(joint_type).lower():
            member = candidate
            break
    if member is None:
        raise NXToolError(
            "NX_INVALID_ARGUMENT",
            "joint_type must be one of %s" % (", ".join(_MOTION_JOINT_TYPES),),
        )

    # Validate both frames before either creates persistent NX helper objects.
    origin, axis = _motion_frame_values(origin, axis)
    origin2, axis2 = _motion_frame_values(
        origin if origin2 is None else origin2, axis if axis2 is None else axis2)
    first_point, first_dir = _motion_frame(self, sim_part, origin, axis)
    second_point, second_dir = _motion_frame(
        self, sim_part, origin2, axis2
    )

    builder = None
    try:
        builder = manager.Joints.CreateJointBuilder(MT.Joint.Null)
        define = builder.JointDefine
        define.JointType = getattr(MT.JointDefineType, member)
        define.FirstLink = first
        define.SecondLink = second
        define.FirstOrigin = first_point
        define.FirstVector = first_dir
        define.SecondOrigin = second_point
        define.SecondVector = second_dir
        joint = builder.Commit()
    except NXToolError:
        raise
    except Exception as error:
        raise NXToolError("NX_MOTION_FAILED", "Create joint failed: %s" % (error,))
    finally:
        if builder is not None:
            try:
                builder.Destroy()
            except Exception:
                pass

    return {
        "joint": str(getattr(joint, "Name", "") or ""),
        "type": member,
        "link1": str(getattr(first, "Name", "")),
        "link2": str(getattr(second, "Name", "")),
        "joints_total": len(list(manager.Joints)),
    }


def _motion_frame_values(origin, axis):
    """Pure validation; never create NX geometry for invalid input."""
    import math
    from nx_mcp.runtime import NXToolError
    def triple(value, default):
        value = default if value is None else value
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            raise NXToolError("NX_INVALID_ARGUMENT", "Motion frame requires three finite coordinates.")
        try:
            if any(isinstance(item, bool) for item in value):
                raise ValueError("Boolean coordinate")
            numbers = tuple(float(item) for item in value)
        except (TypeError, ValueError, OverflowError):
            raise NXToolError("NX_INVALID_ARGUMENT", "Motion frame requires three finite coordinates.")
        if not all(math.isfinite(item) for item in numbers):
            raise NXToolError("NX_INVALID_ARGUMENT", "Motion frame requires three finite coordinates.")
        return numbers
    position = triple(origin, (0., 0., 0.))
    vector = triple(axis, (0., 0., 1.))
    if max(abs(item) for item in vector) == 0.:
        raise NXToolError("NX_INVALID_ARGUMENT", "Motion axis must be nonzero.")
    return position, vector


def _motion_frame(self, part, origin, axis):
    """把 (x,y,z) 元组变成 NX 的 Point 与 Direction。"""
    position, vector = _motion_frame_values(origin, axis)
    point3d = self.nxopen.Point3d(float(position[0]), float(position[1]), float(position[2]))
    vector3d = self.nxopen.Vector3d(float(vector[0]), float(vector[1]), float(vector[2]))
    point = part.Points.CreatePoint(point3d)
    direction = part.Directions.CreateDirection(
        point3d, vector3d, self.nxopen.SmartObject.UpdateOption.WithinModeling
    )
    return point, direction


def _pick_link(links, selector):
    """按序号（1 起）或名字挑一个连杆。"""
    from nx_mcp.runtime import NXToolError
    if isinstance(selector, bool):
        raise NXToolError("NX_INVALID_ARGUMENT", "A link selector cannot be boolean.")
    if isinstance(selector, int) or (
        isinstance(selector, str) and selector.isdigit()
    ):
        index = int(selector) - 1
        if index < 0 or index >= len(links):
            raise NXToolError("NX_INVALID_ARGUMENT", "link index %r out of range 1..%d" % (selector, len(links)))
        return links[index]
    if not isinstance(selector, str) or not selector.strip():
        raise NXToolError("NX_INVALID_ARGUMENT", "Supply a link index or nonempty name.")
    matches = [link for link in links if str(getattr(link, "Name", "")) == selector]
    if len(matches) != 1:
        raise NXToolError("NX_INVALID_ARGUMENT", "Link name must resolve uniquely: %r" % selector)
    return matches[0]


def _nx_motion_driver(self, joint=1, value="360", name=None):
    """给运动副加驱动。

    Args:
        joint: 关节序号（1 起）或关节名。
        value: 位移表达式。注意 1872 里**只能用常量**，写 time 会报
            "指定的表达式变量不存在。"
    """
    from nx_mcp.runtime import NXToolError

    MT = _motion_import(self)
    master, sim_part, component = _motion_parts(self)
    manager = sim_part.MotionManager

    joints = list(manager.Joints)
    if not joints:
        raise NXToolError("NX_MOTION_NOT_READY", "Create a joint before adding a driver.")
    target = _pick_link(joints, joint)

    builder = None
    try:
        builder = manager.JointDrivers.CreateJointDriverBuilder(MT.JointDriver.Null)
        builder.Name = str(name) if name else "Driver%02d" % (
            len(list(manager.JointDrivers)) + 1
        )
        builder.Joint.Value = target
        builder.DriverMultiOperations.MotionEulerAngle1.DisplacementExpression.RightHandSide = str(
            value
        )
        driver = builder.Commit()
    except NXToolError:
        raise
    except Exception as error:
        raise NXToolError("NX_MOTION_FAILED", "Create driver failed: %s" % (error,))
    finally:
        if builder is not None:
            try:
                builder.Destroy()
            except Exception:
                pass

    return {
        "driver": str(getattr(driver, "Name", "") or ""),
        "joint": str(getattr(target, "Name", "") or ""),
        "value": str(value),
        "drivers_total": len(list(manager.JointDrivers)),
    }


def _motion_result_snapshot(sim_path):
    """Snapshot only regular result files next to the simulation; no recursion."""
    from pathlib import Path
    path = Path(sim_path)
    if not sim_path or not path.is_absolute():
        return {}
    prefix = path.stem + "-"
    results = {}
    for entry in path.parent.iterdir():
        if entry.name.startswith(prefix) and entry.suffix.lower() in (".mres", ".minp", ".minf") and entry.is_file():
            stat = entry.stat()
            results[str(entry)] = (stat.st_size, stat.st_mtime_ns)
    return results


def _motion_steps(steps):
    from nx_mcp.runtime import NXToolError
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
        raise NXToolError("NX_INVALID_ARGUMENT", "steps must be a positive integer.")
    return steps


def _nx_motion_solve(self, steps=100, solution_type="normal", analysis_type="dynamic"):
    """建解算方案并立即求解。

    Returns:
        含 mres 结果文件路径的字典（成功求解才会生成）。
    """
    from nx_mcp.runtime import NXToolError

    steps = _motion_steps(steps)
    if str(solution_type).lower() != "normal":
        raise NXToolError("NX_CAPABILITY_UNAVAILABLE", "Only normal-run solutions are supported by this execution path.")
    MT = _motion_import(self)
    master, sim_part, component = _motion_parts(self)
    manager = sim_part.MotionManager

    if not list(manager.Links):
        raise NXToolError("NX_MOTION_NOT_READY", "No link in the simulation.")

    sim_path = str(getattr(sim_part, "FullPath", ""))
    try:
        before = _motion_result_snapshot(sim_path)
    except OSError as error:
        raise NXToolError("NX_MOTION_FAILED", "Cannot snapshot result directory before solving: %s" % error)
    builder = None
    try:
        builder = manager.MotionSolutions.CreateSolutionBuilder(MT.MotionSolution.Null)
        builder.SolutionType = getattr(builder.SolutionTypes, str(solution_type).capitalize())
        builder.AnalysisType = getattr(builder.AnalysisTypes, str(analysis_type).capitalize())
        builder.Step = int(steps)
        solution = builder.Commit()
    except NXToolError:
        raise
    except Exception as error:
        raise NXToolError("NX_MOTION_FAILED", "Create solution failed: %s" % (error,))
    finally:
        if builder is not None:
            try:
                builder.Destroy()
            except Exception:
                pass

    try:
        # NX1872 postprocessing/solver state follows the active solution, not
        # necessarily the Python receiver. Never rely on builder side effects.
        manager.MotionSolutions.SetActiveSolution(solution)
        active = manager.MotionSolutions.GetActiveSolution()
        if active is None or int(active.Tag) != int(solution.Tag):
            raise RuntimeError("Requested motion solution did not become active")
        solution.SolveNormalRunSolution()
    except Exception as error:
        raise NXToolError(
            "NX_MOTION_SOLVE_FAILED", "Solver reported: %s" % (error,)
        )

    state = _motion(self)
    state["solution"] = solution

    results = []
    inspection_error = None
    try:
        after = _motion_result_snapshot(sim_path)
        results = sorted(path for path, stamp in after.items()
                         if stamp[0] > 0 and before.get(path) != stamp)
    except OSError as error:
        inspection_error = str(error)
    from pathlib import Path
    expected_name = (Path(sim_path).stem + "-" + str(solution.Name) + ".mres").lower()
    verified = any(Path(path).name.lower() == expected_name for path in results)

    return {
        "solution": str(getattr(solution, "Name", "") or ""),
        "type": str(solution_type),
        "analysis": str(analysis_type),
        "steps": int(steps),
        "solved": verified,
        "solver_returned": True,
        "result_verified": verified,
        "verification_scope": "active_solution_matching_new_or_changed_nonempty_mres; numerical_accuracy_not_checked",
        "verification_error": inspection_error,
        "result_files": results,
        "sim_path": sim_path,
    }


def _nx_motion_status(self):
    """列出当前仿真的连杆 / 运动副 / 驱动 / 解算方案。"""
    from nx_mcp.runtime import NXToolError

    state = _motion(self)
    sim_part = state.get("sim_part")
    if sim_part is None:
        return {"ready": False, "message": "No motion simulation in this session."}

    try:
        _motion_parts(self)
    except NXToolError as error:
        return {"ready": False, "message": str(error), "references_expired": True}
    manager = sim_part.MotionManager
    links = list(manager.Links)
    joints = list(manager.Joints)
    drivers = list(manager.JointDrivers)
    solutions = list(manager.MotionSolutions)

    def names(items):
        out = []
        for item in items:
            try:
                out.append(str(item.Name))
            except Exception:
                out.append("")
        return out

    return {
        "ready": True,
        "sim": state.get("sim_name"),
        "sim_part": str(sim_part.Name),
        "master": str(getattr(state.get("master"), "Name", "")),
        "links": names(links),
        "joints": names(joints),
        "drivers": names(drivers),
        "solutions": names(solutions),
        "counts": {
            "links": len(links),
            "joints": len(joints),
            "drivers": len(drivers),
            "solutions": len(solutions),
        },
    }


def _nx_motion_preflight(self):
    """Inventory prerequisites for a driven sorter; no solve or model mutation."""
    from nx_mcp.runtime import NXToolError
    try:
        master, sim_part, component = _motion_parts(self)
    except NXToolError as error:
        return {"ready_for_driven_run": False, "blockers": [str(error)],
                "scope": "structural_prerequisites_only", "solver_verified": False}
    manager = sim_part.MotionManager
    groups = {"links": list(manager.Links), "joints": list(manager.Joints),
              "drivers": list(manager.JointDrivers)}
    blockers, unknown = [], []
    for key, minimum in (("links", 2), ("joints", 1), ("drivers", 1)):
        if len(groups[key]) < minimum:
            blockers.append("Need at least %d %s for this driven-run check." % (minimum, key))
    duplicates = {}
    for key, items in groups.items():
        names = [str(item.Name) for item in items]
        duplicates[key] = sorted({name for name in names if names.count(name) > 1})
        if duplicates[key]:
            blockers.append("Ambiguous names in %s." % key)
    fixed = []
    for link in groups['links']:
        try:
            fixed.append(bool(link.Fixed))
        except Exception:
            unknown.append("Fixed state unavailable for link %s." % link.Name)
    if fixed and len(fixed) == len(groups['links']):
        if not any(fixed):
            blockers.append("No fixed link found for the grounded-sorter check.")
        if all(fixed):
            blockers.append("All links are fixed; no moving link remains.")
    return {"ready_for_driven_run": not blockers and not unknown,
            "blockers": blockers, "unknown": unknown, "duplicate_names": duplicates,
            "counts": {key: len(items) for key, items in groups.items()},
            "scope": "structural_prerequisites_for_grounded_driven_sorter_only",
            "solver_verified": False,
            "not_checked": ["license_checkout", "degrees_of_freedom", "contact_and_friction",
                            "driver_law", "mass_and_inertia", "numerical_accuracy"]}


def _nx_sorting_cycle_plan(self, belt_speed_mm_s=500.0, package_length_mm=200.0,
                           gap_mm=300.0, sensor_distance_mm=1000.0,
                           stroke_mm=150.0, extend_speed_mm_s=500.0,
                           return_speed_mm_s=500.0, latency_s=0.05,
                           hold_s=0.1, package_count=5):
    """Ideal constant-speed centre-trigger schedule; does not touch an NX model."""
    import math
    from nx_mcp.runtime import NXToolError
    raw = (belt_speed_mm_s, package_length_mm, gap_mm, sensor_distance_mm,
           stroke_mm, extend_speed_mm_s, return_speed_mm_s, latency_s, hold_s)
    try:
        if any(isinstance(value, bool) for value in raw):
            raise ValueError("Boolean parameter")
        speed, length, gap, distance, stroke, extend_speed, return_speed, latency, hold = [float(value) for value in raw]
    except (TypeError, ValueError, OverflowError):
        raise NXToolError("NX_INVALID_ARGUMENT", "Sorting parameters must be finite numbers in mm and seconds.")
    if not all(math.isfinite(value) for value in (speed, length, gap, distance, stroke, extend_speed, return_speed, latency, hold)):
        raise NXToolError("NX_INVALID_ARGUMENT", "Sorting parameters must be finite.")
    if min(speed, length, stroke, extend_speed, return_speed) <= 0 or min(gap, distance, latency, hold) < 0:
        raise NXToolError("NX_INVALID_ARGUMENT", "Speeds, package length and stroke must be positive; other values nonnegative.")
    if isinstance(package_count, bool) or not isinstance(package_count, int) or not 1 <= package_count <= 1000:
        raise NXToolError("NX_INVALID_ARGUMENT", "package_count must be an integer in 1..1000.")
    interval = (length + gap)/speed
    extend = stroke/extend_speed
    retract = stroke/return_speed
    cycle = latency + extend + hold + retract
    centre_travel = (distance + length/2.)/speed
    lead_margin = centre_travel - latency - extend
    recovery_margin = interval - cycle
    quantities = (interval, extend, retract, cycle, centre_travel, lead_margin, recovery_margin,
                  speed*cycle, package_count*interval)
    if not all(math.isfinite(value) for value in quantities) or interval <= 0 or cycle <= 0:
        raise NXToolError("NX_INVALID_ARGUMENT", "Parameters exceed the supported numerical range.")
    rate = 60./interval
    capacity = 60./cycle
    if not math.isfinite(rate) or not math.isfinite(capacity) or not math.isfinite(package_count*interval+centre_travel+hold+retract):
        raise NXToolError("NX_INVALID_ARGUMENT", "Schedule exceeds the supported numerical range.")
    warnings = []
    if lead_margin < 0:
        warnings.append("Sensor lead is too short to finish extension at the package centre arrival.")
    if recovery_margin < 0:
        warnings.append("Pusher cannot return home before the next command in an all-packages diversion run.")
    schedule = []
    for index in range(package_count):
        sensor = index*interval
        centre = sensor + centre_travel
        schedule.append({"package": index+1, "sensor_front_time_s": sensor,
                         "command_time_s": sensor+lead_margin,
                         "extension_start_time_s": centre-extend,
                         "full_extension_time_s": centre,
                         "return_start_time_s": centre+hold,
                         "home_time_s": centre+hold+retract})
    return {"scope": "ideal_constant_speed_timing_only_not_NX_motion_simulation",
            "timing_feasible": not warnings, "warnings": warnings,
            "arrival_interval_s": interval, "pusher_cycle_s": cycle,
            "sensor_lead_margin_s": lead_margin, "recovery_margin_s": recovery_margin,
            "minimum_gap_mm": max(0., speed*cycle-length),
            "minimum_sensor_distance_mm": max(0., speed*(latency+extend)-length/2.),
            "input_rate_per_min": rate, "ideal_pusher_capacity_per_min": capacity,
            "schedule": schedule,
            "assumptions": ["identical packages, edge-to-edge gap, every package diverted",
                            "sensor observes front edge; full extension at centre arrival",
                            "instant speed changes; no acceleration, friction, impact or contact model"],
            "physical_sorting_verified": False}


def _nx_roller_conveyor_plan(self, roller_diameter_mm=50.0, surface_speed_mm_s=500.0,
                              duration_s=2.0, reduction_ratio=10.0,
                              transmission="chain", sample_count=5):
    """Ideal parallel-Y roller rotation and no-slip package-X trajectory."""
    import math
    from nx_mcp.runtime import NXToolError
    directions = {"direct": 1, "chain": 1, "open_belt": 1,
                  "external_gear_pair": -1, "crossed_belt": -1}
    if not isinstance(transmission, str) or transmission not in directions:
        raise NXToolError("NX_INVALID_ARGUMENT", "Unknown single-stage transmission type.")
    raw = (roller_diameter_mm, surface_speed_mm_s, duration_s, reduction_ratio)
    try:
        if any(isinstance(value, bool) for value in raw):
            raise ValueError("Boolean parameter")
        diameter, speed, duration, ratio = [float(value) for value in raw]
    except (TypeError, ValueError, OverflowError):
        raise NXToolError("NX_INVALID_ARGUMENT", "Roller parameters must be finite numbers.")
    if not all(math.isfinite(value) for value in (diameter, speed, duration, ratio)) or min(diameter, duration, ratio) <= 0:
        raise NXToolError("NX_INVALID_ARGUMENT", "Diameter, duration and reduction ratio must be positive and finite.")
    if isinstance(sample_count, bool) or not isinstance(sample_count, int) or not 2 <= sample_count <= 1000:
        raise NXToolError("NX_INVALID_ARGUMENT", "sample_count must be an integer in 2..1000.")
    if transmission == "direct" and ratio != 1.:
        raise NXToolError("NX_INVALID_ARGUMENT", "Direct coupling requires reduction_ratio=1.")
    omega = speed/diameter*2.
    roller_rpm = omega*60./(2.*math.pi)
    motor_rpm = roller_rpm*ratio*directions[transmission]
    angle = omega*duration*180./math.pi
    distance = speed*duration
    if not all(math.isfinite(value) for value in (omega, roller_rpm, motor_rpm, angle, distance)):
        raise NXToolError("NX_INVALID_ARGUMENT", "Roller plan exceeds the supported numerical range.")
    samples = []
    for index in range(sample_count):
        fraction = index/float(sample_count-1)
        samples.append({"time_s": duration*fraction,
                        "roller_angle_deg": angle*fraction,
                        "package_x_mm": distance*fraction})
    return {"scope": "ideal_kinematics_only_not_NX_motion_simulation",
            "roller_rpm": roller_rpm, "roller_angular_speed_rad_s": omega,
            "motor_rpm": motor_rpm, "reduction_ratio_abs_motor_over_roller": ratio,
            "transmission": transmission, "rotation_sign_motor_relative_to_roller": directions[transmission],
            "surface_speed_mm_s": speed, "travel_mm": distance, "samples": samples,
            "coordinate_convention": "parallel axes +Y; top contact +Z; positive angular velocity produces +X surface velocity",
            "assumptions": ["constant speed; identical roller diameter; no slip",
                            "ratio includes total speed reduction; transmission sets net direction only",
                            "direct transmission requires reduction_ratio=1 for literal direct coupling",
                            "package position starts at X=0; imposed trajectory, not friction-driven result"],
            "physical_conveying_verified": False,
            "not_checked": ["drive_torque", "traction", "roller_spacing", "contact", "acceleration"]}


# ---------------------------------------------------------------- 几何扩展工具
#
# 以下全部来自 2026-11-02 六轮后台探针实测（workspace/reducer_v1/bg/j_probe_feat*.py
# + 结果 JSON probe_feat*_result.json），每个调用都跑通过或明确知道失败原因。
# 纯函数放模块层（不依赖 executor），便于后台 journal 直接导入做批量验证。

def _v3(seq, default):
    """把 (x,y,z) 参数洗成 list[float]×3。"""
    if not seq:
        return [float(v) for v in default]
    if len(seq) != 3:
        raise ValueError("expected 3 numbers, got %r" % (seq,))
    return [float(v) for v in seq]


def _ufsession():
    """后台/桥内通用: 取 UFSession (NX 侧有缓存, 开销可忽略)。"""
    import NXOpen.UF

    return NXOpen.UF.UFSession.GetUFSession()


def _geom_datum_plane(S, P, UFS, origin=(0.0, 0.0, 0.0), normal=(0.0, 0.0, 1.0)):
    """建基准面 (点+法向)。实测: DatumPlaneBuilder.SetPointAndDirection 必须传
    智能对象 Point/Direction, 传 Point3d/Vector3d 报 'Expecting NXOpen.Point'。"""
    o = _v3(origin, (0.0, 0.0, 0.0))
    n = _v3(normal, (0.0, 0.0, 1.0))
    pt = P.Points.CreatePoint(NXOpen.Point3d(o[0], o[1], o[2]))
    dr = P.Directions.CreateDirection(
        NXOpen.Point3d(o[0], o[1], o[2]), NXOpen.Vector3d(n[0], n[1], n[2]),
        NXOpen.SmartObject.UpdateOption.WithinModeling)
    b = P.Features.CreateDatumPlaneBuilder(NXOpen.Features.DatumPlaneFeature.Null)
    try:
        b.SetPointAndDirection(pt, dr)
        feat = b.Commit()
    finally:
        try:
            b.Destroy()
        except Exception:
            pass
    entities = []
    try:
        entities = [int(e.Tag) for e in feat.GetEntities()]
    except Exception:
        pass
    return {"feature_tag": int(feat.Tag), "datum_tags": entities}


def _geom_trim(S, P, UFS, body_tag, tool_tag, keep="back"):
    """用基准面/片体裁掉实体一侧。实测 UF.Modeling.TrimBody(body, tool, sign):
    第 3 参必须是 int; 实体工具报 'Unable to create tool body' → 只收基准面/片体。
    sign=0 保留工具法向的背面 (法向 +Z 时保 z 小的一侧), sign=1 反之。"""
    sign = 0 if str(keep) != "front" else 1
    UFS.Modeling.TrimBody(int(body_tag), int(tool_tag), sign)
    bb = [float(v) for v in UFS.ModlGeneral.AskBoundingBox(int(body_tag))]
    return {"body_tag": int(body_tag), "keep": str(keep),
            "bounding_box": [round(v, 3) for v in bb]}


def _geom_min_distance(S, P, UFS, tag1, tag2):
    """两对象最小距离。实测 6 参: AskMinimumDist(t1, t2, 1, [0]*3, 1, [0]*3)
    → (dist, point1[3], point2[3])。3 参重载不存在。"""
    res = UFS.Modeling.AskMinimumDist(int(tag1), int(tag2), 1, [0.0] * 3, 1, [0.0] * 3)
    dist = float(res[0])
    p1 = [round(float(v), 3) for v in res[1]]
    p2 = [round(float(v), 3) for v in res[2]]
    return {"distance": round(dist, 6), "point1": p1, "point2": p2}


def _geom_interference(S, P, UFS, tag1, tag2):
    """两实体干涉检查。实测 UF.Modeling.CheckInterference 绑定损坏 (第 3 参要
    'List of unsigned int' 尺寸=tag 值, 无法用)。改用 IntersectBodies(tag1, tag2):
    重叠 → 返回 (1, [交体 tag]); 分离 → 抛 'completely outside'。
    交体必须 DeleteFeature(list) 清掉, 否则留在零件里。"""
    body1, body2 = int(tag1), int(tag2)
    feature_tags = []
    try:
        res = UFS.Modeling.IntersectBodies(body1, body2)
        interferes = True
        try:
            tags = list(res[1]) if isinstance(res, (tuple, list)) and len(res) > 1 else []
        except Exception:
            tags = []
        volume_mm3 = None
        if tags:
            feature_tags = [int(t) for t in tags]
            try:
                r = UFS.Modeling.AskMassProps3d([feature_tags[0]], 1, 1, 3, 1.0, 1, [0.0] * 11)
                volume_mm3 = round(float(r[0][1]) * 1000.0, 3)
            except Exception:
                pass
        return {"interferes": True, "overlap_volume_mm3": volume_mm3,
                "bodies": [body1, body2]}
    except Exception as error:
        message = str(error)
        if "outside" in message.lower():
            return {"interferes": False, "bodies": [body1, body2],
                    "detail": "no overlap (bodies are disjoint)"}
        raise
    finally:
        if feature_tags:
            try:
                UFS.Modeling.DeleteFeature(feature_tags)
            except Exception:
                pass


def _geom_delete_face(S, P, UFS, face_tags, heal=True):
    """删除面 (同步建模)。实测: FaceCollector 是 ScCollector, 没有 .Add/.AddRules,
    必须 ScCollectors.CreateCollector 式的 ReplaceRules([CreateRuleFaceDumb(faces)], False)。
    面选错会报 'remaining faces cannot close' — 属正常语义错误, 原样抛回。"""
    faces = []
    all_faces = {}
    for body in P.Bodies:
        for face in body.GetFaces():
            all_faces[int(face.Tag)] = face
    for t in face_tags:
        face = all_faces.get(int(t))
        if face is None:
            raise ValueError("face tag %s not found in work part" % (t,))
        faces.append(face)
    if not faces:
        raise ValueError("no faces given")
    b = P.Features.CreateDeleteFaceBuilder(NXOpen.Features.Feature.Null)
    try:
        rule = P.ScRuleFactory.CreateRuleFaceDumb(faces)
        b.FaceCollector.ReplaceRules([rule], False)
        try:
            b.Heal = bool(heal)
        except Exception:
            pass
        feat = b.Commit()
        return {"deleted_faces": len(faces), "feature_tag": int(feat.Tag) if feat else None}
    finally:
        try:
            b.Destroy()
        except Exception:
            pass


def _geom_move_face(S, P, UFS, face_tags, from_point, to_point):
    """移动面 (同步建模)。实测: MoveFaceBuilder.Distance 只读, 不能用方向+距离;
    走 Type=TranslateBetweenTwoPoints + FromPoint/ToPoint。collector 同 delete_face。"""
    faces = []
    all_faces = {}
    for body in P.Bodies:
        for face in body.GetFaces():
            all_faces[int(face.Tag)] = face
    for t in face_tags:
        face = all_faces.get(int(t))
        if face is None:
            raise ValueError("face tag %s not found in work part" % (t,))
        faces.append(face)
    f0 = _v3(from_point, (0.0, 0.0, 0.0))
    t0 = _v3(to_point, (0.0, 0.0, 0.0))
    b = P.Features.CreateMoveFaceBuilder(NXOpen.Features.MoveObject.Null)
    try:
        rule = P.ScRuleFactory.CreateRuleFaceDumb(faces)
        b.MoveFaceCollector.ReplaceRules([rule], False)
        b.Type = b.Types.TranslateBetweenTwoPoints
        b.FromPoint = P.Points.CreatePoint(NXOpen.Point3d(f0[0], f0[1], f0[2]))
        b.ToPoint = P.Points.CreatePoint(NXOpen.Point3d(t0[0], t0[1], t0[2]))
        feat = b.Commit()
        return {"moved_faces": len(faces), "feature_tag": int(feat.Tag) if feat else None}
    finally:
        try:
            b.Destroy()
        except Exception:
            pass


def _geom_mirror_body(S, P, UFS, body_tag, plane_tag=None,
                      plane_origin=None, plane_normal=None):
    """镜像实体。实测 UFS.Modeling.CreateMirrorBody(body_tag, plane_tag) 可用
    (MirrorBodyBuilder.Plane.SetValue 各种重载都失败, 别走 builder)。
    注意: 返回值是**特征 tag** 不是 body tag → 用 Bodies 前后差集找新体。"""
    if plane_tag is None:
        datum = _geom_datum_plane(S, P, UFS, plane_origin or (0.0, 0.0, 0.0),
                                  plane_normal or (0.0, 0.0, 1.0))
        plane_tag = datum["datum_tags"][0]
    before = set(int(b.Tag) for b in P.Bodies)
    UFS.Modeling.CreateMirrorBody(int(body_tag), int(plane_tag))
    new_tags = [int(b.Tag) for b in P.Bodies if int(b.Tag) not in before]
    if not new_tags:
        raise RuntimeError("mirror produced no new body")
    bb = [float(v) for v in UFS.ModlGeneral.AskBoundingBox(new_tags[0])]
    return {"mirrored_body_tag": new_tags[0], "new_body_count": len(new_tags),
            "bounding_box": [round(v, 3) for v in bb],
            "plane_tag": int(plane_tag)}


def _geom_helix(S, P, UFS, pitch=5.0, diameter=10.0, turns=4.0):
    """螺旋线 (弹簧/螺纹扫掠引导线)。实测 HelixBuilder:
    Type=AlongVector(默认Z向), LengthMethod=Turns, **NumberOfTurns 是可写字符串
    属性** (默认 "20.000000"; float 赋值报 'Expecting Unicode str');
    PitchLaw.Value / SizeLaw.Value 是表达式字符串赋值, SizeOption=Diameter。
    螺旋线在当前 WCS 原点沿 Z 生成。"""
    b = P.Features.CreateHelixBuilder(NXOpen.Features.Helix.Null)
    try:
        b.Type = b.Types.AlongVector
        b.LengthMethod = b.LengthMethods.Turns
        b.PitchLaw.Value.RightHandSide = str(float(pitch))
        b.SizeOption = b.SizeOptions.Diameter
        b.SizeLaw.Value.RightHandSide = str(float(diameter))
        turns_used = None
        try:
            b.NumberOfTurns = str(float(turns))
            turns_used = float(turns)
        except Exception:
            pass
        feat = b.Commit()
        tags = []
        try:
            tags = [int(e.Tag) for e in feat.GetEntities()]
        except Exception:
            pass
        bb = [float(v) for v in UFS.ModlGeneral.AskBoundingBox(tags[0])] if tags else []
        result = {"feature_tag": int(feat.Tag), "curve_tags": tags,
                  "pitch": float(pitch), "diameter": float(diameter),
                  "bounding_box": [round(v, 3) for v in bb] if bb else None}
        if turns_used is not None:
            result["turns"] = turns_used
        return result
    finally:
        try:
            b.Destroy()
        except Exception:
            pass


def _geom_expressions(S, P, UFS, action="list", name=None, value=None):
    """参数表达式。UF 路线 (实测参数个数): CreateExp(expr_str) 1 参,
    EvalExp(name) 1 参, EditExp(expr_str) 1 参。
    list: AskExpsOfPart 返回 (数量, [tag...]), 逐 tag 用 AskExpTagValue 取值;
    名字优先走 ExpressionCollection.GetVisibleExpressions。"""
    action = str(action).lower()
    if action == "list":
        entries = []
        try:
            for expr in P.Expressions.GetVisibleExpressions():
                try:
                    entries.append({"name": str(expr.Name), "value": str(expr.Value)})
                except Exception:
                    continue
        except Exception:
            pass
        if not entries:
            try:
                res = UFS.ModlGeneral.AskExpsOfPart(P.Tag)
                tags = []
                if isinstance(res, (tuple, list)) and len(res) == 2:
                    try:
                        import ast
                        tags = list(ast.literal_eval(str(res[1])))
                    except Exception:
                        tags = []
                for t in tags[:100]:
                    try:
                        entries.append({"tag": int(t),
                                        "value": str(UFS.ModlGeneral.AskExpTagValue(int(t)))})
                    except Exception:
                        continue
            except Exception:
                pass
        return {"expressions": entries[:200], "count": len(entries)}
    if action == "create":
        UFS.ModlGeneral.CreateExp("%s=%s" % (name, value))
        return {"name": str(name), "value": str(UFS.ModlGeneral.EvalExp(str(name)))}
    if action == "edit":
        UFS.ModlGeneral.EditExp("%s=%s" % (name, value))
        return {"name": str(name), "value": str(UFS.ModlGeneral.EvalExp(str(name)))}
    if action == "eval":
        return {"name": str(name), "value": str(UFS.ModlGeneral.EvalExp(str(name)))}
    raise ValueError("action must be list/create/edit/eval")


def _geom_delete_body(S, P, UFS, body_tags):
    """删除实体。DeleteBodyBuilder.BodyToDelete 在此绑定里返回 None (无法加对象),
    走特征删除: AskBodyFeats 找体所属特征 → DeleteFeature(list)。"""
    wanted = set(int(t) for t in body_tags)
    feature_tags = []
    for body in list(P.Bodies):
        if int(body.Tag) not in wanted:
            continue
        try:
            feats = UFS.Modeling.AskBodyFeats(int(body.Tag))
        except Exception:
            feats = []
        if feats:
            try:
                feature_tags.extend(int(t) for t in feats)
            except TypeError:
                feature_tags.append(int(feats))
    if not feature_tags:
        # 兜底: 直接删对象列表形态的特征 (体可能是未依附特征的基础体)
        raise ValueError("no owning features found for tags %s" % (sorted(wanted),))
    UFS.Modeling.DeleteFeature(feature_tags)
    remaining = set(int(b.Tag) for b in P.Bodies)
    deleted = sorted(wanted - remaining)
    return {"deleted_body_tags": deleted, "deleted_features": feature_tags}


def _assembly_add(session, host, part_path, name=None):
    """NX1872: retain the actual returned prototype and explicitly restore host."""
    import NXOpen
    from nx_mcp.runtime import NXToolError

    if name is not None:
        if not isinstance(name, str) or not name.strip() or "\x00" in name:
            raise NXToolError("NX_INVALID_ARGUMENT", "Component name must be nonempty without NUL.")
        root = host.ComponentAssembly.RootComponent
        children = list(root.GetChildren()) if root else []
        if any(str(child.Name).lower() == name.lower() for child in children):
            raise NXToolError("NX_INVALID_ARGUMENT", "Component name already exists among direct children.")
    target = next((p for p in session.Parts
                   if str(p.FullPath).lower() == str(part_path).lower()), None)
    try:
        if target is None:
            target, load = session.Parts.OpenBaseDisplay(str(part_path))
            if load:
                load.Dispose()
    finally:
        status, load = session.Parts.SetDisplay(host, False, False)
        if load:
            load.Dispose()
        session.Parts.SetWork(host)
    if target is None or target.Tag == host.Tag:
        raise NXToolError("NX_INVALID_ARGUMENT", "A component must be a different loaded part.")
    matrix = NXOpen.Matrix3x3()
    matrix.Xx = matrix.Yy = matrix.Zz = 1.0
    added = host.ComponentAssembly.AddComponents(
        [target], NXOpen.Point3d(0.0, 0.0, 0.0), matrix, -1, "Entire Part", 1, False)
    if not added or len(added) != 1:
        raise NXToolError("NX_OPERATION_FAILED", "Expected one new component; no successful addition verified.")
    component = added[0]
    if name:
        component.SetName(str(name))
    root = host.ComponentAssembly.RootComponent
    if root is None or not any(c.Tag == component.Tag for c in root.GetChildren()):
        raise NXToolError("NX_OPERATION_FAILED", "New component was not found under the requested host.")
    return {"status": "success", "message": "Added and verified one component.",
            "data": {"component": str(component.Name), "part_path": str(part_path), "added": 1}}


def _nx_add_component(self, part_path, name=None):
    params = _secure_path_params("nx_add_component", {"part_path": part_path}, self.workspace)
    return _assembly_add(self.session, self._work_part(), params["part_path"], name)


def _nx_reposition_component(self, component, dx=0.0, dy=0.0, dz=0.0,
                             rx=0.0, ry=0.0, rz=0.0):
    """Reject ambiguous direct-child references before invoking NX movement."""
    import math
    import NXOpen
    from nx_mcp.runtime import NXToolError
    if not isinstance(component, str) or not component.strip() or "\x00" in component:
        raise NXToolError("NX_INVALID_ARGUMENT", "Supply a nonempty component name without NUL.")
    values = (dx, dy, dz, rx, ry, rz)
    if any(isinstance(value, bool) for value in values):
        raise NXToolError("NX_INVALID_ARGUMENT", "Movement values must be finite numbers.")
    try:
        dx, dy, dz, rx, ry, rz = [float(value) for value in values]
    except (TypeError, ValueError, OverflowError):
        raise NXToolError("NX_INVALID_ARGUMENT", "Movement values must be finite numbers.")
    if not all(math.isfinite(value) for value in (dx, dy, dz, rx, ry, rz)):
        raise NXToolError("NX_INVALID_ARGUMENT", "Movement values must be finite numbers.")
    assembly = self._work_part().ComponentAssembly
    root = assembly.RootComponent
    matches = [child for child in (root.GetChildren() if root else [])
               if str(child.Name).lower() == component.lower()]
    if not matches:
        raise NXToolError("NX_NOT_FOUND", "Component not found among direct children.")
    if len(matches) != 1:
        raise NXToolError("NX_INVALID_ARGUMENT", "Component name is ambiguous among direct children.")
    cx, sx = math.cos(math.radians(rx)), math.sin(math.radians(rx))
    cy, sy = math.cos(math.radians(ry)), math.sin(math.radians(ry))
    cz, sz = math.cos(math.radians(rz)), math.sin(math.radians(rz))
    rotation = NXOpen.Matrix3x3()
    rotation.Xx, rotation.Xy, rotation.Xz = cy*cz, sx*sy*cz-cx*sz, cx*sy*cz+sx*sz
    rotation.Yx, rotation.Yy, rotation.Yz = cy*sz, sx*sy*sz+cx*cz, cx*sy*sz-sx*cz
    rotation.Zx, rotation.Zy, rotation.Zz = -sy, sx*cy, cx*cy
    assembly.MoveComponent(matches[0], NXOpen.Vector3d(dx, dy, dz), rotation)
    return {"status": "success", "message": "Moved uniquely resolved component.",
            "data": {"component": component, "translation": [dx, dy, dz],
                     "rotation": [rx, ry, rz]}}


def _assembly_mate(session, part, component, mate_type, references=None, offset=0.0):
    """Limited planar touch. References: COMPONENT:face:PROTOTYPE_FACE_TAG."""
    import math
    import NXOpen
    import NXOpen.Positioning
    from nx_mcp.runtime import NXToolError

    def invalid(message):
        raise NXToolError("NX_INVALID_ARGUMENT", message)
    if str(mate_type).lower() != "touch":
        raise NXToolError("NX_CAPABILITY_UNAVAILABLE", "Only planar touch is currently verified.")
    try:
        numeric_offset = float(offset)
    except (TypeError, ValueError):
        invalid("Offset must be a finite number.")
    if not math.isfinite(numeric_offset):
        invalid("Offset must be a finite number.")
    if numeric_offset != 0.0:
        raise NXToolError("NX_CAPABILITY_UNAVAILABLE", "Only zero-offset touch is currently verified.")
    if not isinstance(references, (list, tuple)) or len(references) != 2:
        invalid("Supply two references: COMPONENT:face:PROTOTYPE_FACE_TAG; moving component second.")
    root = part.ComponentAssembly.RootComponent
    children = list(root.GetChildren()) if root else []
    resolved = []
    for reference in references:
        fields = str(reference).rsplit(":", 2)
        if len(fields) != 3 or fields[1] != "face" or not fields[2].isdigit():
            invalid("Invalid reference format; expected COMPONENT:face:PROTOTYPE_FACE_TAG.")
        matches = [c for c in children if str(c.Name).lower() == fields[0].lower()]
        if len(matches) != 1:
            invalid("Reference component must resolve uniquely among direct children.")
        child = matches[0]
        faces = [f for b in child.Prototype.Bodies for f in b.GetFaces()
                 if str(f.Tag) == fields[2]]
        if len(faces) != 1:
            invalid("Face tag is stale or does not belong to the component prototype.")
        if _ufsession().Modeling.AskFaceData(faces[0].Tag)[0] != 22:
            raise NXToolError("NX_CAPABILITY_UNAVAILABLE", "Only planar face references are verified.")
        occurrence = child.FindOccurrence(faces[0])
        if occurrence is None:
            invalid("Face occurrence is unavailable.")
        resolved.append((child, occurrence))
    if resolved[0][0].Tag == resolved[1][0].Tag:
        invalid("References must belong to different component instances.")
    if str(resolved[1][0].Name).lower() != str(component).lower():
        invalid("The second reference must belong to the requested moving component.")
    mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Invisible, "MCP planar touch")
    positioner = part.ComponentAssembly.Positioner
    begun = False
    try:
        try:
            positioner.ClearNetwork()
            positioner.BeginAssemblyConstraints()
            begun = True
            network = positioner.EstablishNetwork()
            network.MoveObjectsState = True
            network.SetMovingGroup([resolved[1][0]])
            network.NonMovingGroupGrounded = True
            constraint = positioner.CreateConstraint(True)
            constraint.ConstraintType = NXOpen.Positioning.Constraint.Type.Touch
            constraint.ConstraintAlignment = NXOpen.Positioning.Constraint.Alignment.ContraAlign
            for child, face in resolved:
                constraint.CreateConstraintReference(child, face, False, False)
            network.Solve()
            network.ApplyToModel()
            status = constraint.GetConstraintStatus()
            if str(status) != str(NXOpen.Positioning.Constraint.SolverStatus.Solved):
                raise NXToolError("NX_OPERATION_FAILED", "Constraint did not solve: %s" % status)
            data = {"component": str(component), "mate_type": "touch", "offset": 0.0,
                    "references": list(references), "solver_status": "Solved",
                    "constraint_tag": str(constraint.Tag),
                    "scope": "planar_touch_only; in-plane_degrees_of_freedom_remain"}
        finally:
            if begun:
                try:
                    positioner.ClearNetwork()
                finally:
                    positioner.EndAssemblyConstraints()
    except Exception:
        session.UndoToMark(mark, None)
        raise
    finally:
        session.DeleteUndoMark(mark, None)
    return {"status": "success", "message": "Planar touch solved.", "data": data}


def _nx_mate_component(self, component, mate_type, references=None, offset=0.0):
    return _assembly_mate(self.session, self._work_part(), component, mate_type, references, offset)


def _drawing_sheet(session, part, name="MCP_SHEET_1", size="A4", projection="first", scale=1.0, model_view="Top"):
    import math
    import NXOpen
    import NXOpen.Drawings
    from nx_mcp.runtime import NXToolError
    sizes = {"A0": (1189.0, 841.0), "A1": (841.0, 594.0),
             "A2": (594.0, 420.0), "A3": (420.0, 297.0), "A4": (297.0, 210.0)}
    if not isinstance(name, str) or not name.strip() or "\x00" in name:
        raise NXToolError("NX_INVALID_ARGUMENT", "Sheet name must be nonempty without NUL.")
    if size not in sizes or projection not in ("first", "third"):
        raise NXToolError("NX_INVALID_ARGUMENT", "Unsupported sheet size or projection.")
    try:
        scale = float(scale)
    except (TypeError, ValueError):
        raise NXToolError("NX_INVALID_ARGUMENT", "Scale must be positive and finite.")
    if not math.isfinite(scale) or scale <= 0:
        raise NXToolError("NX_INVALID_ARGUMENT", "Scale must be positive and finite.")
    if any(str(s.Name).lower() == name.lower() for s in part.DrawingSheets):
        raise NXToolError("NX_INVALID_ARGUMENT", "Sheet name already exists.")
    if not list(part.Bodies):
        raise NXToolError("NX_INVALID_ARGUMENT", "This drawing route requires work-part geometry.")
    try:
        selected = part.ModelingViews.FindObject(model_view)
    except Exception:
        raise NXToolError("NX_INVALID_ARGUMENT", "Model view not found.")
    mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Invisible, "MCP drawing sheet")
    try:
        builder = part.DrawingSheets.DrawingSheetBuilder(NXOpen.Drawings.DrawingSheet.Null)
        try:
            builder.Name = name
            builder.Option = NXOpen.Drawings.DrawingSheetBuilder.SheetOption.CustomSize
            builder.Units = NXOpen.Drawings.DrawingSheetBuilder.SheetUnits.Metric
            builder.Length, builder.Height = sizes[size]
            builder.ScaleNumerator, builder.ScaleDenominator = scale, 1.0
            angles = NXOpen.Drawings.DrawingSheetBuilder.SheetProjectionAngle
            builder.ProjectionAngle = angles.First if projection == "first" else angles.Third
            builder.AutoStartViewCreation = False
            sheet = builder.Commit()
        finally:
            builder.Destroy()
        sheet.Open()
        base = part.DraftingViews.CreateBaseViewBuilder(NXOpen.Drawings.BaseView.Null)
        try:
            base.SelectModelView.SelectedView = selected
            base.Scale.Numerator, base.Scale.Denominator = scale, 1.0
            width, height = sizes[size]
            base.Placement.Placement.SetValue(NXOpen.Point.Null, NXOpen.View.Null,
                                               NXOpen.Point3d(width/2.0, height/2.0, 0.0))
            view = base.Commit()
        finally:
            base.Destroy()
        result = {"message": "Created sheet %s and base view %s" % (sheet.Name, view.Name)}
    except Exception:
        session.UndoToMark(mark, None)
        raise
    finally:
        session.DeleteUndoMark(mark, None)
    return result


def _nx_create_drawing_sheet(self, name="MCP_SHEET_1", size="A4", projection="first", scale=1.0, model_view="Top"):
    return _drawing_sheet(self.session, self._work_part(), name, size, projection, scale, model_view)


def _geom_tree(self, max_depth=8):
    """装配组件树 (实测: RootComponent.GetChildren() 递归可行, sorting 总装 25 组件)。"""
    part = self._work_part()

    def walk(component, depth, acc, count):
        if depth > max_depth or count[0] > 500:
            return
        try:
            children = list(component.GetChildren())
        except Exception:
            children = []
        for child in children:
            count[0] += 1
            entry = {
                "name": str(getattr(child, "Name", "") or ""),
                "display_name": str(getattr(child, "DisplayName", "") or ""),
                "depth": depth,
            }
            try:
                proto = child.Prototype
                if proto is not None:
                    entry["part_path"] = str(getattr(proto, "FullPath", "") or "")
            except Exception:
                pass
            acc.append(entry)
            walk(child, depth + 1, acc, count)

    acc = []
    count = [0]
    walk(part.ComponentAssembly.RootComponent, 0, acc, count)
    return {"part": str(part.Name), "components": count[0], "tree": acc}


def _nx_set_face_color(self, color=1, face_tags=None):
    """给面上色。实测 (probe1): DisplayModification 传 face 列表只改面颜色,
    body.Color 不变 — 与 nx_set_color 正好互补。"""
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        color_value = int(color)
    except (TypeError, ValueError):
        raise NXToolError("NX_INVALID_ARGUMENT", "color must be an integer in 1..216")
    if color_value < _COLOR_MIN or color_value > _COLOR_MAX:
        raise NXToolError("NX_INVALID_ARGUMENT", "color must be in %d..%d" % (_COLOR_MIN, _COLOR_MAX))
    wanted = set(int(t) for t in (face_tags or []))
    if not wanted:
        raise NXToolError("NX_INVALID_ARGUMENT", "face_tags is required (ints from nx_list_faces)")
    targets = []
    for body in part.Bodies:
        for face in body.GetFaces():
            if int(face.Tag) in wanted:
                targets.append(face)
    if not targets:
        raise NXToolError("NX_NO_TARGET", "None of the face tags exist in the work part.")
    modification = None
    try:
        modification = self.session.DisplayManager.NewDisplayModification()
        modification.ApplyToAllFaces = False
        modification.NewColor = color_value
        modification.Apply(targets)
    finally:
        if modification is not None:
            try:
                modification.Dispose()
            except Exception:
                pass
    observed = []
    for face in targets:
        try:
            observed.append(int(face.Color))
        except Exception:
            pass
    return {"colored": len(targets), "color": color_value,
            "colors_after": observed[:20]}


# ---- executor 包装: 负责对象解析, 纯函数负责几何 ----

def _nx_datum_plane(self, origin=None, normal=None):
    from nx_mcp.runtime import NXToolError
    part = self._work_part()
    try:
        return _geom_datum_plane(self.session, part, _ufsession(),
                                 origin or (0.0, 0.0, 0.0), normal or (0.0, 0.0, 1.0))
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "datum plane failed: %s" % (error,))


def _nx_trim(self, body_tag=None, tool_tag=None, keep="back"):
    from nx_mcp.runtime import NXToolError
    if body_tag is None or tool_tag is None:
        raise NXToolError("NX_INVALID_ARGUMENT", "body_tag and tool_tag are required (tool = datum plane or sheet body)")
    part = self._work_part()
    try:
        return _geom_trim(self.session, part, _ufsession(), int(body_tag), int(tool_tag), keep)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "trim failed: %s" % (error,))


def _nx_min_distance(self, tag1=None, tag2=None):
    from nx_mcp.runtime import NXToolError
    if tag1 is None or tag2 is None:
        raise NXToolError("NX_INVALID_ARGUMENT", "tag1 and tag2 are required (body/face/edge tags)")
    part = self._work_part()
    try:
        return _geom_min_distance(self.session, part, _ufsession(), int(tag1), int(tag2))
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "min distance failed: %s" % (error,))


def _assembly_interference(session, part, body1, body2):
    """Temporary solid analysis, always undo generated geometry before returning."""
    import NXOpen
    import NXOpen.GeometricAnalysis
    from nx_mcp.runtime import NXToolError
    mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Invisible, "MCP interference analysis")
    checker = None
    try:
        checker = part.AnalysisManager.CreateSimpleInterferenceObject()
        checker.InterferenceType = NXOpen.GeometricAnalysis.SimpleInterference.InterferenceMethod.InterferenceSolid
        checker.FirstBody.Value = body1
        checker.SecondBody.Value = body2
        status = checker.PerformCheck()
        enum = NXOpen.GeometricAnalysis.SimpleInterference.Result
        states = {str(enum.NoInterference): "separated",
                  str(enum.OnlyEdgesOrFacesInterfere): "touching",
                  str(enum.InterferenceExists): "overlapping"}
        state = states.get(str(status))
        if state is None:
            raise NXToolError("NX_OPERATION_FAILED", "Interference analysis could not complete.")
        result = {"interferes": state == "overlapping", "contact_state": state,
                  "overlap_volume_mm3": None, "bodies": [int(body1.Tag), int(body2.Tag)],
                  "scope": "one_body_pair; volume_not_measured"}
    finally:
        try:
            if checker is not None:
                checker.Destroy()
        finally:
            try:
                session.UndoToMark(mark, None)
            finally:
                session.DeleteUndoMark(mark, None)
    return result


def _nx_interference(self, tag1=None, tag2=None):
    from nx_mcp.runtime import NXToolError
    if tag1 is None or tag2 is None:
        raise NXToolError("NX_INVALID_ARGUMENT", "tag1 and tag2 are required (solid body tags)")
    part = self._work_part()
    try:
        wanted = [int(tag1), int(tag2)]
        if wanted[0] == wanted[1]:
            raise NXToolError("NX_INVALID_ARGUMENT", "Two different bodies are required.")
        bodies = {int(b.Tag): b for b in part.Bodies}
        root = part.ComponentAssembly.RootComponent
        for child in (root.GetChildren() if root else []):
            for prototype in child.Prototype.Bodies:
                occurrence = child.FindOccurrence(prototype)
                if occurrence is not None:
                    bodies[int(occurrence.Tag)] = occurrence
        if any(tag not in bodies for tag in wanted):
            raise NXToolError("NX_INVALID_ARGUMENT", "Body tag must belong to work part or a direct component occurrence.")
        return _assembly_interference(self.session, part, bodies[wanted[0]], bodies[wanted[1]])
    except NXToolError:
        raise
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "interference check failed: %s" % (error,))


def _nx_delete_face(self, face_tags=None, heal=True):
    from nx_mcp.runtime import NXToolError
    if not face_tags:
        raise NXToolError("NX_INVALID_ARGUMENT", "face_tags (list of ints) is required")
    part = self._work_part()
    try:
        return _geom_delete_face(self.session, part, _ufsession(), face_tags, heal)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "delete face failed: %s" % (error,))


def _nx_move_face(self, face_tags=None, from_point=None, to_point=None):
    from nx_mcp.runtime import NXToolError
    if not face_tags or from_point is None or to_point is None:
        raise NXToolError("NX_INVALID_ARGUMENT", "face_tags, from_point and to_point are required")
    part = self._work_part()
    try:
        return _geom_move_face(self.session, part, _ufsession(), face_tags, from_point, to_point)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "move face failed: %s" % (error,))


def _nx_mirror_body(self, body_tag=None, plane_tag=None, plane_origin=None, plane_normal=None):
    from nx_mcp.runtime import NXToolError
    if body_tag is None:
        raise NXToolError("NX_INVALID_ARGUMENT", "body_tag is required")
    part = self._work_part()
    try:
        return _geom_mirror_body(self.session, part, _ufsession(), int(body_tag),
                                 plane_tag, plane_origin, plane_normal)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "mirror body failed: %s" % (error,))


def _nx_helix(self, pitch=5.0, diameter=10.0, turns=4.0):
    from nx_mcp.runtime import NXToolError
    part = self._work_part()
    try:
        return _geom_helix(self.session, part, _ufsession(), pitch, diameter, turns)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "helix failed: %s" % (error,))


def _nx_expressions(self, action="list", name=None, value=None):
    from nx_mcp.runtime import NXToolError
    part = self._work_part()
    try:
        return _geom_expressions(self.session, part, _ufsession(), action, name, value)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "expression failed: %s" % (error,))


def _nx_delete_body(self, body_tags=None):
    from nx_mcp.runtime import NXToolError
    if not body_tags:
        raise NXToolError("NX_INVALID_ARGUMENT", "body_tags (list of ints) is required")
    part = self._work_part()
    try:
        return _geom_delete_body(self.session, part, _ufsession(), body_tags)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "delete body failed: %s" % (error,))


def _nx_tree(self, max_depth=8):
    from nx_mcp.runtime import NXToolError
    try:
        return _geom_tree(self, max_depth)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "component tree failed: %s" % (error,))


# ---- nx_gui_script: GUI 会话内任意脚本 (实时桥专用兜底) ----

def _safe_json(value):
    """把 result 洗成 JSON 可序列化; 不认识的类型 repr 之。"""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): _safe_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_safe_json(v) for v in value]
    return repr(value)


def _gui_script_env(S, P, UFS):
    """nx_gui_script 的执行命名空间。P 可为 None (无工作零件时也能跑)。"""
    import NXOpen.UF as _UF

    scope = {
        "__name__": "__nx_gui_script__",
        "NXOpen": NXOpen,
        "UF": _UF,
        "session": S,
        "part": P,
        "ufs": UFS,
        "p3": NXOpen.Point3d,
        "v3": NXOpen.Vector3d,
        "result": {},  # 用户代码往里塞返回值
    }

    def _bodies(target=None):
        part = target or P
        if part is None:
            return []
        return list(part.Bodies)

    def _find_body(ident, target=None):
        """按 tag / JournalIdentifier 找体。找不到返回 None。"""
        part = target or P
        if part is None:
            return None
        text = str(ident)
        for body in part.Bodies:
            if str(body.Tag) == text:
                return body
            try:
                if body.JournalIdentifier == text:
                    return body
            except Exception:
                pass
        if text.isdigit():
            tag = int(text)
            for body in part.Bodies:
                if int(body.Tag) == tag:
                    return body
        return None

    def _screenshot(path, fit=True):
        """GUI 截图 (PNG)。批处理/后台会话里 CreateImage 会 memory access
        violation —— 这是设计上只在 GUI 桥里用的原因, 后台报错如实抛回。"""
        if fit:
            try:
                view = S.Parts.Work.ModelingViews.WorkView
                UFS.View.FitView(view.Tag, 0.9)
            except Exception:
                pass
        UFS.Disp.CreateImage(str(path), UFS.Disp.ImageFormat.PNG,
                             UFS.Disp.BackgroundColor.WHITE)
        return str(path)

    scope["bodies"] = _bodies
    scope["find_body"] = _find_body
    scope["screenshot"] = _screenshot
    return scope


def _gui_script_run(S, P, UFS, code):
    """执行用户代码: 捕获 stdout、返回值 (result) 和异常 (ok=False)。
    用户代码异常不会炸桥 —— 全部转成结构化错误返回。"""
    import contextlib
    import io
    import traceback

    if not str(code or "").strip():
        return {"ok": False, "error": "ValueError: code is required",
                "stdout": "", "result": {}}
    scope = _gui_script_env(S, P, UFS)
    out = io.StringIO()
    payload = {"ok": True, "stdout": "", "result": {}}
    try:
        with contextlib.redirect_stdout(out):
            exec(compile(str(code), "<nx_gui_script>", "exec"), scope)
        payload["stdout"] = out.getvalue()
        payload["result"] = _safe_json(scope.get("result", {}))
    except Exception as error:
        payload["ok"] = False
        payload["stdout"] = out.getvalue()
        payload["error"] = "%s: %s" % (type(error).__name__, error)
        payload["traceback"] = traceback.format_exc()
    return payload


def _nx_gui_script(self, code=None):
    from nx_mcp.runtime import NXToolError
    if not str(code or "").strip():
        raise NXToolError("NX_INVALID_ARGUMENT", "code (Python source) is required")
    part = None
    try:
        part = self._work_part()
    except Exception:
        part = None  # 没有工作零件也允许跑 (环境查询/截图类脚本)
    return _gui_script_run(self.session, part, _ufsession(), code)


def _script_job_path(self, run_id):
    import re
    from nx_mcp.runtime import NXToolError
    if not isinstance(run_id, str) or not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise NXToolError("NX_INVALID_ARGUMENT", "run_id must be 32 lowercase hexadecimal characters.")
    return self.workspace.ensure_inside(self.workspace.root / "script_runs" / (run_id + ".json"))


def _script_session_snapshot(self):
    def describe(part):
        return None if part is None else {"tag": str(part.Tag), "name": str(part.Name),
            "path": str(part.FullPath), "bodies": len(list(part.Bodies)),
            "features": len(list(part.Features))}
    return {"work": describe(self.session.Parts.Work),
            "display": describe(self.session.Parts.Display)}


def _nx_script_report(self, run_id):
    import json
    from nx_mcp.runtime import NXToolError
    path = _script_job_path(self, run_id)
    if not path.exists():
        raise NXToolError("NX_NOT_FOUND", "Script run not found.")
    return json.loads(path.read_text(encoding="utf-8"))


def _nx_script_execute(self, code, run_id=None, expected_work_part_tag=None):
    """Tracked arbitrary NX Python with caller assertions; no automatic rollback."""
    import contextlib
    import hashlib
    import io
    import json
    import time
    import traceback
    import uuid
    from nx_mcp.runtime import NXToolError
    if not isinstance(code, str) or not code.strip():
        raise NXToolError("NX_INVALID_ARGUMENT", "Python source code is required.")
    run_id = uuid.uuid4().hex if run_id is None else run_id
    path = _script_job_path(self, run_id)
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    if path.exists():
        previous = _nx_script_report(self, run_id)
        if previous.get("source_sha256") != digest or previous.get("expected_work_part_tag") != expected_work_part_tag:
            raise NXToolError("NX_INVALID_ARGUMENT", "run_id already belongs to a different request.")
        return previous  # Never rerun failed, completed or interrupted jobs.
    before = _script_session_snapshot(self)
    original_part_ids = {self._part_id(part) for part in self.session.Parts}
    current_tag = before["work"]["tag"] if before["work"] else None
    if expected_work_part_tag is not None and expected_work_part_tag != current_tag:
        raise NXToolError("NX_INVALID_ARGUMENT", "Work part changed; inspect the session before executing.")
    report = {"run_id": run_id, "source_sha256": digest,
              "expected_work_part_tag": expected_work_part_tag,
              "status": "running", "execution_succeeded": False, "verified": False,
              "before": before, "checks": [], "started_unix_s": time.time(),
              "recovery": "caller_managed; no automatic undo, file cleanup or part restoration",
              "verification_scope": "caller_assertions_only_not_independent_physical_validation"}
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
    except FileExistsError:
        raise NXToolError("NX_INVALID_ARGUMENT", "run_id is already reserved; query its report.")
    output = io.StringIO()
    def check(name, condition, details=None):
        if not isinstance(name, str) or not name.strip() or type(condition) is not bool:
            raise ValueError("check requires a nonempty name and an actual boolean")
        if any(row["name"] == name for row in report["checks"]):
            raise ValueError("check names must be unique")
        report["checks"].append({"name": name, "passed": condition,
                                  "details": _safe_json(details)})
        return condition
    try:
        compiled = compile(code, "<nx_script_%s>" % run_id, "exec")
        scope = _gui_script_env(self.session, self.session.Parts.Work, _ufsession())
        scope["check"] = check
        scope["run_id"] = run_id
        scope["motion"] = {name: getattr(self, "nx_motion_" + name)
                           for name in ("setup", "link", "joint", "driver", "solve", "status", "preflight")
                           if hasattr(self, "nx_motion_" + name)}
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            exec(compiled, scope)
        report["execution_succeeded"] = True
        report["result"] = _safe_json(scope.get("result", {}))
        checks = report["checks"]
        report["verified"] = bool(checks) and all(row["passed"] for row in checks)
        report["status"] = ("verified" if report["verified"] else
                            "verification_failed" if checks else "completed_unverified")
    except BaseException as error:
        # SystemExit must not terminate the bridge or leave a falsely successful run.
        report["status"] = "execution_failed"
        report["error"] = "%s: %s" % (type(error).__name__, error)
        report["traceback"] = traceback.format_exc()
    finally:
        report["stdout"] = output.getvalue()[-40000:]
        report["finished_unix_s"] = time.time()
        try:
            report["after"] = _script_session_snapshot(self)
        except Exception as error:
            report["snapshot_error"] = repr(error)
            report["verified"] = False
            report["status"] = "inspection_failed"
        try:
            part_ids = original_part_ids | {self._part_id(part) for part in self.session.Parts}
            for part_id in part_ids:
                self.objects.invalidate_part(part_id)
            report["object_references_invalidated"] = True
        except Exception as error:
            report["reference_invalidation_error"] = repr(error)
            report["verified"] = False
            report["status"] = "inspection_failed"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
    return report


# 名称 -> 实现。install() 会把它们绑到 executor 上并登记进 _handlers。
def _nx_counterbore_hole(self, body_id, center, hole_diameter, hole_depth,
                         counterbore_diameter, counterbore_depth, start_offset=0.0):
    return _stepped_hole(self,body_id,center,hole_diameter,hole_depth,
                         counterbore_diameter,counterbore_depth,start_offset)


def _nx_countersink_hole(self, body_id, center, hole_diameter, hole_depth,
                         countersink_diameter, countersink_angle=90.0, start_offset=0.0):
    import math
    from nx_mcp.runtime import NXToolError
    values=[hole_diameter,hole_depth,countersink_diameter,countersink_angle]
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values):
        raise NXToolError("NX_INVALID_ARGUMENT", "Countersink values must be finite numbers")
    if not 0<countersink_angle<180 or countersink_diameter<=hole_diameter:
        raise NXToolError("NX_INVALID_ARGUMENT", "Invalid countersink angle or diameter")
    depth=(countersink_diameter-hole_diameter)/2./math.tan(math.radians(countersink_angle/2.))
    return _stepped_hole(self,body_id,center,hole_diameter,hole_depth,
                         countersink_diameter,depth,start_offset,cone=True)


def _stepped_hole(self, body_id, center, hole_diameter, hole_depth,
                   counterbore_diameter, counterbore_depth, start_offset=0.0, cone=False):
    import math
    from nx_mcp.runtime import NXToolError
    values=[hole_diameter,hole_depth,counterbore_diameter,counterbore_depth,start_offset]
    if (any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values)
            or min(values[:4])<=0 or start_offset<0 or counterbore_diameter<=hole_diameter
            or counterbore_depth>=hole_depth):
        raise NXToolError("NX_INVALID_ARGUMENT", "Invalid counterbore dimensions")
    if not isinstance(center,dict) or any(not isinstance(center.get(k),(int,float))
            or isinstance(center.get(k),bool) or not math.isfinite(center[k]) for k in ('x','y')):
        raise NXToolError("NX_INVALID_ARGUMENT", "center requires finite x/y")
    part=self._work_part()
    target=self.objects.resolve(body_id,expected_kind="body",part_id=self._part_id(part))
    top=_ufsession().ModlGeneral.AskBoundingBox(target.Tag)[5]-start_offset
    tools=[]
    for index,(diameter,depth) in enumerate([(hole_diameter,hole_depth),(counterbore_diameter,counterbore_depth)]):
        before={int(b.Tag) for b in part.Bodies}
        b=(part.Features.CreateConeBuilder(NXOpen.Features.Cone.Null) if cone and index==1
           else part.Features.CreateCylinderBuilder(NXOpen.Features.Cylinder.Null))
        try:
            if cone and index==1:
                b.BaseDiameter.RightHandSide=str(hole_diameter)
                b.TopDiameter.RightHandSide=str(diameter)
            else:
                b.Diameter.RightHandSide=str(diameter)
            b.Height.RightHandSide=str(depth)
            origin=NXOpen.Point3d(float(center['x']),float(center['y']),float(top-depth))
            if cone and index==1:
                b.Axis.Point.SetCoordinates(origin)
                b.Axis.Direction=part.Directions.CreateDirection(origin,NXOpen.Vector3d(0.,0.,1.),NXOpen.SmartObject.UpdateOption.WithinModeling)
            else:
                b.Origin=origin
            b.CommitFeature()
        finally:b.Destroy()
        tools.append(next(body for body in part.Bodies if int(body.Tag) not in before))
    for operation,target_body,tool in [(NXOpen.Features.FeatureBooleanType.Unite,tools[0],tools[1]),
                                       (NXOpen.Features.FeatureBooleanType.Subtract,target,tools[0])]:
        b=part.Features.CreateBooleanBuilderUsingCollector(NXOpen.Features.BooleanFeature.Null)
        try:
            b.Operation=operation
            b.Targets.Add(target_body)
            b.Tools.Add(tool)
            feature=b.Commit()
        finally:b.Destroy()
    return {"object":self._reference(feature,"feature",part,"Counterbore"),
            "message":"Created stepped hole from bbox top Z minus start_offset toward -Z"}


def _nx_circular_pattern(self, body_id, axis, center, count, angle, reverse=False):
    import math
    from nx_mcp.runtime import NXToolError
    if (axis not in ("X","Y","Z") or isinstance(count,bool) or not isinstance(count,int)
            or not 2<=count<=1000 or isinstance(angle,bool) or not isinstance(angle,(int,float))
            or not math.isfinite(angle) or not 0<angle<=360 or not isinstance(reverse,bool)):
        raise NXToolError("NX_INVALID_ARGUMENT", "Invalid circular pattern parameters")
    if not isinstance(center,dict) or any(isinstance(center.get(k),bool)
            or not isinstance(center.get(k),(int,float)) or not math.isfinite(center[k]) for k in ('x','y','z')):
        raise NXToolError("NX_INVALID_ARGUMENT", "center requires finite x/y/z")
    part=self._work_part()
    body=self.objects.resolve(body_id,expected_kind="body",part_id=self._part_id(part))
    originals={int(b.Tag) for b in part.Bodies}
    vector={"X":(1.,0.,0.),"Y":(0.,1.,0.),"Z":(0.,0.,1.)}[axis]
    rotation_axis=part.Axes.CreateAxis(NXOpen.Point3d(*[float(center[k]) for k in ('x','y','z')]),
                                     NXOpen.Vector3d(*vector),NXOpen.SmartObject.UpdateOption.WithinModeling)
    divisor=count if abs(angle-360.)<1e-9 else count-1
    for index in range(1,count):
        builder=part.BaseFeatures.CreateMoveObjectBuilder(NXOpen.Features.MoveObject.Null)
        try:
            builder.MoveObjectResult=builder.MoveObjectResultOptions.CopyOriginal
            builder.ObjectToMoveObject.Add(body)
            motion=builder.TransformMotion
            motion.Option=motion.Options.Angle
            motion.AngularAxis=rotation_axis
            motion.Angle.RightHandSide=str(angle*index/divisor*(-1. if reverse else 1.))
            builder.Commit()
        finally:builder.Destroy()
    copied=[b for b in part.Bodies if int(b.Tag) not in originals]
    if len(copied)!=count-1:
        raise NXToolError("NX_OPERATION_FAILED", "Unexpected circular body count")
    return {"objects":[self._reference(b,"body",part,"PatternBody") for b in [body]+copied],
            "message":"Created independent circular body copies"}


def _nx_linear_pattern(self, body_id, direction, count, spacing, reverse=False):
    import math
    from nx_mcp.runtime import NXToolError
    if (direction not in ("X","Y","Z") or isinstance(count,bool) or not isinstance(count,int)
            or not 2<=count<=1000 or isinstance(spacing,bool) or not isinstance(spacing,(int,float))
            or not math.isfinite(spacing) or spacing<=0 or not isinstance(reverse,bool)):
        raise NXToolError("NX_INVALID_ARGUMENT", "Invalid linear pattern parameters")
    part=self._work_part()
    body=self.objects.resolve(body_id,expected_kind="body",part_id=self._part_id(part))
    originals={int(b.Tag) for b in part.Bodies}
    for index in range(1,count):
        builder=part.BaseFeatures.CreateMoveObjectBuilder(NXOpen.Features.MoveObject.Null)
        try:
            builder.MoveObjectResult=builder.MoveObjectResultOptions.CopyOriginal
            builder.ObjectToMoveObject.Add(body)
            motion=builder.TransformMotion
            motion.Option=motion.Options.DeltaXyz
            motion.DeltaX=0.0
            motion.DeltaY=0.0
            motion.DeltaZ=0.0
            setattr(motion,"Delta"+direction,spacing*index*(-1.0 if reverse else 1.0))
            builder.Commit()
        finally:builder.Destroy()
    copied=[b for b in part.Bodies if int(b.Tag) not in originals]
    if len(copied)!=count-1:
        raise NXToolError("NX_OPERATION_FAILED", "Unexpected copied body count")
    return {"objects":[self._reference(b,"body",part,"PatternBody") for b in [body]+copied],
            "message":"Created independent linear body copies"}


def _nx_shell(self, body_id, thickness, remove_face_index, inward=True):
    import math
    from nx_mcp.runtime import NXToolError
    if (isinstance(thickness,bool) or not isinstance(thickness,(int,float))
            or not math.isfinite(thickness) or thickness<=0):
        raise NXToolError("NX_INVALID_ARGUMENT", "thickness must be finite and positive")
    if not isinstance(inward,bool) or isinstance(remove_face_index,bool) or not isinstance(remove_face_index,int):
        raise NXToolError("NX_INVALID_ARGUMENT", "Invalid inward or remove_face_index")
    part=self._work_part()
    body=self.objects.resolve(body_id,expected_kind="body",part_id=self._part_id(part))
    if not 0<=remove_face_index<len(list(body.GetFaces())):
        raise NXToolError("NX_INVALID_ARGUMENT", "remove_face_index is outside the body's face list")
    raise NXToolError("NX_CAPABILITY_UNAVAILABLE",
                      "NX 1872 Python opening-shell path is not available: RemovedFacesCollector is None. "
                      "nx_legacy_shell without remove provides closed hollowing only; "
                      "it does not implement this opening-shell contract.")


def _nx_set_attribute(self, name, value):
    from nx_mcp.runtime import NXToolError
    if not isinstance(name,str) or not name.strip() or "\x00" in name:
        raise NXToolError("NX_INVALID_ARGUMENT", "Attribute name must be a nonempty string without NUL")
    if not isinstance(value,str) or "\x00" in value:
        raise NXToolError("NX_INVALID_ARGUMENT", "Attribute value must be a string without NUL")
    self._work_part().SetUserAttribute(name,-1,value,NXOpen.Update.Option.Now)
    return {"message":"Set string attribute: %s" % name}


def _nx_list_attributes(self):
    attributes = []
    # NX1872 may return (None,) when the part has no user attributes.
    for attr in (self._work_part().GetUserAttributes() or ()):
        if attr is None:
            continue
        row = {"title": attr.Title, "type": str(attr.Type),
               "index": attr.ArrayElementIndex}
        for field in ("StringValue", "IntegerValue", "RealValue", "BooleanValue"):
            try:
                row[field] = getattr(attr, field)
            except Exception:
                pass
        attributes.append(row)
    return {"message": "Read %d user attributes" % len(attributes),
            "attributes": attributes}


def _nx_capabilities(self):
    import ast
    from pathlib import Path
    package = Path(__file__).resolve().parents[2] / "third_party/nx12bridge/src/nx_mcp"
    declared = set()
    for filename in ("certified.py", "ext_tools.py", "legacy_tools.py"):
        tree = ast.parse((package / filename).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                       and d.func.attr == "tool" for d in node.decorator_list):
                    declared.add(node.name)
    registered = set(self._handlers)
    import json
    evidence = {}
    reports = package.parents[3] / "workspace/reducer_v1/bg"
    for report in sorted(reports.glob("selftest_*.json")):
        try:
            rows = json.loads(report.read_text(encoding="utf-8"))
            for row in rows:
                if row.get("status") in ("PASS", "FAIL"):
                    evidence[row["method"]] = {
                        "status": row["status"], "report": str(report),
                        "scope": "historical_call_only_not_current_source_validation"}
        except (ValueError, TypeError, KeyError):
            continue
    # Curated evidence supplements old selftests without treating registration as proof.
    manifest = package.parents[3] / "docs/verification-evidence.json"
    channel_evidence = {"background": [], "desktop_gui": []}
    evidence_errors = []
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8"))
        root = package.parents[3].resolve()
        workspace = (root / "workspace").resolve()
        for entry in entries:
            try:
                path = (root / entry["report"]).resolve()
                if workspace not in path.parents:
                    raise ValueError("Evidence must be inside workspace")
                data = json.loads(path.read_text(encoding="utf-8"))
                if any(key in data for key in ("error", "restore_error", "execution_error")):
                    raise ValueError("Report contains an error key")
                for key, expected in entry["requirements"].items():
                    value = data
                    for field in key.split("."):
                        value = value[field]
                    if value != expected:
                        raise ValueError("Evidence requirement failed: " + key)
                record = {"status": "PASS", "report": str(path), "scope": entry["scope"],
                          "freshness": "historical_only_not_current_source_or_session"}
                for name in entry.get("tools", []):
                    evidence[name] = record
                for channel in entry.get("channels", []):
                    if channel in channel_evidence:
                        channel_evidence[channel].append(record)
            except (OSError, ValueError, TypeError, KeyError) as error:
                evidence_errors.append(str(error))
    except FileNotFoundError:
        # Historical evidence is optional in a clean source checkout.
        pass
    except (OSError, ValueError, TypeError) as error:
        evidence_errors.append(str(error))
    return {"channel": "realtime_bridge", "nx_version": self.nx_version,
            "tools": [{"name": name, "declared": name in declared,
                       "handler_registered": name in registered,
                       "verification": evidence.get(name, {"status": "unverified"})}
                      for name in sorted(declared | registered)],
            "note": "Registration is not execution evidence; see timestamped selftest reports.",
            "other_channels": {key: "historical_evidence_available" if rows else "not_probed"
                               for key, rows in channel_evidence.items()},
            "channel_evidence": channel_evidence, "evidence_errors": evidence_errors,
            "known_limits":{"nx_shell":"registered refusal only; opening-shell unavailable in tested NX1872 Python path"}}


def _nx_screenshot(self, path):
    destination = self.workspace.ensure_inside(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    scope = _gui_script_env(self.session, self._work_part(), _ufsession())
    return {"path": scope["screenshot"](str(destination))}


def _topology_query(self, body_id, collection, kind):
    part = self._work_part()
    body = self.objects.resolve(
        body_id, expected_kind="body", part_id=self._part_id(part))
    items = []
    for index, obj in enumerate(getattr(body, collection)()):
        ref = self._reference(obj, kind, part, kind.title())
        box = list(_ufsession().ModlGeneral.AskBoundingBox(obj.Tag))
        row = {"index": index, "tag": str(obj.Tag), "object": ref,
               "bbox": box, "bbox_center": [(box[i]+box[i+3])/2.0 for i in range(3)],
               "bbox_size": [box[i+3]-box[i] for i in range(3)],
               "type_code": str(obj.SolidFaceType if kind == "face" else obj.SolidEdgeType)}
        if kind == "edge":
            row["length"] = obj.GetLength()
            vertices = obj.GetVertices()
            row["vertices"] = [[p.X,p.Y,p.Z] for p in vertices]
        else:
            data = _ufsession().Modeling.AskFaceData(obj.Tag)
            row["surface_type"] = data[0]
            row["surface_point"] = list(data[1])
            row["surface_direction"] = list(data[2])
            row["normal_sense"] = data[6]
            row["planar_normal"] = ([v*data[6] for v in data[2]] if data[0]==22 else None)
            row["radius"] = data[4] if data[0] in (16,17,18,19) else None
            row["direction_semantics"] = "normal_for_plane_axis_for_cylinder_cone_torus"
        items.append(row)
    return {kind + "s": items, "body_id": body_id, "count": len(items)}


def _nx_list_faces(self, body_id):
    return _topology_query(self, body_id, "GetFaces", "face")


def _nx_list_edges(self, body_id):
    return _topology_query(self, body_id, "GetEdges", "edge")


def _invalidate_registry_ids(self, object_ids):
    invalid = set(object_ids)
    for object_id in invalid:
        self._objects.pop(object_id, None)
        self._stale_ids.add(object_id)
    self._identities = {key:value for key,value in self._identities.items() if value not in invalid}


def _nx_unite(self, target_body_id, tool_body_ids):
    from nx_mcp.runtime import NXToolError
    part = self._work_part()
    if (not tool_body_ids or target_body_id in tool_body_ids
            or len(set(tool_body_ids)) != len(tool_body_ids)):
        raise NXToolError("NX_INVALID_ARGUMENT", "Provide distinct tool bodies excluding target")
    target = self.objects.resolve(target_body_id,expected_kind="body",part_id=self._part_id(part))
    tools = [self.objects.resolve(i,expected_kind="body",part_id=self._part_id(part)) for i in tool_body_ids]
    builder = part.Features.CreateBooleanBuilderUsingCollector(NXOpen.Features.BooleanFeature.Null)
    try:
        builder.Operation = NXOpen.Features.FeatureBooleanType.Unite
        builder.Targets.Add(target)
        for tool in tools:
            builder.Tools.Add(tool)
        builder.Commit()
    finally:
        builder.Destroy()
    self.objects.invalidate_ids(tool_body_ids)
    return {"object":self._reference(target,"body",part,"Body"),"message":"United tool bodies"}


def _nx_mirror(self, body_id, plane, offset=0.0):
    import math
    from nx_mcp.runtime import NXToolError
    if plane not in ("XY","XZ","YZ") or not math.isfinite(offset):
        raise NXToolError("NX_INVALID_ARGUMENT", "Invalid mirror plane or offset")
    part = self._work_part()
    body = self.objects.resolve(body_id,expected_kind="body",part_id=self._part_id(part))
    normal = {"XY":(0.,0.,1.),"XZ":(0.,1.,0.),"YZ":(1.,0.,0.)}[plane]
    origin = [v*offset for v in normal]
    result = _geom_mirror_body(self.session,part,_ufsession(),body.Tag,
                               plane_origin=origin,plane_normal=normal)
    mirrored = next(b for b in part.Bodies if int(b.Tag)==result["mirrored_body_tag"])
    return {"object":self._reference(mirrored,"body",part,"MirroredBody"),"message":"Created independent mirrored body"}


def _nx_feature_health(self):
    items = []
    for feature in self._work_part().Features:
        items.append({"tag":str(feature.Tag),"name":feature.Name,
                      "errors":list(feature.GetFeatureErrorMessages()),
                      "warnings":list(feature.GetFeatureWarningMessages()),
                      "suppressed":feature.Suppressed})
    return {"features":items,"error_count":sum(len(f["errors"]) for f in items),
            "warning_count":sum(len(f["warnings"]) for f in items),
            "scope":"NX_reported_feature_messages_not_full_model_validity"}


def _nx_check_body(self, body_id, expected_volume=None, tolerance=0.001):
    import math
    from nx_mcp.runtime import NXToolError
    if (not isinstance(tolerance, (int,float)) or isinstance(tolerance,bool)
            or not math.isfinite(tolerance) or tolerance < 0):
        raise NXToolError("NX_INVALID_ARGUMENT", "tolerance must be finite and nonnegative")
    if expected_volume is not None and (isinstance(expected_volume,bool)
            or not isinstance(expected_volume,(int,float)) or not math.isfinite(expected_volume)
            or expected_volume < 0):
        raise NXToolError("NX_INVALID_ARGUMENT", "expected_volume must be finite and nonnegative")
    part = self._work_part()
    if str(part.PartUnits) != str(NXOpen.BasePart.Units.Millimeters):
        raise NXToolError("NX_INVALID_ARGUMENT", "Body check currently requires millimeter parts")
    body = self.objects.resolve(body_id, expected_kind="body", part_id=self._part_id(part))
    uf = _ufsession()
    box = list(uf.ModlGeneral.AskBoundingBox(body.Tag))
    mass = uf.Modeling.AskMassProps3d([body.Tag],1,1,3,1.0,1,[0.0]*11)
    volume = float(mass[0][1])*1000.0
    return {"volume_mm3":volume,"area_mm2":float(mass[0][0])*100.0,
            "bbox_mm":box,"size_mm":[box[i+3]-box[i] for i in range(3)],
            "face_count":len(list(body.GetFaces())),"edge_count":len(list(body.GetEdges())),
            "expected_volume_mm3":expected_volume,
            "volume_matches":None if expected_volume is None else abs(volume-expected_volume)<=tolerance,
            "scope":"mass_and_bounds_only_not_feature_health"}


def _nx_select_topology(self, body_id, kind="face", axis="z", position=None,
                        tolerance=0.001, length=None, surface_kind=None, direction=None):
    import math
    from nx_mcp.runtime import NXToolError
    if kind not in ("face", "edge") or axis not in ("x", "y", "z"):
        raise NXToolError("NX_INVALID_ARGUMENT", "kind must be face/edge; axis must be x/y/z")
    values = [tolerance] + ([position] if position is not None else []) + ([length] if length is not None else [])
    if any(isinstance(v, bool) or not isinstance(v, (int,float)) or not math.isfinite(v) for v in values):
        raise NXToolError("NX_INVALID_ARGUMENT", "Filters must be finite numbers")
    if tolerance < 0 or (length is not None and (kind != "edge" or length < 0)):
        raise NXToolError("NX_INVALID_ARGUMENT", "Invalid tolerance or edge length filter")
    if surface_kind not in (None,"plane","cylinder"):
        raise NXToolError("NX_INVALID_ARGUMENT", "surface_kind must be plane/cylinder")
    if direction not in (None,"x","y","z","+x","-x","+y","-y","+z","-z"):
        raise NXToolError("NX_INVALID_ARGUMENT", "Invalid direction")
    if (surface_kind is not None or direction is not None) and kind != "face":
        raise NXToolError("NX_INVALID_ARGUMENT", "Surface/direction filters require faces")
    def surface_matches(row):
        code = row.get("surface_type")
        if surface_kind is not None and code != {"plane":22,"cylinder":16}[surface_kind]:
            return False
        if direction is None:
            return True
        # Planar face normal is oriented; cylinder axis sign is arbitrary.
        if code not in (22,16) or (code==16 and direction.startswith(("+","-"))):
            return False
        vector = row["planar_normal"] if code==22 else row["surface_direction"]
        norm = math.sqrt(sum(v*v for v in vector))
        if norm == 0:
            return False
        component = vector[("x","y","z").index(direction[-1])]/norm
        target = -1.0 if direction.startswith("-") else 1.0
        return abs((abs(component) if len(direction)==1 else component)-target)<=1e-6
    result = _topology_query(self, body_id, "GetFaces" if kind == "face" else "GetEdges", kind)
    index = ("x","y","z").index(axis)
    selected = [r for r in result[kind+"s"]
                if (position is None or abs(r["bbox_center"][index]-position)<=tolerance)
                and (length is None or abs(r["length"]-length)<=tolerance)
                and surface_matches(r)]
    return {"items": selected, "count": len(selected), "kind": kind,
            "position_semantics": "bounding_box_center_not_surface_centroid", "units": "part_units",
            "direction_semantics":"signed_planar_normal_unsigned_cylinder_axis_cosine_tolerance_1e-6"}


# ------------------------------------------------------------------ 草图（约束+驱动尺寸）
#
# 为什么单独做一套：上游那 4 个草图工具（nx_create_sketch / nx_sketch_line /
# nx_sketch_arc / nx_finish_sketch）调的是 CreateSketchBuilder / CreateLineBuilder /
# ActiveSketch，这三个东西在 NX 1872 里根本不存在，一调必崩。这里改用 1872 实测
# 可用的裸 API：
#
#   CreateNewSketchInPlaceBuilder(NXOpen.Sketch.Null).Commit()   建草图
#   sketch.Activate(SketchViewReorient.FalseValue)              进入编辑态
#   part.Curves.CreateLine(Point3d, Point3d)                    直线（无 builder）
#   part.Curves.CreateArc(p1, p2, p3, False)                    三点弧，返回元组
#   sketch.AddGeometry(curve)                                   把曲线收进草图
#
# 约束与尺寸（2026-11-17 桥内联调全绿）：
#   * Sketch 上直接挂 Create*Constraint / Create*Dimension，没有 builder 层；
#   * 入参是 Sketch.ConstraintGeometry() / Sketch.DimensionGeometry() 造的结构体；
#   * ★★ 尺寸结构体的 View 字段必须赋 part.ModelingViews.WorkView。
#         留空时 NXOpen 的重载解析永远失败，报"没有匹配这些参数的过载"，
#         从报错完全看不出真因（这个坑花了半小时）。
#   * 驱动尺寸改值：dim.AssociatedExpression.RightHandSide = "40"
#         再 session.UpdateManager.DoUpdate(0) 才会真的重算几何。
#   * 自由度：sketch.GetStatus() -> (status, dof)；dof==0 即完全约束。
#   * 尺寸表达式名是 p0, p1, ...，与零件表达式表共享（part.Expressions 里能看到）。

_SKETCH_CONSTRAINT_POINTS = {
    "start": "StartVertex",
    "begin": "StartVertex",
    "end": "EndVertex",
    "mid": "MidVertex",
    "midpoint": "MidVertex",
    "center": "ArcCenter",
    "centre": "ArcCenter",
}

_SKETCH_DIM_ASSOC = {
    "start": "StartPoint",
    "begin": "StartPoint",
    "end": "EndPoint",
    "mid": "Midpoint",
    "midpoint": "Midpoint",
    "center": "ArcCenter",
    "centre": "ArcCenter",
}

_SKETCH_DIM_TYPES = {
    "horizontal": "HorizontalDim",
    "vertical": "VerticalDim",
    "parallel": "ParallelDim",
    "angle": "AngularDim",
    "minor_angle": "MinorAngularDim",
    "major_angle": "MajorAngularDim",
}

_SKETCH_CONSTRAINT_DOC = (
    "horizontal, vertical, fixed, constant_length (1 geometry); "
    "parallel, perpendicular, concentric, equal_radius, equal_length, collinear, "
    "coincident, midpoint, point_on_curve, tangent (2 geometries)"
)


def _pt3(value):
    """把 NXOpen 点洗成 [x, y, z]。"""
    return [round(float(value.X), 4), round(float(value.Y), 4), round(float(value.Z), 4)]


def _sketch_pick(P, name=None):
    """按名字取草图；不给名字就取最后建的那个（= 当前在画的那个）。"""
    sketches = list(P.Sketches)
    if not sketches:
        raise ValueError("work part has no sketch; call nx_sketch_new first")
    if name:
        for sketch in sketches:
            if sketch.Name == str(name):
                return sketch
        raise ValueError(
            "sketch %r not found (existing: %s)" % (name, [s.Name for s in sketches])
        )
    return sketches[-1]


def _sketch_activate(sketch):
    """进入编辑态。已经激活时 Activate 会抛错，忽略即可。

    FalseValue = 不重新定向视图：否则每加一条线视角就跳一次，连画几十条根本没法看。
    """
    try:
        sketch.Activate(NXOpen.SketchViewReorient.FalseValue)
    except Exception:
        pass


def _sketch_find_curve(sketch, ref):
    tag = int(ref.get("tag") if isinstance(ref, dict) else ref)
    for curve in sketch.GetAllGeometry():
        if int(curve.Tag) == tag:
            return curve
    raise ValueError("curve tag %d is not a member of sketch %s" % (tag, sketch.Name))


def _sketch_ref_point(ref):
    if not isinstance(ref, dict):
        return ""
    return str(ref.get("point") or "").strip().lower()


def _sketch_constraint_struct(sketch, ref):
    curve = _sketch_find_curve(sketch, ref)
    struct = NXOpen.Sketch.ConstraintGeometry()
    struct.Geometry = curve
    point = _sketch_ref_point(ref)
    if point:
        enum_name = _SKETCH_CONSTRAINT_POINTS.get(point)
        if enum_name is None:
            raise ValueError(
                "unknown point %r; use start/end/mid/center" % (point,)
            )
        struct.PointType = getattr(NXOpen.SketchConstraintPointType, enum_name)
    return struct


def _sketch_dimension_struct(sketch, ref, view):
    curve = _sketch_find_curve(sketch, ref)
    struct = NXOpen.Sketch.DimensionGeometry()
    struct.Geometry = curve
    point = _sketch_ref_point(ref)
    assoc = _SKETCH_DIM_ASSOC.get(point, "NotSet") if point else "NotSet"
    struct.AssocType = getattr(NXOpen.SketchAssocType, assoc)
    struct.View = view
    return struct


def _sketch_help(point):
    helper = NXOpen.Sketch.ConstraintGeometryHelp()
    helper.Type = NXOpen.SketchConstraintGeometryHelpType.Point
    helper.Point = NXOpen.Point3d(float(point[0]), float(point[1]), 0.0)
    return helper


def _sketch_curve_points(curve):
    """曲线上可用于"相切辅助点"的候选坐标（相切约束靠它选解）。"""
    points = []
    for attribute in ("StartPoint", "EndPoint"):
        try:
            points.append(_pt3(getattr(curve, attribute))[:2])
        except Exception:
            continue
    try:
        center = curve.CenterPoint
        points.append([float(center.X), float(center.Y)])
    except Exception:
        pass
    return points


def _sketch_update(S):
    """跑一次模型更新，否则 GetStatus() 的 dof 是上一次评估留下的缓存值。"""
    try:
        mark = S.SetUndoMark(NXOpen.Session.MarkVisibility.Invisible, "nx_sketch")
    except Exception:
        mark = 0
    S.UpdateManager.DoUpdate(mark)


def _sketch_state(sketch, update=False, S=None):
    if update and S is not None:
        try:
            _sketch_update(S)
        except Exception:
            pass
    dof = None
    try:
        state = sketch.GetStatus()
        dof = int(state[1])
    except Exception:
        pass
    return {"dof": dof, "fully_constrained": dof == 0 if dof is not None else None}


def _sketch_summary(sketch, extra=None, update=False, S=None):
    out = {"sketch": sketch.Name, "tag": int(sketch.Tag)}
    if extra:
        out.update(extra)
    out.update(_sketch_state(sketch, update, S))
    return out


def _sketch_new(S, P):
    # 本机 NX 默认开着"连续自动标注尺寸"（session.Preferences.Sketch.
    # ContinuousAutoDimensioning = True）。不关掉的话，每画一条线 NX 就自动压上一堆
    # 参考尺寸，草图立刻变成"已完全约束"，我们再加约束/尺寸就会互相打架（求解器
    # 把几何挪位、约束报"已经存在"）。所以建草图前统一关掉，让约束完全由调用方决定。
    auto_dim = None
    try:
        preferences = S.Preferences.Sketch
        auto_dim = bool(preferences.ContinuousAutoDimensioning)
        preferences.ContinuousAutoDimensioning = False
    except Exception:
        pass

    builder = P.Sketches.CreateNewSketchInPlaceBuilder(NXOpen.Sketch.Null)
    try:
        sketch = builder.Commit()
    finally:
        try:
            builder.Destroy()
        except Exception:
            pass
    _sketch_activate(sketch)
    normal = None
    try:
        plane = sketch.AttachPlane
        normal = _pt3(plane.Normal)
    except Exception:
        pass
    return _sketch_summary(
        sketch,
        {
            "plane_normal": normal,
            "units": "part_units",
            "continuous_auto_dimensioning_was_on": auto_dim,
            "note": "sketch is created on the work part XY plane at the origin; "
                    "coordinates given to the add_* tools are sketch-local (x, y). "
                    "Continuous auto-dimensioning is switched off for this session so "
                    "constraints and dimensions stay under the caller's control.",
        },
    )


def _sketch_add_line(S, P, x1, y1, x2, y2, name=None):
    sketch = _sketch_pick(P, name)
    _sketch_activate(sketch)
    curve = P.Curves.CreateLine(
        NXOpen.Point3d(float(x1), float(y1), 0.0),
        NXOpen.Point3d(float(x2), float(y2), 0.0),
    )
    sketch.AddGeometry(curve)
    return _sketch_summary(
        sketch,
        {
            "kind": "line",
            "curve_tag": int(curve.Tag),
            "start": [round(float(x1), 4), round(float(y1), 4)],
            "end": [round(float(x2), 4), round(float(y2), 4)],
            "curve_count": len(list(sketch.GetAllGeometry())),
        },
    )


def _sketch_arc_points(cx, cy, radius, start_deg, end_deg):
    """三点定弧：起点 / 弧中点 / 终点，按逆时针 from start to end 走。"""
    import math

    start = float(start_deg)
    sweep = (float(end_deg) - start) % 360.0
    if sweep <= 1e-9:
        raise ValueError("arc sweep is 0 degrees; use nx_sketch_add_circle instead")
    points = []
    for factor in (0.0, 0.5, 1.0):
        angle = math.radians(start + sweep * factor)
        points.append(
            NXOpen.Point3d(
                float(cx) + float(radius) * math.cos(angle),
                float(cy) + float(radius) * math.sin(angle),
                0.0,
            )
        )
    return points, sweep


def _sketch_add_arc(S, P, cx, cy, radius, start_deg=0.0, end_deg=180.0, name=None):
    sketch = _sketch_pick(P, name)
    _sketch_activate(sketch)
    points, sweep = _sketch_arc_points(cx, cy, radius, start_deg, end_deg)
    result = P.Curves.CreateArc(points[0], points[1], points[2], False)
    curve = result[0] if isinstance(result, tuple) else result
    sketch.AddGeometry(curve)
    return _sketch_summary(
        sketch,
        {
            "kind": "arc",
            "curve_tag": int(curve.Tag),
            "center": [round(float(cx), 4), round(float(cy), 4)],
            "radius": round(float(radius), 4),
            "start_deg": round(float(start_deg), 4),
            "sweep_deg": round(sweep, 4),
            "curve_count": len(list(sketch.GetAllGeometry())),
        },
    )


def _sketch_add_circle(S, P, cx, cy, radius, name=None):
    """整圆 = 两段 180° 弧（1872 的 CreateArc 只能三点定弧，做不出首尾同点的整圆）。"""
    first = _sketch_add_arc(S, P, cx, cy, radius, 0.0, 180.0, name)
    second = _sketch_add_arc(S, P, cx, cy, radius, 180.0, 360.0, name)
    return {
        "kind": "circle",
        "sketch": second["sketch"],
        "tag": second["tag"],
        "center": [round(float(cx), 4), round(float(cy), 4)],
        "radius": round(float(radius), 4),
        "curve_tags": [first["curve_tag"], second["curve_tag"]],
        "note": "a circle is two 180-degree arcs; constrain both to the same center/radius",
        "curve_count": second["curve_count"],
        "dof": second.get("dof"),
        "fully_constrained": second.get("fully_constrained"),
    }


def _sketch_result(sketch, kind, constraint, S=None):
    if constraint is None:
        return _sketch_summary(
            sketch,
            {
                "kind": kind,
                "constraint_tag": None,
                "duplicate": True,
                "note": "an equivalent constraint already exists; sketch inference "
                        "usually adds it while drawing, so this is not an error",
            },
            True,
            S,
        )
    return _sketch_summary(
        sketch,
        {
            "kind": kind,
            "constraint_tag": int(constraint.Tag),
        },
        True,
        S,
    )


def _sketch_make_constraint(factory):
    """建约束。NX 对"已存在"是抛异常的，这里降级成返回值而不是失败。"""
    try:
        return factory()
    except Exception as error:
        text = str(error)
        if "已经存在" in text or "already exists" in text.lower():
            return None
        raise


def _sketch_add_constraint(S, P, kind, ref1=None, ref2=None, help_point=None, name=None):
    sketch = _sketch_pick(P, name)
    _sketch_activate(sketch)
    if ref1 is None:
        raise ValueError("ref1 is required")
    kind = str(kind or "").strip().lower().replace("-", "_").replace(" ", "_")

    single = {
        "horizontal": "CreateHorizontalConstraint",
        "vertical": "CreateVerticalConstraint",
        "fixed": "CreateFixedConstraint",
        "constant_length": "CreateConstantLengthConstraint",
    }
    if kind in single:
        method = getattr(sketch, single[kind])
        return _sketch_result(
            sketch,
            kind,
            _sketch_make_constraint(
                lambda: method(_sketch_constraint_struct(sketch, ref1))
            ),
            S,
        )

    if kind == "coincident":
        first = dict(ref1) if isinstance(ref1, dict) else {"tag": ref1}
        second = dict(ref2) if isinstance(ref2, dict) else {"tag": ref2}
        first.setdefault("point", "end")
        second.setdefault("point", "start")
        return _sketch_result(
            sketch,
            kind,
            _sketch_make_constraint(
                lambda: sketch.CreateCoincidentConstraint(
                    _sketch_constraint_struct(sketch, first),
                    _sketch_constraint_struct(sketch, second),
                )
            ),
            S,
        )

    if kind == "point_on_curve":
        point_ref = dict(ref1) if isinstance(ref1, dict) else {"tag": ref1}
        point_ref.setdefault("point", "start")
        curve_struct = _sketch_constraint_struct(sketch, ref2)
        point_struct = _sketch_constraint_struct(sketch, point_ref)
        candidates = []
        if help_point:
            candidates.append((float(help_point[0]), float(help_point[1])))
        candidates.extend(_sketch_curve_points(_sketch_find_curve(sketch, point_ref)))
        candidates.append((0.0, 0.0))
        last = None
        for point in candidates:
            try:
                return _sketch_result(
                    sketch,
                    kind,
                    sketch.CreatePointOnCurveConstraint(
                        point_struct, curve_struct, _sketch_help(point)
                    ),
                    S,
                )
            except Exception as error:
                last = error
        raise ValueError("point_on_curve failed: %s" % (last,))

    if kind == "tangent":
        first = _sketch_constraint_struct(sketch, ref1)
        second = _sketch_constraint_struct(sketch, ref2 if ref2 is not None else ref1)
        candidates = []
        if help_point:
            candidates.append((float(help_point[0]), float(help_point[1])))
        candidates.extend(_sketch_curve_points(_sketch_find_curve(sketch, ref1)))
        candidates.extend(_sketch_curve_points(_sketch_find_curve(sketch, ref2 or ref1)))
        candidates.append((0.0, 0.0))
        last = None
        for point in candidates:
            try:
                return _sketch_result(
                    sketch,
                    kind,
                    sketch.CreateTangentConstraint(
                        first, _sketch_help(point), second, _sketch_help(point)
                    ),
                    S,
                )
            except Exception as error:
                if "已经存在" in str(error):
                    return _sketch_result(sketch, kind, None, S)
                last = error
        raise ValueError("tangent failed (tried %d help points): %s" % (len(candidates), last))

    pair = {
        "parallel": "CreateParallelConstraint",
        "perpendicular": "CreatePerpendicularConstraint",
        "concentric": "CreateConcentricConstraint",
        "equal_radius": "CreateEqualRadiusConstraint",
        "equal_length": "CreateEqualLengthConstraint",
        "collinear": "CreateCollinearConstraint",
        "midpoint": "CreateMidpointConstraint",
        "slope": "CreateSlopeConstraint",
    }
    if kind in pair:
        if ref2 is None:
            raise ValueError("%s needs ref1 and ref2" % (kind,))
        method = getattr(sketch, pair[kind])
        first_ref = ref1
        second_ref = ref2
        return _sketch_result(
            sketch,
            kind,
            _sketch_make_constraint(
                lambda: method(
                    _sketch_constraint_struct(sketch, first_ref),
                    _sketch_constraint_struct(sketch, second_ref),
                )
            ),
            S,
        )

    raise ValueError("unknown constraint %r; supported: %s" % (kind, _SKETCH_CONSTRAINT_DOC))


def _sketch_dim_origin(sketch, ref1, at):
    if at:
        return NXOpen.Point3d(float(at[0]), float(at[1]), 0.0)
    curve = _sketch_find_curve(sketch, ref1)
    x = 0.0
    y = 0.0
    try:
        start = curve.StartPoint
        end = curve.EndPoint
        x = (float(start.X) + float(end.X)) / 2.0
        y = (float(start.Y) + float(end.Y)) / 2.0
    except Exception:
        try:
            center = curve.CenterPoint
            x = float(center.X) + float(curve.Radius)
            y = float(center.Y)
        except Exception:
            pass
    return NXOpen.Point3d(x, y - 12.0, 0.0)


def _sketch_add_dimension(S, P, kind, ref1=None, ref2=None, value=None, at=None, name=None):
    sketch = _sketch_pick(P, name)
    _sketch_activate(sketch)
    if ref1 is None:
        raise ValueError("ref1 is required")
    kind = str(kind or "").strip().lower().replace("-", "_").replace(" ", "_")
    view = P.ModelingViews.WorkView
    origin = _sketch_dim_origin(sketch, ref1, at)
    empty = NXOpen.Expression.Null

    if kind in ("radius", "diameter", "perimeter"):
        if kind == "perimeter":
            dimension = sketch.CreatePerimeterDimension(
                [_sketch_find_curve(sketch, ref1)], origin, empty
            )
        else:
            struct = _sketch_dimension_struct(sketch, ref1, view)
            if kind == "radius":
                dimension = sketch.CreateRadialDimension(struct, origin, empty)
            else:
                dimension = sketch.CreateDiameterDimension(struct, origin, empty)
    else:
        type_name = _SKETCH_DIM_TYPES.get(kind)
        if type_name is None:
            raise ValueError(
                "unknown dimension %r; supported: %s"
                % (kind, sorted(list(_SKETCH_DIM_TYPES) + ["radius", "diameter", "perimeter"]))
            )
        first = _sketch_dimension_struct(sketch, ref1, view)
        if ref2 is None:
            ref2 = {"tag": int(_sketch_find_curve(sketch, ref1).Tag), "point": "end"}
        second = _sketch_dimension_struct(sketch, ref2, view)
        dimension = sketch.CreateDimension(
            getattr(NXOpen.SketchConstraintType, type_name), first, second, origin, empty
        )

    expression = dimension.AssociatedExpression
    applied = None
    if value is not None:
        if expression is None:
            raise ValueError(
                "dimension created without a driving expression; pass value=None "
                "to keep it as a reference dimension"
            )
        expression.RightHandSide = str(value)
        _sketch_update(S)
        applied = round(float(expression.Value), 6)
    return _sketch_summary(
        sketch,
        {
            "kind": kind,
            "dimension_tag": int(dimension.Tag),
            "expression": expression.Name if expression is not None else None,
            "value": round(float(expression.Value), 6) if expression is not None else None,
            "applied_value": applied,
            "driving": expression is not None,
        },
        True,
        S,
    )


def _sketch_status(S, P, name=None):
    sketch = _sketch_pick(P, name)
    curves = []
    for curve in sketch.GetAllGeometry():
        item = {"tag": int(curve.Tag), "kind": type(curve).__name__}
        try:
            item["start"] = _pt3(curve.StartPoint)
            item["end"] = _pt3(curve.EndPoint)
        except Exception:
            pass
        try:
            item["center"] = _pt3(curve.CenterPoint)
            item["radius"] = round(float(curve.Radius), 4)
        except Exception:
            pass
        curves.append(item)
    dimensions = []
    try:
        found = sketch.GetAllConstraintsOfType(
            NXOpen.SketchConstraintClass.Dimension, NXOpen.SketchConstraintType.NoCon
        )
    except Exception:
        found = []
    for constraint in found:
        expression = getattr(constraint, "AssociatedExpression", None)
        dimensions.append(
            {
                "tag": int(constraint.Tag),
                "kind": type(constraint).__name__,
                "expression": expression.Name if expression is not None else None,
                "value": round(float(expression.Value), 6) if expression is not None else None,
                "driving": expression is not None,
            }
        )
    return _sketch_summary(
        sketch,
        {
            "curves": curves,
            "curve_count": len(curves),
            "dimensions": dimensions,
            "dimension_count": len(dimensions),
        },
        True,
        S,
    )


def _sketch_solve(S, P, name=None):
    sketch = _sketch_pick(P, name)
    _sketch_update(S)
    return _sketch_summary(sketch, {"updated": True}, True, S)


def _sketch_close(S, P, name=None):
    sketch = _sketch_pick(P, name)
    try:
        sketch.Deactivate(
            NXOpen.SketchViewReorient.FalseValue, NXOpen.SketchUpdateLevel.SketchOnly
        )
    except Exception:
        sketch.Deactivate()
    return _sketch_summary(sketch, {"active": False})


def _nx_sketch_new(self, name=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_new(self.session, part)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch create failed: %s" % (error,))


def _nx_sketch_add_line(self, x1=0.0, y1=0.0, x2=0.0, y2=0.0, sketch=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_add_line(self.session, part, x1, y1, x2, y2, sketch)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch line failed: %s" % (error,))


def _nx_sketch_add_arc(self, cx=0.0, cy=0.0, radius=1.0, start_deg=0.0, end_deg=180.0,
                       sketch=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_add_arc(self.session, part, cx, cy, radius, start_deg, end_deg, sketch)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch arc failed: %s" % (error,))


def _nx_sketch_add_circle(self, cx=0.0, cy=0.0, radius=1.0, sketch=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_add_circle(self.session, part, cx, cy, radius, sketch)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch circle failed: %s" % (error,))


def _nx_sketch_add_constraint(self, kind=None, ref1=None, ref2=None, help_point=None,
                              sketch=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_add_constraint(
            self.session, part, kind, ref1, ref2, help_point, sketch
        )
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch constraint failed: %s" % (error,))


def _nx_sketch_add_dimension(self, kind=None, ref1=None, ref2=None, value=None, at=None,
                             sketch=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_add_dimension(
            self.session, part, kind, ref1, ref2, value, at, sketch
        )
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch dimension failed: %s" % (error,))


def _nx_sketch_status(self, sketch=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_status(self.session, part, sketch)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch status failed: %s" % (error,))


def _nx_sketch_solve(self, sketch=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_solve(self.session, part, sketch)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch solve failed: %s" % (error,))


def _nx_sketch_close(self, sketch=None):
    from nx_mcp.runtime import NXToolError

    part = self._work_part()
    try:
        return _sketch_close(self.session, part, sketch)
    except Exception as error:
        raise NXToolError("NX_OPERATION_FAILED", "sketch close failed: %s" % (error,))


_EXTENSIONS = (
    ("nx_sketch_new", _nx_sketch_new),
    ("nx_sketch_add_line", _nx_sketch_add_line),
    ("nx_sketch_add_arc", _nx_sketch_add_arc),
    ("nx_sketch_add_circle", _nx_sketch_add_circle),
    ("nx_sketch_add_constraint", _nx_sketch_add_constraint),
    ("nx_sketch_add_dimension", _nx_sketch_add_dimension),
    ("nx_sketch_status", _nx_sketch_status),
    ("nx_sketch_solve", _nx_sketch_solve),
    ("nx_sketch_close", _nx_sketch_close),
    ("nx_countersink_hole", _nx_countersink_hole),
    ("nx_counterbore_hole", _nx_counterbore_hole),
    ("nx_circular_pattern", _nx_circular_pattern),
    ("nx_linear_pattern", _nx_linear_pattern),
    ("nx_shell", _nx_shell),
    ("nx_set_attribute", _nx_set_attribute),
    ("nx_unite", _nx_unite),
    ("nx_mirror", _nx_mirror),
    ("nx_feature_health", _nx_feature_health),
    ("nx_check_body", _nx_check_body),
    ("nx_select_topology", _nx_select_topology),
    ("nx_list_attributes", _nx_list_attributes),
    ("nx_capabilities", _nx_capabilities),
    ("nx_screenshot", _nx_screenshot),
    ("nx_list_faces", _nx_list_faces),
    ("nx_list_edges", _nx_list_edges),
    ("nx_set_color", _nx_set_color),
    ("nx_set_face_color", _nx_set_face_color),
    ("nx_tree", _nx_tree),
    ("nx_add_component", _nx_add_component),
    ("nx_reposition_component", _nx_reposition_component),
    ("nx_mate_component", _nx_mate_component),
    ("nx_create_drawing_sheet", _nx_create_drawing_sheet),
    ("nx_datum_plane", _nx_datum_plane),
    ("nx_trim", _nx_trim),
    ("nx_min_distance", _nx_min_distance),
    ("nx_interference", _nx_interference),
    ("nx_delete_face", _nx_delete_face),
    ("nx_move_face", _nx_move_face),
    ("nx_mirror_body", _nx_mirror_body),
    ("nx_helix", _nx_helix),
    ("nx_expressions", _nx_expressions),
    ("nx_delete_body", _nx_delete_body),
    ("nx_gui_script", _nx_gui_script),
    ("nx_script_execute", _nx_script_execute),
    ("nx_script_report", _nx_script_report),
    ("nx_motion_setup", _nx_motion_setup),
    ("nx_motion_link", _nx_motion_link),
    ("nx_motion_joint", _nx_motion_joint),
    ("nx_motion_driver", _nx_motion_driver),
    ("nx_motion_solve", _nx_motion_solve),
    ("nx_motion_status", _nx_motion_status),
    ("nx_motion_preflight", _nx_motion_preflight),
    ("nx_sorting_cycle_plan", _nx_sorting_cycle_plan),
    ("nx_roller_conveyor_plan", _nx_roller_conveyor_plan),
)


# ---------------------------------------------------------------- legacy 工具
#
# nx_mcp/tools/*.py 里有 47 个 async 实现的工具（装配、出图、阵列、布尔、测量...），
# 上游把它们挂在 experimental.py 里。但那个模块顶层写着
#     from mcp.server.mcpserver import MCPServer
# 而 `mcp` 是**侧车**（.venv，Python 3.12）的依赖，NX 内置 3.7 里没有，
# 于是 execute_legacy 一被调用就 ModuleNotFoundError。
#
# 工具模块本身是干净的（只依赖 nx_session / response / tools.registry，都没有 mcp），
# 所以这里自己加载一遍，不碰 experimental.py。

_LEGACY_MODULES = (
    "assembly",
    "drawing",
    "feature_tree",
    "file_ops",
    "measure",
    "modeling",
    "sketch",
    "utility",
)

# 与上游 experimental.py 的 _PATH_PARAMS 保持一致：这些方法的某个参数是文件路径，
# 必须解析成工作区内的绝对路径。
_LEGACY_PATH_PARAMS = {
    "nx_add_component": "part_path",
    "nx_export_drawing_pdf": "path",
    "nx_import_geometry": "path",
    "nx_record_stop": "save_path",
    "nx_run_journal": "path",
    "nx_save_as": "path",
    "nx_screenshot": "path",
}


def _legacy_handlers():
    """导入 nx_mcp.tools.* 并收集所有 async nx_* 函数。"""
    import importlib
    import inspect

    found = {}
    for module_name in _LEGACY_MODULES:
        try:
            module = importlib.import_module("nx_mcp.tools." + module_name)
        except Exception:
            continue
        for name, value in inspect.getmembers(module, inspect.iscoroutinefunction):
            if name.startswith("nx_") and name not in found:
                found[name] = value
    return found


def _secure_path_params(method, params, workspace):
    """把文件路径参数解析并校验到工作区内。"""
    from nx_mcp.runtime import NXToolError

    field = _LEGACY_PATH_PARAMS.get(method)
    if field is None or params.get(field) is None:
        return params
    if workspace is None:
        raise NXToolError(
            "NX_WORKSPACE_NOT_CONFIGURED",
            "NX_MCP_WORKSPACE is required for file operations.",
        )
    try:
        resolved = workspace.ensure_inside(params[field])
    except Exception as error:
        raise NXToolError("NX_PATH_OUTSIDE_WORKSPACE", str(error))
    secured = dict(params)
    secured[field] = str(resolved)
    return secured


def _run_coroutine(coroutine):
    """在同步上下文里跑一个协程。NX 主线程没有 event loop，直接新建即可。"""
    import asyncio

    try:
        return asyncio.run(coroutine)
    except RuntimeError as error:
        if "event loop" not in str(error).lower():
            raise
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coroutine)
        finally:
            loop.close()


def _make_legacy_proxy(executor, method, coroutine_function):
    """把 async legacy handler 包成同步方法，返回类型统一成 dict。"""
    import functools
    import json

    from nx_mcp.response import ToolError, ToolResult
    from nx_mcp.runtime import NXToolError

    @functools.wraps(coroutine_function)
    def proxy(**kwargs):
        params = _secure_path_params(
            method, kwargs, getattr(executor, "workspace", None)
        )
        result = _run_coroutine(coroutine_function(**params))
        if isinstance(result, ToolError):
            raise NXToolError(
                getattr(result, "error_code", "NX_OPERATION_FAILED"),
                getattr(result, "message", str(result)),
                suggestion=getattr(result, "suggestion", None),
            )
        if isinstance(result, ToolResult):
            return json.loads(result.to_text())
        if isinstance(result, dict):
            return result
        return {"result": str(result)}

    return proxy


def install_legacy(executor):
    """把 legacy 工具登记进 _handlers。

    原生处理器优先：同名的不覆盖，避免把已验证的工具降级成未验证的实现。
    """
    handlers = getattr(executor, "_handlers", None)
    if handlers is None:
        raise RuntimeError("executor has no _handlers table")

    installed = []
    skipped = []
    for name, coroutine_function in sorted(_legacy_handlers().items()):
        if name in handlers:
            skipped.append(name)
            continue
        try:
            proxy = _make_legacy_proxy(executor, name, coroutine_function)
        except Exception:
            continue
        setattr(executor, name, proxy)
        handlers[name] = proxy
        installed.append(name)
    return installed, skipped


def install(executor):
    """把扩展工具挂到已构建的执行器上，返回已安装的名字列表。"""
    installed = []
    executor._MODEL_MUTATIONS = set(executor._MODEL_MUTATIONS) | {"nx_reposition_component"}
    executor._MODEL_MUTATIONS = set(executor._MODEL_MUTATIONS) | {"nx_unite", "nx_mirror", "nx_set_attribute", "nx_linear_pattern", "nx_circular_pattern", "nx_counterbore_hole", "nx_countersink_hole", "nx_add_component", "nx_mate_component", "nx_create_drawing_sheet"}
    # 草图会改模型：打 undo 标记（拆掉上游那 4 个坏工具的名字，换成我们这 9 个里的写操作）
    executor._MODEL_MUTATIONS = set(executor._MODEL_MUTATIONS) | {
        "nx_sketch_new", "nx_sketch_add_line", "nx_sketch_add_arc",
        "nx_sketch_add_circle", "nx_sketch_add_constraint",
        "nx_sketch_add_dimension", "nx_sketch_close",
    }
    if not hasattr(executor.objects, "invalidate_ids"):
        executor.objects.invalidate_ids = types.MethodType(_invalidate_registry_ids, executor.objects)
    handlers = getattr(executor, "_handlers", None)
    if handlers is None:
        raise RuntimeError("executor has no _handlers table")
    for name, function in _EXTENSIONS:
        bound = types.MethodType(function, executor)
        setattr(executor, name, bound)
        handlers[name] = bound
        installed.append(name)

    legacy, skipped = install_legacy(executor)
    return installed + legacy, skipped
