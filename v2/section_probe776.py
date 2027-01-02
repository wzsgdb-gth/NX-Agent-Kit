# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Read-only, bidirectional UF ray sections of one displayed metric solid.

Rows describe measured material along sampled lines, not a reconstruction
between samples. error_mm measures ray agreement and line residual only;
it is not an accuracy guarantee on NX geometry or omitted features.
"""
import math

import solid_ops


_TOL = .0001
_MAX_ROWS = 64
_MAX_HITS = 64
_MAX_INTERVALS = 512
_REASONS = {"hit_limit", "interval_limit", "invalid_hit", "tangent_or_boundary",
            "ray_disagreement", "containment_mismatch", "unresolved_gap"}


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _sub(a, b):
    return [x-y for x, y in zip(a, b)]


def _at(point, axis, distance):
    return [x+y*distance for x, y in zip(point, axis)]


def validate(spec):
    """Each sampled line is origin + offset*up + t*axis. Signed t is in mm."""
    if type(spec) is not dict or set(spec) != {"origin", "axis", "up", "offsets"}:
        raise ValueError("expected origin, axis, up, offsets")
    axis = solid_ops.axis(spec["axis"])
    up = solid_ops.axis(spec["up"])
    if abs(_dot(axis, up)) > 1e-9:
        raise ValueError("expected perpendicular section directions")
    offsets = spec["offsets"]
    if type(offsets) is not list or not 1 <= len(offsets) <= _MAX_ROWS:
        raise ValueError("expected 1..64 section offsets")
    values = [float(solid_ops.scalar(x)) for x in offsets]
    if len(set(values)) != len(values):
        raise ValueError("duplicate section offsets")
    return dict(origin=solid_ops.vector(spec["origin"]), axis=axis, up=up, offsets=values)


class _Ambiguous(Exception):
    pass


def _bounds(uf, tag):
    bounds = list(uf.ModlGeneral.AskBoundingBox(tag))
    if (len(bounds) != 6 or not all(-1e6 <= x <= 1e6 for x in bounds)
            or any(bounds[k] >= bounds[k+3] for k in range(3))):
        raise ValueError("unsupported solid bounds")
    return bounds


def _seam(m, group, body, axis, cache):
    """Require the actual incident faces and a connected fan at the hit."""
    if len(group) > 12 or body is None:
        return False
    try:
        tags = {h.HitFace for _, h in group}
        if len(tags) != len(group) or len({_dot(h.HitNormal, axis) > 0 for _, h in group}) != 1:
            return False
        if "faces" not in cache:
            faces = list(body.GetFaces())
            cache["faces"] = {f.Tag:f for f in faces} if len(faces) <= 4096 else {}
        owners = {}
        for tag in tags:
            if tag not in cache:
                edges = list(cache["faces"][tag].GetEdges())
                cache[tag] = {e.Tag for e in edges} if len(edges) <= 64 else set()
            for edge in cache[tag]:
                owners.setdefault(edge, set()).add(tag)
        connected = {next(iter(tags))}
        links = []
        for edge, pair in owners.items():
            distance = m.AskMinimumDist(edge, 0, 0, [0.,0.,0.], 1, list(group[0][1].HitPoint))[0]
            if not math.isfinite(distance) or distance < 0:
                return False
            if distance <= 1.e-7:
                if len(pair) != 2:
                    return False  # A missing neighbor at a vertex is not a seam pair.
                links.append(pair)
        for _ in tags:
            for pair in links:
                if pair & connected:
                    connected.update(pair)
        if connected != tags:
            return False
        if len(tags) == 2:
            return len(links) == 1
        # At a vertex the complete set of incident hit faces must form a cycle.
        return len(links) == len(tags) and all(
            sum(t in link for link in links) == 2 for t in tags)
    except Exception:
        return False


def _trace(m, tag, base, axis, start, sign, body, cache):
    transform = [float(i%5 == 0) for i in range(16)]
    n, hits = m.TraceARay(1, [tag], _at(base, axis, start), [sign*x for x in axis],
                          transform, _MAX_HITS+1)
    if n > _MAX_HITS:
        raise _Ambiguous("hit_limit")
    if n != len(hits or []):
        raise _Ambiguous("invalid_hit")
    distances = []
    error = 0.
    for hit in hits or []:
        pt, normal = hit.HitPoint, hit.HitNormal
        if (hit.HitBody != tag or len(pt) != 3 or len(normal) != 3
                or not all(math.isfinite(x) for x in list(pt)+list(normal))):
            raise _Ambiguous("invalid_hit")
        t = _dot(_sub(pt, base), axis)
        if not -4e6 <= t <= 4e6 or sign*(t-start) < 0:
            raise _Ambiguous("invalid_hit")
        # Test the angle independently of the UF normal's length. Scale
        # first so finite tiny or large components can be squared safely.
        scale = max(abs(x) for x in normal)
        if not scale:
            raise _Ambiguous("invalid_hit")
        scaled = [x/scale for x in normal]
        if abs(_dot(axis, scaled))/math.sqrt(_dot(scaled, scaled)) <= 1e-7:
            raise _Ambiguous("tangent_or_boundary")
        residual = _sub(pt, _at(base, axis, t))
        error = max(error, math.sqrt(_dot(residual, residual)))
        distances.append((t, hit))
    groups = []
    for t, hit in sorted(distances, key=lambda x:x[0]):
        if not groups or t-groups[-1][0][0] > 1.e-7:
            groups.append([])
        groups[-1].append((t, hit))
    seams = []
    for idx, group in enumerate(groups):
        if len(group) > 1:
            if error > 1.e-7 or not _seam(m, group, body, axis, cache):
                raise _Ambiguous("unresolved_gap")
            seams.append((idx, frozenset(h.HitFace for _,h in group)))
            error = max(error, group[-1][0]-group[0][0])
    return [group[0][0] for group in groups], error, seams


def _row(m, tag, base, axis, bounds, budget, body=None, cache=None):
    # Start on opposite sides, beyond the projected body bounding box.
    low, high = 0., 0.
    for i, v in enumerate(axis):
        a, b = (bounds[i]-base[i])*v, (bounds[i+3]-base[i])*v
        low += min(a, b)
        high += max(a, b)
    low -= 1.
    high += 1.
    cache = {} if cache is None else cache
    forward, e1, s1 = _trace(m, tag, base, axis, low, 1, body, cache)
    reverse, e2, s2 = _trace(m, tag, base, axis, high, -1, body, cache)
    if len(forward) != len(reverse) or s1 != s2:
        raise _Ambiguous("ray_disagreement")
    error = max([e1, e2]+[abs(a-b) for a, b in zip(forward, reverse)])
    if error > _TOL:
        raise _Ambiguous("ray_disagreement")
    if len(forward)%2:
        raise _Ambiguous("tangent_or_boundary")
    if len(forward)//2 > budget:
        raise _Ambiguous("interval_limit")
    coords = [low]+[(a+b)/2 for a, b in zip(forward, reverse)]+[high]
    for idx, _ in s1:
        # Independently witness the local material transition at a seam.
        hit = coords[idx+1]
        # NX can classify a point within its modelling tolerance as boundary.
        # Keep the witness clear of the next crossing, even on thin walls.
        room = min(hit-coords[idx], coords[idx+2]-hit)
        if room <= 2*_TOL:
            raise _Ambiguous("unresolved_gap")
        step = min(.005, room/3)
        for shift, state in ((-step, 1 if idx%2 else 2), (step, 2 if idx%2 else 1)):
            if m.AskPointContainment(_at(base, axis, hit+shift), tag) != state:
                raise _Ambiguous("containment_mismatch")
    intervals = []
    for index, (a, b) in enumerate(zip(coords, coords[1:])):
        if b-a <= 2*_TOL:
            raise _Ambiguous("unresolved_gap")
        if index and m.AskPointContainment(_at(base, axis, a), tag) != 3:
            raise _Ambiguous("containment_mismatch")
        state = m.AskPointContainment(_at(base, axis, (a+b)/2), tag)
        if state == 3:
            raise _Ambiguous("tangent_or_boundary")
        if state != (1 if index%2 else 2):
            raise _Ambiguous("containment_mismatch")
        if index%2:
            intervals.append([a, b])
    return intervals, error


def extract(nx, session, spec):
    p = validate(spec)
    part, display = session.Parts.Work, session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected one solid")
    tag = bodies[0].Tag
    uf = nx.UF.UFSession.GetUFSession()
    bounds = _bounds(uf, tag)
    rows, errors = [], []
    budget = _MAX_INTERVALS
    cache = {}
    for offset in p["offsets"]:
        base = _at(p["origin"], p["up"], offset)
        try:
            intervals, error = _row(uf.Modeling, tag, base, p["axis"], bounds, budget, bodies[0], cache)
        except _Ambiguous as exc:
            rows.append(dict(offset=offset, intervals=[], uncertain=True, reason=str(exc), error_mm=None))
        else:
            rows.append(dict(offset=offset, intervals=intervals, uncertain=False, reason="", error_mm=error))
            errors.append(error)
            budget -= len(intervals)
    if (not session.Parts.Work or session.Parts.Work.Tag != part.Tag or not session.Parts.Display
            or session.Parts.Display.Tag != part.Tag or [b.Tag for b in part.Bodies] != [tag]):
        raise RuntimeError("section work part changed")
    report = dict(method="uf_trace_bidirectional", units="mm", spec=p, rows=rows,
                  uncertain=len(errors) != len(rows), max_error_mm=max(errors, default=None),
                  tolerance_mm=_TOL)
    verify_report(p, report)
    return report


def _numeric(x):
    return type(x) in (int, float) and -4e6 <= x <= 4e6


def verify_report(spec, result):
    """Check schema, matching frame, limits and consistency. Does not rerun NX."""
    p = validate(spec)
    if (type(result) is not dict or set(result) != {"method", "units", "spec", "rows", "uncertain",
                                                    "max_error_mm", "tolerance_mm"}
            or result["method"] != "uf_trace_bidirectional" or result["units"] != "mm"
            or result["tolerance_mm"] != _TOL or type(result["rows"]) is not list
            or len(result["rows"]) != len(p["offsets"])):
        raise ValueError("invalid section report")
    q = validate(result["spec"])
    if (p["origin"] != q["origin"] or p["offsets"] != q["offsets"]
            or any(abs(x-y) > 1e-12 for name in ("up", "axis")
                   for x, y in zip(p[name], result["spec"][name]))):
        raise ValueError("section frame differs from request")
    count, errors = 0, []
    for offset, row in zip(p["offsets"], result["rows"]):
        if (type(row) is not dict or set(row) != {"offset", "intervals", "uncertain", "reason", "error_mm"}
                or not _numeric(row["offset"]) or row["offset"] != offset
                or type(row["intervals"]) is not list or len(row["intervals"]) > _MAX_HITS//2
                or type(row["uncertain"]) is not bool or type(row["reason"]) is not str):
            raise ValueError("invalid section row")
        if row["uncertain"]:
            if row["intervals"] or row["error_mm"] is not None or row["reason"] not in _REASONS:
                raise ValueError("invalid ambiguous section")
            continue
        if row["reason"] or not _numeric(row["error_mm"]) or not 0 <= row["error_mm"] <= _TOL:
            raise ValueError("invalid section error")
        errors.append(row["error_mm"])
        count += len(row["intervals"])
        end = -math.inf
        for span in row["intervals"]:
            if (type(span) is not list or len(span) != 2 or not all(map(_numeric, span))
                    or span[0]-end <= 2*_TOL or span[1]-span[0] <= 2*_TOL):
                raise ValueError("invalid material interval")
            end = span[1]
    if (count > _MAX_INTERVALS or result["uncertain"] is not (len(errors) < len(p["offsets"]))
            or (errors and not _numeric(result["max_error_mm"]))
            or result["max_error_mm"] != max(errors, default=None)):
        raise ValueError("invalid section summary")
    return True


def _refinement(frames, query):
    """Share one bounded sampling schedule between acquisition and replay."""
    if type(frames) is not list or not 2 <= len(frames) <= 8:
        raise ValueError("expected 2..8 refinement frames")
    specs = [validate(frame) for frame in frames]
    if sum(len(p["offsets"]) for p in specs) > _MAX_ROWS:
        raise ValueError("too many refinement endpoints")
    for spec in specs:
        offsets = spec["offsets"]
        if len(offsets) % 2 or any(a >= b for a, b in zip(offsets, offsets[1:])):
            raise ValueError("expected strictly increasing offset pairs")

    rays = 0

    def sample(index, offsets):
        nonlocal rays
        rays += len(offsets)
        # 64 endpoints + 32 pairs * (3 quarters + 2 witness points +
        # 6 further rounds of at most 2 points, plus 1 ambiguous midpoint).
        if rays > 640:
            raise ValueError("refinement ray budget exceeded")
        values = []
        for first in range(0, len(offsets), _MAX_ROWS):
            frame = dict(specs[index], offsets=offsets[first:first+_MAX_ROWS])
            report = query(index, {k: list(v) for k, v in frame.items()})
            verify_report(frame, report)
            for row in report["rows"]:
                values.append(row["reason"] if row["uncertain"] else bool(row["intervals"]))
        return values

    results = []
    for index, spec in enumerate(specs):
        offsets = spec["offsets"]
        values = sample(index, offsets)
        pairs = []
        for i in range(0, len(offsets), 2):
            left, right = [v if type(v) is bool else None for v in values[i:i+2]]
            pairs.append(dict(left=left, right=right, lo=offsets[i], hi=offsets[i+1],
                              uncertain=left is None or right is None))
        results.append(pairs)

    # Quarters consume two levels of the original eight. A midpoint that is
    # ambiguous geometrically can only be bypassed by independent material
    # evidence on both sides. Never retry a ray or infer material at that point.
    recoverable = {"tangent_or_boundary", "containment_mismatch", "ray_disagreement"}
    for index, pairs in enumerate(results):
        centered = set()
        for level in range(7):
            requests, offsets, witnesses = [], [], []
            for j, pair in enumerate(pairs):
                if pair["uncertain"] or pair["left"] == pair["right"]:
                    continue
                lo, hi = pair["lo"], pair["hi"]
                if j in centered:
                    initial = specs[index]["offsets"]
                    if hi-lo > (initial[2*j+1]-initial[2*j])/256. + 1.e-12:
                        witnesses.append((j, lo, hi))
                    continue
                mid = (lo+hi)/2.
                points = [(lo+mid)/2., mid, (mid+hi)/2.] if level == 0 else [mid]
                bounds = [lo] + points + [hi]
                if any(x >= y for x,y in zip(bounds, bounds[1:])):
                    pair["uncertain"] = True
                    continue
                requests.append((j, bounds, len(offsets)))
                offsets.extend(points)
            values = sample(index, offsets)
            for j, bounds, start in requests:
                pair = pairs[j]
                left, right = pair["left"], pair["right"]
                states = [left] + values[start:start+len(bounds)-2] + [right]
                missing = [i for i,x in enumerate(states) if type(x) is not bool]
                if missing:
                    k = missing[0]
                    if (len(missing) != 1 or states[k] not in recoverable
                            or any(x != left for x in states[:k])
                            or any(x != right for x in states[k+1:])):
                        pair["uncertain"] = True
                    else:
                        # For an ambiguous quarter, its two measured neighbors
                        # are endpoints of the half-window centered on it.
                        if level == 0 and k == 2:
                            witnesses.append((j, bounds[0], bounds[-1]))
                        else:
                            witnesses.append((j, bounds[k-1], bounds[k+1]))
                    continue
                flips = [i for i in range(len(states)-1) if states[i] != states[i+1]]
                if len(flips) != 1:
                    pair["uncertain"] = True
                    continue
                k = flips[0]
                pair.update(lo=bounds[k], hi=bounds[k+1])

            pending, offsets = [], []
            for j, lo, hi in sorted(witnesses):
                mid = (lo+hi)/2.
                a, b = mid-(hi-lo)/8., mid+(hi-lo)/8.
                if not lo < a < mid < b < hi:
                    pairs[j]["uncertain"] = True
                    continue
                pending.append((j, a, b))
                offsets.extend([a, b])
            values = sample(index, offsets)
            for k, (j, a, b) in enumerate(pending):
                pair = pairs[j]
                if values[2*k:2*k+2] != [pair["left"], pair["right"]]:
                    pair["uncertain"] = True
                else:
                    pair.update(lo=a, hi=b)
                    centered.add(j)
    return results


def refine(frames, measure):
    """Measure endpoints and bracket transitions with bounded independent probes."""
    groups = []

    def query(index, frame):
        report = measure(frame)
        if index == len(groups):
            groups.append([])
        groups[index].append(report)
        return report

    _refinement(frames, query)
    return groups


def verify_refinement(frames, groups):
    """Replay all brackets. Neither uniqueness of a crossing nor provenance is inferred."""
    if (type(frames) is not list or type(groups) is not list
            or not 2 <= len(groups) == len(frames) <= 8
            or any(type(g) is not list or not 1 <= len(g) <= 16 for g in groups)):
        raise ValueError("invalid refinement groups")
    used = [0]*len(groups)

    def query(index, frame):
        if used[index] >= len(groups[index]):
            raise ValueError("missing refinement report")
        report = groups[index][used[index]]
        used[index] += 1
        return report

    results = _refinement(frames, query)
    if any(n != len(g) for n, g in zip(used, groups)):
        raise ValueError("unexpected refinement report")
    return results


def guard_frames(frame):
    """Sample the open gaps between successive edge brackets, in offset order."""
    p = validate(frame)
    xs = p["offsets"]
    if not 4 <= len(xs) <= 64 or len(xs) % 4 or any(a >= b for a, b in zip(xs, xs[1:])):
        raise ValueError("expected 2..32 even, ordered projection edge pairs")
    points = []
    for a, b in zip(xs[1::2], xs[2::2]):
        q, m, r = (a + (b-a)*f for f in (.25, .5, .75))
        if not a < q < m < r < b:
            raise ValueError("insufficient resolution between projection brackets")
        points.extend((q, m, r))
    return [dict(p, offsets=points[i:i+_MAX_ROWS]) for i in range(0, len(points), _MAX_ROWS)]


def guarded_refine(frames, measure):
    """Collect the original bounded edge probes plus independent gap samples."""
    if type(frames) is not list or not 2 <= len(frames) <= 8:
        raise ValueError("expected 2..8 guarded frames")
    plans = [guard_frames(frame) for frame in frames]
    edges = refine(frames, measure)
    groups = []
    for edge, plan in zip(edges, plans):
        guards = []
        for frame in plan:
            report = measure({k: list(v) for k, v in frame.items()})
            verify_report(frame, report)
            guards.append(report)
        groups.append(dict(edges=edge, guards=guards))
    return groups


def verify_guarded(frames, groups):
    """Replay all probes, preserving ambiguous gap rows for the caller."""
    if (type(frames) is not list or type(groups) is not list
            or not 2 <= len(groups) == len(frames) <= 8
            or any(type(g) is not dict or set(g) != {"edges", "guards"} for g in groups)):
        raise ValueError("invalid guarded refinement groups")
    plans = [guard_frames(frame) for frame in frames]
    edges = verify_refinement(frames, [g["edges"] for g in groups])
    rows = []
    for group, plan in zip(groups, plans):
        guards = group["guards"]
        if type(guards) is not list or len(guards) != len(plan):
            raise ValueError("missing or extra guard reports")
        samples = []
        for frame, report in zip(plan, guards):
            verify_report(frame, report)
            samples.extend(report["rows"])
        rows.append(samples)
    return edges, rows


def cross_plan(frame, observations, edge_reports):
    """Plan diagnostic transverse lines from an already replayed edge group.

    O+s*up+t*axis becomes O+t*axis+s*up. Preserve signed local depths.
    A transverse hit can witness material but cannot certify the silhouette.
    """
    p = validate(frame)
    offsets = p["offsets"]
    if len(observations)*2 != len(offsets):
        raise ValueError("expected one bracket per projection edge")
    rows = {r["offset"]: r for report in edge_reports for r in report["rows"]}
    links = []
    for i, obs in enumerate(observations):
        left, right = obs["left"], obs["right"]
        if (obs["uncertain"] is not True or type(left) is not bool
                or type(right) is not bool or left == right):
            continue
        anchor = obs["lo"] if left else obs["hi"]
        row = rows.get(anchor)
        if (not offsets[2*i] <= obs["lo"] < obs["hi"] <= offsets[2*i+1]
                or not row or row["uncertain"] or not row["intervals"]):
            raise ValueError("missing reliable material anchor")
        a, b = max(row["intervals"], key=lambda span: span[1]-span[0])
        for fraction in (.25, .75):
            depth = a + fraction*(b-a)
            if min(depth-a, b-depth) <= 2*_TOL:
                continue
            try:
                solid_ops.scalar(depth)
            except ValueError:
                # An observed depth may exceed the allowed new frame offsets.
                continue
            links.append((i, anchor, depth))
    if not links:
        return None, []
    return validate(dict(origin=p["origin"], axis=p["up"], up=p["axis"],
                         offsets=sorted({t for _, _, t in links}))), links
