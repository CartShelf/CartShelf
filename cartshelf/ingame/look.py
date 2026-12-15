"""The in-game menu's stage-3 pieces, drawn with pygame and CartShelf's own looks (menu_look rows, ra_look tokens, the port
achievements' rarity glow): the tab bar, This game's rows and values, the hints, an achievement's badge and card. Used twice, so the
two always match: by CartShelf / the drawing child to pre-draw the pieces the watcher pastes (kit.py), and by draw.compose (the
cold-start fallback and the tests' reference picture). Sizes and places: geom.py.
"""
from __future__ import annotations

import os

import pygame

from .. import one_pixel  # noqa: F401 - the guard round pygame's smoothscale (tests/test_one_pixel.py)
from . import geom

PLATE = (26, 26, 32)


def _ml():
    from .. import menu_look as ml
    return ml


def tab_bar(active: int) -> pygame.Surface:
    """The tabs with the active one as a cream pill, and "L1 / R1" at the right end."""
    from ..art import text
    ml = _ml()
    w, h = geom.TABBAR_SIZE
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    x = 0
    for i, name in enumerate(geom.TABS):
        on = i == active
        t = text(16, name, ml.INK if on else ml.GREY)
        r = pygame.Rect(x, 1, t.get_width() + 20, 24)
        if on:
            pygame.draw.rect(s, ml.CREAM, r, border_radius=12)
        s.blit(t, (r.x + 10, r.centery - t.get_height() // 2))
        x = r.right + 6
    lk = text(13, "L1 / R1", ml.DIM)
    s.blit(lk, (w - lk.get_width(), h // 2 - lk.get_height() // 2))
    return s


def paragraph(words: str) -> pygame.Surface:
    from ..art import font, text
    ml = _ml()
    lines = ml.wrap(words, font(16), geom.ROW_W - 16, 2)
    s = pygame.Surface((geom.ROW_W, 22 * len(lines) + 2), pygame.SRCALPHA)
    for k, ln in enumerate(lines):
        s.blit(text(16, ln, ml.WORDS), (0, k * 22))
    return s


OUTLINE = (12, 12, 16)
_AROUND = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1))


def outlined(size: int, words: str, colour) -> pygame.Surface:
    """Words as the shelves' bottom line draws them (a soft drop shadow) plus a 1 px dark outline, with geom.STATUS_PAD of room
    on every side (owner's pick A, 2026-12-03: readable over a white or yellow sky)."""
    from ..art import text
    pad = geom.STATUS_PAD
    t = text(size, words, colour)
    s = pygame.Surface((t.get_width() + 2 * pad, t.get_height() + 2 * pad), pygame.SRCALPHA)
    sh = text(size, words, (0, 0, 0)).copy()
    sh.set_alpha(150)
    s.blit(sh, (pad + 1, pad + 2))
    dark = text(size, words, OUTLINE)
    for dx, dy in _AROUND:
        s.blit(dark, (pad + dx, pad + dy))
    s.blit(t, (pad, pad))
    return s


def battery(level: int, charging: bool) -> pygame.Surface:
    """The shelves' battery icon (battery_icon.py) with the same 1 px dark outline, geom.ICON_PAD of room round it."""
    from ..battery_icon import icon
    pad = geom.ICON_PAD
    ic = icon(level, charging)
    s = pygame.Surface((ic.get_width() + 2 * pad, ic.get_height() + 2 * pad), pygame.SRCALPHA)
    dark = pygame.mask.from_surface(ic).to_surface(setcolor=OUTLINE + (230,), unsetcolor=(0, 0, 0, 0))
    for dx, dy in _AROUND:
        s.blit(dark, (pad + dx, pad + dy))
    s.blit(ic, (pad, pad))
    return s


STATUS_INK, PCT_INK = (240, 240, 244), (230, 230, 234)     # as the shelves' clock and %


def _spelled(c, size, words, colour, tokens, right: int) -> int:
    """`words` glyph by glyph (as kit.compose pastes them), ending at `right`; returns where they start."""
    from .kit import _tokens
    pad, mid = geom.STATUS_PAD, geom.STATUS_MID
    pics = [outlined(size, t, colour) for t in _tokens(words, tokens)]
    x = right - sum(p.get_width() - 2 * pad for p in pics)
    at = x
    for p in pics:
        c.blit(p, (at - pad, mid - p.get_height() // 2))
        at += p.get_width() - 2 * pad
    return x


def status(c, st: dict) -> None:
    """The clock, the battery icon and its % at the top right of `c` (draw.compose; kit.compose pastes the same from pieces)."""
    if not st or not st.get("clock"):
        return
    ipad, mid = geom.ICON_PAD, geom.STATUS_MID
    x = c.get_width() - geom.STATUS_RIGHT
    if st.get("level") is not None:
        x = _spelled(c, geom.PCT_SIZE, f"{st['level']}%", PCT_INK, geom.PCT_TOKENS, x)
        b = battery(st["level"], bool(st.get("charging")))
        x -= geom.ICON_GAP + b.get_width() - 2 * ipad
        c.blit(b, (x - ipad, mid - b.get_height() // 2))
        x -= geom.CLOCK_GAP
    _spelled(c, geom.CLOCK_SIZE, st["clock"], STATUS_INK, geom.CLOCK_TOKENS, x)


def hints(pairs) -> pygame.Surface:
    from .. import hint_keys
    from ..art import text
    ml = _ml()
    s = pygame.Surface((406, 26), pygame.SRCALPHA)
    x = 0
    for key, word in pairs:
        w = hint_keys.key(s, x, 13, key, 13, ml.INK, ml.CREAM, 20, 12, 20)
        lab = text(geom.HINT_WORDS, word, ml.CREAM)
        s.blit(lab, (x + w + 6, 13 - lab.get_height() // 2))
        x += w + 6 + lab.get_width() + 18
    return s


HINTS = {geom.TAB_MENU: (("A", "Select"), ("B", "Resume"), ("< >", "Change")),
         geom.TAB_ACH: (("B", "Resume"), ("R1", "Menu"))}


# -- achievements ----------------------------------------------------------------------------------------------------------------

def _grey(pic: pygame.Surface) -> pygame.Surface:
    g = pic.copy()
    pa = pygame.PixelArray(g)
    for x in range(g.get_width()):
        for y in range(g.get_height()):
            r, gg, b, a = g.unmap_rgb(pa[x, y])
            v = int((0.3 * r + 0.59 * gg + 0.11 * b) * 0.55)
            pa[x, y] = (v, v, v, a)
    del pa
    return g


def ring_colour(item: dict, source: str):
    """The locked badge's glow: the rarity band for ports (Steam's %), none for RA's drawn tokens."""
    if source != "port":
        return None
    from .. import port_achievements as pa
    return pa.rarity(item.get("pct"))[1]


def _chip(item: dict, source: str) -> str:
    if source == "port":
        p = item.get("pct")
        if isinstance(p, (int, float)):
            return f"{p:.1f}%" if p < 10 else f"{p:.0f}%"
        return ""
    pts = item.get("points")
    return f"{pts}" if pts else ""


def badge(item: dict, source: str, earned: bool) -> pygame.Surface:
    """One achievement's badge, BADGE + 14 px square: the picture on a small dark plate (a port's own icon, greyed while locked;
    RA: ra_look's token), the soft glow on locked ones (ports' rarity band) and the number chip (%, or RA points)."""
    from .. import ra_look
    from ..art import text
    ml = _ml()
    d, pad = geom.BADGE, 7
    s = pygame.Surface((d + pad * 2, d + pad * 2), pygame.SRCALPHA)
    plate = pygame.Rect(pad - 3, pad - 3, d + 6, d + 6)
    ring = ring_colour(item, source)
    if not earned and ring:
        for i, a in enumerate((18, 34, 50)):
            pygame.draw.rect(s, (*ring, a), plate.inflate(6 - i * 2, 6 - i * 2), border_radius=9)
    pygame.draw.rect(s, PLATE, plate, border_radius=8)
    icon = item.get("icon") or ""
    pic = None
    if source == "port" and icon and os.path.isfile(icon):
        try:
            pic = pygame.transform.smoothscale(pygame.image.load(icon), (d, d))
            if not earned:
                pic = _grey(pic)
        except pygame.error:
            pic = None
    if pic is None:
        pic = ra_look.token(earned, d, bool(item.get("hard")))
    else:
        pic = pic.convert_alpha() if pygame.display.get_init() and pygame.display.get_surface() else pic
        mask = pygame.Surface((d, d), pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, d, d), border_radius=6)
        p2 = pygame.Surface((d, d), pygame.SRCALPHA)
        p2.blit(pic, (0, 0))
        p2.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        pic = p2
    s.blit(pic, (pad, pad))
    if not earned and ring:
        pygame.draw.rect(s, (*ring, 230), plate.inflate(-1, -1), 2, border_radius=8)
    words = _chip(item, source)
    if words:
        t = text(10, words, ml.CREAM)
        chip = pygame.Rect(0, 0, t.get_width() + 6, t.get_height() + 1)
        chip.bottomright = (plate.right + 1, plate.bottom + 1)
        pygame.draw.rect(s, (14, 14, 18), chip, border_radius=5)
        s.blit(t, (chip.x + 3, chip.y))
    return s


def card(item: dict, source: str) -> pygame.Surface:
    """The chosen badge's card without its last line (Locked / Earned <date>: the watcher writes that, it can change):
    the name, how rare / how many points, the description."""
    from ..art import ellipsize, font, text
    ml = _ml()
    x, y, w, h = geom.CARD
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, (30, 32, 42), s.get_rect(), border_radius=10)
    right = ""
    colour = ml.GREY
    if source == "port":
        from .. import port_achievements as pa
        p = item.get("pct")
        word, colour = pa.rarity(p)
        if isinstance(p, (int, float)) and word:
            right = f"{word}: {p:.1f}% of Steam players"
    elif item.get("points"):
        right = f"{item['points']} points"
    rt = text(14, right, colour) if right else None
    title_w = w - 28 - (rt.get_width() + 12 if rt else 0)
    s.blit(text(18, ellipsize(item.get("title") or "", font(18), title_w), ml.CREAM), (14, 10))
    if rt:
        s.blit(rt, (w - 14 - rt.get_width(), 13))
    s.blit(text(15, ellipsize(item.get("desc") or "", font(15), w - 28), ml.GREY), (14, 38))
    return s


def note(words: str) -> pygame.Surface:
    from ..art import text
    return text(14, words, _ml().GREY)
