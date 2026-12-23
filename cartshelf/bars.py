"""The bottom bar in layers, with a cartridge bay carts and discs go into.

Every layered bar style is three 720 x 58 pictures, drawn around the games by ui.py:
  back     the inside of the bay (drawn behind a cart going in)
  front    the bar with the bay opening cut out (drawn in front of it)
  plugged  the bay closed by its sliding cover, with a small round light

2026-11-20: CartShelf's own design, from the AI concept art (art-ai/bay_*.png: matte
plastic, a soft bevel, a lipped opening, a flush sliding cover with a light). slot's bar
art and the bars styled after real consoles (SNES sliders, Genesis ring...) are gone:
under "Match console" each system's bar takes the colour of its Systems-page badge.
"Bay dark" / "Bay light" are one colour for every system. The single, non-layered bars
(charcoal, navy...) are scene.bar_surface.

Project B (scale.py, 2026-11-22): the numbers here are in the handheld's units (720 x 58). The layers are made in
real pixels (the canvas width x px(58)); the moulded details are drawn with scale.Pen (logical units), the opening,
its inside and its cover in real pixels with px(), so the opening stays exactly centred. At S == 1 every call is
the one it always was.
"""
from __future__ import annotations

import logging
import os
import random
import threading

import pygame

from . import gpu_layers, scale
from .scale import Pen, px as P
from .scene import BAR_H, _shade, _vgrad, bar_surface

log = logging.getLogger(__name__)

BAY_STYLES = {"bay_dark": (62, 56, 60), "bay_light": (206, 188, 182)}
OLD_STYLES = {"slot_dark": "bay_dark", "slot_light": "bay_light"}   # saved themes from before
BAY_NOTCH = 250
DRAWN_NOTCH = 190
LAYER_H = 58
DARK_TEXT, LIGHT_TEXT = (34, 34, 38), (236, 236, 240)
_console_bars: dict = {}

# each system: its badge's main colour (the console's own plastic colour, no logos;
# tools/recolour_badges.py), and the bay's opening (shape, width, depth)
CONSOLE_BARS = {
    "nes":          {"body": (192, 192, 194), "entry": ("rect", 232, 30)},
    "snes":         {"body": (204, 204, 210), "entry": ("rect", 232, 32)},
    "megadrive":    {"body": (34, 34, 36), "entry": ("rect", 222, 32)},
    "mastersystem": {"body": (34, 34, 36), "entry": ("rect", 222, 30)},
    "gb":           {"body": (198, 194, 184), "entry": ("rect", 232, 34)},
    "gbc":          {"body": (112, 70, 156), "entry": ("rect", 232, 34)},
    "gba":          {"body": (44, 48, 100), "entry": ("rect", 236, 30)},
    "nds":          {"body": (202, 206, 212), "entry": ("rect", 172, 26)},
    "n64":          {"body": (62, 62, 66), "entry": ("rect", 236, 36)},
    "psx":          {"body": (198, 198, 202), "entry": ("bowl", 214, 46)},
    "pico8":        {"body": (34, 40, 86), "entry": ("rect", 212, 30)},
    "ports":        {"body": (72, 74, 78), "entry": ("rect", 222, 30)},
    "pcengine":     {"body": (40, 40, 44), "entry": ("rect", 172, 26)},      # black like its badge (owner, 2026-11-22)
    "pcenginecd":   {"body": (40, 40, 44), "entry": ("bowl", 214, 46)},      # black like its badge (owner, 2026-11-22)
    "dreamcast":    {"body": (234, 234, 230), "entry": ("bowl", 214, 46)},   # white like its badge (owner, 2026-11-22)
    "psp":          {"body": (38, 38, 44), "entry": ("rect", 222, 30)},      # black like its badge; UMDs drop into a slot (owner, 2026-11-22)
    "c64":          {"body": (184, 166, 134), "entry": ("rect", 222, 30)},   # beige like its badge (owner, 2026-11-22)
    # PC build only (cart session, owner OK 2026-11-22): disc systems get a disc well, the Switch a card slot
    "ps2":          {"body": (31, 31, 36), "entry": ("bowl", 214, 46)},      # black like its console icon
    "gc":           {"body": (75, 74, 156), "entry": ("bowl", 154, 40)},     # indigo; well hugs the mini-disc (snug)
    "switch":       {"body": (43, 43, 48), "entry": ("rect", 160, 26)},      # dark grey; card slot (snug like all)
    "wii":          {"body": (236, 236, 239), "entry": ("bowl", 214, 46)},   # white
    "wiiu":         {"body": (238, 238, 241), "entry": ("bowl", 214, 46)},   # white like its GamePad
    "ps3":          {"body": (27, 27, 31), "entry": ("bowl", 214, 46)},      # black
    "xbox":         {"body": (38, 38, 43), "entry": ("bowl", 214, 46)},      # black (original Xbox)
    "n3ds":         {"body": (52, 56, 66), "entry": ("rect", 172, 26)},      # 3DS: dark blue-grey, card slot (owner OK 2026-11-22)
}


# Each console's own bay design (2026-11-20, owner: "design each console's bottom, one at a
# time"), drawn on the plain body before the entry is cut, so the front, inside and closed
# layers all share it. Ops (bar pixels, 720 x 58; light from the top left):
#   ("collar", pad, radius)          a raised frame round the entry, `pad` px wider
#   ("ridges", x, y, w, h, n, "h"|"v", mirror)  grip lines; mirror = also at 720 - x - w
#   ("led", x, y, colour)            a small round light
#   ("line", x0, x1, y, mirror)       a fine groove line (mirror = also on the other side)
#   ("dimples", x, y, n, dx, r, mirror)  small round hollows
#   ("track", x, y, w, h, r, mirror)  a rounded groove outline (a framed panel)
#   ("vents", x, y, cols, rows, w, h, gap, mirror)  a grid of small sunken slots
#   ("buttons", x, y, n, dx, r, mirror)  raised round buttons
#   ("arcs", cy, radii)                  fine circular grooves round the middle (centre 360, cy),
#                                        like the rings on a disc
#   ("caps", w, colour)                  coloured bumpers on both ends of the bar
#   ("studs", x, y, cols, rows, size, gap, mirror)  a grid of small raised square studs
#   ("stripe", x0, x1, y, h, colour, mirror)  a thin coloured band
#   ("plate", x, y, w, h, r, mirror)     a raised panel
#   ("arrow_down", x, y, size, mirror)   a moulded arrow pointing down (the way a card goes in)
#   ("chevrons", x, y, n, dx, size, mirror)  moulded arrows pointing at the slot (mirrored side
#                                            points the other way)
DESIGNS = {
    "psx": [("arcs", -34, (132, 148)), ("led", 140, 29, (90, 210, 120))],
    "ports": [("track", 6, 7, 708, 44, 10, False), ("ridges", 222, 16, 14, 26, 3, "v", True),
              ("led", 140, 29, (236, 236, 240))],
    "pico8": [("caps", 12, (246, 128, 118)), ("studs", 176, 15, 3, 3, 6, 4, True),
              ("led", 140, 29, (255, 119, 168))],
    "mastersystem": [("stripe", 0, 236, 10, 2, (176, 40, 52), True),
                     ("plate", 160, 18, 70, 24, 5, True), ("led", 140, 30, (226, 60, 50))],
    # dimples start after the light and stop before the arrow: 2026-11-21, the row used to run
    # from x 34 straight through the clock (left) and battery (right) text
    "nds": [("dimples", 160, 40, 6, 13, 3, True), ("arrow_down", 256, 26, 9, True),
            ("led", 140, 22, (70, 200, 200))],
    "n64": [("chevrons", 168, 29, 4, 16, 10, True), ("line", 30, 236, 9, True),
            ("led", 140, 29, (80, 150, 240))],
    "snes": [("buttons", 180, 28, 2, 30, 10, True), ("line", 30, 236, 50, True),
             ("led", 140, 28, (90, 210, 120))],
    "nes": [("vents", 160, 14, 4, 2, 16, 6, 6, True), ("led", 140, 29, (226, 60, 50))],
    "gba": [("track", 8, 10, 222, 38, 12, True), ("led", 239, 29, (240, 170, 60))],
    "gb": [("ridges", 168, 12, 44, 30, 5, "v", True), ("line", 30, 250, 50, True),
           ("led", 140, 28, (214, 58, 64))],
    "gbc": [("line", 30, 226, 12, True), ("dimples", 168, 34, 3, 16, 4, True),
            ("led", 140, 34, (90, 210, 120))],
    # PC Engine (owner chose "C, black + cream stripe", 2026-11-22): the HuCard's grip lines each
    # side, a cream stripe in the badge icon's colour, orange light
    "pcengine": [("ridges", 162, 16, 60, 26, 5, "h", True),
                 ("stripe", 0, 236, 10, 2, (236, 230, 214), True), ("led", 140, 29, (240, 150, 60))],
    # PC Engine CD (owner chose "A, black + stripe", 2026-11-22): disc rings round the well, the PC
    # Engine's cream stripe, orange light
    "pcenginecd": [("arcs", -34, (132, 148)), ("stripe", 0, 236, 10, 2, (236, 230, 214), True),
                   ("led", 140, 29, (240, 150, 60))],
    # Dreamcast (owner chose "B, orange stripe", 2026-11-22): disc rings, an orange stripe like the
    # badge's icon, orange light
    "dreamcast": [("arcs", -34, (132, 148)), ("stripe", 0, 236, 10, 2, (232, 120, 40), True),
                  ("led", 140, 29, (232, 120, 40))],
    # PSP (owner chose "A, cream stripe", 2026-11-22): grip lines, a cream stripe like the badge icon,
    # blue light
    "psp": [("ridges", 162, 16, 60, 26, 4, "h", True), ("stripe", 0, 236, 10, 2, (236, 230, 214), True),
            ("led", 140, 29, (90, 150, 240))],
    # C64 (owner chose "B", 2026-11-22): a thin brown stripe (the badge icon's colour) and sunken vent
    # slots each side, red light
    "c64": [("stripe", 0, 236, 10, 2, (92, 74, 54), True), ("vents", 160, 18, 4, 2, 16, 6, 6, True),
            ("led", 140, 29, (226, 60, 50))],
    "megadrive": [("collar", 16, 8), ("ridges", 150, 14, 70, 30, 4, "h", True),
                  ("led", 132, 29, (226, 60, 50))],
    # PC build only (cart session, owner OK 2026-11-22, "PS2 bottom OK. Go on with GameCube and Switch"):
    # PS2: disc rings round the well, the stepped front's grooves each side, blue light
    "ps2": [("arcs", -34, (132, 148)), ("ridges", 162, 16, 60, 26, 3, "h", True),
            ("led", 140, 29, (58, 123, 213))],
    # GameCube: disc rings round a smaller well, a raised plate each side, green light
    "gc": [("arcs", -30, (114, 128)), ("plate", 168, 20, 56, 20, 4, True), ("led", 140, 29, (60, 207, 106))],
    # Switch: the joy-con colours on the ends (red caps on both, then the left one painted blue), a groove,
    # red light
    "switch": [("caps", 14, (242, 81, 76)), ("stripe", 0, 14, 0, LAYER_H, (47, 183, 232), False),
               ("line", 30, 236, 12, True), ("led", 140, 29, (242, 81, 76))],
    # Wii / Wii U / PS3 / Xbox (owner: "add all 7 PC bottom bars as shown", 2026-11-22; newer hardware simplified)
    # Wii: disc rings, the slot's soft blue glow as a stripe each side, blue light
    "wii": [("arcs", -34, (132, 148)), ("stripe", 0, 236, 10, 2, (110, 200, 255), True),
            ("led", 140, 29, (110, 200, 255))],
    # Wii U: disc rings, a blue stripe, two round buttons each side like the GamePad's sticks
    "wiiu": [("arcs", -34, (132, 148)), ("stripe", 0, 236, 10, 2, (58, 159, 214), True),
             ("buttons", 180, 28, 2, 30, 9, True), ("led", 140, 29, (58, 159, 214))],
    # PS3: disc rings, a silver stripe like the original's front trim, green light
    "ps3": [("arcs", -34, (132, 148)), ("stripe", 0, 236, 12, 2, (170, 170, 178), True),
            ("led", 140, 29, (63, 207, 106))],
    # Xbox (original): disc rings, chevrons pointing at the well (the X on its top), a green stripe, green light
    "xbox": [("arcs", -34, (132, 148)), ("chevrons", 168, 29, 3, 18, 10, True),
             ("stripe", 0, 236, 10, 2, (58, 166, 54), True), ("led", 140, 29, (58, 166, 54))],
    # 3DS (owner OK 2026-11-22): a groove, the DS-style moulded down-arrows, a light-blue stripe, blue light
    "n3ds": [("line", 30, 236, 12, True), ("arrow_down", 256, 26, 9, True),
             ("stripe", 0, 236, 48, 2, (90, 170, 230), True), ("led", 140, 29, (80, 160, 255))],
}


def _ops(s: pygame.Surface, body, rect: pygame.Rect, ops, W=720) -> None:
    """`W`: the bar's width in the handheld's units (720 on the handheld; the canvas width / scale.S on the PC
    build, maybe fractional); `rect` = the opening in REAL pixels. Mirrored details keep their distance from the
    ends; the opening and the disc rings stay centred."""
    pen = Pen(s)
    half = W // 2 if isinstance(W, int) else W / 2
    dark, light = _shade(body, 0.55), tuple(min(255, int(v * 1.25 + 30)) for v in body)
    for op in ops:
        kind = op[0]
        if kind == "collar":
            _, pad, rad = op
            r = pygame.Rect(rect.left - P(pad), -P(rad), rect.w + 2 * P(pad), rect.h + P(pad) + P(rad))
            pygame.draw.rect(s, _shade(body, 1.10), r, border_radius=P(rad))       # real pixels: hugs the opening
            pygame.draw.rect(s, light, r, P(1), border_radius=P(rad))
            pygame.draw.rect(s, dark, r.inflate(P(2), P(2)), P(1), border_radius=P(rad + 1))
        elif kind == "ridges":
            _, x, y, w, h, n, way, mirror = op
            for x0 in ([x, W - x - w] if mirror else [x]):
                for i in range(n):
                    t = i / (n - 1) if n > 1 else 0.5
                    if way == "h":
                        yy = round(y + t * h)
                        pen.line(dark, (x0, yy), (x0 + w, yy), 2)
                        pen.line(light, (x0, yy + 2), (x0 + w, yy + 2), 1)
                    else:
                        xx = round(x0 + t * w)
                        pen.line(dark, (xx, y), (xx, y + h), 2)
                        pen.line(light, (xx + 2, y), (xx + 2, y + h), 1)
        elif kind == "line":
            _, x0, x1, y, mirror = op
            for a, b in ([(x0, x1), (W - x1, W - x0)] if mirror else [(x0, x1)]):
                pen.line(dark, (a, y), (b, y), 1)
                pen.line(light, (a, y + 1), (b, y + 1), 1)
        elif kind == "dimples":
            _, x, y, n, dx, r, mirror = op
            xs = [x + i * dx for i in range(n)]
            if mirror:
                xs += [W - v for v in xs]
            for cx in xs:
                pen.circle(_shade(body, 0.88), (cx, y), r)
                pen.arc(dark, (cx - r, y - r, 2 * r, 2 * r), 0.6, 3.9, 2)
                pen.arc(light, (cx - r, y - r, 2 * r, 2 * r), 3.9, 6.9, 1)
        elif kind == "track":
            _, x, y, w, h, rad, mirror = op
            if not mirror and x + w == 720 - x:   # end to end: stays end to end on a wider bar
                w = W - 2 * x
            for x0 in ([x, W - x - w] if mirror else [x]):
                r = (x0, y, w, h)
                pen.rect(light, (r[0] + 1, r[1] + 1, w, h), 1, border_radius=rad)
                pen.rect(dark, r, 1, border_radius=rad)
        elif kind == "vents":
            _, x, y, cols, rows, w, h, gap, mirror = op
            span = cols * w + (cols - 1) * gap
            for x0 in ([x, W - x - span] if mirror else [x]):
                for i in range(cols):
                    for j in range(rows):
                        rx, ry = x0 + i * (w + gap), y + j * (h + gap + 4)
                        pen.rect(_shade(body, 0.62), (rx, ry, w, h), border_radius=2)
                        pen.line(_shade(body, 0.4), (rx, ry), (rx + w - 1, ry))
                        pen.line(light, (rx, ry + h), (rx + w - 1, ry + h))
        elif kind == "buttons":
            _, x, y, n, dx, r, mirror = op
            xs = [x + i * dx for i in range(n)]
            if mirror:
                xs += [W - v for v in xs]
            for cx in xs:
                pen.circle(_shade(body, 0.5), (cx + 1, y + 2), r)          # its shadow
                pen.circle(_shade(body, 1.06), (cx, y), r)
                pen.arc(light, (cx - r, y - r, 2 * r, 2 * r), 0.8, 3.6, 2)
                pen.arc(dark, (cx - r, y - r, 2 * r, 2 * r), 3.9, 6.7, 1)
                pen.circle(_shade(body, 0.97), (cx, y), r - 4)
        elif kind == "chevrons":
            _, x, y, n, dx, size, mirror = op
            for side in ((1, -1) if mirror else (1,)):
                for i in range(n):
                    cx = x + i * dx if side == 1 else W - (x + i * dx)
                    tip = cx + side * size // 2
                    pts = [(tip - side * size, y - size), (tip, y), (tip - side * size, y + size)]
                    pen.lines(light, False, [(px + 1, py + 1) for px, py in pts], 1)
                    pen.lines(dark, False, pts, 2)
        elif kind == "arrow_down":
            _, x, y, size, mirror = op
            for cx in ([x, W - x] if mirror else [x]):
                pts = [(cx - size, y - size // 2), (cx + size, y - size // 2), (cx, y + size)]
                pen.polygon(light, [(px + 1, py + 1) for px, py in pts], 1)
                pen.polygon(dark, pts, 1)
        elif kind == "stripe":
            _, x0, x1, y, h, colour, mirror = op
            for a, b in ([(x0, x1), (W - x1, W - x0)] if mirror else [(x0, x1)]):
                pen.rect(colour, (a, y, b - a, h))
                pen.line(_shade(colour, 1.35), (a, y), (b - 1, y))
        elif kind == "plate":
            _, x, y, w, h, rad, mirror = op
            for x0 in ([x, W - x - w] if mirror else [x]):
                r = (x0, y, w, h)
                pen.rect(_shade(body, 0.45), (r[0] + 1, r[1] + 2, w, h), border_radius=rad)
                pen.rect(tuple(min(255, int(v * 1.1 + 14)) for v in body), r, border_radius=rad)
                pen.rect(light, r, 1, border_radius=rad)
        elif kind == "caps":
            _, w, colour = op
            for x0 in (0, W - w):
                pen.rect(colour, (x0, 0, w, LAYER_H))
                pen.line(_shade(colour, 1.25), (x0, 1), (x0 + w - 1, 1))
                pen.line(_shade(colour, 0.6), (x0 + w - 1 if x0 == 0 else x0, 0),
                                 (x0 + w - 1 if x0 == 0 else x0, LAYER_H))
                pen.line(_shade(colour, 0.75), (x0, LAYER_H - 2), (x0 + w - 1, LAYER_H - 2))
        elif kind == "studs":
            _, x, y, cols, rows, size, gap, mirror = op
            span = cols * size + (cols - 1) * gap
            for x0 in ([x, W - x - span] if mirror else [x]):
                for i in range(cols):
                    for j in range(rows):
                        rx, ry = x0 + i * (size + gap), y + j * (size + gap)
                        pen.rect(_shade(body, 0.5), (rx + 1, ry + 1, size, size))
                        pen.rect(tuple(min(255, int(v * 1.2 + 24)) for v in body), (rx, ry, size, size))
                        pen.line(light, (rx, ry), (rx + size - 1, ry))
        elif kind == "arcs":
            _, cy, radii = op
            for rr in radii:
                box = (half - rr, cy - rr, 2 * rr, 2 * rr)
                pen.arc(light, (box[0] + 1, box[1] + 1, box[2], box[3]), 3.3, 6.12, 1)
                pen.arc(dark, box, 3.3, 6.12, 1)
        elif kind == "led":
            _, x, y, colour = op
            pen.circle(dark, (x, y), 5)
            pen.circle(colour, (x, y), 3)
            pen.circle(tuple(min(255, v + 90) for v in colour), (x - 1, y - 1), 1)


def _bay_spec(style: str) -> dict:
    return {"body": BAY_STYLES[style], "entry": ("rect", BAY_NOTCH, 34)}


# -- the bay, drawn in code --------------------------------------------------------

def _entry_rect(spec, W: int = 720) -> pygame.Rect:
    """The opening in real pixels; `W` = the bar's real width; the entry's numbers are the handheld's units."""
    _, width, depth = spec["entry"]
    width, depth = P(width), P(depth)
    return pygame.Rect(W // 2 - width // 2, 0, width, depth)


def _radius(spec) -> int:
    shape, _, depth = spec["entry"]
    return P(depth if shape == "bowl" else 10)


def _entry_mask(spec) -> pygame.Surface:
    rect = _entry_rect(spec)   # only its size is used
    mask = pygame.Surface(rect.size, pygame.SRCALPHA)
    r = _radius(spec)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(),
                     border_bottom_left_radius=r, border_bottom_right_radius=r)
    return mask


def _draw_entry(surf, spec, colour, width=0):
    r = _radius(spec)
    pygame.draw.rect(surf, colour, _entry_rect(spec, surf.get_width()), P(width) if width else 0,
                     border_bottom_left_radius=r, border_bottom_right_radius=r)


RIM_UP = 8          # the rim's rectangle starts this far above the bar, so its top edge is off the picture


def _draw_rim(surf, spec, colour) -> None:
    """The opening's rim: its sides and bottom. No line along its top: the bar is drawn in front of a cart or disc going in,
    and the line lay across it (owner, 2026-11-23, every console)."""
    r = _radius(spec)
    rect = _entry_rect(spec, surf.get_width())
    rect = pygame.Rect(rect.x, rect.y - P(RIM_UP), rect.w, rect.h + P(RIM_UP))
    pygame.draw.rect(surf, colour, rect, P(2), border_bottom_left_radius=r, border_bottom_right_radius=r)


def _hline(s, colour, y) -> None:
    """A full-width line one unit tall at y (handheld units)."""
    if scale.S == 1:
        pygame.draw.line(s, colour, (0, y), (s.get_width(), y))
    else:
        s.fill(colour, (0, P(y), s.get_width(), max(1, P(y + 1) - P(y))))


BRIGHT_SPAN = 0.2   # the bright-speck map's full scale: a factor of 1.2 (two or three specks on one pixel)
_grain_maps: dict = {}

# The grain map kept on the card (SP timing 2026-12-03: 159 ms in every new process, so in every return after a handed-over game;
# a bar itself is 11-13 ms and stays drawn in code): <DISK>/bars-grain-<W>x<H>-<key>.bin, the key from this file's own text, so a
# change here makes it again. App sets DISK (not for headless runs); None = memory only.
DISK = [None]
_GRAIN_MAGIC = b"CSGRN1"


def _grain_file(W: int, H: int):
    folder = DISK[0]
    if folder is None:
        return None
    try:
        import hashlib
        from pathlib import Path
        src = Path(__file__).read_bytes()
    except OSError:
        return None
    key = hashlib.sha256(src + repr((W, H, BRIGHT_SPAN)).encode("utf-8")).hexdigest()[:16]
    return Path(folder) / f"bars-grain-{W}x{H}-{key}.bin"


def _grain_load(W: int, H: int):
    """(dark, bright) kept by an earlier start, or None."""
    import struct
    path = _grain_file(W, H)
    if path is None:
        return None
    try:
        data = path.read_bytes()
        n = W * H * 3
        head = len(_GRAIN_MAGIC) + 8
        if not data.startswith(_GRAIN_MAGIC) or struct.unpack("<II", data[len(_GRAIN_MAGIC):head]) != (W, H) or len(data) != head + 2 * n:
            return None
        maps = []
        for at in (head, head + n):
            pic = pygame.Surface((W, H))                 # (the same kind of Surface as when it is made)
            pic.blit(pygame.image.frombuffer(data[at:at + n], (W, H), "RGB"), (0, 0))
            maps.append(pic)
        return tuple(maps)
    except (OSError, ValueError, struct.error, pygame.error):
        return None


def _grain_save(W: int, H: int, maps) -> None:
    """Keep the grain map for the next start (whole or not at all); older ones of this size go."""
    import struct
    path = _grain_file(W, H)
    if path is None:
        return
    try:
        path.parent.mkdir(exist_ok=True)              # (only cache/ in the data folder: one that is gone is never made again)
        tobytes = getattr(pygame.image, "tobytes", None) or pygame.image.tostring     # (pygame-ce / classic pygame on the SP)
        body = b"".join(tobytes(m, "RGB") for m in maps)
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(_GRAIN_MAGIC + struct.pack("<II", W, H) + body)
        from . import safe_fs
        safe_fs.replace(tmp, path)                  # (retried while Windows holds it a moment)
        for old in path.parent.glob(f"bars-grain-{W}x{H}-*.bin"):
            if old != path:
                old.unlink(missing_ok=True)
    except (OSError, pygame.error) as exc:
        import logging
        logging.getLogger(__name__).warning("bar grain not kept: %s", exc)


def _grain_map(W: int, H: int):
    """The plastic grain as two pictures (2026-11-22, SP: drawing it speck by speck was 77 % of an 8 s
    start-up): `dark`, a grey to multiply by (factor x 255 where specks darken, white elsewhere), and `bright`,
    a grey for how much specks lighten ((factor - 1) / BRIGHT_SPAN x 255, black elsewhere). The same specks as
    before: seed 11, one per 6 real pixels, x0.94-1.06, a pixel hit twice gets both. Made once a size, then kept
    on the card (DISK)."""
    maps = _grain_maps.get((W, H))
    if maps is None:
        maps = _grain_load(W, H)
        if maps is not None:
            _grain_maps[(W, H)] = maps
    if maps is None:
        rng = random.Random(11)
        factors: dict = {}
        for _ in range(W * H // 6):
            x, y = rng.randrange(W), rng.randrange(H)
            factors[(x, y)] = factors.get((x, y), 1.0) * rng.uniform(0.94, 1.06)
        dark = pygame.Surface((W, H))
        dark.fill((255, 255, 255))
        bright = pygame.Surface((W, H))
        bright.fill((0, 0, 0))
        for (x, y), f in factors.items():
            if f < 1:
                v = max(0, round(255 * f))
                dark.set_at((x, y), (v, v, v))
            elif f > 1:
                v = min(255, round(255 * (f - 1) / BRIGHT_SPAN))
                bright.set_at((x, y), (v, v, v))
        maps = _grain_maps[(W, H)] = (dark, bright)
        _grain_save(W, H, maps)
    return maps


def _body_layer(spec, W: int = 720) -> pygame.Surface:
    """Matte plastic with a soft bevel along the top and a fine grain. `W` = real width. The grain is two
    blits of _grain_map: dark specks multiplied in, bright ones added in the body's colour (it looks like the
    speck-by-speck grain it replaced, within a few levels, and is ~50x quicker)."""
    body = spec["body"]
    if spec.get("finish") in ("clear", "glossy"):
        from . import console_colours
        return (console_colours.clear_body if spec["finish"] == "clear" else console_colours.glossy_body)(body, W)
    H = P(LAYER_H)
    dark, bright = _grain_map(W, H)
    s = pygame.Surface((W, H), pygame.SRCALPHA)
    s.blit(_vgrad(W, H, _shade(body, 1.12), _shade(body, 0.82)), (0, 0))
    s.blit(dark, (0, 0), special_flags=pygame.BLEND_RGB_MULT)              # plastic grain (per real pixel)
    lighten = bright.copy()
    lighten.fill(_shade(body, BRIGHT_SPAN), special_flags=pygame.BLEND_RGB_MULT)   # (factor - 1) x the body
    s.blit(lighten, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    _hline(s, _shade(body, 0.45), 0)                      # the bevel
    _hline(s, _shade(body, 1.5), 1)
    _hline(s, _shade(body, 1.22), 2)
    _hline(s, _shade(body, 0.7), LAYER_H - 1)
    return s


SLOT_SPARE = 4   # px of opening beside the cart (2 each side; owner 2026-11-22: every slot snug, like the Switch)


def slot_spare(sid) -> int:
    """Px of opening beside the cart for this console's bay: SLOT_SPARE, or its own "spare" (the Switch's
    card slot fits snugly, owner 2026-11-22). shelf_fx fits the dropping cart to the opening minus this."""
    return CONSOLE_BARS.get(sid, {}).get("spare", SLOT_SPARE)


def slot_for(cart_w: float, spare: int = SLOT_SPARE) -> int:
    """The opening for a cart `cart_w` px wide on the shelf: its width as it drops in (70%,
    shelf_fx._cart_focus) plus `spare` (handheld units), in 4 px steps (fewer bars to build). Real pixels."""
    return int(round((cart_w * 0.7 + P(spare)) / 4) * 4)


def fitted_width(sid: str, cart_w: float | None = None):
    """The opening's width (owner, 2026-11-20: "make the insert slot closer in size to the
    cartridge", then "make the slot size variable in case we use the real cartridge images"):
    from the cart actually going in (`cart_w`: its picture's width on the shelf, so a Skraper
    cart photo gets its own fit), else from this system's own cart. None if unknown."""
    spare = slot_spare(sid)
    if cart_w:
        return slot_for(cart_w, spare)
    from .art import media_size
    from .systems import PC_EMU_SYSTEMS, SYSTEMS
    from .ui import box_height
    media = next((s.media for s in list(SYSTEMS) + list(PC_EMU_SYSTEMS) if s.id == sid), None)
    if media is None:
        return None
    return slot_for(media_size(media, box_height(media))[0], spare)


# slot-loading drives without a door: the click shows as the disc goes in, not as it comes out (owner, 2026-11-23)
FLASH_IN_ONLY = ("wii", "wiiu", "ps3")

BAR_CACHE = 96   # bars kept, the last used ones (each opening width is its own bar; the slide passes through many). Each keeps only its
#                  middle (Bar), about 0.1 MB
_inks: dict = {}   # a chosen colour's text (console_colours.ink)
_bases: dict = {}  # system -> its plastic with the moulded details, before the opening
_faces: dict = {}  # system -> the 3D room's top face without the slot's cut
_ready: dict = {}  # system -> its plastic (the one in _bases) as the screen likes it
_solids: dict = {} # id of a kept picture -> (the picture, nothing in it is see-through)
_made_for = [0]    # goes up when everything is dropped (forget): a warm-up thread's late picture isn't kept then


CHOSEN = [None]    # the theme whose console colours apply (bar_layers sets it)


def spec_of(sid):
    """The console's numbers, in the colour the user chose for it (console_colours.py); None for an unknown one."""
    spec = CONSOLE_BARS.get(sid)
    if spec is None or not getattr(CHOSEN[0], "console_systems", None):
        return spec
    from . import console_colours
    got = console_colours.chosen(CHOSEN[0], sid)
    return spec if got is None else dict(spec, body=got[0], finish=got[1], own=got)


def _sized_spec(spec, width):
    """The console's numbers with its opening `width` (real px) wide; `spec` itself when no width is given."""
    if width and spec["entry"][0] == "rect":   # (the entry's numbers are handheld units: width back from real px)
        spec = dict(spec, entry=("rect", width if scale.S == 1 else width / scale.S, spec["entry"][2]))
    elif width and spec["entry"][0] == "bowl":  # a smaller well (bowl_width): width and depth together, round as before
        k = (width if scale.S == 1 else width / scale.S) / spec["entry"][1]
        w_, d_ = spec["entry"][1] * k, spec["entry"][2] * k
        if scale.S == 1:                        # px() hands handheld units through as they are: whole pixels there
            w_, d_ = int(round(w_)), int(round(d_))
        spec = dict(spec, entry=("bowl", w_, d_))
    return spec


def _base_key(sid, own, W):
    bkey = sid if W == 720 and scale.S == 1 else (sid, W, scale.S)
    return (bkey, own) if own else bkey


def _make_base(sid, spec, bkey, W):
    """The plastic with its moulded details (grain + details: the slow part, once per system), kept in _bases."""
    got = _bases.get(bkey)
    if got is None:
        made_for = (_made_for[0], scale.S)
        rect = _entry_rect(spec, W)
        got = _body_layer(spec, W)
        _ops(got, spec["body"], rect, [op for op in DESIGNS.get(sid, ()) if op[0] != "collar"],
             W if scale.S == 1 else W / scale.S)
        if made_for == (_made_for[0], scale.S):
            got = _bases.setdefault(bkey, got)
            _solid(got)
    return got


def _make_face(body, bkey, W):
    """The 3D room's top face without the slot, once per system, kept in _faces."""
    got = _faces.get(bkey)
    if got is None:
        made_for = (_made_for[0], scale.S)
        got = _top_face(body, W)
        if made_for == (_made_for[0], scale.S):
            got = _faces.setdefault(bkey, got)
            _solid(_face_only(got))
    return got


def _for_screen(store: dict, key):
    """The kept picture in the screen's own format (drawing thread only: a warm-up thread leaves this to it)."""
    pic = store[key]
    if pygame.display.get_surface() and _ready.get((id(store), key)) is not pic:
        solid = _solid(pic if store is _bases else _face_only(pic))
        pic = store[key] = _ready[(id(store), key)] = pic.convert_alpha()
        shown = pic if store is _bases else _face_only(pic)
        _solids[id(shown)] = (shown, solid)
    return pic


def forget() -> None:
    """Every bar is made again when needed (a new screen)."""
    _made_for[0] += 1
    for d in (_console_bars, _bases, _inks, _faces, _ready, _solids):
        d.clear()


def _ink_of(bkey):
    if bkey not in _inks:
        from . import console_colours
        _inks[bkey] = console_colours.ink(_bases[bkey])
    return _inks[bkey]


def _solid(pic) -> bool:
    """Nothing in the kept picture is see-through (looked at once)."""
    got = _solids.get(id(pic))
    if got is None or got[0] is not pic:
        if len(_solids) > 256:
            _solids.clear()
        w, h = pic.get_size()
        got = _solids[id(pic)] = (pic, pygame.mask.from_surface(pic, 254).count() == w * h)
    return got[1]


def _part(pic, rect, solid: bool):
    """A part of a kept picture (no copy). A solid one is copied onto the screen instead of blended: the same pixels, much quicker."""
    out = pic.subsurface(rect)
    if solid:
        out.set_alpha(None)
    return out


class Bar(dict):
    """One console's bar with one width of opening. Only the middle, round the opening, is made for the width: the plastic left and right
    of it is the console's one kept picture. (Every width had its own four pictures of the whole bar, all drawn anew in each frame of the
    opening's slide: 0.8 ms a frame on the PC, 2026-12-22.)
    As a dict: "h" (its height), "notch", "text"..., and "back" / "front" / "plugged" / "top" as whole pictures, put together only when
    something asks for them (the editors). The screen gets parts()."""

    def __init__(self, sid, spec, base, face, W: int):
        self.sid, self.spec, self.base, self.face, self.W = sid, spec, base, face, W
        self.collar = [op for op in DESIGNS.get(sid, ()) if op[0] == "collar"]
        beside = P(max([op[1] for op in self.collar], default=0)) + P(4)       # the collar and the rim round the opening
        width = _entry_rect(spec, W).w
        self.pw = min(W, width + 2 * beside)
        self.x0 = W // 2 - self.pw // 2                     # so the opening drawn centred on the middle is where the whole bar's is
        self.rect = _entry_rect(spec, self.pw)
        self.solid = _solid(base)
        self._middles: dict = {}
        self._parts: dict = {}
        super().__init__(h=base.get_height(), notch=width)

    def __missing__(self, name):
        if name not in ("back", "front", "plugged", "shut", "top") or name == "top" and self.face is None:
            raise KeyError(name)
        whole = (self.face if name == "top" else self.base).copy()
        whole.fill((0, 0, 0, 0), (self.x0, 0, self.pw, whole.get_height()))
        middle = self.middle(name).copy()
        middle.set_alpha(None)
        whole.blit(middle, (self.x0, 0))
        self[name] = whole
        return whole

    def middle(self, name):
        got = self._middles.get(name)
        if got is None:
            got = self._middles[name] = getattr(self, "_" + name)()
        return got

    def parts(self, name) -> list:
        """[(picture, x, y in the layer)] of a layer; they never overlap."""
        got = self._parts.get(name)
        if got is None:
            pic = self.face if name == "top" else self.base
            y = P(TOP_SEAM) if name == "top" else 0
            h, x1 = pic.get_height() - y, self.x0 + self.pw
            solid = self.solid if name != "top" else _solid(_face_only(self.face))
            got = []
            if y:                                           # the soft shadow on the wall above the face, all along
                got.append((pic.subsurface((0, 0, self.W, y)), 0, 0))
            middle = self.middle(name)
            if self.x0 > 0:
                got.append((_part(pic, (0, y, self.x0, h), solid), 0, y))
            got.append((_part(middle, (0, y, self.pw, h), solid and name in ("top", "back")), self.x0, y))
            if x1 < self.W:
                got.append((_part(pic, (x1, y, self.W - x1, h), solid), x1, y))
            self._parts[name] = got
        return got

    # -- the middles -------------------------------------------------------------------------------------------------------------
    def _plastic(self):
        s = self._middles.get("plastic")
        if s is None:
            s = self.base.subsurface((self.x0, 0, self.pw, self["h"]))
            if self.collar:
                s = s.copy()
                _ops(s, self.spec["body"], self.rect, self.collar)              # fits the opening
            self._middles["plastic"] = s
        return s

    def _front(self):
        spec, body, rect = self.spec, self.spec["body"], self.rect
        front = self._plastic().copy()
        _draw_entry(front, spec, (0, 0, 0, 0))                          # cut the entry out
        _draw_rim(front, spec, (*_shade(body, 0.4), 255))
        pygame.draw.line(front, _shade(body, 1.5), (rect.left + P(6), rect.bottom + P(1)),
                         (rect.right - P(6), rect.bottom + P(1)), P(1))
        return front

    def _back(self):
        spec, body, rect = self.spec, self.spec["body"], self.rect
        inside = pygame.Surface(rect.size, pygame.SRCALPHA)             # the inside
        inside.blit(_vgrad(rect.w, rect.h, _shade(body, 0.12), _shade(body, 0.32)), (0, 0))
        if spec["entry"][0] == "bowl":                                  # a disc well with its spindle
            pygame.draw.circle(inside, (120, 120, 128), (rect.w // 2, rect.h - P(8)), P(7))
            pygame.draw.circle(inside, (60, 60, 66), (rect.w // 2, rect.h - P(8)), P(3))
        else:                                                           # a cart slot's connector
            pygame.draw.rect(inside, (34, 34, 38), (P(16), rect.h - P(9), rect.w - P(32), P(7)), border_radius=P(2))
            for x in range(P(22), rect.w - P(22), P(6)):
                pygame.draw.line(inside, (196, 164, 70), (x, rect.h - P(8)), (x, rect.h - P(4)), P(2))
        inside.blit(_entry_mask(spec), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        back = self._plastic().copy()
        back.blit(inside, rect)
        return back

    def _plugged(self):
        spec, body, rect = self.spec, self.spec["body"], self.rect
        cover = pygame.Surface(rect.size, pygame.SRCALPHA)              # the bay closed: a flush
        tone = _shade(body, 0.95)                                       # sliding cover with a light
        cover.blit(_vgrad(rect.w, rect.h, _shade(tone, 1.08), _shade(tone, 0.88)), (0, 0))
        pygame.draw.line(cover, _shade(body, 1.35), (P(6), P(2)), (rect.w - P(6), P(2)), P(1))
        lx, ly = rect.w - P(22), rect.h // 2 + P(1)
        pygame.draw.circle(cover, _shade(body, 0.5), (lx, ly), P(5))
        pygame.draw.circle(cover, (255, 196, 120), (lx, ly), P(3))
        pygame.draw.circle(cover, (255, 236, 200), (lx - P(1), ly - P(1)), P(1))
        cover.blit(_entry_mask(spec), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        plugged = self.middle("front").copy()
        plugged.blit(cover, rect)
        _draw_rim(plugged, spec, (*_shade(body, 0.4), 255))
        return plugged

    def _shut(self):
        from . import slot_door
        return slot_door.shut_middle(self)

    def _top(self):
        s = self.face.subsurface((self.x0, 0, self.pw, self.face.get_height())).copy()
        _top_cut(s, self.spec["body"], self.rect)
        return s


def _face_only(face):
    """The top face without the soft shadow above it (kept, so _solid looks at it once)."""
    got = _ready.get(("face", id(face)))
    if got is None or got[0] is not face:
        y = P(TOP_SEAM)
        got = _ready[("face", id(face))] = (face, face.subsurface((0, y, face.get_width(), face.get_height() - y)))
    return got[1]


def _console_layers(sid: str, width: int | None = None, W: int = 720, room: bool = False):
    """`width`: the opening's width; `W`: the whole bar's (the canvas width); both real pixels. `room`: the 3D room's bar, a solid
    block with a lit top face (its "top" layer, _top_face / _top_cut)."""
    spec = _bay_spec(sid) if sid in BAY_STYLES else spec_of(sid)
    own = spec.get("own") if spec else None                         # a colour the user chose
    key = (sid, width) if W == 720 and scale.S == 1 else (sid, width, W, scale.S)
    if own:
        key += own
    if room:
        key += ("room",)
    layers = _console_bars.pop(key, None)
    if layers is not None:
        _console_bars[key] = layers                                 # the last used stay
        return layers
    if spec is None:
        return None
    spec = _sized_spec(spec, width)
    body = spec["body"]
    bkey = _base_key(sid, own, W)
    face = None
    _make_base(sid, spec, bkey, W)
    if room:
        _make_face(body, bkey, W)
        face = _for_screen(_faces, bkey)
    layers = Bar(sid, spec, _for_screen(_bases, bkey), face, W)
    layers["text"] = spec.get("text", LIGHT_TEXT if sum(body) < 380 else DARK_TEXT)
    if own:
        layers["text"], layers["battery"] = _ink_of(bkey)
    if "text_mid" in spec:
        layers["text_mid"] = P(spec["text_mid"])
    _console_bars[key] = layers
    while len(_console_bars) > BAR_CACHE:
        _console_bars.pop(next(iter(_console_bars)))
    return layers


TOP_H = 12          # the 3D look's bar: its top face, seen from a little above (owner 2026-12-21, mock-up B6)
TOP_SEAM = 6        # the soft shadow it throws on the wall behind, above the face


def top_h(theme) -> int:
    """How much higher the bar reaches (its top face, the 3D look), real px."""
    return P(TOP_H) if _room(theme) else 0


def _room(theme) -> bool:
    got = getattr(theme, "room", None)
    return bool(got()) if callable(got) else False


def _top_face(body, W: int) -> pygame.Surface:
    """The top face over the whole width: lit plastic, darker where it meets the wall, and above it the face's soft shadow on the wall."""
    seam, th = P(TOP_SEAM), P(TOP_H)
    s = pygame.Surface((W, seam + th), pygame.SRCALPHA)
    for y in range(seam):
        pygame.draw.line(s, (0, 0, 0, int(70 * ((y + 1) / seam) ** 2)), (0, y), (W, y))
    s.blit(_vgrad(W, th, _shade(body, 1.0), _shade(body, 1.55)), (0, seam))
    _hline(s, _shade(body, 0.55), seam)                                   # the back edge against the wall
    glow = pygame.Surface((max(1, W // 8), max(1, th)), pygame.SRCALPHA)  # a soft sheen left of the middle
    pygame.draw.ellipse(glow, (255, 255, 255, 40), (glow.get_width() * .1, 0, glow.get_width() * .5, th))
    s.blit(pygame.transform.smoothscale(pygame.transform.smoothscale(glow, (max(1, W // 40), max(1, th // 3))), (W, th)), (0, seam))
    return s


def _top_cut(s, body, rect) -> None:
    """The slot cut straight down into the top face `s` at the opening's width (its edges carry on from the front opening's, with a lit
    left bevel, a shaded right one and a lit far edge)."""
    seam, th = P(TOP_SEAM), P(TOP_H)
    l, r = rect.left, rect.right - 1
    cut = pygame.Rect(l, seam + P(2), r - l + 1, th - P(2))
    s.fill((*_shade(body, 0.10), 255), cut)
    s.blit(_vgrad(cut.w, cut.h, _shade(body, 0.10), _shade(body, 0.22)), cut.topleft)
    pygame.draw.line(s, _shade(body, 1.45), (l, seam + P(1)), (r, seam + P(1)), max(1, P(1)))   # the cut's far edge, lit
    pygame.draw.line(s, _shade(body, 1.35), (l, seam + P(1)), (l, seam + th - 1), max(1, P(1)))  # its left bevel, lit
    pygame.draw.line(s, _shade(body, 0.55), (r, seam + P(1)), (r, seam + th - 1), max(1, P(1)))  # its right one, in shade


def _top(body, rect, W: int) -> pygame.Surface:
    """The whole top face with the slot `rect` in it, as one picture."""
    s = _top_face(body, W)
    _top_cut(s, body, rect)
    return s


# -- choosing and drawing -----------------------------------------------------------

ZOOM = [1.0]      # the Games size in use (Renderer._live_cart_w sets it): below Normal a disc drive's well shrinks with it


def bowl_width(sid: str) -> int:
    """A disc drive's well in real pixels: its own width, times the Games size below Normal (owner, 2026-11-25:
    "capped at Normal upwards"), in 4 px steps like a slot."""
    full = P(CONSOLE_BARS[sid]["entry"][1])
    z = min(1.0, ZOOM[0])
    return full if z >= 1.0 else int(round(full * z / 4) * 4)


def bar_layers(theme, system_id=None, cart_w=None, slot_w=None, W: int = 720):
    """The layered bar for this theme and the system on screen, or None for the
    single drawn bar (charcoal, navy...). `cart_w`: the width of the cart picture about to
    go in, so the opening fits it (see fitted_width). `slot_w`: the opening's width right now,
    while it slides from one cart's size to the next (Renderer.slot_width)."""
    got = _which_layers(theme, system_id, cart_w, slot_w)
    return None if got is None else _console_layers(got[0], got[1], W, _room(theme))


def _which_layers(theme, system_id=None, cart_w=None, slot_w=None):
    """(the bar's system or bay style, the opening's width or None) that bar_layers draws; None = the single drawn bar."""
    CHOSEN[0] = theme
    style = OLD_STYLES.get(theme.bar_style, theme.bar_style)
    if slot_w and style in ("system",) + tuple(BAY_STYLES):
        sid = style if style in BAY_STYLES else (system_id if system_id in CONSOLE_BARS else "bay_dark")
        spec = _bay_spec(sid) if sid in BAY_STYLES else CONSOLE_BARS[sid]
        if spec["entry"][0] == "rect":
            return sid, int(round(slot_w / 2) * 2)
    if style in BAY_STYLES:
        return style, slot_for(cart_w) if cart_w else None
    if style == "system":
        sid = system_id if system_id in CONSOLE_BARS else "bay_dark"
        if sid in CONSOLE_BARS and CONSOLE_BARS[sid]["entry"][0] == "rect":
            return sid, fitted_width(sid, cart_w)
        if sid in BAY_STYLES and cart_w:
            return sid, slot_for(cart_w)
        if sid in CONSOLE_BARS and CONSOLE_BARS[sid]["entry"][0] == "bowl" and ZOOM[0] < 1.0:
            return sid, bowl_width(sid)
        return sid, None
    return None


def bar_kind(theme, system_id=None) -> str:
    """"bay" (one colour), "console" (the system's colour) or "drawn" (one plain bar)."""
    if bar_layers(theme, system_id) is None:
        return "drawn"
    style = OLD_STYLES.get(theme.bar_style, theme.bar_style)
    return "bay" if style in BAY_STYLES or system_id not in CONSOLE_BARS else "console"


def bar_height(theme, system_id=None) -> int:
    return P(BAR_H if _which_layers(theme, system_id) is None else LAYER_H)      # (nothing is built to know it)


def bar_notch(theme, system_id=None, cart_w=None) -> int:
    layers = bar_layers(theme, system_id, cart_w)
    return layers["notch"] if layers else P(DRAWN_NOTCH)


def drawn_bar(renderer, theme, w: int):
    """The single drawn bar (charcoal, navy...), kept on the renderer. Its plastic grain
    is drawn pixel by pixel: about a third of a second on the RG SP, so build it early."""
    colour = theme.bar()
    key = (w, tuple(colour), scale.S)
    if renderer._bar_cache.get("key") != key:
        surf = bar_surface(w, colour)
        renderer._bar_cache = {"key": key, "surf": surf.convert_alpha() if pygame.display.get_surface() else surf}
    return renderer._bar_cache["surf"]


def _drawn_top(renderer, theme, w: int):
    """The drawn bar's top face in the 3D look, kept beside it."""
    drawn_bar(renderer, theme, w)
    kept = renderer._bar_cache
    if "top" not in kept:
        s = _top(theme.bar(), pygame.Rect((w - P(DRAWN_NOTCH)) // 2, 0, P(DRAWN_NOTCH), 1), w)
        kept["top"] = s.convert_alpha() if pygame.display.get_surface() else s
    return kept["top"]


def warm_steps(renderer, theme, w: int, sid) -> list:
    """warm_up(renderer, theme, w, [sid]) as small pieces, one per still frame (App._warm_tick): the opening's size, the
    plastic (grain + details), its text colour (a chosen colour's ink), then the rest of the bar. SP 4, 2026-12-19: one
    console's whole bar was 145-270 ms in one frame. The same pictures as warm_up: each piece only fills a cache sooner."""
    state = {}

    def size():
        state["which"] = _which_layers(theme, sid)

    def base():
        which = state.get("which")
        if which is None:
            return
        CHOSEN[0] = theme
        spec = _bay_spec(which[0]) if which[0] in BAY_STYLES else spec_of(which[0])
        if spec is None:
            return
        own = spec.get("own")
        state["bkey"] = (_base_key(which[0], own, w), own)
        _make_base(which[0], _sized_spec(spec, which[1]), state["bkey"][0], w)
        if _room(theme):
            _make_face(spec["body"], state["bkey"][0], w)

    def ink():
        if state.get("bkey") and state["bkey"][1]:
            _ink_of(state["bkey"][0])

    return [size, base, ink, lambda: warm_up(renderer, theme, w, [sid])]


def warm_ahead(theme, w: int, system_ids):
    """Every console's plastic, top face and text colour made on a thread of its own, in this order (a start, a return from a game): the
    warm-up's one piece per still frame came too late for a user who goes through the systems at once (owner, 2026-12-22). The rest of a
    bar takes no time worth a head start. Returns the thread."""
    made_for = _made_for[0]

    def run():
        from .background_work import Breather
        breathe = Breather(stopped=lambda: _made_for[0] != made_for)
        for sid in system_ids:
            for step in warm_steps(None, theme, w, sid)[:3]:           # (the last piece belongs to the drawing thread)
                if _made_for[0] != made_for:
                    return
                try:
                    step()
                except Exception:  # noqa: BLE001 - a head start only
                    log.exception("bar of %s not made ahead", sid)
                    break
                breathe()

    t = threading.Thread(target=run, name="bar-prep", daemon=True)
    t.start()
    return t


def warm_up(renderer, theme, w: int, system_ids) -> None:
    """Build every bar these systems may show, so the first insert doesn't pause."""
    for sid in system_ids:
        bar_layers(theme, sid, W=w)
    if bar_layers(theme, None) is None or any(bar_layers(theme, s) is None for s in system_ids):
        drawn_bar(renderer, theme, w)
        if _room(theme):
            _drawn_top(renderer, theme, w)


def _blits(layers, name: str, x: int, y: int, alpha: float | None = None) -> list:
    """A layer's parts as the memo draws them; `alpha` 0..1 while a bottom cross-fades."""
    a = None if alpha is None else max(0, min(255, int(255 * alpha)))
    return [(pic, (x + px_, y + py_), a) for pic, px_, py_ in layers.parts(name)]


# -- the memo: a bar half drawn again over the same pixels is put back in one copy ------------------------------------

MEMO = [os.environ.get("CARTSHELF_BAR_CACHE", "") != "off"]    # "off": every frame blends the layers, as before
HALO_ALPHA = 110


class Memo:
    """One half of the bar as last drawn: the pictures it blitted (in order, where, at what alpha), the pixels under
    them before, and the pixels after. Drawn again with the same pictures at the same places over the same pixels, the
    result can only be the same pixels: they are put back in one plain copy instead of blending every layer again.
    (Owner-approved 2026-12-04, the second change from the SP frame-parts measurement: the bar's two halves were 4-6.6 ms
    of every shelf frame on the RG SP, though on most of those frames they hadn't changed.)

    Exact by its making, so nothing needs to tell it about a change: a new clock minute, battery level, charging, a
    theme, a console colour, the text size, the Games size or the opening's width all give other pictures (each
    picture is compared by identity: the memo holds the ones it used, so their ids can't be taken by new ones); a cart in
    the slot, the background, desk stickers, a video behind, anything drawn under the bar shows in the pixels under it;
    a clip on the canvas is part of the key.
    Only a half drawn over a canvas without per-pixel alpha is kept (the shelf's canvas, the RG SP's screen).
    While the pictures are others in every frame (the opening slides) nothing is kept: nothing could be put back."""
    __slots__ = ("key", "rect", "under", "out", "hits", "drawn", "changes")

    def __init__(self):
        self.key = self.rect = self.under = self.out = None
        self.hits = self.drawn = self.changes = 0

    def draw(self, c, blits, keep: bool = True) -> bool:
        """Blit `blits` [(picture, (x, y), alpha or None)] onto c in order, or put back the same result. True = put back."""
        if isinstance(c, gpu_layers.Layers):               # the graphics chip lays them on: nothing to compare with
            if keep:
                gpu_layers.flat(c, "back" if self is BACK else "front", blits, _blit_all)
            else:
                _blit_all(c, blits)
            return False
        rect = _reach(c, blits) if keep and MEMO[0] and not c.get_flags() & pygame.SRCALPHA else None
        if rect is None:
            self.key = self.under = self.out = None
            _blit_all(c, blits)
            return False
        key = (tuple(blits), tuple(c.get_clip()))          # (a clip drawn under keeps part of the bar out)
        self.changes = self.changes + 1 if key != self.key else 0
        if self.changes > 2:                               # the third new one in a row
            _blit_all(c, blits)
            self.key, self.under, self.out = key, None, None
            self.drawn += 1
            return False
        under = _pixels(c, rect)
        if self.out is not None and rect == self.rect and under == self.under and key == self.key:
            c.blit(self.out, rect.topleft)
            self.hits += 1
            return True
        _blit_all(c, blits)
        self.key, self.rect, self.under, self.out = key, rect, under, c.subsurface(rect).copy()
        self.drawn += 1
        return False


BACK, FRONT = Memo(), Memo()


def _reach(c, blits):
    """The part of c the blits touch, or None."""
    area = None
    for s, at, _ in blits:
        r = pygame.Rect(at, s.get_size())
        area = r if area is None else area.union(r)
    if area is None:
        return None
    area = pygame.Rect(0, area.y, c.get_width(), area.h).clip(c.get_rect())      # whole rows: _pixels' quick way
    return area if area.w > 0 and area.h > 0 else None


def _pixels(c, rect) -> bytes:
    """The canvas's pixels in `rect`, to compare. The bar's whole rows (x 0, the canvas's width): a plain copy of that
    part of the canvas's memory (0.1 ms where converting them pixel by pixel took about as long as blending the bar)."""
    if rect.x == 0 and rect.w == c.get_width():
        pitch = c.get_pitch()
        buf = c.get_buffer()                   # (the canvas stays locked while this is held: dropped before drawing)
        try:
            with memoryview(buf) as m:
                return m[rect.y * pitch:rect.bottom * pitch].tobytes()
        finally:
            del buf
    return pygame.image.tobytes(c.subsurface(rect), "RGB")


def _blit_all(c, blits) -> None:
    if isinstance(c, gpu_layers.Layers):
        for s, at, alpha in blits:
            c.blit(s, at, None, 0, alpha)
        return
    faded: dict = {}
    for s, at, alpha in blits:
        if alpha is not None:                  # (a text's halo: a copy at that alpha, made once per half)
            k = (id(s), alpha)
            if k not in faded:
                faded[k] = s.copy()
                faded[k].set_alpha(alpha)
            s = faded[k]
        c.blit(s, at)


def _old_layer(c, theme, fade_from, cart_w, name: str, y_off: int) -> list:
    """While the bottom cross-fades (Renderer.bottom): the old console's layer under the new one."""
    old_sid, _, old_w = fade_from[:3]
    layers = bar_layers(theme, old_sid, cart_w, old_w, c.get_width())
    if layers:
        return _blits(layers, name, 0, c.get_height() - layers["h"] + y_off)
    return []


def _mix(c, old, new, name: str, k: float, y: int, old_name: str | None = None) -> None:
    """`k` of the way from the old console's layer to the new one's, onto c. An even mix, see-through parts too: laid over each other the
    old one's edges, its shut door and its top face stay whole to the end and then are gone at once (owner, 2026-12-23)."""
    from .gpu_layers import Layers
    a = max(0, min(255, round(255 * k)))
    pics = [(b.face if name == "top" else b.base) for b in (old, new)]
    w, h = pics[0].get_size()
    if name != "top" and old.solid and new.solid:                   # left and right of the openings nothing shows through
        x0 = min(old.x0, new.x0)
        x1 = max(old.x0 + old.pw, new.x0 + new.pw)
    else:
        x0, x1 = 0, w
    for x, n in ((0, x0), (x1, w - x1)):
        if n > 0:
            c.blit(_part(pics[0], (x, 0, n, h), True), (x, y))
            over = pics[1].subsurface((x, 0, n, h))
            over.set_alpha(a)
            c.blit(over, (x, y))
    both = []
    for bar, pic, part, share in ((old, pics[0], old_name or name, 255 - a), (new, pics[1], name, a)):
        s = pygame.Surface((x1 - x0, h), pygame.SRCALPHA)
        s.blit(_part(pic, (x0, 0, x1 - x0, h), True), (0, 0))
        s.blit(_part(bar.middle(part), (0, 0, bar.pw, h), True), (bar.x0 - x0, 0))
        s = s.premul_alpha()
        s.fill((share, share, share, share), special_flags=pygame.BLEND_RGBA_MULT)
        both.append(s)
    both[0].blit(both[1], (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
    c.blit(both[0], (x0, y), special_flags=pygame.BLEND_PREMULTIPLIED)


def _mixed(c, theme, fade_from, layers, cart_w):
    """The old console's layers when the change is an even mix (Renderer._fade_from's fourth value), else None."""
    if not fade_from or len(fade_from) < 4 or layers is None or isinstance(c, gpu_layers.Layers):
        return None
    old = bar_layers(theme, fade_from[0], cart_w, fade_from[2], c.get_width())
    return old if old is not None and (old.face is None) == (layers.face is None) and old["h"] == layers["h"] else None


def _between(a, b, k: float) -> tuple:
    k = round(k * 8) / 8                                            # (few steps: each colour of the clock is a kept picture)
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


def draw_bar_back(c, theme, y_off: int = 0, system_id=None, cart_w=None, slot_w=None, fade_from=None, door=None, renderer=None) -> None:
    """The inside of the entry: drawn before the games. `fade_from` = (old system id, fade, its opening
    width) while the bottom changes to another console's (Renderer._fade_from)."""
    layers = bar_layers(theme, system_id, cart_w, slot_w, c.get_width())
    old = _mixed(c, theme, fade_from, layers, cart_w)
    blits = _old_layer(c, theme, fade_from, cart_w, "back", y_off) if fade_from and old is None else []
    if old is not None:
        y = c.get_height() - layers["h"] + y_off
        if layers.face is not None:
            _mix(c, old, layers, "top", fade_from[1], y - layers.face.get_height())
        _mix(c, old, layers, "back", fade_from[1], y)
        if door is not None:
            from . import slot_door
            blits += slot_door.back_blits(c, layers, system_id, door, y_off)
    elif layers:
        y = c.get_height() - layers["h"] + y_off
        if layers.face is not None:                  # the 3D look: the bar's top face, behind a cart going in
            blits += _blits(layers, "top", 0, y - layers.face.get_height())
        if fade_from:
            blits += _blits(layers, "back", 0, y, fade_from[1])
        elif layers.solid:                           # the front half covers all but the middle: only that is drawn
            blits += [b for b in _blits(layers, "back", 0, y) if b[1][0] == layers.x0]
        else:
            blits += _blits(layers, "back", 0, y)
        if door is not None:
            from . import slot_door
            blits += slot_door.back_blits(c, layers, system_id, door, y_off)
    elif renderer is not None and _room(theme):      # charcoal, navy, ...: the drawn bar's
        top = _drawn_top(renderer, theme, c.get_width())
        blits.append((top, (0, c.get_height() - P(BAR_H) - top.get_height() + y_off), None))
    BACK.draw(c, blits, keep=not fade_from)          # (a cross-fade's faded copies are new each frame)


def draw_bar_front(c, renderer, theme, level, charging, y_off: int = 0,
                   closed: bool = False, flash: float = 0.0, system_id=None, quiet: bool = False,
                   cart_w=None, slot_w=None, fade_from=None, door=None, doors=False) -> None:
    """The bar itself (in front of a cart going in), then battery and clock. `door`: the slot's (slot_door.state); `doors`: this build shows them."""
    w, h = c.get_size()
    layers = bar_layers(theme, system_id, cart_w, slot_w, w)
    blits: list = []
    if layers:
        name = ("front" if door[1] > 0 else "shut") if door is not None else "plugged" if closed else "front"
        bar_h, notch, light = layers["h"], layers["notch"], layers["text"]
        old = _mixed(c, theme, fade_from, layers, cart_w)
        if old is not None:
            from . import slot_door
            _mix(c, old, layers, name, fade_from[1], h - bar_h + y_off, "shut" if doors and fade_from[0] in slot_door.KIND else "front")
            light = _between(old["text"], light, fade_from[1])
        else:
            if fade_from:
                blits += _old_layer(c, theme, fade_from, cart_w, name if not doors else "shut", y_off)
            blits += _blits(layers, name, 0, h - bar_h + y_off, fade_from[1] if fade_from else None)
        if door is not None and door[1] > 0:
            from . import slot_door
            blits += slot_door.front_blits(c, layers, system_id, door, y_off)
        text_mid = layers.get("text_mid")
        if old is not None and (text_mid or old.get("text_mid")):
            here, there = (b.get("text_mid") or bar_h // 2 + P(4) for b in (layers, old))
            text_mid = round(there + (here - there) * fade_from[1])
    else:
        bar_h, notch, light = P(BAR_H), P(DRAWN_NOTCH), LIGHT_TEXT
        blits.append((drawn_bar(renderer, theme, w), (0, h - bar_h + y_off), None))
        text_mid = None
    glowing = flash > 0 and door is None
    if glowing:  # the click as a cart seats: a thin glow along the entry's edge
        glow = pygame.Surface((notch + P(24), P(10)), pygame.SRCALPHA)
        pygame.draw.ellipse(glow, (255, 244, 205, int(90 * flash)), glow.get_rect())
        pygame.draw.line(glow, (255, 250, 230, int(200 * flash)), (P(12), P(5)), (notch + P(12), P(5)), P(2))
        blits.append((glow, (w // 2 - glow.get_width() // 2, h - bar_h + y_off - P(2)), None))
    from .art import text
    mid = h - bar_h + (text_mid if text_mid else bar_h // 2 + P(4)) + y_off
    # a soft outline in the opposite colour keeps text readable on any plastic
    halo = (0, 0, 0) if sum(light) > 380 else (255, 255, 255)
    if layers and old is not None:
        halo = _between(*((0, 0, 0) if sum(b["text"]) > 380 else (255, 255, 255) for b in (old, layers)), fade_from[1])

    def outlined(size, words, at):
        back = text(size, words, halo)
        for dx, dy in ((1, 1), (-1, 0), (1, 0), (0, -1)):
            blits.append((back, (at[0] + P(dx), at[1] + P(dy)), HALO_ALPHA))
        blits.append((text(size, words, light), at, None))

    if not quiet:   # (quiet: a cart going in / coming out: just the slot, like slot)
        # owner, 2026-11-21 (layout B): the clock always bottom LEFT, the battery bottom right, on
        # every screen, with or without the bar, so the clock never jumps between pages
        clock = text(P(22), renderer.clock_text(), light)
        outlined(P(22), renderer.clock_text(), (P(18), mid - clock.get_height() // 2))
        if level is not None:
            txt = text(P(22), f"{level}%", light)
            x = w - P(18) - txt.get_width()
            outlined(P(22), f"{level}%", (x, mid - txt.get_height() // 2))
            # owner 2026-11-22: four segments, the lightning bolt inside while charging (battery_icon.py)
            from .battery_icon import icon as battery_icon
            bat = battery_icon(level, charging, light, layers.get("battery") if layers else None)
            blits.append((bat, (x - P(8) - bat.get_width(), mid - bat.get_height() // 2), None))
    FRONT.draw(c, blits, keep=not fade_from and not glowing)    # (their faded copies / glow are new each frame)
