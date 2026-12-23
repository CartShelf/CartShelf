"""Background passes that give way to the screen (2026-12-22, a scroll right after a game and beside an art download was slow).

Python runs one thread at a time: while a pass works through the whole library (the art preparation and its tidying, the art look-up, the
quiet rescan) the frame being drawn waits up to 5 ms at every hand-over, several times a frame. Each pass calls its Breather between games:
- after WORK_S of its own processor time it sleeps REST_S, so most frames meet no work at all (waiting for the card doesn't count);
- while the shelf scrolls (`moving`) it waits until the shelf rests, `most` s in all at most (None: as long as it takes).
"""
from __future__ import annotations

import time

WORK_S = 0.004
REST_S = 0.010
LOOK_S = 0.05      # how often a waiting pass looks whether the shelf still moves


class Breather:
    """One per pass, called on that pass's own thread."""

    def __init__(self, moving=None, stopped=None, most: float | None = None):
        self.moving = moving or (lambda: False)
        self.stopped = stopped or (lambda: False)     # the pass is to end: no more waiting
        self.left = most
        self._since = None

    def __call__(self) -> None:
        while (self.left is None or self.left > 0) and self.moving() and not self.stopped():
            time.sleep(LOOK_S)
            if self.left is not None:
                self.left -= LOOK_S
        now = time.thread_time()
        if self._since is None:
            self._since = now
        elif now - self._since >= WORK_S and not self.stopped():
            time.sleep(REST_S)
            self._since = time.thread_time()
