"""Build a self-contained local viewer with a bounded raster preview."""
import base64
import hashlib
import io
import json
import math
from importlib.resources import files
from pathlib import Path

import pypdfium2 as pdf


def hits(page):
    width, height = page["paper_mm"]
    out = []
    for tag, field in [("line", "line_ink_hits"), ("text", "cross_text_pairs")]:
        for item in page[field]:
            if not item["ink_pixels"]:
                continue
            x, y, u, v = item["box_mm"]
            if tag == "text":
                i, j, k, l = item["other_box_mm"]
                x, y, u, v = min(x, i), min(y, j), max(u, k), max(v, l)
            out.append(dict(kind=tag, text=item["text"], other=item.get("other"),
                            area=item["ink_mm2"], x=(x + u) / 2, y=(y + v) / 2,
                            rect=[x / width, 1 - v / height, (u - x) / width, (v - y) / height]))
    return sorted(out, key=lambda t: (-t["y"], t["x"]))


def html_report(path, report, language="en"):
    source = Path(path).read_bytes()
    if hashlib.sha256(source).hexdigest() != report["sha256"]:
        raise ValueError("Input changed during review. Re-run on a stable PDF.")
    data = {k: report[k] for k in ("path", "sha256", "version")}
    data.update(pages=[], lang=language)
    budget = 48_000_000
    doc = pdf.PdfDocument(source)
    try:
        for i, result in enumerate(report["pages"]):
            page = doc[i]
            try:
                w, h = page.get_size()
                if not all(math.isfinite(n) and n > 0 for n in (w, h)):
                    raise ValueError("Invalid page extent.")
                scale = min(5, 4096 / max(w, h))
                bmp = page.render(scale=scale, draw_annots=False)
                try:
                    buf = io.BytesIO()
                    bmp.to_pil().save(buf, format="PNG")
                    preview = base64.b64encode(buf.getvalue()).decode("ascii")
                finally:
                    bmp.close()
                budget -= len(preview)
                if budget < 0:
                    raise ValueError("HTML previews exceed 48 MB. Split the PDF or export JSON only.")
                data["pages"].append(dict(image=preview, hits=hits(result),
                                          warnings=result["warnings"], paper=result["paper_mm"],
                                          dpi=result["dpi"], stats=result["stats"]))
            finally:
                page.close()
    finally:
        doc.close()
    if not data["pages"]:
        raise ValueError("Empty PDF.")
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return files("dimsift").joinpath("report.html").read_text("utf-8").replace("%%DATA%%", payload)
