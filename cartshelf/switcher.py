"""Quick switcher: logic (owner-approved 2026-11-22: look B centre carousel, hold START 0.5 s, 6 games; our own design).

A full-screen overlay of the user's last games; A / a click on the centre cart launches it, B closes. No pygame here
(switcher_look.py draws; both builds; SP 720x480, PC 1280x720, pointer / touch via pointer.py, Android later).

Pieces
  build_entries(state, games_by_key, n=6)  the list: state.recents (newest first), hidden and vanished games left out;
                                           if recents is empty, state.plays by "last". Entry(game, secs, plays, last).
  Switcher(entries)                        .index (0 = the last game, preselected), .pos (float, eased by update(dt)),
                                           .handle(action) -> None | ("play", game) | "close"
                                           .pointer(kind, arg) the same for the mouse / touch: kinds "switcher" (arg = card
                                           index: the centre card plays, another card selects it), "switcher-out" (close),
                                           "switcher-chip" is handled by the app (opens it).
                                           .wheel(dy)  .swipe(dx) (a horizontal drag: a step per `SWIPE_STEP` px).
  StartHold                                the trigger. press(now) / release(now) -> "tap" | None, update(now) -> "open"
                                           once when START has been held HOLD_S; progress(now) 0..1 for the ring. A tap
                                           (released before HOLD_S) is "tap": the app opens the START menu then, exactly
                                           as it does now but on release. After "open" the release does nothing.
  edge_swipe(start_y, end_y, height)       touch: a swipe up from the bottom edge opens it.
Nothing is ever written; launching goes through the app's normal play path (same as Recently Played).
"""
from __future__ import annotations

from .record import record   # (not dataclasses: no exec() at import, 4b)

MAX_GAMES = 6
HOLD_S = 0.5
EDGE = 0.08            # the bottom 8 % of the screen starts an edge swipe
EDGE_TRAVEL = 0.12     # and it must travel up this much of the height
SWIPE_STEP = 90        # px (handheld units) of a horizontal drag per card
EASE = 14.0            # per second: how fast .pos follows .index


@record
class Entry:
    game: object
    secs: int = 0
    plays: int = 0
    last: float = 0


def build_entries(state, games_by_key, n: int = MAX_GAMES) -> list:
    """The last `n` games to jump back to. Skips hidden games and keys with no game now (card out, uninstalled)."""
    plays = getattr(state, "plays", None) or {}
    keys = list(getattr(state, "recents", None) or [])
    if not keys:
        keys = sorted((k for k, e in plays.items() if isinstance(e, dict)), key=lambda k: -_num(plays[k].get("last")))
    out, seen = [], set()
    for key in keys:
        if key in seen or key not in games_by_key or state.is_hidden(key):
            continue
        seen.add(key)
        e = plays.get(key) if isinstance(plays.get(key), dict) else {}
        out.append(Entry(games_by_key[key], int(_num(e.get("secs"))), int(_num(e.get("n"))), _num(e.get("last"))))
        if len(out) >= n:
            break
    return out


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


class Switcher:
    def __init__(self, entries):
        self.entries = list(entries)
        self.index = 0
        self.pos = 0.0

    def __len__(self):
        return len(self.entries)

    @property
    def current(self):
        return self.entries[self.index] if self.entries else None

    def move(self, d: int) -> None:
        if self.entries:
            self.index = max(0, min(len(self.entries) - 1, self.index + d))

    def update(self, dt: float) -> None:
        """Ease `pos` toward `index` (the drawing reads pos; tests / animations-off can set pos = index)."""
        diff = self.index - self.pos
        if abs(diff) < 0.002:
            self.pos = float(self.index)
        else:
            self.pos += diff * min(1.0, EASE * max(0.0, dt))

    def settle(self) -> None:
        self.pos = float(self.index)

    def handle(self, action: str):
        if action in ("left", "l"):
            self.move(-1)
        elif action in ("right", "r"):
            self.move(1)
        elif action == "a":
            return self._play()
        elif action in ("b", "start", "select"):
            return "close"
        return None

    def _play(self):
        e = self.current
        return ("play", e.game) if e is not None else "close"

    def pointer(self, kind: str, arg=None):
        if kind == "switcher-out":
            return "close"
        if kind == "switcher" and isinstance(arg, int) and 0 <= arg < len(self.entries):
            if arg == self.index:
                return self._play()
            self.index = arg
        return None

    def wheel(self, dy: int) -> None:
        """Wheel up = previous, down = next (as on the shelf)."""
        self.move(-1 if dy > 0 else 1 if dy < 0 else 0)

    def swipe(self, dx: float, step: float = SWIPE_STEP) -> None:
        """A drag left (dx < 0) shows the next card, right the previous: one card per `step` px."""
        n = int(abs(dx) // step)
        if n:
            self.move(n if dx < 0 else -n)


class StartHold:
    """START's two meanings: a tap = the menu (on release), a hold of HOLD_S = the switcher."""

    def __init__(self, hold: float = HOLD_S):
        self.hold = hold
        self.since: float | None = None
        self.fired = False

    @property
    def down(self) -> bool:
        return self.since is not None

    def press(self, now: float) -> None:
        if self.since is None:
            self.since, self.fired = now, False

    def release(self, now: float):
        """"tap" when START was let go before the hold time; None after the hold fired (or without a press)."""
        if self.since is None:
            return None
        held, fired = now - self.since, self.fired
        self.since, self.fired = None, False
        return None if fired or held >= self.hold else "tap"

    def update(self, now: float):
        """Call every frame while START is down: "open" exactly once when the hold time is reached."""
        if self.since is not None and not self.fired and now - self.since >= self.hold:
            self.fired = True
            return "open"
        return None

    def progress(self, now: float) -> float:
        """0..1 for the ring; 0 when idle, and once fired (the switcher is opening)."""
        if self.since is None or self.fired:
            return 0.0
        # the first 0.12 s are a plain tap: no ring flashes up for it
        return max(0.0, min(1.0, (now - self.since - 0.12) / max(0.01, self.hold - 0.12)))

    def cancel(self) -> None:
        self.since, self.fired = None, False


def edge_swipe(start_y: float, end_y: float, height: float) -> bool:
    """Touch: began in the bottom EDGE of the screen and moved up by at least EDGE_TRAVEL of its height."""
    return height > 0 and start_y >= height * (1 - EDGE) and (start_y - end_y) >= height * EDGE_TRAVEL
