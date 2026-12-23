"""The desk backdrop and the bottom bar, drawn in code (no image files).

desk_surface   a wooden desktop seen from above: grain bands, long grain streaks,
               a few knots, darker edges, and an optional warm desk-lamp pool
bar_surface    the static part of the bottom bar: a dark textured strip shaped like
               the edge of a handheld, with a raised centre piece and a round button
draw_bar       the bar plus the live parts: battery on the left, clock on the right
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

import pygame

from . import scale
from .scale import px as P

BAR_H = 52


def _shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c[:3])


@lru_cache(maxsize=256)
def _vstrip(h, top, bottom, _screen):
    strip = pygame.Surface((1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        strip.set_at((0, y), tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3)))
    return strip


def _vgrad(w, h, top, bottom):
    """A picture of its own; its one column is kept (the bottom bar's slot asks for the same colours at every width of its slide)."""
    screen = pygame.display.get_surface() if pygame.display.get_init() else None
    return pygame.transform.scale(_vstrip(h, tuple(top[:3]), tuple(bottom[:3]), screen.get_masks() if screen else None), (w, h))


_backdrops: dict = {}
_look = [("desk", "wood")]      # what the editors' backdrop shows (follow): ("wall", paint) or ("desk", a desk_styles id or "wood")


def follow(theme) -> None:
    """The Cart / Console Editor's backdrop shows the theme's scene (2026-11-25): the house wall in its paint (no shelf, no brackets),
    or the chosen desk style; the wood desk and the classic shelf: the walnut desk. Called by ui.Renderer."""
    from .desk_styles import STYLES
    scene_, paint, style = getattr(theme, "scene", ""), getattr(theme, "wall_paint", ""), getattr(theme, "desk_style", "")
    if scene_ == "wall":
        _look[0] = ("wall", paint if isinstance(paint, str) else "cream")
    elif scene_ == "desk" and isinstance(style, str) and style in STYLES:
        _look[0] = ("desk", style)
    else:
        _look[0] = ("desk", "wood")


def look() -> tuple:
    """The editors' backdrop's look now: part of every cache key made from editor_backdrop()."""
    return _look[0]


def backdrop(w: int, h: int, style: str = "walnut") -> pygame.Surface:
    """The start-up and loading screens' backdrop: CartShelf's one fixed look, its code-drawn walnut desk (owner, 2026-11-21:
    replaces the AI pictures; 2026-11-26: not customisable, never the theme). `style` is ignored (the old Backdrop setting).
    Made once per size; callers must not draw on it."""
    return _drawn(w, h, ("desk", "wood"))


def editor_backdrop(w: int, h: int) -> pygame.Surface:
    """The Cart / Console Editor's backdrop: the user's current background (follow; owner 2026-11-26 "like today"). Made once per
    size and look; callers must not draw on it."""
    return _drawn(w, h, _look[0])


def _drawn(w: int, h: int, look_: tuple) -> pygame.Surface:
    key = (w, h, look_)
    surf = _backdrops.get(key)
    if surf is None:
        kind, which = look_
        if kind == "wall":
            from .wall_scene import wall
            surf = wall(w, h, which, with_brackets=False)
        elif which != "wood":
            from .desk_styles import STYLES
            surf = STYLES[which][1](w, h, lamp=True)
        else:
            from .theme import WOODS, hsv
            hh, ss, vv = WOODS["walnut"]
            surf = desk_surface(w, h, hsv(hh, ss, vv * 0.8), lamp=True)   # as Theme.desk() for walnut
        _backdrops[key] = surf
    return surf


def desk_surface(w: int, h: int, colour, lamp: bool = True, seed: int = 1987) -> pygame.Surface:
    # project B (scale.py): w x h are real pixels; grain, knots, lamp and vignette are sized in the handheld's
    # units, so the desk looks the same at 1.5x, only finer. k_ == 1: exactly the numbers it always used.
    k_ = scale.S
    rng = random.Random(seed)
    surf = pygame.Surface((w, h))
    # bands of lighter and darker wood running across the desk
    band = P(10)
    noise = [rng.uniform(-1, 1) for _ in range(h + band)]
    smooth = [sum(noise[i:i + band]) / band for i in range(h)]
    p1, p2 = rng.uniform(0, 6.3), rng.uniform(0, 6.3)
    for y in range(h):
        u = y if k_ == 1 else y / k_
        f = 1 + 0.07 * math.sin(u * 0.031 + p1) + 0.05 * math.sin(u * 0.11 + p2) + 0.22 * smooth[y]
        pygame.draw.line(surf, _shade(colour, f), (0, y), (w, y))
    # long, gently wavy grain streaks
    streaks = pygame.Surface((w, h), pygame.SRCALPHA)
    step = P(12)
    for _ in range(int(w * h / 900) if k_ == 1 else int(w * h / (900 * k_ * k_))):
        y = rng.randrange(h)
        x = rng.randrange(-P(200), w)
        length = P(rng.randint(80, 460))
        if rng.random() < 0.68:
            c = _shade(colour, rng.uniform(0.6, 0.84))
        else:
            c = _shade(colour, rng.uniform(1.12, 1.32))
        amp, freq = rng.uniform(0.4, 2.6), rng.uniform(0.004, 0.02)
        if k_ != 1:
            amp, freq = amp * k_, freq / k_
        pts = [(x + t, y + amp * math.sin((x + t) * freq)) for t in range(0, length + step, step)]
        pygame.draw.lines(streaks, (*c, rng.randint(30, 90)), False, pts, P(rng.choice((1, 1, 1, 2))))
    surf.blit(streaks, (0, 0))
    # a couple of knots, stretched along the grain
    knots = pygame.Surface((w, h), pygame.SRCALPHA)
    for _ in range(2):
        kx, ky = rng.randrange(P(80), w - P(80)), rng.randrange(P(50), h - P(50))
        size = rng.uniform(0.6, 1.0)
        if k_ != 1:
            size *= k_
        for k, r in enumerate(range(14, 1, -3)):   # soft darker patch, darkest in the middle
            rect = pygame.Rect(0, 0, int(r * 4.2 * size), max(2, int(r * 1.25 * size)))
            rect.center = (kx, ky)
            pygame.draw.ellipse(knots, (*_shade(colour, 0.55), 26 + k * 8), rect)
    surf.blit(knots, (0, 0))
    if lamp:  # a warm pool of light where the carts sit
        light = pygame.Surface((w, h), pygame.SRCALPHA)
        for i in range(18, 0, -1):
            rect = pygame.Rect(0, 0, P(44 * i + 80), P(26 * i + 50))
            rect.center = (w // 2, int(h * 0.48))
            pygame.draw.ellipse(light, (255, 214, 160, 6), rect)
        surf.blit(light, (0, 0))
    # darker towards the edges
    vignette = pygame.Surface((w, h), pygame.SRCALPHA)
    steps = 40
    for k in range(steps):
        a = int(140 * (1 - k / steps) ** 2)
        pygame.draw.rect(vignette, (0, 0, 0, a), (P(k * 4), P(k * 3), w - P(k * 8), h - P(k * 6)), P(4))
    surf.blit(vignette, (0, 0))
    return surf


def bar_surface(w: int, colour, height: int | None = None) -> pygame.Surface:
    """w and height in real pixels (height None = BAR_H at the canvas scale, project B)."""
    if height is None:
        height = P(BAR_H)
    rng = random.Random(5)
    s = pygame.Surface((w, height), pygame.SRCALPHA)
    s.blit(_vgrad(w, height, _shade(colour, 1.3), _shade(colour, 0.7)), (0, 0))
    for _ in range(w * height // 5):  # fine grain, like textured plastic
        x, y = rng.randrange(w), rng.randrange(height)
        s.set_at((x, y), _shade(s.get_at((x, y)), rng.uniform(0.82, 1.22)))
    if scale.S == 1:
        pygame.draw.line(s, _shade(colour, 0.45), (0, 0), (w, 0))
        pygame.draw.line(s, _shade(colour, 2.2), (0, 1), (w, 1))
    else:
        s.fill(_shade(colour, 0.45), (0, 0, w, P(1)))
        s.fill(_shade(colour, 2.2), (0, P(1), w, P(2) - P(1)))
    # the raised centre piece with its round button
    cw, ch = P(190), height - P(12)
    piece = pygame.Rect(w // 2 - cw // 2, height - ch, cw, ch + P(10))
    pygame.draw.rect(s, _shade(colour, 0.45), piece.inflate(P(8), P(6)), border_radius=P(13))
    pygame.draw.rect(s, _shade(colour, 0.95), piece, border_radius=P(11))
    top = piece.inflate(-P(6), 0)
    top.height = ch // 2
    hl = pygame.Surface(top.size, pygame.SRCALPHA)
    pygame.draw.rect(hl, (255, 255, 255, 22), hl.get_rect(), border_radius=P(9))
    s.blit(hl, top)
    cx, cy = w // 2, height - ch // 2 - P(2)
    pygame.draw.circle(s, _shade(colour, 0.4), (cx, cy), P(10))
    pygame.draw.circle(s, _shade(colour, 1.6), (cx, cy), P(8))
    pygame.draw.circle(s, _shade(colour, 0.9), (cx, cy + P(1)), P(6))
    pygame.draw.circle(s, (255, 255, 255, 120), (cx - P(2), cy - P(3)), P(2))
    for dx in (-60, 44):  # little grip ridges either side of the button
        for k in range(3):
            x = cx + P(dx + k * 6)
            pygame.draw.line(s, _shade(colour, 0.55), (x, cy - P(5)), (x, cy + P(5)), P(2))
    return s
