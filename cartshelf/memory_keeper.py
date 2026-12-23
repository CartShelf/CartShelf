"""The memory CartShelf holds while it is used and while it rests (handhelds only, 2026-12-22).

A night of browsing a big library took an RG SP's CartShelf to 617 MB, with 117 MB left for everything else: the kept pictures are capped
by number, whatever the device has left, and Python's freed memory stays in the process until glibc is told to hand it back.
- resting (App.at_rest, REST_WAIT_S in): malloc_trim once, if anything was used since the last time;
- every LOOK_S while awake: with under LOW_MB available the drawn carts are kept to a half (art.lean, tilt3d.lean) and the freed memory
  goes back, at most every TRIM_EVERY_S; back to all of them once ENOUGH_MB are available again for ENOUGH_S.
The pictures let go are the ones not seen the longest; each is read again from the card's ready-made files. Runs on the drawing thread
except the trim itself (tens of ms without Python's lock)."""
from __future__ import annotations

import logging
import threading
import time

from . import game_memory

log = logging.getLogger(__name__)

REST_WAIT_S = 3.0
LOOK_S = 10.0
LOW_MB, ENOUGH_MB, ENOUGH_S = 150.0, 300.0, 60.0
TRIM_EVERY_S = 60.0


class Keeper:
    def __init__(self, art_cache, available=game_memory.available_mb, trim=game_memory.trim, rss=game_memory.rss_mb):
        self.art, self.available, self.trim, self.rss = art_cache, available, trim, rss
        self.lean = False
        self.used = True                       # drawn awake since the last trim at rest
        self.rests_since = None
        self.looked = self.trimmed = float("-inf")
        self.enough_since = None
        self.thread = None

    def tick(self, now: float, resting: bool) -> None:
        """Once a frame."""
        if resting:
            if self.rests_since is None:
                self.rests_since = now
            elif self.used and now - self.rests_since >= REST_WAIT_S and self._hand_back(now, "at rest"):
                self.used = False
            return
        self.used, self.rests_since = True, None
        if now - self.looked < LOOK_S:
            return
        self.looked = now
        mb = self.available()
        if mb is None:
            return
        if mb < LOW_MB:
            self.enough_since = None
            if not self.lean:
                self._set(True, mb)
            if now - self.trimmed >= TRIM_EVERY_S:
                self._hand_back(now, f"{mb:.0f} MB available")
        elif self.lean:
            if mb < ENOUGH_MB:
                self.enough_since = None
            elif self.enough_since is None:
                self.enough_since = now
            elif now - self.enough_since >= ENOUGH_S:
                self._set(False, mb)

    def _set(self, lean: bool, mb: float) -> None:
        from . import tilt3d
        self.lean, self.enough_since = lean, None
        self.art.set_lean(lean)
        tilt3d.set_lean(lean)
        log.info("memory: %.0f MB available: %s", mb, "fewer drawn carts kept" if lean else "all drawn carts kept again")

    def _hand_back(self, now: float, why: str) -> bool:
        if self.thread is not None and self.thread.is_alive():
            return False
        self.trimmed = now

        def work():
            before, t = self.rss(), time.monotonic()
            done = self.trim()                       # (True: something was handed back; the difference says how much)
            after, ms = self.rss(), (time.monotonic() - t) * 1000
            if before is None or after is None:
                log.info("memory: freed memory asked back (%s): size not known, %.0f ms", why, ms)
            elif before - after >= 1:
                log.info("memory: %.0f MB -> %.0f MB, freed memory handed back (%s, %.0f ms)", before, after, why, ms)
            else:                                    # said too: else it can't be told from never having run
                log.info("memory: %.0f MB, nothing to hand back (%s, %.0f ms%s)", after, why, ms, "" if done else ", not possible here or all in use")
        self.thread = threading.Thread(target=work, name="memory-trim", daemon=True)
        self.thread.start()
        return True


def for_app(app):
    """The App's: a handheld with a screen only, else None."""
    from .config import on_device
    return Keeper(app.renderer.art) if on_device() and game_memory.handheld(app.cfg) else None
