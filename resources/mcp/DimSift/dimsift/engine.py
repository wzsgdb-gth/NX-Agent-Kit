"""Screen vector drawings for intersections between printed text and strokes.

Measurements use millimetres from the chosen origin, with positive Y upwards.
Ink means dark pixels shared by two isolated objects, independent of paint order.
All changes to object visibility are confined to a private, unsaved PDF document.
"""

from __future__ import annotations

import ctypes as C
import hashlib
import math
import threading
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdf
import pypdfium2.raw as raw
from PIL import ImageChops

_MM = 25.4 / 72
_TILE = 1536
_DARK = [255 if level < 196 else 0 for level in range(256)]
# PDFium does not permit concurrent calls even for different documents.
_LOCK = threading.Lock()


def _nice(value):
    if isinstance(value, (tuple, list)):
        return [_nice(v) for v in value]
    return round(value, 3) if isinstance(value, float) else value


def _expand(rect, margin):
    x, y, right, top = rect
    return x - margin, y - margin, right + margin, top + margin


def _overlap(a, b):
    return (min(a[2], b[2]) > max(a[0], b[0])
            and min(a[3], b[3]) > max(a[1], b[1]))


def _crosses(a, b, rect):
    """Liang-Barsky clipping, inclusive of endpoints."""
    lo, hi = 0.0, 1.0
    for i in (0, 1):
        if rect[i] > rect[i + 2]:
            return False
        step = b[i] - a[i]
        if abs(step) < 1e-12:
            if not rect[i] <= a[i] <= rect[i + 2]:
                return False
            continue
        t1, t2 = (rect[i] - a[i]) / step, (rect[i + 2] - a[i]) / step
        lo, hi = max(lo, min(t1, t2)), min(hi, max(t1, t2))
        if hi < lo:
            return False
    return True


def _pointer(obj):
    return C.cast(obj, C.c_void_p).value


def _can_mark(obj, stroke=False):
    """Reject solid colors that cannot mark a white mask at our ink threshold."""
    color = raw.FPDFPageObj_GetStrokeColor if stroke else raw.FPDFPageObj_GetFillColor
    r, g, b, alpha = (C.c_uint() for _ in range(4))
    if not color(obj, r, g, b, alpha):
        return True  # Unknown color space. Leave the decision to the renderer.
    return alpha.value > 0 and min(r.value, g.value, b.value) < 196


def _visible_text(obj):
    mode = raw.FPDFTextObj_GetTextRenderMode(obj)
    if mode == raw.FPDF_TEXTRENDERMODE_UNKNOWN:
        return True
    # PDF text rendering modes 4..7 add clipping to modes 0..3.
    paint = mode % 4
    return ((paint in (0, 2) and _can_mark(obj))
            or (paint in (1, 2) and _can_mark(obj, stroke=True)))


def _read_words(page, objects, origin, warnings):
    ox, oy = origin
    ids = {_pointer(o.raw): i for i, o in enumerate(objects)
           if o.type == raw.FPDF_PAGEOBJ_TEXT}
    visible = {i for i in ids.values() if _visible_text(objects[i])}
    if len(visible) < len(ids):
        warnings.append("Invisible or very light text was excluded from ink checks.")
    words = {}
    with closing(page.get_textpage()) as text:
        for index in range(text.count_chars()):
            oid = ids.get(_pointer(raw.FPDFText_GetTextObject(text, index)))
            if oid not in visible:
                continue
            code = raw.FPDFText_GetUnicode(text, index)
            if not 0 < code <= 0x10FFFF or not (ch := chr(code)).isprintable():
                continue
            if oid not in words:
                angle = -math.degrees(raw.FPDFText_GetCharAngle(text, index))
                words[oid] = dict(id=oid, text=[], chars=[], angle=round(angle) % 360)
            word = words[oid]
            word["text"].append(ch)
            x, y, right, top = text.get_charbox(index)
            if ch.strip() and right > x and top > y:
                box = (x * _MM - ox, y * _MM - oy, right * _MM - ox, top * _MM - oy)
                word["chars"].append((ch, box))

    words = {i: w for i, w in words.items() if w["chars"]}
    for word in words.values():
        label = "".join(word["text"]).strip()
        word["text"] = label
        x, y, right, top = zip(*(box for _, box in word["chars"]))
        word["bbox"] = min(x), min(y), max(right), max(top)
        word["numeric"] = len(label) <= 25 and any(c.isdigit() for c in label)
    if not words:
        warnings.append("No usable visible text. Check blank, scanned or outlined pages visually.")
    elif visible.difference(words):
        warnings.append("Some text objects lack usable glyphs. Review text coverage visually.")
    return words


def _flatten(a, b, c, d):
    length = max(math.dist(a, b), math.dist(b, c), math.dist(c, d))
    count = min(4096, max(4, math.ceil(4 * math.sqrt(length))))
    for i in range(1, count + 1):
        t = i / count
        u = 1 - t
        yield tuple(u**3 * a[k] + 3 * u*u*t * b[k] + 3 * u*t*t * c[k] + t**3 * d[k]
                    for k in (0, 1))


def _segments(obj, matrix, origin):
    start = prev = None
    controls = []
    for k in range(raw.FPDFPath_CountSegments(obj)):
        segment = raw.FPDFPath_GetPathSegment(obj, k)
        kind = raw.FPDFPathSegment_GetType(segment)
        x, y = C.c_float(), C.c_float()
        if not raw.FPDFPathSegment_GetPoint(segment, x, y):
            raise ValueError("Cannot read a PDF path segment.")
        px, py = matrix.on_point(x.value, y.value)
        point = px * _MM - origin[0], py * _MM - origin[1]
        if kind == raw.FPDF_SEGMENT_MOVETO:
            start = prev = point
            controls.clear()
        elif kind == raw.FPDF_SEGMENT_LINETO:
            if prev is not None:
                yield prev, point, False
            prev = point
        elif kind == raw.FPDF_SEGMENT_BEZIERTO and prev is not None:
            controls.append(point)
            if len(controls) == 3:
                for end in _flatten(prev, *controls):
                    yield prev, end, True
                    prev = end
                controls.clear()
        if raw.FPDFPathSegment_GetClose(segment) and start and prev:
            yield prev, start, False
            prev = start


def _form_parents(objects):
    """Track enclosing Forms by depth, including on PDFium wrappers without container."""
    stack = []
    parents = {}
    for oid, obj in enumerate(objects):
        del stack[obj.level:]
        if stack:
            parents[oid] = stack[-1]
        if obj.type == raw.FPDF_PAGEOBJ_FORM:
            stack.append(oid)
    return parents


def _max_stroke_scale(matrix):
    """Largest singular value of the linear part of a PDF transform."""
    a, b, c, d = matrix.a, matrix.b, matrix.c, matrix.d
    return (math.hypot(a + d, b - c) + math.hypot(a - d, b + c)) / 2


def _read_lines(objects, parents, origin, warnings):
    lines = []
    for oid, obj in enumerate(objects):
        if obj.type != raw.FPDF_PAGEOBJ_PATH:
            continue
        fill, stroke = C.c_int(), C.c_int()
        if not raw.FPDFPath_GetDrawMode(obj, fill, stroke) or not stroke.value:
            continue
        if not _can_mark(obj, stroke=True):
            continue
        matrix = obj.get_matrix()
        parent = parents.get(oid)
        while parent is not None:
            matrix = matrix.multiply(objects[parent].get_matrix())
            parent = parents.get(parent)
        size = C.c_float()
        raw.FPDFPageObj_GetStrokeWidth(obj, size)
        # A nonuniform scale or shear stretches a round pen into an ellipse.
        # Bound it by its major diameter, then test the actual rendered ink.
        width = max(.01, size.value * _max_stroke_scale(matrix) * _MM)
        for a, b, curve in _segments(obj, matrix, origin):
            if math.dist(a, b) < 1e-5:
                continue
            bounds = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
            lines.append(dict(obj=oid, a=a, b=b, curve=curve, width=width,
                              bbox=_expand(bounds, width / 2)))
    if not lines:
        warnings.append("No visible vector strokes found.")
    return lines


class _Ink:
    """Compare isolated masks on a shared pixel grid, allocating one tile at a time."""

    def __init__(self, page, objects, parents, off, dpi):
        self.page = page
        self.objects = objects
        self.off = off
        self.dpi = dpi
        self.width, self.height = (math.ceil(s * dpi / 72) for s in page.get_size())
        if max(self.width, self.height) >= 2**31:
            raise ValueError("Page dimensions exceed PDFium's pixel coordinate range.")
        self.active = set(range(len(objects)))
        self.parents = parents

    def _show(self, oid):
        # Nested objects also require their enclosing Form XObjects to be active.
        selected = {oid}
        parent = self.parents.get(oid)
        while parent is not None:
            selected.add(parent)
            parent = self.parents.get(parent)
        for i in self.active ^ selected:
            if not raw.FPDFPageObj_SetIsActive(self.objects[i], i in selected):
                raise ValueError("Cannot isolate PDF page objects.")
        self.active = selected

    def _mask(self, oid, x, y, w, h):
        self._show(oid)
        with closing(pdf.PdfBitmap.new_native(w, h, raw.FPDFBitmap_Gray)) as bitmap:
            raw.FPDFBitmap_FillRect(bitmap, 0, 0, w, h, 0xffffffff)
            raw.FPDF_RenderPageBitmap(bitmap, self.page, -x, -y, self.width, self.height,
                                      0, raw.FPDF_GRAYSCALE)
            return bitmap.to_pil().point(_DARK)

    def check(self, word, other_id):
        x, y, right, top = _expand(word["bbox"], .45)
        scale = self.dpi / 25.4
        ox, oy = self.off
        left = max(0, math.floor((x + ox) * scale))
        bottom = max(0, math.floor((y + oy) * scale))
        right = min(self.width, math.ceil((right + ox) * scale))
        top = min(self.height, math.ceil((top + oy) * scale))
        pixels = 0
        for px in range(left, right, _TILE):
            for py in range(bottom, top, _TILE):
                w, h = min(_TILE, right - px), min(_TILE, top - py)
                tile = px, self.height - py - h, w, h
                a = self._mask(word["id"], *tile)
                b = self._mask(other_id, *tile)
                pixels += ImageChops.multiply(a, b).histogram()[255]
        return pixels, round(pixels / scale**2, 5)


def _direction(line):
    if line["curve"]:
        return "curve"
    a, b = line["a"], line["b"]
    if abs(a[0] - b[0]) < 1e-3:
        return "vertical"
    if abs(a[1] - b[1]) < 1e-3:
        return "horizontal"
    return "oblique"


def _line_candidates(word, lines):
    # Keep all segments of one path together. PDFium can isolate entire paths only.
    box = word["bbox"]
    groups = {}
    for line in lines:
        if not _overlap(box, line["bbox"]):
            continue
        a, b = line["a"], line["b"]
        radius = line["width"] / 2
        if not _crosses(a, b, _expand(box, radius)):
            continue
        chars = [ch for ch, rect in word["chars"] if _crosses(a, b, _expand(rect, radius))]
        if chars or (word["numeric"] and math.dist(a, b) >= 5):
            groups.setdefault(line["obj"], []).append((line, chars))
    return groups


def _compare(words, lines, ink):
    hits, near, gaps, pairs = [], [], [], []
    for oid, word in words.items():
        box = word["bbox"]
        base = dict(text=word["text"], text_id=oid, box_mm=_nice(box))
        for path_id, entries in _line_candidates(word, lines).items():
            pixels, area = ink.check(word, path_id)
            line, chars = max(entries, key=lambda e: (len(e[1]), math.dist(e[0]["a"], e[0]["b"])))
            a, b = line["a"], line["b"]
            risk = dict(**base, path_id=path_id, line_mm=_nice([a, b]),
                        length_mm=round(math.dist(a, b), 2), width_mm=round(line["width"], 3),
                        direction=_direction(line), glyphs="".join("".join(cs) for _, cs in entries)[:40],
                        ink_mm2=area, ink_pixels=pixels)
            if pixels:
                hits.append(risk)
            elif chars:
                near.append(risk)
            elif _crosses(a, b, _expand(box, -.2)):
                gaps.append(risk)
        for other_id, other in words.items():
            if oid >= other_id or not _overlap(box, other["bbox"]):
                continue
            if not any(_overlap(r, s) for _, r in word["chars"] for _, s in other["chars"]):
                continue
            pixels, area = ink.check(word, other_id)
            pairs.append(dict(**base, other=other["text"], other_id=other_id,
                              other_box_mm=_nice(other["bbox"]), ink_mm2=area, ink_pixels=pixels))
    hits.sort(key=lambda r: r["ink_mm2"], reverse=True)
    pairs.sort(key=lambda r: r["ink_mm2"], reverse=True)
    return hits, near, gaps, pairs


def _inspect_page(page, off, dpi, full):
    warnings = []
    objects = list(page.get_objects())
    parents = _form_parents(objects)
    left, bottom, _, _ = page.get_bbox()
    origin = off[0] + left * _MM, off[1] + bottom * _MM
    words = _read_words(page, objects, origin, warnings)
    lines = _read_lines(objects, parents, origin, warnings)
    if any(o.type == raw.FPDF_PAGEOBJ_IMAGE for o in objects):
        warnings.append("Raster images detected. Scanned content is outside vector checks.")
    if page.get_rotation():
        warnings.append("Rotated page. Ink checks skipped. Geometry uses unrotated coordinates.")
        hits, near, gaps, pairs = [], [], [], []
    else:
        hits, near, gaps, pairs = _compare(words, lines, _Ink(page, objects, parents, off, dpi))
    stats = dict(text_objects=len(words), chars=sum(len(w["chars"]) for w in words.values()),
                 segments=len(lines), line_ink_hits=len(hits),
                 text_ink_hits=sum(bool(p["ink_pixels"]) for p in pairs),
                 near_glyph=len(near), in_text_gap=len(gaps))
    report = dict(paper_mm=_nice([s * _MM for s in page.get_size()]),
                  origin_from_paper_lower_left_mm=list(off), dpi=dpi, warnings=warnings,
                  stats=stats, line_ink_hits=hits, cross_text_pairs=pairs,
                  near_glyph=near, in_text_gap=gaps)
    if full:
        report["text"] = [{k: _nice(v) for k, v in w.items()} for w in words.values()]
        report["vectors"] = [{k: _nice(v) for k, v in line.items() if k != "bbox"}
                             for line in lines]
    return report


def inspect_pdf(path, off=(0, 0), dpi=480, full=False):
    """Inspect a PDF read-only and return a JSON-compatible report.

    The origin offset is measured from the paper's lower left in millimetres.
    Set full=True to include extracted text, character boxes and path segments.
    Stroke widths are upper bounds under nonuniform scaling or shear.
    Invalid arguments or malformed PDFs raise ValueError. I/O errors raise OSError.
    """
    if type(dpi) is not int or not 180 <= dpi <= 1600:
        raise ValueError("Choose an integer resolution from 180 to 1600 dpi.")
    if (not isinstance(off, (tuple, list)) or len(off) != 2
            or not all(type(x) in (float, int) and math.isfinite(x) for x in off)):
        raise ValueError("Origin must contain two finite numbers in millimetres.")
    path = Path(path)
    digest = hashlib.sha256()
    pages = []
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
        stream.seek(0)
        try:
            with _LOCK, closing(pdf.PdfDocument(stream)) as document:
                if not len(document):
                    raise ValueError("PDF contains no pages.")
                for i in range(len(document)):
                    with closing(document[i]) as page:
                        pages.append(_inspect_page(page, off, dpi, full))
        except pdf.PdfiumError as exc:
            raise ValueError(f"Cannot inspect PDF: {exc}") from exc
    return dict(path=path.name, sha256=digest.hexdigest(),
                engine="PDFium via pypdfium2 " + str(pdf.PYPDFIUM_INFO), pages=pages)
