# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compare a drawing's occupied pixels to complete orthographic lines.

The caller must supply a fresh server-side section_job receipt bound to the
drawing. No pixel extraction, depth comparison or inference between rays.
"""
import section_matrix776 as matrix
import section_probe776 as probe


def validate(spec):
    """Normalize one scan line of an independently registered orthographic view."""
    if (type(spec) is not dict or set(spec) != {"image_sha256", "frame", "occupied"}
            or not matrix._digest(spec["image_sha256"])):
        raise ValueError("expected drawing SHA-256, frame and occupied")
    frame = probe.validate(spec["frame"])
    if sum(x != 0 for x in spec["frame"]["axis"]) != 1:
        raise ValueError("projection requires rays parallel to X, Y or Z")
    expected = spec["occupied"]
    if (type(expected) is not list or len(expected) != len(frame["offsets"])
            or not all(type(x) is bool for x in expected)
            or not any(expected) or all(expected)):
        raise ValueError("expected one boolean per offset, including both occupied and empty")
    return dict(image_sha256=spec["image_sha256"], frame=frame, occupied=list(expected))


def compare(spec, receipt):
    """Recompute occupancy from measured intervals. Ambiguous rays are never empty."""
    target = validate(spec)
    task, artifact, plan = matrix._identity(receipt, target["image_sha256"])
    if receipt.get("state","completed") != "completed":
        raise ValueError("projection requires completed evidence")
    section = receipt["section"]
    frame = target["frame"]
    if not probe.verify_report(frame, section) or section["spec"]["axis"] != frame["axis"]:
        raise ValueError("invalid projection report or viewing axis")
    counts = dict(verified=0, mismatch=0, uncertain=0)
    rows = []
    for expected, hit in zip(target["occupied"], section["rows"]):
        actual = None if hit["uncertain"] else bool(hit["intervals"])
        if actual is None:
            status = "uncertain"
        else:
            status = "verified" if actual is expected else "mismatch"
        counts[status] += 1
        rows.append(dict(offset=hit["offset"], expected=expected, measured=actual,
                         status=status, reason=hit["reason"]))
    status = "mismatch" if counts["mismatch"] else "uncertain" if counts["uncertain"] else "verified"
    return dict(scope="sampled_projection_occupancy", task_id=task, artifact_sha256=artifact,
                image_sha256=target["image_sha256"], plan_digest=plan, frame=frame, units="mm",
                status=status, counts=counts, rows=rows, verified=status == "verified",
                uncertain=bool(counts["uncertain"]), whole_drawing_verified=False,
                submitted=False, auto_submit_allowed=False)


def from_png(data, config):
    """Extract independent occupancy proposals from registered clean outline rows."""
    import contour775
    from functools import partial
    return _scan(data, config, partial(contour775._drawing, reject_exif=True))


def _scan(data, config, decoder):
    import hashlib
    import itertools

    fields = {"crop","origin_px","px_per_mm","row_pixels","crossings","view",
              "min_width_px","clearance_px"}
    if type(config) is not dict or set(config)-{"view_span_px","ignore_thin_px"} != fields:
        raise ValueError("expected a complete pixel registration")
    def number(x):
        return type(x) in (float,int) and -1e6 <= x <= 1e6
    origin, scale = config["origin_px"], config["px_per_mm"]
    view, crop = config["view"], config["crop"]
    rows, counts = config["row_pixels"], config["crossings"]
    width, pad = config["min_width_px"], config["clearance_px"]
    if (type(origin) is not list or len(origin) != 2 or not all(map(number,origin))
            or not number(scale) or scale < .001 or view not in ("XY","XZ","YZ")
            or type(width) is not int or not 1 <= width <= 5
            or type(pad) is not int or not 4 <= pad <= 24
            or type(rows) is not list or not 2 <= len(rows) <= 8
            or not all(type(y) is int for y in rows) or len(set(rows)) != len(rows)
            or type(counts) is not list or len(counts) != len(rows)
            or not all(type(k) is int and k >= 2 and k%2 == 0 for k in counts)
            or sum(counts) > 32 or type(crop) is not list):
        raise ValueError("invalid registration or projection sampling budget")
    if len(crop) != 4 or any(type(x) is not int for x in crop):
        raise ValueError("expected integer crop")
    l,t,r,b = crop
    # On a single-view page check the whole scanline, including outside the crop.
    # Multi-view pages need independently registered full horizontal view limits.
    span = config.get("view_span_px")
    if "view_span_px" in config and (type(span) is not list or len(span) != 2
            or any(type(u) is not int for u in span) or not l <= span[0] < span[1] < r):
        raise ValueError("crop must include both independently declared view extremes")
    ignored = config.get("ignore_thin_px",[])
    if (type(ignored) is not list or len(ignored)>32
            or any(type(x) is not int or not l <= x < r for x in ignored)
            or len(set(ignored)) != len(ignored)):
        raise ValueError("expected explicit columns of thin annotation lines")
    try:
        mask,w,h = decoder(data, crop, full_width=span is None)
    except Exception as exc:
        raise ValueError("expected a supported upright image crop and installed image decoder") from exc
    start = 0 if span is None else l
    digest = hashlib.sha256(data).hexdigest()
    horizontal,vertical = ["XYZ".index(c) for c in view]
    axis = [0,0,0]
    axis[3-horizontal-vertical] = 1
    up = [0,0,0]
    up[horizontal] = 1
    specs, evidence = [], []
    for y,count in zip(rows,counts):
        if not t+1 <= y < b-1:
            raise ValueError("row needs two neighboring lines")
        traces, skipped = [], []
        for v in range(y-1,y+2):
            strip = mask[(v-t)*w:(v-t+1)*w]
            if any(strip[:l-start+1]) or any(strip[r-start-1:]):
                raise ValueError("clipped scan line")
            spans, thin = [], []
            for ink, group in itertools.groupby(range(w),key=strip.__getitem__):
                if ink:
                    run = list(group)
                    if len(run) >= width:
                        spans.append([run[0]+start,run[-1]+start])
                    elif not all(u+start in ignored for u in run):
                        raise ValueError("unexplained thin stroke at column %d" % (run[0]+start))
                    else:
                        thin.extend(u+start for u in run)
            skipped.append(thin)
            if span and spans and (spans[0][1]<span[0] or spans[-1][0]>span[1]):
                raise ValueError("outline outside registered view")
            if len(spans) != count:
                raise ValueError("unexpected contour count at pixel row %d" % v)
            traces.append(spans)
        samples = {}
        for i,(a,z) in enumerate(traces[1]):
            for sign in (-1,1):
                rank = i+int(sign>0)
                for step in range(pad,pad+10):
                    x = round((a+z)/2)+sign*step
                    if not l+1 <= x < r-1 or x in samples:
                        continue
                    if any(sum(x>hi for lo,hi in spans) != rank or
                           any(lo-1 <= x <= hi+1 for lo,hi in spans) for spans in traces):
                        continue
                    if any(mask[(v-t)*w+u-start] for v in range(y-1,y+2) for u in range(x-1,x+2)):
                        continue
                    samples[x] = bool(rank%2)
                    break
                else:
                    raise ValueError("no clear sample beside contour at row %d" % y)
        xs = sorted(samples)
        p = [0.,0.,0.]
        p[vertical] = (origin[1]-y)/scale
        frame = dict(origin=p,axis=axis,up=up,offsets=[(x-origin[0])/scale for x in xs])
        specs.append(validate(dict(image_sha256=digest,frame=frame,occupied=[samples[x] for x in xs])))
        evidence.append(dict(row_pixel=y,contours_px=traces,ignored_px=skipped,samples_px=xs))
    return dict(projection=specs, evidence=evidence, image_sha256=digest, registration=config,
                submitted=False, whole_drawing_verified=False, requires_review=True,
                scope="registered_image_scanlines")


def _mm(value):
    return type(value) in (int, float) and -100000 <= value <= 100000


def validate_edges(spec):
    """One entire scanline, bracketed exterior-to-exterior, in frame offset mm."""
    if type(spec) is not dict or set(spec) != {"frame", "image_sha256", "occupied", "bands_mm"}:
        raise ValueError("expected projection and edge bands")
    target = validate({k: spec[k] for k in ("image_sha256", "frame", "occupied")})
    offsets = target["frame"]["offsets"]
    bands = spec["bands_mm"]
    if (type(bands) is not list or not 2 <= len(bands) <= 32 or len(bands) % 2
            or len(offsets) != 2*len(bands)
            or target["occupied"] != [False, True, True, False]*(len(bands)//2)
            or any(b-a <= 2*probe._TOL for a, b in zip(offsets, offsets[1:]))):
        raise ValueError("expected distinct ordered samples bracketing each contour")
    target["bands_mm"] = []
    for i, band in enumerate(bands):
        if (type(band) is not list or len(band) != 2 or not all(map(_mm, band))
                or not offsets[2*i] < band[0] < band[1] < offsets[2*i+1]):
            raise ValueError("samples must span the full drawing stroke")
        target["bands_mm"].append([float(v) for v in band])
    return target


def edge_specs(scan):
    """Enclose all three registered raster rows, including each pixel's full width.

    Consume a fresh _scan result. A stroke band is image evidence, not a
    manufacturing tolerance. Never move samples or shrink bands to force a fit.
    """
    if type(scan) is not dict or scan.get("scope") != "registered_image_scanlines":
        raise ValueError("expected registered image scanlines")
    specs, evidence, cfg = scan.get("projection"), scan.get("evidence"), scan.get("registration")
    if (type(specs) is not list or not 2 <= len(specs) <= 8 or type(evidence) is not list
            or len(evidence) != len(specs) or type(cfg) is not dict):
        raise ValueError("missing scanline evidence")
    scale, origin = cfg.get("px_per_mm"), cfg.get("origin_px")
    if (type(scale) not in (int, float) or not .001 <= scale <= 1e6
            or type(origin) is not list or len(origin) != 2
            or not all(type(v) in (int, float) and -1e6 <= v <= 1e6 for v in origin)):
        raise ValueError("invalid pixel calibration")
    out = []
    for raw, row in zip(specs, evidence):
        spec = validate(raw)
        if type(row) is not dict or spec["image_sha256"] != scan.get("image_sha256"):
            raise ValueError("mixed scanline sources")
        contours, pixels = row.get("contours_px"), row.get("samples_px")
        offsets = spec["frame"]["offsets"]
        if (type(contours) is not list or len(contours) != 3
                or any(type(c) is not list or len(c)*2 != len(offsets) for c in contours)
                or type(pixels) is not list or len(pixels) != len(offsets)
                or any(type(x) is not int or not 0 <= x <= 1000000 or
                       (x-origin[0])/scale != t for x, t in zip(pixels, offsets))):
            raise ValueError("pixel samples do not match frame")
        bands = []
        for runs in zip(*contours):
            if any(type(r) is not list or len(r) != 2 or any(type(x) is not int for x in r)
                   or not 0 <= r[0] <= r[1] <= 1000000 for r in runs):
                raise ValueError("invalid pixel stroke")
            lo = min(r[0] for r in runs) - .5
            hi = max(r[1] for r in runs) + .5
            bands.append([(lo-origin[0])/scale, (hi-origin[0])/scale])
        out.append(validate_edges(dict(spec, bands_mm=bands)))
    return out


def compare_edges(spec, observations):
    """Compare measured brackets with stroke envelopes along increasing offset.

    Signed residual is the interval difference (measured minus reference).
    A zero minimum deviation alone does not imply the full bracket is inside.
    """
    target = validate_edges(spec)
    bands, offsets = target["bands_mm"], target["frame"]["offsets"]
    if type(observations) is not list or len(observations) != len(bands):
        raise ValueError("one observation per edge required")
    counts = dict(verified=0, mismatch=0, uncertain=0)
    rows = []
    for i, (band, obs) in enumerate(zip(bands, observations)):
        if (type(obs) is not dict or set(obs) != {"left", "right", "lo", "hi", "uncertain"}
                or type(obs["uncertain"]) is not bool
                or any(obs[k] is not None and type(obs[k]) is not bool for k in ("left", "right"))
                or not _mm(obs["lo"]) or not _mm(obs["hi"])
                or not offsets[2*i] <= obs["lo"] < obs["hi"] <= offsets[2*i+1]):
            raise ValueError("invalid measured edge bracket")
        lo, hi = obs["lo"], obs["hi"]
        left, right = obs["left"], obs["right"]
        a, b = target["occupied"][2*i:2*i+2]
        if (left is not None and left != a) or (right is not None and right != b):
            status = "mismatch"
        elif obs["uncertain"] or left is None or right is None:
            status = "uncertain"
        elif hi < band[0] or lo > band[1]:
            status = "mismatch"
        elif band[0] <= lo and hi <= band[1]:
            status = "verified"
        else:
            status = "uncertain"
        counts[status] += 1
        rows.append(dict(status=status, band_mm=band, observed_mm=[lo, hi],
                         signed_residual_mm=[lo-band[1], hi-band[0]],
                         min_deviation_mm=max(0., lo-band[1], band[0]-hi)))
    status = "mismatch" if counts["mismatch"] else "uncertain" if counts["uncertain"] else "verified"
    return dict(status=status, counts=counts, rows=rows)


def registration_hint(checks):
    """Suggest a common signed shift from complete, server-computed edge checks.

    A view and its opposite, or a reversed scan, are separate coordinate
    systems. Never use a subset of the crossings in a group to force agreement.
    """
    if type(checks) is not list or len(checks) > 8:
        raise ValueError("expected up to eight scanline reports")
    groups = {}
    for check in checks:
        if type(check) is not dict:
            raise ValueError("expected an edge check")
        frame = probe.validate(check.get("frame"))
        view, up = tuple(frame["axis"]), tuple(frame["up"])
        if any(sum(x != 0 for x in axis) != 1 for axis in (view, up)):
            # Arbitrarily rotated scanlines are outside this diagnostic's scope.
            continue
        vertical = next(i for i in range(3) if not view[i] and not up[i])
        groups.setdefault((view, up), []).append((frame["origin"][vertical], check))
    hints = []
    for (view, up), group in groups.items():
        if len(group) < 2:
            continue
        ordinates = [y for y, _ in group]
        if max(ordinates)-min(ordinates) <= 1e-7:
            continue
        intervals = []
        reliable = True
        for _, check in group:
            rows, obs = check["rows"], check["transitions"]
            if (type(rows) is not list or type(obs) is not list or len(rows) != len(obs)
                    or not rows or len(rows)*2 != len(check["frame"]["offsets"])
                    or check["counts"]["uncertain"]):
                reliable = False
                break
            for i, (row, hit) in enumerate(zip(rows, obs)):
                if (row["status"] not in ("verified", "mismatch")
                        or hit["uncertain"] is not False
                        or hit["left"] is not bool(i % 2)
                        or hit["right"] is not bool(1-i % 2)):
                    reliable = False
                    break
                intervals.append(row["signed_residual_mm"])
        if reliable and len(intervals) >= 4:
            lo = max(a for a, b in intervals)
            hi = min(b for a, b in intervals)
            if lo <= hi and (lo > 0 or hi < 0):
                hints.append(dict(kind="possible_projection_shift", axis=list(up),
                                  view_axis=list(view), measured_minus_drawing_mm=[lo, hi],
                                  auto_apply=False))
    return hints


def compare_guards(spec, rows):
    """Compare preverified, flattened probe rows in the gaps between edge brackets."""
    target = validate_edges(spec)
    frame = target["frame"]
    offsets = [x for batch in probe.guard_frames(frame) for x in batch["offsets"]]
    if (type(rows) is not list or len(rows) != len(offsets)
            or len(offsets) != 3*(len(target["bands_mm"])-1)):
        raise ValueError("expected three ordered guard rays per gap")
    counts = dict(verified=0, mismatch=0, uncertain=0)
    checks = []
    for i, (offset, hit) in enumerate(zip(offsets, rows)):
        if (type(hit) is not dict or not _mm(hit.get("offset")) or hit["offset"] != offset
                or type(hit.get("uncertain")) is not bool or type(hit.get("intervals")) is not list
                or type(hit.get("reason")) is not str):
            raise ValueError("invalid or out-of-order guard ray")
        expected = target["occupied"][2*(i//3)+1]
        actual = None if hit["uncertain"] else bool(hit["intervals"])
        status = "uncertain" if actual is None else "verified" if actual is expected else "mismatch"
        counts[status] += 1
        checks.append(dict(offset_mm=offset, expected=expected, actual=actual,
                           reason=hit["reason"], status=status))
    return dict(counts=counts, rows=checks)


def cross_diagnostics(observations, links, rows):
    """Report local transverse evidence only. Never promote an unresolved edge."""
    by_depth = {row["offset"]: row for row in rows}
    if len(rows) != len(by_depth):
        raise ValueError("duplicate transverse depth")
    details = []
    tol = probe._TOL
    for index, anchor, depth in links:
        if (type(index) is not int or not 0 <= index < len(observations)
                or not probe._numeric(anchor) or not probe._numeric(depth) or depth not in by_depth):
            raise ValueError("invalid transverse link")
        obs = observations[index]
        left, right = obs["left"], obs["right"]
        if (type(left) is not bool or type(right) is not bool or left == right
                or anchor != (obs["lo"] if left else obs["hi"])):
            raise ValueError("expected a measured material anchor")
        empty = obs["hi"] if left else obs["lo"]
        row = by_depth[depth]
        spans = row["intervals"]
        detail = dict(edge=index+1, anchor_mm=anchor, depth_mm=depth,
                      status="uncertain", reason=row["reason"], boundary_mm=None)
        if not row["uncertain"]:
            # The original empty ray must stay empty at every sampled depth,
            # even if the contradiction lies on a separate material island.
            if any(a+tol < empty < b-tol for a, b in spans):
                detail.update(status="conflict", reason="material_on_empty_ray")
            elif any(abs(anchor-x) <= tol for span in spans for x in span):
                detail.update(reason="anchor_near_boundary")
            elif any(abs(empty-x) <= tol for span in spans for x in span):
                detail.update(reason="empty_ray_near_boundary")
            else:
                match = next((s for s in spans if s[0] < anchor < s[1]), None)
                if match is None:
                    detail.update(status="conflict", reason="missing_material_anchor")
                else:
                    detail.update(status="witnessed", boundary_mm=match[1 if left else 0])
        details.append(detail)
    return details
