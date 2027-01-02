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
    return _scan(data, config, contour775._drawing)


def _scan(data, config, decoder):
    import hashlib
    import itertools

    fields = {"crop","origin_px","px_per_mm","row_pixels","crossings","view",
              "min_width_px","clearance_px"}
    if type(config) is not dict or set(config) != fields:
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
    try:
        mask,w,h = decoder(data, crop)
    except Exception as exc:
        raise ValueError("expected a supported upright image crop and installed image decoder") from exc
    l,t,r,b = crop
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
        traces = []
        for v in range(y-1,y+2):
            strip = mask[(v-t)*w:(v-t+1)*w]
            if strip[0] or strip[-1]:
                raise ValueError("clipped scan line")
            spans = []
            for ink, group in itertools.groupby(range(w),key=strip.__getitem__):
                if ink:
                    run = list(group)
                    if len(run) >= width:
                        spans.append([run[0]+l,run[-1]+l])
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
                    if any(mask[(v-t)*w+u-l] for v in range(y-1,y+2) for u in range(x-1,x+2)):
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
        evidence.append(dict(row_pixel=y,contours_px=traces,samples_px=xs))
    return dict(projection=specs, evidence=evidence, image_sha256=digest, registration=config,
                submitted=False, whole_drawing_verified=False, requires_review=True,
                scope="registered_image_scanlines")
