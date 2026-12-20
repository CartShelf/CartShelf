"""Which controller buttons are really down right now, so a button CartShelf missed the release of can never stay "held".

Why (SP 4, 2026-12-15 23:18): Strikers closed while the D-pad's Down was held; CartShelf's screen came back 1 s later and kept
scrolling as if Down were still held, although the pad read centred (evtest) and nothing was injecting. Pressing Down again did
not end it; only a CartShelf restart did. inputs.Input repeated a direction for as long as no release event came, and never looked
at the pad itself. Now (inputs.Input.check / settle) a button that is held or repeating is checked against the real pad, and one
the pad has up is let go.

Two ways to read the real state:
- Linux (the handhelds): the kernel's own state of the pad's event device (EVIOCGKEY for the buttons, EVIOCGABS for the D-pad hat
  and the sticks), which no lost event and no stale SDL state can fool. Buttons, hats and axes are numbered the way SDL 2's Linux
  joystick driver numbers them, and each kind is used only when its count matches what SDL reports for that pad (a mismatch =
  SDL's own state for that kind).
- Anywhere else, or when the device can't be read: SDL's state (Joystick.get_button / get_hat / get_axis).
Nothing here ever raises into the frame: unknown = None, and the caller keeps what it has.
"""
from __future__ import annotations

import os
import struct

EV_KEY, EV_ABS = 1, 3
BTN_JOYSTICK = 0x120
KEY_MAX = 0x2FF
ABS_MAX = 0x3F
ABS_HAT0X, ABS_HAT3Y = 0x10, 0x17
KEY_BYTES = (KEY_MAX + 1) // 8
ABS_BYTES = (ABS_MAX + 1) // 8
ABSINFO = struct.Struct("=6i")         # value, minimum, maximum, fuzz, flat, resolution
STILL_DOWN = 0.35                      # an axis past this (of full scale) is still pushed (inputs.AXIS_OFF)
DEVICES = "/proc/bus/input/devices"


def _ior(nr: int, size: int) -> int:
    return (2 << 30) | (size << 16) | (ord("E") << 8) | nr


def EVIOCGBIT(ev: int, size: int) -> int:
    return _ior(0x20 + ev, size)


EVIOCGKEY = _ior(0x18, KEY_BYTES)


def EVIOCGABS(axis: int) -> int:
    return _ior(0x40 + axis, ABSINFO.size)


def _bits(raw: bytes) -> set:
    return {i * 8 + b for i, byte in enumerate(raw) for b in range(8) if byte >> b & 1}


def event_paths(name: str, devices: str = DEVICES) -> list:
    """The event devices of the joysticks called `name` (a "jsN" handler), from /proc/bus/input/devices."""
    try:
        with open(devices, encoding="utf-8", errors="replace") as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return []
    out = []
    for block in blocks:
        if f'N: Name="{name}"' not in block:
            continue
        words = block.replace("=", " ").split()
        if not any(w.startswith("js") and w[2:].isdigit() for w in words):
            continue
        out += ["/dev/input/" + w for w in words if w.startswith("event") and w[5:].isdigit()]
    return out


def _sdl_ioctl():
    import fcntl
    return fcntl.ioctl


class Device:
    """One pad's event device, numbered as SDL 2 (Linux) numbers it: buttons = key codes from BTN_JOYSTICK up, then those below
    it; hats = HAT0..HAT3 that the pad has; axes = the other absolute axes, in code order."""

    def __init__(self, path: str, ioctl=None, opener=None):
        self.path = path
        self._ioctl = ioctl
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
        self.fd = (opener or os.open)(path, flags)
        try:
            keys = _bits(self.ioctl(EVIOCGBIT(EV_KEY, KEY_BYTES), bytes(KEY_BYTES)))
            absb = _bits(self.ioctl(EVIOCGBIT(EV_ABS, ABS_BYTES), bytes(ABS_BYTES)))
        except OSError:
            self.close()
            raise
        self.buttons = [c for c in sorted(keys) if BTN_JOYSTICK <= c < KEY_MAX] + [c for c in sorted(keys) if c < BTN_JOYSTICK]
        self.hats = [h for h in range(4) if {ABS_HAT0X + 2 * h, ABS_HAT0X + 2 * h + 1} & absb]
        hat_codes = {ABS_HAT0X + 2 * h + k for h in self.hats for k in (0, 1)}
        self.axes = [c for c in sorted(absb) if c < ABS_MAX and c not in hat_codes]
        self._range = {}
        for c in self.axes:
            try:
                _v, lo, hi = ABSINFO.unpack(self.ioctl(EVIOCGABS(c), bytes(ABSINFO.size)))[:3]
            except OSError:
                lo = hi = 0
            self._range[c] = (lo, hi)

    def ioctl(self, req, arg):
        return (self._ioctl or _sdl_ioctl())(self.fd, req, arg)

    def close(self) -> None:
        if self.fd is not None:
            try:
                os.close(self.fd)
            except (OSError, TypeError):
                pass
            self.fd = None

    def counts(self) -> tuple:
        return len(self.buttons), len(self.axes), len(self.hats)

    def _abs(self, code: int) -> int:
        return ABSINFO.unpack(self.ioctl(EVIOCGABS(code), bytes(ABSINFO.size)))[0]

    def down(self, kinds=("b", "h", "a")) -> set:
        """The signatures (inputs.py: "b3", "h0:down", "a1:+") down now, for the kinds asked."""
        out = set()
        if "b" in kinds:
            keys = _bits(self.ioctl(EVIOCGKEY, bytes(KEY_BYTES)))
            out |= {f"b{i}" for i, code in enumerate(self.buttons) if code in keys}
        if "h" in kinds:
            for i, h in enumerate(self.hats):
                x, y = self._abs(ABS_HAT0X + 2 * h), self._abs(ABS_HAT0X + 2 * h + 1)
                if x:
                    out.add(f"h{i}:" + ("left" if x < 0 else "right"))
                if y:
                    out.add(f"h{i}:" + ("up" if y < 0 else "down"))       # the kernel's -1 = up (pygame's +1)
        if "a" in kinds:
            for i, code in enumerate(self.axes):
                lo, hi = self._range[code]
                if hi <= lo:
                    continue
                v = 2 * (self._abs(code) - lo) / (hi - lo) - 1
                if v >= STILL_DOWN:
                    out.add(f"a{i}:+")
                elif v <= -STILL_DOWN:
                    out.add(f"a{i}:-")
        return out


def sdl_down(joy) -> set:
    """The signatures SDL itself has down for one pygame Joystick."""
    out = set()
    for i in range(joy.get_numbuttons()):
        if joy.get_button(i):
            out.add(f"b{i}")
    for i in range(joy.get_numhats()):
        x, y = joy.get_hat(i)
        if x:
            out.add(f"h{i}:" + ("left" if x < 0 else "right"))
        if y:
            out.add(f"h{i}:" + ("up" if y > 0 else "down"))
    for i in range(joy.get_numaxes()):
        v = joy.get_axis(i)
        if v >= STILL_DOWN:
            out.add(f"a{i}:+")
        elif v <= -STILL_DOWN:
            out.add(f"a{i}:-")
    return out


def close_on_thread(devices) -> None:
    """Closes the devices on a daemon thread (os.close lets go of the GIL); never blocks the caller."""
    import threading

    def run():
        for d in devices:
            d.close()
    threading.Thread(target=run, name="pad-close", daemon=True).start()


class RealPads:
    """The real state of every open pad: `down()` = the signatures down now (all pads together), or None when nothing can say."""

    def __init__(self, devices: str = DEVICES, opener=None, ioctl=None, close_later=None):
        self.devices, self.opener, self.ioctl = devices, opener, ioctl
        self.close_later = close_later or close_on_thread   # how a reopen lets go of the old devices
        self.pads: list = []          # (pygame joystick, [Device], kinds read from the kernel)

    def close(self) -> None:
        for _joy, devs, _k in self.pads:
            for d in devs:
                d.close()
        self.pads = []

    def open(self, joysticks, log=None) -> None:
        """Pairs each pygame joystick with its event device(s) by name (Linux only; elsewhere SDL's state alone).
        The old devices are closed off the main thread: an evdev close took 50-110 ms on the SP (12-19, the first moving
        frame after start-up's JOYDEVICEADDED). Nothing reads them any more once they are out of self.pads."""
        old = [d for _joy, devs, _k in self.pads for d in devs]
        self.pads = []
        if old:
            self.close_later(old)
        linux = os.path.exists(self.devices)
        for joy in joysticks:
            devs, kinds = [], ""
            if linux:
                try:
                    name = joy.get_name()
                    sdl = (joy.get_numbuttons(), joy.get_numaxes(), joy.get_numhats())
                except Exception:      # noqa: BLE001 - a pad gone meanwhile: SDL's state only
                    name, sdl = None, None
                for path in event_paths(name, self.devices) if name else []:
                    try:
                        devs.append(Device(path, ioctl=self.ioctl, opener=self.opener))
                    except OSError:
                        continue
                if devs and sdl is not None:
                    mine = devs[0].counts()
                    kinds = "".join(k for k, a, b in zip("bah", mine, sdl) if a == b)
                    if log is not None:
                        log.info("real pad state for %s: kernel %s (buttons %d/%d, axes %d/%d, hats %d/%d)", name,
                                 ", ".join({"b": "buttons", "a": "axes", "h": "hats"}[k] for k in kinds) or "not used",
                                 mine[0], sdl[0], mine[1], sdl[1], mine[2], sdl[2])
            self.pads.append((joy, devs, kinds))

    def down(self):
        """Signatures down now on any pad; None = no pad could be read at all."""
        out, read = set(), False
        for joy, devs, kinds in self.pads:
            got = None
            if devs and kinds:
                try:
                    got = set()
                    for d in devs:
                        got |= d.down(kinds)
                except (OSError, struct.error, TypeError):
                    got = None
            rest = "".join(k for k in "bha" if k not in kinds) if got is not None else "bha"
            try:
                sdl = {s for s in sdl_down(joy) if s[0] in rest}
            except Exception:          # noqa: BLE001 - a pad gone or quit: what the kernel said, if anything
                sdl = None
            if got is None and sdl is None:
                continue
            read = True
            out |= (got or set()) | (sdl or set())
        return out if read else None
