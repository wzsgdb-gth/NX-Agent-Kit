# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compare a clean PNG view's exterior to projected straight edges.

The crop is [left, top, right, bottom), pixels from the page's upper left.
Model y points up. Translation and uniform scale are fitted, so this checks
neither absolute dimensions nor internal features, annotations or other views.
"""
from collections import deque
import struct
import zlib

_TOL = 2
_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}


def _check(condition, code):
    if not condition:
        raise ValueError(code)


def _decode(data, *, reject_exif=False):
    _check(type(data) is bytes and len(data) <= 16_777_216 and
           data.startswith(b"\x89PNG\r\n\x1a\n"), "invalid_png")
    offset = 8
    compressed = bytearray()
    ended = False
    for index in range(4096):
        size, kind = struct.unpack_from(">I4s", data, offset)
        _check(not reject_exif or kind != b"eXIf", "orientation_metadata")
        end = offset + 8 + size
        crc, = struct.unpack_from(">I", data, end)
        _check(zlib.crc32(data[offset+4:end]) == crc, "png_crc")
        if index == 0:
            _check(kind == b"IHDR" and size == 13, "invalid_png")
            w, h, depth, color, method, filt, interlace = struct.unpack_from(
                ">IIBBBBB", data, offset+8)
            _check(depth == 8 and color in _CHANNELS and not (method or filt or interlace)
                   and 0 < w <= 8192 and 0 < h <= 8192 and w*h <= 8_388_608,
                   "unsupported_png")
            channels = _CHANNELS[color]
        elif kind == b"IDAT":
            _check(not ended, "invalid_png")
            compressed.extend(data[offset+8:end])
        elif kind == b"IEND":
            _check(size == 0 and end+4 == len(data), "invalid_png")
            break
        else:
            _check(kind[0] & 32 and kind not in (b"tRNS", b"acTL"), "unsupported_png")
            ended = bool(compressed)
        offset = end+4
    else:
        raise ValueError("invalid_png")
    expected = h*(1+w*channels)
    decoder = zlib.decompressobj()
    raw = decoder.decompress(compressed, expected+1)
    _check(len(raw) == expected and decoder.eof and not decoder.unused_data, "invalid_png")
    return w, h, channels, raw


def _unfilter(row, prev, step, mode):
    if mode == 0:
        return
    for i, value in enumerate(row):
        a = row[i-step] if i >= step else 0
        b = prev[i]
        if mode == 1:
            pred = a
        elif mode == 2:
            pred = b
        elif mode == 3:
            pred = (a+b)//2
        else:
            c = prev[i-step] if i >= step else 0
            pa, pb, pc = abs(b-c), abs(a-c), abs(a+b-2*c)
            pred = a if pa <= min(pb, pc) else b if pb <= pc else c
        row[i] = (value+pred) & 255


def _drawing(data, crop, *, full_width=False, reject_exif=False):
    w, h, n, raw = _decode(data, reject_exif=reject_exif)
    _check(type(crop) in (list, tuple) and len(crop) == 4
           and all(type(x) is int for x in crop), "invalid_crop")
    l, t, r, b = crop
    if full_width:
        _check(0 <= l < r <= w, "invalid_crop")
        l, r = 0, w
    _check(0 <= l < r <= w and 0 <= t < b <= h and
           max(r-l, b-t) <= 2048 and (r-l)*(b-t) <= 2_097_152, "invalid_crop")
    stride = w*n+1
    _check(max(raw[::stride]) <= 4, "invalid_png")
    prev = bytearray(r*n)
    mask = bytearray((r-l)*(b-t))
    for y in range(b):
        pos = y*stride
        row = bytearray(raw[pos+1:pos+1+r*n])
        _unfilter(row, prev, n, raw[pos])
        prev = row
        if y < t:
            continue
        for x in range(l, r):
            i = x*n
            gray = row[i] if n <= 2 else (299*row[i]+587*row[i+1]+114*row[i+2])//1000
            alpha = row[i+n-1] if n in (2, 4) else 255
            if (255-gray)*alpha >= 128*255:
                mask[(y-t)*(r-l)+x-l] = 1
    return mask, r-l, b-t


def _exterior(mask, width, height, source):
    # One blank margin, then a sentinel border. A 4-connected flood respects
    # diagonal lines and leaves bores and hidden edges inside the silhouette.
    stride = width+4
    grid = bytearray([2])*stride*(height+4)
    for y in range(1, height+3):
        start = y*stride+1
        grid[start:start+width+2] = bytes(width+2)
        if 2 <= y <= height+1:
            grid[start+1:start+1+width] = mask[(y-2)*width:(y-1)*width]
    queue = deque([stride+1])
    grid[stride+1] = 2
    boundary = set()
    while queue:
        p = queue.popleft()
        for q in (p-1, p+1, p-stride, p+stride):
            if grid[q] == 0:
                grid[q] = 2
                queue.append(q)
            elif grid[q] == 1:
                grid[q] = 3
                boundary.add((q % stride-2, q//stride-2))
                _check(len(boundary) <= 65536, "contour_too_complex")
    _check(grid.count(0) >= 64 and boundary, source+"_no_closed_outline")
    return boundary


def _projection(segments, width, height):
    _check(type(segments) in (list, tuple) and 3 <= len(segments) <= 256 and
           all(type(s) in (list, tuple) and len(s) == 4 and
               all(type(v) in (int, float) and -1e6 <= v <= 1e6 for v in s)
               for s in segments), "invalid_segments")
    xs = [x for s in segments for x in s[::2]]
    ys = [y for s in segments for y in s[1::2]]
    left, top = min(xs), max(ys)
    dx, dy = max(xs)-left, top-min(ys)
    _check(min(dx, dy) > 1e-6, "invalid_segments")
    scale = max(width, height)/max(dx, dy)
    w, h = round(dx*scale)+1, round(dy*scale)+1
    _check(abs(w-1-width) <= 2*_TOL and abs(h-1-height) <= 2*_TOL,
           "aspect_ratio_mismatch")
    mask = bytearray(w*h)
    for x, y, u, v in segments:
        a, b = round((x-left)*scale), round((top-y)*scale)
        c, d = round((u-left)*scale), round((top-v)*scale)
        steps = max(abs(c-a), abs(d-b), 1)
        for i in range(steps+1):
            mask[round(b+(d-b)*i/steps)*w+round(a+(c-a)*i/steps)] = 1
    return _exterior(mask, w, h, "model"), scale


def _misses(first, second):
    offsets = [(i, j) for i in range(-_TOL, _TOL+1) for j in range(-_TOL, _TOL+1)]
    return sum((x, y) not in second and not any((x+i, y+j) in second for i,j in offsets)
               for x,y in first)


def _largest(mask, width, height, report):
    """Keep the most ink by 8-connectivity. Component sizes are heuristics, not OCR."""
    from array import array
    largest = array("I")
    components = []
    for seed, ink in enumerate(mask):
        if not ink:
            continue
        _check(len(components) < 4096, "contour_too_complex")
        mask[seed] = 0
        indices = array("I", [seed])
        left = right = seed % width
        # Appends extend the queue being iterated, each index appears once.
        for pos in indices:
            y, x = divmod(pos, width)
            left, right = min(left, x), max(right, x)
            for row in range(max(0, y-1), min(height, y+2)):
                start = row*width
                for q in range(start+max(0, x-1), start+min(width, x+2)):
                    if mask[q]:
                        indices.append(q)
                        mask[q] = 0
        if len(indices) > len(largest):
            largest = indices
        components.append((len(indices), right-left+1, (max(indices)//width-seed//width)+1))
    _check(components, "drawing_no_closed_outline")
    components.sort(key=lambda item: -item[0])
    count, w, h = components[0]
    report.update(component_count=len(components), largest_component_pixels=count)
    for size, a, b in components[1:]:
        # Reject competing silhouettes, including thin but long separate lines.
        _check(size*4 < count and a*b*12 < w*h and max(a,b)*2 < max(w,h),
               "multiple_large_components")
    for i in largest:
        mask[i] = 1
    report.update(discarded_components=len(components)-1,
                  discarded_pixels=sum(c[0] for c in components[1:]))


def compare(png_bytes, crop_px, segments_mm, *, ignore_labels=False):
    """Test both exterior boundaries at a fixed Chebyshev pixel tolerance."""
    report = dict(ok=False, verified=False, issues=[], tolerance_px=_TOL,
                  scope="single_view_exterior_uniform_fit")
    try:
        _check(type(ignore_labels) is bool, "invalid_ignore_labels")
        report.update(ignore_labels=ignore_labels, discarded_components=0, discarded_pixels=0)
        mask, w, h = _drawing(png_bytes, crop_px)
        if ignore_labels:
            _largest(mask, w, h, report)
        pixels = _exterior(mask, w, h, "drawing")
        x, y = min(i for i,j in pixels), min(j for i,j in pixels)
        drawing = {(i-x, j-y) for i,j in pixels}
        width, height = max(i for i,j in drawing), max(j for i,j in drawing)
        _check(min(width, height) >= 16 and max(width, height) >= 32, "outline_too_small")
        model, scale = _projection(segments_mm, width, height)
        extra, missing = _misses(drawing, model), _misses(model, drawing)
        report.update(drawing_pixels=len(drawing), model_pixels=len(model),
                      drawing_unmatched_px=extra, model_unmatched_px=missing,
                      fitted_px_per_mm=scale)
        _check(not (extra or missing), "contour_mismatch")
        report["ok"] = report["verified"] = True
    except ValueError as exc:
        report["issues"].append(dict(code=str(exc)))
    except (struct.error, zlib.error):
        report["issues"].append(dict(code="invalid_png"))
    return report
