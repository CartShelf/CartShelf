"""Background work that lets the frame through (SP 5, 2026-12-22: the poster picker's page took 27 ms a frame, once 161, while pictures
came in, against 16 without). Python runs one thread at a time and hands over only every 5 ms while another one computes. The drawing
thread lets go many times a frame (each call to the graphics chip, each scaled picture) and waited those 5 ms every time.

`with give_way.working():` round such work makes the hand-over quick until the last one is done. Meanwhile glibc also takes the memory of a
large picture straight from the system and hands it back at once (game_memory.large_apart): else each thread keeps what its largest pictures
took (PC: 48 MB still held after a search, 11 MB so)."""
from __future__ import annotations

import sys
import threading
from contextlib import contextmanager

from . import game_memory

QUICK_S = 0.0001
_lock = threading.Lock()
_count = [0]
_usual = [0.005]


@contextmanager
def working():
    with _lock:
        if not _count[0]:
            _usual[0] = sys.getswitchinterval()
            sys.setswitchinterval(min(QUICK_S, _usual[0]))
            game_memory.large_apart(True)
        _count[0] += 1
    try:
        yield
    finally:
        with _lock:
            _count[0] -= 1
            if not _count[0]:
                sys.setswitchinterval(_usual[0])
                game_memory.large_apart(False)
