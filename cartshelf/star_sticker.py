"""The favourite's star sticker (owner's #5, 2026-11-23, peel4 "A"): a gold star with a cream edge on the plastic, top left
(sticker_place.py; discs: on the rim, upper left), on every favourite's cart; the small star in the title line stays too.
Taken off the favourites, it is peeled off: 380 ms, left to right with the cream fold of the Cart Editor's label peel, then the loose
sticker lifts, tilts 35 degrees and fades. Calm: it fades, 200 ms; Off: gone at once. Any move, press or launch ends the peel.
Adding a favourite keeps its hop and sparkles. Which builds have it: motion.MOVES, "star".
"""
from __future__ import annotations

import math
from .record import record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
from . import motion
from .anim import ease_in_out, ease_out_cubic, span

SECONDS, CALM = 0.38, 0.20
PEELED = 0.58                         # it is loose
OVER, CURL = 1.7, 0.6                 # a peeling picture is this wide (the loose part hangs over to the right); how wide the curl looks
STEPS, TILTS = 12, 6                  # pictures made once per size
TILT, RISE = 35.0, 0.9                # degrees; how far it lifts, in its own size
GOLD, CREAM, PAPER, FOLD = (244, 180, 50), (250, 244, 226), (246, 240, 224), (214, 204, 182)
SIDE = (150, 150, 158)                # the side carts' dimming
_cache: dict = {}


@record
class Peel(motion.Timed):
    key: str = ""
    level: str = "full"


def wanted(app) -> bool:
    return app is not None and "star" in motion.MOVES.get(motion.build(app.cfg), ())


def removed(app, key: str) -> None:
    """The chosen game is no favourite any more."""
    app.star_peel = None
    level = motion.on(app.cfg, "star")
    if level and app.mode == "shelf" and app.game is not None and app.game.key == key:
        app.star_peel = Peel(SECONDS if level == "full" else CALM, motion.now(), key=key, level=level)


def drop(app) -> None:
    app.star_peel = None


def peeling(app, key: str):
    m = app.star_peel
    if m is None:
        return None
    if app.mode != "shelf" or app.game is None or app.game.key != m.key or not m.running(motion.now()):
        app.star_peel = None
        return None
    return m if m.key == key else None


def running(app) -> bool:
    return app.star_peel is not None and peeling(app, app.star_peel.key) is not None


# -- pictures -----------------------------------------------------------------------------------------------------------------

def _keep(key, make):
    got = _cache.get(key)
    if got is None:
        if len(_cache) > 300:
            _cache.clear()
        got = _cache[key] = make()
    return got


def _points(mid: float, r: float) -> list:
    return [(mid + r * (1 if i % 2 == 0 else 0.45) * math.sin(i * math.pi / 5),
             mid - r * (1 if i % 2 == 0 else 0.45) * math.cos(i * math.pi / 5)) for i in range(10)]


def picture(size: int, dim: bool = False) -> pygame.Surface:
    """The sticker, `size` real pixels across."""
    def make():
        k = 4
        s = pygame.Surface((size * k, size * k), pygame.SRCALPHA)
        mid = size * k / 2
        pygame.draw.polygon(s, CREAM, _points(mid, mid))
        pygame.draw.polygon(s, GOLD, _points(mid, mid * 0.80))
        s = pygame.transform.smoothscale(s, (size, size))
        if dim:
            s.fill(SIDE, special_flags=pygame.BLEND_RGB_MULT)
        return s
    return _keep(("star", size, dim), make)


def _back(size: int) -> pygame.Surface:
    """Its paper side."""
    def make():
        s = picture(size).copy()
        s.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MULT)
        s.fill((*PAPER, 0), special_flags=pygame.BLEND_RGBA_ADD)
        return s
    return _keep(("back", size), make)


def _step(size: int, k: int) -> pygame.Surface:
    """Peeled k of STEPS: what still sticks, and the loose part folded over the crease, its paper side up."""
    def make():
        x = round(size * k / STEPS)
        s = pygame.Surface((round(size * OVER), size), pygame.SRCALPHA)
        s.blit(picture(size), (x, 0), (x, 0, size - x, size))
        if 0 < x:
            fold = pygame.transform.flip(_back(size).subsurface((0, 0, x, size)), True, False).copy()   # mirrored at the crease
            wide = max(1, round(x * CURL))                                # it curls: seen from the front it is narrower
            fold = pygame.transform.smoothscale(fold, (wide, size))
            shade = fold.copy()
            shade.fill((0, 0, 0, 70), special_flags=pygame.BLEND_RGBA_MULT)
            s.blit(shade, (x + max(1, size // 24), max(1, size // 24)))
            s.blit(fold, (x, 0))
            pygame.draw.line(s, (*FOLD, 160), (x, size * 0.3), (x, size * 0.7), max(1, size // 20))
        return s
    return _keep(("peel", size, k), make)


def _loose(size: int, k: int) -> pygame.Surface:
    return _keep(("loose", size, k), lambda: pygame.transform.rotozoom(_back(size), -TILT * k / TILTS, 1.0))


# -- drawing ------------------------------------------------------------------------------------------------------------------

def draw(c, app, game, cart: pygame.Rect, alpha: float = 1.0, dim: bool = False) -> None:
    """On the cart drawn at `cart`: the sticker at rest, being peeled, or nothing."""
    if not wanted(app):
        return
    m = peeling(app, game.key)
    if m is None and not app.state.is_favorite(game.key):
        return
    from . import sticker_place
    fx, fy, fr = sticker_place.on_cart(app, game, right=False)
    size = max(8, round(2 * fr * cart.h))
    cx, cy = cart.x + fx * cart.w, cart.y + fy * cart.h
    if m is None:
        _blit(c, picture(size, dim), cx, cy, alpha)
        return
    p = m.part(motion.now())
    if m.level == "calm":
        _blit(c, picture(size, dim), cx, cy, alpha * (1 - p))
        return
    if p < PEELED:
        q = ease_in_out(span(p, 0.0, PEELED))
        pic = _step(size, min(STEPS, int(q * STEPS + 0.5)))
        _blit(c, pic, cx + (pic.get_width() - size) / 2, cy, alpha)
        return
    q = ease_out_cubic(span(p, PEELED, 1.0))
    _blit(c, _loose(size, round(q * TILTS)), cx + size * (0.5 + CURL / 2 + 0.2 * q), cy - size * RISE * q, alpha * (1 - q))


def _blit(c, pic, cx: float, cy: float, alpha: float) -> None:
    if alpha < 0.999:
        pic = pic.copy()
        pic.set_alpha(int(255 * max(0.0, alpha)))
    c.blit(pic, (round(cx - pic.get_width() / 2), round(cy - pic.get_height() / 2)))
