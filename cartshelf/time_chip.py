"""Time played counts up (owner's animation #17, 2026-11-23, as drawn): back from a game, once its cart has come out, a green "+23 min" pops
in under the title (180 ms, tiny overshoot) and the total on the line above counts up (150-900 ms); the chip goes at 2.0-2.3 s. It takes
the dots' place meanwhile; with the bottom bar, the hints' line above the bar. Upright / cover: only the chip, in the place of the line under the title. Under a minute: nothing.
A press: the chip goes and the total is there. Calm: the total at once, the chip fades in and out. SP: at most STEPS texts.
"""
from __future__ import annotations

from .record import record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import motion
from .anim import clamp, ease_out_cubic, span
from .art import text
from .scale import px as P

SECONDS, POP, STAY, GONE = 2.3, 0.18, 2.0, 2.3
COUNT = (0.15, 0.90)
STEPS = 12                              # the total shows at most this many different values on its way
GREEN, INK = (98, 178, 124), (16, 40, 26)
LEAST = 60                              # seconds: a shorter session shows nothing
Y = 438                                 # the chip's middle on the dots' line (handheld units)


@record
class Chip(motion.Timed):
    key: str = ""
    before: int = 0
    after: int = 0
    level: str = "full"

    def age(self, t: float) -> float:
        """Seconds since it started; -1 while it waits for the cart."""
        return -1.0 if self.start is None else t - self.start


def words(secs: int) -> str:
    """ "+23 min", "+1 h 5 min", "+2 h"."""
    h, m = divmod(int(secs) // 60, 60)
    return "+" + (f"{h} h {m} min" if h and m else f"{h} h" if h else f"{m} min")


def begin(app, key: str, before: int) -> None:
    """A game has ended and its time is in state.plays; `before` = its seconds until then."""
    app.time_chip = None
    after = app.state.play_secs(key)
    level = motion.on(app.cfg, "time")
    if level and after - before >= LEAST:
        app.time_chip = Chip(SECONDS, motion.now(), key=key, before=before, after=after, level=level)


def drop(app) -> None:
    app.time_chip = None


def now(app):
    """The Chip, started once the cart has settled; None when there is none (any more)."""
    m = app.time_chip
    if m is None:
        return None
    if app.mode != "shelf" or app.game is None or app.game.key != m.key:
        app.time_chip = None
        return None
    if m.start is None:
        if app.fx.active(app.t) or app.exit_key is not None or app.menu or app.page or app.resume_prompt is not None or app.loading or app.scanning is not None:
            return m                        # still coming out, or something over the shelf
        m.start = motion.now()
    if m.age(motion.now()) >= SECONDS:
        app.time_chip = None
        return None
    return m


def running(app) -> bool:
    m = app.time_chip
    return m is not None and m.start is not None and m.age(motion.now()) < SECONDS


def total(app, key: str) -> int:
    """The seconds the line under the title shows now."""
    m = now(app)
    real = app.state.play_secs(key)
    if m is None or m.key != key or m.level == "calm":
        return real
    q = ease_out_cubic(span(m.age(motion.now()), *COUNT))
    q = 1.0 if q >= 0.995 else int(q * STEPS) / STEPS
    return int(m.before + (real - m.before) * q)


def shown(app) -> bool:
    """The chip is on the screen: the dots (or the hints above the bar) step aside."""
    m = now(app)
    return m is not None and m.start is not None


def draw(c, app, centre: float, y: float) -> None:
    """The chip, its middle at (centre, y)."""
    m = now(app)
    if m is None or m.start is None:
        return
    age = m.age(motion.now())
    t = text(P(15), words(m.after - m.before), INK)
    w, h = t.get_width() + 2 * P(26), P(24)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, GREEN, s.get_rect(), border_radius=h // 2)
    s.blit(t, ((w - t.get_width()) // 2, (h - t.get_height()) // 2))
    alpha = 1 - span(age, STAY, GONE)
    if m.level == "calm":
        alpha *= clamp(age / 0.2)
    elif age < POP:
        p = clamp(age / POP)
        k = 1 + 2.1 * (p - 1) ** 3 + 1.1 * (p - 1) ** 2         # back-out, about 4 % over
        s = pygame.transform.smoothscale(s, (max(1, round(w * k)), max(1, round(h * k)))) if k > 0.02 else s
        alpha *= clamp(p * 3)
    s.set_alpha(int(255 * alpha))
    c.blit(s, (round(centre - s.get_width() / 2), round(y - s.get_height() / 2)))
