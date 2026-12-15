"""Seal stamp (owner's animation #18, 2026-11-23, as drawn): a NEW RetroAchievements award (beaten, completed, mastered) is stamped on its
cart: the seal drops in (2.5x to 1x, -35 degrees to 0), squashes a little and throws one thin gold ring. 450 ms; Calm: fades in, 200 ms.
A press skips to the finished seal. It plays when the award arrives, only if that cart is chosen, its shelf is showing and nothing is
going in or out; else the seal is just there.

What is new: state.awards remembers the award last seen per game ({"user", "games"}). A game seen for the first time, a first sign-in or
another RetroAchievements user only fills it: old awards are never stamped. Nothing is kept or written on a build without the motion.

Where it sits: sticker_place.py (owner, 2026-11-23: on the plastic, wholly inside the cart; every build). Upright phone / cover: the seal itself is new there too, together with the stamp (motion.py, "seal").
"""
from __future__ import annotations

import math
from .record import record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
from . import motion
from .anim import clamp, span

SECONDS, CALM = 0.45, 0.20
DROP = 0.5                              # it has landed
BIG, TURN, SQUASH = 2.5, -35.0, 0.16
RANK = {"none": 0, "beaten": 1, "completed": 2, "mastered": 3}
GOLD = (240, 190, 80)


@record
class Stamp(motion.Timed):
    key: str = ""
    level: str = "full"


def wanted(app) -> bool:
    return "seal" in motion.MOVES.get(motion.build(app.cfg), ())


def _source():
    from . import ra_progress
    return ra_progress._active


def tick(app) -> None:
    """Once a frame: cheap until the achievements' data is swapped for newer."""
    ra = _source()
    if ra is None or not wanted(app):
        return
    data = (ra, ra._progress, ra._key_hash)
    old = app.seal_data
    if old is not None and all(a is b for a, b in zip(old, data)):
        _begin(app)
        return
    app.seal_data = data
    learn(app, ra)
    _begin(app)


def learn(app, ra) -> None:
    """Remember every game's award; the chosen game's, if it is a new one, waits for its stamp."""
    kept = app.state.awards if isinstance(app.state.awards, dict) else {}
    user = str(ra.user or "").lower()
    games = kept.get("games") if kept.get("user") == user and isinstance(kept.get("games"), dict) else {}
    chosen = app.game.key if app.game is not None else None
    now, new = dict(games), None
    for g in (g for lib in app.library.values() for g in lib):
        p = ra.progress_for(g.key)
        if p is None:
            continue
        award = p[2] if p[2] in RANK else "none"
        before = games.get(g.key)
        if before in RANK and RANK[award] > RANK[before] and g.key == chosen:
            new = g.key
        now[g.key] = award
    if now != games or kept.get("user") != user:
        app.state.awards = {"user": user, "games": now}
        app.state.save()
    app.seal_waits = new


def _begin(app) -> None:
    key = app.seal_waits
    if key is None:
        return
    if app.mode != "shelf" or app.game is None or app.game.key != key:
        app.seal_waits = None                # moved on: it is just there
        return
    if app.fx.active(app.t) or app.exit_key is not None or app.cam != float(app.index) or app.menu or app.entry or app.studio or app.search or app.page \
            or app.pending or app.loading or app.scanning is not None or app.resume_prompt is not None:
        return                               # until the cart has settled and nothing covers it
    app.seal_waits = None
    level = motion.on(app.cfg, "seal")
    if level:
        app.seal_stamp = Stamp(SECONDS if level == "full" else CALM, motion.now(), key=key, level=level)


def running(app) -> bool:
    m = app.seal_stamp
    return m is not None and m.running(motion.now())


def drop(app) -> None:
    """A press: the finished seal."""
    app.seal_stamp = app.seal_waits = None


def waiting(app, key) -> bool:
    """Its stamp hasn't started: no seal yet."""
    return app is not None and app.seal_waits == key


def draw(c, app, game, award: str, cart: pygame.Rect, alpha: float = 1.0) -> None:
    """The cart's seal: at rest, or being stamped."""
    from . import ra_look, sticker_place
    key = game.key
    if RANK.get(award, 0) == 0 or waiting(app, key):
        return
    fx, fy, fr = sticker_place.on_cart(app, game, right=True)
    size = max(8, round(2 * fr * cart.h))
    mark = ra_look.award_mark(award, size)
    if mark is None:
        return
    x, y = round(cart.x + fx * cart.w - mark.get_width() / 2), round(cart.y + fy * cart.h - mark.get_height() / 2)
    m = app.seal_stamp if app is not None else None
    if m is None or m.key != key:
        _blit(c, mark, (x, y), alpha)
        return
    p = m.part(motion.now())
    if p >= 1 or not m.running(motion.now()):
        app.seal_stamp = None
        _blit(c, mark, (x, y), alpha)
        return
    if m.level == "calm":
        _blit(c, mark, (x, y), alpha * p)
        return
    cx, cy = x + mark.get_width() / 2, y + mark.get_height() / 2
    if p < DROP:
        q = span(p, 0.0, DROP) ** 2                                # ease-in: it falls
        k = BIG + (1.0 - BIG) * q
        big = ra_look.award_mark(award, int(size * BIG))
        pic = pygame.transform.rotozoom(big, -TURN * (1 - q), k / BIG)
        _blit(c, pic, (cx - pic.get_width() / 2, cy - pic.get_height() / 2), alpha * clamp(p / 0.12))
        return
    q = span(p, DROP, 1.0)
    s = SQUASH * math.sin(math.pi * clamp(q / 0.6))
    w, h = max(1, round(mark.get_width() * (1 + s))), max(1, round(mark.get_height() * (1 - s)))
    pic = mark if (w, h) == mark.get_size() else pygame.transform.smoothscale(mark, (w, h))
    _blit(c, pic, (cx - w / 2, cy - h / 2), alpha)
    r = size * (0.5 + 0.55 * q)
    ring = pygame.Surface((int(2 * r) + 6, int(2 * r) + 6), pygame.SRCALPHA)
    mid = ring.get_width() // 2
    pygame.draw.circle(ring, (*GOLD, int(255 * (1 - q) * alpha)), (mid, mid), int(r), max(1, size // 14))
    c.blit(ring, (cx - mid, cy - mid))


def _blit(c, pic, at, alpha: float) -> None:
    if alpha < 0.999:
        pic = pic.copy()
        pic.set_alpha(int(255 * max(0.0, alpha)))
    c.blit(pic, at)
