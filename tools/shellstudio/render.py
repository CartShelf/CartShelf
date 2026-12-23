"""Shell Studio's renderer: a shell spec (JSON, sizes in mm) -> the cart picture + label rect that
RetroShelf reads from assets/carts/ (<media>.png and its carts.json entry).

Pure pygame, no display needed. Drawn at SS x the final size, then smoothed down. Nothing here can
draw pictures or logos: reference photos (measure, compare, preview.overlay) are never passed in here,
so they can never end up in the output.
Carts and discs (owner, 2026-12-22): a shape carries words only where the real one has them on the plastic, the
real words, in <media>.logo.json (lit.logo_wording); cart specs carry no wording. What follows is for console icons.
Wording (owner, 2026-11-22): a spec may carry "wording" set in OUR OWN type (the pixel font in
tools/shellstudio/pixelfont.py or pygame's plain default font), never a logo's artwork, shape or typeface.
EVERY build shows "RetroShelf" only (owner, 2026-11-22: the real console / brand names are removed from all
builds, with no option): a line holding a brand word (BRANDS) is refused, so no brand name can reach any
picture. WORDING "off" (env RETROSHELF_NO_WORDING=1, or `shellstudio --no-wording`) leaves wording out.

Spec fields (all lengths in mm; `rect` = [x, y, w, h] from the shell's top-left):
  size_mm [w, h], px_per_mm (8 = today's 456 x 520 GB), colour "#rrggbb", style "moulded" | "flat"
  shape    "rect" (default) | "circle" (round body as wide as the shorter side, e.g. a disc; corners and
           side steps ignored)
  mode     carts.json "mode": "rect" | "light" | "ring" (disc print) | "window" (round print in a window)
  shading  {strength, light, dark, darker, gradient, bevel_inset, bevel_light, bevel_dark}
  outline  {width, k}        a dark rim all round (0 = none; flat shells usually have one)
  corners  {tl, tr, bl, br}: {"type": "round", "r"} | {"type": "cut", "size"} | {"type": "step", "w", "h", "r"}
  side_steps [{y, inset, r}]  below y both sides are `inset` in from the full width (r rounds the step)
  body_points [[x, y], ...] (optional): the body outline as measured edge points (mm), clockwise; replaces
           corners / side steps / tapers (a silhouette may match the real thing; logos never)
  side_taper [[y, inset], ...] (optional): both sides narrow along these points (Genesis); last inset holds
  top_arc  mm (optional): the top edge is one shallow arc, this deep at both sides, 0 in the middle (N64)
  grips    [{x0, x1, y, count, spacing, width, lip, ys}]   moulded grip lines (groove + light lip);
           "ys" (a list of y) replaces y / count / spacing when the lines aren't evenly spaced
  panels   [{rect, r, depth}]  raised rounded panels, left blank
  recess   {rect, r, depth}    the sunken label area; label {rect} = where the label art goes
  marks    drawn in list order after the recess (arrow x = centre, y = top; notches cut through):
           {type: "arrow", x, y, w, h, dir, width, filled}     {type: "hole", x, y, r, depth, through}
           {type: "notch", rect, r}                           {type: "line", x0, y0, x1, y1, width} (groove)
           {type: "dimples", x, y, count, spacing, r, vertical}   {type: "grill", rect, cols, rows, gap, r}
           {type: "window", rect, r, colour, depth} (flat pane)   {type: "pins", rect, count, gap, colour}
           {type: "ring", x, y, r, width, colour} (thin circle, e.g. a disc's stacking ring)
           {type: "arc", x, y, r, start, stop, width, colour} (part of a circle, angles in radians
            counter-clockwise from 3 o'clock; e.g. wifi arcs)
           {type: "grid", rect, cols, rows, colour, line_colour, line} (printed band of squares, e.g. SMS red)
  wording  [{text, x, y, size, colour, font, align, bold, italic, spacing, angle}]  drawn last ("RetroShelf";
           brand words refused, see WORDING):
           x / y = anchor (align "center" (default) | "left" | "right"; y = the text's vertical middle),
           size = capital-letter height in mm, font "plain" (default) | "pixel", spacing = extra mm per gap
"""
from __future__ import annotations

import copy
import re
import json
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

SS = 2                      # supersampling
WORDING = "off" if os.environ.get("RETROSHELF_NO_WORDING") == "1" else "on"
# Brand / console names that must never appear in any wording (lower case; whole words or phrases).
BRANDS = ("nintendo", "game boy", "gameboy", "advance", "color", "colour", "famicom", "super", "nes", "snes",
          "n64", "64", "ds", "sega", "genesis", "mega drive", "megadrive", "master system", "master",
          "pico-8", "pico 8", "pico8", "lexaloffle", "playstation", "sony", "entertainment system",
          "psp", "psx", "steam", "steam deck", "valve", "dreamcast", "pc engine", "turbografx", "nec",
          "commodore", "c64", "hudson", "wii", "wii u", "wiiu", "gamecube", "xbox", "microsoft", "switch",
          "nintendo switch", "ps2", "ps3", "blu-ray")


def brand_words(text: str) -> list[str]:
    """The BRANDS found in `text` (case ignored, whole words)."""
    low = " " + re.sub(r"[^a-z0-9-]+", " ", text.lower()) + " "
    return [b for b in BRANDS if f" {b} " in low]


def wording_lines(spec: dict, mode: str | None = None) -> list[dict]:
    """The wording lines drawn ("off": none). Lines holding a brand word are never drawn, in any build."""
    mode = mode or WORDING
    if mode in (False, "off"):
        return []
    return [w for w in spec.get("wording") or [] if not brand_words(str(w.get("text", "")))]

DEFAULTS = {
    "name": "shell", "media": "shell", "size_mm": [57, 65], "px_per_mm": 8,
    "colour": "#939096", "style": "moulded", "shape": "rect", "mode": "rect",
    "shading": {"strength": 1.0, "light": 1.14, "dark": 0.80, "darker": 0.62, "gradient": 0,
                "bevel_inset": 0.125, "bevel_light": 0.25, "bevel_dark": 0.375},
    "outline": {"width": 0, "k": 0.70},
    "corners": {c: {"type": "round", "r": 0.75} for c in ("tl", "tr", "bl", "br")},
    "side_steps": [], "grips": [], "panels": [],
    "recess": {"rect": [6, 18, 45, 40], "r": 1, "depth": 0.375},
    "label": {"rect": [7, 19, 43, 38]},
    "marks": [],
}
CORNERS = ("tl", "tr", "bl", "br")


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def normalise(spec: dict) -> dict:
    """The spec with every missing field filled from DEFAULTS (the input is not changed)."""
    spec = _merge(DEFAULTS, spec)
    for c in CORNERS:
        spec["corners"][c] = _merge({"type": "round", "r": 0}, spec["corners"].get(c))
    return spec


def load(path) -> dict:
    return normalise(json.loads(Path(path).read_text(encoding="utf-8")))


def save(spec: dict, path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")


def hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _shade(c, k):
    return tuple(max(0, min(255, round(v * k))) for v in c)


def size_px(spec) -> tuple[int, int]:
    p = spec["px_per_mm"]
    return round(spec["size_mm"][0] * p), round(spec["size_mm"][1] * p)


def label_fractions(spec) -> list[float]:
    """carts.json's "label": the label rect as fractions of the picture (4 decimals, like today)."""
    sw, sh = spec["size_mm"]
    x, y, w, h = spec["label"]["rect"]
    return [round(x / sw, 4), round(y / sh, 4), round(w / sw, 4), round(h / sh, 4)]


class _Pen:
    """mm -> supersampled pixels."""
    def __init__(self, spec):
        self.k = spec["px_per_mm"] * SS

    def __call__(self, v):
        return round(v * self.k)

    def rect(self, r, dx=0.0, dy=0.0, grow=0.0):
        x, y, w, h = r
        return pygame.Rect(self(x + dx - grow), self(y + dy - grow), self(w + 2 * grow), self(h + 2 * grow))


# -- the outline (a mask) ----------------------------------------------------------------------

def _body_mask(spec, pen, size) -> pygame.Surface:
    W, H = spec["size_mm"]
    m = pygame.Surface(size, pygame.SRCALPHA)
    white, clear = (255, 255, 255, 255), (0, 0, 0, 0)
    if spec.get("shape") == "circle":
        pygame.draw.circle(m, white, (size[0] / 2, size[1] / 2), min(size) / 2)
        _cut_marks(spec, pen, m, clear)
        return m
    if spec.get("body_points"):                    # a measured outline (mm points round the edge)
        pygame.draw.polygon(m, white, [(pen(x), pen(y)) for x, y in spec["body_points"]])
        _cut_marks(spec, pen, m, clear)
        return m
    cs = spec["corners"]
    rad = {c: pen(cs[c].get("r", 0)) if cs[c]["type"] == "round" else 0 for c in CORNERS}
    steps = sorted(spec["side_steps"], key=lambda s: s["y"])
    ys = [0.0] + [s["y"] for s in steps] + [H]
    insets = [0.0] + [s["inset"] for s in steps]
    n = len(insets)
    for i in range(n):
        ins = insets[i]
        top = ys[i] if i == 0 else ys[i] - steps[i - 1].get("r", 0) - 1     # tuck under the step above
        r = pygame.Rect(pen(ins), pen(top), pen(W - 2 * ins), pen(ys[i + 1]) - pen(top))
        step_r = pen(steps[i].get("r", 0)) if i < n - 1 else 0
        kw = dict(border_top_left_radius=rad["tl"] if i == 0 else 0,
                  border_top_right_radius=rad["tr"] if i == 0 else 0,
                  border_bottom_left_radius=rad["bl"] if i == n - 1 else step_r,
                  border_bottom_right_radius=rad["br"] if i == n - 1 else step_r)
        pygame.draw.rect(m, white, r, **kw)
    w_px, h_px = size
    for c in CORNERS:
        spec_c = cs[c]
        right, bottom = c[1] == "r", c[0] == "b"
        cx, cy = (w_px if right else 0), (h_px if bottom else 0)
        sx, sy = (-1 if right else 1), (-1 if bottom else 1)
        if spec_c["type"] == "cut":
            k = pen(spec_c.get("size", 0))
            pts = [(cx - sx, cy - sy), (cx + sx * k, cy - sy), (cx - sx, cy + sy * k)]
            pygame.draw.polygon(m, clear, pts)
        elif spec_c["type"] == "step":
            sw, sh, sr = pen(spec_c.get("w", 0)), pen(spec_c.get("h", 0)), pen(spec_c.get("r", 0))
            # cut away w x h (plus r more along the edge), then put back a piece with that corner rounded
            cut = pygame.Rect(0, 0, sw + sr, sh)
            setattr(cut, ("top" if not bottom else "bottom") + ("right" if right else "left"), (cx, cy))
            pygame.draw.rect(m, clear, cut)
            if sr:
                piece = pygame.Rect(0, 0, 2 * sr, sh + 2 * sr)
                setattr(piece, ("top" if not bottom else "bottom") + ("right" if right else "left"),
                        (cx - sx * sw, cy))
                key = "border_" + ("top" if not bottom else "bottom") + "_" + ("right" if right else "left") + "_radius"
                pygame.draw.rect(m, white, piece, **{key: sr})
            pygame.draw.rect(m, clear, pygame.Rect(cut.x + (0 if right else sr), cut.y, sw, cut.h))
    if spec.get("top_arc"):
        _cut_top_arc(m, pen(spec["top_arc"]), clear)
    if spec.get("side_taper"):
        _cut_side_taper(m, [(pen(y), pen(i)) for y, i in spec["side_taper"]], clear)
    _cut_marks(spec, pen, m, clear)
    return m


def _cut_side_taper(m, pts, clear):
    """Both sides follow [y, inset] points (straight lines between them; the last inset holds to the
    bottom): sides that narrow towards the bottom, like a Genesis cart."""
    w, h = m.get_size()
    pts = sorted(pts)
    if pts[-1][0] < h:
        pts.append((h, pts[-1][1]))
    for side in (0, 1):
        edge = 0 if side == 0 else w
        sign = 1 if side == 0 else -1
        poly = [(edge, pts[0][0])] + [(edge + sign * i, y) for y, i in pts] + [(edge, pts[-1][0])]
        pygame.draw.polygon(m, clear, poly)


def _cut_top_arc(m, sag, clear):
    """Cut the top edge into one shallow circular arc: 0 deep in the middle, `sag` deep at both sides."""
    if sag <= 0:
        return
    w = m.get_width()
    half = w / 2
    rad = (half * half + sag * sag) / (2 * sag)
    pts = [(0, -1)]
    for i in range(129):
        x = w * i / 128
        dx = x - half
        pts.append((x, rad - (rad * rad - dx * dx) ** 0.5))
    pts.append((w, -1))
    pygame.draw.polygon(m, clear, pts)


def _cut_marks(spec, pen, m, clear):
    for mk in spec["marks"]:
        if mk.get("type") == "notch":
            pygame.draw.rect(m, clear, pen.rect(mk["rect"]), border_radius=pen(mk.get("r", 0)))
        elif mk.get("type") == "hole" and mk.get("through"):
            pygame.draw.circle(m, clear, (pen(mk["x"]), pen(mk["y"])), pen(mk["r"]))


def _shift(mask, dx, dy):
    out = pygame.mask.Mask(mask.get_size())
    out.draw(mask, (dx, dy))
    return out


def _inner(mask, d, sx, sy):
    """Pixels at least d (diagonally, towards -sx,-sy) inside the shape."""
    return mask.overlap_mask(_shift(mask, sx * d, sy * d), (0, 0))


def _band(mask, inset, width, sx, sy):
    band = _inner(mask, inset, sx, sy)
    band.erase(_inner(mask, inset + width, sx, sy), (0, 0))
    return band


def _paint(big, mask, colour):
    if mask.count():
        big.blit(mask.to_surface(setcolor=(*colour, 255), unsetcolor=(0, 0, 0, 0)), (0, 0))


# -- drawing -----------------------------------------------------------------------------------

def render(spec: dict, supersample: int | None = None) -> pygame.Surface:
    """The shell picture at its final size (RGBA, transparent outside the shell)."""
    global SS
    old = SS
    if supersample:
        SS = supersample
    try:
        return _render(normalise(spec))
    finally:
        SS = old


def _render(spec) -> pygame.Surface:
    pen = _Pen(spec)
    fw, fh = size_px(spec)
    size = (fw * SS, fh * SS)
    p = spec["px_per_mm"]
    one = 1 / p                                     # one final pixel, in mm
    sh = spec["shading"]
    s = sh["strength"]
    colour = hex_rgb(spec["colour"])
    light = _shade(colour, 1 + (sh["light"] - 1) * s)
    dark = _shade(colour, 1 + (sh["dark"] - 1) * s)
    darker = _shade(colour, 1 + (sh["darker"] - 1) * s)
    moulded = spec["style"] == "moulded"

    mask_surf = _body_mask(spec, pen, size)
    big = pygame.Surface(size, pygame.SRCALPHA)
    big.fill((*colour, 255))
    big.blit(mask_surf, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    mask = pygame.mask.from_surface(mask_surf, 127)

    if sh.get("gradient"):                         # soft top-to-bottom light
        grad = pygame.Surface(size, pygame.SRCALPHA)
        for y in range(0, size[1], SS):
            pygame.draw.line(grad, (0, 0, 0, round(sh["gradient"] * y / size[1])), (0, y), (size[0], y), SS)
        grad.blit(mask_surf, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        big.blit(grad, (0, 0))
    if moulded and s > 0:                          # bevel: lit top-left rim, darker bottom-right rim
        ins = pen(sh["bevel_inset"])
        _paint(big, _band(mask, ins, max(1, pen(sh["bevel_light"])), 1, 1), light)
        _paint(big, _band(mask, ins, max(1, pen(sh["bevel_dark"])), -1, -1), dark)
    ow = pen(spec["outline"]["width"])
    if ow:
        core = _inner(mask, ow, 1, 1).overlap_mask(_inner(mask, ow, -1, -1), (0, 0))
        rim = mask.copy()
        rim.erase(core, (0, 0))
        _paint(big, rim, _shade(colour, spec["outline"]["k"]))

    for g in spec["grips"]:
        gw = max(1, pen(g.get("width", 3 * one)))
        lip = pen(g.get("lip", 2 * one))
        ys = g.get("ys") or [g["y"] + i * g.get("spacing", 2) for i in range(int(g.get("count", 1)))]
        for gy in ys:
            y = pen(gy)
            a, b = (pen(g["x0"]), y), (pen(g["x1"]), y)
            pygame.draw.line(big, darker if moulded else dark, a, b, gw)
            if moulded and lip:
                pygame.draw.line(big, light, (a[0], y + gw), (b[0], y + gw), lip)

    for pnl in spec["panels"]:
        d, r = pnl.get("depth", 3 * one), pen(pnl.get("r", 0))
        lip = pen(2 * d / 3)
        if moulded and d:
            pygame.draw.rect(big, darker, pen.rect(pnl["rect"], 2 * d / 3, d), border_radius=r)
            pygame.draw.rect(big, light, pen.rect(pnl["rect"], -d / 3, -d / 3), border_radius=r)
            pygame.draw.rect(big, colour, pen.rect(pnl["rect"]).inflate(-2 * lip, -2 * lip),
                             border_radius=max(0, r - lip))
        else:
            pygame.draw.rect(big, colour, pen.rect(pnl["rect"]), border_radius=r)
            pygame.draw.rect(big, dark, pen.rect(pnl["rect"]), max(1, pen(one)), border_radius=r)

    rc = spec["recess"]
    if rc and rc.get("rect"):
        d, r = rc.get("depth", 3 * one), pen(rc.get("r", 0))
        if moulded and d:
            pygame.draw.rect(big, light, pen.rect(rc["rect"], d / 3, d), border_radius=r)
            pygame.draw.rect(big, darker, pen.rect(rc["rect"]), border_radius=r)
            floor = pen.rect(rc["rect"]).inflate(-2 * pen(d), -2 * pen(d)).move(pen(d / 3), pen(d / 3))
            pygame.draw.rect(big, dark, floor, border_radius=max(0, r - pen(2 * d / 3)))
        else:
            pygame.draw.rect(big, _shade(colour, 0.9), pen.rect(rc["rect"]), border_radius=r)
            pygame.draw.rect(big, dark, pen.rect(rc["rect"]), max(1, pen(2 * one)), border_radius=r)

    for mk in spec["marks"]:
        if mk.get("type") == "arrow":
            _arrow(big, pen, mk, darker if moulded else dark, light if moulded else None)
        elif mk.get("type") == "hole" and not mk.get("through"):
            d = mk.get("depth", 2 * one)
            c = (pen(mk["x"]), pen(mk["y"]))
            if moulded:
                pygame.draw.circle(big, light, (c[0] + pen(d / 3), c[1] + pen(d)), pen(mk["r"]))
            pygame.draw.circle(big, darker if moulded else dark, c, pen(mk["r"]))
        elif mk.get("type") == "line":
            w = max(1, pen(mk.get("width", 3 * one)))
            a, b = (pen(mk["x0"]), pen(mk["y0"])), (pen(mk["x1"]), pen(mk["y1"]))
            pygame.draw.line(big, darker if moulded else dark, a, b, w)
            if moulded:
                pygame.draw.line(big, light, (a[0], a[1] + w), (b[0], b[1] + w), max(1, w * 2 // 3))
        elif mk.get("type") == "dimples":
            for i in range(int(mk.get("count", 3))):
                off = i * mk.get("spacing", 2)
                x, y = (mk["x"], mk["y"] + off) if mk.get("vertical") else (mk["x"] + off, mk["y"])
                c = (pen(x), pen(y))
                if moulded:
                    pygame.draw.circle(big, light, (c[0] + pen(one), c[1] + pen(one)), pen(mk.get("r", 1)))
                pygame.draw.circle(big, darker if moulded else dark, c, pen(mk.get("r", 1)))
        elif mk.get("type") == "grill":
            x, y, w, h = mk["rect"]
            cols, rows, gap = max(1, int(mk.get("cols", 4))), max(1, int(mk.get("rows", 1))), mk.get("gap", 1)
            cw, ch = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
            for i in range(cols):
                for j in range(rows):
                    slot = [x + i * (cw + gap), y + j * (ch + gap), cw, ch]
                    rr = pen(mk.get("r", 0))
                    if moulded:
                        pygame.draw.rect(big, light, pen.rect(slot, one, 2 * one), border_radius=rr)
                    pygame.draw.rect(big, darker if moulded else dark, pen.rect(slot), border_radius=rr)
        elif mk.get("type") == "window":
            pane = hex_rgb(mk.get("colour", "#26262c"))
            r = pen(mk.get("r", 0))
            if moulded:
                pygame.draw.rect(big, light, pen.rect(mk["rect"], one, mk.get("depth", 2 * one)), border_radius=r)
            pygame.draw.rect(big, pane, pen.rect(mk["rect"]), border_radius=r)
            pygame.draw.rect(big, _shade(pane, 0.6), pen.rect(mk["rect"]), max(1, pen(one)), border_radius=r)
        elif mk.get("type") == "arc":
            w = max(1, pen(mk.get("width", 0.5)))
            r = pen(mk["r"])
            box = pygame.Rect(pen(mk["x"]) - r, pen(mk["y"]) - r, 2 * r, 2 * r)
            pygame.draw.arc(big, hex_rgb(mk["colour"]) if mk.get("colour") else (darker if moulded else dark),
                            box, mk.get("start", 0.0), mk.get("stop", 3.1416), w)
        elif mk.get("type") == "ring":
            w = max(1, pen(mk.get("width", 0.5)))
            pygame.draw.circle(big, hex_rgb(mk["colour"]) if mk.get("colour") else (darker if moulded else dark),
                               (pen(mk["x"]), pen(mk["y"])), pen(mk["r"]), w)
        elif mk.get("type") == "grid":
            x, y, w, h = mk["rect"]
            cols, rows = max(1, int(mk.get("cols", 4))), max(1, int(mk.get("rows", 1)))
            pygame.draw.rect(big, hex_rgb(mk.get("colour", "#b01818")), pen.rect(mk["rect"]))
            ink, lw = hex_rgb(mk.get("line_colour", "#140a0a")), max(1, pen(mk.get("line", 0.25)))
            for i in range(cols + 1):
                gx = pen(x + w * i / cols)
                pygame.draw.line(big, ink, (gx, pen(y)), (gx, pen(y + h)), lw)
            for j in range(rows + 1):
                gy = pen(y + h * j / rows)
                pygame.draw.line(big, ink, (pen(x), gy), (pen(x + w), gy), lw)
        elif mk.get("type") == "pins":
            x, y, w, h = mk["rect"]
            n, gap = max(1, int(mk.get("count", 10))), mk.get("gap", 0.5)
            pw = (w - gap * (n - 1)) / n
            gold = hex_rgb(mk.get("colour", "#d2b45a"))
            for i in range(n):
                pr = pen.rect([x + i * (pw + gap), y, pw, h])
                pygame.draw.rect(big, gold, pr)
                pygame.draw.rect(big, _shade(gold, 1.18), (pr.x, pr.y, max(1, pr.w // 3), pr.h))
    for wd in wording_lines(spec):
        _wording(big, pen, wd)
    return pygame.transform.smoothscale(big, (fw, fh))


def _wording(big, pen, wd):
    """One line of wording in our own type (pixel font or pygame's plain default font)."""
    text = str(wd.get("text", ""))
    if not text:
        return
    colour = hex_rgb(wd.get("colour", "#ffffff"))
    cap = max(1, pen(wd.get("size", 2)))
    if wd.get("font") == "pixel":
        from .pixelfont import draw_text
        surf = draw_text(text, cap, colour, pen(wd.get("spacing", 0)))
    else:
        if not pygame.font.get_init():
            pygame.font.init()
        font = pygame.font.Font(None, max(4, round(cap / 0.68)))   # default font: caps ~0.68 of its size
        font.set_bold(bool(wd.get("bold")))
        font.set_italic(bool(wd.get("italic")))
        gap = pen(wd.get("spacing", 0))
        if gap:
            parts = [font.render(ch, True, colour) for ch in text]
            surf = pygame.Surface((sum(p.get_width() for p in parts) + gap * (len(parts) - 1),
                                   max(p.get_height() for p in parts)), pygame.SRCALPHA)
            x = 0
            for p in parts:
                surf.blit(p, (x, 0))
                x += p.get_width() + gap
        else:
            surf = font.render(text, True, colour)
        bound = surf.get_bounding_rect()                 # centre on the ink, not the font's line box
        surf = surf.subsurface(bound).copy() if bound.w and bound.h else surf
    if wd.get("angle"):
        surf = pygame.transform.rotate(surf, wd["angle"])
    x, y = pen(wd.get("x", 0)), pen(wd.get("y", 0))
    align = wd.get("align", "center")
    left = x if align == "left" else x - surf.get_width() if align == "right" else x - surf.get_width() // 2
    big.blit(surf, (left, y - surf.get_height() // 2))


def _arrow(big, pen, mk, line, lip):
    x, y, w, h = mk["x"], mk["y"], mk["w"], mk["h"]
    # pointing down, then turned: corners as offsets from the centre
    cx, cy = x, y + h / 2
    pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (0, h / 2)]
    turn = {"down": lambda a, b: (a, b), "up": lambda a, b: (a, -b),
            "left": lambda a, b: (-b * w / h, a * h / w), "right": lambda a, b: (b * w / h, a * h / w)}
    f = turn.get(mk.get("dir", "down"), turn["down"])
    tri = [(pen(cx + f(a, b)[0]), pen(cy + f(a, b)[1])) for a, b in pts]
    width = max(1, pen(mk.get("width", 0.375)))
    if mk.get("filled"):
        pygame.draw.polygon(big, line, tri)
    else:
        pygame.draw.polygon(big, line, tri, width)
    if lip:
        drop = width
        pygame.draw.lines(big, lip, False, [(t[0], t[1] + drop) for t in tri[1:]] + [(tri[0][0], tri[0][1] + drop)],
                          max(1, width * 2 // 3))


# -- export ------------------------------------------------------------------------------------

def carts_entry(spec, spec_name: str | None = None) -> dict:
    from .lit import logo_wording
    name = spec_name or f"{spec['media']}.json"
    has_words = bool(logo_wording(spec) or wording_lines(spec))
    return {"label": label_fractions(spec), "mode": spec.get("mode", "rect"),
            "source": f"drawn in code by Shell Studio from assets/shells/{name}; no logos"
                      + ("; the real cart's words in our own type" if has_words else ""),
            "slot": spec.get("slot", "label recess")}


def dump_carts(data) -> bytes:
    """carts.json's own format: 1-space indent, CRLF line endings, no final newline."""
    return json.dumps(data, indent=1).replace("\n", "\r\n").encode("utf-8")


def merge_carts_json(path, media: str, entry: dict) -> bytes:
    """carts.json's bytes with only `media`'s entry replaced; every other entry stays byte-identical
    (installs are hash-checked). Refuses (ValueError) a file that isn't in dump_carts' format, since
    re-dumping that one could change other entries."""
    path = Path(path)
    data = {}
    if path.is_file():
        raw = path.read_bytes()
        data = json.loads(raw)
        if dump_carts(data) != raw:
            raise ValueError(f"{path} is not in carts.json's usual format; not rewriting it")
    data[media] = entry
    return dump_carts(data)


def export(spec: dict, folder, media: str | None = None, spec_name: str | None = None) -> tuple[Path, dict]:
    """Write <folder>/<media>.png and replace only its entry in <folder>/carts.json (extra keys already
    in that entry are kept). carts.json is checked before anything is written. Returns (png, entry)."""
    spec = normalise(spec)
    media = media or spec["media"]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    png, cj = folder / f"{media}.png", folder / "carts.json"
    entry = dict(json.loads(cj.read_bytes()).get(media, {})) if cj.is_file() else {}
    entry.update(carts_entry(spec, spec_name))
    text = merge_carts_json(cj, media, entry)
    pygame.image.save(render(spec), str(png))
    cj.write_bytes(text)
    return png, entry
