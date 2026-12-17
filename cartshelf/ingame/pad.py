"""The SP's pad for the in-game menu: read its keys and D-pad without taking it, take it (EVIOCGRAB) while the menu is open, and
know which keys are down now (EVIOCGKEY / EVIOCGABS).

The RG SP has ONE input device for the pad AND the volume keys ("Anbernic RG34XX-SP Controller", event1; the power key is
event0): taking it hides the volume keys from Knulli's key service too, so the menu handles them itself (SP operator, 2026-12-01).
The D-pad is a hat (ABS_HAT0X / ABS_HAT0Y), reported here as four pseudo keys. The pad is only ever taken and given back while no
key is down: a game that saw a key go down but never up thinks it is still held (proof test, 2026-12-01: DraStic after a grab
that cut a MENU press in half).
"""
from __future__ import annotations

import os
import select
import struct
import time

EVENT = struct.Struct("=qqHHi")     # struct input_event on the SP (aarch64): timeval (2 x 64 bit), type, code, value
EV_KEY, EV_ABS = 1, 3
ABS_HAT0X, ABS_HAT0Y = 16, 17
UP, DOWN, LEFT, RIGHT = 0x1001, 0x1002, 0x1003, 0x1004     # the D-pad as keys (not real key codes)
A, B, X, Y, L1, R1, SELECT, START, MENU = 304, 305, 307, 306, 308, 309, 310, 311, 312
L2, R2 = 314, 315      # (SP 4's KEY bitmap + scripts that press them, 2026-12-17; Galaxy took 315 as R2)
VOL_DOWN, VOL_UP = 114, 115
AFTER_MENU = 354      # the pad sends it by itself just after every MENU release, and lets it go ~180 ms later: never "a key held"
NAME = "Anbernic RG34XX-SP Controller"
FALLBACK = "/dev/input/event1"
EVIOCGRAB = 0x40044590
KEY_BYTES = 0x300 // 8               # KEY_MAX + 1 bits
EVIOCGKEY = (2 << 30) | (KEY_BYTES << 16) | (ord("E") << 8) | 0x18
ABSINFO = struct.Struct("=6i")


def EVIOCGABS(axis: int) -> int:
    return (2 << 30) | (ABSINFO.size << 16) | (ord("E") << 8) | (0x40 + axis)


def find(devices: str = "/proc/bus/input/devices") -> str:
    """The pad's event device, by its name; event1 when it can't be read."""
    try:
        with open(devices, encoding="utf-8", errors="replace") as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return FALLBACK
    for block in blocks:
        if f'N: Name="{NAME}"' in block:
            for word in block.replace("=", " ").split():
                if word.startswith("event") and word[5:].isdigit():
                    return "/dev/input/" + word
    return FALLBACK


def _ioctl():
    import fcntl
    return fcntl.ioctl


class Pad:
    """`events()` gives (monotonic time, the event's own wall time, code, value) for keys and the D-pad (value 1 down, 0 up)."""

    def __init__(self, path: str | None = None, ioctl=None, opener=None):
        self.path = path or find()
        self._ioctl = ioctl
        self.fd = (opener or os.open)(self.path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        self.grabbed = False
        self._hat = {ABS_HAT0X: 0, ABS_HAT0Y: 0}

    def ioctl(self, req, arg):
        return (self._ioctl or _ioctl())(self.fd, req, arg)

    def close(self) -> None:
        if self.fd is None:
            return
        try:
            if self.grabbed:
                self.release()
        finally:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None

    def wait(self, timeout: float | None) -> bool:
        r, _, _ = select.select([self.fd], [], [], timeout)
        return bool(r)

    def events(self) -> list:
        try:
            buf = os.read(self.fd, EVENT.size * 64)
        except (BlockingIOError, InterruptedError):
            return []
        now, out = time.monotonic(), []
        for i in range(0, len(buf) - EVENT.size + 1, EVENT.size):
            sec, usec, typ, code, value = EVENT.unpack_from(buf, i)
            wall = sec + usec / 1e6
            if typ == EV_KEY:
                out.append((now, wall, code, value))
            elif typ == EV_ABS and code in self._hat:
                old, self._hat[code] = self._hat[code], value
                neg, pos = (LEFT, RIGHT) if code == ABS_HAT0X else (UP, DOWN)
                if old and old != value:
                    out.append((now, wall, neg if old < 0 else pos, 0))
                if value and value != old:
                    out.append((now, wall, neg if value < 0 else pos, 1))
        return out

    def keys_down(self) -> set:
        """The keys (and D-pad directions) down right now, from the kernel's own state. The pad's own AFTER_MENU key never counts
        (SP timing test, 2026-12-01: still "down" 0.1 s after a MENU tap, it made the watcher drop real taps)."""
        bits = self.ioctl(EVIOCGKEY, bytes(KEY_BYTES))
        down = {i * 8 + b for i, byte in enumerate(bits) for b in range(8) if byte >> b & 1}
        down.discard(AFTER_MENU)
        for axis in (ABS_HAT0X, ABS_HAT0Y):
            try:
                value = ABSINFO.unpack(self.ioctl(EVIOCGABS(axis), bytes(ABSINFO.size)))[0]
            except OSError:
                continue
            if value:
                neg, pos = (LEFT, RIGHT) if axis == ABS_HAT0X else (UP, DOWN)
                down.add(neg if value < 0 else pos)
        return down

    def wait_all_up(self, timeout: float, step: float = 0.02) -> bool:
        """Until no key is down (reading and dropping what comes meanwhile); False after `timeout`."""
        end = time.monotonic() + timeout
        while True:
            if not self.keys_down():
                return True
            if time.monotonic() >= end:
                return False
            if self.wait(step):
                self.events()

    def take(self) -> None:
        self.ioctl(EVIOCGRAB, 1)
        self.grabbed = True

    def release(self) -> None:
        try:
            self.ioctl(EVIOCGRAB, 0)
        finally:
            self.grabbed = False
