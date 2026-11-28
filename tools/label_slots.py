"""Label slots drawn in code, one console at a time (2026-11-20).

    python tools/label_slots.py [SHAPE ...]

Owner: "the slot drawn in code looks much nicer", "we may need to go one console at a time
with my review for each design". Firefly can't draw a label area of an exact shape, so for each
shape in SPECS this:
  1. narrows the cart to `aspect` (width / height) by cutting a strip out of the middle where
     the two sides match best: nothing is squashed;
  2. paints the AI's own window / label area out with the plastic either side of it (row by row,
     so the shading stays);
  3. draws a recessed slot of the exact Skraper label shape (`label`: scan width, height);
  4. writes assets/carts/<shape>.png and the label rect into carts.json.

Source pictures: ../art-ai/v4/slot-src/<shape>.png (the v4 carts before this step). Always
run from there, never from assets/carts. Previous carts: ../retired-art-2026-11-20/carts-v4-before-slots.
"""
import json
import sys
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "art-ai" / "v4" / "slot-src"
DEST = ROOT / "assets" / "carts"

# shape: aspect = cart width / height after narrowing; window = the AI's label area to paint
# out (x, y, w, h in source pixels); label = Skraper label scan (w, h); height = label height as
# a share of the window height; stretch = (x0, x1): widen by stretching that plain section
# instead of repeating a strip (for smooth left-right shading) (label_w: label width as a share of the cart width instead); spots = [(x, y, w, h), ...] in source pixels: small AI marks
# painted out first (each row blended from the plastic left and right of the spot);
# patch = fill the window from all four edges (paint_patch) instead of left / right only;
# chamfer = bottom-left corner of the slot cut off (share of the label width);
# draw = (w, h, top colour, bottom colour): no Firefly picture, the case is drawn in code
#   (with clean_outline for its bevelled edge); slot_only = nothing to paint out;
# rotate = degrees to turn the source first (window is in turned pixels);
# crop_top = rows cut off the top (after spots; window is in cropped pixels);
# mirror_spots = rects replaced by the mirror image of the other side; cuts = [(x, px), ...] instead of aspect: strips of px removed
# near each x (where the sides match best), right to left; side = x of the plain plastic sampled left / right of the window;
# top_cut = (y, rows): remove `rows` plain rows starting at y (above the window), no squashing;
# flat_bottom = (y, radius): rows below y become copies of row y, bottom corners rounded;
# mirror_corner = (w, h): the top-right w x h becomes a mirror of the top-left corner;
# clean_outline = (radius, notch_y): outline redrawn as a rounded rectangle (anti-aliased) at the
#   cart's typical edges; rows from notch_y down keep their own bottom (notches) inside it;
# waist = (y0, y1, fill_y): cut the stepped rows y0..y1, refill the height with plain row fill_y
SPECS = {
    "md": {"aspect": 1.12, "window": (38, 112, 402, 194), "label": (720, 600),
           "height": 0.80, "side": 22,
           "top_cut": (78, 26)},   # owner: "too much plastic on the top"
    # GBC: Firefly's bottom notches looked melted (owner); replaced by a clean flat bottom
    "gbc": {"aspect": 0.87, "window": (36, 48, 444, 352), "label": (681, 600),
            "height": 0.86, "side": 22, "flat_bottom": (452, 18),
            "waist": (170, 238, 320)},   # owner disliked the step halfway down each side
    "gb": {"aspect": 0.88, "window": (82, 150, 450, 260), "label": (681, 600),
           "height": 0.92, "side": 40,
           "mirror_corner": (170, 150),   # owner disliked Firefly's clipped top-right corner
           "clean_outline": (22, 455)},   # owner: "clean the outer edges"
    # GBA: Firefly's cart is far too wide (2.77); two cuts, one each side of the top notch
    "gba": {"cuts": [(170, 125), (500, 125)], "window": (88, 24, 476, 120), "label": (800, 413),
            "height": 0.88, "side": 60},
    # NES: Firefly's cart is too narrow (0.72); widened by repeating a middle strip (ridges too)
    "nes": {"aspect": 0.89, "window": (66, 153, 238, 334), "label": (365, 600),
            "height": 0.95, "side": 60},
    # SNES: widened 1.47 -> 1.56; Firefly's random dots / marks on the top part painted out
    "snes": {"aspect": 1.56, "window": (78, 200, 566, 250), "label": (800, 342),
             "height": 0.93, "label_w": 0.62, "side": 50,
             "spots": [(104, 26, 30, 30), (590, 26, 30, 30), (322, 118, 36, 40), (374, 120, 22, 22),
                       ],
             "mirror_spots": [(598, 26, 66, 90)],
             "top_cut": (64, 40)},   # owner: "take a little plastic off the top"
    # N64: Firefly's cart is too narrow (1.15); widened to 1.32 (owner) by stretching the plain middle
    "n64": {"aspect": 1.32, "stretch": (190, 410), "window": (168, 176, 264, 276), "label": (522, 600),
            "height": 1.0, "side": 120},
    # DS: Firefly's odd tab on top painted out and cropped off; narrowed 1.11 -> 0.92
    "nds": {"spots": [(190, 0, 100, 84)], "crop_top": 38, "aspect": 0.92,
            "window": (66, 74, 348, 258), "label": (541, 600), "height": 0.96, "side": 40,
            "chamfer": 0.052},   # owner: show the DS label's cut corner (see label_fit.open_corners)
    # Master System: narrowed 1.52 -> 1.35 with a cut each side of the bottom tab. No Skraper
    # scan in the owner's library yet: label 780 x 600 assumed (check against a real scan)
    "sms": {"cuts": [(230, 44), (560, 43)], "window": (98, 126, 594, 286), "label": (780, 600),
            "height": 0.80, "side": 50, "patch": True},
    # PICO-8: a made-up cart (PICO-8 is a fantasy console); labels are the 128 x 128 screenshot
    "pico8": {"aspect": 483 / 520, "window": (74, 122, 342, 320), "label": (128, 128),
              "height": 0.90, "side": 50, "patch": True},
    # Ports: a plain landscape case drawn in code (Firefly's was drawn at an angle); PortMaster's
    # cover / screenshot pictures are all 4:3 landscape (640 x 480, 400 x 300): a 4:3 slot
    "port": {"draw": (520, 317, (52, 52, 56), (34, 34, 37)), "clean_outline": (26, 317),
             "window": (0, 0, 520, 317), "label": (640, 480), "label_w": 0.58, "slot_only": True,
             "aspect": 520 / 317, "height": 1.0, "details": True},   # owner: "too plain"
}


# Moulded details per cart (deco); each cart its own mix, nothing copied from real carts
DECO = {
    "md":    [("ridges", 0.07, 0.48, 0.12, 0.30, 4, "h"), ("ridges", 0.81, 0.48, 0.12, 0.30, 4, "h")],
    "gbc":   [("groove", 0.075, 0.115, 0.85, 0.655, 14), ("dimples", 0.44, 0.87, 3, 0.06, 0, 0.018)],
    "gb":    [("ridges", 0.36, 0.11, 0.28, 0.12, 4, "h"), ("line", 0.12, 0.83, 0.88, 0.83)],
    "gba":   [("groove", 0.22, 0.10, 0.56, 0.52, 10)],
    "nes":   [("ridges", 0.12, 0.42, 0.10, 0.42, 3, "v"), ("ridges", 0.78, 0.42, 0.10, 0.42, 3, "v")],
    "snes":  [("dimples", 0.105, 0.56, 2, 0, 0.16, 0.022), ("dimples", 0.895, 0.56, 2, 0, 0.16, 0.022)],
    "n64":   [("ridges", 0.16, 0.44, 0.12, 0.38, 6, "h"), ("ridges", 0.72, 0.44, 0.12, 0.38, 6, "h")],
    "nds":   [("arrow", 0.5, 0.915, 0.035)],
    "sms":   [("groove", 0.26, 0.27, 0.48, 0.50, 14),
              ("ridges", 0.10, 0.36, 0.11, 0.30, 4, "h"), ("ridges", 0.79, 0.36, 0.11, 0.30, 4, "h")],
    "pico8": [("dimples", 0.38, 0.885, 5, 0.06, 0, 0.014)],
}
for _k, _v in DECO.items():
    SPECS[_k]["deco"] = _v


def cut_at(img: pygame.Surface, near: int, cut: int, reach: int = 60):
    w, h = img.get_size()

    def diff(x):
        return sum(abs(a - b) for y in range(0, h, 2)
                   for a, b in zip(img.get_at((x, y)), img.get_at((x + cut, y))))
    x0 = min(range(max(1, near - cut // 2 - reach), min(w - cut - 1, near - cut // 2 + reach), 2), key=diff)
    out = pygame.Surface((w - cut, h), pygame.SRCALPHA)
    out.blit(img, (0, 0), (0, 0, x0, h))
    out.blit(img, (x0, 0), (x0 + cut, 0, w - x0 - cut, h))
    return out


def narrow(img: pygame.Surface, aspect: float) -> pygame.Surface:
    w, h = img.get_size()
    cut = w - round(h * aspect)
    if cut == 0:
        return img, 0, 0
    if cut < 0:   # too narrow: repeat a middle strip of -cut px where it repeats best
        add = -cut

        def same(x):
            return sum(abs(a - b) for y in range(0, h, 2)
                       for a, b in zip(img.get_at((x, y)), img.get_at((x + add, y))))
        mid = (w - add) // 2
        x0 = min(range(max(1, mid - 40), min(w - add - 1, mid + 40)), key=same)
        out = pygame.Surface((w + add, h), pygame.SRCALPHA)
        out.blit(img, (0, 0), (0, 0, x0 + add, h))
        out.blit(img, (x0 + add, 0), (x0, 0, w - x0, h))
        return out, cut, x0

    def diff(x):
        return sum(abs(a - b) for y in range(0, h, 2)
                   for a, b in zip(img.get_at((x, y)), img.get_at((x + cut, y))))
    mid = (w - cut) // 2
    x0 = min(range(mid - 60, mid + 60, 2), key=diff)
    out = pygame.Surface((w - cut, h), pygame.SRCALPHA)
    out.blit(img, (0, 0), (0, 0, x0, h))
    out.blit(img, (x0, 0), (x0 + cut, 0, w - x0 - cut, h))
    return out, cut, x0


def cut_rows(img: pygame.Surface, y: int, rows: int) -> pygame.Surface:
    w, h = img.get_size()
    out = pygame.Surface((w, h - rows), pygame.SRCALPHA)
    out.blit(img, (0, 0), (0, 0, w, y))
    out.blit(img, (0, y), (0, y + rows, w, h - y - rows))
    return out


def mirror_corner(img: pygame.Surface, cw: int, ch: int, blend: int = 14) -> None:
    w = img.get_width()
    left = img.subsurface((0, 0, cw, ch)).copy()
    flip = pygame.transform.flip(left, True, False)
    old = img.subsurface((w - cw, 0, cw, ch)).copy()
    img.fill((0, 0, 0, 0), (w - cw, 0, cw, ch))
    img.blit(flip, (w - cw, 0))
    # blend the inner edge (left side of the new piece) and the bottom edge into what was there
    for y in range(ch):
        for i in range(blend):
            x = w - cw + i
            t = (i + 1) / (blend + 1)
            a, b = old.get_at((i, y)), flip.get_at((i, 0 if False else y))
            if old.get_at((i, y)).a > 250 and b.a > 250:
                img.set_at((x, y), tuple(int(a[j] * (1 - t) + b[j] * t) for j in range(3)) + (255,))
    for i in range(blend):
        y = ch - blend + i
        t = (i + 1) / (blend + 1)
        for x in range(w - cw, w):
            a, b = img.get_at((x, y)), img.get_at((x, ch + 1))
            img.set_at((x, y), tuple(int(a[j] * (1 - t) + b[j] * t) for j in range(4)))
    # the mirrored left rim is lit; give the new right rim the colours of the right rim below it
    ref = ch + 10
    rb = max(x for x in range(w) if img.get_at((x, ref)).a > 128)
    rim = 18
    for y in range(ch + 1):
        solid = [x for x in range(w - cw, w) if img.get_at((x, y)).a > 128]
        if not solid:
            continue
        e = solid[-1]
        for k in range(rim + 6):
            x = e - k
            if x < w - cw:
                break
            c, r = img.get_at((x, y)), img.get_at((rb - k, ref))
            t = 1.0 if k < rim else 1 - (k - rim + 1) / 7
            img.set_at((x, y), tuple(int(c[j] * (1 - t) + r[j] * t) for j in range(3)) + (c.a,))


def clean_outline(img: pygame.Surface, radius: int, notch_y: int, bevel: int = 9) -> None:
    """Redraw the outline as a rounded rectangle at the cart's typical edges, with a bevel
    drawn in code (light from the top left). The plastic colour comes from just inside the
    bevel, so Firefly's wobbly rim is replaced. Rows from notch_y down keep the notch gaps."""
    import math
    w, h = img.get_size()
    edges = []
    for y in range(radius * 2, notch_y - radius, 3):
        xs = [x for x in range(w) if img.get_at((x, y)).a > 128]
        edges.append((xs[0], xs[-1]))
    L = sorted(e[0] for e in edges)[len(edges) // 2] - 0.5
    R = sorted(e[1] for e in edges)[len(edges) // 2] + 0.5
    T = min(y for y in range(h) if img.get_at((w // 2, y)).a > 128) - 0.5
    B = max(y for y in range(h) for x in (int(L) + radius + 4, int(R) - radius - 4)
            if img.get_at((x, y)).a > 128) + 0.5
    src = img.copy()
    lx, ly = -0.6, -0.8                        # light from the top left
    inset = bevel + 4
    for y in range(h):
        for x in range(w):
            px, py = x + 0.5, y + 0.5
            # distance inside the rounded rect and the outward normal
            cx = min(max(px, L + radius), R - radius)
            cy = min(max(py, T + radius), B - radius)
            dx, dy = px - cx, py - cy
            if dx or dy:
                dist = radius - math.hypot(dx, dy)
                n = math.hypot(dx, dy)
                nx, ny = dx / n, dy / n
            else:
                opts = [(px - L, -1, 0), (R - px, 1, 0), (py - T, 0, -1), (B - py, 0, 1)]
                dist, nx, ny = min(opts)
            if dist <= -0.5:
                img.set_at((x, y), (0, 0, 0, 0))
                continue
            alpha = max(0.0, min(1.0, dist + 0.5))
            if dist < inset:   # take the plastic from just inside the bevel
                sx = int(min(w - 1, max(0, x - nx * (inset - dist))))
                sy = int(min(h - 1, max(0, y - ny * (inset - dist))))
                c = src.get_at((sx, sy))
            else:
                c = src.get_at((x, y))
            if dist < bevel:
                t = 1 - dist / bevel
                facing = -(nx * lx + ny * ly)          # +1 = faces the light
                k = 1 + 0.16 * facing * t - 0.10 * t * t
                c = (min(255, int(c[0] * k)), min(255, int(c[1] * k)), min(255, int(c[2] * k)), 255)
            a = alpha
            if y >= notch_y:   # the notch gaps stay open
                a = min(a, src.get_at((x, y)).a / 255) if L + radius < px < R - radius else a
            img.set_at((x, y), (c[0], c[1], c[2], int(255 * a)))


def remove_waist(img: pygame.Surface, y0: int, y1: int, fill_y: int, blend: int = 16) -> pygame.Surface:
    """Firefly gave the GBC a step halfway down each side. Rows y0..y1 (the step) are cut out,
    the part above is widened to the lower part's outline (a few px, not visible), the join
    is blended over `blend` rows, and the lost height is put back as copies of plain row
    `fill_y` (inside the label window, which gets painted out anyway)."""
    w, h = img.get_size()
    solid = lambda y: [x for x in range(w) if img.get_at((x, y)).a > 128]
    tl, tr = solid(y0 - 2)[0], solid(y0 - 2)[-1]
    bl, br = solid(y1 + 2)[0], solid(y1 + 2)[-1]
    top = img.subsurface((0, 0, w, y0)).copy()
    core = top.subsurface((tl, 0, tr - tl + 1, y0)).copy()
    top = pygame.Surface((w, y0), pygame.SRCALPHA)
    top.blit(pygame.transform.smoothscale(core, (br - bl + 1, y0)), (bl, 0))
    rows = y1 - y0
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(top, (0, 0))
    out.blit(img, (0, y0), (0, y1, w, h - y1))           # lower part moves up
    # blend the join: the last top rows fade into the first lower rows
    for i in range(blend):
        y = y0 - blend + i
        t = (i + 1) / (blend + 1)
        for x in range(w):
            a, c = out.get_at((x, y)), img.get_at((x, y1 + i - blend // 2 if y1 + i - blend // 2 < h else h - 1))
            out.set_at((x, y), tuple(int(a[j] * (1 - t) + c[j] * t) for j in range(4)))
    # put the height back: copies of a plain row, inserted at fill_y (in the moved picture)
    fy = fill_y - rows
    final = pygame.Surface((w, h), pygame.SRCALPHA)
    final.blit(out, (0, 0), (0, 0, w, fy))
    row = out.subsurface((0, fy, w, 1))
    for i in range(rows):
        final.blit(row, (0, fy + i))
    final.blit(out, (0, fy + rows), (0, fy, w, h - fy - rows))
    return final


def flat_bottom(img: pygame.Surface, y: int, radius: int) -> None:
    w, h = img.get_size()
    row = img.subsurface((0, y, w, 1)).copy()
    # smooth the row across (Firefly's notch shading shows as streaks), keep its edges
    src = [row.get_at((x, 0)) for x in range(w)]
    solid = [x for x in range(w) if src[x].a > 250]
    for x in range(solid[0] + 12, solid[-1] - 11):
        near = src[x - 12:x + 13]
        row.set_at((x, 0), tuple(sum(c[i] for c in near) // len(near) for i in range(3)) + (src[x].a,))
    for yy in range(y + 1, h):
        img.blit(row, (0, yy))
    # clear the corners outside a quarter circle (anti-aliased by coverage)
    left = next(x for x in range(w) if img.get_at((x, y)).a > 128)
    right = max(x for x in range(w) if img.get_at((x, y)).a > 128)
    for yy in range(h - radius, h):
        for x in list(range(left, left + radius)) + list(range(right - radius + 1, right + 1)):
            cx = left + radius - 0.5 if x < left + radius else right - radius + 0.5
            cy = h - radius - 0.5
            d = ((x - cx) ** 2 + (yy - cy) ** 2) ** 0.5
            cov = max(0.0, min(1.0, radius - d + 0.5))
            c = img.get_at((x, yy))
            img.set_at((x, yy), (c.r, c.g, c.b, int(c.a * cov)))
    # a slightly darker bottom edge
    for x in range(w):
        for yy, k in ((h - 1, 0.75), (h - 2, 0.88)):
            c = img.get_at((x, yy))
            if c.a:
                img.set_at((x, yy), (int(c.r * k), int(c.g * k), int(c.b * k), c.a))


def case_details(img: pygame.Surface, label: pygame.Rect) -> None:
    """Small moulded details for the code-drawn Ports case (owner: "slightly more unique,
    nothing crazy"): a fine groove around the face, grip ridges on both short ends, and a
    shallow notch in the middle of the bottom edge."""
    w, h = img.get_size()
    body = img.get_at((w // 2, h // 2))
    dark, light = shade(body, 0.62), shade(body, 1.35)
    # groove: a dark line with a light line just under / right of it (light from the top left)
    g = pygame.Rect(14, 14, w - 28, h - 28)
    pygame.draw.rect(img, light, g.move(1, 1), 1, border_radius=16)
    pygame.draw.rect(img, dark, g, 1, border_radius=16)
    # grip ridges between the groove and the slot, on both ends
    gap = (label.left - 14 - g.left)
    for side in (0, 1):
        x0 = g.left + 10 if side == 0 else label.right + 14
        span = gap - 20
        n = 5
        for i in range(n):
            x = x0 + round(i * span / (n - 1)) if n > 1 else x0
            top, bot = label.top + 18, label.bottom - 18
            pygame.draw.line(img, dark, (x, top), (x, bot), 2)
            pygame.draw.line(img, light, (x + 2, top), (x + 2, bot), 1)
    # notch in the bottom edge
    nw, nh = 60, 9
    notch = pygame.Rect(w // 2 - nw // 2, h - nh, nw, nh + 2)
    img.fill((0, 0, 0, 0), notch)
    pygame.draw.line(img, dark, (notch.left, notch.top), (notch.right - 1, notch.top), 2)
    pygame.draw.line(img, shade(body, 0.8), (notch.left, notch.top), (notch.left, h), 1)
    pygame.draw.line(img, light, (notch.right - 1, notch.top + 1), (notch.right - 1, h), 1)


def _shades(img, x, y):
    body = img.get_at((int(x), int(y)))
    light = tuple(min(255, int(v * 1.22 + 26)) for v in body[:3])   # shows on dark plastic too
    return shade(body, 0.6), light


def deco(img: pygame.Surface, ops) -> None:
    """Small moulded details, each cart its own mix (owner, 2026-11-20: "I love these grooves,
    do a similar thing on other carts, not exactly the same"). Positions are fractions of the
    finished cart; light comes from the top left (dark edge, light edge just below / right).
      ("ridges", x, y, w, h, n, "h"|"v")  raised grip lines
      ("groove", x, y, w, h, radius)       a fine line moulded round an area
      ("line", x0, y0, x1, y1)             one groove line
      ("dimples", x, y, n, dx, dy, r)      n small round hollows from (x, y) in steps (dx, dy)
      ("arrow", x, y, size)                a moulded arrow pointing up
    """
    W, H = img.get_size()
    dw, lw = max(2, round(H / 170)), max(1, round(H / 260))   # line widths: survive shrinking
    for op in ops:
        kind = op[0]
        if kind == "ridges":
            _, fx, fy, fw, fh, n, way = op
            r = pygame.Rect(round(fx * W), round(fy * H), round(fw * W), round(fh * H))
            dark, light = _shades(img, r.centerx, r.centery)
            for i in range(n):
                t = i / (n - 1) if n > 1 else 0.5
                if way == "v":
                    x = round(r.left + t * r.w)
                    pygame.draw.line(img, dark, (x, r.top), (x, r.bottom), dw)
                    pygame.draw.line(img, light, (x + dw, r.top), (x + dw, r.bottom), lw)
                else:
                    y = round(r.top + t * r.h)
                    pygame.draw.line(img, dark, (r.left, y), (r.right, y), dw)
                    pygame.draw.line(img, light, (r.left, y + dw), (r.right, y + dw), lw)
        elif kind == "groove":
            _, fx, fy, fw, fh, rad = op
            r = pygame.Rect(round(fx * W), round(fy * H), round(fw * W), round(fh * H))
            dark, light = _shades(img, r.left + 3, r.centery)
            pygame.draw.rect(img, light, r.move(lw, lw), lw, border_radius=rad)
            pygame.draw.rect(img, dark, r, dw - 1 or 1, border_radius=rad)
        elif kind == "line":
            _, x0, y0, x1, y1 = op
            a, b = (round(x0 * W), round(y0 * H)), (round(x1 * W), round(y1 * H))
            dark, light = _shades(img, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            pygame.draw.line(img, light, (a[0] + lw, a[1] + lw), (b[0] + lw, b[1] + lw), lw)
            pygame.draw.line(img, dark, a, b, dw - 1 or 1)
        elif kind == "dimples":
            _, fx, fy, n, dx, dy, fr = op
            rr = max(3, round(fr * W))
            for i in range(n):
                cx, cy = round((fx + i * dx) * W), round((fy + i * dy) * H)
                dark, light = _shades(img, cx, cy)
                pygame.draw.circle(img, shade(img.get_at((cx, cy)), 0.88), (cx, cy), rr)
                pygame.draw.arc(img, dark, (cx - rr, cy - rr, 2 * rr, 2 * rr), 0.6, 3.9, 2)
                pygame.draw.arc(img, light, (cx - rr, cy - rr, 2 * rr, 2 * rr), 3.9, 6.9, 1)
        elif kind == "arrow":
            _, fx, fy, fs = op
            cx, cy, sz = round(fx * W), round(fy * H), round(fs * W)
            dark, light = _shades(img, cx, cy)
            pts = [(cx, cy - sz), (cx + sz, cy + sz // 2), (cx - sz, cy + sz // 2)]
            pygame.draw.polygon(img, light, [(x + lw, y + lw) for x, y in pts], lw)
            pygame.draw.polygon(img, dark, pts, dw - 1 or 1)


def shade(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c[:3])


def paint_spot(img: pygame.Surface, r: pygame.Rect) -> None:
    for y in range(r.top, r.bottom):
        a, b = img.get_at((r.left - 2, y)), img.get_at((r.right + 1, y))
        if b.a < 250:   # the spot reaches the cart's edge: carry the left plastic across
            b = a
        for x in range(r.left, r.right):
            t = (x - r.left + 1) / (r.w + 1)
            img.set_at((x, y), tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(4)))


def paint_patch(img: pygame.Surface, win: pygame.Rect) -> None:
    """Fill win from the plastic just outside all four of its edges (a Coons patch), so the
    fill meets the real plastic exactly on every side, whichever way the shading runs."""
    L, R, T, B = win.left - 3, win.right + 2, win.top - 3, win.bottom + 2
    top = [img.get_at((x, T)) for x in range(L, R + 1)]
    bot = [img.get_at((x, B)) for x in range(L, R + 1)]
    lef = [img.get_at((L, y)) for y in range(T, B + 1)]
    rig = [img.get_at((R, y)) for y in range(T, B + 1)]
    c00, c10, c01, c11 = top[0], top[-1], bot[0], bot[-1]
    for y in range(win.top, win.bottom):
        v = (y - T) / (B - T)
        for x in range(win.left, win.right):
            u = (x - L) / (R - L)
            out = []
            for i in range(3):
                h = lef[y - T][i] * (1 - u) + rig[y - T][i] * u
                vv = top[x - L][i] * (1 - v) + bot[x - L][i] * v
                b = (c00[i] * (1 - u) * (1 - v) + c10[i] * u * (1 - v)
                     + c01[i] * (1 - u) * v + c11[i] * u * v)
                out.append(max(0, min(255, int(h + vv - b))))
            img.set_at((x, y), tuple(out) + (255,))


def paint_out(img: pygame.Surface, win: pygame.Rect, side: int, feather: int = 0) -> None:
    """feather: the outer px of the painted area fade into the plastic that was there."""
    w = img.get_width()
    src = img.copy() if feather else None
    for y in range(win.top, win.bottom):
        left, right = img.get_at((side, y)), img.get_at((w - 1 - side, y))
        for x in range(win.left, win.right):
            t = (x - win.left) / max(1, win.w - 1)
            c = tuple(int(left[i] * (1 - t) + right[i] * t) for i in range(3))
            if feather:
                d = min(x - win.left, win.right - 1 - x, y - win.top, win.bottom - 1 - y)
                if d < feather:
                    k = (d + 1) / (feather + 1)
                    o = src.get_at((x, y))
                    c = tuple(int(o[i] * (1 - k) + c[i] * k) for i in range(3))
            img.set_at((x, y), c + (255,))


def draw_slot(img: pygame.Surface, label: pygame.Rect, chamfer: float = 0.0) -> None:
    """A recess one lip wider than the label: darker floor, inner shadow top / left,
    light catch on the bottom / right edge."""
    before = img.copy() if chamfer else None
    pts = [img.get_at((x, y)) for x in range(label.left, label.right, 5)
           for y in range(label.top, label.bottom, 5)]
    body = tuple(sorted(p[i] for p in pts)[len(pts) // 2] for i in range(3))
    lip = max(3, label.w // 40)
    slot = label.inflate(lip * 2, lip * 2)
    rad = lip * 2
    pygame.draw.rect(img, shade(body, 0.80), slot, border_radius=rad)
    for i in range(lip):
        s = pygame.Surface(slot.size, pygame.SRCALPHA)
        pygame.draw.rect(s, (0, 0, 0, int(70 * (1 - i / lip))), (i, i, slot.w - 2 * i, slot.h - 2 * i),
                         1, border_radius=max(0, rad - i))
        img.blit(s, slot.topleft)
    pygame.draw.line(img, shade(body, 1.18), (slot.left + rad, slot.bottom), (slot.right - rad, slot.bottom))
    pygame.draw.line(img, shade(body, 1.12), (slot.right, slot.top + rad), (slot.right, slot.bottom - rad))
    if chamfer:   # bottom-left corner cut like the real label's (DS): plastic comes back there
        leg = round(label.w * chamfer) + lip
        for y in range(slot.bottom - leg - 1, slot.bottom + 2):
            for x in range(slot.left - 1, slot.left + leg + 2):
                if (x - slot.left) + (slot.bottom - y) < leg:
                    img.set_at((x, y), before.get_at((x, y)))
        a, b = (slot.left, slot.bottom - leg), (slot.left + leg, slot.bottom)
        pygame.draw.aaline(img, shade(body, 1.12), a, b)   # one light edge, like the slot's bottom


def make(shape: str, spec: dict):
    if spec.get("draw"):   # drawn entirely in code: a plain case, light at the top
        dw, dh, top, bot = spec["draw"]
        img = pygame.Surface((dw, dh), pygame.SRCALPHA)
        for y in range(dh):
            t = y / (dh - 1)
            img.fill(tuple(int(top[i] * (1 - t) + bot[i] * t) for i in range(3)) + (255,), (0, y, dw, 1))
    else:
        img = pygame.image.load(str(SRC / f"{shape}.png")).convert_alpha()
    for spot in spec.get("spots", ()):
        paint_spot(img, pygame.Rect(spot))
    if spec.get("rotate"):
        img = pygame.transform.rotate(img, spec["rotate"])
    if spec.get("crop_top"):
        img = img.subsurface((0, spec["crop_top"], img.get_width(),
                              img.get_height() - spec["crop_top"])).copy()
    for spot in spec.get("mirror_spots", ()):   # replaced by the mirror image of the other side
        r = pygame.Rect(spot)
        src_r = pygame.Rect(img.get_width() - r.right, r.y, r.w, r.h)
        piece = pygame.transform.flip(img.subsurface(src_r).copy(), True, False)
        img.fill((0, 0, 0, 0), r)
        img.blit(piece, r)
    if spec.get("waist"):
        img = remove_waist(img, *spec["waist"])
    if "cuts" in spec:
        cut = 0
        for near, px in sorted(spec["cuts"], reverse=True):
            img = cut_at(img, near, px)
            cut += px
    elif "stretch" in spec:   # widen by stretching a plain middle section (smooth shading)
        a, b = spec["stretch"]
        w, h = img.get_size()
        new_w = round(h * spec["aspect"])
        mid = pygame.transform.smoothscale(img.subsurface((a, 0, b - a, h)), (b - a + new_w - w, h))
        out = pygame.Surface((new_w, h), pygame.SRCALPHA)
        out.blit(img, (0, 0), (0, 0, a, h))
        out.blit(mid, (a, 0))
        out.blit(img, (a + mid.get_width(), 0), (b, 0, w - b, h))
        cut = w - new_w
        img = out
    else:
        img, cut, _ = narrow(img, spec["aspect"])
    if spec.get("mirror_corner"):
        mirror_corner(img, *spec["mirror_corner"])
    if spec.get("clean_outline"):
        clean_outline(img, *spec["clean_outline"])
    x, y, w, h = spec["window"]
    if spec.get("flat_bottom"):
        flat_bottom(img, *spec["flat_bottom"])
    if spec.get("top_cut"):
        cy, rows = spec["top_cut"]
        img = cut_rows(img, cy, rows)
        y -= rows
    win = pygame.Rect(x, y, w - cut, h)
    if spec.get("slot_only"):
        pass   # nothing to paint out
    elif spec.get("patch"):
        paint_patch(img, win)
    else:
        paint_out(img, win, spec["side"], spec.get("feather", 0))
    lw, lh = spec["label"]
    height = round(win.h * spec["height"])
    if spec.get("label_w"):   # sized by the cart's width instead (wide labels)
        height = round(img.get_width() * spec["label_w"] * lh / lw)
    label = pygame.Rect(0, 0, round(height * lw / lh), height)
    label.center = win.center
    draw_slot(img, label, spec.get("chamfer", 0.0))
    if spec.get("details"):
        case_details(img, label)
    if spec.get("deco"):
        deco(img, spec["deco"])
    W, H = img.get_size()
    rect = [round(label.x / W, 4), round(label.y / H, 4), round(label.w / W, 4), round(label.h / H, 4)]
    return img, rect


def main() -> int:
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    shapes = sys.argv[1:] or list(SPECS)
    meta_path = DEST / "carts.json"
    meta = json.loads(meta_path.read_text())
    for shape in shapes:
        img, rect = make(shape, SPECS[shape])
        pygame.image.save(img, str(DEST / f"{shape}.png"))
        entry = meta.setdefault(shape, {})
        entry["label"] = rect
        entry["mode"] = "rect"
        entry["slot"] = "drawn in code (tools/label_slots.py), exact Skraper label shape"
        print(f"{shape:6} {img.get_size()} label {rect}")
    meta_path.write_text(json.dumps(meta, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
