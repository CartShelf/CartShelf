"""Timed effects on the shelf: inserting and ejecting media, shelf entry, hops.

The app keeps its own animation clock (`App.t`, advanced by each frame's dt) so
effects are deterministic and can be rendered frame by frame for previews.
The renderer asks `Effects.get(kind, t, key)` for an effect's progress and turns
it into motion; see ui.Renderer._media for what each effect looks like.
"""
from __future__ import annotations

import math
from .record import field, record   # (not dataclasses: no exec() at import, 4b)

# how long each effect lasts, in seconds, per kind of media
# The system's name when a shelf opens, timed from slot's carousel (owner's carousel.gif,
# 2026-11-19, measured frame by frame at 20 fps): quick fade in, a steady hold, a slower
# fade out; ~2.2 s in all.
LABEL_IN, LABEL_HOLD, LABEL_OUT = 0.2, 1.3, 0.65
LABEL_TOTAL = LABEL_IN + LABEL_HOLD + LABEL_OUT


def label_alpha(age: float) -> float:
    """0..1 opacity of the shelf name `age` seconds after the shelf opened."""
    if age < 0 or age >= LABEL_TOTAL:
        return 0.0
    if age < LABEL_IN:
        x = age / LABEL_IN
    elif age < LABEL_IN + LABEL_HOLD:
        return 1.0
    else:
        x = 1 - (age - LABEL_IN - LABEL_HOLD) / LABEL_OUT
    return x * x * (3 - 2 * x)   # smoothstep


# carts: timed from slot's own insert.mp4 / eject.mp4 (owner, 2026-11-20; see shelf_fx)
INSERT = {"cart": 1.0, "disc": 1.35, "box": 0.85}
EJECT = {"cart": 1.0, "disc": 1.1, "box": 0.6}
ENTER = 0.55          # each item's drop or roll; items start ENTER_STAGGER apart
ENTER_STAGGER = 0.06
HOP = 0.5
BUMP = 0.35
BLOCKING = {"insert", "eject"}


def kind_of(media: str) -> str:
    if media in ("disc", "cd", "dvd", "gcdisc"):   # cd: PC Engine CD; dvd / gcdisc: PC build (2026-11-22)
        return "disc"
    if media == "plain":      # a program's plain icon has no slot: it zooms forward (no slot insert). The Deck ("port") slides into
                              # its bay like a DS cart since owner 2026-12-11 ("copy the animation from the ds cart")
        return "box"
    return "cart"


# -- easing -------------------------------------------------------------------

def clamp(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def span(p: float, a: float, b: float) -> float:
    """Progress of p through the window [a, b] of a timeline, 0..1."""
    return clamp((p - a) / (b - a)) if b > a else float(p >= b)


def ease_out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_in_cubic(x):
    x = clamp(x)
    return x ** 3


def ease_in_out(x):
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_out_back(x, s=1.9):
    x = clamp(x) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def bounce(x):
    """Falls and bounces to rest: 0 -> 1."""
    x = clamp(x)
    n, d = 7.5625, 2.75
    if x < 1 / d:
        return n * x * x
    if x < 2 / d:
        x -= 1.5 / d
        return n * x * x + 0.75
    if x < 2.5 / d:
        x -= 2.25 / d
        return n * x * x + 0.9375
    x -= 2.625 / d
    return n * x * x + 0.984375


def damped_shake(x, cycles=3):
    """-1..1 wobble that dies away: 0 at the start and the end."""
    x = clamp(x)
    return math.sin(x * cycles * 2 * math.pi) * (1 - x)


# -- effects ------------------------------------------------------------------

@record
class Fx:
    kind: str
    start: float
    dur: float
    key: str | None = None
    data: dict = field(default_factory=dict)

    def progress(self, t: float) -> float:
        return clamp((t - self.start) / self.dur) if self.dur > 0 else 1.0


class Effects:
    def __init__(self):
        self.items: list = []

    def add(self, kind: str, t: float, dur: float, key: str | None = None, **data) -> Fx:
        # one effect of a kind per item at a time
        self.items = [f for f in self.items if not (f.kind == kind and f.key == key)]
        fx = Fx(kind, t, dur, key, data)
        self.items.append(fx)
        return fx

    def get(self, kind: str, t: float, key: str | None = None) -> Fx | None:
        for f in self.items:
            if f.kind == kind and (key is None or f.key == key) and f.start <= t < f.start + f.dur:
                return f
        return None

    def prune(self, t: float) -> None:
        self.items = [f for f in self.items if t < f.start + f.dur]

    def blocking(self, t: float) -> bool:
        return any(f.kind in BLOCKING and t < f.start + f.dur for f in self.items)

    def active(self, t: float) -> bool:
        return any(t < f.start + f.dur for f in self.items)

    def clear(self) -> None:
        self.items.clear()
