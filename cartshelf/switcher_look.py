"""Quick switcher drawing (look B, owner 2026-11-22): a dimmed backdrop, one big cart in the centre, its neighbours
smaller and dimmer, the title, "SYSTEM . 22 h 10 min played . 3 days ago", dots, hints. Our own design, drawn in code.

    switcher_look.draw(canvas, switcher, cart_for)   every frame while open (draws over whatever is on the canvas)
    switcher_look.draw_hold_ring(canvas, progress)   while START is held (StartHold.progress): a small ring bottom-right
    switcher_look.draw_chip(canvas)                  PC: the small "Recent" chip in the top-right corner (a click opens it;
                                                     pointer kind "switcher-chip"); only call it when pointer input is on
    switcher_look.chip_rect(width)                   its rect, for the app's hit test

`cart_for(game, height_px)` returns the game's cart picture (the UI passes the shelf's art getter); None / a failure falls
back to a plain stand-in of the game's shape. Pictures are rescaled to the wanted height and cached.
Sizes are the handheld's units through scale.px() (SP 720x480, PC 1280x720); widths come from the canvas.
Pointer hits (only when pointer input is on): kind "switcher-out" over the whole screen first, then "switcher" (arg =
card index) for each visible card, so the top-most card wins.
"""
from __future__ import annotations

import math

import pygame

from . import logo, menu_look, pointer, scale
from .art import ellipsize, font, text
from .info_page import fmt_ago
from .scale import px as Px
from .stats_page import fmt_time

CREAM = logo.CREAM
GREY = (150, 152, 160)
DIM = (80, 82, 90)

# by distance from the centre (0, 1, 2, 3): cart height (units), x offset (units), alpha
_D = (0.0, 1.0, 2.0, 3.0)
_H = (170.0, 104.0, 70.0, 50.0)
_X = (0.0, 135.0, 285.0, 400.0)
_A = (255.0, 190.0, 110.0, 0.0)

_cache: dict = {}


def clear() -> None:
    _cache.clear()


def _lerp(table, d: float) -> float:
    d = max(0.0, min(_D[-1], d))
    for i in range(len(_D) - 1):
        if d <= _D[i + 1]:
            t = (d - _D[i]) / (_D[i + 1] - _D[i])
            return table[i] + (table[i + 1] - table[i]) * t
    return table[-1]


def _slot(offset: float) -> tuple:
    """(cart height, x offset, alpha) in handheld units for a card `offset` places from the centre (signed)."""
    d = abs(offset)
    x = _lerp(_X, d) * (1 if offset >= 0 else -1)
    return _lerp(_H, d), x, _lerp(_A, d)


def _picture(game, height: int, cart_for) -> pygame.Surface:
    key = ("cart", getattr(game, "key", id(game)), height, scale.S)
    img = _cache.get(key)
    if img is None:
        if len(_cache) > 120:
            _cache.clear()
        src = None
        try:
            src = cart_for(game, height) if cart_for else None
        except Exception:      # noqa: BLE001 - a bad picture must never take the screen down
            src = None
        if src is None:
            from . import art
            try:
                src = art.standin(game.system.media, game.system.short)
            except Exception:  # noqa: BLE001
                src = pygame.Surface((int(height * 0.9), height), pygame.SRCALPHA)
                pygame.draw.rect(src, (150, 150, 156), src.get_rect(), border_radius=Px(6))
        h = max(1, int(height))
        w = max(1, int(round(src.get_width() * h / max(1, src.get_height()))))
        img = _cache[key] = pygame.transform.smoothscale(src, (w, h)) if src.get_size() != (w, h) else src
    return img


def _dimmed(img: pygame.Surface, alpha: int, key) -> pygame.Surface:
    if alpha >= 250:
        return img
    k = ("dim", key, img.get_size(), alpha // 8)
    out = _cache.get(k)
    if out is None:
        out = img.copy()
        out.set_alpha(alpha)
        _cache[k] = out
    return out


def info_line(entry) -> str:
    """"SNES . 22 h 10 min played . 3 days ago": parts with nothing to say are left out."""
    parts = [entry.game.system.short]
    if entry.secs > 0:
        parts.append(f"{fmt_time(entry.secs)} played")
    elif entry.plays:
        parts.append("once" if entry.plays == 1 else f"{entry.plays} times")
    ago = fmt_ago(entry.last)
    if ago:
        parts.append(ago)
    return "   ·   ".join(parts)


def draw(c, sw, cart_for=None) -> None:
    W, H = c.get_width(), c.get_height()
    veil = _cache.get(("veil", W, H))
    if veil is None:
        veil = _cache[("veil", W, H)] = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((8, 8, 14, 214))
    c.blit(veil, (0, 0))
    pointer.hit((0, 0, W, H), "switcher-out")
    title = text(Px(20), "Jump back in", CREAM)
    c.blit(title, (Px(24), Px(44)))
    if not len(sw):
        for y, words, size, col in ((200, "Nothing played yet", 22, CREAM), (232, "Games you play show up here.", 14, GREY)):
            t = text(Px(size), words, col)
            c.blit(t, ((W - t.get_width()) // 2, Px(y)))
        menu_look.hints(c, [("B", "Close")])
        return
    cx, cy = W // 2, Px(205)
    order = sorted(range(len(sw)), key=lambda i: -abs(i - sw.pos))      # far ones first: the centre ends on top
    for i in order:
        off = i - sw.pos
        if abs(off) >= _D[-1]:
            continue
        h, dx, alpha = _slot(off)
        key = getattr(sw.entries[i].game, "key", i)
        img = _dimmed(_picture(sw.entries[i].game, Px(int(round(h / 4.0)) * 4), cart_for), int(alpha), key)
        lift = Px(20) if abs(off) > 0.5 else Px(int(40 * abs(off)))
        r = img.get_rect(center=(cx + Px(dx), cy + lift))
        c.blit(img, r)
        pointer.hit(r, "switcher", i)
    e = sw.current
    t = text(Px(22), ellipsize(e.game.title, font(Px(22)), W - 2 * Px(40)), CREAM)
    c.blit(t, ((W - t.get_width()) // 2, Px(332)))
    line = text(Px(15), ellipsize(info_line(e), font(Px(15)), W - 2 * Px(40)), GREY)
    c.blit(line, ((W - line.get_width()) // 2, Px(362)))
    r = Px(4)
    for i in range(len(sw)):
        pygame.draw.circle(c, CREAM if i == sw.index else DIM, (W // 2 + int((i - (len(sw) - 1) / 2) * Px(16)), Px(398)), r)
    menu_look.hints(c, [("A", "Play"), ("B", "Close"), ("< >", "Choose")])


def draw_hold_ring(c, progress: float) -> None:
    """A ring filling clockwise while START is held (nothing for 0)."""
    if progress <= 0:
        return
    W, H = c.get_width(), c.get_height()
    r = Px(15)
    cx, cy = W - Px(40), H - Px(40)
    pygame.draw.circle(c, (30, 32, 42), (cx, cy), r + Px(4))
    pygame.draw.circle(c, (60, 62, 72), (cx, cy), r, max(1, Px(3)))
    steps = max(2, int(48 * min(1.0, progress)))
    pts = [(cx + r * math.sin(2 * math.pi * s / 48), cy - r * math.cos(2 * math.pi * s / 48)) for s in range(steps + 1)]
    if len(pts) > 1:
        pygame.draw.lines(c, CREAM, False, pts, max(2, Px(3)))


def chip_rect(width: int) -> pygame.Rect:
    return pygame.Rect(width - Px(24) - Px(84), Px(10), Px(84), Px(26))


def draw_chip(c) -> None:
    rect = chip_rect(c.get_width())
    pygame.draw.rect(c, (30, 32, 42), rect, border_radius=rect.h // 2)
    t = text(Px(13), "Recent", CREAM)
    c.blit(t, (rect.centerx - t.get_width() // 2, rect.centery - t.get_height() // 2))
    pointer.hit(rect, "switcher-chip")
