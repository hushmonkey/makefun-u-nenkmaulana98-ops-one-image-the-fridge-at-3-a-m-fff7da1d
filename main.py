#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

Draws the inside of a fridge at 3 a.m. where the food is living its
secret night life: a pickle poker game under the cold bulb light.
Stdlib-only PNG renderer (no Pillow in the sandbox), deterministic.
Writes entry.png to $MAKEFUN_OUTPUT_DIR, else /output, else ./output.
"""
import math, os, struct, zlib

W = H = 1024
S = 2                      # supersample factor for anti-aliasing
RW = W * S

def C(hexs):
    return tuple(int(hexs[i:i+2], 16) for i in (0, 2, 4))

class Canvas:
    def __init__(self):
        self.rows = [bytearray(RW * 3) for _ in range(H * S)]

    # ---- low level spans (all coords in final 1024 space) ----
    def span(self, y, x0, x1, col, a=255):
        yi = int(y * S)
        if yi < 0 or yi >= H * S:
            return
        xa, xb = int(x0 * S), int(x1 * S)
        xa = max(0, xa); xb = min(RW, xb)
        if xb <= xa:
            return
        row = self.rows[yi]
        if a >= 255:
            row[xa*3:xb*3] = bytes(col) * (xb - xa)
        else:
            ia = 255 - a
            for x in range(xa, xb):
                i = x * 3
                row[i]   = (row[i] * ia + col[0] * a) // 255
                row[i+1] = (row[i+1] * ia + col[1] * a) // 255
                row[i+2] = (row[i+2] * ia + col[2] * a) // 255

    def vspan(self, x, y0, y1, col, a=255):
        for y in range(int(y0 * S), int(y1 * S)):
            self.span(y / S, x, x + 1 / S, col, a)

    def rect(self, x, y, w, h, col, a=255):
        for yy in range(int(y * S), int((y + h) * S)):
            self.span(yy / S, x, x + w, col, a)

    def ellipse(self, cx, cy, rx, ry, col, a=255, rot=0.0):
        if rx <= 0 or ry <= 0:
            return
        ca, sa = math.cos(rot), math.sin(rot)
        y0, y1 = int((cy - ry - abs(rx * sa) - 2) * S), int((cy + ry + abs(rx * sa) + 2) * S)
        for yi in range(max(0, y0), min(H * S, y1)):
            y = (yi + 0.5) / S - cy
            # local coords: u = ca*x + sa*y ; v = -sa*x + ca*y ; solve (u/rx)^2+(v/ry)^2=1
            A = (ca / rx) ** 2 + (sa / ry) ** 2
            B = 2 * y * (ca * sa / rx ** 2 - ca * sa / ry ** 2)
            Cc = (sa * y / rx) ** 2 + (ca * y / ry) ** 2 - 1
            disc = B * B - 4 * A * Cc
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            xa = cx + (-B - sq) / (2 * A); xb = cx + (-B + sq) / (2 * A)
            self.span(yi / S, xa, xb, col, a)

    def path(self, polys, col, a=255):
        """Fill one or more polygons (even-odd across the list)."""
        if isinstance(polys[0], tuple):
            polys = [polys]
        edges = []
        ymin = 10 ** 9; ymax = -10 ** 9
        for poly in polys:
            n = len(poly)
            for i in range(n):
                x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % n]
                if y1 == y2:
                    continue
                edges.append((x1, y1, x2, y2))
                ymin = min(ymin, y1, y2); ymax = max(ymax, y1, y2)
        for yi in range(max(0, int(ymin * S)), min(H * S, int(ymax * S) + 1)):
            y = (yi + 0.5) / S
            xs = []
            for x1, y1, x2, y2 in edges:
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yi / S, xs[i], xs[i + 1], col, a)

    def poly(self, pts, col, a=255):
        self.path([pts], col, a)

    def thick(self, pts, wdt, col, a=255):
        for i in range(len(pts) - 1):
            (x1, y1), (x2, y2) = pts[i], pts[i + 1]
            dx, dy = x2 - x1, y2 - y1
            L = math.hypot(dx, dy) or 1
            nx, ny = -dy / L * wdt / 2, dx / L * wdt / 2
            self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                       (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col, a)
            self.ellipse(x1, y1, wdt / 2, wdt / 2, col, a)
            self.ellipse(x2, y2, wdt / 2, wdt / 2, col, a)

    def rrect(self, x, y, w, h, r, col, a=255):
        pts = []
        for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                           (x + r, y + h - r, 90), (x + r, y + r, 180)):
            for k in range(5):
                t = math.radians(a0 + k * 22.5)
                pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
        self.poly(pts, col, a)

    def glow(self, cx, cy, r, col, peak=90, steps=6):
        for i in range(steps, 0, -1):
            rr = r * i / steps
            self.ellipse(cx, cy, rr, rr * 0.82, col, int(peak * (1 - i / (steps + 1)) / steps * 2) + 6)

    def shadow(self, cx, cy, rx, ry, a=80, rot=0.0):
        for k in (1.0, 0.8, 0.6):
            self.ellipse(cx, cy, rx * k, ry * k, (0, 0, 0), int(a * (1.15 - k)), rot)

    def downscale_png(self):
        out = []
        for oy in range(H):
            r0, r1 = self.rows[oy * 2], self.rows[oy * 2 + 1]
            row = bytearray(b'\x00' + bytes(W * 3))
            for x in range(W):
                i = x * 6; j = x * 3 + 1
                row[j]   = (r0[i] + r0[i+3] + r1[i] + r1[i+3]) // 4
                row[j+1] = (r0[i+1] + r0[i+4] + r1[i+1] + r1[i+4]) // 4
                row[j+2] = (r0[i+2] + r0[i+5] + r1[i+2] + r1[i+5]) // 4
            out.append(bytes(row))
        raw = b''.join(out)
        def chunk(tag, data):
            c = struct.pack('>I', len(data)) + tag + data
            return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
        ihdr = struct.pack('>IIBBBBB', W, H, 8, 2, 0, 0, 0)
        return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) +
                chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))

# ---------------- character helpers ----------------
def face(cv, cx, cy, ew, look=0, lid=0.0, brow=0, mouth='smile', blush=True):
    """Cartoon face: white eyes, pupils, brows, mouth. ew = eye width."""
    for sgn in (-1, 1):
        ex = cx + sgn * ew * 0.95
        cv.ellipse(ex, cy, ew, ew * 1.25, C('ffffff'))
        cv.ellipse(ex + look, cy + ew * 0.15, ew * 0.52, ew * 0.62, C('1b1b22'))
        cv.ellipse(ex + look - ew * 0.18, cy - ew * 0.28, ew * 0.16, ew * 0.16, C('ffffff'))
        if lid > 0:  # heavy lid
            cv.ellipse(ex, cy - ew * (1.05 - lid * 0.9), ew * 1.08, ew * lid * 0.95, C('3f7a34'))
    my = cy + ew * 2.15
    if mouth == 'smile':
        pts = [(cx - ew * 1.1 + ew * 2.2 * t / 12,
                my + math.sin(t / 12 * math.pi) * ew * 0.95) for t in range(13)]
        cv.thick(pts, max(3, ew * 0.34), C('14301c'))
    elif mouth == 'grin':
        cv.ellipse(cx, my, ew * 1.25, ew * 0.8, C('ffffff'))
        cv.thick([(cx - ew * 1.25, my - ew * 0.35), (cx + ew * 1.25, my - ew * 0.35)], 3, C('14301c'))
        pts = [(cx - ew * 1.25 + ew * 2.5 * t / 12,
                my - ew * 0.35 + math.sin(t / 12 * math.pi) * ew * 0.75) for t in range(13)]
        cv.thick(pts, max(3, ew * 0.3), C('14301c'))
    elif mouth == 'flat':
        cv.thick([(cx - ew * 0.8, my), (cx + ew * 0.8, my)], max(3, ew * 0.32), C('14301c'))
    elif mouth == 'o':
        cv.ellipse(cx, my + ew * 0.2, ew * 0.45, ew * 0.55, C('14301c'))
    if brow:
        for sgn in (-1, 1):
            yb = cy - ew * 1.75 - brow * sgn * ew * 0.15
            cv.thick([(cx + sgn * ew * 0.15, yb + brow * ew * 0.3),
                      (cx + sgn * ew * 1.8, yb - brow * ew * 0.35)], max(3, ew * 0.3), C('14301c'))
    if blush:
        for sgn in (-1, 1):
            cv.ellipse(cx + sgn * ew * 1.9, cy + ew * 1.05, ew * 0.55, ew * 0.38, C('ff8f7a'), 110)

def pickle(cv, cx, cy, w, h, rot=0.0, look=0, mouth='smile', lid=0.0, brow=0,
           card_ang=None, card_side=1):
    """A pickle character sitting, holding a fanned poker card."""
    cv.ellipse(cx, cy, w * 0.62, h * 0.62, C('0e1a24'), 70, rot)  # ground shadow halo-ish
    body = C('4da53f'); dark = C('2e7029'); lite = C('8fd46a')
    cv.ellipse(cx, cy, w / 2, h / 2, dark, rot=rot)
    cv.ellipse(cx - w * 0.04, cy - h * 0.05, w * 0.46, h * 0.46, body, rot=rot)
    # stripes
    for off in (-0.28, -0.1, 0.12, 0.3):
        sx = cx + off * w
        cv.thick([(sx, cy - h * 0.38), (sx + off * w * 0.35, cy + h * 0.4)], 5, lite)
    # bumps / seeds
    for bx, by, br, bc in ((-0.3, -0.22, 7, lite), (0.26, -0.3, 6, dark),
                            (-0.36, 0.14, 6, dark), (0.34, 0.2, 7, lite),
                            (0.05, -0.36, 5, lite)):
        cv.ellipse(cx + bx * w, cy + by * h, br, br * 0.8, bc, rot=rot)
    face(cv, cx, cy - h * 0.12, w * 0.16, look=look, lid=lid, brow=brow, mouth=mouth)
    # arms + card
    if card_ang is not None:
        hx, hy = cx + card_side * w * 0.52, cy + h * 0.18
        cv.thick([(cx + card_side * w * 0.3, cy + h * 0.22), (hx, hy)], 10, dark)
        cw, chh = w * 0.66, h * 0.42
        ca, sa = math.cos(card_ang), math.sin(card_ang)
        corn = [(-cw/2, -chh/2), (cw/2, -chh/2), (cw/2, chh/2), (-cw/2, chh/2)]
        pts = [(hx + x * ca - y * sa, hy + x * sa + y * ca) for x, y in corn]
        cv.poly(pts, C('20222b'))
        inset = 5
        pts2 = [(hx + (x) * ca - (y) * sa, hy + (x) * sa + (y) * ca)
                for x, y in ((-cw/2 + inset, -chh/2 + inset), (cw/2 - inset, -chh/2 + inset),
                             (cw/2 - inset, chh/2 - inset), (-cw/2 + inset, chh/2 - inset))]
        cv.poly(pts2, C('f5f1e6'))
        for di in range(3):
            for dj in range(2):
                px = hx + ((-cw/4) + di * cw/4) * ca - ((-chh/6) + dj * chh/3) * sa
                py = hy + ((-cw/4) + di * cw/4) * sa + ((-chh/6) + dj * chh/3) * ca
                d = 7
                cv.poly([(px, py - d), (px + d * 0.7, py), (px, py + d), (px - d * 0.7, py)], C('c93a3a'))
        cv.ellipse(hx, hy, 9, 9, dark)

def chip_stack(cv, cx, cy, r, n, col):
    ch = r * 0.34
    for i in range(n):
        yy = cy - i * ch
        cv.ellipse(cx, yy + ch * 0.5, r, ch * 0.5, C('20242e'))
        cv.rect(cx - r, yy, 2 * r, ch * 0.5, col)
        cv.ellipse(cx, yy, r, ch * 0.5, col)
        for k in range(6):
            t = k * math.pi / 3 + i * 0.4
            x = cx + r * 0.92 * math.cos(t); y = yy + ch * 0.5 * 0.92 * math.sin(t)
            cv.ellipse(x, y, r * 0.13, r * 0.09, C('ffffff'))
    cv.ellipse(cx, cy - (n - 1) * ch, r * 0.55, ch * 0.28, C('ffffff'))

def playing_card(cv, cx, cy, w, h, ang, front=None):
    ca, sa = math.cos(ang), math.sin(ang)
    def T(x, y):
        return (cx + x * ca - y * sa, cy + x * sa + y * ca)
    cv.poly([T(-w/2, -h/2), T(w/2, -h/2), T(w/2, h/2), T(-w/2, h/2)], C('20222b'))
    ins = 6
    cv.poly([T(-w/2+ins, -h/2+ins), T(w/2-ins, -h/2+ins), T(w/2-ins, h/2-ins), T(-w/2+ins, h/2-ins)],
            C('f7f3e8') if front else C('2a5fa8'))
    if front:
        cv.poly([T(-w*0.16, -h*0.28), T(w*0.05, -h*0.05), T(-w*0.16, h*0.18), T(-w*0.37, -h*0.05)], C('22252d'))
    else:
        for di in range(4):
            for dj in range(3):
                px, py = T(-w*0.32 + di * w * 0.21, -h*0.3 + dj * h * 0.3)
                d = w * 0.07
                cv.poly([(px, py-d), (px+d*0.7, py), (px, py+d), (px-d*0.7, py)], C('e8eef7'))

DIGITS = {'0': ['###','#.#','#.#','#.#','###'], '1': ['.#.','##.','.#.','.#.','###'],
          '2': ['###','..#','###','#..','###'], '3': ['###','..#','.##','..#','###'],
          ':': ['...','.#.','...','.#.','...']}
def led_clock(cv, x, y, text, cell=13):
    cv.rrect(x - 10, y - 10, len(text) * cell * 3.4 + 14, 5 * cell * 1.35 + 16, 10, C('14181f'))
    cx = x
    for ch in text:
        g = DIGITS[ch]
        for r in range(5):
            for c in range(3):
                if g[r][c] == '#':
                    cv.rect(cx + c * cell, y + r * cell, cell * 0.82, cell * 0.82, C('ff4b3e'))
        cx += (cell * 2.1 if ch == ':' else cell * 3.6)

# ---------------- scene ----------------
def bottle(cv, cx, top, h, w, col, cap, label):
    cv.rrect(cx - w / 2, top + h * 0.22, w, h * 0.78, 12, col)
    cv.poly([(cx - w * 0.5, top + h * 0.34), (cx - w * 0.18, top + h * 0.13),
             (cx + w * 0.18, top + h * 0.13), (cx + w * 0.5, top + h * 0.34)], col)
    cv.rect(cx - w * 0.2, top, w * 0.4, h * 0.15, col)
    cv.rrect(cx - w * 0.24, top - h * 0.03, w * 0.48, h * 0.2, 4, cap)
    cv.rrect(cx - w * 0.34, top + h * 0.45, w * 0.68, h * 0.3, 6, C('f3ead2'))
    cv.rect(cx - w * 0.2, top + h * 0.55, w * 0.4, h * 0.06, C(label))
    cv.rect(cx - w * 0.2, top + h * 0.66, w * 0.4, h * 0.06, C(label))
    cv.rect(cx - w * 0.34, top + h * 0.24, w * 0.12, h * 0.55, C('ffffff'), 60)

def jar(cv, cx, top, w, h, glass, lidcol, content):
    cv.rrect(cx - w / 2, top + h * 0.14, w, h * 0.86, 16, content)
    cv.rrect(cx - w / 2, top + h * 0.14, w, h * 0.86, 16, C(glass), 90)
    cv.rrect(cx - w * 0.56, top, w * 1.12, h * 0.18, 8, C(lidcol))
    for i in range(5):
        cv.rect(cx - w * 0.56 + 4 + i * w * 0.22, top + 3, 3, h * 0.12, C('000000'), 60)
    cv.rect(cx - w * 0.36, top + h * 0.24, w * 0.14, h * 0.55, C('ffffff'), 90)

def carton(cv, cx, top, w, h, col):
    cv.poly([(cx - w / 2, top + h * 0.2), (cx + w / 2, top + h * 0.2),
             (cx, top - 4), (cx - w / 2, top + h * 0.42)], col)
    cv.poly([(cx, top - 4), (cx + w / 2, top + h * 0.2), (cx + w * 0.18, top + h * 0.42),
             (cx + w * 0.14, top + h * 0.2)], C('ffffff'), 40)
    cv.rect(cx - w / 2, top + h * 0.42, w, h * 0.58, col)
    cv.ellipse(cx, top + h * 0.68, w * 0.22, h * 0.17, C('ffffff'))
    cv.ellipse(cx, top + h * 0.68, w * 0.13, h * 0.1, C('7fb2d9'))

def cake(cv, cx, cy, w, h, eaten):
    cv.ellipse(cx, cy + h * 0.52, w * 0.62, h * 0.18, C('0d1620'), 110)
    cv.ellipse(cx, cy + h * 0.4, w * 0.5, h * 0.34, C('e9e2d0'))
    cv.poly([(cx - w * 0.5, cy - h * 0.1), (cx + w * 0.5, cy - h * 0.1),
             (cx + w * 0.5, cy + h * 0.12), (cx - w * 0.5, cy + h * 0.12)], C('f2cc9b'))
    cv.ellipse(cx, cy - h * 0.1, w * 0.5, h * 0.2, C('f7e3c3'))
    cv.path([[(cx - w * 0.5, cy - h * 0.1), (cx + w * 0.5, cy - h * 0.1),
              (cx + w * 0.5, cy - h * 0.02), (cx - w * 0.5, cy - h * 0.02)],
             [(cx - w * 0.5, cy - h * 0.14), (cx - w * 0.34, cy - h * 0.14),
              (cx - w * 0.34, cy + h * 0.01), (cx - w * 0.5, cy + h * 0.01)]], C('ffe9f2'))
    if eaten:
        cv.ellipse(cx + w * 0.42, cy + h * 0.02, w * 0.17, h * 0.24, C('d99a5b'))
        cv.ellipse(cx + w * 0.42, cy + h * 0.02, w * 0.12, h * 0.17, C('8a4d22'))
    for dx in (-0.28, 0.0, 0.28):
        cv.ellipse(cx + dx * w, cy - h * 0.32, 9, 12, C('d62b3c'))
        cv.thick([(cx + dx * w, cy - h * 0.32), (cx + dx * w + 4, cy - h * 0.5)], 3, C('3f6b2a'))

def eggs(cv, cx, cy, w):
    cv.poly([(cx - w / 2, cy), (cx - w * 0.38, cy - w * 0.42), (cx + w * 0.38, cy - w * 0.42),
             (cx + w / 2, cy), (cx + w * 0.44, cy + w * 0.16), (cx - w * 0.44, cy + w * 0.16)], C('b8c8d4'))
    for i, fx in enumerate((-0.3, 0.0, 0.3)):
        ex = cx + fx * w
        cv.ellipse(ex, cy - w * 0.3, w * 0.11, w * 0.14, C('f2e9d8'))
        if i == 1:
            cv.ellipse(ex, cy - w * 0.3, w * 0.045, w * 0.055, C('1b1b22'))
            cv.ellipse(ex - 3, cy - w * 0.33, w * 0.015, w * 0.015, C('ffffff'))

def milk_character(cv, cx, top, w, h):
    carton(cv, cx, top, w, h, C('7fb2d9'))
    cv.ellipse(cx, top + h * 0.4, w * 0.15, w * 0.19, C('ffffff'))
    cv.ellipse(cx - w * 0.2, top + h * 0.68, w * 0.11, w * 0.14, C('1b1b22'))
    cv.ellipse(cx + w * 0.2, top + h * 0.68, w * 0.11, w * 0.14, C('1b1b22'))
    cv.thick([(cx - w * 0.14, top + h * 0.82), (cx + w * 0.14, top + h * 0.82)], 5, C('14304a'))

def draw_scene(cv, mode='poker'):
    # ---- fridge shell ----
    cv.rect(0, 0, W, H, C('10151d'))
    cv.rrect(28, 28, 968, 968, 42, C('27364a'))
    cv.rrect(58, 58, 908, 908, 30, C('31455c'))
    # inner back wall gradient (stacked bands)
    for i in range(28):
        t = i / 27
        col = tuple(int(a + (b - a) * t) for a, b in zip(C('3d5a74'), C('22374c')))
        cv.rect(84, 84 + i * 31, 856, 32, col)
    # side walls + depth
    cv.poly([(84, 120), (150, 84), (150, 940), (84, 900)], C('2a415a'))
    cv.poly([(940, 120), (874, 84), (874, 940), (940, 900)], C('1c2c40'))
    # bulb glow centre-top
    cv.glow(512, 150, 330, C('a8d4f0'), peak=70)
    # back-wall vent slits (top) + frost speckle
    for i in range(5):
        cv.rrect(392 + i * 48, 118, 28, 8, 4, C('182636'))
    for sx, sy in ((200, 220), (300, 300), (720, 260), (800, 360), (240, 420), (660, 480), (820, 520)):
        cv.ellipse(sx, sy, 3, 2, C('cfe8f7'), 120)

    # ---- shelves ----
    for sy in (470, 690):
        cv.rect(120, sy, 784, 14, C('54748f'))
        cv.rect(120, sy + 12, 784, 6, C('33475e'))
        cv.rect(120, sy, 784, 3, C('9fc6dd'))
    cv.rect(150, 484, 10, 26, C('33475e')); cv.rect(864, 484, 10, 26, C('33475e'))
    cv.rect(150, 704, 10, 26, C('33475e')); cv.rect(864, 704, 10, 26, C('33475e'))

    # ---- TOP SHELF (y~330-470): jars, condiments, egg tray ----
    jar(cv, 215, 322, 104, 148, '9fd4e8', 'b03a2e', C('8a5626'))          # salsa
    bottle(cv, 338, 316, 154, 62, C('d64535'), C('e8b64c'), 'f7e8c8')    # ketchup
    bottle(cv, 432, 324, 146, 58, C('f0b04a'), C('2e7029'), '7a2e12')    # mustard-ish
    jar(cv, 552, 330, 98, 140, '9fd4e8', '2a5fa8', C('d98a3d'))           # pickled peppers
    bottle(cv, 650, 320, 150, 60, C('e8f2f8'), C('b03a2e'), '2a5fa8')    # mayo
    eggs(cv, 760, 448, 150)
    # small yogurt cup snoozing on top shelf
    cv.rrect(858, 416, 58, 46, 8, C('e85d75'))
    cv.rrect(858, 416, 58, 12, 6, C('f7e8ee'))
    cv.thick([(842, 432), (856, 438), (870, 432)], 4, C('1b1b22'), 160)

    # ---- MIDDLE SHELF (y~500-690) ----
    milk_character(cv, 205, 512, 104, 168)
    bottle(cv, 300, 522, 158, 56, C('5b8c46'), C('d9d9d9'), 'f7e8c8')    # wine-ish
    jar(cv, 395, 528, 78, 150, '9fd4e8', 'c9a227', C('a86f2a'))           # honey
    # leftover bowl with a worried face
    cv.ellipse(478, 656, 62, 16, C('0d1620'), 100)
    cv.poly([(428, 618), (528, 618), (512, 662), (444, 662)], C('d8dee6'))
    cv.ellipse(478, 622, 52, 14, C('8a6a3b'))
    cv.ellipse(478, 640, 34, 12, C('f2e9d8'), 70)
    cv.ellipse(462, 642, 5, 6, C('1b1b22')); cv.ellipse(494, 642, 5, 6, C('1b1b22'))
    cv.thick([(466, 652), (478, 648), (490, 652)], 3, C('1b1b22'))
    cv.thick([(452, 632), (468, 636)], 4, C('1b1b22'))
    cv.thick([(504, 632), (488, 636)], 4, C('1b1b22'))
    # cheese wedge snoozing
    cv.poly([(575, 668), (660, 668), (575, 600)], C('f2c14e'))
    cv.poly([(575, 668), (660, 668), (575, 620)], C('e8a83d'))
    cv.ellipse(600, 648, 9, 7, C('d9982e')); cv.ellipse(618, 634, 7, 5, C('d9982e'))
    cv.thick([(592, 640), (604, 644), (616, 640)], 3, C('7a4a12'))
    # cake slice, bite taken
    cake(cv, 760, 632, 150, 84, eaten=True)

    # ---- BOTTOM SHELF (playing surface) ----
    cv.rect(120, 900, 784, 14, C('54748f')); cv.rect(120, 900, 784, 3, C('9fc6dd'))
    # cold mist pooling along the bottom
    for i, (mx, my, mr) in enumerate(((300, 880, 260), (560, 895, 300), (760, 875, 220))):
        cv.ellipse(mx, my, mr, 34, C('bcd9ea'), 34 - i * 5)
    # card mat
    cv.shadow(512, 848, 400, 66, 90)
    cv.ellipse(512, 810, 385, 105, C('1e6b3a'))
    cv.ellipse(512, 810, 368, 92, C('175c31'))
    cv.ellipse(512, 798, 340, 78, C('2c7a44'))
    cv.ellipse(500, 786, 250, 48, C('38a05a'), 120)

    # loose cards face-down at the right edge
    playing_card(cv, 848, 800, 92, 130, 0.5)
    playing_card(cv, 872, 832, 92, 130, 0.9)

    if mode == 'poker':
        # chips: left tower + tipped pile near the winner
        chip_stack(cv, 252, 828, 34, 4, C('c93a3a'))
        chip_stack(cv, 296, 832, 34, 3, C('2a5fa8'))
        for cx, cy, col in ((680, 856, C('c93a3a')), (712, 862, C('2a5fa8')), (696, 838, C('e8b64c'))):
            cv.ellipse(cx, cy, 30, 13, C('20242e'))
            cv.ellipse(cx, cy - 8, 30, 13, col)
            cv.ellipse(cx, cy - 8, 16, 7, C('ffffff'))
        # three pickle players around the mat
        pickle(cv, 512, 660, 210, 250, rot=0.0, look=0, mouth='grin', brow=1,
               card_ang=0.12, card_side=1)
        pickle(cv, 262, 700, 180, 215, rot=-0.14, look=10, mouth='flat', lid=0.55,
               card_ang=-0.35, card_side=1)
        pickle(cv, 772, 688, 185, 220, rot=0.14, look=-12, mouth='o', lid=0.35,
               card_ang=0.4, card_side=-1)
        # community cards face up
        playing_card(cv, 470, 812, 76, 106, -0.12, front=True)
        playing_card(cv, 548, 818, 76, 106, 0.18, front=True)
    elif mode == 'toast':
        # pickles frozen mid-toast, glasses raised, one spilling chip
        pickle(cv, 512, 672, 225, 265, rot=0.0, look=0, mouth='grin', brow=1, card_ang=0.2, card_side=1)
        pickle(cv, 268, 706, 185, 220, rot=-0.15, look=10, mouth='smile', lid=0.2, card_ang=-0.4, card_side=1)
        pickle(cv, 766, 706, 185, 220, rot=0.15, look=-10, mouth='smile', lid=0.2, card_ang=0.45, card_side=-1)
        chip_stack(cv, 340, 842, 32, 4, C('c93a3a'))
    else:  # meeting: leftovers ring the cake like a boardroom
        cake(cv, 512, 700, 230, 130, eaten=False)
        pickle(cv, 512, 600, 190, 225, rot=0.0, look=0, mouth='flat', brow=1, card_ang=0.15, card_side=1)
        pickle(cv, 300, 660, 165, 195, rot=-0.2, look=8, mouth='smile', lid=0.3, card_ang=-0.3, card_side=1)
        pickle(cv, 730, 660, 165, 195, rot=0.2, look=-8, mouth='flat', card_ang=0.35, card_side=-1)

    # ---- bulb + LED clock + door bins hint ----
    cv.glow(512, 128, 120, C('dff3ff'), peak=120)
    cv.glow(512, 128, 52, C('ffffff'), peak=160)
    cv.ellipse(512, 128, 40, 26, C('ffffff'))
    cv.ellipse(512, 128, 27, 17, C('eaf7ff'))
    cv.rect(498, 96, 28, 16, C('6b7f92'))
    led_clock(cv, 776, 150, '3:00', cell=12)
    # crisper drawer front at the very bottom
    cv.rrect(170, 920, 684, 52, 12, C('2c4b66'))
    cv.rrect(190, 934, 644, 20, 9, C('3d6284'))

    # falling snow sparkle from the freezer vent
    for sx, sy, sr in ((420, 300, 4), (470, 360, 3), (520, 330, 4), (575, 390, 3),
                       (610, 300, 3), (450, 430, 3), (655, 440, 4)):
        cv.ellipse(sx, sy, sr, sr, C('eaf7ff'), 200)

def main():
    out_dir = os.environ.get('MAKEFUN_OUTPUT_DIR') or ('/output' if os.access('/output', os.W_OK) else 'output')
    os.makedirs(out_dir, exist_ok=True)
    mode = os.environ.get('FRIDGE_MODE', 'poker')
    cv = Canvas()
    draw_scene(cv, mode)
    data = cv.downscale_png()
    path = os.path.join(out_dir, 'entry.png')
    with open(path, 'wb') as f:
        f.write(data)
    print('wrote', path, len(data), 'bytes mode=', mode)

if __name__ == '__main__':
    main()
