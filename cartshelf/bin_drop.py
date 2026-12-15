"""Into the bin (owner's #15, 2026-11-23, "bin2"; every build, simpler on the SP): after a move to the trash / Recycle Bin that really worked.
A bin rises from the bottom edge (0-16% of 700 ms), its lid opens outwards, the cart tips over, shrinks and falls in (16-58%), the lid shuts,
the next game slides to the middle (62-94%) and the bin sinks. The bin and its lid are drawn last, in front of the shelf, the carts and the
bar. SP ("lite"): the cart drops straight, in three sizes; the neighbours keep their size. Calm: the cart fades out, 200 ms. Off: as before.
The last game of a shelf: the bin alone, over the Systems page. Any press: everything in place. Which builds: motion.MOVES, "bin".
"""
from __future__ import annotations

import math
from .record import record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import motion
from .anim import ease_in_cubic, ease_in_out, ease_out_cubic, span
from .scale import px as P, pxf

SECONDS, CALM = 0.70, 0.20
RISE, OPEN, FALL, SHUT, SLIDE, SINK = (0.0, 0.16), (0.06, 0.20), (0.16, 0.58), (0.56, 0.66), (0.62, 0.94), (0.90, 1.0)
TOP, BOTTOM, TALL, EDGE = 117, 96, 90, 5          # the bin, handheld units: its widths, height, room under it
LID, THICK, ANGLE, STEPS = 130, 9, 118.0, 6
TURN, SMALL = 70.0, 0.50
STEEL, DARK, RIB, RIM = (108, 112, 126), (84, 88, 102), (58, 60, 74), (128, 132, 150)
COVERS = ("menu", "entry", "wizard", "page", "studio", "search", "scanning", "switcher", "desk_editor", "pending", "resume_prompt", "loading")
_cache: dict = {}


@record
class Drop(motion.Timed):
    level: str = "full"
    lite: bool = False
    shelf: str = ""                   # its id; "" = the last game: the bin over the Systems page
    index: int = 0                    # the game now in the middle
    side: int = 0                     # 1 = it comes from the right, -1 = from the left, 0 = nothing slides
    cart: object = None
    at: tuple = ()                    # the cart's middle
    sizes: object = None              # SP: its three sizes


def before(app, game):
    """The game is in the trash but still on the shelf: what the motion needs of it, or None."""
    level = motion.on(app.cfg, "bin")
    if not level or app.mode != "shelf" or app.game is None or app.game.key != game.key:
        return None
    pic, at = _place(app, game)
    made = _ready.pop("sizes", None)
    return Drop(SECONDS if level == "full" else CALM, motion.now(), level=level, lite=motion.build(app.cfg) == "lite", shelf=app.shelf.id,
                index=app.index, cart=pic, at=at, sizes=made[1] if made is not None and made[0] is pic else None)


_ready: dict = {}


def ahead(app, game) -> None:
    """While the button on the confirm page is held: one of the motion's pictures a frame (the SP: the first frame took 26-34 ms, the worst 36,
    in the bench of e5f0056)."""
    if motion.on(app.cfg, "bin") != "full" or app.mode != "shelf" or app.game is None or app.game.key != game.key:
        return
    lite = motion.build(app.cfg) == "lite"
    if _once("can", can):
        return
    if _once("flat", lambda: _keep("flat", _flat)):
        return
    for k in range(STEPS if lite else 0):
        if _once(("lid", k), lambda k=k: lid(ANGLE * k / (STEPS - 1))):
            return
    if lite and "sizes" not in _ready:
        pic, _ = _place(app, game)
        _ready["sizes"] = (pic, _sizes(pic))


def _once(what, make) -> bool:
    """True = made just now."""
    key = (what, P(1000))
    if key in _made:
        return False
    make()
    _made.add(key)
    return True


_made: set = set()


def _sizes(pic) -> list:
    cw, ch = pic.get_size()
    end = _end(cw, ch)
    return [pic] + [pygame.transform.smoothscale(pic, (max(1, round(cw * f)), max(1, round(ch * f)))) for f in ((1 + end) / 2, end)]


def _end(cw: int, ch: int) -> float:
    return min(SMALL, P(BOTTOM) * 0.75 / max(1, cw), P(TALL) * 0.8 / max(1, ch))


def after(app, m) -> None:
    """It is off the shelf."""
    app.bin_drop = None
    if m is None:
        return
    if app.mode == "home":
        if m.level != "full":
            return
        m.shelf, m.cart = "", None
    elif app.shelf is None or app.shelf.id != m.shelf or not app.shelf.games:
        return
    else:
        k, m.index = m.index, app.index
        m.side = 1 if m.index == k else -1 if m.index == k - 1 else 0
        app.cam = float(m.index)
    m.made = motion.now()
    app.bin_drop = m


def drop(app) -> None:
    app.bin_drop = None


def now(app):
    m = app.bin_drop
    if m is None:
        return None
    here = app.mode == "home" if not m.shelf else (app.mode == "shelf" and app.shelf is not None and app.shelf.id == m.shelf
                                                   and app.index == m.index)
    if not here or not m.running(motion.now()) or any(getattr(app, k, None) for k in COVERS if k != "page" or m.start is not None):
        app.bin_drop = None
        return None
    return m


def running(app) -> bool:
    return now(app) is not None


def part(m) -> float:
    return m.part(motion.now())


# -- the shelf meanwhile -----------------------------------------------------------------------------------------------------

def shift(app, i: int) -> float:
    """How many places game i of the shelf still is from its own (shelf_fx.py, compact_look.py)."""
    m = now(app)
    if m is None or not m.shelf or not m.side or (i - m.index) * m.side < 0:
        return 0.0
    q = 0.0 if m.level != "full" else ease_in_out(span(part(m), *SLIDE))
    return m.side * (1.0 - q)


def same_size(app) -> bool:
    """SP: the neighbours aren't resized on their way."""
    m = now(app)
    return m is not None and m.lite


def title(app) -> float:
    """How much of the title shows (the wide look, where the bin stands over it)."""
    m = now(app)
    w, h = app.canvas.get_size()
    if m is None or not m.shelf or m.level != "full" or w * 2 < h * 3:
        return 1.0
    p = part(m)
    return max(1 - span(p, 0.0, 0.10), span(p, 0.92, 1.0))


def _place(app, game) -> tuple:
    """(its picture, its middle) on the shelf."""
    from . import compact_look
    from .config import zoom_factor
    from .ui import FLOOR, box_height
    r = app.renderer
    w, h = app.canvas.get_size()
    if compact_look.is_compact(w, h):
        lay = compact_look.layout(h, app)
        pic = r.art.get(game, lay["big"])
        if pic.get_width() > w * compact_look.WIDEST + 1:
            pic = r.art.get(game, pic.get_height() * w * compact_look.WIDEST / pic.get_width())
        return pic, (w / 2, lay["floor"] - pic.get_height() / 2 - pxf(16))
    real = getattr(app.shelf, "real", False)
    tall = box_height(game.system.media, zoom_factor(app.cfg.games_zoom), real)
    return r.art.get(game, tall, real=real), (w / 2, P(FLOOR) - tall / 2 - pxf(16))


# -- the bin ------------------------------------------------------------------------------------------------------------------

def _keep(key, make):
    key = (key, P(1000))
    got = _cache.get(key)
    if got is None:
        if len(_cache) > 80:
            _cache.clear()
        got = _cache[key] = make()
    return got


def can() -> pygame.Surface:
    def make():
        k = 3
        w, h, low = P(TOP) * k, P(TALL) * k, P(BOTTOM) * k
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        d = (w - low) / 2
        pygame.draw.polygon(s, STEEL, [(0, 0), (w, 0), (w - d, h), (d, h)])
        pygame.draw.polygon(s, DARK, [(w * 0.78, 0), (w, 0), (w - d, h), (w * 0.74, h)])
        for f in (0.25, 0.5, 0.75):
            x0, x1 = w * f, w * 0.5 + (f - 0.5) * low * 0.92
            pygame.draw.line(s, RIB, (x0, h * 0.14), (x1, h * 0.88), max(2, P(6) * k))
        pygame.draw.line(s, RIM, (0, P(1) * k), (w, P(1) * k), max(2, P(3) * k))
        return pygame.transform.smoothscale(s, (P(TOP), P(TALL)))
    return _keep("can", make)


def _flat() -> pygame.Surface:
    """The lid shut, its left end at the picture's middle (it turns round that), three times as large."""
    k = 3
    n = 2 * (P(LID) + P(12))
    s = pygame.Surface((n * k, n * k), pygame.SRCALPHA)
    x, y = n * k // 2, n * k // 2
    pygame.draw.rect(s, STEEL, (x + P(50) * k, y - P(9) * k, P(30) * k, P(8) * k), border_radius=P(4) * k)
    pygame.draw.rect(s, RIM, (x, y - P(THICK) * k // 2, P(LID) * k, P(THICK) * k), border_radius=P(4) * k)
    return s


def lid(angle: float) -> pygame.Surface:
    a = int(round(angle / 2)) * 2
    big = _keep("flat", _flat)
    return _keep(("lid", a), lambda: pygame.transform.rotozoom(big, a, 1 / 3))


def _bin_at(c, p: float) -> tuple:
    w, h = c.get_size()
    up = ease_out_cubic(span(p, *RISE)) * (1 - ease_in_cubic(span(p, *SINK)))
    pic = can()
    full = pic.get_height() + P(EDGE) + 2 * P(THICK)
    return (w - pic.get_width()) // 2, round(h - P(EDGE) - pic.get_height() + full * (1 - up))


def _paint(c, at, p: float, lite: bool) -> None:
    c.blit(can(), at)
    opened = ease_in_out(span(p, *OPEN)) * (1 - ease_in_out(span(p, *SHUT)))
    if lite:
        opened = round(opened * (STEPS - 1)) / (STEPS - 1)
    s = lid(ANGLE * opened)
    c.blit(s, s.get_rect(center=(at[0] - (P(LID) - P(TOP)) // 2, at[1] - P(THICK) // 2)))


def _falling(c, m, p: float, top: int) -> None:
    q = span(p, *FALL)
    if m.cart is None or q >= 1:
        return
    x, y0 = m.at
    cw, ch = m.cart.get_size()
    end = _end(cw, ch)
    y = y0 + (top + P(TALL) * 0.55 - y0) * ease_in_cubic(q) - P(8) * math.sin(math.pi * min(1.0, q * 2))
    if m.lite:
        if m.sizes is None:
            m.sizes = _sizes(m.cart)
        pic = m.sizes[min(2, int(q * 3))]
    elif q <= 0:
        pic = m.cart
    else:
        pic = pygame.transform.rotozoom(m.cart, -TURN * ease_in_out(min(1.0, q * 1.1)), 1 + (end - 1) * ease_in_out(min(1.0, q * 1.15)))
    c.blit(pic, pic.get_rect(center=(round(x), round(y))))


def draw(c, app) -> None:
    """Over the finished shelf (before the messages)."""
    m = now(app)
    if m is None:
        return
    p = part(m)
    if m.level != "full":
        if m.cart is not None:
            pic = m.cart.copy()
            pic.set_alpha(round(255 * (1 - p)))
            c.blit(pic, pic.get_rect(center=(round(m.at[0]), round(m.at[1]))))
        return
    at = _bin_at(c, p)
    _falling(c, m, p, at[1])
    _paint(c, at, p, m.lite)
