#!/usr/bin/env python3
"""The Cat Clearly Did Not Knock Over That Mug.

Draws one square picture with nothing but the Python standard library:
an orange tabby sitting very calmly, halo on, one paw raised as if
swearing an oath, beside a mug that has somehow fallen over and
spilled its coffee everywhere.  The brown paw prints leading from
the puddle straight to the cat are, of course, pure coincidence.

The scene is rendered at twice the final size and box-downscaled,
which gives smooth anti-aliased edges without any imaging library.
Output: /output/entry.png at 1024x1024 (or a path given as argv[1]).
"""

import math
import os
import struct
import sys
import zlib

SIZE = 1024
SS = 2
W = SIZE * SS
H = SIZE * SS
_LUT_CACHE = {}


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


class Canvas:
    """An RGB framebuffer with fast horizontal-span fills."""

    def __init__(self, width, height):
        self.w = width
        self.h = height
        self.rows = [bytearray(width * 3) for _ in range(height)]

    def span(self, y, x0, x1, color, alpha=255):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w, int(x1))
        if x1 <= x0:
            return
        row = self.rows[y]
        if alpha >= 255:
            row[x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)
            return
        keep = 255 - alpha
        for ch in range(3):
            key = (color[ch], alpha)
            lut = _LUT_CACHE.get(key)
            if lut is None:
                lut = bytes((color[ch] * alpha + v * keep) // 255
                            for v in range(256))
                _LUT_CACHE[key] = lut
            seg = row[x0 * 3 + ch:x1 * 3:3]
            row[x0 * 3 + ch:x1 * 3:3] = seg.translate(lut)

    def rect(self, x, y, w, h, color, alpha=255):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, x * SS, (x + w) * SS, color, alpha)

    def vgrad(self, y0, y1, top, bottom):
        span_h = max(1, y1 - y0)
        for y in range(y0, y1):
            color = mix(top, bottom, (y - y0) / span_h)
            self.span(y, 0, self.w, color)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y_lo = int(cy - ry)
        y_hi = int(cy + ry)
        for y in range(y_lo, y_hi + 1):
            t = (y - cy) / ry
            if abs(t) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            self.span(y, cx - dx, cx + dx, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def ring(self, cx, cy, rx, ry, thick, color, alpha=255,
             start=0.0, end=360.0):
        steps = max(24, int(rx * 1.4))
        for i in range(steps + 1):
            ang = math.radians(start + (end - start) * i / steps)
            x = cx + rx * math.cos(ang)
            y = cy + ry * math.sin(ang)
            self.circle(x, y, thick / 2.0, color, alpha)

    def polygon(self, points, color, alpha=255):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if y1 == y2:
                    continue
                if min(y1, y2) <= y < max(y1, y2):
                    nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, nodes[i], nodes[i + 1], color, alpha)

    def line(self, x1, y1, x2, y2, thick, color, alpha=255):
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist / max(1.0, thick * 0.32)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                        thick / 2.0, color, alpha)

    def curve(self, points, thick, color, alpha=255):
        """A smooth polyline through points, Catmull-Rom style."""
        pts = [points[0]] + list(points) + [points[-1]]
        for i in range(len(pts) - 3):
            p0, p1, p2, p3 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
            steps = 22
            prev = None
            for s in range(steps + 1):
                t = s / steps
                t2, t3 = t * t, t * t * t
                x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                           + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                           + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
                y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                           + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                           + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
                if prev is not None:
                    self.line(prev[0], prev[1], x, y, thick, color, alpha)
                prev = (x, y)

    def star(self, cx, cy, r, color, alpha=255):
        self.polygon([(cx, cy - r), (cx + r * 0.22, cy - r * 0.22),
                      (cx + r, cy), (cx + r * 0.22, cy + r * 0.22),
                      (cx, cy + r), (cx - r * 0.22, cy + r * 0.22),
                      (cx - r, cy), (cx - r * 0.22, cy - r * 0.22)],
                     color, alpha)


def downscale(canvas):
    """Box-downscale the supersampled canvas to SIZE x SIZE bytes."""
    out = []
    rows = canvas.rows
    for y in range(SIZE):
        top = rows[y * SS]
        bot = rows[y * SS + 1]
        line = bytearray(SIZE * 3)
        for x in range(SIZE):
            i = x * 6
            j = i + 3
            line[x * 3] = (top[i] + top[j] + bot[i] + bot[j]) >> 2
            line[x * 3 + 1] = (top[i + 1] + top[j + 1]
                               + bot[i + 1] + bot[j + 1]) >> 2
            line[x * 3 + 2] = (top[i + 2] + top[j + 2]
                               + bot[i + 2] + bot[j + 2]) >> 2
        out.append(bytes(line))
    return out


def write_png(path, rows, width, height):
    def chunk(kind, data):
        body = kind + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                      8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(png)


# Palette: warm kitchen, orange tabby, teal mug, dark coffee.
WALL_TOP = (255, 240, 216)
WALL_BOT = (252, 205, 160)
ARCH = (255, 250, 233)
TABLE_TOP = (196, 132, 80)
TABLE_BOT = (146, 90, 52)
WOOD_LINE = (164, 104, 60)
FUR = (245, 158, 66)
FUR_DARK = (214, 116, 40)
FUR_DEEP = (178, 88, 30)
CREAM = (255, 243, 222)
PINK = (244, 130, 145)
PINK_SOFT = (252, 178, 178)
EYE_GREEN = (64, 160, 96)
INK = (52, 36, 28)
MUG = (24, 148, 156)
MUG_DARK = (16, 108, 118)
MUG_LIGHT = (86, 196, 198)
COFFEE = (94, 52, 26)
COFFEE_DARK = (66, 34, 16)
COFFEE_LIGHT = (140, 88, 46)
GOLD = (250, 196, 52)
GOLD_LIGHT = (255, 228, 130)
SHADOW = (120, 70, 40)


def draw_room(c):
    c.vgrad(0, 700 * SS, WALL_TOP, WALL_BOT)
    # A pale arch of morning light behind the very innocent cat.
    c.ellipse(392, 430, 352, 400, ARCH, alpha=170)
    c.circle(150, 150, 62, (255, 222, 140), alpha=200)
    c.circle(150, 150, 46, (255, 236, 170))
    # Hanging plant, top right, safely out of reach.
    c.line(905, 0, 905, 92, 5, (150, 110, 80))
    c.polygon([(858, 92), (952, 92), (934, 152), (876, 152)],
              (196, 110, 78))
    for dx, dy, r in [(-38, -6, 34), (0, -26, 40), (40, -4, 34),
                      (-18, 14, 28), (22, 16, 28)]:
        c.circle(905 + dx, 92 + dy, r, (92, 164, 92))
        c.circle(905 + dx - 8, 92 + dy - 8, r // 2, (124, 196, 116))
    # Table the crime scene sits on.
    c.vgrad(700 * SS, H, TABLE_TOP, TABLE_BOT)
    c.rect(0, 694, SIZE, 10, (226, 164, 104))
    for i, y in enumerate(range(742, 1010, 44)):
        c.line(0, y, SIZE, y + (8 if i % 2 else -6), 3,
               WOOD_LINE, alpha=90)
    for x, y, ln in [(120, 780, 180), (560, 824, 220), (240, 916, 260),
                     (700, 958, 200), (60, 972, 150)]:
        c.line(x, y, x + ln, y + 4, 3, WOOD_LINE, alpha=70)


def draw_spill(c):
    # The puddle: big, glossy, impossible to miss.
    c.ellipse(712, 884, 252, 54, COFFEE_DARK)
    c.ellipse(700, 876, 236, 48, COFFEE)
    c.ellipse(640, 862, 120, 22, COFFEE_LIGHT, alpha=160)
    c.ellipse(792, 892, 88, 16, COFFEE_LIGHT, alpha=110)
    for x, y, rx, ry in [(470, 902, 34, 10), (918, 846, 40, 12),
                         (952, 906, 26, 8), (540, 850, 20, 7),
                         (864, 934, 30, 9)]:
        c.ellipse(x, y, rx, ry, COFFEE)
    # Splash droplets flying off the puddle edge.
    for x, y, r in [(486, 852, 9), (520, 822, 7), (902, 800, 8),
                    (940, 826, 6), (610, 812, 6), (806, 806, 7)]:
        c.circle(x, y, r, COFFEE)
    # A last stream still pouring from the mug mouth.
    c.polygon([(648, 800), (676, 800), (700, 862), (640, 862)], COFFEE)
    c.polygon([(656, 802), (666, 802), (678, 856), (652, 856)],
              COFFEE_LIGHT, alpha=170)


def draw_mug(c):
    # Soft shadow under the fallen mug.
    c.ellipse(792, 856, 168, 26, SHADOW, alpha=110)
    # Handle, sticking up now that the mug is on its side.
    c.ring(856, 690, 52, 62, 26, MUG_DARK)
    c.ring(856, 690, 52, 62, 15, MUG)
    # Body lying on its side, mouth facing left toward the spill.
    c.polygon([(652, 676), (906, 692), (906, 820), (652, 838)], MUG)
    c.polygon([(652, 676), (906, 692), (906, 724), (652, 712)],
              MUG_LIGHT, alpha=150)
    c.polygon([(652, 806), (906, 792), (906, 820), (652, 838)],
              MUG_DARK, alpha=160)
    # Base of the mug on the right.
    c.ellipse(906, 756, 26, 64, MUG_DARK)
    c.ellipse(902, 756, 18, 54, MUG)
    # Open mouth with coffee still inside it.
    c.ellipse(652, 757, 34, 82, (240, 250, 248))
    c.ellipse(650, 757, 26, 72, COFFEE_DARK)
    c.ellipse(646, 790, 17, 38, COFFEE)
    c.ellipse(642, 812, 10, 18, COFFEE_LIGHT, alpha=180)
    # A cheerful white paw print printed on the mug.  Evidence, framed.
    c.ellipse(790, 762, 30, 24, (255, 255, 255), alpha=235)
    for dx, dy in [(-34, -26), (-12, -38), (12, -38), (34, -26)]:
        c.circle(790 + dx, 762 + dy, 11, (255, 255, 255), alpha=235)
    # Drips running down the mug body.
    c.line(700, 726, 694, 786, 9, COFFEE, alpha=220)
    c.circle(694, 792, 8, COFFEE)
    c.line(846, 716, 842, 762, 7, COFFEE, alpha=200)
    c.circle(842, 768, 6, COFFEE)


def paw_print(c, x, y, scale, alpha=235):
    c.ellipse(x, y, 17 * scale, 13 * scale, COFFEE, alpha=alpha)
    for dx, dy in [(-19, -14), (-7, -20), (7, -20), (19, -14)]:
        c.circle(x + dx * scale, y + dy * scale, 6.5 * scale,
                 COFFEE, alpha=alpha)


def draw_paw_trail(c):
    # The trail that ruins the alibi, leading from puddle to cat.
    paw_print(c, 648, 964, 1.05)
    paw_print(c, 566, 990, 0.95)
    paw_print(c, 492, 992, 0.88)


def draw_tail(c):
    # Tail curled neatly around the front, tip suspiciously coffee-wet.
    c.curve([(216, 828), (204, 916), (312, 968), (462, 962),
             (556, 916)], 44, FUR)
    for x, y in [(228, 900), (296, 944), (382, 956), (466, 946)]:
        c.line(x, y - 19, x + 10, y + 19, 13, FUR_DARK, alpha=200)
    c.circle(556, 916, 23, COFFEE)
    c.circle(548, 908, 10, COFFEE_LIGHT, alpha=180)
    c.ellipse(574, 948, 26, 8, COFFEE, alpha=200)


def draw_cat_body(c):
    c.ellipse(392, 918, 236, 34, SHADOW, alpha=120)
    # Sitting body, plump and composed.
    c.ellipse(392, 668, 196, 224, FUR)
    c.ellipse(392, 700, 150, 190, FUR, alpha=255)
    # Haunches.
    c.ellipse(238, 796, 82, 118, FUR)
    c.ellipse(546, 796, 82, 118, FUR)
    c.ellipse(238, 796, 58, 92, FUR_DARK, alpha=70)
    c.ellipse(546, 796, 58, 92, FUR_DARK, alpha=70)
    # Cream chest bib.
    c.ellipse(392, 688, 104, 134, CREAM)
    c.ellipse(392, 648, 78, 96, CREAM)
    # Body stripes on the flanks.
    for side in (-1, 1):
        for i, dy in enumerate((-70, -18, 36)):
            x = 392 + side * 168
            c.line(x, 640 + dy, x - side * 44, 656 + dy, 15,
                   FUR_DARK, alpha=190)
    # Front legs planted neatly together, like a statue of innocence.
    for x in (344, 440):
        c.line(x, 742, x, 896, 62, FUR)
        c.ellipse(x, 906, 44, 26, FUR)
        for dx in (-16, 0, 16):
            c.line(x + dx, 916, x + dx, 928, 4, FUR_DEEP, alpha=200)
    # One coffee-brown paw print on the table beside the front paws.
    paw_print(c, 392, 992, 0.8, alpha=210)


def draw_raised_paw(c):
    # Right paw raised high, swearing it was never near the mug.
    c.line(512, 612, 596, 478, 58, FUR)
    for t in (0.35, 0.62):
        x = 512 + (596 - 512) * t
        y = 612 + (478 - 612) * t
        c.line(x - 22, y + 12, x + 22, y - 12, 12, FUR_DARK, alpha=190)
    # The paw itself, pads facing the viewer.
    c.ellipse(606, 446, 52, 60, FUR)
    c.ellipse(606, 460, 30, 23, PINK)
    for dx, dy in [(-38, -38), (-13, -52), (13, -52), (38, -38)]:
        c.circle(606 + dx, 446 + dy, 13, FUR)
        c.circle(606 + dx, 446 + dy, 8, PINK)
    # One brown drip on the raised paw.  Coincidence, surely.
    c.line(620, 470, 624, 502, 8, COFFEE)
    c.circle(624, 508, 7, COFFEE)


def draw_cat_head(c):
    # Ears, upright and alert with honesty.
    c.polygon([(272, 300), (252, 140), (392, 226)], FUR)
    c.polygon([(512, 300), (532, 140), (392, 226)], FUR)
    c.polygon([(286, 272), (276, 178), (362, 232)], PINK_SOFT)
    c.polygon([(498, 272), (508, 178), (422, 232)], PINK_SOFT)
    # Head.
    c.ellipse(392, 392, 178, 162, FUR)
    c.ellipse(392, 420, 160, 136, FUR)
    # Forehead tabby stripes.
    for dx, ln in [(-64, 44), (-22, 58), (22, 58), (64, 44)]:
        c.line(392 + dx, 248, 392 + dx, 248 + ln, 14,
               FUR_DARK, alpha=210)
    # Cheek stripes.
    for side in (-1, 1):
        for dy in (0, 34):
            x = 392 + side * 158
            c.line(x, 420 + dy, x - side * 52, 432 + dy, 12,
                   FUR_DARK, alpha=180)
    # Cream muzzle.
    c.ellipse(392, 472, 96, 66, CREAM)
    c.ellipse(340, 452, 52, 42, CREAM)
    c.ellipse(444, 452, 52, 42, CREAM)
    # Blush, because butter would not melt.
    c.ellipse(282, 452, 34, 20, PINK, alpha=130)
    c.ellipse(502, 452, 34, 20, PINK, alpha=130)
    # Huge innocent eyes, gazing up and away from the mug.
    for cx in (322, 462):
        c.ellipse(cx, 384, 42, 52, (255, 255, 255))
        c.ellipse(cx - 12, 368, 30, 40, EYE_GREEN)
        c.ellipse(cx - 16, 362, 15, 26, INK)
        c.circle(cx - 23, 346, 10, (255, 255, 255))
        c.circle(cx + 2, 386, 5, (255, 255, 255), alpha=220)
        c.ring(cx, 384, 42, 52, 6, INK, start=180, end=360)
    # Raised brows of pure surprise.
    c.ring(322, 322, 40, 24, 8, FUR_DEEP, start=200, end=340)
    c.ring(462, 322, 40, 24, 8, FUR_DEEP, start=200, end=340)
    # Tiny nose and a small, blameless mouth.
    c.polygon([(376, 448), (408, 448), (392, 466)], PINK)
    c.ring(376, 462, 17, 14, 6, INK, start=20, end=160)
    c.ring(408, 462, 17, 14, 6, INK, start=20, end=160)
    # Whiskers, all present and correct.
    for side in (-1, 1):
        for i, dy in enumerate((-16, 2, 20)):
            x0 = 392 + side * 62
            x1 = 392 + side * 196
            c.line(x0, 462 + dy, x1, 446 + dy * 2, 5,
                   (255, 255, 255), alpha=235)
    # A single coffee freckle on one cheek.
    c.circle(486, 486, 7, COFFEE)
    c.circle(500, 500, 4, COFFEE)


def draw_halo(c):
    # The halo, polished for the occasion, floating just so.
    c.ellipse(392, 128, 118, 34, GOLD_LIGHT, alpha=110)
    c.ring(392, 124, 96, 26, 17, GOLD)
    c.ring(392, 124, 96, 26, 7, GOLD_LIGHT, start=180, end=330)
    for x, y, r in [(238, 96, 17), (548, 84, 21), (584, 176, 13),
                    (206, 196, 12), (500, 40, 12)]:
        c.star(x, y, r, GOLD)
        c.circle(x, y, 4, (255, 255, 255))


def draw_steam(c):
    # One faint steam curl rising off the puddle's far edge.
    c.curve([(962, 842), (950, 806), (970, 772), (958, 740)],
            8, (255, 255, 255), alpha=120)


def render():
    c = Canvas(W, H)
    draw_room(c)
    draw_spill(c)
    draw_paw_trail(c)
    draw_mug(c)
    draw_cat_body(c)
    draw_tail(c)
    draw_raised_paw(c)
    draw_cat_head(c)
    draw_halo(c)
    draw_steam(c)
    return downscale(c)


def main(argv):
    path = argv[1] if len(argv) > 1 else "/output/entry.png"
    write_png(path, render(), SIZE, SIZE)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
