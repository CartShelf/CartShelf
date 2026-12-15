"""L2 / R2 jumps and their tab (owner's #11, 2026-11-23, "main four"): on a shelf sorted A-Z, by release year, by cart shape or favourites
first, a jump goes to the next group of that sort (letter, year, shape; all favourites, then letters), on every build; with the other
sorts it compares first letters, as before. The tab (motion.py, "tab"): a yellow tab with the letter, the year, the shape's outline or a
star pops up behind the chosen cart (0-150 ms, a tiny overshoot), rides in with it, and goes at 450-600 ms. A second jump: it stays up,
its words change, the time starts again. Any other press, another game or a page over the shelf: gone at once. Calm the same, Off none.
"""
from __future__ import annotations

import math
from .record import record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import anim, motion, sorting
from .anim import clamp, ease_in_cubic, span
from .art import font, text
from .scale import px as P

UP, DOWN, SECONDS = 0.15, 0.45, 0.60
YELLOW, INK = (240, 186, 80), (24, 24, 30)
TALL, WIDE, PAD, BEHIND = 44, 62, 12, 26          # handheld units: seen above the cart, at least this wide, beside words, behind the cart
_cache: dict = {}


@record
class Tab(motion.Timed):
    key: str = ""
    label: tuple = ("text", "")


def sort_here(app) -> str:
    """The shelf's sort when a jump follows it, else ""."""
    shelf = app.shelf
    if shelf is None or shelf.id in sorting.FIXED:
        return ""
    name = app.sort_of(shelf.id)
    return name if name in ("az", "year", "shape", "favorites") else ""


def group(app, game, name: str) -> tuple:
    """(the group's key, its tab's label) of `game` on a shelf sorted by `name` ("" = first letters, no tab)."""
    letter = sorting.title_key(game)[:1].upper()            # (as A-Z sorts it: "The Legend of Zelda" is under L)
    if name == "year":
        year = getattr(game, "year", None)
        return ("year", year), ("text", str(year) if year else "No year")
    if name == "shape":
        return ("shape", game.system.media), ("shape", game.system.media)
    if name == "favorites" and app.state.is_favorite(game.key):
        return ("star",), ("star", "")
    return ("letter", letter), ("text", letter)


def target(app, way: int) -> int:
    """Where R2 (1) / L2 (-1) goes: the next group's first game (round to the first); this group's first, then the one before's."""
    games, i, name = app.shelf.games, app.index, sort_here(app)
    key = [group(app, g, name)[0] for g in games]
    if way > 0:
        return next((j for j in range(i + 1, len(games)) if key[j] != key[i]), 0)
    if not (i > 0 and key[i - 1] == key[i]):
        i = (i - 1) % len(games)
    while i > 0 and key[i - 1] == key[i]:
        i -= 1
    return i


def show(app) -> None:
    """After a jump."""
    old, app.jump_tab = now(app, moved=True), None
    name = sort_here(app)
    if not name or not motion.on(app.cfg, "tab") or app.game is None:
        return
    if len({group(app, g, name)[0] for g in app.shelf.games}) < 2:
        return
    t = motion.now()
    app.jump_tab = Tab(SECONDS, t, key=app.game.key, label=group(app, app.game, name)[1])
    if old is not None and old.start is not None:
        app.jump_tab.start = t - min(UP, t - old.start)            # it is up already (or on its way)


def drop(app, a: str) -> None:
    """Any press but another jump."""
    if a not in ("l2", "r2"):
        app.jump_tab = None


def now(app, moved: bool = False):
    m = app.jump_tab
    if m is None:
        return None
    if app.mode != "shelf" or not m.running(motion.now()) or (not moved and (app.game is None or app.game.key != m.key)):
        app.jump_tab = None
        return None
    return m


def running(app) -> bool:
    return now(app) is not None


def rise(age: float) -> float:
    """How far it is up: 0..1, a little over on the way."""
    if age < UP:
        p = clamp(age / UP)
        return 1 + 2.2 * (p - 1) ** 3 + 1.2 * (p - 1) ** 2
    return 1 - ease_in_cubic(span(age, DOWN, SECONDS))


# -- drawing ------------------------------------------------------------------------------------------------------------------

def _keep(key, make):
    got = _cache.get(key)
    if got is None:
        if len(_cache) > 120:
            _cache.clear()
        got = _cache[key] = make()
    return got


def silhouette(media: str, tall: int) -> pygame.Surface:
    """The cart's outline in ink, its label (a disc's hub) cut out."""
    from .art import MEDIA, template
    from .sticker_place import _shape
    shape = _shape(media)
    w = max(1, round(shape.get_width() * tall / shape.get_height()))
    k = 3
    big = pygame.transform.smoothscale(shape, (w * k, tall * k))
    ink = pygame.mask.from_surface(big, 127).to_surface(setcolor=(*INK, 255), unsetcolor=(0, 0, 0, 0))
    s = pygame.Surface(ink.get_size(), pygame.SRCALPHA)
    s.blit(ink, (0, 0))
    if anim.kind_of(media) == "disc":
        pygame.draw.circle(s, (0, 0, 0, 0), (w * k // 2, tall * k // 2), max(2, round(tall * k * 0.17)))
    else:
        t = template(media)
        x, y, lw, lh = t[1] if t else MEDIA.get(media, MEDIA["port"])[1]
        s.fill((0, 0, 0, 0), (round(x * w * k), round(y * tall * k), round(lw * w * k), round(lh * tall * k)))
    return pygame.transform.smoothscale(s, (w, tall))


def _face(label: tuple) -> pygame.Surface:
    kind, what = label
    if kind == "shape":
        return silhouette(what, P(24))
    if kind == "star":
        from .ui import star
        r = P(14)
        s = pygame.Surface((6 * r, 6 * r), pygame.SRCALPHA)
        star(s, (3 * r, 3 * r + r * 0.2), 3 * r, INK)
        return pygame.transform.smoothscale(s, (2 * r, 2 * r))
    size = P(28) if len(what) == 1 else P(22)
    return text(size, what, INK) if what else font(size).render(" ", True, INK)


def picture(label: tuple) -> pygame.Surface:
    def make():
        face = _face(label)
        w, h = max(P(WIDE) if label[0] != "shape" else 0, face.get_width() + 2 * P(PAD)), P(TALL) + P(BEHIND)
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(s, YELLOW, s.get_rect(), border_top_left_radius=P(10), border_top_right_radius=P(10))
        s.blit(face, ((w - face.get_width()) // 2, (P(TALL) - face.get_height()) // 2))
        return s
    return _keep((label, P(100)), make)


def draw(c, app, game, x: float, top: float) -> None:
    """Before the chosen cart, which is drawn at centre x with its top at `top`."""
    m = now(app)
    if m is None or game.key != m.key:
        return
    m.part(motion.now())
    up = rise(motion.now() - m.start)
    if up <= 0:
        return
    pic = picture(m.label)
    y = top - P(TALL) * up
    old = c.get_clip()
    c.set_clip(pygame.Rect(0, 0, c.get_width(), math.ceil(top + P(BEHIND))).clip(old))       # nothing of it below the cart's top part
    c.blit(pic, (round(x - pic.get_width() / 2), round(y)))
    c.set_clip(old)
