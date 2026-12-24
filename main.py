#!/usr/bin/env python3
"""The Cat Clearly Did Not Knock Over That Mug.

Procedural 1024x1024 PNG, Python standard library only (no Pillow in the
grader). The scene is rasterised at 2x supersampling with scanline shapes
and box-downscaled for anti-aliasing, then encoded as PNG by hand with
struct + zlib.

The gag, readable at a glance: a very upright orange cat stares deadpan at
the viewer, whistling innocently under a crooked golden halo -- while one
front paw is still frozen in mid-air, a red mug lies tipped over in the
foreground, coffee pools across the floor, and little coffee paw-prints
lead straight back to the cat.
"""

import math
import os
import struct
import zlib

SIZE = 1024          # logical output size (square)
SS = 2               # supersampling factor
W = SIZE * SS        # raster width/height


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return (int(lerp(c1[0], c2[0], t)),
            int(lerp(c1[1], c2[1], t)),
            int(lerp(c1[2], c2[2], t)))


class Canvas:
    """RGB raster with scanline shape primitives in logical coordinates."""

    def __init__(self):
        self.buf = bytearray(W * W * 3)

    # -- low level ------------------------------------------------------
    def _span(self, y, x0, x1, color, alpha=255):
        """Fill one horizontal run on raster row y, x in [x0, x1]."""
        if y < 0 or y >= W:
            return
        if x0 < 0:
            x0 = 0
        if x1 >= W:
            x1 = W - 1
        if x1 < x0:
            return
        i = (y * W + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.buf[i:i + n * 3] = bytes(color) * n
        else:
            inv = 255 - alpha
            r, g, b = color
            buf = self.buf
            for _ in range(n):
                buf[i] = (r * alpha + buf[i] * inv) // 255
                buf[i + 1] = (g * alpha + buf[i + 1] * inv) // 255
                buf[i + 2] = (b * alpha + buf[i + 2] * inv) // 255
                i += 3

    # -- shapes (logical 1024-space coordinates) ------------------------
    def rect(self, x0, y0, x1, y1, color, alpha=255):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self._span(y, int(x0 * SS), int(x1 * SS), color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, rot=0.0):
        if rot == 0.0:
            y0 = int((cy - ry) * SS)
            y1 = int((cy + ry) * SS)
            for y in range(y0, y1 + 1):
                dy = (y / SS - cy) / ry
                if dy < -1.0 or dy > 1.0:
                    continue
                half = rx * math.sqrt(1.0 - dy * dy)
                self._span(y, int((cx - half) * SS), int((cx + half) * SS),
                           color, alpha)
            return
        # Rotated ellipse: test pixels inside its bounding box.
        cosr = math.cos(rot)
        sinr = math.sin(rot)
        reach = math.sqrt(rx * rx + ry * ry)
        x0 = int((cx - reach) * SS)
        x1 = int((cx + reach) * SS)
        y0 = int((cy - reach) * SS)
        y1 = int((cy + reach) * SS)
        for y in range(y0, y1 + 1):
            py = y / SS - cy
            run_start = None
            for x in range(x0, x1 + 2):
                inside = False
                if x <= x1:
                    px = x / SS - cx
                    u = (px * cosr + py * sinr) / rx
                    v = (-px * sinr + py * cosr) / ry
                    inside = u * u + v * v <= 1.0
                if inside and run_start is None:
                    run_start = x
                elif not inside and run_start is not None:
                    self._span(y, run_start, x - 1, color, alpha)
                    run_start = None

    def ring(self, cx, cy, rx, ry, thickness, color, alpha=255, rot=0.0):
        """Elliptical ring (for the halo). thickness is in logical px."""
        cosr = math.cos(rot)
        sinr = math.sin(rot)
        reach = math.sqrt(rx * rx + ry * ry) + thickness
        inner = 1.0 - thickness / max(rx, ry)
        x0 = int((cx - reach) * SS)
        x1 = int((cx + reach) * SS)
        y0 = int((cy - reach) * SS)
        y1 = int((cy + reach) * SS)
        for y in range(y0, y1 + 1):
            py = y / SS - cy
            run_start = None
            for x in range(x0, x1 + 2):
                inside = False
                if x <= x1:
                    px = x / SS - cx
                    u = (px * cosr + py * sinr) / rx
                    v = (-px * sinr + py * cosr) / ry
                    d = u * u + v * v
                    inside = inner * inner <= d <= 1.0
                if inside and run_start is None:
                    run_start = x
                elif not inside and run_start is not None:
                    self._span(y, run_start, x - 1, color, alpha)
                    run_start = None

    def poly(self, points, color, alpha=255):
        ys = [p[1] for p in points]
        y0 = int(min(ys) * SS)
        y1 = int(max(ys) * SS)
        n = len(points)
        for y in range(y0, y1 + 1):
            py = y / SS
            xs = []
            for i in range(n):
                ax, ay = points[i]
                bx, by = points[(i + 1) % n]
                if (ay <= py < by) or (by <= py < ay):
                    xs.append(ax + (py - ay) * (bx - ax) / (by - ay))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(y, int(xs[i] * SS), int(xs[i + 1] * SS),
                           color, alpha)

    def capsule(self, x1, y1, x2, y2, r, color, alpha=255):
        """Thick line segment with round caps."""
        dx = x2 - x1
        dy = y2 - y1
        length2 = dx * dx + dy * dy
        bx0 = int((min(x1, x2) - r) * SS)
        bx1 = int((max(x1, x2) + r) * SS)
        by0 = int((min(y1, y2) - r) * SS)
        by1 = int((max(y1, y2) + r) * SS)
        r2 = r * r
        for y in range(by0, by1 + 1):
            py = y / SS
            run_start = None
            for x in range(bx0, bx1 + 2):
                inside = False
                if x <= bx1:
                    px = x / SS
                    if length2 == 0:
                        t = 0.0
                    else:
                        t = ((px - x1) * dx + (py - y1) * dy) / length2
                        t = max(0.0, min(1.0, t))
                    ex = px - (x1 + t * dx)
                    ey = py - (y1 + t * dy)
                    inside = ex * ex + ey * ey <= r2
                if inside and run_start is None:
                    run_start = x
                elif not inside and run_start is not None:
                    self._span(y, run_start, x - 1, color, alpha)
                    run_start = None

    def polyline(self, points, r, color, alpha=255):
        for i in range(len(points) - 1):
            self.capsule(points[i][0], points[i][1],
                         points[i + 1][0], points[i + 1][1], r, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, r, color, alpha=255, steps=28):
        pts = []
        for i in range(steps + 1):
            a = lerp(a0, a1, i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, r, color, alpha)

    def star(self, cx, cy, r, color, alpha=255):
        pts = []
        for i in range(8):
            ang = i * math.pi / 4.0 - math.pi / 2.0
            rad = r if i % 2 == 0 else r * 0.32
            pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
        self.poly(pts, color, alpha)


# Palette
TEAL_DARK = (23, 77, 84)
TEAL_LIGHT = (52, 128, 133)
WOOD_DARK = (101, 64, 38)
WOOD_LIGHT = (150, 102, 62)
ORANGE = (238, 145, 52)
ORANGE_DARK = (199, 104, 30)
ORANGE_DEEP = (165, 78, 24)
CREAM = (253, 238, 214)
PINK = (244, 141, 152)
RED = (205, 48, 49)
RED_DARK = (158, 32, 38)
COFFEE = (74, 42, 22)
COFFEE_LIGHT = (122, 76, 40)
GOLD = (250, 197, 66)
GOLD_LIGHT = (255, 226, 130)
INK = (38, 28, 24)
WHITE = (255, 252, 246)


def draw_room(c):
    # Wall: vertical teal gradient.
    for y in range(0, 712):
        c.rect(0, y, SIZE, y + 1, mix(TEAL_DARK, TEAL_LIGHT, y / 712.0))
    # Soft window-light patch slanting across the wall.
    c.poly([(640, 0), (1024, 0), (1024, 470), (800, 712), (560, 712)],
           (255, 244, 200), alpha=26)
    # Baseboard.
    c.rect(0, 688, SIZE, 716, (240, 228, 200))
    c.rect(0, 688, SIZE, 696, (205, 190, 160))
    # Floor: warm wood gradient with plank seams in perspective.
    for y in range(716, SIZE):
        c.rect(0, y, SIZE, y + 1,
               mix(WOOD_LIGHT, WOOD_DARK, (y - 716) / 308.0))
    for x in range(-200, 1300, 170):
        c.capsule(x, 716, x - 90, 1024, 3, (70, 44, 26), alpha=120)
    for y in (790, 880, 975):
        c.capsule(0, y, SIZE, y, 3, (70, 44, 26), alpha=90)
    # Rug the crime scene sits on.
    c.ellipse(500, 905, 485, 118, (146, 44, 52))
    c.ellipse(500, 905, 440, 100, (172, 60, 62))
    c.ellipse(500, 905, 385, 82, (146, 44, 52))
    c.ellipse(500, 905, 330, 64, (188, 84, 76))


def draw_picture(c):
    # A framed fish portrait, knocked crooked -- second witness.
    frame = [(742, 118), (948, 168), (918, 330), (712, 280)]
    c.poly([(x + 8, y + 12) for x, y in frame], (10, 40, 44), alpha=90)
    c.poly(frame, (120, 80, 44))
    inner = [(762, 140), (926, 182), (902, 308), (738, 266)]
    c.poly(inner, (238, 226, 196))
    # Fish silhouette inside, tilted with the frame.
    c.ellipse(822, 224, 58, 26, (64, 120, 140), rot=0.24)
    c.poly([(872, 238), (902, 210), (898, 262)], (64, 120, 140))
    c.ellipse(792, 216, 6, 6, WHITE)


def draw_coffee(c):
    # Main puddle spreading from the mug toward the viewer.
    c.ellipse(752, 918, 248, 64, COFFEE)
    c.ellipse(730, 908, 205, 50, (146, 94, 52))
    c.ellipse(700, 900, 130, 34, COFFEE_LIGHT)
    # Glossy highlights on the puddle.
    c.ellipse(640, 892, 62, 12, (255, 230, 190), alpha=90)
    c.ellipse(828, 928, 44, 9, (255, 230, 190), alpha=70)
    # Splash droplets flung outward.
    for x, y, r in ((512, 886, 13), (548, 928, 9), (985, 872, 12),
                    (1002, 922, 8), (612, 962, 10), (905, 972, 9),
                    (470, 918, 7), (958, 838, 7)):
        c.ellipse(x, y, r, r * 0.62, COFFEE)
    # (Coffee paw-prints are drawn at the end of draw_mug, on top of the
    # cat's ground shadow, along the front edge of the rug.)


def draw_mug(c):
    # Ground shadow.
    c.ellipse(795, 905, 215, 42, (40, 18, 10), alpha=110)
    # Handle loop above the body (drawn first so its roots tuck under).
    c.arc(818, 668, 88, 62, math.pi * 0.95, math.pi * 2.05, 21, RED_DARK)
    c.arc(818, 668, 88, 62, math.pi * 1.05, math.pi * 1.75, 9,
          (232, 96, 92))
    # Body: a cylinder lying on its side, mouth down-left, base up-right.
    mouth = (682, 832)     # centre of the opening
    base = (884, 730)      # centre of the base
    # Perpendicular half-width vector of the cylinder.
    px, py = 43, 86
    body = [(mouth[0] - px, mouth[1] - py), (base[0] - px, base[1] - py),
            (base[0] + px, base[1] + py), (mouth[0] + px, mouth[1] + py)]
    c.poly(body, RED)
    # Cream bands wrapped around the mug.
    for t0, t1 in ((0.16, 0.30), (0.62, 0.76)):
        ax = lerp(mouth[0], base[0], t0)
        ay = lerp(mouth[1], base[1], t0)
        bx = lerp(mouth[0], base[0], t1)
        by = lerp(mouth[1], base[1], t1)
        c.poly([(ax - px, ay - py), (bx - px, by - py),
                (bx + px, by + py), (ax + px, ay + py)], CREAM)
    # Shading along the underside and a highlight along the top.
    c.poly([(mouth[0] + px * 0.35, mouth[1] + py * 0.35),
            (base[0] + px * 0.35, base[1] + py * 0.35),
            (base[0] + px, base[1] + py), (mouth[0] + px, mouth[1] + py)],
           RED_DARK, alpha=150)
    c.capsule(mouth[0] - px * 0.72, mouth[1] - py * 0.72,
              base[0] - px * 0.72, base[1] - py * 0.72, 13,
              (255, 170, 150), alpha=140)
    # Base disc.
    c.ellipse(base[0], base[1], 96, 40, RED_DARK, rot=1.11)
    c.ellipse(base[0], base[1], 74, 28, (178, 40, 44), rot=1.11)
    # Opening: cream rim, dark coffee still inside, spilling lip.
    c.ellipse(mouth[0], mouth[1], 97, 42, CREAM, rot=1.11)
    c.ellipse(mouth[0] - 4, mouth[1] + 2, 80, 32, COFFEE, rot=1.11)
    c.ellipse(mouth[0] - 16, mouth[1] - 6, 34, 12, COFFEE_LIGHT, rot=1.11)
    # A last drip escaping the lip into the puddle.
    c.capsule(648, 872, 640, 902, 9, COFFEE)
    c.ellipse(640, 908, 13, 9, COFFEE)
    # One faint steam wisp above the puddle, well clear of the mug so it
    # cannot read as decoration painted on the mug body.
    c.arc(596, 838, 13, 26, math.pi * 0.2, math.pi * 1.2, 5,
          WHITE, alpha=80, steps=20)
    # Coffee paw-prints escaping the puddle toward the cat, along the
    # front of the rug where nothing covers them.
    for x, y, s in ((588, 966, 1.0), (500, 982, 0.94), (414, 968, 0.88)):
        c.ellipse(x, y, 18 * s, 13 * s, COFFEE, alpha=230)
        for dx, dy in ((-17, -14), (0, -20), (17, -14)):
            c.ellipse(x + dx * s, y + dy * s, 7 * s, 9 * s,
                      COFFEE, alpha=230)


def draw_cat(c):
    # Ground shadow.
    c.ellipse(392, 938, 252, 44, (40, 18, 10), alpha=120)

    # Tail curling around the right side, tip pointing at the mug.
    tail = [(548, 852), (640, 884), (700, 862), (716, 812)]
    c.polyline(tail, 36, ORANGE)
    c.polyline(tail, 36, ORANGE)  # second pass firms the silhouette
    for x, y in ((612, 876), (672, 878), (706, 838)):
        c.capsule(x - 8, y - 26, x + 10, y + 24, 10, ORANGE_DARK)
    c.ellipse(716, 806, 34, 30, CREAM)  # pale tail tip

    # Body: big upright sitting loaf, haunches either side.
    c.ellipse(238, 812, 104, 128, ORANGE)
    c.ellipse(542, 812, 104, 128, ORANGE)
    c.ellipse(390, 694, 218, 252, ORANGE)
    # Belly/chest cream bib.
    c.ellipse(390, 726, 128, 190, CREAM)
    # Flank stripes.
    for x, y, dx in ((212, 640, -34), (196, 716, -30), (568, 640, 34),
                     (584, 716, 30)):
        c.capsule(x, y, x + dx, y + 44, 11, ORANGE_DARK)

    # Front leg planted primly; paw neat beside the paw-prints.
    c.capsule(322, 742, 316, 900, 44, ORANGE)
    c.ellipse(316, 916, 62, 32, ORANGE)
    c.ellipse(316, 922, 54, 24, CREAM)
    for dx in (-22, 0, 22):
        c.capsule(316 + dx, 906, 316 + dx, 926, 4, ORANGE_DEEP)

    # The guilty paw: still frozen mid-air toward the mug.
    c.capsule(472, 676, 606, 556, 42, ORANGE)
    c.capsule(520, 632, 566, 590, 12, ORANGE_DARK)  # stripe on raised leg
    c.ellipse(638, 540, 56, 46, ORANGE, rot=-0.5)
    c.ellipse(646, 548, 42, 34, CREAM, rot=-0.5)
    # Toe beans facing the viewer -- caught red-pawed.
    c.ellipse(652, 560, 17, 13, PINK, rot=-0.5)
    for x, y in ((620, 522), (648, 512), (674, 524)):
        c.ellipse(x, y, 8, 10, PINK)
    # Little motion arcs: the paw has *just* been there.
    c.arc(638, 540, 86, 72, math.pi * 1.15, math.pi * 1.62, 6,
          CREAM, alpha=200, steps=16)
    c.arc(638, 540, 112, 96, math.pi * 1.2, math.pi * 1.55, 5,
          CREAM, alpha=140, steps=16)

    # Ears (behind the head).
    c.poly([(238, 330), (282, 122), (402, 238)], ORANGE)
    c.poly([(542, 330), (498, 122), (378, 238)], ORANGE)
    c.poly([(272, 292), (296, 176), (362, 240)], PINK)
    c.poly([(508, 292), (484, 176), (418, 240)], PINK)

    # Head: big and round, cheeks wide.
    c.ellipse(390, 368, 202, 180, ORANGE)
    c.ellipse(222, 452, 62, 74, ORANGE)
    c.ellipse(558, 452, 62, 74, ORANGE)
    # Forehead tabby stripes.
    for x in (338, 390, 442):
        c.capsule(x, 208, x, 262, 10, ORANGE_DARK)
    # Cheek stripes.
    c.capsule(212, 404, 268, 420, 9, ORANGE_DARK)
    c.capsule(568, 404, 512, 420, 9, ORANGE_DARK)

    # Muzzle.
    c.ellipse(390, 462, 122, 78, CREAM)

    # Huge innocent eyes, pupils slid sideways toward the mug.
    for ex in (312, 468):
        c.ellipse(ex, 368, 54, 64, WHITE)
        c.ellipse(ex + 13, 372, 35, 48, (66, 140, 84))     # green iris
        c.ellipse(ex + 17, 374, 17, 32, INK)               # pupil
        c.ellipse(ex + 6, 352, 11, 13, WHITE)              # highlight
        c.ellipse(ex + 26, 392, 5, 6, WHITE)
    # Raised "who, me?" brows.
    c.arc(312, 300, 52, 30, math.pi * 1.12, math.pi * 1.88, 8, ORANGE_DEEP)
    c.arc(468, 300, 52, 30, math.pi * 1.12, math.pi * 1.88, 8, ORANGE_DEEP)

    # Nose and the whistling mouth, pursed off to one side.
    c.poly([(366, 432), (414, 432), (390, 458)], PINK)
    c.ellipse(424, 486, 17, 21, (120, 52, 44))
    c.ellipse(424, 486, 9, 12, (70, 28, 26))
    c.ring(424, 486, 19, 23, 5, ORANGE_DEEP)
    # Puffed cheek on the whistle side.
    c.ellipse(472, 478, 34, 26, (255, 196, 150), alpha=120)

    # Whiskers, fanned wide and unbothered.
    for sx, sy, ex, ey in ((300, 452, 128, 424), (296, 476, 122, 478),
                           (302, 500, 142, 534), (480, 452, 652, 424),
                           (484, 476, 658, 478), (478, 500, 638, 534)):
        c.capsule(sx, sy, ex, ey, 4, WHITE, alpha=235)

    # Musical notes drifting from the whistle -- *nothing to see here*.
    for x, y, s in ((512, 420, 1.0), (566, 362, 0.78)):
        c.ellipse(x, y, 17 * s, 12 * s, CREAM, rot=-0.35)
        c.capsule(x + 15 * s, y - 4 * s, x + 15 * s, y - 52 * s, 5, CREAM)
        c.poly([(x + 15 * s, y - 52 * s), (x + 40 * s, y - 42 * s),
                (x + 40 * s, y - 24 * s), (x + 15 * s, y - 34 * s)], CREAM)

    # The crooked halo: claim of sainthood, visibly slipping.
    c.ring(398, 92, 138, 38, 22, GOLD, alpha=70, rot=-0.21)
    c.ring(398, 92, 132, 35, 17, GOLD, rot=-0.21)
    c.arc(398, 92, 132, 35, math.pi * 1.05, math.pi * 1.55, 7, GOLD_LIGHT)
    c.star(528, 52, 20, GOLD_LIGHT)
    c.star(262, 66, 14, GOLD_LIGHT)
    c.star(662, 470, 16, GOLD_LIGHT)


def render():
    c = Canvas()
    draw_room(c)
    draw_picture(c)
    draw_coffee(c)
    draw_cat(c)
    # Mug last: it is foreground, so its open mouth must overlap the cat's
    # haunch and tail instead of being hidden behind them.
    draw_mug(c)
    return c


def downscale(canvas):
    """Box-downscale the supersampled raster to SIZE x SIZE."""
    src = canvas.buf
    out = bytearray(SIZE * SIZE * 3)
    stride = W * 3
    for y in range(SIZE):
        row0 = (2 * y) * stride
        row1 = row0 + stride
        dst = y * SIZE * 3
        for x in range(SIZE):
            i = row0 + x * 6
            j = row1 + x * 6
            out[dst] = (src[i] + src[i + 3] + src[j] + src[j + 3]) >> 2
            out[dst + 1] = (src[i + 1] + src[i + 4] +
                            src[j + 1] + src[j + 4]) >> 2
            out[dst + 2] = (src[i + 2] + src[i + 5] +
                            src[j + 2] + src[j + 5]) >> 2
            dst += 3
    return out


def encode_png(pixels):
    raw = bytearray()
    row_len = SIZE * 3
    for y in range(SIZE):
        raw.append(0)  # filter: none
        raw += pixels[y * row_len:(y + 1) * row_len]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    png = encode_png(downscale(render()))
    if os.path.isdir("/output"):
        path = os.path.join("/output", "entry.png")
    else:
        path = os.path.join(os.getcwd(), "entry.png")
    with open(path, "wb") as fh:
        fh.write(png)
    os.chmod(path, 0o644)


if __name__ == "__main__":
    main()
