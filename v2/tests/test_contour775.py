# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import struct
from unittest import TestCase
import zlib

import contour775


def chunk(kind, data):
    return struct.pack(">I", len(data))+kind+data+struct.pack(">I", zlib.crc32(kind+data))


def image(mode=0, color=0, opened=False, overflow=False, labels=()):
    channels = {0:1, 2:3, 4:2, 6:4}[color]
    header = struct.pack(">IIBBBBB", 96, 64, 8, color, 0, 0, 0)
    raw = bytearray()
    prev = bytearray(96*channels)
    for y in range(64):
        row = bytearray()
        for x in range(96):
            # Notch in the top of an 80x48 rectangle plus an internal line.
            ink = (x in (8, 88) and 8 <= y <= 56 or
                   y == 56 and 8 <= x <= 88 and not opened or
                   y == 8 and (8 <= x <= 32 or 56 <= x <= 88) or
                   x in (32, 56) and 8 <= y <= 24 or
                   y == 24 and 32 <= x <= 56 or y == 36 and 24 <= x <= 60)
            gray = 0 if ink or (x,y) in labels or x == 0 else 255
            row.extend([gray]*(1 if channels <= 2 else 3))
            if channels in (2, 4):
                row.append(255)
        raw.append(mode)
        for i, value in enumerate(row):
            a = row[i-channels] if i >= channels else 0
            b = prev[i]
            c = prev[i-channels] if i >= channels else 0
            p = a+b-c
            predictor = min((a,b,c), key=lambda v: abs(v-p))
            raw.append((value-[0,a,b,(a+b)//2,predictor][mode]) % 256)
        prev = row
    if overflow:
        raw.extend(bytes(65536))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR", header)+
            chunk(b"IDAT", zlib.compress(raw))+chunk(b"IEND", b""))


CROP = [4, 4, 92, 60]
POINTS = [[0,0],[40,0],[40,24],[24,24],[24,16],[12,16],[12,24],[0,24],[0,0]]
EDGES = [a+b for a,b in zip(POINTS, POINTS[1:])]


class ContourTests(TestCase):
    def test_filters_and_channels(self):
        for mode, color in enumerate((0, 2, 4, 6, 2)):
            result = contour775.compare(image(mode, color), CROP, EDGES)
            self.assertTrue(result["verified"], result)
            self.assertEqual(result["fitted_px_per_mm"], 2)

    def test_same_bounds_different_contour(self):
        mirrored = [[a,24-b,c,24-d] for a,b,c,d in EDGES]
        result = contour775.compare(image(), CROP, mirrored)
        self.assertFalse(result["ok"])
        self.assertGreater(result["drawing_unmatched_px"], 0)
        self.assertGreater(result["model_unmatched_px"], 0)

    def test_detached_labels_require_opt_in(self):
        png = image(labels={(38+i, 11+i) for i in range(7)})
        self.assertFalse(contour775.compare(png, CROP, EDGES)["ok"])
        result = contour775.compare(png, CROP, EDGES, ignore_labels=True)
        self.assertTrue(result["verified"], result)
        # The independent interior line is also removed. Diagonal label is a single component.
        self.assertEqual(result["discarded_components"], 2)
        self.assertEqual(result["discarded_pixels"], 7+37)
        self.assertFalse(contour775.compare(png, CROP, EDGES, ignore_labels="yes")["ok"])

    def test_multiple_subjects_and_attached_text(self):
        second = {(x,y) for x in range(35,54) for y in range(6,22)}
        result = contour775.compare(image(labels=second), CROP, EDGES, ignore_labels=True)
        self.assertEqual(result["issues"], [dict(code="multiple_large_components")])
        attached = {(32+i, 8+i) for i in range(9)}
        result = contour775.compare(image(labels=attached), CROP, EDGES, ignore_labels=True)
        self.assertFalse(result["verified"])

    def test_rejections(self):
        png = image()
        for data, crop, edges in (
                (image(opened=True), CROP, EDGES), (png,CROP,EDGES[1:]),
                (png,CROP,[[a,b*2,c,d*2] for a,b,c,d in EDGES]),
                (png,CROP,EDGES*33), (png,CROP,EDGES+[[0,0,float("nan"),1]]),
                (png,[0,0,100,60],EDGES), (png[:-4], CROP, EDGES),
                (png[:-1]+b"X", CROP, EDGES), (image(overflow=True), CROP, EDGES)):
            result = contour775.compare(data, crop, edges)
            self.assertFalse(result["verified"], result)
            self.assertTrue(result["issues"])
