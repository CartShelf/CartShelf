"""Fits a piece of game art into a cart's label area.

Scraped art comes in every shape (box fronts, screenshots, cart scans), while
label areas are fixed per cart. Steps, in order:

0. A photo of the physical cart (from Knulli's scraper) is trimmed to the cart
   and cut down to its label, using the label position measured on our own
   cart picture of the same system: the label sits in the same place on every
   real cart of a system.
1. PICO-8 cart pictures (always 160 x 205) are cut to their 128 x 128 label.
2. The white system strip down the left of GBA / DS box art is cut off.
3. Plain borders (black bars, white margins) are trimmed.
4. If the art's shape is close to the label's, it is cropped to fill it,
   keeping more of the top (where titles usually are) than the bottom.
   If the shapes differ a lot, it is cropped only part of the way and the rest
   is shown whole, over a blurred, darkened copy of itself, so titles and
   characters at the edges are not cut away.

Never crop off the logo / title (owner, 2026-11-22, "art for every label shape"): without a known logo box a picture
is cut at most SAFE_CROP_RATIO (1.1x), the rest shown whole on the blurred copy. With the Scrape Helper's logo box
(LogoBox, from shapes/<system>/<id>/logo.json) it may be cut up to MAX_CROP_RATIO (1.3x), the window moved so the box
stays whole (logo_window); a box that can't fit gives the uncut fit.
"""
from __future__ import annotations

import math
import os

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale

WHOLE = "whole"        # cart_label value: a real label scan, shown whole at its own shape
EXACT = "exact"        # cart_label value: art already cut to the label's shape (alt art): just resize
PAPER = (236, 230, 216)  # the blank label paper around a scan whose shape differs
MAX_CROP_RATIO = 1.3   # with a logo box: crop up to this shape mismatch, keeping the box whole
SAFE_CROP_RATIO = 1.1  # without one: crop at most this much, the rest whole on a blurred copy (never cut a title)
TOP_BIAS = 0.3         # where a vertical crop is anchored: 0 = keep the top, 0.5 = centre
STRIP_SYSTEMS = {"gba": 0.12, "nds": 0.095}  # left strip width as a share of the box art


def to_rgba(img: pygame.Surface) -> pygame.Surface:
    """A 32-bit copy (8-bit PNGs can't be smooth-scaled)."""
    out = pygame.Surface(img.get_size(), pygame.SRCALPHA)
    out.blit(img, (0, 0))
    return out


def _lum(c) -> float:
    return 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]


def pico8_label(img: pygame.Surface) -> pygame.Surface | None:
    """The label square of a PICO-8 cart picture: the 160 x 205 cart file itself,
    or the 468 x 640-style scraped cart render (label at fixed proportions)."""
    w, h = img.get_size()
    if (w, h) == (160, 205):
        return img.subsurface((16, 24, 128, 128)).copy()
    if 0.72 <= w / h <= 0.76:
        return img.subsurface((int(w * 0.098), int(h * 0.075), int(w * 0.804), int(h * 0.65))).copy()
    return None


# Box fronts for these systems always carry a system-name strip down the left
# edge, and come in a known shape; screenshots and cart scans have other shapes.
BOX_SHAPES = {"gba": (0.92, 1.08), "nds": (1.04, 1.22)}


def cut_system_strip(img: pygame.Surface, system_id: str) -> pygame.Surface:
    share = STRIP_SYSTEMS.get(system_id)
    if not share:
        return img
    w, h = img.get_size()
    lo, hi = BOX_SHAPES[system_id]
    if not lo <= w / h <= hi:
        return img
    cut = int(w * share)
    return img.subsurface((cut, 0, w - cut, h))


# US Genesis label scans (owner, 2026-12-05: "can the label be cropped to hide the genesis logo behind the cartshelf one?")
# carry the label's own red "GENESIS" strip down the left: a tall red band with the white word in it, ending in a solid red
# edge where the picture starts. CartShelf's cart draws its own red strip there, so the scan's is cut off. Found, never a
# fixed share: EU / JP Mega Drive labels and early US ones (the black grid) have no band and stay as they are. Unsure = no cut.
GENESIS_STRIP = ("megadrive", "genesis")
GENESIS_KEY = "|gs1"       # part of these systems' label cache key (key_salt): a new rule here redraws only their labels
_SW = 120                  # the scan is looked at this wide (one row of pixels a column, ~2 ms on the SP)
_BAND = (0.06, 0.20)       # the band's width as a share of the label: narrower or wider is no band
_EDGE = 3                  # columns of solid red at its right end (the strip's border)


def _red(c) -> bool:
    r, g, b = c[0], c[1], c[2]
    return r >= 70 and g <= 0.55 * r and b <= 0.55 * r and abs(g - b) <= 0.25 * r     # red, dark red (worn): not orange


def _text(c) -> bool:
    r, g, b = c[0], c[1], c[2]
    return min(r, g, b) >= 120 and max(r, g, b) - min(r, g, b) <= 60                  # the white (or worn grey) letters


def _pink(c) -> bool:
    r, g, b = c[0], c[1], c[2]
    return r >= 130 and r >= max(g, b) + 30 and abs(g - b) <= 0.2 * r                 # letters' edges blended into red


def genesis_strip(img: pygame.Surface) -> int:
    """How many pixels wide the scan's red GENESIS strip is at its left edge, or 0 (no strip, or not sure)."""
    w, h = img.get_size()
    if w < 60 or h < 60 or not 0.8 <= w / h <= 1.6:
        return 0
    sh = max(12, round(h * _SW / w))
    s = pygame.transform.smoothscale(to_rgba(img), (_SW, sh))
    rows = range(round(sh * 0.06), round(sh * 0.94))
    third = len(rows) // 3
    most = round(_SW * _BAND[1]) + 4
    red, band, text, top, low = [], [], [], [], []
    for x in range(most):
        px = [s.get_at((x, y)) for y in rows]
        is_band = [_red(c) or _text(c) or _pink(c) for c in px]
        n = len(px)
        red.append(sum(map(_red, px)) / n)
        band.append(sum(is_band) / n)
        text.append(sum(map(_text, px)) / n)
        top.append(sum(is_band[:third]) / third)
        low.append(sum(is_band[-third:]) / third)
    lo = round(_SW * _BAND[0])
    for end in range(lo, round(_SW * _BAND[1]) + 1):        # the band is columns [0, end): solid red, then the picture
        if red[end] >= 0.6 or any(red[x] < 0.6 for x in range(end - _EDGE, end)):
            continue
        after = sum(band[end + 1:end + 4]) / 3
        if after > 0.5:                                       # no clear change to the picture: not a strip's edge
            continue
        span = range(0, end)
        if (sum(band[x] for x in span) / end < 0.75 or min(band[x] for x in span) < 0.4
                or sum(top[x] for x in span) / end < 0.7 or sum(low[x] for x in span) / end < 0.7):
            return 0                                          # not tall and nearly solid from top to bottom
        if sum(text[x] for x in span) / end < 0.04:
            return 0                                          # red, but no letters in it: a red picture, left alone
        return min(w // 4, math.ceil((end + 1) * w / _SW))   # (the column where it changes goes too)
    return 0


def cut_genesis_strip(img: pygame.Surface, system_id: str) -> pygame.Surface:
    """A Genesis label scan without its own red GENESIS strip (see genesis_strip); anything else as it was."""
    if system_id not in GENESIS_STRIP:
        return img
    cut = genesis_strip(img)
    if not cut:
        return img
    w, h = img.get_size()
    return img.subsurface((cut, 0, w - cut, h))


def key_salt(system_id: str) -> str:
    """Added to the label cache key (art.ArtCache.cache_path): only these systems' labels are drawn again."""
    return GENESIS_KEY if system_id in GENESIS_STRIP else ""


def trim_borders(img: pygame.Surface, tol: int = 16, limit: float = 0.2) -> pygame.Surface:
    """Remove plain-coloured edges (letterbox bars, scan margins)."""
    w, h = img.get_size()
    if w < 16 or h < 16:
        return img

    def plain(points, ref):
        for p in points:
            c = img.get_at(p)
            if max(abs(c[0] - ref[0]), abs(c[1] - ref[1]), abs(c[2] - ref[2])) > tol:
                return False
        return True

    xs = range(0, w, max(1, w // 24))
    ys = range(0, h, max(1, h // 24))
    top, bottom, left, right = 0, h - 1, 0, w - 1
    ref = img.get_at((w // 2, 0))
    while top < h * limit and plain([(x, top) for x in xs], ref):
        top += 1
    ref = img.get_at((w // 2, h - 1))
    while bottom > h * (1 - limit) and plain([(x, bottom) for x in xs], ref):
        bottom -= 1
    ref = img.get_at((0, h // 2))
    while left < w * limit and plain([(left, y) for y in ys], ref):
        left += 1
    ref = img.get_at((w - 1, h // 2))
    while right > w * (1 - limit) and plain([(right, y) for y in ys], ref):
        right -= 1
    if (top, bottom, left, right) == (0, h - 1, 0, w - 1):
        return img
    return img.subsurface((left, top, right - left + 1, bottom - top + 1))


def _crop_to(img: pygame.Surface, aspect: float) -> pygame.Surface:
    """Largest area of `aspect` (w / h), centred sideways, top-biased vertically. A window on `img`, no copy (only read by the callers):
    copying a full-size picture on a label thread keeps Python's lock, and the frame being shown waits for it (2026-12-22)."""
    w, h = img.get_size()
    if w / h > aspect:          # too wide: trim the sides equally
        cw = max(1, round(h * aspect))
        return img.subsurface(((w - cw) // 2, 0, cw, h))
    ch = max(1, round(w / aspect))  # too tall: keep more of the top
    return img.subsurface((0, int((h - ch) * TOP_BIAS), w, ch))


def _blurred(img: pygame.Surface, size) -> pygame.Surface:
    w, h = size
    cover = _crop_to(img, w / h)
    small = pygame.transform.smoothscale(cover, (max(1, w // 12), max(1, h // 12)))
    out = pygame.transform.smoothscale(small, (w, h))
    out.fill((120, 120, 128), special_flags=pygame.BLEND_RGB_MULT)
    return out


def crop_cart_photo(img: pygame.Surface, label_rect) -> pygame.Surface:
    """Cut a cart photo down to its label. label_rect = (x, y, w, h) fractions of the cart."""
    box = img.get_bounding_rect(min_alpha=20)        # transparent surroundings
    if box.w and box.h:
        img = img.subsurface(box).copy()
    img = trim_borders(img, tol=22, limit=0.3)        # white / grey photo background
    w, h = img.get_size()
    fx, fy, fw, fh = label_rect
    x, y = int(fx * w), int(fy * h)
    cw, ch = max(1, min(w - x, int(fw * w))), max(1, min(h - y, int(fh * h)))
    return img.subsurface((x, y, cw, ch)).copy()


def open_corners(img: pygame.Surface, share: float = 0.12, tol: int = 60) -> pygame.Surface:
    """Some label scans have a dark notch in a corner: the real label's cut corner (DS),
    scanned on a dark backing. Owner, 2026-11-20: "if the dark corner is part of it can we
    reveal it more?" A corner whose colour differs from the label edge next to it is made
    see-through (flood within a small box, soft edge), so the cart's plastic shows there."""
    w, h = img.get_size()
    box = max(2, int(min(w, h) * share))
    if min(w, h) <= int(box * 1.5):
        return img             # too small for the corner samples (a 1x1 to 3x3 odd file): nothing to open, never an IndexError
    out = None

    def diff(a, b):
        return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])
    for cx, cy, dx, dy in ((0, 0, 1, 1), (w - 1, 0, -1, 1), (0, h - 1, 1, -1), (w - 1, h - 1, -1, -1)):
        c0 = img.get_at((cx, cy))
        inset = max(2, box // 8)   # past any thin scan line along the edge
        e1 = img.get_at((cx + dx * int(box * 1.5), cy + dy * inset))
        e2 = img.get_at((cx + dx * inset, cy + dy * int(box * 1.5)))
        if diff(e1, e2) > tol * 2 or diff(c0, e1) <= tol * 1.5 or diff(c0, e2) <= tol * 1.5:
            continue   # no notch here
        if out is None:
            out = img.convert_alpha() if pygame.display.get_surface() else img.copy()
        seen, todo, cut = set(), [(cx, cy)], set()
        while todo:
            x, y = todo.pop()
            if (x, y) in seen or not (0 <= x < w and 0 <= y < h):
                continue
            if abs(x - cx) > box or abs(y - cy) > box:
                continue
            seen.add((x, y))
            if diff(img.get_at((x, y)), c0) > tol:
                continue
            cut.add((x, y))
            todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
        for x, y in cut:
            out.set_at((x, y), (0, 0, 0, 0))
        # the soft edge: darker pixels next to the cut fade out by how dark they are
        light = sum(e1[:3])
        for x, y in cut:
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if q in cut or not (0 <= q[0] < w and 0 <= q[1] < h):
                    continue
                c = out.get_at(q)
                k = max(0.0, min(1.0, (sum(c[:3]) - sum(c0[:3])) / max(1, light - sum(c0[:3]))))
                out.set_at(q, (c.r, c.g, c.b, int(c.a * k)))
    return out or img


def whole_label(img: pygame.Surface, w: int, h: int) -> pygame.Surface:
    """A scan of a real label, never cropped or stretched (2026-11-20, owner: the new
    carts' label areas don't all match real label shapes): scaled to fit, centred on
    plain label paper. Nearly the same shape (within 8%): it fills the area."""
    img = trim_borders(open_corners(img), tol=12, limit=0.08)
    iw, ih = img.get_size()
    want, have = w / h, iw / ih
    if max(want / have, have / want) <= 1.08:
        return pygame.transform.smoothscale(img, (w, h))
    k = min(w / iw, h / ih)
    sw, sh = max(1, round(iw * k)), max(1, round(ih * k))
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.fill((*PAPER, 255))
    out.blit(pygame.transform.smoothscale(img, (sw, sh)), ((w - sw) // 2, (h - sh) // 2))
    return out


class LogoBox(tuple):
    """cart_label value: (x0, y0, x1, y1) of the logo in the picture's own pixels (the Scrape Helper's logo.json)."""
    def __new__(cls, box):
        return super().__new__(cls, tuple(int(v) for v in box))

    def __repr__(self):            # part of the label cache key (ArtCache.cache_path)
        return "LogoBox(%d,%d,%d,%d)" % self


class Compose(tuple):
    """cart_label value: draw the game's logo over its hero art (owner, 2026-11-22, "logo over background"). Holds
    the logo file and its modified time (a new logo redraws the label: it is part of the label cache key) and
    whether the label is a disc's (the logo goes in the band above the hole)."""
    def __new__(cls, logo, disc: bool = False, blur: bool = False):
        try:
            stamp = os.stat(logo).st_mtime_ns
        except OSError:
            stamp = 0
        return super().__new__(cls, (str(logo), stamp, bool(disc), bool(blur)))

    @property
    def logo(self) -> str:
        return self[0]

    @property
    def disc(self) -> bool:
        return self[2]

    @property
    def blur(self) -> bool:
        """The hero is the game's BOX ART (logo_label.py's herobox): drawn blurred and dimmed under the logo."""
        return len(self) > 3 and self[3]

    def __repr__(self):
        return "Compose(%r,%d,%d%s)" % (self[0], self[1], self[2], ",b" if self.blur else "")


LOGO_ROOM = (0.08, 0.19, 0.84, 0.62)       # x, y, w, h of the label the logo may use (centred, never cut)
DISC_LOGO_ROOM = (0.25, 0.14, 0.50, 0.20)  # on a disc: the band above the centre hole, clear of the rim (helper)


BOX_GROUND = (120, 215)   # of 255: how bright the blurred box art stays under a light / a dark logo (SP 4 2026-12-19:
                          # one dark level made Final Fantasy Tactics Advance's dark lettering unreadable)


def box_ground(box: pygame.Surface, w: int, h: int, system_id: str = "", level: int = BOX_GROUND[0]) -> pygame.Surface:
    """The logo label's ground (logo_label.py): the box art without its system strip and borders, blurred, dimmed."""
    img = trim_borders(cut_system_strip(to_rgba(box), system_id))
    cover = _crop_to(img, w / h)
    small = pygame.transform.smoothscale(cover, (max(1, w // 12), max(1, h // 12)))
    out = pygame.transform.smoothscale(small, (w, h))
    out.fill((level, level, level), special_flags=pygame.BLEND_RGB_MULT)
    return out


def compose(hero: pygame.Surface, logo: pygame.Surface, w: int, h: int, disc: bool = False,
            blur: bool = False, system_id: str = "") -> pygame.Surface:
    """The hero art cropped to fill the label (it has no title to lose), the logo scaled whole into its room,
    centred, over a soft shadow. `blur`: the hero is box art (the logo label): blurred and dimmed first."""
    logo = to_rgba(logo)
    box = logo.get_bounding_rect(min_alpha=8)
    if blur:      # a light logo on dimmed art, a dark one on brighter art
        light = box.w >= 2 and box.h >= 2 and _mean_lum(logo.subsurface(box)) > LIGHT_LOGO
        out = box_ground(hero, w, h, system_id, BOX_GROUND[0] if light else BOX_GROUND[1])
    else:
        out = pygame.transform.smoothscale(_crop_to(to_rgba(hero), w / h), (w, h))
    if box.w < 2 or box.h < 2:
        return out
    logo = logo.subsurface(box)
    rx, ry, rw, rh = DISC_LOGO_ROOM if disc else LOGO_ROOM
    room = pygame.Rect(round(rx * w), round(ry * h), max(1, round(rw * w)), max(1, round(rh * h)))
    k = min(room.w / box.w, room.h / box.h)
    size = (max(1, round(box.w * k)), max(1, round(box.h * k)))
    mark = pygame.transform.smoothscale(logo, size)
    at = (room.x + (room.w - size[0]) // 2, room.y + (room.h - size[1]) // 2)
    if _light(mark):   # a light logo (Cult of the Lamb) gets a soft dark ellipse behind it, so it reads on any art
        pad = (size[0] // 8 + 2, size[1] // 3 + 2)
        glow = pygame.Surface((size[0] + 2 * pad[0], size[1] + 2 * pad[1]), pygame.SRCALPHA)
        pygame.draw.ellipse(glow, (0, 0, 0, 110), glow.get_rect().inflate(-pad[0], -pad[1]))
        small = pygame.transform.smoothscale(glow, (max(1, glow.get_width() // 8), max(1, glow.get_height() // 8)))
        out.blit(pygame.transform.smoothscale(small, glow.get_size()), (at[0] - pad[0], at[1] - pad[1]))
    shadow = mark.copy()
    shadow.fill((0, 0, 0, 150), special_flags=pygame.BLEND_RGBA_MULT)      # black, the logo's shape, softer
    small = pygame.transform.smoothscale(shadow, (max(1, size[0] // 6), max(1, size[1] // 6)))
    shadow = pygame.transform.smoothscale(small, size)
    off = max(1, h // 90)
    out.blit(shadow, (at[0] + off, at[1] + off))
    out.blit(mark, at)
    return out


LIGHT_LOGO = 140   # mean brightness (0-255) of a logo's drawn pixels above which it counts as light (logo label)


def _mean_lum(mark: pygame.Surface) -> float:
    """Mean brightness where the logo is drawn (16 x 16 grid, transparent parts ignored); 255 when nothing is."""
    w, h = mark.get_size()
    total = n = 0
    for j in range(16):
        for i in range(16):
            r, g, b, a = mark.get_at((i * (w - 1) // 15, j * (h - 1) // 15))
            if a > 128:
                total += _lum((r, g, b))
                n += 1
    return total / n if n else 255.0


def _light(mark: pygame.Surface) -> bool:
    """Mostly light where the logo is drawn (sampled on a 16 x 16 grid, transparent parts ignored)."""
    w, h = mark.get_size()
    total = n = 0
    for j in range(16):
        for i in range(16):
            r, g, b, a = mark.get_at((i * (w - 1) // 15, j * (h - 1) // 15))
            if a > 128:
                total += _lum((r, g, b))
                n += 1
    return n > 0 and total / n > 170


def logo_window(size, want: float, box):
    """The largest `want`-shaped (w / h) part of a `size` picture that holds `box` whole, placed as close to the usual
    crop (centred sideways, top-biased) as the box allows, as (x, y, w, h); None if the box can't fit."""
    iw, ih = size
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= iw and 0 <= y0 < y1 <= ih):
        return None
    if iw / ih > want:                          # too wide: a band of the full height
        cw = max(1, round(ih * want))
        if x1 - x0 > cw:
            return None
        x = min(max((iw - cw) // 2, x1 - cw), x0)
        return (max(0, min(x, iw - cw)), 0, cw, ih)
    ch = max(1, round(iw / want))               # too tall: a band of the full width
    if y1 - y0 > ch:
        return None
    y = min(max(int((ih - ch) * TOP_BIAS), y1 - ch), y0)
    return (0, max(0, min(y, ih - ch)), iw, ch)


def mismatch(size, want: float) -> float:
    """How far a picture's shape is from `want` (1 = the same, 2 = twice as wide or tall)."""
    have = size[0] / size[1]
    return max(want / have, have / want)


class Icon(tuple):
    """cart_label value: a program's icon, always whole and never stretched, on plain paper (owner, 2026-11-23). `ring`:
    a disc's (hub, rim) as fractions of the label's width: there the icon goes above the hub (variant A); else none."""
    def __new__(cls, ring=None):
        return super().__new__(cls, tuple(float(v) for v in ring) if ring else ())

    def __repr__(self):            # part of the label cache key (ArtCache.cache_path)
        return "Icon(%s)" % ",".join("%.4f" % v for v in self)


ICON_PAPER = (30, 32, 40)    # the label paper behind an icon
ICON_PAD = 0.08              # empty space round it, as a share of the label's shorter side
ICON_GAP = 0.012             # on a disc: space to the hub and the rim, as a share of the label's width
ICON_LIKE = 1.25             # a user's own picture counts as an icon up to this much off square


def _seen(img: pygame.Surface) -> pygame.Surface:
    """`img` without its see-through edges."""
    box = img.get_bounding_rect(min_alpha=8)
    return img.subsurface(box) if box.w and box.h else img


def icon_like(img: pygame.Surface) -> bool:
    """Near-square with see-through corners (at least three): an icon, not a photo or a cover."""
    img = to_rgba(img)
    w, h = img.get_size()
    if min(w, h) < 2 or mismatch(_seen(img).get_size(), 1.0) > ICON_LIKE:
        return False
    corners = ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))
    return sum(img.get_at(c)[3] < 32 for c in corners) >= 3


def icon_room(w: int, h: int, aspect: float, ring=()) -> pygame.Rect:
    """Where an icon `aspect` wide to tall goes on a w x h label: the largest box of its own shape that fits whole."""
    if not ring:
        pad = round(min(w, h) * ICON_PAD)
        tall = min((w - 2 * pad) / aspect, h - 2 * pad)
        box = pygame.Rect(0, 0, max(1, round(tall * aspect)), max(1, round(tall)))
        box.center = (w // 2, h // 2)
        return box
    hub, rim = ring
    y0, r = (hub + ICON_GAP) * w, (rim - ICON_GAP) * w        # its foot's distance from the middle; its corners' limit
    # (aspect * t / 2)^2 + (y0 + t)^2 = r^2: the tallest t whose top corners stay inside the rim
    a = aspect * aspect / 4 + 1
    tall = (-y0 + math.sqrt(max(0.0, y0 * y0 - a * (y0 * y0 - r * r)))) / a
    box = pygame.Rect(0, 0, max(1, int(tall * aspect)), max(1, int(tall)))
    box.midbottom = (w // 2, int(h / 2 - y0))
    return box


def fit_icon(img: pygame.Surface, w: int, h: int, ring=()) -> pygame.Surface:
    """A program's icon on a w x h label (see Icon)."""
    img = _seen(to_rgba(img))
    box = icon_room(w, h, img.get_width() / img.get_height(), ring)
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.fill((*ICON_PAPER, 255))
    out.blit(pygame.transform.smoothscale(img, box.size), box.topleft)
    return out


class Program(tuple):
    """cart_label value: a program's own picture (PC, pc/custom.py) on a cart other than the Deck (owner's pick C, 2026-11-24). Until then its Deck label
    was cropped: the title of a wide picture was cut off, a disc's hub covered it. Holds the picture itself, its time and size (part of the label cache
    key), the label's width at the handheld's size (`wide`: the size rule is the same at every Games size) and a disc's ring (see Icon)."""
    def __new__(cls, raw, wide: int, ring=None):
        try:
            st = os.stat(raw)
            stamp = (st.st_mtime_ns, st.st_size)
        except OSError:
            stamp = (0, 0)
        return super().__new__(cls, (str(raw), *stamp, int(wide), *(float(v) for v in ring or ())))

    @property
    def raw(self) -> str:
        return self[0]

    @property
    def wide(self) -> int:
        return self[3]

    @property
    def ring(self) -> tuple:
        return self[4:]

    def __repr__(self):            # part of the label cache key
        return "Program(%r,%d,%d,%d%s)" % (*self[:4], "".join(",%.4f" % v for v in self.ring))


PROGRAM_CROP = 1.35          # a picture this near the label's shape fills it (a thin strip is cut); else it shows whole
PROGRAM_TALL = 1.25          # a cover at least this much taller than wide is as it was on a disc: its Deck label, the hub over its middle (owner)
PROGRAM_WIDE = 1.25          # a picture at most this much wider than high, and not tall, is whole on a disc, as large as the circle takes, the hub over its middle (owner's B, 2026-11-25)
PROGRAM_MOST = 2.0           # never more than this much larger than its own pixels (on the handheld's cart)
LIGHT_PAPER = (226, 222, 210)           # behind a dark see-through logo


def see_through(img: pygame.Surface) -> bool:
    """A logo or a cut-out, not a picture with edges: an eighth of it or more is clear."""
    w, h = img.get_size()
    n = sum(img.get_at((int((x + .5) * w / 24), int((y + .5) * h / 24)))[3] < 128 for x in range(24) for y in range(24))
    return n * 8 >= 24 * 24


def _ground(img: pygame.Surface, w: int, h: int, clear: bool) -> pygame.Surface:
    """What lies behind a picture that doesn't fill its label: its own colours, darker downwards; plain paper behind a logo."""
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    if clear:
        total = n = 0
        iw, ih = img.get_size()
        for y in range(24):
            for x in range(24):
                c = img.get_at((int((x + .5) * iw / 24), int((y + .5) * ih / 24)))
                if c[3] > 128:
                    total, n = total + _lum(c), n + 1
        out.fill((*(LIGHT_PAPER if n and total / n < 80 else ICON_PAPER), 255))
        return out
    r, g, b = pygame.transform.average_color(img)[:3]
    for y in range(h):
        t = 0.95 - 0.40 * y / max(1, h - 1)
        out.fill((round(r * t), round(g * t), round(b * t), 255), (0, y, w, 1))
    return out


def tall_on_disc(img: pygame.Surface, w: int, h: int, spec: Program) -> bool:
    """A tall cover on a disc (owner, 2026-11-24: above the hub it was tiny). Not a logo, nor one too small to be made that large: those as fit_program."""
    if not spec.ring:
        return False
    img = _seen(to_rgba(img))
    iw, ih = img.get_size()
    return ih >= iw * PROGRAM_TALL and h / ih <= PROGRAM_MOST * w / max(1, spec.wide) and not see_through(img)


def fit_program(img: pygame.Surface, w: int, h: int, spec: Program) -> pygame.Surface:
    """A program's own picture on a w x h label (see Program)."""
    img = _seen(to_rgba(img))
    iw, ih = img.get_size()
    clear = see_through(img)
    most = PROGRAM_MOST * w / max(1, spec.wide)                     # (a label drawn larger: the same look)
    if not spec.ring and not clear and mismatch((iw, ih), w / h) <= PROGRAM_CROP and max(w / iw, h / ih) <= most:
        return pygame.transform.smoothscale(_crop_to(img, w / h), (w, h))
    out = _ground(img, w, h, clear)
    round_k = 2 * spec.ring[1] * w / math.hypot(iw, ih) if spec.ring else 0.0         # its corners at the rim
    if spec.ring and not clear and iw <= ih * PROGRAM_WIDE and round_k <= most:
        box = pygame.Rect(0, 0, max(1, int(iw * round_k)), max(1, int(ih * round_k)))
        box.center = (w // 2, h // 2)
        out.blit(pygame.transform.smoothscale(img, box.size), box.topleft)
        return out
    if spec.ring or clear:
        box = icon_room(w, h, iw / ih, spec.ring)
    else:                                                           # over the whole width (or height)
        k = min(w / iw, h / ih)
        box = pygame.Rect(0, 0, max(1, round(iw * k)), max(1, round(ih * k)))
        box.center = (w // 2, h // 2)
    if box.w > iw * most:
        at = box.center if not spec.ring else box.midbottom
        box = pygame.Rect(0, 0, max(1, round(iw * most)), max(1, round(ih * most)))
        if spec.ring:
            box.midbottom = at
        else:
            box.center = at
    out.blit(pygame.transform.smoothscale(img, box.size), box.topleft)
    return out


class Cover(tuple):
    """(x, y, w, h) fractions: the cover in the window of a whole-cart picture. Only that part is used, fitted like box
    art (never cut tighter)."""


# Ports cartridges made by the older port cart maker: a 600x900 shell with the cover in the window (62, 84, 476, 700)
PORT_COVER = Cover((62 / 600, 84 / 900, 476 / 600, 700 / 900))


def fit(img: pygame.Surface, w: int, h: int, system_id: str = "",
        cart_label=None) -> pygame.Surface:
    """`cart_label`: when img is a photo of the cart, where its label is (fractions); a LogoBox: where the logo is."""
    if isinstance(cart_label, Icon):
        return fit_icon(img, w, h, cart_label)
    if isinstance(cart_label, Program):
        return fit_program(img, w, h, cart_label)
    img = to_rgba(img)
    if isinstance(cart_label, Cover):
        iw, ih = img.get_size()
        x, y, cw, ch = cart_label
        img = img.subsurface((round(x * iw), round(y * ih), max(1, round(cw * iw)), max(1, round(ch * ih))))
        cart_label = None
    if isinstance(cart_label, LogoBox):
        if mismatch(img.get_size(), w / h) <= MAX_CROP_RATIO:
            win = logo_window(img.get_size(), w / h, cart_label)
            if win is not None:   # the box is in the picture's own pixels: no trimming first
                return pygame.transform.smoothscale(img.subsurface(win), (w, h))
        cart_label = None
    if cart_label == EXACT:
        return pygame.transform.smoothscale(_crop_to(img, w / h), (w, h))
    if cart_label == WHOLE:
        if system_id == "pico8":   # a PICO-8 cart picture (the .p8.png itself): just its screenshot
            label = pico8_label(img)
            if label is not None:
                return pygame.transform.smoothscale(label, (w, h))
        return whole_label(cut_genesis_strip(img, system_id), w, h)
    if cart_label:
        return pygame.transform.smoothscale(_crop_to(crop_cart_photo(img, cart_label), w / h), (w, h))
    if system_id == "pico8":
        label = pico8_label(img)
        if label is not None:  # already the exact label: fit all of it, never crop
            return pygame.transform.smoothscale(label, (w, h))
    img = cut_system_strip(img, system_id)
    img = trim_borders(img)
    iw, ih = img.get_size()
    want, have = w / h, iw / ih
    ratio = max(want / have, have / want)
    if ratio <= SAFE_CROP_RATIO:
        return pygame.transform.smoothscale(_crop_to(img, want), (w, h))
    # crop part of the way (never more than is safe for a title), then show the rest whole on a blurred copy
    partial = have / SAFE_CROP_RATIO if have > want else have * SAFE_CROP_RATIO
    img = _crop_to(img, partial)
    iw, ih = img.get_size()
    k = min(w / iw, h / ih)
    sw, sh = max(1, round(iw * k)), max(1, round(ih * k))
    out = _blurred(img, (w, h))
    out.blit(pygame.transform.smoothscale(img, (sw, sh)), ((w - sw) // 2, (h - sh) // 2))
    return out
