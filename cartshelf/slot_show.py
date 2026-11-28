"""PC: the game that runs stays in the console bar's slot (owner, 2026-11-23, mock-up "sideways"; no Take out): its place on the shelf is a
dotted outline, the cart or disc sits in the slot with a small green light, and A (or a click) on it = back to the game. Only on the
shelf in view, with that game chosen; the bar comes up for it when it is normally hidden.

It adds no frames: the shelf's own idle pictures show it. A disc turns a few steps a second (Full only), and stops after SPIN_FOR.
Only ever used while app.playing is set (pc/playing.py): the handheld and Android never import this.
"""
from __future__ import annotations

import pygame

from . import anim, empty_shelf, motion, pointer
from .compact_look import is_compact
from .scale import px as P

HINT = ("A", "Back to game")
LIGHT = (92, 220, 132)
PEEK = 10                # units of a cart's top edge showing under the bar's upper edge
SEATED = 0.2             # of the eject: it still sits there, the black has gone
STEP_S, STEP_DEG, SPIN_FOR = 0.2, 6, 60.0


def running(app, game=None) -> bool:
    """An emulator game of ours runs (this one, when given)."""
    p = getattr(app, "playing", None)
    return p is not None and p.ended is None and (game is None or game.key == p.game.key)


def chosen(app) -> bool:
    """...and it is the game chosen on the shelf in view, and it has a slot."""
    g = app.game if app.mode == "shelf" and not is_compact(*app.canvas.get_size()) else None
    return g is not None and running(app, g) and anim.kind_of(g.system.media) != "box" and not app.fx.get("insert", app.t, g.key)


def depth() -> int:
    """How far under the bar's upper edge its top is."""
    return P(PEEK)


def hints(rows) -> tuple:
    return tuple(HINT if h[0] == "A" else h for h in rows)


def angle(app) -> float:
    p = app.playing
    if motion.level(app.cfg) != "full":
        return 0.0
    now = motion.now()
    if p.seen is None or now - p.drawn > 3.0:          # it has just come into view (again)
        p.seen = now
    p.drawn = now
    age = min(now - p.seen, SPIN_FOR)
    return -int(age / STEP_S) * STEP_DEG


def item(r, c, app, g, kind, st, floor) -> bool:
    """Instead of that game on the shelf: its outline, and (chosen) itself in the slot. False: draw it as always."""
    if not running(app, g) or kind == "box" or app.fx.get("insert", app.t, g.key):
        return False
    from .art import media_size
    w = media_size(g.system.media, st["h"])[0]
    out = empty_shelf._outline(max(8, round(w)), max(8, round(st["h"])), kind == "disc")
    rect = out.get_rect(midbottom=(round(st["x"]), round(floor - max(0.0, st["lift"]))))
    if st["dim"]:
        out = out.copy()
        out.set_alpha(120)
    c.blit(out, rect)
    pointer.hit(rect, "item", st["i"])
    if chosen(app) and g is app.game:
        _in_slot(r, c, app, g, kind, st)
    return True


def _in_slot(r, c, app, g, kind, st) -> None:
    from .bars import bar_height, bar_notch, slot_spare
    from .shelf_fx import spun
    sid = r.bar_system(app)
    bar_h = bar_height(r.theme, sid)
    h = float(r.art.get(g, st["h"], real=st.get("real", False)).get_height())
    w = r.art.get(g, h, real=st.get("real", False)).get_width()
    notch = bar_notch(r.theme, sid, r.bar_cart_w(app))
    zoom = min(1.0, 0.7 if kind == "cart" else 1.0, (notch - P(slot_spare(sid))) / max(1.0, w))
    surf = r.art.get(g, h * zoom, real=st.get("real", False))
    top = c.get_height() - bar_h
    cy = top + depth() + surf.get_height() / 2
    if kind == "disc":
        turn = angle(app)
        if turn:
            surf = spun(g, surf, turn, 1.0, True)      # a bigger picture: its corners turn
    old = c.get_clip()
    c.set_clip(pygame.Rect(0, top, c.get_width(), bar_h).clip(old))
    c.blit(surf, surf.get_rect(center=(c.get_width() // 2, round(cy))))
    c.set_clip(old)
    pointer.hit((c.get_width() / 2 - notch / 2, top, notch, bar_h), "item", st["i"])


def light(r, c, app) -> None:
    """After the bar's front: the small green light beside the slot."""
    if not chosen(app):
        return
    from .bars import bar_height, bar_notch
    sid = r.bar_system(app)
    bar_h = bar_height(r.theme, sid)
    x = c.get_width() // 2 - bar_notch(r.theme, sid, r.bar_cart_w(app)) // 2 - P(20)
    y = c.get_height() - bar_h + P(14)
    glow = pygame.Surface((P(28), P(28)), pygame.SRCALPHA)
    for rad, a in ((13, 30), (9, 60)):
        pygame.draw.circle(glow, (*LIGHT, a), (P(14), P(14)), P(rad))
    c.blit(glow, (x - P(14), y - P(14)))
    pygame.draw.circle(c, (20, 40, 28), (x, y), P(6))
    pygame.draw.circle(c, LIGHT, (x, y), P(5))
