"""Off the shelf, onto the desk (owner's #22, 2026-11-23; PC and the phone held sideways): Y on a shelf. The chosen cart lifts, turns
7 degrees and travels to its place in the Cart Editor, its neighbours step aside, the desk fades in and the panel slides in from the
right. 300 ms; Back is the same backwards. A press ends it and works at once. Calm, and screens narrower than 3:2: a 150 ms crossfade.
Off: as before. The shelf under it is the live one (ui._scene); only the editor's page and the desk are pictures, made once per motion.
Which builds have it: motion.MOVES, "desk".
"""
from __future__ import annotations

import math
from .record import record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import motion, pointer
from .anim import clamp, ease_in_out, span
from .scale import px as P

SECONDS, CALM = 0.30, 0.15
PANEL_FROM = 0.15                     # the panel starts
DESK = (0.10, 0.90)                   # the desk fades in
ASIDE = 0.22                          # how far the neighbours go, as a part of the width
LIFT = 10                             # the cart's way curves up by this much (handheld units)
BARE = 0.35                           # the star and the seal have gone from the cart by then
TURN = 7.0                            # studio._tilt


@record
class Move(motion.Timed):
    studio: object = None
    way: int = 1                      # 1 = opening, -1 = Back
    level: str = "full"
    cart: object = None               # the game's full-size picture
    page: object = None               # the editor's page without its cart (Calm: with it)
    desk: object = None               # the desk alone
    hits: tuple = ()                  # what can be clicked on that page
    place: dict | None = None         # the chosen cart on the shelf, this frame
    q: float = 0.0                    # 0 = on the shelf, 1 = on the desk


def opened(app) -> None:
    """Y on a shelf has just opened the Cart Editor."""
    app.studio_move = None
    level = motion.on(app.cfg, "desk")
    st = app.studio
    if level and st is not None and app.mode == "shelf" and app.game is not None and app.game.key == st.game.key:
        app.studio_move = Move(SECONDS if level == "full" else CALM, motion.now(), studio=st, level=level)


def closing(app, st) -> None:
    """Back on the Cart Editor's first page, before it closes."""
    app.studio_move = None
    level = motion.on(app.cfg, "desk")
    if not (level and app.mode == "shelf" and app.menu is None and app.game is not None and app.game.key == st.game.key):
        return
    m = Move(SECONDS if level == "full" else CALM, motion.now(), studio=st, way=-1, level=level)
    _pictures(app.renderer, app, m, app.canvas.get_size())
    app.studio_move = m


def drop(app) -> None:
    app.studio_move = None


def now(app):
    m = app.studio_move
    if m is None:
        return None
    here = app.studio is m.studio and m.studio.page == "list" if m.way > 0 else app.studio is None and app.menu is None
    if not (here and app.mode == "shelf" and app.game is not None and app.game.key == m.studio.game.key
            and m.running(motion.now())):
        app.studio_move = None
        return None
    return m


def running(app) -> bool:
    return now(app) is not None


def _calm(r, m) -> bool:
    if m.level != "full" or r.w * 2 < r.h * 3:
        return True
    if getattr(m.studio.app, "build", "") != "android":
        return False
    from .android import cart_touch                # under a finger the bench and the panel are elsewhere: the calm way
    return cart_touch.wanted(m.studio.app, m.studio)


def _pictures(r, app, m, size) -> None:
    from . import studio
    calm = _calm(r, m)
    m.page = pygame.Surface(size)
    n = len(pointer._hits)
    studio.draw(r, m.page, app, m.studio, cart=calm)
    m.hits = tuple(pointer._hits[n:])
    del pointer._hits[n:]
    if not calm:
        m.desk = pygame.Surface(size)
        m.desk.blit(studio.mat(*size, style=getattr(app.cfg, "backdrop", "walnut")), (0, 0))
        left = pygame.Rect(0, 0, P(studio.PANEL_X) + size[0] - P(720), size[1])
        m.desk.blit(m.page, left, left)
        m.cart = r.art._base(m.studio.game)


def draw(r, c, app) -> bool:
    """The whole screen (without the overlays) while it runs; False = not running: draw as always."""
    m = now(app)
    if m is None:
        return False
    if m.page is None or m.page.get_size() != c.get_size():
        _pictures(r, app, m, c.get_size())
    t = m.part(motion.now())
    if t >= 1:
        app.studio_move = None
        return False
    p = t if m.way > 0 else 1 - t
    m.q, m.place = ease_in_out(p), None
    n = len(pointer._hits)
    _shelf(r, c, app)
    if m.way > 0:
        pointer._hits[n:] = m.hits                  # a tap is the editor's already
    if _calm(r, m):
        m.page.set_alpha(round(255 * p))
        c.blit(m.page, (0, 0))
        m.page.set_alpha(None)
        return True
    from . import studio
    w, h = c.get_size()
    m.desk.set_alpha(round(255 * ease_in_out(span(p, *DESK))))
    c.blit(m.desk, (0, 0))
    m.desk.set_alpha(None)
    left = P(studio.PANEL_X) + w - P(720)
    x = left + round((w - left) * (1 - ease_in_out(span(p, PANEL_FROM, 1.0))))
    if x < w:
        c.blit(m.page, (x, 0), (left, 0, w - x, h))
    _cart(r, c, app, m)
    return True


def _shelf(r, c, app) -> None:
    from . import art, compact_look
    r.art.focus = app.game.key
    art.DRAFT[0], art.EXACT_LEFT[0] = False, 2
    r._backdrop = None
    if compact_look.is_compact(r.w, r.h):
        compact_look.draw(r, c, app)
    else:
        r._scene(c, app)
        r._demo_note(c, app)


def on_shelf(app):
    """The motion, while the shelf under it is drawn (shelf_fx.draw_media)."""
    m = app.studio_move
    return m if m is not None and m.level == "full" and m.desk is not None and m.page is not None else None


def item(m, c, g, st, floor, sel: int) -> bool:
    """One game on that shelf: its neighbours step aside; True = the chosen one, which travels (not drawn here)."""
    if g.key != m.studio.game.key:
        st["x"] += math.copysign(ASIDE * c.get_width() * m.q, st.get("i", sel) - sel)
        return False
    m.place = st
    st["cy_rest"] = floor - st["h"] / 2 - st["lift"]
    from .art import media_size
    from .shelf_fx import shadow
    dark = 1 - span(m.q, 0.0, BARE)
    if dark > 0:
        sw = media_size(g.system.media, st["h"])[0] * 1.1
        c.blit(shadow(int(sw), int(110 * dark)), (st["x"] - sw / 2, floor - P(8)))
    return True


def _cart(r, c, app, m) -> None:
    from . import studio
    from .shelf_fx import _award_seal
    from . import star_sticker
    g, pic, st, q = m.studio.game, m.cart, m.place, m.q
    cx, cy = P(studio.CART_X) + studio._off(c) // 2, P(studio.CART_Y)
    k = studio.tilt_scale(pic, g.system.media)
    if st is None:                                  # its place isn't on the screen: it is on the desk at once
        x, y, zoom, angle = cx, cy, k, TURN
    else:
        tall = max(8, int(round(st["h"] / 4)) * 4)                      # as ArtCache.get
        zoom = tall / pic.get_height()
        a0 = (st["angle"] + 180) % 360 - 180
        x, y = st["x"] + (cx - st["x"]) * q, st["cy_rest"] + (cy - st["cy_rest"]) * q - P(LIFT) * math.sin(math.pi * clamp(q))
        zoom, angle = zoom + (k - zoom) * q, a0 + (TURN - a0) * q
    shown = pygame.transform.rotozoom(pic, angle, zoom)
    c.blit(shown, (round(x - shown.get_width() / 2), round(y - shown.get_height() / 2)))
    bare = 1 - span(q, 0.0, BARE)
    if st is not None and bare > 0:
        w, h = pic.get_width() * zoom, pic.get_height() * zoom
        box = pygame.Rect(int(x - w / 2), int(y - h / 2), int(w), int(h))
        star_sticker.draw(c, app, g, box, bare)
        _award_seal(c, g, box, bare, app)
