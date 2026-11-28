"""PC background mode and a taskbar that hides itself (a friend, 2026-11-24): while it is out, the picture stands on it, not under it. Only where the canvas
is drawn in our window changes; the window, the taskbar and Windows' settings are never touched. Asked is the taskbar's place, nothing else of it.

SLIDE: the picture goes up and down with it. Not SLIDE: it stands a taskbar's height higher as long as auto-hide is on (no movement at all)."""
from __future__ import annotations

SLIDE = [True]
SLIDE_S = 0.18         # seconds for the whole way
ASK = 0.1              # seconds between two looks
MOST = 200             # px: more than that is no taskbar at the bottom


def covers(bar, area) -> int:
    """How many pixels of our window's bottom a taskbar at `bar` lies over (both l, t, r, b on the desktop). 0: hidden, elsewhere, at another edge."""
    if bar is None:
        return 0
    l, t, r, b = bar
    al, at, ar, ab = area
    if min(r, ar) - max(l, al) < (ar - al) // 2 or b < ab - 2:      # (a bar at the side, at the top; another display's)
        return 0
    over = ab - t
    return over if 4 < over <= MOST else 0


class Slide:
    """Where the picture is on its way, in window pixels above the bottom edge."""

    def __init__(self):
        self.goal = self.start = 0
        self.at = None                # when it set off; None = it stands

    def to(self, goal: int, now: float, calm: bool = False) -> None:
        if goal != self.goal:
            self.start, self.goal, self.at = self.lift(now), goal, now
            if calm:
                self.at = None

    def lift(self, now: float) -> int:
        if self.at is None:
            return self.goal
        q = (now - self.at) / SLIDE_S
        if q >= 1:
            self.at = None
            return self.goal
        q = max(0.0, q)
        return round(self.start + (self.goal - self.start) * (1 - (1 - q) ** 3))

    def moving(self, now: float) -> bool:
        self.lift(now)
        return self.at is not None


class Follower:
    """The background mode's: asks `desk.taskbars()` and `desk.auto_hides()` now and then."""

    def __init__(self, desk):
        self.desk, self.slide, self.next, self.hides, self.hides_next = desk, Slide(), 0.0, False, 0.0

    def tick(self, area, now: float, calm: bool = False) -> None:
        if area is None or now < self.next:
            return
        self.next = now + ASK
        if now >= self.hides_next:                   # (a setting: seldom)
            self.hides, self.hides_next = self.desk.auto_hides(), now + 5.0
        bars = self.desk.taskbars() if self.hides else []
        if SLIDE[0]:
            goal = max((covers(b, area) for b in bars), default=0)
        else:                                        # its height, wherever it is just now
            goal = max((b[3] - b[1] for b in bars if b[2] - b[0] > 3 * (b[3] - b[1]) and min(b[2], area[2]) - max(b[0], area[0]) >= (area[2] - area[0]) // 2), default=0)
            goal = goal if 4 < goal <= MOST else 0
        self.slide.to(goal, now, calm or not SLIDE[0])
