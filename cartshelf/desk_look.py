"""Desk stickers and the Desk Editor's look (2026-11-22, the owner's design choices; the editor's
workings are in desk.py, built by the features session).

Stickers (owner chose "die-cut vinyl", then "Calm"): CartShelf's own pixel art with a thin cream
die-cut border, colours calmed (HSV saturation x0.65, value x0.82), a light shadow. The five approved stickers:
heart, star5 (a symmetric star drawn for stickers), rocket, ghost (lavender-grey so it doesn't
merge with the border), alien (our own: round green head, antennae). Nothing copied from slot or
any game.

Editor (owner chose A "free placement"): the whole desk (the carts step aside), the stickers, a
dashed cream ring round the selected / held sticker, a sticker sheet of five tiles along the
bottom, a header card (logo, "Desk Editor", a line of help) and key hints on a dark strip.

Posters (owner, 2026-11-25; poster.py, poster_look.py): placements named "poster:..." are drawn by poster_look (flat, no
shadow); the sheet's sixth tile, a little pinned picture, opens the poster picker along the bottom (Rotating, then the
games with art; the header names the one chosen).
"""
from __future__ import annotations

import colorsys
import math

import pygame

from . import badges, logo, own_stickers, pointer, poster, poster_look, scale, window_light
from . import menu_look as ml
from .art import text
from .scale import px as P

SIZE = 64                   # sticker art size (px) before its border
SAT, VAL = 0.65, 0.82       # "Calm"
BORDER, BORDER_W = (232, 226, 212), 3
SHADOW_ALPHA = 50

# sticker-only pixel art (the badge icons are reused for heart / rocket / ghost)
EXTRA = {
    "star5": [".....#.....", "....###....", "....###....", "...#####...", "###########", ".#########.",
              "..#######..", "..#######..", ".####.####.", ".###...###.", ".#.......#."],
    "alien": [".#.......#.", "..#.....#..", "..#######..", ".#########.", "##KK###KK##", "##KK###KK##",
              "###########", ".#########.", ".###KKK###.", "..#######..", "...#####..."],
}
DARK = {"K": (44, 44, 54)}
# name -> (art rows, base colour)
STICKERS = ["heart", "star5", "rocket", "ghost", "alien"]
COLOURS = {"heart": (232, 84, 96), "star5": (244, 196, 64), "rocket": (90, 140, 220),
           "ghost": (176, 170, 214), "alien": (120, 200, 110)}
NAMES = {"heart": "Heart", "star5": "Star", "rocket": "Rocket", "ghost": "Ghost", "alien": "Alien", "window": window_light.TITLE}

_cache: dict = {}


def _keep(key, make):
    surf = _cache.get(key)
    if surf is None:
        if len(_cache) > 120:
            _cache.clear()
        surf = _cache[key] = make()
    return surf


def clear() -> None:
    _cache.clear()


def _warm_sticker(name) -> None:
    sticker(name)
    _keep(("tile", name, scale.S), lambda n=name: pygame.transform.smoothscale(sticker(n), (P(52), P(52))))


def steps() -> list:
    """warm()'s editor pieces as small steps, one per still frame (App._warm_tick; SP 4 2026-12-19: all in one was 140-179 ms):
    one sticker each, then the logo."""
    return [lambda n=name: _warm_sticker(n) for name in STICKERS] + [lambda: _keep(("logo", scale.S), lambda: logo.draw(0.26))]


def warm(placements=(), every: bool = True) -> None:
    """Build every sticker, the sheet tiles, the logo and the stickers' current
    turns ahead of time (Renderer.warm_up): on the RG SP the Desk Editor's first frame and the first
    shelf frame after a game cost 74-365 ms building them (perf.log 2026-11-22; PC 7.7 ms).
    Everything here is a plain SRCALPHA surface (never converted to the screen's format), so it
    stays valid across the screen being reopened for a game and is NOT cleared then.
    every=False (after a game, the first frame): only the placed stickers' turns; the editor's pieces come later."""
    for step in steps() if every else ():
        step()
    for p in placements or ():
        if poster.is_poster(p.sticker):         # (its picture is opened when it's first drawn)
            continue
        s = placed(p.sticker, getattr(p, "angle", 0), getattr(p, "size", 1.0))
        if s is not None:
            _shadow(s)


def _calm(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb[:3]))
    r, g, b = colorsys.hsv_to_rgb(h, s * SAT, v * VAL)
    return int(r * 255), int(g * 255), int(b * 255)


def _rows(name):
    return EXTRA.get(name) or badges.ICONS.get(name) or badges.ICONS["star"]


def _bordered(art: pygame.Surface) -> pygame.Surface:
    """`art` with the die-cut border round what shows."""
    sil = pygame.mask.from_surface(art).to_surface(setcolor=BORDER, unsetcolor=(0, 0, 0, 0))
    b = P(BORDER_W)
    s = pygame.Surface((art.get_width() + 2 * b, art.get_height() + 2 * b), pygame.SRCALPHA)
    for a in range(0, 360, 15):
        s.blit(sil, (b + round(b * math.cos(math.radians(a))), b + round(b * math.sin(math.radians(a)))))
    s.blit(art, (b, b))
    return s


def art_side() -> int:
    """A built-in sticker's art size (before its border): an own sticker's longest side is fitted to it."""
    n = len(_rows(STICKERS[0]))
    return n * max(2, P(SIZE) // n)


def _own(name: str):
    """(a key part, the picture) of an own sticker; (None, None) when its file is gone or unreadable: skipped quietly."""
    pic = own_stickers.picture(name)
    return (None, None) if pic is None else (id(pic), pic)


LIGHT_EDGE = 0.8            # an own sticker whose rim is at least this share near-white already has its own die-cut edge


def own_edge(pic: pygame.Surface) -> bool:
    """Whether an own sticker's picture already has its own light die-cut edge, so it gets no second border (owner, 2026-12-05: Pebble's
    white outline got an extra one). Its rim (each shown pixel next to a see-through one or the picture's side) is at least LIGHT_EDGE
    near-white: every channel 200 or more. Mask work only: no pixel loop."""
    shows = pygame.mask.from_surface(pic)
    inner = shows
    for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        inner = inner.overlap_mask(shows, d)
    rim = shows.copy()
    rim.erase(inner, (0, 0))
    n = rim.count()
    light = pygame.mask.from_threshold(pic, (228, 228, 228, 255), (29, 29, 29, 255))     # 200..255 in each channel
    return n > 0 and rim.overlap_area(light, (0, 0)) >= LIGHT_EDGE * n


def sticker(name: str) -> pygame.Surface | None:
    """One sticker, unrotated, with its die-cut border. An own sticker (own_stickers.py): its picture
    fitted to a built-in's size with the same border, made once; None when its file is gone. One with its own light edge (own_edge)
    gets no second border: it's fitted to a bordered built-in's whole size instead."""
    if window_light.is_window(name):
        return window_light.picture()
    if own_stickers.is_own(name):
        tag, pic = _own(name)
        if pic is None:
            return None

        def made():
            w, h = pic.get_size()
            edged = own_edge(pic)
            k = (art_side() + (2 * P(BORDER_W) if edged else 0)) / max(w, h)
            art = pygame.transform.smoothscale(pic, (max(1, round(w * k)), max(1, round(h * k))))
            if edged:
                return art
            return _bordered(art)
        return _keep(("sticker", name, tag, scale.S), made)

    def make():
        rows = _rows(name)
        n = len(rows)
        px = max(2, P(SIZE) // n)              # pixel blocks: bigger at the canvas scale (project B)
        art = pygame.Surface((n * px, n * px), pygame.SRCALPHA)
        base = COLOURS.get(name, (200, 200, 200))
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch in " .":
                    continue
                col = DARK.get(ch) or badges.FIXED.get(ch) or base
                pygame.draw.rect(art, _calm(col), (i * px, j * px, px, px))
        return _bordered(art)
    return _keep(("sticker", name, scale.S), make)


def title(name: str) -> str:
    """What the editor's header calls a sticker."""
    return own_stickers.title(name) if own_stickers.is_own(name) else NAMES.get(name, "sticker")


_sized: dict = {}           # stickers at another size, and their shadows: a pinch makes many, so the others' cache never fills with them


def placed(name: str, angle: float, size: float = 1.0, shape: str = "", art: str = "") -> pygame.Surface | None:
    """A sticker turned to its angle (cached per 15 degree step, and per size step); a poster as it is now. None: an own sticker whose
    file is gone (nothing is drawn)."""
    if poster.is_poster(name):
        return poster_look.placed(name, angle, size, shape, art)
    if window_light.is_window(name):             # soft light, never turned
        return window_light.picture(size)
    tag = None
    if own_stickers.is_own(name):
        tag = _own(name)[0]
        if tag is None:
            return None
    step = int(round(angle / 15.0)) * 15 % 360
    if size != 1.0:
        key = (name, tag, step, scale.S, size)
        if key not in _sized:
            if len(_sized) >= 40:
                _sized.clear()
            s = pygame.transform.rotozoom(sticker(name), -step, size)
            _sized[key] = (s, _dark(s))
        return _sized[key][0]
    key = ("placed", name, step, scale.S) if tag is None else ("placed", name, tag, step, scale.S)
    return _keep(key, lambda: pygame.transform.rotozoom(sticker(name), -step, 1.0))


def _dark(surf):
    return pygame.mask.from_surface(surf).to_surface(setcolor=(0, 0, 0, SHADOW_ALPHA), unsetcolor=(0, 0, 0, 0))


def _shadow(surf):
    for s, dark in _sized.values():
        if s is surf:
            return dark
    return _keep(("shadow", id(surf)), lambda: _dark(surf))


def draw_one(c, name, x, y, angle=0.0, size=1.0, shape="", art="") -> pygame.Surface:
    if poster.is_poster(name):                   # its style and chosen picture (poster_look)
        return poster_look.draw_one(c, name, x, y, angle, size, shape, art)
    if window_light.is_window(name):             # light on the wall: no shadow, never turned
        s = window_light.picture(size)
        c.blit(s, (int(x) - s.get_width() // 2, int(y) - s.get_height() // 2))
        return s
    s = placed(name, angle, size)
    if s is None:                                # an own sticker whose file is gone: skipped quietly
        return None
    at = (int(x) - s.get_width() // 2, int(y) - s.get_height() // 2)
    c.blit(_shadow(s), (at[0] + P(2), at[1] + P(2)))
    c.blit(s, at)
    return s


def _dx(c) -> int:
    """Sticker positions are kept in the handheld's 720 px space (desk.py, desk.json); a wider canvas
    (PC build, 852) shows that space centred (2026-11-22), and at the canvas scale (project B) it is P() x."""
    return (c.get_width() - P(720)) // 2


def _at(c, p, lift: int = 0):
    """A placement's position on this canvas (real pixels)."""
    return _dx(c) + P(p.x), P(p.y) - lift


def draw_stickers(c, placements) -> None:
    """Every placed sticker (and poster) on the desk (call right after the desk is drawn). The handheld draws no posters."""
    for p in sorted(placements or (), key=lambda q: not window_light.is_window(q.sticker)):   # the window light under the rest
        if poster.is_poster(p.sticker) and not poster_look.STATE["on"]:
            continue
        if window_light.is_window(p.sticker) and not window_light.ON[0]:   # (the house wall's only)
            continue
        x, y = _at(c, p)
        draw_one(c, p.sticker, x, y, getattr(p, "angle", 0), getattr(p, "size", 1.0),
                 getattr(p, "shape", ""), getattr(p, "art", ""))


_masks: dict = {}


def outline(p):
    """A placement's real shape on the wall for the editor's no-overlap rule (owner 12-21): (mask, top-left) in canvas pixels of the
    720-unit desk space (no canvas offset: the same for all). Only what is solid counts (a record's round edge, a turned poster's
    corners, a sticker's die-cut border); None = nothing to show (an own sticker whose file is gone)."""
    s = placed(p.sticker, getattr(p, "angle", 0), getattr(p, "size", 1.0), getattr(p, "shape", ""),
               getattr(p, "art", ""))
    if s is None:
        return None
    got = _masks.get(id(s))
    if got is None or got[0] is not s:
        if len(_masks) > 64:
            _masks.clear()
        got = _masks[id(s)] = (s, pygame.mask.from_surface(s, 100))
    return got[1], (P(p.x) - s.get_width() // 2, P(p.y) - s.get_height() // 2)


STRIP_SMALLEST = 34      # the "on the wall" strip shrinks its tiles down to this to show every wall item (SP 6 t1: 8 items, the 8th was cut)


def _strip_tile(p, side):
    if poster.is_poster(p.sticker):
        s = poster_look.placed(p.sticker, 0, 1.0, getattr(p, "shape", ""), getattr(p, "art", ""))
        k = min(side / s.get_width(), side / s.get_height())
        return _keep(("striptile", id(s), side), lambda: pygame.transform.smoothscale(
            s, (max(1, round(s.get_width() * k)), max(1, round(s.get_height() * k)))))
    t = _tile(p.sticker)
    return None if t is None else _keep(("striptile", p.sticker, side), lambda: pygame.transform.smoothscale(t, (side, side)))


def _on_wall(c, state) -> None:
    """Along the bottom, what's on the wall left to right (owner 12-21): L / R step through it, so a sticker next to a poster is
    one press away wherever it is."""
    order = state.wall_order() if hasattr(state, "wall_order") else []
    if not order:
        return
    sel = getattr(state, "selected", None)
    at = order.index(sel) if sel in order else 0
    gap = P(6)
    room = c.get_width() - P(40)
    tile = max(P(STRIP_SMALLEST), min(P(58), room // len(order) - gap))     # every item, smaller tiles when there are many
    n = min(len(order), max(1, (room - gap) // (tile + gap)))                   # (only past ~19 items does it slide)
    first = max(0, min(len(order) - n, at - n // 2))
    w, h = n * (tile + gap) + gap, tile + 2 * gap
    panel = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(panel, (18, 19, 26, 225), panel.get_rect(), border_radius=P(12))
    for k in range(n):
        i = order[first + k]
        r = pygame.Rect(gap + k * (tile + gap), gap, tile, tile)
        pygame.draw.rect(panel, ml.CREAM if i == sel else ml.TILE, r, border_radius=P(10))
        pic = _strip_tile(state.placements[i], tile - max(P(6), tile // 4))
        if pic is not None:
            panel.blit(pic, (r.centerx - pic.get_width() // 2, r.centery - pic.get_height() // 2))
    c.blit(panel, ((c.get_width() - w) // 2, c.get_height() - h - P(44)))


BLOCKED = (232, 72, 64)      # the ring of a carried one that can't be put down where it is (over another one)


def _ring(c, x, y, r, held, blocked=False) -> None:
    """A dashed cream ring: solid-ish while held (moving), lighter when only selected; red while it can't be put down there."""
    col = BLOCKED if blocked else ml.CREAM if held else (210, 204, 190)
    width = P(3) if held else P(2)
    for k in range(24):
        if k % 2 == 0:
            pygame.draw.arc(c, col, (x - r, y - r, 2 * r, 2 * r), k * math.pi / 12, (k + 1) * math.pi / 12, width)


HEADER = pygame.Rect(14, 12, 300, 64)      # handheld units; header_rect() = on this canvas


def header_rect() -> pygame.Rect:
    return pygame.Rect(P(HEADER.x), P(HEADER.y), P(HEADER.w), P(HEADER.h))


def _header(c, line: str, faint: bool = False) -> None:
    """The header card; `faint` (a sticker is under it) lets the sticker show through."""
    head = header_rect()
    card = pygame.Surface(head.size, pygame.SRCALPHA)
    pygame.draw.rect(card, (18, 19, 26, 220), card.get_rect(), border_radius=P(14))
    card.blit(_keep(("logo", scale.S), lambda: logo.draw(0.26)), (P(8), P(6)))
    t = text(P(22), "Desk Editor", ml.CREAM)
    card.blit(t, (P(104), P(22) - t.get_height() // 2))
    if line:
        s = text(P(14), line, ml.GREY)
        room = head.w - P(104) - P(12)
        while s.get_width() > room and len(line) > 4:        # a long game name: cut with "..." (it ran off the card)
            line = line[:-2].rstrip()
            s = text(P(14), line + "...", ml.GREY)
        card.blit(s, (P(104), P(44) - s.get_height() // 2))
    if faint:
        card.set_alpha(70)
    c.blit(card, head.topleft)


def _poster_tile() -> pygame.Surface:
    """The sheet's Poster tile: a little picture on cream paper with a red pin (drawn here, no art)."""
    s = pygame.Surface((P(52), P(52)), pygame.SRCALPHA)
    paper = pygame.Rect(P(8), P(4), P(36), P(44))
    pygame.draw.rect(s, poster_look.PAPER, paper)
    inner = paper.inflate(-P(6), -P(6))
    pygame.draw.rect(s, (96, 150, 206), inner)
    pygame.draw.rect(s, (110, 170, 96), (inner.x, inner.centery + P(6), inner.w, inner.bottom - inner.centery - P(6)))
    pygame.draw.circle(s, (244, 196, 64), (inner.centerx + P(6), inner.y + P(9)), P(5))
    pygame.draw.circle(s, poster_look.PIN_DARK, (paper.centerx, paper.y + P(5)), P(4))
    pygame.draw.circle(s, poster_look.PIN, (paper.centerx, paper.y + P(5)), P(3))
    return s


SHEET_SHOWN = 7         # the sheet shows this many tiles round the chosen one (more come with the user's own stickers, 2026-11-28)


def _tile(name: str):
    """A sheet tile's picture: the sticker in a 52-unit square (an own one keeps its shape), or the Poster tile; None: a gone own sticker."""
    if own_stickers.is_own(name):
        tag = _own(name)[0]
        flat = sticker(name)
        if flat is None:
            return None

        def fit():
            w, h = flat.get_size()
            k = P(52) / max(w, h)
            return pygame.transform.smoothscale(flat, (max(1, round(w * k)), max(1, round(h * k))))
        return _keep(("tile", name, tag, scale.S), fit)
    if window_light.is_window(name):
        return window_light.tile(P(52))
    if name not in STICKERS:
        return _keep(("tile", "poster", scale.S), _poster_tile)
    return _keep(("tile", name, scale.S), lambda n=name: pygame.transform.smoothscale(sticker(n), (P(52), P(52))))


def _sheet(c, chosen: int, used, items=None) -> None:
    """The sticker sheet along the bottom: the five tiles, the user's own stickers, the Poster tile; a sticker already on the desk is
    dimmed. Past SHEET_SHOWN tiles, a window of them round the chosen one (as the poster picker)."""
    items = list(items or STICKERS)
    tile, gap = P(76), P(8)
    shown = min(SHEET_SHOWN, len(items))
    first = max(0, min(len(items) - shown, chosen - shown // 2))
    w, h = shown * (tile + gap) + gap, tile + 2 * gap
    panel = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(panel, (18, 19, 26, 230), panel.get_rect(), border_radius=P(14))
    for k in range(shown):
        i = first + k
        name = items[i]
        r = pygame.Rect(gap + k * (tile + gap), gap, tile, tile)
        pygame.draw.rect(panel, ml.CREAM if i == chosen else ml.TILE, r, border_radius=P(12))
        pic = _tile(name)
        if pic is None:
            continue
        if name in used:
            pic = pic.copy()
            pic.set_alpha(90)
        panel.blit(pic, (r.centerx - pic.get_width() // 2, r.centery - pic.get_height() // 2))
    at = ((c.get_width() - w) // 2, c.get_height() - h - P(44))
    c.blit(panel, at)
    for k in range(shown):                             # mouse / touch (pointer.py): a click = choose, again = pick up
        pointer.hit((at[0] + gap + k * (tile + gap), at[1] + gap, tile, tile), "pick", (first + k, chosen, len(items)))


PICK_SHOWN = 7          # the poster picker shows this many tiles round the chosen one


def poster_name(name: str) -> str:
    """What the header calls a poster."""
    if poster.is_rotating(name):
        return "Rotating poster"
    key = poster.game_key(name)
    title = poster_look.STATE["source"].titles.get(key, "") if key else ""
    return f"Poster: {title}" if title else "Poster"


def _picker(c, chosen: int, items) -> None:
    """The poster picker along the bottom: Rotating, then the games with art; a window of tiles round the chosen one."""
    tile, gap = P(76), P(8)
    n = min(PICK_SHOWN, len(items))
    first = max(0, min(len(items) - n, chosen - n // 2))
    w, h = n * (tile + gap) + gap, tile + 2 * gap
    panel = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(panel, (18, 19, 26, 230), panel.get_rect(), border_radius=P(14))
    for k in range(n):
        i = first + k
        r = pygame.Rect(gap + k * (tile + gap), gap, tile, tile)
        pygame.draw.rect(panel, ml.CREAM if i == chosen else ml.TILE, r, border_radius=P(12))
        pic = poster_look.style_tile("frame", P(60)) if items[i] == "game:" else \
            poster_look.style_tile(items[i][len("style:"):], P(60)) if items[i].startswith("style:") else poster_look.tile(items[i], P(60))
        panel.blit(pic, (r.centerx - pic.get_width() // 2, r.centery - pic.get_height() // 2))
    at = ((c.get_width() - w) // 2, c.get_height() - h - P(44))
    c.blit(panel, at)
    for k in range(n):
        pointer.hit((at[0] + gap + k * (tile + gap), at[1] + gap, tile, tile), "pick", (first + k, chosen, len(items)))


def _hints(c, pairs) -> None:
    strip = _keep(("strip", c.get_width(), scale.S), lambda: _strip(c.get_width()))
    c.blit(strip, (0, c.get_height() - P(36)))
    ml.hints(c, pairs, y=c.get_height() - P(18))


def _strip(w):
    s = pygame.Surface((w, P(36)), pygame.SRCALPHA)
    s.fill((14, 15, 20, 210))
    return s


GUIDE = (255, 214, 120)      # the thin line where a moved poster caught on another's top, middle or bottom


def _guides(c, guides) -> None:
    """Thin dashed lines where the held poster is in line with another (desk.Editor._catch), a little past both ends."""
    ox = _dx(c)
    for axis, at, lo, hi in guides:
        dash, gap = P(8), P(5)
        if axis == "h":
            y, a, b = P(at), ox + P(lo) - P(14), ox + P(hi) + P(14)
            for x in range(int(a), int(b), dash + gap):
                pygame.draw.line(c, GUIDE, (x, y), (min(x + dash, b), y), max(1, P(2)))
        else:
            x, a, b = ox + P(at), P(lo) - P(14), P(hi) + P(14)
            for y in range(int(a), int(b), dash + gap):
                pygame.draw.line(c, GUIDE, (x, y), (x, min(y + dash, b)), max(1, P(2)))


def draw_editor(c, state, desk: pygame.Surface | None = None) -> None:
    """The whole Desk Editor screen. `desk` = the desk background (no carts) to draw on."""
    if desk is not None:
        c.blit(desk, (0, 0))
    placements = list(getattr(state, "placements", []) or [])
    sel = getattr(state, "selected", None)
    held = bool(getattr(state, "held", False))
    for i, p in enumerate(placements):
        lift = (i == sel and held) and not poster.is_poster(p.sticker)
        x, y = _at(c, p, P(4) if lift else 0)  # a held sticker lifts a little off the desk (a poster doesn't: drawn lifted it
                                               # looked out of line with the others where it was in line, owner 12-24)
        s = draw_one(c, p.sticker, x, y, getattr(p, "angle", 0), getattr(p, "size", 1.0),
                     getattr(p, "shape", ""), getattr(p, "art", ""))
        if s is None:                          # an own sticker whose file is gone: nothing there to see or click
            continue
        pointer.hit((x - s.get_width() // 2, y - s.get_height() // 2, s.get_width(), s.get_height()), "sticker", i)
        if i == sel:
            blocked = held and hasattr(state, "blocked") and state.blocked()
            refused = getattr(state, "refused", None)
            shake = 0
            if blocked and refused is not None:          # A refused just now: the red ring gives a little shake
                age = state.clock() - refused
                shake = int(P(4) * math.sin(age * 40)) if 0 <= age < 0.3 else 0
            _ring(c, int(x) + shake, int(y), max(s.get_width(), s.get_height()) // 2 + P(8), held, blocked)
    _guides(c, getattr(state, "guides", None) or ())
    no_room = held and hasattr(state, "blocked") and state.blocked()
    used = {p.sticker for p in placements}
    sheet = bool(getattr(state, "sheet", False))
    picking = bool(getattr(state, "picking", False))
    items = getattr(state, "sheet_items", None) or STICKERS
    line = getattr(state, "message", "") or ""
    if not line:
        if picking:
            picks = state.pick_items
            name = picks[min(int(getattr(state, "pick_sel", 0)), len(picks) - 1)]
            line = "Rotating: changes on its own, slowly" if poster.is_rotating(name) else \
                "A game's art: pick the game, then its style" if name == "game:" else \
                f"Poster style: {poster_look.SHAPE_NAMES.get(name[len('style:'):], '')}" if name.startswith("style:") else poster_name(name)
        elif sheet:
            on = items[int(getattr(state, "sheet_sel", 0)) % len(items)]
            line = own_stickers.title(on) if own_stickers.is_own(on) else \
                "Window light: soft light on the wall" if window_light.is_window(on) else \
                ("Poster: a game's art, in a style" if getattr(state, "styles", False) else "Poster: a game's art, or rotating") \
                if on not in STICKERS else "Choose a sticker"
        elif sel is not None and sel < len(placements) and poster.is_poster(placements[sel].sticker):
            name = poster_name(placements[sel].sticker)
            line = f"Moving: {name}" if held else name
        elif sel is not None and sel < len(placements):
            name = title(placements[sel].sticker)
            own = own_stickers.is_own(placements[sel].sticker)    # (an own sticker's name keeps its capitals: "Moving Pebble")
            line = (f"Moving {name}" if own else f"Moving the {name.lower()}") if held else f"{name} selected"
        else:
            line = "Decorate your desk"
    # fade the header while the selected sticker is under it, so it's never hidden
    under = False
    if sel is not None and sel < len(placements):
        x, y = _at(c, placements[sel])
        under = header_rect().inflate(P(40), P(40)).collidepoint(int(x), int(y))
    _header(c, line, faint=under)
    if picking:
        _picker(c, int(getattr(state, "pick_sel", 0)), state.pick_items)
        if getattr(state, "styles", False):
            _hints(c, [("< >", "Choose"), ("A", "Choose a game"), ("B", "Back")])
        else:
            _hints(c, [("< >", "Choose"), ("L R", "Jump"), ("A", "Put up"), ("B", "Back")])
    elif sheet:
        _sheet(c, int(getattr(state, "sheet_sel", 0)) % len(items), used, items)
        _hints(c, [("< >", "Choose"), ("A", "Pick up"), ("B", "Back")])
    elif held and sel is not None and sel < len(placements) and poster.is_poster(placements[sel].sticker):
        style = [("X", "Style")] if getattr(state, "styles", False) and not poster.is_rotating(placements[sel].sticker) else []
        _hints(c, [("D-pad", "Move"), ("L R", "Turn"), ("SELECT", "Straight"), ("L2 R2", "Size"), ("A", "No room here" if no_room else "Put up")] + style
               + [("Y", "Remove")])
    elif held:
        _hints(c, [("D-pad", "Move"), ("L R", "Turn"), ("SELECT", "Straight"), ("L2 R2", "Size"), ("A", "No room here" if no_room else "Stick"),
                   ("Y", "Remove")])
    else:
        if getattr(state, "outline", None) is not None:
            _on_wall(c, state)
            _hints(c, [("L R", "On the wall"), ("D-pad", "Nearest"), ("A", "Lift"), ("SELECT", "Add"), ("B", "Done")])
        else:
            _hints(c, [("D-pad", "Select"), ("A", "Lift"), ("SELECT", "Add"), ("B", "Done")])
