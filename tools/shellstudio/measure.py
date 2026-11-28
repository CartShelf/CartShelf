"""Measure a reference photo of a cart as NUMBERS, so a session can draft a spec without looking at it.

Input: a photo of one cart, front on, on a transparent or plain background. Output (text): outline
size, each corner (round / cut / step and its size), side steps, grip-line rows, edges down the
centre, the label / recess area, dominant colours, and a draft spec (mm) to start from.

Measurements are in the photo's own pixels and in mm. mm need the real width (--width-mm); without
it the photo is scaled as if the cart were 456 px wide at 8 px/mm (today's GB size). Everything is a
heuristic: check the draft with `compare` against the photo, then adjust.

Pure pygame (no numpy); photos over MAX_SIDE px are measured on a smaller copy and reported at full size.
"""
from __future__ import annotations

import os
from collections import Counter

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

MAX_SIDE = 640
ALPHA_MIN = 128          # opaque enough to be the cart
BG_DIST = 40             # opaque photos: colour distance from the corner colour that counts as cart
EDGE = 18                # luminance jump that counts as an edge
GRIP_DARK = 14           # a grip-line pixel is this much darker than the plastic


class Photo:
    """The cart's pixels: RGBA bytes, a cart mask, trimmed to the cart's bounding box."""

    def __init__(self, surf: pygame.Surface):
        full = surf.get_size()
        k = min(1.0, MAX_SIDE / max(full))
        if k < 1:
            surf = pygame.transform.smoothscale(surf, (max(1, round(full[0] * k)), max(1, round(full[1] * k))))
        surf = surf.convert_alpha() if pygame.display.get_surface() else surf.copy()
        rgba = surf if surf.get_flags() & pygame.SRCALPHA else _with_alpha(surf)
        mask = _cart_mask(rgba)
        parts = mask.connected_components(64)
        if not parts:
            raise ValueError("no cart found in the picture")
        mask = max(parts, key=lambda m: m.count())
        box = mask.get_bounding_rects()[0]
        self.scale = 1 / k                                       # measured px -> photo px
        self.box = box
        self.w, self.h = box.size
        self.img = rgba.subsurface(box).copy()
        self.mask = pygame.mask.Mask(box.size)
        self.mask.draw(mask, (-box.x, -box.y))
        self.buf = pygame.image.tobytes(self.img, "RGBA")
        self.left, self.right = [], []
        for y in range(self.h):
            xs = [x for x in range(self.w) if self.mask.get_at((x, y))]
            self.left.append(xs[0] if xs else None)
            self.right.append(xs[-1] if xs else None)
        self.top, self.bottom = [], []
        for x in range(self.w):
            ys = [y for y in range(self.h) if self.mask.get_at((x, y))]
            self.top.append(ys[0] if ys else None)
            self.bottom.append(ys[-1] if ys else None)

    def rgb(self, x, y):
        i = (y * self.w + x) * 4
        return self.buf[i], self.buf[i + 1], self.buf[i + 2]

    def lum(self, x, y):
        r, g, b = self.rgb(x, y)
        return 0.299 * r + 0.587 * g + 0.114 * b

    def inside(self, x, y):
        return 0 <= x < self.w and 0 <= y < self.h and self.mask.get_at((x, y))


def _with_alpha(surf):
    out = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    out.blit(surf, (0, 0))
    return out


def _cart_mask(surf):
    w, h = surf.get_size()
    corners = [surf.get_at(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    if all(c[3] < ALPHA_MIN for c in corners):                   # transparent background
        return pygame.mask.from_surface(surf, ALPHA_MIN)
    bg = tuple(sorted(c[i] for c in corners)[1] for i in range(3))
    m = pygame.mask.from_threshold(surf, (*bg, 255), (BG_DIST, BG_DIST, BG_DIST, 255))
    m.invert()
    return m


def _median(values):
    v = sorted(x for x in values if x is not None)
    return v[len(v) // 2] if v else 0


def _runs(flags, min_len=1):
    """(start, end) of each run of True, end exclusive."""
    out, start = [], None
    for i, f in enumerate(list(flags) + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            if i - start >= min_len:
                out.append((start, i))
            start = None
    return out


# -- the measurements ------------------------------------------------------------------------

def corner(ph: Photo, which: str) -> dict:
    """Shape of one corner from how far the outline is pulled in along the top/bottom and the side."""
    right, bottom = which[1] == "r", which[0] == "b"
    edge_v = ph.bottom if bottom else ph.top                     # per column
    edge_h = ph.right if right else ph.left                      # per row
    base_v = _median(edge_v[ph.w // 4: 3 * ph.w // 4])
    base_h = _median(edge_h[ph.h // 4: 3 * ph.h // 4])
    xs = range(ph.w - 1, -1, -1) if right else range(ph.w)
    ys = range(ph.h - 1, -1, -1) if bottom else range(ph.h)
    along = [abs((edge_v[x] if edge_v[x] is not None else (ph.h if not bottom else -1)) - base_v) for x in xs][: ph.w // 2]
    down = [abs((edge_h[y] if edge_h[y] is not None else (ph.w if not right else -1)) - base_h) for y in ys][: ph.h // 2]
    n = next((i for i, d in enumerate(along) if d <= 1), len(along))
    m = next((i for i, d in enumerate(down) if d <= 1), len(down))
    if n <= 1 and m <= 1:
        return {"type": "square"}
    head = along[: max(1, int(n * 0.85))]
    med = _median(head)
    flat = sum(1 for d in head if abs(d - med) <= max(2, med * 0.2)) / len(head)
    if n >= 4 and med >= 3 and flat >= 0.8:                      # pulled in by about the same all along: a step
        return {"type": "step", "w": n, "h": med, "pull_in": [n, m]}
    # a 45 degree cut pulls in linearly: halfway along it's pulled in about half as far
    mid = along[n // 2] if n else 0
    first = along[0] if along else 0
    if n >= 4 and first and abs(mid - first / 2) <= max(2, first * 0.12):
        return {"type": "cut", "size": round((n + m) / 2), "pull_in": [n, m]}
    return {"type": "round", "r": round((n + m) / 2), "pull_in": [n, m]}


def side_steps(ph: Photo) -> list:
    """Rows where both sides step in (or out) and stay there."""
    out = []
    lo, hi = int(ph.h * 0.12), int(ph.h * 0.92)
    width = [(ph.right[y] - ph.left[y]) if ph.left[y] is not None else 0 for y in range(ph.h)]
    need = max(4, ph.w * 0.012)                                  # ignore grip-line wobble at the edges
    win = max(10, ph.h // 40)
    y = lo + win
    while y < hi - win:
        before, after = _median(width[y - win:y]), _median(width[y + 1:y + 1 + win])
        if abs(after - before) >= need:
            out.append({"y": y, "inset": round((before - after) / 2, 1)})
            y += win
        y += 1
    return out


def colours(ph: Photo, n=6) -> list:
    """Most common colours inside the cart (5-bit bins), as (#hex of the bin's mean, share)."""
    bins, sums = Counter(), {}
    step = max(1, (ph.w * ph.h) // 60000)
    total = 0
    for y in range(0, ph.h, 1):
        for x in range(y % step, ph.w, step):
            if not ph.mask.get_at((x, y)):
                continue
            r, g, b = ph.rgb(x, y)
            key = (r >> 3, g >> 3, b >> 3)
            bins[key] += 1
            s = sums.setdefault(key, [0, 0, 0])
            s[0] += r
            s[1] += g
            s[2] += b
            total += 1
    out = []
    for key, c in bins.most_common(n):
        s = sums[key]
        out.append(("#%02x%02x%02x" % tuple(round(v / c) for v in s), round(c / total, 3)))
    return out


def plastic(ph: Photo) -> tuple:
    """The plastic colour: the commonest colour along the sides (labels and recesses aren't there)."""
    bins, sums = Counter(), {}
    for y in range(int(ph.h * 0.2), int(ph.h * 0.9)):
        if ph.left[y] is None:
            continue
        for x in list(range(ph.left[y] + 3, ph.left[y] + 3 + max(3, ph.w // 30))) + \
                list(range(ph.right[y] - 3 - max(3, ph.w // 30), ph.right[y] - 3)):
            if ph.inside(x, y):
                r, g, b = ph.rgb(x, y)
                key = (r >> 3, g >> 3, b >> 3)
                bins[key] += 1
                s = sums.setdefault(key, [0, 0, 0])
                s[0], s[1], s[2] = s[0] + r, s[1] + g, s[2] + b
    if not bins:
        return (128, 128, 128)
    key, c = bins.most_common(1)[0]
    return tuple(round(v / c) for v in sums[key])


def edges_down(ph: Photo, x: int) -> list:
    """Edges down column x: (y, "darker" | "lighter" going down)."""
    x = max(2, min(ph.w - 3, x))
    lum = []
    for y in range(ph.h):
        vals = [ph.lum(xx, y) for xx in range(x - 2, x + 3) if ph.inside(xx, y)]
        lum.append(sum(vals) / len(vals) if vals else None)
    flags, signs = [], []
    for y in range(ph.h):
        a = lum[y - 1] if y > 0 else None
        b = lum[y + 1] if y + 1 < ph.h else None
        d = (b - a) if a is not None and b is not None else 0
        flags.append(abs(d) >= EDGE)
        signs.append(d)
    out = []
    for s, e in _runs(flags):
        mid = max(range(s, e), key=lambda i: abs(signs[i]))
        out.append((mid, "darker" if signs[mid] < 0 else "lighter"))
    return out


def edges_across(ph: Photo, y: int) -> list:
    """Edges across row y: (x, "darker" | "lighter" going right)."""
    y = max(2, min(ph.h - 3, y))
    lum = []
    for x in range(ph.w):
        vals = [ph.lum(x, yy) for yy in range(y - 2, y + 3) if ph.inside(x, yy)]
        lum.append(sum(vals) / len(vals) if vals else None)
    flags, signs = [], []
    for x in range(ph.w):
        a = lum[x - 1] if x > 0 else None
        b = lum[x + 1] if x + 1 < ph.w else None
        d = (b - a) if a is not None and b is not None else 0
        flags.append(abs(d) >= EDGE)
        signs.append(d)
    out = []
    for s, e in _runs(flags):
        mid = max(range(s, e), key=lambda i: abs(signs[i]))
        out.append((mid, "darker" if signs[mid] < 0 else "lighter"))
    return out


def grip_lines(ph: Photo, base_lum: float, side: str) -> dict | None:
    """Dark horizontal lines in a strip near one side (top 45 % of the cart)."""
    x0, x1 = (int(ph.w * 0.03), int(ph.w * 0.11)) if side == "left" else (int(ph.w * 0.89), int(ph.w * 0.97))
    rows = []
    for y in range(int(ph.h * 0.45)):
        xs = [x for x in range(x0, x1) if ph.inside(x, y)]
        if not xs:
            rows.append(False)
            continue
        dark = sum(1 for x in xs if ph.lum(x, y) < base_lum - GRIP_DARK)
        rows.append(dark / len(xs) > 0.6)
    runs = _runs(rows)
    if len(runs) < 2:
        return None
    ys = [round((s + e - 1) / 2) for s, e in runs]
    # how far each line reaches: along the middle line's row
    y = ys[len(ys) // 2]
    xs = range(ph.w // 2) if side == "left" else range(ph.w - 1, ph.w // 2, -1)
    dark = [ph.inside(x, y) and ph.lum(x, y) < base_lum - GRIP_DARK for x in xs]
    spans = _runs(dark, 3)
    reach = max(spans, key=lambda s: s[1] - s[0]) if spans else (0, 0)   # not the shaded rim
    if side == "left":
        span = [reach[0], reach[1]]
    else:
        span = [ph.w - 1 - (reach[1] - 1), ph.w - 1 - reach[0]]
    gaps = [b - a for a, b in zip(ys, ys[1:])]
    return {"ys": ys, "x_span": span, "spacing": round(sum(gaps) / len(gaps), 1) if gaps else 0,
            "width": round(sum(e - s for s, e in runs) / len(runs), 1)}


def label_area(ph: Photo, base: tuple) -> list | None:
    """The biggest patch inside the cart that isn't plastic-coloured (the label + recess)."""
    m = pygame.mask.Mask((ph.w, ph.h))
    for y in range(ph.h):
        for x in range(ph.w):
            if ph.mask.get_at((x, y)):
                r, g, b = ph.rgb(x, y)
                if abs(r - base[0]) + abs(g - base[1]) + abs(b - base[2]) > 45:
                    m.set_at((x, y))
    m = m.erode(1) if hasattr(m, "erode") else m
    parts = m.connected_components(int(ph.w * ph.h * 0.02))
    if not parts:
        return None
    best = max(parts, key=lambda p: p.count())
    r = best.get_bounding_rects()[0]
    return [r.x, r.y, r.w, r.h]


# -- the report --------------------------------------------------------------------------------

def measure(surf: pygame.Surface, width_mm: float | None = None) -> dict:
    ph = Photo(surf)
    k = ph.scale                                                 # measured px -> photo px
    W, H = ph.w * k, ph.h * k
    ppm = (W / width_mm) if width_mm else (W / 57.0 * (57 * 8 / 456))   # photo px per mm
    if not width_mm:
        ppm = W / 57.0                                           # so the draft is 57 mm wide like the GB
    to_mm = lambda v: round(v * k / ppm, 3)                       # noqa: E731
    base = plastic(ph)
    base_lum = 0.299 * base[0] + 0.587 * base[1] + 0.114 * base[2]
    corners = {c: corner(ph, c) for c in ("tl", "tr", "bl", "br")}
    steps = side_steps(ph)
    grips = [g for g in (grip_lines(ph, base_lum, s) for s in ("left", "right")) if g]
    grip_sides = [s for s in ("left", "right") if grip_lines(ph, base_lum, s)]
    label = label_area(ph, base)
    centre = edges_down(ph, ph.w // 2)
    across = edges_across(ph, (label[1] + label[3] // 2) if label else ph.h // 2)
    return {"photo_px": [round(W), round(H)], "measured_on": [ph.w, ph.h], "scale": round(k, 4),
            "box_in_photo": [round(v * k) for v in ph.box], "px_per_mm": round(ppm, 3),
            "size_mm": [to_mm(ph.w), to_mm(ph.h)], "plastic": "#%02x%02x%02x" % base,
            "colours": colours(ph), "corners": corners, "side_steps": steps,
            "grips": list(zip(grip_sides, grips)), "label_area": label,
            "edges_down_centre": centre, "edges_across_label": across, "_ph": ph, "_mm": to_mm}


def draft_spec(m: dict, media="new") -> dict:
    """A starting spec (mm, 8 px/mm) from measure()'s numbers."""
    mm = m["_mm"]
    spec = {"name": f"{media} (draft from a photo)", "media": media, "size_mm": m["size_mm"], "px_per_mm": 8,
            "colour": m["plastic"], "style": "moulded", "corners": {}, "side_steps": [], "grips": [],
            "panels": [], "marks": []}
    for c, info in m["corners"].items():
        t = info["type"]
        if t == "step":
            spec["corners"][c] = {"type": "step", "w": mm(info["w"]), "h": mm(info["h"]), "r": 0}
        elif t == "cut":
            spec["corners"][c] = {"type": "cut", "size": mm(info["size"])}
        else:
            spec["corners"][c] = {"type": "round", "r": mm(info.get("r", 0))}
    for s in m["side_steps"]:
        if s["inset"] > 0:
            spec["side_steps"].append({"y": mm(s["y"]), "inset": mm(s["inset"]), "r": 0.5})
    for side, g in m["grips"]:
        spec["grips"].append({"x0": mm(g["x_span"][0]), "x1": mm(g["x_span"][1]), "y": mm(g["ys"][0]),
                              "count": len(g["ys"]), "spacing": mm(g["spacing"]), "width": 0.375, "lip": 0.25})
    if m["label_area"]:
        x, y, w, h = m["label_area"]
        spec["recess"] = {"rect": [mm(x), mm(y), mm(w), mm(h)], "r": 1.0, "depth": 0.375}
        spec["label"] = {"rect": [mm(x) + 0.875, mm(y) + 0.875, mm(w) - 1.75, mm(h) - 1.75]}
    return spec


def report(m: dict, verbose: bool = False) -> str:
    """measure()'s numbers as short text (photo px; mm in brackets). The edge lists and the full colour
    list only with verbose (they were most of the output and rarely needed)."""
    mm = m["_mm"]
    k = m["scale"]
    P = lambda v: round(v * k)                                    # noqa: E731
    lines = [f"cart {m['photo_px'][0]} x {m['photo_px'][1]} px in the photo at {m['box_in_photo'][:2]}"
             f"  = {m['size_mm'][0]} x {m['size_mm'][1]} mm  ({m['px_per_mm']} photo px/mm)",
             f"plastic {m['plastic']}   colours " + ", ".join(f"{c} {round(s * 100)}%"
                                                         for c, s in m["colours"][: None if verbose else 3])]
    for c, info in m["corners"].items():
        t = info["type"]
        if t == "step":
            lines.append(f"corner {c}: step {P(info['w'])} x {P(info['h'])} px ({mm(info['w'])} x {mm(info['h'])} mm)")
        elif t == "cut":
            lines.append(f"corner {c}: 45-degree cut {P(info['size'])} px ({mm(info['size'])} mm)")
        elif t == "round":
            lines.append(f"corner {c}: round r~{P(info['r'])} px ({mm(info['r'])} mm)")
        else:
            lines.append(f"corner {c}: square")
    for s in m["side_steps"]:
        lines.append(f"sides step {'in' if s['inset'] > 0 else 'out'} {abs(P(s['inset']))} px each at y {P(s['y'])} "
                     f"({mm(s['y'])} mm)")
    for side, g in m["grips"]:
        lines.append(f"grip lines {side}: y {[P(v) for v in g['ys']]} x {[P(v) for v in g['x_span']]} "
                     f"spacing {P(g['spacing'])} px ({mm(g['spacing'])} mm), ~{P(g['width'])} px thick")
    if m["label_area"]:
        x, y, w, h = m["label_area"]
        lines.append(f"label/recess area x {P(x)} y {P(y)} w {P(w)} h {P(h)} px "
                     f"({mm(x)}, {mm(y)}, {mm(w)}, {mm(h)} mm)  w/h {round(w / h, 3)}")
    if verbose:
        lines.append("edges down the centre: " + ", ".join(f"{P(y)} {d}" for y, d in m["edges_down_centre"]))
        lines.append("edges across the label's middle: " + ", ".join(f"{P(x)} {d}" for x, d in m["edges_across_label"]))
    else:
        lines.append(f"(-v adds {len(m['edges_down_centre'])} edges down the centre, "
                     f"{len(m['edges_across_label'])} across the label, all colours)")
    return "\n".join(lines)
