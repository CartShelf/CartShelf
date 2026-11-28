"""RetroShelf's start-up logo, drawn in code (owner's choice 2026-11-21: "C flat icon but tilt
one of the flat books like in option A"). Flat rounded blocks standing on a thin shelf line:
tall game-disc cases, one leaning, then a shorter section of DS cases. No shading, no game art.
"""
from __future__ import annotations

import pygame

from . import scale as _scale

SS = 3   # drawn this many times larger, then smoothscaled for clean edges

CREAM = (240, 236, 226)
GREY = (200, 200, 206)
# (colour, height) of the tall disc cases, left to right
TALL = [((224, 98, 80), 124), ((240, 186, 80), 118), ((90, 170, 140), 124), ((90, 130, 200), 112)]
LEAN = (CREAM, 124, -14)          # colour, height, degrees (negative = top leans right)
SMALL = [CREAM, GREY, CREAM, GREY]  # the DS section, 78 high
SMALL_H = 78
TALL_W, SMALL_W = 26, 18
SIZE = (330, 180)                 # whole logo at scale 1
BASE = 150                        # shelf top


def _block(colour, w, h, radius):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, colour, s.get_rect(), border_radius=radius)
    return s


def draw(scale: float = 1.0) -> pygame.Surface:
    """The logo on a see-through surface, SIZE * scale (x the canvas scale, project B: scale.py)."""
    k = SS * scale * _scale.S if _scale.S != 1 else SS * scale
    W, H = int(SIZE[0] * k), int(SIZE[1] * k)
    s = pygame.Surface((W, H), pygame.SRCALPHA)
    base = BASE * k
    x = 20 * k
    for colour, h in TALL:
        pygame.draw.rect(s, colour, (x, base - h * k, TALL_W * k, h * k), border_radius=int(5 * k))
        x += 32 * k
    # the leaning case: rotated about its bottom, bottom-left corner on the shelf
    colour, h, deg = LEAN
    lean = pygame.transform.rotate(_block(colour, int(TALL_W * k), int(h * k), int(5 * k)), deg)
    s.blit(lean, (x, base - lean.get_height()))
    x += lean.get_width() + 8 * k
    for colour in SMALL:
        pygame.draw.rect(s, colour, (x, base - SMALL_H * k, SMALL_W * k, SMALL_H * k), border_radius=int(4 * k))
        x += 23 * k
    right = x - 23 * k + SMALL_W * k + 12 * k   # shelf: 12 past the last case each side
    pygame.draw.rect(s, CREAM, (8 * k, base + 4 * k, right - 8 * k, 10 * k), border_radius=int(5 * k))
    return pygame.transform.smoothscale(s, (max(1, W // SS), max(1, H // SS)))
