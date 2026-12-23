"""The themed in-game menu's still panel (R1, owner's pick 2026-12-01; mock-ups sp-themed-reveal / sp-themed-tabs, v3 look).

CartShelf draws it with pygame before a game, from the user's own theme: the home screen's background (wall / desk / wallpaper) and
only the stickers on the left part of the layout (owner: "only ones that are on the left side of my layout"), exactly where they are
on the home screen (posters are left out). Over that: a frosted strip behind the rows (blurred, darkened only as much as the wall needs: "adaptive frost"),
a band behind the header and one behind the hints, and the desk's lit lip on its right edge. The words are pasted over it by the
watcher (kit.compose, blend.py). R1 reveals it with an edge sweeping right; SHADOW is what that edge throws on the game.
"""
from __future__ import annotations

from .. import one_pixel  # noqa: F401 - the guard round pygame's smoothscale (tests/test_one_pixel.py); CartShelf's side only
from .geom import REVEAL_S  # noqa: F401 - (the watcher reads it from geom: it never imports this pygame module)

W, H, PW = 720, 480, 430
STRIP = (14, 62, PW - 28, 360)              # the frosted strip: x, y, w, h
HEAD_H, HINT_H = 60, 40
SHADOW_W = 40
LIP_ALPHA = 90                              # the lit edge riding R1's sweep (cream)


def shadow_alpha(i: int) -> int:
    """The soft shadow's alpha i px right of the panel's edge."""
    return int(130 * (1 - i / SHADOW_W) ** 2)


def lip_alphas() -> tuple:
    """The lit lip's 6 columns at the panel's right edge: 3 lit (cream), 3 dark."""
    return (70, 50, 30, 0, 60, 120)


def stickers_left(placements) -> list:
    """The stickers on the panel's part of the wall. Not the posters (0.9.18): as big and as bright as a cart, they showed through the
    strip and the rows on it were hard to read (SP 4, 2026-12-22)."""
    from .. import poster
    return [p for p in placements or () if getattr(p, "x", PW) < PW and not poster.is_poster(getattr(p, "sticker", None))]


def panel(scene, placements=()):
    """The still panel (PW x H, opaque) from `scene` (the home screen's background, W x H) and the desk's stickers."""
    import pygame
    from .. import desk_look
    themed = pygame.Surface((W, H))
    themed.blit(scene, (0, 0))
    desk_look.draw_stickers(themed, stickers_left(placements))
    p = pygame.Surface((PW, H))
    p.blit(themed, (0, 0))
    strip = pygame.Rect(STRIP)
    under = p.subsurface(strip).copy()
    under = pygame.transform.smoothscale(pygame.transform.smoothscale(under, (strip.w // 2, strip.h // 2)), strip.size)
    tiny = pygame.transform.average_color(under)
    lum = 0.3 * tiny[0] + 0.59 * tiny[1] + 0.11 * tiny[2]
    shade = pygame.Surface(strip.size, pygame.SRCALPHA)
    shade.fill((14, 14, 20, int(min(200, 95 + 0.45 * lum))))      # a light wall gets more, a dark desk less
    under.blit(shade, (0, 0))
    mask = pygame.Surface(strip.size, pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=16)
    frosted = pygame.Surface(strip.size, pygame.SRCALPHA)
    frosted.blit(under, (0, 0))
    frosted.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    p.blit(frosted, strip.topleft)
    head = pygame.Surface((PW, HEAD_H), pygame.SRCALPHA)
    head.fill((14, 14, 20, 95))
    p.blit(head, (0, 0))
    hb = pygame.Surface((PW, HINT_H), pygame.SRCALPHA)
    hb.fill((14, 14, 20, 120))
    p.blit(hb, (0, H - HINT_H))
    edge = pygame.Surface((6, H), pygame.SRCALPHA)
    for i, a in enumerate(lip_alphas()):
        pygame.draw.line(edge, (255, 245, 225, a) if i < 3 else (0, 0, 0, a), (i, 0), (i, H))
    p.blit(edge, (PW - 6, 0))
    return p


def from_app(app):
    """The panel in this user's theme (CartShelf, before a game)."""
    return panel(app.renderer.background(None), getattr(app, "desk", ()) or ())
