"""A clock that stands still while the device sleeps (owner, 2026-11-23: sleep is not play time, everywhere).

Windows: QueryUnbiasedInterruptTime. Linux and Android: time.monotonic() is CLOCK_MONOTONIC, which leaves suspend out (macOS the same).
Only differences mean anything, and only within one run of CartShelf: it begins anew at every start of the device, so a start time is never
saved. (CartShelf or the device ended during a game: that game's time is not known, and nothing is counted, as always.)"""
from __future__ import annotations

import sys
import time


def now() -> float:
    if sys.platform == "win32":
        import ctypes
        t = ctypes.c_ulonglong()
        if ctypes.WinDLL("kernel32").QueryUnbiasedInterruptTime(ctypes.byref(t)):
            return t.value / 1e7
    return time.monotonic()


def since(start: float) -> float:
    """Seconds awake since now() was `start`; never negative (State.played has the cap: a day a session)."""
    return max(0.0, now() - start)
