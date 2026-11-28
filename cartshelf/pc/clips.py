"""PC: clips on a label decoded at the size they are shown (owner, 2026-11-23: crisp on the SP, low-res on the PC; the handheld's 240 x 160 at
12 frames a second was stretched). The label's size on the CANVAS is the most that can show: the canvas itself is enlarged to the window.

ffmpeg does the scaling (lanczos, cut to fill) and sends FPS frames a second; a clip of fewer repeats, and repeats cost nothing here (video.Player).
Only the newest frame is kept: a slow PC drops frames, it never falls behind. The drawing code says how big the picture is (`fit`); another size (window,
cart size, another display) starts a new ffmpeg once it has held for SETTLE s, the old picture stays until the first new frame. On battery: as before.
Behind the shelf: as before (it is blurred on purpose, and already as big as the canvas)."""
from __future__ import annotations

import time

from .. import video

FPS = 30
MOST = (960, 720)
SETTLE = 0.25


def maker():
    from .steam_trailers import on_battery
    return video.Player if on_battery() else Player


def size(w: int, h: int) -> tuple:
    """What to decode for a picture of w x h: as it is, smaller only beyond MOST."""
    k = min(1.0, MOST[0] / max(1, w), MOST[1] / max(1, h))
    return max(2, round(w * k)), max(2, round(h * k))


class Player:
    """Looks like video.Player to the App and the shelf; ffmpeg starts with the first `fit`."""

    def __init__(self, key, path, started, behind=False, cls=None, clock=time.monotonic):
        self.key, self.path, self.started, self.behind = key, path, started, behind
        self._cls, self._clock = cls or video.Player, clock
        self._now = self._before = None          # playing; the one before, until the first new frame
        self._asked = None                       # (size, since): another size was asked for
        self._stopped = False

    def fit(self, w: int, h: int) -> None:
        want = size(w, h)
        if self._stopped or self._now is not None and max(abs(a - b) for a, b in zip(want, self._now.size)) <= 1:
            self._asked = None
            return
        if self._now is not None:
            if self._asked is None or self._asked[0] != want:
                self._asked = want, self._clock()
                return
            if self._clock() - self._asked[1] < SETTLE:
                return
        self._asked = None
        if self._before is not None:             # two changes before a frame came: the first picture stays
            self._now.stop()
        elif self._now is not None:
            self._before = self._now
        self._now = self._cls(self.key, self.path, self.started, behind=self.behind, want=(*want, FPS))

    def _shown(self):
        """The one whose picture is shown."""
        if self._before is not None and self._now.frame() is not None:
            self._before.stop()
            self._before = None
        return self._before or self._now

    @property
    def playing(self) -> bool:
        return not self._stopped and (self._now is None or self._now.playing)

    @property
    def seq(self) -> int:
        p = self._shown()
        return p.seq if p is not None else 0

    def frame(self):
        p = self._shown()
        return p.frame() if p is not None else None

    def alpha(self, now: float) -> int:
        p = self._shown()
        return p.alpha(now) if p is not None else 0

    def stop(self) -> None:
        self._stopped = True
        for p in (self._before, self._now):
            if p is not None:
                p.stop()
