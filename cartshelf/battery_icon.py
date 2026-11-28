"""The battery icon on the bottom line and in every console's bottom bar (owner, 2026-11-22: "I want
the lightning inside the battery and ... the battery icon to have 4 green segments inside it").

A 32 x 16 outlined body with a 3 px tip; inside, four segments (each = 25 %; red at 20 % or less);
while charging, a pixel lightning bolt (cream, 1 px dark edge) over the segments. Drawn at real
size so it stays crisp; cached per (level step, charging, ink).
"""
from __future__ import annotations

import math

import pygame

from . import scale

W, H = 36, 16            # the whole icon, tip included
GREEN, RED = (120, 220, 120), (240, 90, 80)
GREEN_ON_LIGHT = (52, 160, 70)   # deeper, for light bars (dark ink): pale green vanished there
BOLT = (255, 236, 150)
BOLT_EDGE = (30, 30, 34)
BOLT_ROWS = ["....##.", "...##..", "..##...", ".######", "....##.", "...##..", "..##...", ".##...."]

_cache: dict = {}


def segments(level: int) -> int:
    """How many of the four segments are lit."""
    return 0 if level <= 0 else min(4, math.ceil(level / 25))


def icon(level: int, charging: bool, ink=(240, 240, 244), fill=None) -> pygame.Surface:
    """`fill`: the segments' colour instead of green (red when low stays)."""
    level = max(0, min(100, int(level)))
    key = (segments(level), level <= 20, bool(charging), tuple(ink), scale.S) + ((tuple(fill),) if fill else ())
    surf = _cache.get(key)
    if surf is not None:
        return surf
    s = pygame.Surface(scale.size(W, H), pygame.SRCALPHA)   # project B: drawn at the canvas scale (scale.py)
    pen = scale.Pen(s)
    pen.rect(ink, (0, 0, 32, 16), 2, border_radius=3)
    pen.rect(ink, (32, 5, 3, 6), border_radius=1)
    dark_ink = sum(ink[:3]) < 384          # a light bar draws its battery in dark ink
    colour = RED if level <= 20 else tuple(fill) if fill else (GREEN_ON_LIGHT if dark_ink else GREEN)
    for k in range(segments(level)):
        pen.rect(colour, (4 + k * 6, 4, 5, 8), border_radius=1)
    if charging:
        x0, y0 = 13, 4
        cells = [(x0 + i, y0 + j) for j, row in enumerate(BOLT_ROWS) for i, ch in enumerate(row) if ch == "#"]
        for x, y in {(x + dx, y + dy) for x, y in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)}:
            if 2 <= y <= 13 and 2 <= x <= 29:
                pen.pixel(x, y, BOLT_EDGE)
        for x, y in cells:
            pen.pixel(x, y, BOLT)
    if len(_cache) > 64:
        _cache.clear()
    _cache[key] = s
    return s


def clear() -> None:
    _cache.clear()
