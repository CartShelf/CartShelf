"""Sort shuffle (owner's animation #10, 2026-11-23, as drawn): after R1 the chosen cart stays in the middle with a tiny hop and the others
hop from their old places to the new ones; one that crosses the middle jumps over it, in front; new ones come in from their side of the
old order, leaving ones go out on their side of the new one. 360 ms, each ~14 ms after the one before. Calm: they change, fading 120 ms.
Any press: everything is in place. Sorting again meanwhile starts from the last order's places.

shelf_fx.py and compact_look.py ask `moving` and record where carts rest (`rest`), only where the build shows it (motion.py, "sort").
"""
from __future__ import annotations

import math
from .record import field, record   # (not dataclasses: no exec() at import, 4b)

from . import motion
from .anim import ease_in_out, span
from .scale import px as P

SECONDS, CALM, LATE = 0.36, 0.12, 0.014
TINY, LOW, OVER = 8, 14, 0.45          # hops: the chosen cart, the others (units), over the middle (of the big cart's height)
STILL = 2                              # moved less than this: no hop


@record
class Shuffle(motion.Timed):
    level: str = "full"
    lite: bool = False                 # SP: no resizing, the two ready pictures swap halfway
    shelf: str = ""
    sel: str = ""                      # the chosen game
    places: dict = field(default_factory=dict)      # key -> (x from the middle, lift, height) it rested at
    games: dict = field(default_factory=dict)       # key -> game, for those
    before: dict = field(default_factory=dict)      # key -> its place in the old order, counted from the chosen one
    after: dict = field(default_factory=dict)
    tall: float = 0.0                  # the big cart


def wanted(app) -> bool:
    return bool(motion.on(app.cfg, "sort"))


def rest(app, places: dict) -> None:
    """Where the carts of the shelf on screen rest: {key: (x from the middle, lift, height, game)}."""
    app.renderer.shelf_places = (app.shelf.id, places)


def offsets(games, key) -> dict:
    at = next((i for i, g in enumerate(games) if g.key == key), 0)
    return {g.key: i - at for i, g in enumerate(games)}


def start(app, old_games, key):
    """The motion from `old_games`' order to the shelf's; None: nothing to show (another game chosen, not drawn yet, off)."""
    level = motion.on(app.cfg, "sort")
    shelf_id, places = getattr(app.renderer, "shelf_places", ("", {}))
    if not level or app.mode != "shelf" or shelf_id != app.shelf.id or app.game is None or app.game.key != key \
            or [g.key for g in old_games] == [g.key for g in app.shelf.games]:
        return None
    here = places.get(key)
    return Shuffle(SECONDS if level == "full" else CALM, motion.now(), level=level, lite=motion.build(app.cfg) == "lite",
                   shelf=shelf_id, sel=key, places={k: v[:3] for k, v in places.items()}, games={k: v[3] for k, v in places.items()},
                   before=offsets(old_games, key), after=offsets(app.shelf.games, key), tall=here[2] if here else 0.0)


def moving(app):
    """The Shuffle the shelf is drawn with now, or None."""
    m = app.shuffle
    if m is None:
        return None
    if app.mode != "shelf" or app.shelf is None or app.shelf.id != m.shelf or app.game is None or app.game.key != m.sel \
            or not m.running(motion.now()):
        app.shuffle = None
        return None
    m.part(motion.now())
    return m


def side(m, key, offs) -> int:
    return -1 if offs.get(key, 1) < 0 else 1


def plan(m, targets: dict, edge: float) -> list:
    """What to draw now: [(key, {x, lift, h, alpha, front})], back to front. `targets`: {key: (x from the middle, lift, height)} in the
    new order; `edge`: how far from the middle a cart is off the screen."""
    t = motion.now()
    p = m.part(t)
    if m.level == "calm":
        out = [(k, {"x": x, "lift": lift, "h": h, "alpha": 1 - p, "front": False})
               for k, (x, lift, h) in m.places.items() if k != m.sel]
        out += [(k, {"x": x, "lift": lift, "h": h, "alpha": p if k != m.sel else 1.0, "front": k == m.sel})
                for k, (x, lift, h) in targets.items()]
        return out
    way = {}
    for k, to in targets.items():
        way[k] = (m.places.get(k) or (side(m, k, m.before) * edge, to[1], to[2]), to)
    for k, frm in m.places.items():
        if k not in way:
            way[k] = (frm, (side(m, k, m.after) * edge, frm[1], frm[2]))
    order = sorted((k for k in way if k != m.sel), key=lambda k: way[k][1][0])
    late = LATE / SECONDS
    out = []
    for rank, k in enumerate(order):
        (x0, l0, h0), (x1, l1, h1) = way[k]
        begin = min(rank * late, 0.4)
        q = ease_in_out(span(p, begin, 1.0 - max(0.0, min(0.4, (len(order) - 1) * late) - begin)))
        over = x0 * x1 < 0
        hop = 0.0
        if abs(x1 - x0) > STILL:
            hop = math.sin(math.pi * q) * (OVER * m.tall if over else P(LOW))
        h = (h0 if q < 0.5 else h1) if m.lite else h0 + (h1 - h0) * q
        out.append((k, {"x": x0 + (x1 - x0) * q, "lift": l0 + (l1 - l0) * q + hop, "h": h, "alpha": 1.0, "front": over}))
    if m.sel in way:
        x1, l1, h1 = way[m.sel][1]
        out.append((m.sel, {"x": x1, "lift": l1 + math.sin(math.pi * span(p, 0.0, 0.8)) * P(TINY), "h": h1, "alpha": 1.0,
                            "front": False, "chosen": True}))
    return sorted(out, key=lambda it: (it[1]["front"], bool(it[1].get("chosen")), -abs(it[1]["x"])))
