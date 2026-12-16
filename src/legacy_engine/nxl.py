# -*- coding: utf-8 -*-
"""nx-mcp v2 几何指令库。

在常驻 NX 进程内被 daemon.py 调用。所有函数都很薄，只做一件事：
把 JSON 参数翻译成 NXOpen 调用，并返回可 JSON 化的结果。

设计约束（都是踩过的坑）：
- RevolveBuilder 在 NX12/1872 上提交即 memory access violation，
  旋转必须走 uf.Modl.CreateRevolved + FeatureSigns.NULLSIGN。
- 布尔并/差要求刀具与目标有正体积重叠，仅面接触会报 outside。
- NX 的整数字面量传给 pyd 会报类型错误，所有数值统一走 _f() 转字符串。
"""

import json
import math
import os
import traceback

import NXOpen
import NXOpen.UF

SESSION = NXOpen.Session.GetSession()
UF = NXOpen.UF.UFSession.GetUFSession()

STATE = {
    "part": None,
    "marks": [],
    "label": "nx_mcp_v2",
}

BOOLEAN_TYPES = {
    "unite": "Unite",
    "subtract": "Subtract",
    "intersect": "Intersect",
}


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------

def npt(x, y, z):
    return NXOpen.Point3d(float(x), float(y), float(z))


def nvec(x, y, z):
    return NXOpen.Vector3d(float(x), float(y), float(z))


def _f(value):
    return "%.6f" % float(value)


def _pair(value, default):
    if value is None:
        return list(default)
    if len(value) != 3:
        raise ValueError("三维向量必须是 3 个数")
    return [float(v) for v in value]


def part(autocreate=True):
    """取工作零件。没有就自动建一个（建模指令不必再先手动 new_part）。"""
    current = STATE["part"]
    if current is None:
        if not autocreate:
            raise RuntimeError("当前没有打开的零件，请先调用 new_part / open_part")
        current = _new_display(STATE.get("label") or "nx_mcp_v2")
        STATE["part"] = current
        STATE["marks"] = []
        STATE["autocreated"] = True
    return current


def bodies():
    return list(part().Bodies)


def body_tags():
    return [str(b.Tag) for b in bodies()]


def find_body(tag):
    key = str(tag)
    for candidate in bodies():
        if str(candidate.Tag) == key:
            return candidate
    raise RuntimeError("找不到实体 tag=%s（当前实体：%s）" % (key, ", ".join(body_tags())))


def body_info(body):
    info = {"tag": str(body.Tag), "name": body.Name or "", "solid": bool(body.IsSolidBody)}
    try:
        info["faces"] = len(list(body.GetFaces()))
    except Exception:
        info["faces"] = None
    try:
        info["edges"] = len(list(body.GetEdges()))
    except Exception:
        info["edges"] = None
    return info


def _commit(builder):
    try:
        return builder.CommitFeature()
    except NXOpen.NXException:
        raise
    except Exception:
        return builder.Commit()


def _apply_axis(builder, origin, direction):
    """Cylinder/Cone builder 的轴属性在不同版本里写法不同，两种都试一次。"""
    try:
        builder.Origin = npt(*origin)
        builder.Direction = nvec(*direction)
        return "origin_direction"
    except Exception:
        pass
    point = npt(*origin)
    builder.Axis.Point.SetCoordinates(point)
    builder.Axis.Direction = part().Directions.CreateDirection(
        point, nvec(*direction), NXOpen.SmartObject.UpdateOption.WithinModeling)
    return "axis"


def _mark(name):
    try:
        mark = SESSION.SetUndoMark(NXOpen.Session.MarkVisibility.Invisible, "mcp " + name)
        STATE["marks"].append(mark)
        return mark
    except Exception:
        return None


def _new_body(before, feat=None):
    """取新增实体：优先用特征返回的实体，其次对比 tag 差集。"""
    if feat is not None:
        try:
            created = list(feat.GetBodies())
            if created:
                return created[0]
        except Exception:
            pass
    for candidate in bodies():
        if str(candidate.Tag) not in before:
            return candidate
    raise RuntimeError("建模后没有产生新实体")


def _apply_boolean(target_tag, tool_body, op):
    target = find_body(target_tag)
    builder = part().Features.CreateBooleanBuilder(NXOpen.Features.BooleanFeature.Null)
    try:
        builder.Target = target
        try:
            builder.Tools.Clear()
        except Exception:
            pass
        builder.Tools.Add(tool_body)
        builder.Operation = getattr(NXOpen.Features.Feature.BooleanType, BOOLEAN_TYPES[op])
        builder.Commit()
    finally:
        try:
            builder.Destroy()
        except Exception:
            pass
    return str(target.Tag)


def _finish_body(body, params):
    """基本体建完后的统一收尾：按 operation 直接与已有实体布尔。

    target 可给实体 tag，也可给 "prev"/"last" 表示上一个实体（批量建模常用）。
    operation=create 时原样返回，保持向后兼容。
    """
    tag = str(body.Tag)
    op = str(params.get("operation") or "create").strip().lower()
    if op in ("", "create", "new", "none"):
        return {"tag": tag, "operation": "create"}
    if op not in BOOLEAN_TYPES:
        raise ValueError("operation 只支持 create/unite/subtract/intersect，收到 %r" % op)
    target = params.get("target")
    if target is None or str(target).strip().lower() in ("prev", "previous", "last"):
        others = [b for b in bodies() if str(b.Tag) != tag]
        if not others:
            raise RuntimeError("operation=%s 需要 target 实体，但当前只有这一个实体" % op)
        target_tag = str(others[-1].Tag)
    else:
        target_tag = str(target).strip()
    if target_tag == tag:
        raise RuntimeError("target 不能是刚建的实体自身")
    find_body(target_tag)
    _apply_boolean(target_tag, body, op)
    return {"tag": tag, "operation": op, "merged_into": target_tag}


def _finish_solid(feat, params):
    return _finish_body(list(feat.GetBodies())[0], params)


# --------------------------------------------------------------------------
# 基本体
# --------------------------------------------------------------------------

def op_cyl(params):
    d = float(params["d"])
    h = float(params["h"])
    origin = _pair(params.get("origin"), (0.0, 0.0, 0.0))
    direction = _pair(params.get("dir"), (0.0, 0.0, 1.0))
    builder = part().Features.CreateCylinderBuilder(NXOpen.Features.Cylinder.Null)
    try:
        builder.Diameter.RightHandSide = _f(d)
        builder.Height.RightHandSide = _f(h)
        _apply_axis(builder, origin, direction)
        feat = _commit(builder)
    finally:
        builder.Destroy()
    return _finish_solid(feat, params)


def op_cone(params):
    d1 = float(params["d1"])
    d2 = float(params["d2"])
    h = float(params["h"])
    origin = _pair(params.get("origin"), (0.0, 0.0, 0.0))
    direction = _pair(params.get("dir"), (0.0, 0.0, 1.0))
    builder = part().Features.CreateConeBuilder(NXOpen.Features.Cone.Null)
    try:
        builder.BaseDiameter.RightHandSide = _f(d1)
        builder.TopDiameter.RightHandSide = _f(d2)
        builder.Height.RightHandSide = _f(h)
        _apply_axis(builder, origin, direction)
        feat = _commit(builder)
    finally:
        builder.Destroy()
    return _finish_solid(feat, params)


def op_sphere(params):
    d = float(params["d"])
    center = _pair(params.get("center"), (0.0, 0.0, 0.0))
    builder = part().Features.CreateSphereBuilder(NXOpen.Features.Sphere.Null)
    try:
        builder.Diameter.RightHandSide = _f(d)
        try:
            builder.CenterPoint = npt(*center)
        except Exception:
            builder.CenterPoint.SetCoordinates(npt(*center))
        feat = _commit(builder)
    finally:
        builder.Destroy()
    return _finish_solid(feat, params)


def op_box(params):
    l = float(params["l"])
    w = float(params["w"])
    h = float(params["h"])
    origin = _pair(params.get("origin"), (0.0, 0.0, 0.0))
    if params.get("center"):
        origin = [origin[0] - l / 2.0, origin[1] - w / 2.0, origin[2] - h / 2.0]
    builder = part().Features.CreateBlockFeatureBuilder(NXOpen.Features.Feature.Null)
    try:
        builder.SetOriginAndLengths(npt(*origin), _f(l), _f(w), _f(h))
        feat = _commit(builder)
    finally:
        builder.Destroy()
    return _finish_solid(feat, params)


# --------------------------------------------------------------------------
# 轮廓建模
# --------------------------------------------------------------------------

def _same_point(a, b, tol=1e-6):
    """两个点是否重合（带容差）。NX 会把 2e-15 级别的误差当成真实间隙。"""
    return all(abs(float(a[i]) - float(b[i])) <= tol for i in range(3))


def _profile_lines(points):
    pts = [[float(v) for v in p] for p in points]
    if len(pts) < 3:
        raise ValueError("轮廓至少需要 3 个点")
    if _same_point(pts[0], pts[-1]):
        pts[-1] = list(pts[0])
    else:
        pts.append(list(pts[0]))
    lines = []
    for index in range(len(pts) - 1):
        lines.append(part().Curves.CreateLine(npt(*pts[index]), npt(*pts[index + 1])))
    return pts, lines


def op_extrude(params):
    pts, lines = _profile_lines(params["points"])
    direction = _pair(params.get("dir"), (0.0, 0.0, 1.0))
    distance = float(params["distance"])
    symmetric = bool(params.get("symmetric"))
    section = part().Sections.CreateSection(0.01, 0.01, 0.5)
    factory = part().ScRuleFactory
    rule = factory.CreateRuleCurveDumb(lines)
    section.AddToSection([rule], lines[0], NXOpen.NXObject.Null, NXOpen.NXObject.Null,
                         npt(*pts[0]), NXOpen.Section.Mode.Create)
    builder = part().Features.CreateExtrudeBuilder(NXOpen.Features.Extrude.Null)
    try:
        builder.Section = section
        builder.Direction = part().Directions.CreateDirection(
            npt(*pts[0]), nvec(*direction), NXOpen.SmartObject.UpdateOption.WithinModeling)
        if symmetric:
            builder.Limits.StartExtend.Value.RightHandSide = _f(-distance / 2.0)
            builder.Limits.EndExtend.Value.RightHandSide = _f(distance / 2.0)
        else:
            builder.Limits.StartExtend.Value.RightHandSide = "0"
            builder.Limits.EndExtend.Value.RightHandSide = _f(distance)
        feat = _commit(builder)
    finally:
        builder.Destroy()
    return _finish_solid(feat, params)


def _arc_ring(cx, cy, cz, r, seg):
    """用 seg 段三点圆弧拼一个整圆（NX 的 CreateArc 只吃三点式）。"""
    out = []
    step = 2.0 * math.pi / seg
    for q in range(seg):
        a0 = q * step
        pts = [(cx + r * math.cos(a0 + k * step / 2.0),
                cy + r * math.sin(a0 + k * step / 2.0), cz) for k in (0, 1, 2)]
        arc = part().Curves.CreateArc(npt(*pts[0]), npt(*pts[1]), npt(*pts[2]), False)[0]
        out.append(arc)
    return out, (cx + r, cy, cz)


def _arc_ellipse(cx, cy, cz, rx, ry, rot_deg, seg):
    """椭圆：同样用三点圆弧逐段逼近，seg>=8 时肉眼与真椭圆无异。"""
    rot = math.radians(rot_deg)
    cs, sn = math.cos(rot), math.sin(rot)

    def at(angle):
        x, y = rx * math.cos(angle), ry * math.sin(angle)
        return (cx + x * cs - y * sn, cy + x * sn + y * cs, cz)

    out = []
    step = 2.0 * math.pi / seg
    for q in range(seg):
        a0 = q * step
        pts = [at(a0), at(a0 + step / 2.0), at(a0 + step)]
        arc = part().Curves.CreateArc(npt(*pts[0]), npt(*pts[1]), npt(*pts[2]), False)[0]
        out.append(arc)
    return out, at(0.0)


def _polygon_lines(points, close=True):
    """点列转闭合折线。首尾若只是浮点误差（如 2e-15）必须抹平，
    否则会多出一条退化线段，NX 放样时直接报"线串中有缝隙"。"""
    pts = [[float(v) for v in p] for p in points]
    if len(pts) < 3:
        raise ValueError("轮廓至少需要 3 个点")
    if close:
        if _same_point(pts[0], pts[-1]):
            pts[-1] = list(pts[0])
        else:
            pts.append(list(pts[0]))
    lines = [part().Curves.CreateLine(npt(*pts[i]), npt(*pts[i + 1]))
             for i in range(len(pts) - 1)]
    return lines, tuple(pts[0])


def _profile_curves(spec, arc_segments, ellipse_segments):
    kind = str(spec.get("type") or "circle").strip().lower()
    center = _pair(spec.get("center"), (0.0, 0.0, 0.0))
    if kind == "circle":
        radius = spec.get("r")
        if radius is None:
            raise ValueError("circle 截面需要 r")
        return _arc_ring(center[0], center[1], center[2], float(radius), int(arc_segments))
    if kind == "ellipse":
        rx = spec.get("rx")
        if rx is None:
            raise ValueError("ellipse 截面需要 rx（ry 省略按圆处理）")
        ry = spec.get("ry")
        ry = float(rx) if ry is None else float(ry)
        return _arc_ellipse(center[0], center[1], center[2], float(rx), ry,
                            float(spec.get("rot") or 0.0), int(ellipse_segments))
    if kind in ("polygon", "profile"):
        points = spec.get("points")
        if not points:
            raise ValueError("polygon 截面需要 points")
        closed = spec.get("closed")
        return _polygon_lines(points, True if closed is None else bool(closed))
    raise ValueError("未知截面类型 %r（支持 circle / ellipse / polygon）" % kind)


def _section_of(curves, start):
    section = part().Sections.CreateSection(0.02, 0.02, 0.5)
    rule = part().ScRuleFactory.CreateRuleCurveDumb(curves)
    section.AddToSection([rule], curves[0], NXOpen.NXObject.Null, NXOpen.NXObject.Null,
                        npt(*start), NXOpen.Section.Mode.Create)
    return section


LOFT_MAX_CURVES = 100  # NX 的 Section 超过约 100 条曲线会报"线串中有缝隙"


def _profile_curve_count(spec, arc_segments, ellipse_segments):
    kind = str(spec.get("type") or "circle").strip().lower()
    if kind == "circle":
        return int(arc_segments)
    if kind == "ellipse":
        return int(ellipse_segments)
    return max(3, len(spec.get("points") or []))


def op_loft(params):
    """放样（通过曲线）：多个截面 → 自由曲面 / 实体。

    截面闭合时默认生成实体（两端封口），body="sheet" 则只出片体。
    这是做双曲率曲面（瓶体、叶片、过渡面）的主力指令。

    注意：NX 的 Section 容纳不了上百条曲线（实测 100 条 OK、125 条报"线串中有缝隙"），
    所以 截面数 × 每截面段数 要控制在 100 以内；超了直接报错而不是悄悄改形状。
    """
    specs = params.get("profiles") or []
    if not isinstance(specs, list) or len(specs) < 2:
        raise ValueError("profiles 至少要有 2 个截面")
    body_kind = str(params.get("body") or "solid").strip().lower()
    if body_kind not in ("solid", "sheet"):
        raise ValueError("body 只支持 solid / sheet")
    arc_segments = int(params.get("arc_segments") or 4)
    ellipse_segments = int(params.get("ellipse_segments") or 8)

    budget = int(params.get("max_curves") or LOFT_MAX_CURVES)
    total = sum(_profile_curve_count(s, arc_segments, ellipse_segments) for s in specs)
    if total > budget:
        raise ValueError(
            "截面曲线共 %d 条，超过放样上限 %d 条（NX 的 Section 限制）。"
            "请减少截面数量或每截面点数：当前 %d 个截面，平均每截面 %d 条。"
            % (total, budget, len(specs), total // len(specs)))

    sections = []
    for spec in specs:
        curves, start = _profile_curves(spec, arc_segments, ellipse_segments)
        sections.append(_section_of(curves, start))

    builder = part().Features.CreateThroughCurvesBuilder(NXOpen.Features.ThroughCurves.Null)
    try:
        for section in sections:
            builder.SectionsList.Append(section)
        types = NXOpen.Features.ThroughCurvesBuilder.BodyPreferenceTypes
        builder.BodyPreference = types.Sheet if body_kind == "sheet" else types.Solid
        feat = _commit(builder)
    finally:
        builder.Destroy()

    body = list(feat.GetBodies())[0]
    result = _finish_body(body, params)
    result.update({
        "feature": str(feat.Tag),
        "sections": len(sections),
        "body_type": "sheet" if body.IsSheetBody else "solid",
        "curve_count": sum(len(s.GetOutputCurves()) for s in sections),
    })
    try:
        props = _mass_of([body])
        result["volume_mm3"] = round(props.Volume, 3)
        result["area_mm2"] = round(props.Area, 3)
    except Exception as error:
        result["measure_error"] = str(error)
    return result


def op_revolve(params):
    pts, lines = _profile_lines(params["points"])
    axis_point = _pair(params.get("axis_point"), (0.0, 0.0, 0.0))
    axis_dir = _pair(params.get("axis_dir"), (1.0, 0.0, 0.0))
    angle = float(params.get("angle", 360.0))
    before = set(body_tags())
    # RevolveBuilder 在此内核版本上必定崩，只能走 UF 底层
    UF.Modl.CreateRevolved(
        [line.Tag for line in lines],
        ["0", _f(angle)],
        axis_point,
        axis_dir,
        UF.Modl.FeatureSigns.NULLSIGN,
    )
    body = _new_body(before)
    return _finish_body(body, params)


def op_tube(params):
    od = float(params["od"])
    inner = float(params["id"])
    h = float(params["h"])
    origin = _pair(params.get("origin"), (0.0, 0.0, 0.0))
    direction = _pair(params.get("dir"), (0.0, 0.0, 1.0))
    if inner >= od:
        raise ValueError("内径必须小于外径")
    outer = op_cyl({"d": od, "h": h, "origin": origin, "dir": direction})["tag"]
    hole = op_cyl({"d": inner, "h": h + 2.0,
                   "origin": [origin[i] - direction[i] for i in range(3)], "dir": direction})["tag"]
    _apply_boolean(outer, find_body(hole), "subtract")
    return _finish_body(find_body(outer), params)


# --------------------------------------------------------------------------
# 高频建模：孔 / 阵列 / 阶梯轴
# --------------------------------------------------------------------------

def _norm3(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n < 1e-12:
        raise ValueError("轴向向量不能为零")
    return [v[0] / n, v[1] / n, v[2] / n]


def _rotate_point(point, center, axis, degrees):
    """把 point 绕 center + axis 旋转 degrees 度（罗德里格斯公式）。"""
    ax = _norm3([float(v) for v in axis])
    t = math.radians(float(degrees))
    c, s = math.cos(t), math.sin(t)
    v = [float(point[i]) - float(center[i]) for i in range(3)]
    dot = v[0] * ax[0] + v[1] * ax[1] + v[2] * ax[2]
    cross = [ax[1] * v[2] - ax[2] * v[1],
             ax[2] * v[0] - ax[0] * v[2],
             ax[0] * v[1] - ax[1] * v[0]]
    out = [v[i] * c + cross[i] * s + ax[i] * dot * (1.0 - c) for i in range(3)]
    return [float(center[i]) + out[i] for i in range(3)]


def _rotate_vec(vec, axis, degrees):
    return _rotate_point(vec, (0.0, 0.0, 0.0), axis, degrees)


def _offset(point, direction, distance):
    n = _norm3([float(v) for v in direction])
    return [float(point[i]) + n[i] * float(distance) for i in range(3)]


def _resolve_target(params, operation):
    """非 create 时解析布尔目标：显式 tag，或上一个实体。"""
    if operation in ("", "create", "new", "none"):
        return None
    target = params.get("target")
    if target is not None and str(target).strip().lower() not in ("prev", "previous", "last"):
        return str(target).strip()
    existing = bodies()
    if not existing:
        raise RuntimeError("operation=%s 需要已有实体作为目标" % operation)
    return str(existing[-1].Tag)


def op_hole(params):
    """孔：通孔 / 盲孔 / 沉头孔 / 埋头孔。

    origin 为孔口中心，dir 指向材料内部。
    """
    d = float(params["d"])
    if d <= 0:
        raise ValueError("孔径必须大于 0")
    origin = _pair(params.get("origin"), (0.0, 0.0, 0.0))
    direction = _pair(params.get("dir"), (0.0, 0.0, 1.0))
    depth = float(params.get("depth") or 0.0)
    kind = str(params.get("type") or "").strip().lower()
    if not kind:
        kind = "through" if depth <= 0 else "blind"
    operation = str(params.get("operation") or "subtract").strip().lower()
    target = _resolve_target(params, operation)
    through_length = float(params.get("through_length") or 500.0)

    if kind in ("through", "thru", "通孔"):
        length = through_length
    elif kind in ("blind", "盲孔"):
        if depth <= 0:
            raise ValueError("盲孔需要 depth > 0")
        length = depth
    else:
        length = depth if depth > 0 else through_length

    # 起刀点沿 -dir 退 0.5mm，保证与材料有正体积重叠
    start = _offset(origin, direction, -0.5)
    made = []

    if kind in ("counterbore", "cb", "沉头", "沉头孔"):
        if not params.get("cb_d") or not params.get("cb_depth"):
            raise ValueError("沉头孔需要 cb_d 与 cb_depth")
        _tool_cyl(float(params["cb_d"]), float(params["cb_depth"]) + 0.5, start, direction, operation, target)
        target = _resolve_target(params, operation)
        made.append("counterbore")

    if kind in ("countersink", "cs", "埋头", "埋头孔"):
        cs_d = float(params.get("cs_d") or (d * 1.8))
        angle = float(params.get("cs_angle") or 90.0)
        half = math.radians(angle / 2.0)
        cs_depth = float(params.get("cs_depth") or ((cs_d - d) / 2.0 / math.tan(half)))
        if cs_depth <= 0:
            raise ValueError("埋头孔锥深必须为正，请检查 cs_d（应大于孔径 d）")
        cone_params = {
            "d1": cs_d, "d2": d, "h": cs_depth + 0.5,
            "origin": _offset(origin, direction, -0.5), "dir": direction,
            "operation": operation, "target": target,
        }
        if target:
            cone_params["target"] = target
        op_cone(cone_params)
        target = _resolve_target(params, operation)
        made.append("countersink")

    hole_params = {"d": d, "h": length + 0.5, "origin": start, "dir": direction,
                   "operation": operation}
    if target:
        hole_params["target"] = target
    result = op_cyl(hole_params)
    made.append(kind if kind not in ("through", "thru") else "through")
    return {"kind": kind, "d": d, "depth": depth, "target": target,
            "merged_into": result.get("merged_into"), "steps": made}


def _tool_cyl(d, h, origin, direction, operation, target):
    p = {"d": d, "h": h, "origin": origin, "dir": direction, "operation": operation}
    if target:
        p["target"] = target
    return op_cyl(p)


SHAPE_OPS = {
    "cyl": op_cyl,
    "cone": op_cone,
    "sphere": op_sphere,
    "box": op_box,
    "tube": op_tube,
}


def op_pattern(params):
    """圆周 / 线性阵列：把同一个基本体按角度或位移重复生成，逐个并入目标实体。

    不依赖任何"复制实体"API（这版内核里普遍不可用），直接重建几何，
    所以对孔、凸台、肋、槽这类规则特征覆盖率最高。
    """
    kind = str(params.get("type") or "circular").strip().lower()
    count = int(params.get("count") or 0)
    if count < 1:
        raise ValueError("count 至少为 1")
    if count > 200:
        raise ValueError("count 上限 200，再多请拆成多次调用")
    shape = dict(params.get("shape") or {})
    if not shape:
        raise ValueError("需要 shape 描述被阵列的基本体，如 {\"kind\":\"cyl\",\"d\":8,\"h\":60}")
    shape_kind = str(shape.pop("kind", "cyl")).strip().lower()
    builder = SHAPE_OPS.get(shape_kind)
    if builder is None:
        raise ValueError("shape.kind 只支持 %s" % ", ".join(sorted(SHAPE_OPS.keys())))

    operation = str(params.get("operation") or "create").strip().lower()
    target = _resolve_target(params, operation)
    base_origin = _pair(shape.get("origin"), (0.0, 0.0, 0.0))
    base_dir = _pair(shape.get("dir"), (0.0, 0.0, 1.0))

    placed = []
    if kind in ("circular", "circle", "圆周", "环形"):
        center = _pair(params.get("center"), (0.0, 0.0, 0.0))
        axis = _pair(params.get("axis"), (0.0, 0.0, 1.0))
        total = float(params.get("angle") if params.get("angle") is not None else 360.0)
        start = float(params.get("start_angle") or 0.0)
        full = abs(abs(total) - 360.0) < 1e-6
        divisor = count if full else max(count - 1, 1)
        for i in range(count):
            ang = start + total * i / float(divisor)
            placed.append((_rotate_point(base_origin, center, axis, ang),
                           _rotate_vec(base_dir, axis, ang)))
    elif kind in ("linear", "线性"):
        step = _pair(params.get("step"), (0.0, 0.0, 0.0))
        if step == [0.0, 0.0, 0.0]:
            raise ValueError("线性阵列需要 step，如 [20,0,0]")
        for i in range(count):
            placed.append(([base_origin[j] + step[j] * i for j in range(3)], list(base_dir)))
    else:
        raise ValueError("type 只支持 circular / linear")

    tags = []
    for (origin_i, dir_i) in placed:
        sub = dict(shape)
        sub["origin"] = origin_i
        if shape_kind not in ("sphere", "box"):
            sub["dir"] = dir_i
        sub["operation"] = operation
        if target:
            sub["target"] = target
        outcome = builder(sub)
        tags.append(outcome.get("tag"))
        if outcome.get("merged_into"):
            target = outcome["merged_into"]
    return {"type": kind, "count": count, "tags": tags, "target": target,
            "body_count": len(bodies())}


def op_shaft(params):
    """阶梯轴：按分段直径一次旋转成型（单特征，不是多段圆柱叠加）。"""
    segments = params.get("segments") or []
    if not segments:
        raise ValueError("需要 segments，如 [{\"d\":40,\"len\":80},{\"d\":30,\"len\":50}]")
    radii = []
    total = 0.0
    for seg in segments:
        d = float(seg["d"])
        length = float(seg["len"])
        if d <= 0 or length <= 0:
            raise ValueError("每段的 d 与 len 都必须大于 0")
        radii.append((d / 2.0, total, total + length))
        total += length

    points = [(0.0, 0.0, 0.0), (0.0, 0.0, radii[0][0])]
    for (r, x0, x1) in radii:
        if abs(points[-1][2] - r) > 1e-9:
            points.append((x0, 0.0, points[-1][2]))
            points.append((x0, 0.0, r))
        points.append((x1, 0.0, r))
    points.append((total, 0.0, 0.0))
    points.append((0.0, 0.0, 0.0))

    before = set(body_tags())
    axis_point = _pair(params.get("axis_point"), (0.0, 0.0, 0.0))
    profile_pts, lines = _profile_lines([list(p) for p in points])
    UF.Modl.CreateRevolved(
        [line.Tag for line in lines],
        ["0", "360"],
        axis_point,
        [1.0, 0.0, 0.0],
        UF.Modl.FeatureSigns.NULLSIGN,
    )
    body = _new_body(before)
    volume = sum(math.pi * (r * r) * (x1 - x0) for (r, x0, x1) in radii)
    out = _finish_body(body, params)
    out["segments"] = len(segments)
    out["length"] = round(total, 3)
    out["expected_volume"] = round(volume, 3)
    return out


# --------------------------------------------------------------------------
# 布尔 / 特征
# --------------------------------------------------------------------------

def op_boolean(params):
    target = str(params["target"])
    tool = str(params["tool"])
    operation = str(params.get("operation", "subtract")).lower()
    if operation not in BOOLEAN_TYPES:
        raise ValueError("operation 必须是 unite/subtract/intersect")
    _apply_boolean(target, find_body(tool), operation)
    return {"tag": target, "operation": operation}


def _edge_collector(edges):
    collector = part().ScCollectors.CreateCollector()
    rule = part().ScRuleFactory.CreateRuleEdgeDumb(edges)
    collector.ReplaceRules([rule], False)
    return collector


def _face_center(face):
    """面中心：用该面所有边的顶点做平均。

    NXOpen 这版没有 Face.GetBoundingBox，也没有 UF_MODL_ask_face_data，
    只能借边顶点反推位置——对平面（方块六面）完全准确，对曲面是近似。
    """
    pts = []
    try:
        for edge in face.GetEdges():
            try:
                for p in edge.GetVertices():
                    pts.append((p.X, p.Y, p.Z))
            except Exception:
                continue
    except Exception:
        return None
    if not pts:
        return None
    return tuple(sum(p[i] for p in pts) / float(len(pts)) for i in range(3))


def _pick_faces(body, keywords):
    """按 top/bottom/left/right/front/back 或面 tag 挑面。

    位置按面中心判断：top 取 Z 最大的面，以此类推（X=右、Y=后、Z=上）。
    """
    faces = list(body.GetFaces())
    if not faces:
        raise RuntimeError("实体没有面")
    centers = [(face, _face_center(face)) for face in faces]
    axis_of = {"left": (0, False), "right": (0, True), "front": (1, False),
               "back": (1, True), "bottom": (2, False), "top": (2, True)}
    picked = []
    for item in keywords:
        key = str(item).strip()
        low = key.lower()
        if low in axis_of:
            axis, want_max = axis_of[low]
            candidates = [(c, f) for f, c in centers if c is not None]
            if not candidates:
                raise RuntimeError("无法定位面位置，请改传面 tag")
            best = max(candidates, key=lambda cf: cf[0][axis] if want_max else -cf[0][axis])
            chosen = best[1]
        else:
            chosen = None
            for face in faces:
                if str(face.Tag) == key:
                    chosen = face
                    break
            if chosen is None:
                raise RuntimeError("找不到面 tag=%s" % key)
        if chosen not in picked:
            picked.append(chosen)
    return picked


def op_thicken(params):
    """片体加厚成实体。

    实测关键：ThickenBuilder 的 Tolerance 默认值无效，不显式设 0.01 一律报
    "不能加厚。"；设上就正常出实体（同一个坑在抽壳上表现为"公差错误"）。
    """
    thickness = float(params.get("thickness") or 0)
    if thickness <= 0:
        raise ValueError("thickness 必须大于 0（mm）")

    face_tags = params.get("faces") or []
    if isinstance(face_tags, str):
        face_tags = [face_tags]
    if face_tags:
        wanted = set(str(t) for t in face_tags)
        faces = []
        for body in bodies():
            for face in body.GetFaces():
                if str(face.Tag) in wanted:
                    faces.append(face)
        if not faces:
            raise RuntimeError("没有找到任何指定 tag 的面")
    else:
        target = params.get("body")
        body = find_body(target) if target else None
        if body is None:
            sheets = [b for b in bodies() if b.IsSheetBody]
            if len(sheets) != 1:
                raise ValueError("当前有 %d 个片体，请用 body 指定要加厚的那一个" % len(sheets))
            body = sheets[0]
        faces = list(body.GetFaces())
        if not faces:
            raise RuntimeError("该体没有面")

    builder = part().Features.CreateThickenBuilder(NXOpen.Features.Feature.Null)
    try:
        rule = part().ScRuleFactory.CreateRuleFaceDumb(faces)
        builder.FaceCollector.ReplaceRules([rule], False)
        builder.FirstOffset.RightHandSide = _f(thickness)
        builder.Tolerance = float(params.get("tolerance") or 0.01)
        if params.get("reverse"):
            builder.ReverseDirection = True
        feat = builder.Commit()
    finally:
        builder.Destroy()

    try:
        SESSION.UpdateManager.DoUpdate(0)
    except Exception:
        pass

    solids = [b for b in bodies() if not b.IsSheetBody]
    result = {
        "feature": str(feat.Tag) if feat else None,
        "thickness": thickness,
        "face_count": len(faces),
        "solid_count": len(solids),
    }
    if solids:
        try:
            result["volume_mm3"] = round(_mass_of(solids).Volume, 3)
        except Exception:
            pass
    return result


def op_shell(params):
    """抽壳：把实体掏成等壁厚的壳体（外壳件的主力指令）。

    remove 支持方向词 top/bottom/left/right/front/back（按面中心取极值）
    或具体面 tag；不传则整体闭合中空。
    """
    target = params.get("body")
    body = find_body(target) if target else None
    if body is None:
        solids = [b for b in bodies() if not b.IsSheetBody]
        if len(solids) != 1:
            raise ValueError("当前有 %d 个实体，请用 body 指定要抽壳的那一个" % len(solids))
        body = solids[0]
    if body.IsSheetBody:
        raise ValueError("抽壳只对实体生效；片体请用其他方式加厚")

    thickness = float(params.get("thickness") or 0)
    if thickness <= 0:
        raise ValueError("thickness 必须大于 0（mm）")

    before = None
    try:
        before = _mass_of([body]).Volume
    except Exception:
        pass

    remove = params.get("remove") or []
    if isinstance(remove, str):
        remove = [remove]
    if remove:
        # 1872 Python 绑定实测：ShellBuilder.RemovedFacesCollector = None（选择器缺席），
        # 无 CreateHollowBuilder，UF 层无 shell/offset body —— 删面抽壳没有任何入口。
        # 闭合中空（不传 remove）不受影响，正常可用。
        raise ValueError(
            "1872 抽壳只支持闭合中空（不传 remove）；"
            "开口壳体请用偏移体+布尔或轮廓回转等价实现（详见 docs/06-geometry-tools.md）")
    removed = []

    builder = part().Features.CreateShellBuilder(NXOpen.Features.Feature.Null)
    try:
        builder.Body = body
        builder.DefaultThickness.RightHandSide = _f(thickness)
        try:
            builder.Tolerance = float(params.get("tolerance") or 0.01)
        except Exception:
            pass
        if removed:
            removed = [f for f in removed if f is not None]  # 坏 tag 过滤, 防 None.ReplaceRules 崩
        if removed:
            rule = part().ScRuleFactory.CreateRuleFaceDumb(removed)
            builder.RemovedFacesCollector.ReplaceRules([rule], False)
        feat = builder.Commit()
    finally:
        builder.Destroy()

    try:
        SESSION.UpdateManager.DoUpdate(0)
    except Exception:
        pass

    after = None
    try:
        after = _mass_of([body]).Volume
    except Exception:
        pass

    result = {
        "feature": str(feat.Tag) if feat else None,
        "thickness": thickness,
        "open_faces": len(removed),
        "face_tags": [str(f.Tag) for f in removed],
        "volume_before_mm3": round(before, 3) if before else None,
        "volume_after_mm3": round(after, 3) if after else None,
    }
    result.update(_finish_body(body, {}))
    return result


def op_fillet(params):
    tags = params.get("edges")
    if not tags:
        raise ValueError("需要 edge tags，请先用 nx_edges 查询")
    radius = _f(params["r"])
    edges = [find_edge(t) for t in tags]
    builder = part().Features.CreateEdgeBlendBuilder(NXOpen.Features.EdgeBlend.Null)
    try:
        builder.AddChainset(_edge_collector(edges), radius)
        feat = _commit(builder)
    finally:
        builder.Destroy()
    return {"feature": feat.Name or "", "count": len(edges)}


def op_chamfer(params):
    tags = params.get("edges")
    if not tags:
        raise ValueError("需要 edge tags，请先用 nx_edges 查询")
    offset = _f(params["offset"])
    edges = [find_edge(t) for t in tags]
    builder = part().Features.CreateChamferBuilder(NXOpen.Features.Chamfer.Null)
    try:
        builder.SmartCollector = _edge_collector(edges)
        try:
            builder.OffsetMethod = NXOpen.Features.ChamferBuilder.OffsetMethodType.SymmetricOffsets
        except Exception:
            pass
        try:
            builder.FirstOffset.RightHandSide = offset
        except Exception:
            builder.FirstOffset = offset
        try:
            builder.SecondOffset.RightHandSide = offset
        except Exception:
            pass
        feat = _commit(builder)
    finally:
        builder.Destroy()
    return {"feature": feat.Name or "", "count": len(edges)}


def _all_edges():
    result = []
    for body in bodies():
        result.extend(list(body.GetEdges()))
    return result


def find_edge(tag):
    key = str(tag)
    for edge in _all_edges():
        if str(edge.Tag) == key:
            return edge
    raise RuntimeError("找不到边 tag=%s" % key)


def op_edges(params):
    body = find_body(params["body"]) if params.get("body") else None
    edges = list(body.GetEdges()) if body else _all_edges()
    items = []
    for edge in edges:
        entry = {"tag": str(edge.Tag)}
        try:
            entry["length"] = round(edge.GetLength(), 3)
        except Exception:
            entry["length"] = None
        try:
            entry["vertices"] = [[round(p.X, 3), round(p.Y, 3), round(p.Z, 3)]
                                 for p in edge.GetVertices()]
        except Exception:
            entry["vertices"] = []
        items.append(entry)
    items.sort(key=lambda item: item.get("length") or 0.0, reverse=True)
    return {"count": len(items), "edges": items}


# --------------------------------------------------------------------------
# 查询
# --------------------------------------------------------------------------

def _mass_of(objects):
    kg = part().UnitCollection.FindObject("Kilogram")
    props = part().MeasureManager.NewMassProperties([kg], 0.99, objects)
    return props


def op_measure(params):
    targets = params.get("tags")
    if targets:
        selected = [find_body(tag) for tag in targets]
    else:
        selected = bodies()
    items = []
    for body in selected:
        entry = body_info(body)
        try:
            props = _mass_of([body])
            entry["volume_mm3"] = round(props.Volume, 3)
            entry["area_mm2"] = round(props.Area, 3)
            entry["mass_kg"] = round(props.Mass, 6)
        except Exception as error:
            entry["measure_error"] = str(error)
        items.append(entry)
    total = {"count": len(items), "bodies": items}
    if len(items) > 1:
        try:
            props = _mass_of(selected)
            total["total"] = {
                "volume_mm3": round(props.Volume, 3),
                "area_mm2": round(props.Area, 3),
                "mass_kg": round(props.Mass, 6),
            }
        except Exception as error:
            total["total_error"] = str(error)
    return total


def op_inspect(params):
    current = part()
    feature_items = []
    for feature in current.Features:
        feature_items.append({
            "tag": str(feature.Tag),
            "type": str(feature.FeatureType),
            "name": feature.Name or "",
        })
    path = ""
    try:
        path = str(current.FullPath)
    except Exception:
        path = ""
    return {
        "part_name": current.Name,
        "part_path": path,
        "units": str(current.PartUnits),
        "body_count": len(bodies()),
        "feature_count": len(feature_items),
        "bodies": [body_info(b) for b in bodies()],
        "features": feature_items,
    }


# --------------------------------------------------------------------------
# 文件
# --------------------------------------------------------------------------

def _close_silently(current):
    try:
        current.Close(NXOpen.BasePartCloseModified.CloseModified.CloseModified,
                      NXOpen.BasePartCloseModified.CloseModified.Ignore)
    except Exception:
        pass


def _new_display(label):
    """NewDisplay 的 label 会当成文件名落到当前目录，所以统一放到临时目录里，避免污染工作区。"""
    import tempfile
    import time
    folder = os.path.join(tempfile.gettempdir(), "nx-mcp-v2")
    if not os.path.isdir(folder):
        os.makedirs(folder)
    safe = label if label.replace("_", "").isalnum() else "nx_mcp_v2"
    name = os.path.join(folder, "%s_%d.prt" % (safe, int(time.time() * 1000) % 100000000))
    return SESSION.Parts.NewDisplay(name, NXOpen.Part.Units.Millimeters)


def op_new_part(params):
    label = str(params.get("label") or params.get("name") or STATE["label"])
    if not label.replace("_", "").isalnum():
        label = "nx_mcp_v2"
    current = _new_display(label)
    STATE["part"] = current
    STATE["marks"] = []
    return {"part_name": current.Name, "units": "mm"}


def _find_open_part(path):
    """按绝对路径在会话里找已加载的零件；OpenBaseDisplay 对已打开文件会报"文件已存在"。"""
    wanted = os.path.normcase(os.path.abspath(path))
    try:
        for existing in SESSION.Parts:
            try:
                existing_path = str(existing.FullPath)
            except Exception:
                continue
            if existing_path and os.path.normcase(existing_path) == wanted:
                return existing
    except Exception:
        pass
    return None


def _activate_part(target):
    try:
        SESSION.Parts.SetDisplay(target, True, True)
    except Exception:
        pass
    SESSION.Parts.SetWork(target)
    STATE["part"] = target
    STATE["marks"] = []


def op_open_part(params):
    path = os.path.abspath(params["path"])
    if not os.path.isfile(path):
        raise RuntimeError("文件不存在：%s" % path)
    # 已经在这个 NX 会话里打开过就直接切过去：再 OpenBaseDisplay 一次会报"文件已存在"。
    existing = _find_open_part(path)
    if existing is not None:
        _activate_part(existing)
        return {"part_name": existing.Name, "part_path": str(existing.FullPath),
                "body_count": len(bodies()), "reused_open_session": True}

    loaded, status = SESSION.Parts.OpenBaseDisplay(path)
    SESSION.Parts.SetWork(loaded)
    STATE["part"] = loaded
    STATE["marks"] = []
    try:
        status.Dispose()
    except Exception:
        pass
    return {"part_name": loaded.Name, "part_path": str(loaded.FullPath),
            "body_count": len(bodies())}


IMPORT_FORMATS = {
    ".stp": "step",
    ".step": "step",
    ".igs": "iges",
    ".iges": "iges",
    ".x_t": "parasolid",
    ".x_b": "parasolid",
    ".prt": "part",
}


def op_import(params):
    """导入外部模型文件（STEP / IGES / Parasolid / .prt）。

    走 OpenBaseDisplay：NX 按扩展名自己调转换器，比 DexManager 的 Importer 靠谱——
    那套 Importer.Commit() 在这里既不报错也不产生任何几何（实测 6 种配置全空），
    而 OpenBaseDisplay 打开同一个 STEP 拿到 9 个实体。
    """
    raw = params.get("path")
    if not raw:
        raise ValueError("需要 path（要导入的文件路径）")
    path = os.path.abspath(str(raw))
    if not os.path.isfile(path):
        raise RuntimeError("文件不存在：%s" % path)

    ext = os.path.splitext(path)[1].lower()
    fmt = IMPORT_FORMATS.get(ext)
    if fmt is None:
        raise ValueError("不支持的格式 %s；支持 %s" % (
            ext or "(无扩展名)", " ".join(sorted(IMPORT_FORMATS.keys()))))

    if fmt == "part":
        return op_open_part({"path": path})

    # NX 打开 STEP 时会自动在源目录生成 <名字>_<扩展名>.prt 并把它当零件路径，
    # 所以"是否已打开"要按这个派生路径判断，按 .stp 原路径比对永远匹配不上。
    derived = os.path.join(os.path.dirname(path),
                           "%s_%s.prt" % (os.path.splitext(os.path.basename(path))[0], ext[1:]))
    existing = _find_open_part(derived)
    if existing is not None:
        loaded = existing
        _activate_part(existing)
        reused = True
    else:
        loaded, status = SESSION.Parts.OpenBaseDisplay(path)
        try:
            status.Dispose()
        except Exception:
            pass
        _activate_part(loaded)
        reused = False

    all_bodies = list(loaded.Bodies)
    solids = [b for b in all_bodies if not b.IsSheetBody]
    sheets = [b for b in all_bodies if b.IsSheetBody]
    detail = []
    for body in all_bodies[:12]:
        item = body_info(body)
        try:
            item["volume_mm3"] = round(_mass_of([body]).Volume, 3)
        except Exception:
            item["volume_mm3"] = None
        detail.append(item)

    result = {
        "format": fmt,
        "source": path,
        "part_name": loaded.Name,
        "part_path": str(loaded.FullPath),
        "body_count": len(all_bodies),
        "solid_count": len(solids),
        "sheet_count": len(sheets),
        "feature_count": len(list(loaded.Features)),
        "bodies": detail,
        "reused_open_session": reused,
    }

    save_to = params.get("save_to")
    if save_to:
        target = os.path.abspath(str(save_to))
        if not target.lower().endswith(".prt"):
            target += ".prt"
        directory = os.path.dirname(target)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory)
        target, renamed_from = _resolve_save_path(target, params)
        saved = loaded.SaveAs(target)
        try:
            saved.Dispose()
        except Exception:
            pass
        result["saved_to"] = target
        result["file_size"] = os.path.getsize(target) if os.path.isfile(target) else 0
        if renamed_from:
            result["renamed_from"] = renamed_from

    if params.get("fit", True):
        try:
            _fit_view(SESSION.Parts.Display.Views.WorkView, 0.65)
        except Exception:
            pass
    return result


def _resolve_save_path(path, params):
    """目标已存在时：overwrite=True 就覆盖；否则自动加 _2/_3 后缀。

    NX 的 SaveAs 遇到已存在文件会抛 NXException("File already exists")，
    直接冒给用户很不友好，也打断批处理流程。
    """
    if params.get("overwrite") or not os.path.isfile(path):
        return path, None
    root, ext = os.path.splitext(path)
    for index in range(2, 1000):
        candidate = "%s_%d%s" % (root, index, ext)
        if not os.path.isfile(candidate):
            return candidate, path
    raise RuntimeError("同名文件过多（已到 _999），请显式指定另一个 path")


def op_save(params):
    current = part()
    path = params.get("path")
    if not path:
        current.Save(NXOpen.BasePartSaveComponents.TrueValue,
                     NXOpen.BasePartCloseAfterSave.FalseValue)
        return {"saved": True, "part_path": str(current.FullPath)}
    path = os.path.abspath(path)
    current_path = ""
    try:
        current_path = str(current.FullPath)
    except Exception:
        current_path = ""
    renamed_from = None
    if current_path and os.path.normcase(current_path) == os.path.normcase(path):
        current.Save(NXOpen.BasePartSaveComponents.TrueValue,
                     NXOpen.BasePartCloseAfterSave.FalseValue)
    else:
        target, renamed_from = _resolve_save_path(path, params)
        status = current.SaveAs(target)
        try:
            status.Dispose()
        except Exception:
            pass
        path = target
    result = {
        "saved": True,
        "part_path": path,
        "file_size": os.path.getsize(path) if os.path.isfile(path) else 0,
    }
    if renamed_from:
        result["renamed_from"] = renamed_from
        result["note"] = "目标文件已存在，已自动改名为新文件（需要覆盖请传 overwrite=true）"
    return result


def _try_set(target, name, value):
    if value is None:
        return False
    try:
        setattr(target, name, value)
        return True
    except Exception:
        return False


def _fill_selection(creator):
    """STL/IGES 的导出对象靠选择块指定，空选择会静默生成 0 字节。"""
    block = getattr(creator, "ExportSelectionBlock", None)
    if block is None:
        return False
    try:
        block.Clear()
    except Exception:
        pass
    added = 0
    for body in bodies():
        try:
            block.Add(body)
            added += 1
        except Exception:
            pass
    return added > 0


def op_export(params):
    fmt = str(params.get("format", "step")).lower()
    destination = os.path.abspath(params["path"])
    current = part()
    source = ""
    try:
        source = str(current.FullPath)
    except Exception:
        source = ""
    if not source or not os.path.isfile(source):
        raise RuntimeError("导出前必须先保存零件")
    target_dir = os.path.dirname(destination)
    if target_dir and not os.path.isdir(target_dir):
        os.makedirs(target_dir)

    dex = SESSION.DexManager
    if fmt == "step":
        creator = dex.CreateStepCreator()
        try:
            creator.ExportAs = NXOpen.StepCreator.ExportAsOption.Ap214
            creator.ExportFrom = NXOpen.StepCreator.ExportFromOption.ExistingPart
            creator.InputFile = source
            creator.OutputFile = destination
            creator.FileSaveFlag = False
            creator.LayerMask = "1-256"
            creator.BsplineTol = 0.001
            creator.ProcessHoldFlag = True
            creator.ObjectTypes.Solids = True
            creator.ObjectTypes.Surfaces = True
            creator.Commit()
        finally:
            creator.Destroy()
    elif fmt in ("stl", "stl_binary"):
        creator = dex.CreateStlCreator()
        try:
            creator.OutputFile = destination
            _try_set(creator, "ExportDestination",
                     getattr(NXOpen.STLCreator.ExportDestinationOption, "NativeFileSystem", None))
            _try_set(creator, "OutputType", getattr(NXOpen.STLCreator.OutputTypeEnum, "Binary", None))
            _fill_selection(creator)
            _try_set(creator, "ChordalTol", 0.02)
            _try_set(creator, "AngularTol", 15.0)
            _try_set(creator, "ProcessHoldFlag", True)
            creator.Commit()
        finally:
            creator.Destroy()
    elif fmt == "iges":
        creator = dex.CreateIgesCreator()
        try:
            creator.OutputFile = destination
            _try_set(creator, "ExportFrom",
                     getattr(NXOpen.IgesCreator.ExportFromOption, "ExistingPart", None))
            _try_set(creator, "InputFile", source)
            _try_set(creator, "FileSaveFlag", False)
            _fill_selection(creator)
            _try_set(creator, "ProcessHoldFlag", True)
            creator.Commit()
        finally:
            creator.Destroy()
    else:
        raise ValueError("不支持的格式：%s（可选 step / stl / iges）" % fmt)

    if not os.path.isfile(destination) or os.path.getsize(destination) <= 0:
        raise RuntimeError("%s 导出未生成有效文件" % fmt.upper())
    if fmt == "iges":
        # IGES 只有页眉时约 700 字节、0 条几何，看起来"成功"其实什么都没导。
        # 数一下 D 段（目录段）行数，为 0 就明确报错。
        entities = 0
        try:
            handle = open(destination, "r")
            for line in handle:
                if len(line) > 72 and line[72:73] == "D":
                    entities += 1
            handle.close()
        except Exception:
            entities = -1
        if entities == 0:
            raise RuntimeError("IGES 导出为空（文件里 0 条几何实体）。NXOpen 的 IgesCreator "
                               "在本环境下没有真正产出数据，请改用 STEP（format=step）")
    return {
        "ok": True,
        "format": fmt,
        "path": destination,
        "file_size": os.path.getsize(destination),
    }


# --------------------------------------------------------------------------
# 改已有特征的参数（"拧参数"而不是推倒重建）
# --------------------------------------------------------------------------

# 特征类型 → {短参数名: builder 上的表达式属性名}
# 只收表达式型参数；原点/方向单独处理（CYLINDER/CONE 的 origin、dir）。
FEATURE_FIELDS = {
    "CYLINDER": {"d": "Diameter", "h": "Height"},
    "CONE": {"d1": "BaseDiameter", "d2": "TopDiameter", "h": "Height"},
    "SPHERE": {"d": "Diameter"},
    "BLOCK": {"l": "Length", "w": "Width", "h": "Height"},
}

FEATURE_BUILDERS = {
    "CYLINDER": lambda feature: part().Features.CreateCylinderBuilder(feature),
    "CONE": lambda feature: part().Features.CreateConeBuilder(feature),
    "SPHERE": lambda feature: part().Features.CreateSphereBuilder(feature),
    "BLOCK": lambda feature: part().Features.CreateBlockFeatureBuilder(feature),
}

FEATURE_LABELS = {
    "CYLINDER": "圆柱", "CONE": "圆锥", "SPHERE": "球", "BLOCK": "方块",
    "HOLE": "孔", "UNITE": "布尔求和", "SUBTRACT": "布尔求差", "BLEND": "边倒圆",
    "CHAMFER": "倒斜角", "EXTRUDE": "拉伸", "REVOLVE": "回转",
}


def find_feature(tag):
    """按特征 tag 取特征；传的是实体 tag 时，回退到生成该实体的那个特征。"""
    key = str(tag)
    for feature in part().Features:
        if str(feature.Tag) == key:
            return feature
    for body in bodies():
        if str(body.Tag) == key:
            try:
                owners = list(body.GetFeatures())
            except Exception:
                owners = []
            if owners:
                return owners[0]
    known = ", ".join("%s(%s)" % (str(f.Tag), str(f.FeatureType))
                      for f in list(part().Features)[:20])
    raise RuntimeError("找不到特征 tag=%s（当前特征：%s）" % (key, known))


def _read_param(builder, attribute):
    """读 builder 上的参数：优先当表达式读，退化成纯数值属性。"""
    target = getattr(builder, attribute)
    try:
        return target.RightHandSide
    except Exception:
        pass
    try:
        return str(float(target))
    except Exception:
        return str(target)


def _read_feature_fields(builder, fields):
    values = {}
    for key, attribute in fields.items():
        try:
            values[key] = _read_param(builder, attribute)
        except Exception:
            values[key] = None
    return values


def _write_param(builder, attribute, value):
    """写 builder 参数：Expression 走 RightHandSide/Value，纯数值属性直接赋值。"""
    target = getattr(builder, attribute)
    if hasattr(target, "RightHandSide"):
        try:
            target.RightHandSide = _f(value)
            return target.RightHandSide
        except Exception:
            pass
        try:
            target.Value = float(value)
            return target.RightHandSide
        except Exception:
            pass
    setattr(builder, attribute, float(value))
    return str(getattr(builder, attribute))


def op_params(params):
    """读一个特征现在的参数值。改之前先看一眼，避免瞎猜。"""
    feature = find_feature(params.get("feature"))
    kind = str(feature.FeatureType).upper()
    fields = FEATURE_FIELDS.get(kind)
    factory = FEATURE_BUILDERS.get(kind)
    if not fields or factory is None:
        raise ValueError("%s(%s) 暂不支持读参数；支持：%s" % (
            kind, FEATURE_LABELS.get(kind, kind), ", ".join(sorted(FEATURE_FIELDS.keys()))))
    builder = factory(feature)
    try:
        values = _read_feature_fields(builder, fields)
        extra = {}
        for attribute in ("Origin", "Direction", "Center"):
            try:
                extra[attribute] = str(getattr(builder, attribute))
            except Exception:
                pass
    finally:
        builder.Destroy()
    return {"feature": str(feature.Tag), "type": kind,
            "type_label": FEATURE_LABELS.get(kind, kind),
            "values": values, "geometry": extra}


def op_set_param(params):
    """改已有特征的参数并更新整个模型（下游布尔/倒圆一起重算）。"""
    feature = find_feature(params.get("feature"))
    kind = str(feature.FeatureType).upper()
    fields = FEATURE_FIELDS.get(kind)
    factory = FEATURE_BUILDERS.get(kind)
    if not fields or factory is None:
        raise ValueError("%s(%s) 暂不支持改参数；支持：%s" % (
            kind, FEATURE_LABELS.get(kind, kind), ", ".join(sorted(FEATURE_FIELDS.keys()))))

    values = params.get("values") or {}
    if not values:
        raise ValueError("需要 values，例如 {\"d\": 55, \"h\": 40}；可用参数：%s"
                         % ", ".join(sorted(fields.keys())))
    unknown = [k for k in values if str(k).lower() not in fields]
    if unknown:
        raise ValueError("不认识的参数 %s；%s 可用参数：%s"
                         % (", ".join(map(str, unknown)), kind, ", ".join(sorted(fields.keys()))))

    builder = factory(feature)
    changed = {}
    try:
        previous = _read_feature_fields(builder, fields)
        if kind == "BLOCK":
            # 方块单独处理：单个 Length/Width/Height 赋值在这版内核里不落到特征上，
            # 必须凑齐三个尺寸一次性 SetOriginAndLengths。
            def _pick(key):
                if str(key) in values:
                    return float(values[str(key)])
                return float(previous.get(str(key)) or 10.0)
            length, width, height = _pick("l"), _pick("w"), _pick("h")
            point = getattr(builder, "Origin")
            builder.SetOriginAndLengths(npt(point.X, point.Y, point.Z),
                                        _f(length), _f(width), _f(height))
            for key, value in (("l", length), ("w", width), ("h", height)):
                if str(key) in values:
                    changed[key] = {"from": previous.get(key), "to": _f(value)}
        else:
            for key, value in values.items():
                attribute = fields[str(key).lower()]
                changed[str(key)] = {"from": previous.get(str(key).lower()),
                                     "to": _write_param(builder, attribute, value)}
        origin = params.get("origin")
        direction = params.get("dir")
        if origin is not None or direction is not None:
            if origin is None or direction is None:
                raise ValueError("改位置需要同时给 origin 和 dir（单位 mm，dir 是单位向量）")
            for attribute, key in (("Origin", "origin"), ("Direction", "dir")):
                try:
                    changed[key] = str(getattr(builder, attribute))
                except Exception:
                    changed[key] = None
            _apply_axis(builder, origin, direction)
        updated = _commit(builder)
    finally:
        builder.Destroy()

    # 关键：不调这一步，表达式改了但几何不动（实测 NX1872 必须显式更新整个会话）。
    errors = None
    try:
        errors = SESSION.UpdateManager.DoUpdate(0)
    except Exception:
        pass

    return {"feature": str(feature.Tag), "type": kind,
            "type_label": FEATURE_LABELS.get(kind, kind),
            "updated_feature": str(getattr(updated, "Tag", "")),
            "changed": changed, "update_errors": errors}


def op_undo(params):
    count = int(params.get("count", 1))
    done = 0
    while done < count and STATE["marks"]:
        mark = STATE["marks"].pop()
        try:
            SESSION.UndoToMark(mark, None)
            done += 1
        except Exception:
            break
    return {"undone": done, "body_count": len(bodies())}


# 视图方向矩阵：每项是视图坐标系的 (X 右, Y 上, Z 朝观察者) 在绝对坐标系下的方向。
# 用 matrix 而不是 NXOpen.View.Canned，因为 ModelingView.Orient 只接受 Matrix3x3
# 或 (viewName, scale) 两种重载，传 Canned 枚举会报"没有匹配这些参数的过载"。
VIEW_MATRIX = {
    "front":  ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
    "back":   ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    "top":    ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "bottom": ((1, 0, 0), (0, -1, 0), (0, 0, -1)),
    "right":  ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    "left":   ((0, -1, 0), (0, 0, 1), (-1, 0, 0)),
    "iso":    ((-0.7071068, 0.7071068, 0.0), (-0.4082483, -0.4082483, 0.8164966),
               (0.5773503, 0.5773503, 0.5773503)),
    "trimetric": ((-0.7071068, 0.7071068, 0.0), (-0.4082483, -0.4082483, 0.8164966),
                  (0.5773503, 0.5773503, 0.5773503)),
}


def _display_view():
    """返回屏幕上真正显示的那个工作视图（不是建模视图集合里的副本）。"""
    try:
        display = SESSION.Parts.Display
        if display is not None:
            return display.Views.WorkView
    except Exception:
        pass
    return part().ModelingViews.WorkView


def _fit_view(view, fraction=0.65):
    """UF_VIEW_fit_view：fraction 是视图占视口的比例（0~1），越接近 1 越满。

    NXOpen 的 view.Fit() 在 NX1872 里对显示视图不生效（常把模型顶出画面），
    必须走 UF 这条路才真的把整个模型框进来。实测缩放比例 ≈ fraction × 1.05。
    """
    try:
        uf = UF.UFSession.GetUFSession()
        uf.View.FitView(view.Tag, float(fraction))
        return True
    except Exception:
        try:
            view.Fit()
            return True
        except Exception:
            return False


def _regen():
    try:
        UF.UFSession.GetUFSession().Disp.RegenerateDisplay()
    except Exception:
        pass


def op_view(params):
    """控制 NX 画面：定向、缩放到全览、缩放比例。可视化巡检用。"""
    view = _display_view()
    action = str(params.get("action") or "fit").strip().lower()
    fraction = float(params.get("fraction") or 0.65)
    fitted = None

    if action in ("orient", "look", "direction", "view"):
        name = str(params.get("orient") or params.get("direction") or "iso").strip().lower()
        matrix = VIEW_MATRIX.get(name)
        if matrix is None:
            raise ValueError("orient 只支持 %s" % ", ".join(sorted(VIEW_MATRIX.keys())))
        m = NXOpen.Matrix3x3()
        (ax, ay, az) = matrix
        m.Xx, m.Xy, m.Xz = ax
        m.Yx, m.Yy, m.Yz = ay
        m.Zx, m.Zy, m.Zz = az
        view.Orient(m)
        if params.get("fit", True):
            fitted = _fit_view(view, fraction)
    elif action == "fit":
        fitted = _fit_view(view, fraction)
    elif action == "zoom":
        factor = float(params.get("scale") or 1.0)
        if factor <= 0:
            raise ValueError("scale 必须为正数")
        uf = UF.UFSession.GetUFSession()
        uf.View.ZoomView(view.Tag, factor)
    else:
        raise ValueError("action 只支持 fit / orient / zoom")

    _regen()
    scale = None
    try:
        scale = float(UF.UFSession.GetUFSession().View.AskZoomScale(view.Tag))
    except Exception:
        pass
    return {"action": action, "view": view.Name, "fitted": fitted,
            "orient": params.get("orient"), "scale": scale}


def op_exec(params):
    code = str(params.get("code") or "")
    if not code.strip():
        raise ValueError("code 不能为空")
    current = STATE["part"]
    if current is None:
        current = _new_display("nx_mcp_exec")
        STATE["part"] = current
    scope = {
        "__name__": "__nx_mcp_exec__",
        "NXOpen": NXOpen,
        "UF": UF,
        "session": SESSION,
        "part": current,
        "npt": npt,
        "nvec": nvec,
        "bodies": bodies,
        "find_body": find_body,
        "result": {},
    }
    exec(compile(code, "<nx_mcp_exec>", "exec"), scope)
    return {"value": scope.get("result", {})}


def op_batch(params):
    """一次 socket 往返内顺序执行多条指令，复杂装配的默认走法。"""
    steps = params.get("ops") or []
    if not isinstance(steps, list):
        raise ValueError("ops 必须是数组")
    stop_on_error = bool(params.get("stop_on_error", True))
    results = []
    for index, step in enumerate(steps):
        payload = dispatch((step or {}).get("op"), (step or {}).get("params") or {})
        results.append({"index": index, "op": (step or {}).get("op"), "result": payload})
        if payload.get("ok") is False and stop_on_error:
            return {
                "ok": False,
                "failed_index": index,
                "failed_op": (step or {}).get("op"),
                "error": payload.get("error"),
                "results": results,
            }
    return {"ok": True, "executed": len(results), "results": results}


def _tube_along_x(d, h, x, sign=1.0):
    return op_cyl({"d": d, "h": h, "origin": [x, 0.0, 0.0], "dir": [sign, 0.0, 0.0]})["tag"]


def _cone_along_x(d1, d2, h, x, sign=1.0):
    return op_cone({"d1": d1, "d2": d2, "h": h, "origin": [x, 0.0, 0.0],
                    "dir": [sign, 0.0, 0.0]})["tag"]


def op_vpulley(params):
    """整只 B 型 V 带轮：加厚毛坯 -> 逐槽切底槽 -> 双侧楔形斜壁刀 -> 修外径 -> 轮毂 -> 减重孔 -> 轴孔 -> 键槽。

    槽形为真实梯形（斜壁），不是矩形近似。几何参数按 GB/T 13575 B 型：
    bd=14, ha=3.5, hf=8.5, e=19, f=12.5，外径 = 基准直径 + 2*ha。
    """
    dd = float(params.get("pitch_d", 140.0))
    bore = float(params.get("bore", 42.0))
    grooves = int(params.get("grooves", 7))
    alpha = float(params.get("angle", 34.0))
    hub_d = float(params.get("hub_d", 90.0))
    hub_w = float(params.get("hub_w", 0.0)) or ((grooves - 1) * 19.0 + 25.0)
    key_w = float(params.get("key_w", 12.0))
    key_h = float(params.get("key_h", 4.3))
    light_count = int(params.get("light_holes", 0))
    light_d = float(params.get("light_d", 60.0))
    light_r = float(params.get("light_r", 0.0))

    bd, ha, hf, e, f = 14.0, 3.5, 8.5, 19.0, 12.5
    Ro = dd / 2.0 + ha
    B = (grooves - 1) * e + 2.0 * f
    tan_half = math.tan(math.radians(alpha / 2.0))
    WT = bd + 2.0 * ha * tan_half
    WB = bd - 2.0 * hf * tan_half
    M = (WT - WB) / 2.0
    SL = 1.0 / tan_half
    Rbot = Ro - M * SL
    RBL = Ro + 40.0
    RT = RBL + 6.0
    ext = 8.0
    ov = 1.0

    blank = _tube_along_x(2.0 * RBL, B, -B / 2.0)
    for index in range(grooves):
        xc = -B / 2.0 + f + index * e
        ring = _tube_along_x(2.0 * RBL, WB, xc - WB / 2.0)
        inner = _tube_along_x(2.0 * Rbot, WB + 4.0, xc - WB / 2.0 - 2.0)
        _apply_boolean(ring, find_body(inner), "subtract")
        _apply_boolean(blank, find_body(ring), "subtract")
        for sign in (1.0, -1.0):
            x_edge = xc - sign * WT / 2.0
            x1 = x_edge - sign * ext
            r1 = Ro + ext * SL
            tool = _tube_along_x(2.0 * RT, ext + M, x1, sign)
            cone_tool = _cone_along_x(2.0 * (r1 + ov * SL), 2.0 * (Rbot - ov * SL),
                                      ext + M + 2.0 * ov, x1 - sign * ov, sign)
            _apply_boolean(tool, find_body(cone_tool), "subtract")
            _apply_boolean(blank, find_body(tool), "subtract")

    trim = _tube_along_x(2.0 * Ro, B + 2.0, -(B + 2.0) / 2.0)
    _apply_boolean(blank, find_body(trim), "intersect")

    hub = _tube_along_x(hub_d, hub_w, -hub_w / 2.0)
    _apply_boolean(blank, find_body(hub), "unite")

    if light_count > 0 and light_r > 0:
        for index in range(light_count):
            theta = 2.0 * math.pi * index / light_count
            x = light_r * math.cos(theta)
            y = light_r * math.sin(theta)
            tool = op_cyl({"d": light_d, "h": B + 20.0,
                           "origin": [x, y, -(B + 20.0) / 2.0], "dir": [0.0, 0.0, 1.0]})["tag"]
            _apply_boolean(blank, find_body(tool), "subtract")

    hole = _tube_along_x(bore, B + 8.0, -(B + 8.0) / 2.0)
    _apply_boolean(blank, find_body(hole), "subtract")

    if key_w > 0 and key_h > 0:
        keyway = op_box({"l": B + 8.0, "w": key_w, "h": key_h,
                         "origin": [-(B + 8.0) / 2.0, -key_w / 2.0, bore / 2.0 - 1.0]})["tag"]
        _apply_boolean(blank, find_body(keyway), "subtract")

    return {
        "tag": blank,
        "pitch_d": dd,
        "outer_d": 2.0 * Ro,
        "face_width": B,
        "grooves": grooves,
        "groove_angle": alpha,
        "bore": bore,
        "body_count": len(bodies()),
    }


def op_ping(params):
    current = STATE["part"]
    return {
        "ok": True,
        "nx_version": SESSION.GetEnvironmentVariableValue("UGII_VERSION"),
        "pid": os.getpid(),
        "part": current.Name if current is not None else None,
        "body_count": len(list(current.Bodies)) if current is not None else 0,
    }


def op_quit(params):
    if STATE["part"] is not None:
        try:
            op_save({})
        except Exception:
            pass
    return {"ok": True, "quitting": True}


HANDLERS = {
    "ping": op_ping,
    "new_part": op_new_part,
    "open_part": op_open_part,
    "import": op_import,
    "save": op_save,
    "export": op_export,
    "cyl": op_cyl,
    "cone": op_cone,
    "sphere": op_sphere,
    "box": op_box,
    "tube": op_tube,
    "extrude": op_extrude,
    "loft": op_loft,
    "revolve": op_revolve,
    "boolean": op_boolean,
    "hole": op_hole,
    "pattern": op_pattern,
    "shaft": op_shaft,
    "fillet": op_fillet,
    "shell": op_shell,
    "thicken": op_thicken,
    "chamfer": op_chamfer,
    "edges": op_edges,
    "measure": op_measure,
    "inspect": op_inspect,
    "undo": op_undo,
    "params": op_params,
    "set_param": op_set_param,
    "view": op_view,
    "exec": op_exec,
    "batch": op_batch,
    "vpulley": op_vpulley,
    "quit": op_quit,
}


def dispatch(op, params):
    handler = HANDLERS.get(op)
    if handler is None:
        return {"ok": False, "error": {"code": "NX_UNKNOWN_OP",
                                       "message": "未知指令：%s" % op,
                                       "details": {"known": sorted(HANDLERS.keys())}}}
    try:
        payload = handler(params or {})
    except Exception as error:
        return {
            "ok": False,
            "error": {
                "code": "NX_OP_FAILED",
                "message": "%s: %s" % (type(error).__name__, error),
                "details": {"traceback": traceback.format_exc()[-2000:]},
            },
        }
    if not isinstance(payload, dict):
        payload = {"value": payload}
    payload.setdefault("ok", True)
    return payload
