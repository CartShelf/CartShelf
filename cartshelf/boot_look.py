"""The start-up screen's progress (owner, 2026-11-22: "can the retro shelf launch screen have a
loading progress bar? maybe similar to the rescan games progress bar?"; shown A plain bar /
B the cases fill in / C the logo's shelf is the bar, chose "B cases fill in").

On CartShelf's own start-up screen the logo IS the progress: it starts faded and its nine cases
light up in full colour one at a time, left to right, as start-up goes on (the shelf line stays
solid); the step's name sits under "CartShelf". With the owner's own splash.png (no logo) a
plain cream bar is drawn instead (the features session's first version).
App.splash draws the start-up picture once; App._boot_step redraws it plus this for each step.
"""
from __future__ import annotations

import logging
from .record import record   # (not dataclasses: no exec() at import, 4b)

import pygame

from .art import text
from .scale import px as P

CREAM = (240, 236, 226)
TRACK = (66, 66, 78)
GREY = (170, 170, 180)
BAR_W, BAR_H = 280, 8
FADED = 60                  # alpha of a case that hasn't lit up yet

@record(frozen=True)
class Place:
    """Where CartShelf's own start-up picture has its logo (its size, its corner), its name and its progress (tops, canvas pixels)."""
    zoom: float
    at: tuple
    title_y: int
    bar_y: int


_places: dict = {}
PLACE = [None]              # Android: place(w, h) -> Place, where Android's own picture had the logo (android/start_picture.py)


def place(w: int, h: int) -> Place:
    if PLACE[0] is not None:
        return PLACE[0](w, h)
    key = (w, h, P(1000))
    if key not in _places:
        from . import logo
        full = logo.draw()
        _places[key] = Place(1.0, ((w - full.get_width()) // 2, h // 2 - full.get_height() - P(4)), h // 2 + P(14), h // 2 + P(78))
    return _places[key]


_cache: dict = {}
_log = logging.getLogger(__name__)


def _case_columns(zoom: float = 1.0):
    """The logo's nine cases as x ranges (logo.py's layout at the canvas scale, project B), left to right."""
    from . import logo
    cols = []
    x = 20
    for _ in logo.TALL:
        cols.append((x, x + logo.TALL_W))
        x += 32
    lean = pygame.transform.rotate(pygame.Surface((logo.TALL_W, logo.LEAN[1])), logo.LEAN[2])
    cols.append((x, x + lean.get_width()))
    x += lean.get_width() + 8
    for _ in logo.SMALL:
        cols.append((x, x + logo.SMALL_W))
        x += 23
    return [(P(a * zoom), P(b * zoom)) for a, b in cols]


def _pieces(w: int, h: int, style: str = "walnut"):
    """(full logo, faded logo, logo position, the backdrop behind the logo), made once."""
    key = (w, h, style)
    got = _cache.get(key)
    if key in _cache and got is None:
        raise OSError("start-up picture unavailable")    # failed once: don't retry every step
    if got is None:
        from . import logo, scene
        where = place(w, h)
        full = logo.draw(where.zoom)
        faded = full.copy()
        faded.fill((255, 255, 255, FADED), special_flags=pygame.BLEND_RGBA_MULT)
        box = pygame.Rect(where.at, full.get_size()).clip(pygame.Rect(0, 0, w, h))
        at = where.at                                     # as App.splash
        back = scene.backdrop(w, h)                       # as App.splash (the fixed walnut desk)
        back = back.subsurface(box).copy()
        got = _cache[key] = (full, faded, at, (back, box.topleft))
    return got


def _logo_progress(c, fraction: float, style: str = "walnut") -> None:
    from . import logo
    w, h = c.get_size()
    full, faded, (lx, ly), back = _pieces(w, h, style)
    c.blit(*back)                                # the start-up picture without its logo
    c.blit(faded, (lx, ly))
    zoom = place(w, h).zoom
    cols = _case_columns(zoom)
    lit = min(len(cols), int(round(max(0.0, min(1.0, fraction)) * len(cols))))
    base = P(logo.BASE * zoom) + P(2 * zoom)
    for x0, x1 in cols[:lit]:
        c.blit(full, (lx + x0, ly), pygame.Rect(x0, 0, x1 - x0, base))
    c.blit(full, (lx, ly + base), pygame.Rect(0, base, full.get_width(), full.get_height() - base))


def draw(c, fraction: float, label: str, y: int, style: str = "walnut") -> None:
    """Progress for one start-up step. `y` = where App.splash put the bar (under the name);
    `style` = the backdrop (Interface > Backdrop, scene.BACKDROPS)."""
    w, h = c.get_size()
    own_screen = y == place(w, h).bar_y             # CartShelf's own start-up screen (App.splash)
    try:
        if own_screen:
            _logo_progress(c, fraction, style)
            t = text(P(16), label, GREY)
            c.blit(t, ((w - t.get_width()) // 2, y + P(2)))
            return
    except Exception as exc:                     # noqa: BLE001 - a progress bar must never stop start-up
        _cache[(w, h, style)] = None                    # (no start-up picture, or anything else): plain bar below
        _log.warning("start-up progress look not drawn: %s", exc)
    bar_w, bar_h = P(BAR_W), P(BAR_H)
    x = (w - bar_w) // 2
    pygame.draw.rect(c, TRACK, (x, y, bar_w, bar_h), border_radius=bar_h // 2)
    fill = int(bar_w * max(0.0, min(1.0, fraction)))
    if fill > 0:
        pygame.draw.rect(c, CREAM, (x, y, max(bar_h, fill), bar_h), border_radius=bar_h // 2)
    t = text(P(16), label, GREY)
    c.blit(t, ((w - t.get_width()) // 2, y + bar_h + P(10)))
