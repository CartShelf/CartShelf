"""An empty system's shelf (owner's #19, 2026-11-23): with Show empty systems on, A opens it: three still dotted outlines in that system's
shape, a plus in the middle one that draws itself once, "Nothing here yet". Pressing the plus (A, a click, a tap) opens the ROM folder
page where the build has one (PC, Android); on the SP it is only a picture. Up / Down still skip empty shelves.

The plus draws itself only where motion.on(cfg, "empty") says so: across, then down, 400 ms; Calm: fades in, 150 ms; else it is there.
"""
from __future__ import annotations

import math

import pygame

from . import add_system, anim, motion, pointer
from .anim import ease_out_cubic, span
from .art import media_size
from .scale import px as P

ON: tuple = ("lite", "pc", "android")  # builds that open an empty shelf (owner's OK of the real renders, 2026-11-23)
SECONDS, CALM = 0.40, 0.15
ACROSS, DOWN = (0.0, 0.55), (0.45, 1.0)
GREY, CREAM = (150, 150, 165), (240, 236, 226)
TITLE = "Nothing here yet"
COMPACT = "Nothing here yet. Add games, then rescan."
HINTS = (("B", "Back"), ("L", "Search"), ("START", "Menu"))
ADD = ("A", "Add games")
PLUS = 0.30                            # of the middle outline's height
_cache: dict = {}


def shows(app, shelf) -> bool:
    """This shelf has nothing at all and is drawn like this, only with Show empty systems on (off by default) or
    the system added (add_system.py): a system with a ROM folder, not the PC's store shelves or own folders."""
    system = getattr(shelf, "system", None)
    return bool(getattr(app, "build", "") in ON and system is not None and system.extensions and not shelf.games
                and not app.library.get(system.id)
                and (app.cfg.show_empty_systems or system.id in add_system.shown(app.cfg)))


def opened(app):
    """The plus's motion for a shelf just opened, or None."""
    level = motion.on(app.cfg, "empty")
    return motion.Timed(SECONDS if level == "full" else CALM, motion.now()) if level else None


def can_add(app) -> bool:
    return getattr(app, "build", "") in ("pc", "android") and not app.kiosk.locked


def add(app) -> None:
    """A on the plus: the ROM folder page."""
    if not can_add(app):
        return
    if app.build == "pc":
        from . import rom_setup
        page = rom_setup.page(app, first=False)
    else:
        from .android import first_run
        page = first_run.page(app)
    app.menu = page.load()


def action(app, a: str) -> None:
    """The shelf's buttons: the rest of them need a game."""
    if a in ("up", "down"):
        app.sounds.play_nav("change")
        app.switch_shelf(-1 if a == "up" else 1)
    elif a == "b":
        app.sounds.play_nav("back")
        app.mode, app.home_i = "home", app.shelf_i
        app.state.save()
    elif a == "l":
        app.open_search("")
    elif a == "a" and can_add(app):
        app.sounds.play_nav("select")
        add(app)


def hints(app) -> tuple:
    return (ADD, *HINTS) if can_add(app) else HINTS


def line(shelf) -> str:
    return f"Put games in the {shelf.system.id} folder, then rescan."


# -- drawing ---------------------------------------------------------------------------------------------------------------

def _outline(w: int, h: int, disc: bool):
    """Dotted, see-through, kept."""
    key = (w, h, disc, P(100))
    got = _cache.get(key)
    if got is None:
        thick, dash, gap = max(1, P(2)), P(9), P(7)
        got = pygame.Surface((w, h), pygame.SRCALPHA)
        if disc:
            r = min(w, h) / 2 - thick
            n = max(8, round(2 * math.pi * r / (dash + gap)))
            for k in range(n):
                a, b = 2 * math.pi * k / n, 2 * math.pi * (k + dash / (dash + gap)) / n
                pts = [(w / 2 + r * math.cos(a + (b - a) * j / 4), h / 2 + r * math.sin(a + (b - a) * j / 4)) for j in range(5)]
                pygame.draw.lines(got, GREY, False, pts, thick)
        else:
            for along, vertical, at in ((w, False, 0), (w, False, h - thick), (h, True, 0), (h, True, w - thick)):
                n = max(2, round((along + gap) / (dash + gap)))
                step = (along - dash) / (n - 1)
                for k in range(n):
                    p = round(k * step)
                    got.fill(GREY, (at, p, thick, dash) if vertical else (p, at, dash, thick))
        if len(_cache) > 24:
            _cache.clear()
        _cache[key] = got
    return got


def outlines(c, media: str, centre: float, floor: float, tall: float, room: float):
    """Three outlines standing on `floor`; the middle one's rect. `tall`: its height; `room`: how wide it may be."""
    from .ui import NEIGHBOUR
    w = media_size(media, tall)[0]
    if w > room:
        tall, w = tall * room / w, room
    disc = anim.kind_of(media) == "disc"
    side = w * NEIGHBOUR
    mid = None
    for d in (-1, 1, 0):
        k = NEIGHBOUR if d else 1.0
        pic = _outline(max(8, round(w * k)), max(8, round(tall * k)), disc)
        x = centre + d * (w / 2 + side / 2 + P(22))
        rect = pic.get_rect(midbottom=(round(x), round(floor)))
        c.blit(pic, rect)
        mid = rect if d == 0 else mid
    return pygame.Rect(mid)


def plus(c, rect, m, level: str) -> None:
    t = motion.now()
    p = m.part(t) if m is not None else 1.0
    size, thick = round(rect.h * PLUS), max(2, P(4))
    x, y = rect.center
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    across = down = 1.0
    if m is not None and level == "full":
        across, down = ease_out_cubic(span(p, *ACROSS)), ease_out_cubic(span(p, *DOWN))
    if across > 0:
        s.fill(CREAM, (round(size * (1 - across) / 2), (size - thick) // 2, max(1, round(size * across)), thick))
    if down > 0:
        s.fill(CREAM, ((size - thick) // 2, round(size * (1 - down) / 2), thick, max(1, round(size * down))))
    if m is not None and level == "calm":
        s.set_alpha(int(255 * p))
    pic = pointer.squeezed(s, "action", "a")           # Android: under a finger
    c.blit(pic, (x - size // 2, y - size // 2) if pic is s else pic.get_rect(center=(x, y)))


def _plus(c, app, rect) -> None:
    m, level = app.empty_move, motion.on(app.cfg, "empty")
    if m is not None and (not level or m.part(motion.now()) >= 1):
        app.empty_move = m = None
    plus(c, rect, m, level)
    if can_add(app):
        pointer.hit(rect, "action", "a")


def draw(r, c, app, shelf, off: float) -> None:
    """The wide shelf: outlines, plus and the two lines."""
    from .config import zoom_factor
    from .ui import FLOOR, box_height
    media = shelf.system.media
    rect = outlines(c, media, r.w / 2 + off, P(FLOOR) - P(7), box_height(media, zoom_factor(app.cfg.games_zoom)), r.w * 0.6)
    _plus(c, app, rect)
    r._centered(c, TITLE, P(34), P(376) - r._lift, (250, 248, 240), mid=r._middle)
    r._centered(c, line(shelf), P(20), P(412) - r._lift, (200, 198, 190), shadow=False, mid=r._middle)


def draw_compact(c, app, shelf, floor: float, big: float) -> None:
    """Upright / cover: outlines and plus (compact_look draws the words)."""
    rect = outlines(c, shelf.system.media, c.get_width() / 2, floor - P(1), big, c.get_width() * 0.4)
    _plus(c, app, rect)

