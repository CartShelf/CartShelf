"""cartshelf.log's "start-up steps" line (owner 2026-12-02, "exiting a game and returning to cartshelf still feels slow": the SP's logs had
the way back's total, not where it went). App marks when each step begins (`mark`); its first frame writes one line with each step's
ms (`line`). After a game the line starts at the game's end (the loop's result), so python's own start and the imports are in it too.
Nothing is measured or written after the first frame."""
from __future__ import annotations

import time


class Steps:
    def __init__(self, clock=time.perf_counter):      # (Windows' monotonic clock moves in 16 ms steps)
        self.clock = clock
        self.marks = [(clock(), "set-up")]
        self.before = None          # ms from the game's end to App's start (after a game), else None
        self.done = False

    def mark(self, name: str) -> None:
        """`name` begins now (until the next mark)."""
        if not self.done:
            self.marks.append((self.clock(), name))

    def line(self) -> str:
        """Every step's ms, in order, and the total; marks after this are ignored."""
        self.done = True
        end = self.clock()
        parts = [] if self.before is None else [f"python start + imports {self.before:.0f}"]
        for (at, name), (nxt, _) in zip(self.marks, self.marks[1:] + [(end, "")]):
            parts.append(f"{name} {1000 * (nxt - at):.0f}")
        total = (self.before or 0.0) + 1000 * (end - self.marks[0][0])
        return f"{', '.join(parts)} ms; total {total:.0f} ms" + (" after the game ended" if self.before is not None else " from App's start")
