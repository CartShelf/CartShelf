"""Random game (owner, 2026-11-22, item 4: hold SELECT ~0.6 s, or START > Games & Library > Random game).

`choose` picks the game; `spin_path` is the walk the shelf takes to it: quick steps through the carts that
slow down onto the pick (App runs it, one step per `delays` entry, with a tick each). Never a hidden game,
never the game already selected (unless it is the only one).
"""
from __future__ import annotations

import random

HOLD_S = 0.6          # SELECT held this long = Random (a shorter tap stays Favourite)
SPIN_S = 1.0          # about how long the spin takes
MIN_STEPS, MAX_STEPS = 6, 14


def choose(games, current_key=None, hidden=(), rng=random):
    """A random game from `games` (not hidden; not `current_key` when there is any other), or None."""
    hide = set(hidden)
    pool = [g for g in games if g.key not in hide]
    others = [g for g in pool if g.key != current_key]
    return rng.choice(others or pool) if pool else None


def without_programs(games, build: str) -> list:
    """Random never lands on one of the user's own programs (owner, 2026-11-24)."""
    if build != "pc":
        return games
    from .pc import custom
    return [g for g in games if not custom.is_user_game(g)]


def spin_path(n: int, start: int, target: int) -> list:
    """Shelf positions from `start` to `target` going right (wrapping), at least MIN_STEPS long when the
    shelf allows: the first steps race past, the last ones land on `target`."""
    if n <= 1:
        return [target]
    dist = (target - start) % n or n
    loops = 0
    while dist + loops * n < min(MIN_STEPS, n * 3) and loops < 3:
        loops += 1
    total = dist + loops * n
    if total > MAX_STEPS:                 # a long way: skip ahead, keep the last MAX_STEPS steps
        start = (target - MAX_STEPS) % n
        total = MAX_STEPS
    return [(start + k) % n for k in range(1, total + 1)]


def delays(steps: int, spin_s: float = SPIN_S) -> list:
    """Seconds before each step: quick at first, slowing at the end (they add up to about `spin_s`)."""
    if steps <= 0:
        return []
    weights = [1 + 3 * (k / max(1, steps - 1)) ** 2 for k in range(steps)]
    scale = spin_s / sum(weights)
    return [w * scale for w in weights]
