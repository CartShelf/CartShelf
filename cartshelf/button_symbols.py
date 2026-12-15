"""Little button symbols for Button setup (owner, 2026-12-15: "I want little button symbols").

Drawn in code, nothing copied. Two pieces, both used by Renderer._wizard (owner picked mock-up B, 2026-12-15):
- badge(c, x, mid, action, size): the button being asked for, as a cream badge like the hint keys
  (a round letter for A/B/X/Y, a round arrow for the D-pad, a shoulder tab for L/R/L2/R2, a pill for
  SELECT/START/MENU). "Press (A)" instead of "Press A".
- pad(c, rect_x, top, current, mapped, flash): a small handheld face (D-pad left, A/B/X/Y right as on the
  Anbernic RG SP: X top, A right, B bottom, Y left; shoulders on top; SELECT / START / MENU in the middle)
  with the button being asked for lit, the ones already set in green and the rest dim. `flash` = the button just
  set, (action, seconds since), drawn with a short ring so a press is seen.
Sizes are in the handheld's units (scale.px).
"""
from __future__ import annotations

import math

import pygame

from .art import text
from .scale import px as P

CREAM = (225, 225, 230)
INK = (20, 20, 24)
LIT = (120, 196, 245)          # the button being asked for
DONE = (120, 200, 140)         # already set
DIM = (70, 72, 84)             # not yet
BODY = (44, 46, 56)
EDGE = (96, 98, 112)
FLASH_S = 0.35

LETTERS = {"a": "A", "b": "B", "x": "X", "y": "Y", "l": "L", "r": "R", "l2": "L2", "r2": "R2",
           "select": "SELECT", "start": "START", "menu": "MENU"}
ARROWS = {"up": 0, "right": 90, "down": 180, "left": 270}   # degrees clockwise from up


def _arrow(c, centre, size, angle, colour) -> None:
    """A filled triangle pointing `angle` degrees clockwise from up."""
    cx, cy = centre
    pts = []
    for a, r in ((0, 1.0), (130, 0.85), (230, 0.85)):
        t = math.radians(angle + a)
        pts.append((cx + math.sin(t) * size * r, cy - math.cos(t) * size * r))
    pygame.draw.polygon(c, colour, pts)


def badge(c, x: int, mid: int, action: str, size: int = 22, fill=CREAM, ink=INK) -> int:
    """The button's symbol, left edge x, centred on `mid`; returns its width. `size` = its height in units."""
    h = P(size)
    top = mid - h // 2
    if action in ARROWS:                                     # a D-pad button: round, with an arrow
        pygame.draw.circle(c, fill, (x + h // 2, mid), h // 2)
        _arrow(c, (x + h // 2, mid), h * 0.30, ARROWS[action], ink)
        return h
    words = text(max(8, int(size * 0.58)), LETTERS.get(action, action.upper()), ink)
    if action in ("a", "b", "x", "y"):                       # a face button: a round letter
        pygame.draw.circle(c, fill, (x + h // 2, mid), h // 2)
        c.blit(words, (x + h // 2 - words.get_width() // 2, mid - words.get_height() // 2))
        return h
    w = max(h, words.get_width() + P(size * 0.7))
    if action in ("l", "r", "l2", "r2"):                     # a shoulder: flat bottom, round top corners
        pygame.draw.rect(c, fill, (x, top, w, h), border_top_left_radius=h // 2, border_top_right_radius=h // 2,
                         border_bottom_left_radius=P(3), border_bottom_right_radius=P(3))
    else:                                                    # SELECT / START / MENU: a pill
        pygame.draw.rect(c, fill, (x, top, w, h), border_radius=h // 2)
    c.blit(words, (x + (w - words.get_width()) // 2, mid - words.get_height() // 2))
    return w


# The face, in its own units, 200 x 92 (shoulders at the top, inside the box), drawn K times that in the handheld's units
K = 1.25
PAD_W, PAD_H = round(200 * K), round(92 * K)


def _shapes():
    """action -> (kind, rect or centre/radius) in the face's own units."""
    return {
        "l2": ("tab", (14, 0, 40, 9)), "l": ("tab", (8, 8, 52, 10)),
        "r2": ("tab", (146, 0, 40, 9)), "r": ("tab", (140, 8, 52, 10)),
        "up": ("arm", (44, 34, 12, 14)), "down": ("arm", (44, 60, 12, 14)),
        "left": ("arm", (30, 48, 14, 12)), "right": ("arm", (56, 48, 14, 12)),
        "x": ("dot", (154, 37, 7)), "a": ("dot", (169, 54, 7)), "b": ("dot", (154, 71, 7)), "y": ("dot", (139, 54, 7)),
        "select": ("pill", (78, 74, 20, 7)), "start": ("pill", (102, 74, 20, 7)),
        "menu": ("dot", (100, 56, 5)),
    }


def pad(c, x: int, top: int, current: str | None, mapped: set, flash=None) -> pygame.Rect:
    """The small handheld face with `current` lit; returns its rect (real pixels)."""
    def r(v):
        return P(round(v * K))
    body = pygame.Rect(x, top + r(14), r(200), r(78))
    pygame.draw.rect(c, BODY, body, border_radius=r(16))
    pygame.draw.rect(c, EDGE, body, r(1), border_radius=r(16))
    lit_at = None
    for action, (kind, g) in _shapes().items():
        colour = LIT if action == current else DONE if action in mapped else DIM
        if kind in ("tab", "arm", "pill"):
            rect = pygame.Rect(x + r(g[0]), top + r(g[1]), r(g[2]), r(g[3]))
            if kind == "tab":
                pygame.draw.rect(c, colour, rect, border_top_left_radius=r(5), border_top_right_radius=r(5))
            elif kind == "pill":
                pygame.draw.rect(c, colour, rect, border_radius=rect.h // 2)
            else:
                pygame.draw.rect(c, colour, rect, border_radius=r(2))
            centre = rect.center
        else:
            centre = (x + r(g[0]), top + r(g[1]))
            pygame.draw.circle(c, colour, centre, r(g[2]))
            if action in ("a", "b", "x", "y"):
                t = text(P(10), action.upper(), INK)
                c.blit(t, (centre[0] - t.get_width() // 2, centre[1] - t.get_height() // 2))
        if action == current:
            lit_at = centre
        if flash and flash[0] == action and flash[1] < FLASH_S:   # just set: a ring that grows and fades
            k = flash[1] / FLASH_S
            ring = pygame.Surface((r(40), r(40)), pygame.SRCALPHA)
            pygame.draw.circle(ring, (*DONE, int(220 * (1 - k))), ring.get_rect().center, int(r(8) + r(10) * k), r(2))
            c.blit(ring, (centre[0] - r(20), centre[1] - r(20)))
    # the D-pad's middle, so the four arms read as one cross
    middle = DONE if all(a in mapped for a in ARROWS) else DIM
    pygame.draw.rect(c, middle, (x + r(44), top + r(48), r(12), r(12)))
    if lit_at is not None and current not in ("l", "r", "l2", "r2"):   # a soft ring round the one being asked for
        pygame.draw.circle(c, LIT, lit_at, r(13), max(1, P(1)))
    return pygame.Rect(x, top, P(PAD_W), P(PAD_H))

