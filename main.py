#!/usr/bin/env python3
"""Wordless cartoon: a proud guard dog helps a raccoon raid the cookie jar.

Drawn from scratch with pure-standard-library shapes only (math/os/struct/
zlib) -- no third-party imaging library, no text anywhere in the frame.
Writes a 1024x1024 PNG to $MAKEFUN_OUTPUT_DIR, else $ENTRY_OUTPUT_DIR,
else /output, as entry.png.
"""
import math
import os
import struct
import zlib

S = 2  # supersample, then box-downsample for smooth edges
W = 1024 * S
INK = (43, 32, 38)


class Canvas:
    """Minimal RGB raster canvas: scanline span fills on a bytearray."""

    def __init__(self, width, height, bg):
        self.w = width
        self.h = height
        self.buf = bytearray(bytes(bg) * (width * height))
        self._color_bytes = {}

    def _cb(self, color):
        cb = self._color_bytes.get(color)
        if cb is None:
            cb = bytes(color)
            self._color_bytes[color] = cb
        return cb

    def hspan(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        if x0 > x1:
            x0, x1 = x1, x0
        x0 = max(0, int(math.floor(x0)))
        x1 = min(self.w - 1, int(math.ceil(x1)) - 1)
        if x1 < x0:
            return
        off = (y * self.w + x0) * 3
        self.buf[off:off + (x1 - x0 + 1) * 3] = self._cb(color) * (x1 - x0 + 1)

    def rect_fill(self, box, color):
        x0, y0, x1, y1 = box
        for y in range(max(0, int(math.floor(y0))),
                       min(self.h, int(math.ceil(y1)))):
            self.hspan(y, x0, x1, color)

    def ellipse_fill(self, box, color):
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        rx, ry = (x1 - x0) / 2.0, (y1 - y0) / 2.0
        if rx <= 0 or ry <= 0:
            return
        for y in range(max(0, int(math.floor(y0))),
                       min(self.h, int(math.ceil(y1)))):
            t = (y + 0.5 - cy) / ry
            if -1.0 < t < 1.0:
                dx = rx * math.sqrt(1.0 - t * t)
                self.hspan(y, cx - dx, cx + dx, color)

    def rrect_fill(self, box, rad, color):
        x0, y0, x1, y1 = box
        rad = max(0.0, min(rad, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
        self.rect_fill((x0 + rad, y0, x1 - rad, y1), color)
        self.rect_fill((x0, y0 + rad, x1, y1 - rad), color)
        d = 2 * rad
        for cx0, cy0 in ((x0, y0), (x1 - d, y0), (x0, y1 - d), (x1 - d, y1 - d)):
            self.ellipse_fill((cx0, cy0, cx0 + d, cy0 + d), color)

    def poly_fill(self, seq, color):
        ys = [p[1] for p in seq]
        edges = list(zip(seq, seq[1:] + seq[:1]))
        for y in range(max(0, int(math.floor(min(ys)))),
                       min(self.h, int(math.ceil(max(ys))))):
            yc = y + 0.5
            xs = []
            for (ax, ay), (bx, by) in edges:
                if (ay <= yc < by) or (by <= yc < ay):
                    xs.append(ax + (yc - ay) * (bx - ax) / (by - ay))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.hspan(y, xs[i], xs[i + 1], color)

    def circle_fill(self, cx, cy, r, color):
        self.ellipse_fill((cx - r, cy - r, cx + r, cy + r), color)

    def thick_line(self, seq, color, width):
        r = width / 2.0
        for (ax, ay), (bx, by) in zip(seq, seq[1:]):
            dx, dy = bx - ax, by - ay
            length = math.hypot(dx, dy)
            if length == 0:
                continue
            nx, ny = -dy / length * r, dx / length * r
            self.poly_fill([(ax + nx, ay + ny), (bx + nx, by + ny),
                            (bx - nx, by - ny), (ax - nx, ay - ny)], color)
        for x, y in seq:  # round caps and joints
            self.circle_fill(x, y, r, color)

    def arc_stroke(self, box, a0, a1, color, width):
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        rx, ry = (x1 - x0) / 2.0, (y1 - y0) / 2.0
        sweep = (a1 - a0) % 360.0
        if sweep == 0:
            sweep = 360.0
        # Stamp filled circles along the arc, stepping well under the
        # stroke width so the stroke has no gaps or scallops.
        step_px = max(1.0, width / 4.0)
        steps = max(8, int(math.radians(sweep) * max(rx, ry) / step_px) + 1)
        for i in range(steps + 1):
            ang = math.radians(a0 + sweep * i / steps)
            self.circle_fill(cx + rx * math.cos(ang),
                             cy + ry * math.sin(ang), width / 2.0, color)

    def pie_fill(self, box, a0, a1, color):
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        rx, ry = (x1 - x0) / 2.0, (y1 - y0) / 2.0
        sweep = (a1 - a0) % 360.0
        if sweep == 0:
            sweep = 360.0
        steps = max(12, int(sweep / 3.0) + 1)
        seq = [(cx, cy)]
        for i in range(steps + 1):
            ang = math.radians(a0 + sweep * i / steps)
            seq.append((cx + rx * math.cos(ang), cy + ry * math.sin(ang)))
        self.poly_fill(seq, color)


def _inset(box, w):
    return (box[0] + w, box[1] + w, box[2] - w, box[3] - w)


class Pen:
    """Scene-facing pen in 1024-space; scales onto the supersampled canvas.

    Outlines are drawn as a full shape in the outline colour with the fill
    shape inset by the stroke width on top, matching the cartoon look.
    """

    def __init__(self, canvas):
        self.c = canvas

    @staticmethod
    def _box(box):
        return tuple(v * S for v in box)

    @staticmethod
    def _seq(seq):
        return [(x * S, y * S) for x, y in seq]

    @staticmethod
    def _inner(box, width):
        """Fill box inset by the stroke, or None if the stroke swallows
        the whole shape (an inverted box must never be filled)."""
        inner = _inset(box, width * S)
        return inner if inner[2] > inner[0] and inner[3] > inner[1] else None

    def ell(self, box, fill, outline=INK, width=6):
        b = self._box(box)
        if outline:
            self.c.ellipse_fill(b, outline)
            inner = self._inner(b, width)
            if inner:
                self.c.ellipse_fill(inner, fill)
        else:
            self.c.ellipse_fill(b, fill)

    def circ(self, cx, cy, r, fill, outline=INK, width=6):
        self.ell((cx - r, cy - r, cx + r, cy + r), fill, outline, width)

    def rrect(self, box, rad, fill, outline=INK, width=6):
        b = self._box(box)
        if outline:
            self.c.rrect_fill(b, rad * S, outline)
            inner = self._inner(b, width)
            if inner:
                self.c.rrect_fill(inner, max(0, rad - width) * S, fill)
        else:
            self.c.rrect_fill(b, rad * S, fill)

    def rect(self, box, fill, outline=None, width=6):
        b = self._box(box)
        if outline:
            self.c.rect_fill(b, outline)
            inner = self._inner(b, width)
            if inner:
                self.c.rect_fill(inner, fill)
        else:
            self.c.rect_fill(b, fill)

    def poly(self, seq, fill, outline=INK, width=6):
        self.c.poly_fill(self._seq(seq), fill)
        if outline:
            self.line(list(seq) + [seq[0]], outline, width)

    def line(self, seq, fill, width=8):
        self.c.thick_line(self._seq(seq), fill, width * S)

    def arc(self, box, a0, a1, fill, width=7):
        self.c.arc_stroke(self._box(box), a0, a1, fill, width * S)

    def pie(self, box, a0, a1, fill, outline=INK, width=6):
        b = self._box(box)
        if outline:
            self.c.pie_fill(b, a0, a1, outline)
            inner = self._inner(b, width)
            if inner:
                self.c.pie_fill(inner, a0, a1, fill)
        else:
            self.c.pie_fill(b, a0, a1, fill)


def heart(pen, cx, cy, size, fill=(238, 84, 110)):
    seq = []
    for i in range(41):
        t = 2 * math.pi * i / 40
        x = 16 * math.sin(t) ** 3
        y = (13 * math.cos(t) - 5 * math.cos(2 * t)
             - 2 * math.cos(3 * t) - math.cos(4 * t))
        seq.append((cx + x * size / 16, cy - y * size / 16))
    pen.poly(seq, fill, outline=INK, width=4)


def star(pen, cx, cy, r, fill=(255, 205, 66)):
    seq = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rad = r if i % 2 == 0 else r * 0.45
        seq.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    pen.poly(seq, fill, outline=INK, width=4)


def cookie(pen, cx, cy, r):
    pen.circ(cx, cy, r, (222, 164, 92), width=5)
    for dx, dy, cr in ((-0.4, -0.3, 0.16), (0.35, -0.45, 0.13),
                       (0.1, 0.25, 0.18), (-0.45, 0.4, 0.12),
                       (0.55, 0.35, 0.14)):
        pen.circ(cx + dx * r, cy + dy * r, max(3, cr * r), (96, 54, 32),
                 outline=None, width=1)


def sparkle(pen, cx, cy, r, fill=(255, 214, 84)):
    pen.poly([(cx, cy - r), (cx + r * 0.22, cy - r * 0.22),
              (cx + r, cy), (cx + r * 0.22, cy + r * 0.22),
              (cx, cy + r), (cx - r * 0.22, cy + r * 0.22),
              (cx - r, cy), (cx - r * 0.22, cy - r * 0.22)],
             fill, outline=None)


def kitchen(p):
    p.rect((0, 0, 1024, 790), (255, 231, 196))            # warm wall
    p.rect((0, 790, 1024, 1024), (186, 128, 84))          # floor
    for x in range(0, 1025, 128):                          # floor boards
        p.line([(x, 790), (x - 60, 1024)], (160, 104, 64), 5)
    p.line([(0, 790), (1024, 790)], INK, 7)
    # night window, top left
    p.rrect((52, 56, 338, 344), 18, (43, 62, 110), width=9)
    p.circ(262, 128, 34, (255, 238, 170), outline=None, width=1)
    p.circ(246, 116, 30, (43, 62, 110), outline=None, width=1)
    for sx, sy in ((96, 110), (150, 176), (104, 258), (286, 238), (200, 96)):
        sparkle(p, sx, sy, 13, (255, 244, 190))
    p.line([(195, 56), (195, 344)], (120, 76, 48), 12)
    p.line([(52, 200), (338, 200)], (120, 76, 48), 12)
    p.poly([(52, 56), (118, 56), (92, 344), (52, 344)], (226, 96, 96))
    p.poly([(338, 56), (272, 56), (298, 344), (338, 344)], (226, 96, 96))
    # wall clock, hands only
    p.circ(540, 128, 54, (255, 252, 240), width=8)
    p.line([(540, 128), (540, 92)], INK, 8)
    p.line([(540, 128), (570, 142)], INK, 8)
    p.circ(540, 128, 8, (226, 96, 96), outline=None, width=1)
    # teal tile backsplash behind the counter
    p.rect((408, 292, 1024, 462), (150, 205, 198))
    for x in range(408, 1025, 77):
        p.line([(x, 292), (x, 462)], (118, 178, 170), 4)
    for y in (349, 406):
        p.line([(408, y), (1024, y)], (118, 178, 170), 4)
    # upper cabinets
    p.rrect((606, 52, 1006, 252), 14, (108, 154, 140), width=8)
    p.line([(806, 52), (806, 252)], INK, 6)
    p.circ(778, 168, 10, (255, 205, 66))
    p.circ(834, 168, 10, (255, 205, 66))
    # counter + cabinets below
    p.rrect((400, 452, 1024, 500), 10, (146, 92, 56), width=8)
    p.rect((432, 500, 1000, 812), (108, 154, 140))
    p.line([(432, 500), (1000, 500)], INK, 7)
    for x0 in (462, 660, 838):
        p.rrect((x0, 536, x0 + 140, 768), 12, (122, 168, 154), width=6)
        p.line([(x0 + 34, 566), (x0 + 106, 566)], (255, 205, 66), 10)
    p.rect((432, 812, 1000, 846), (84, 120, 108))
    p.line([(432, 846), (1000, 846)], INK, 6)


def snacks_on_counter(p):
    # cookie jar, lid off, cookies visible inside
    p.rrect((772, 300, 950, 458), 34, (205, 236, 242), width=8)
    cookie(p, 826, 410, 38)
    cookie(p, 898, 402, 42)
    cookie(p, 862, 344, 34)
    p.line([(790, 322), (790, 430)], (255, 255, 255), 12)  # glass shine
    p.ell((758, 272, 964, 322), (170, 220, 232), width=8)  # open mouth
    p.ell((790, 284, 932, 314), (222, 164, 92), width=5)   # cookies within
    for cx, cy in ((830, 298), (878, 292), (908, 302)):
        p.circ(cx, cy, 7, (96, 54, 32), outline=None, width=1)
    # lid tossed flat on the counter in front of the jar
    p.ell((818, 428, 944, 474), (226, 96, 96), width=7)
    p.circ(881, 440, 13, (255, 205, 66))
    for cx, cy in ((648, 446), (742, 448), (958, 470)):
        p.circ(cx, cy, 6, (160, 104, 56), outline=None, width=1)


def ladder(p):
    wood, dark = (196, 138, 82), (150, 98, 54)
    p.line([(512, 912), (618, 470)], wood, 26)
    p.line([(656, 912), (742, 470)], wood, 26)
    for t in (0.16, 0.36, 0.56, 0.76, 0.93):
        x1, y1 = 512 + 106 * t, 912 - 442 * t
        x2, y2 = 656 + 86 * t, 912 - 442 * t
        p.line([(x1, y1), (x2, y2)], dark, 18)


def raccoon(p):
    grey, dark_grey, cream = (150, 156, 168), (84, 88, 102), (240, 238, 230)
    # loot sack on its back, snacks poking out of the top
    p.ell((522, 238, 656, 408), (206, 88, 76), width=7)
    cookie(p, 552, 228, 32)
    p.poly([(560, 258), (628, 258), (612, 222), (576, 222)], (168, 64, 56))
    # body standing on the counter, leaning toward the jar
    p.ell((592, 300, 742, 462), grey, width=8)
    p.ell((626, 352, 716, 452), cream, width=5)
    p.ell((600, 430, 668, 472), dark_grey, width=6)        # feet
    p.ell((676, 430, 744, 472), dark_grey, width=6)
    # striped tail dangling over the counter edge, clear of the ladder
    tail = [(622, 436), (576, 484), (558, 538), (576, 588)]
    p.line(tail, INK, 64)
    p.line(tail, grey, 50)
    for x0, y0, x1, y1 in ((596, 452, 566, 478), (562, 502, 540, 532),
                           (552, 556, 584, 572)):
        p.line([(x0, y0), (x1, y1)], dark_grey, 20)
    # arm deep in the cookie jar, other arm hugging a cookie stack
    p.line([(712, 356), (822, 306)], grey, 34)
    p.circ(830, 302, 23, dark_grey, width=6)
    cookie(p, 604, 380, 29)
    cookie(p, 598, 350, 26)
    p.line([(624, 368), (592, 390)], grey, 30)
    p.circ(590, 394, 19, dark_grey, width=6)
    # head: pointy ears, bandit mask, stuffed cheek, smug grin
    p.poly([(618, 268), (606, 196), (664, 232)], grey)
    p.poly([(724, 250), (756, 186), (766, 262)], grey)
    p.poly([(626, 252), (620, 214), (650, 236)], (246, 180, 190), outline=None)
    p.poly([(736, 240), (750, 206), (756, 248)], (246, 180, 190), outline=None)
    p.ell((600, 210, 776, 366), grey, width=8)
    p.ell((636, 288, 748, 362), cream, width=5)            # muzzle
    p.circ(640, 322, 30, cream, outline=None, width=1)     # stuffed cheek
    p.poly([(602, 262), (774, 244), (770, 300), (606, 314)], (52, 50, 62),
           outline=None)                                   # mask band
    p.circ(662, 278, 17, (255, 255, 255), outline=None, width=1)
    p.circ(726, 272, 17, (255, 255, 255), outline=None, width=1)
    p.circ(672, 274, 9, INK, outline=None, width=1)       # eyes on the jar
    p.circ(736, 268, 9, INK, outline=None, width=1)
    p.ell((690, 306, 724, 332), INK, outline=None, width=1)  # nose
    p.arc((640, 300, 730, 362), 15, 140, INK, 7)           # grin
    p.poly([(676, 344), (692, 344), (684, 362)], (255, 255, 255), width=4)
    for cx, cy, r in ((786, 258, 20), (824, 226, 15)):
        sparkle(p, cx, cy, r)


def dog(p):
    fur, cream, patch = (238, 178, 102), (255, 240, 214), (178, 110, 62)
    # wagging tail with motion arcs
    p.line([(204, 756), (132, 706), (98, 638)], fur, 46)
    p.circ(96, 634, 27, cream, width=6)
    for box in ((18, 560, 150, 700), (2, 530, 176, 736)):
        p.arc(box, 300, 60, (150, 110, 80), 8)
    # body, sitting up proudly
    p.ell((168, 520, 486, 906), fur, width=9)
    p.ell((232, 600, 430, 892), cream, width=6)
    p.circ(430, 700, 52, patch, outline=None, width=1)     # side spot
    p.ell((140, 836, 316, 924), fur, width=8)              # haunch + foot
    p.ell((356, 836, 540, 924), fur, width=8)
    for fx in (196, 236, 420, 462):
        p.line([(fx, 884), (fx, 912)], INK, 6)             # toes
    # one front paw steadying the ladder, the other giving a proud thumbs-up
    p.line([(430, 640), (566, 700)], fur, 52)
    p.circ(576, 704, 36, cream, width=7)
    for dx in (-18, 0, 18):
        p.line([(576 + dx, 682), (576 + dx, 664)], INK, 6)
    p.line([(232, 652), (172, 622)], fur, 48)
    p.rrect((110, 566, 206, 644), 24, cream, width=7)      # fist
    p.rrect((140, 498, 196, 592), 27, cream, width=7)      # fat thumb up
    for dy in (590, 612):
        p.line([(168, dy), (198, dy)], INK, 5)             # curled fingers
    # head
    p.ell((196, 268, 292, 520), patch, width=8)            # floppy ear L
    p.ell((452, 262, 544, 500), patch, width=8)            # floppy ear R
    p.ell((206, 238, 528, 566), fur, width=9)
    p.circ(452, 330, 58, patch, outline=None, width=1)     # eye patch spot
    p.ell((286, 404, 486, 548), cream, width=6)            # muzzle
    p.ell((352, 402, 430, 462), (58, 40, 44), outline=None, width=1)
    p.circ(374, 420, 10, (255, 255, 255), outline=None, width=1)
    p.arc((310, 440, 470, 548), 10, 165, INK, 8)           # huge grin
    # tongue lolling out, drool drop of pure delight
    p.rrect((398, 500, 462, 592), 30, (244, 120, 150), width=7)
    p.line([(430, 516), (430, 566)], (214, 84, 116), 7)
    # heart eyes, gazing up at the thief in adoration
    heart(p, 310, 356, 30)
    heart(p, 446, 348, 30)
    p.arc((268, 292, 352, 340), 200, 335, INK, 9)          # raised brows
    p.arc((404, 284, 488, 332), 200, 335, INK, 9)
    p.circ(262, 452, 26, (250, 160, 140), outline=None, width=1)  # blush
    p.circ(492, 440, 24, (250, 160, 140), outline=None, width=1)
    # guard cap, worn with enormous pride, gold star badge (no lettering)
    p.pie((232, 150, 512, 360), 180, 360, (52, 72, 128), width=8)
    p.ell((222, 238, 522, 292), (38, 54, 100), width=7)    # brim band
    p.ell((330, 262, 560, 306), (38, 54, 100), width=7)    # peak
    star(p, 372, 206, 30)
    # collar with a round tag
    p.arc((238, 500, 500, 620), 15, 165, (214, 48, 72), 26)
    p.circ(372, 596, 26, (255, 205, 66), width=6)
    star(p, 372, 596, 15, (255, 170, 40))


def foreground(p):
    # ignored bone and empty bowl: guarding was never the plan
    p.line([(118, 962), (196, 934)], (255, 250, 235), 26)
    for cx, cy in ((112, 948), (114, 978), (200, 920), (202, 950)):
        p.circ(cx, cy, 20, (255, 250, 235), width=6)
    p.pie((706, 802, 862, 952), 0, 180, (120, 180, 230), width=7)
    p.ell((706, 852, 862, 902), (90, 150, 205), width=6)
    p.circ(784, 926, 16, (255, 205, 66), width=5)          # paw-print badge
    for cx, cy in ((620, 940), (904, 962), (952, 916)):
        p.circ(cx, cy, 7, (160, 104, 56), outline=None, width=1)
    # an adoring heart drifting from dog to raccoon
    heart(p, 634, 126, 15, (246, 130, 160))


def downsample(canvas):
    """Box-downsample the 2x canvas to 1024x1024 RGB bytes.

    Each source row is treated as one big integer so bytewise averaging of
    pixel pairs happens in C-speed bigint ops instead of a per-pixel loop:
    ((a>>1)&0x7f..) + ((b>>1)&0x7f..) + ((a|b)&0x01..) is round((a+b)/2)
    per byte with no carries between bytes (the | term rounds halves up
    instead of biasing edges dark the way a plain floor average would).
    Masks keep only the first pixel of each horizontal pair; channels are
    then de-interleaved with stride slices and re-interleaved by slice
    assignment.
    """
    row_len = canvas.w * 3
    pairs = canvas.w // 2
    mask_ff = int.from_bytes(bytes([255, 255, 255, 0, 0, 0]) * pairs, "big")
    mask_7f = int.from_bytes(bytes([127, 127, 127, 0, 0, 0]) * pairs, "big")
    mask_01 = int.from_bytes(bytes([1, 1, 1, 0, 0, 0]) * pairs, "big")

    def avg(a, b):
        return ((a >> 1) & mask_7f) + ((b >> 1) & mask_7f) + ((a | b) & mask_01)

    def h_avg(row_bytes):
        x = int.from_bytes(row_bytes, "big")
        return avg(x & mask_ff, (x << 24) & mask_ff)

    out_rows = []
    buf = canvas.buf
    for y in range(canvas.h // 2):
        top = h_avg(buf[(2 * y) * row_len:(2 * y + 1) * row_len])
        bottom = h_avg(buf[(2 * y + 1) * row_len:(2 * y + 2) * row_len])
        packed = avg(top, bottom).to_bytes(row_len, "big")
        row = bytearray(pairs * 3)
        for ch in range(3):
            row[ch::3] = packed[ch::6]
        out_rows.append(bytes(row))
    return out_rows


def write_png(path, width, height, rows):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                        8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    canvas = Canvas(W, W, (255, 231, 196))
    p = Pen(canvas)
    kitchen(p)
    snacks_on_counter(p)
    ladder(p)
    dog(p)
    raccoon(p)
    foreground(p)
    rows = downsample(canvas)
    out_dir = (os.environ.get("MAKEFUN_OUTPUT_DIR")
               or os.environ.get("ENTRY_OUTPUT_DIR") or "/output")
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), 1024, 1024, rows)


if __name__ == "__main__":
    main()
