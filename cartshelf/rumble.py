"""Vibration strength for every game on the handheld (owner, 2026-12-08: "the vibration in some ports are kind
intense"). One choice row, Controls & Wi-Fi > Vibration: Off / Low / Medium / High.

How rumble reaches games on Knulli: SDL2, SDL3 (most ports), standalone emulators
and RetroArch all drive the pad's motor through the kernel's force-feedback interface on its /dev/input/event node.
That interface has ONE device-wide strength, FF_GAIN (0..0xFFFF), that scales every effect from every program
(ff-memless keeps it on the device, not per open file). The RG SP's pad ("Anbernic RG34XX-SP Controller") has it:
capabilities/ff = "107030000 0", bit 96 (FF_GAIN) set (checked read-only on a gift SP, 2026-12-08).

So CartShelf
  - writes FF_GAIN to the pad when the row changes, at start-up and before each game (a pad that came back after a
    reset has its gain at 100 % again), and
  - sets knulli.conf `global.rumble_gain` (Knulli's configgen libretroConfig.py turns it into RetroArch's
    input_rumble_gain), because RetroArch's udev driver sends its own gain to the pad when a core starts; without
    this it would put it back at 100 %.
Only on the handheld (Device.live); the PC dev run logs what it would write. Never raises: a missing pad, no
permission or a damaged file means the games simply keep the strength they had.

The pad write runs on its own thread, never the screen's (SP 4, 2026-12-19: closing the pad's event node took 1.1 s
inside launch(), a 1205 ms frozen frame as a game started). The value lands in the kernel at os.write, before that slow
close, so the game still starts at the chosen strength; requests that come while a write is busy fold into one (the
newest level wins), and the sample rumble waits for the gain first.
"""
from __future__ import annotations

import logging
import os
import struct
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

# (value saved in config.json, label on the row, percent)
LEVELS = [("off", "Off", 0), ("low", "Low", 25), ("medium", "Medium", 50), ("high", "High", 100)]
DEFAULT = "medium"
PERCENT = {key: pct for key, _label, pct in LEVELS}
CONF_KEY = "global.rumble_gain"

EV_FF = 0x15
FF_GAIN = 0x60
FF_RUMBLE = 0x50
SAMPLE_MS = 200          # the sample rumble when the row changes (owner 2026-12-08: "does it rumble the device as a sample?")
SYS_INPUT = Path("/sys/class/input")
DEV_INPUT = Path("/dev/input")


def percent(level: str) -> int:
    return PERCENT.get(level, PERCENT[DEFAULT])


def has_gain(ff_caps: str) -> bool:
    """capabilities/ff is a bitmap printed as hex words, most significant first, 32 or 64 bits a word ("107030000 0" on
    the RG SP, a 64-bit kernel): is bit FF_GAIN set?"""
    words = (ff_caps or "").split()
    if not words:
        return False
    try:
        values = [int(w, 16) for w in words]
    except ValueError:
        return False
    # each word is an unsigned long: FF_MAX is 0x7f, so a 64-bit kernel (the RG SP) prints at most 2 words and a
    # 32-bit kernel up to 4
    bits = 32 if len(words) > 2 else 64
    word, bit = divmod(FF_GAIN, bits)
    index = len(values) - 1 - word
    return 0 <= index < len(values) and bool(values[index] >> bit & 1)


def pads(sys_input: Path = SYS_INPUT) -> list:
    """Names of the event nodes (event1, ...) whose device takes FF_GAIN, in order."""
    found = []
    try:
        nodes = sorted(sys_input.glob("event*"), key=lambda p: int("".join(c for c in p.name if c.isdigit()) or 0))
    except OSError:
        return found
    for node in nodes:
        try:
            caps = (node / "device" / "capabilities" / "ff").read_text(encoding="ascii", errors="replace")
        except OSError:
            continue
        if has_gain(caps):
            found.append(node.name)
    return found


def gain_event(pct: int) -> bytes:
    """One struct input_event (time left 0: the kernel stamps it) setting FF_GAIN to pct %."""
    pct = max(0, min(100, int(pct)))
    return struct.pack("@llHHi", 0, 0, EV_FF, FF_GAIN, 0xFFFF * pct // 100)


def set_pad_gain(pct: int, sys_input: Path = SYS_INPUT, dev_input: Path = DEV_INPUT) -> int:
    """FF_GAIN = pct % on every pad that takes it; how many were set."""
    done = 0
    for name in pads(sys_input):
        path = dev_input / name
        try:
            fd = os.open(path, os.O_WRONLY | getattr(os, "O_NONBLOCK", 0))
        except OSError as exc:
            log.warning("vibration: %s can't be opened: %s", path, exc)
            continue
        try:
            os.write(fd, gain_event(pct))
            done += 1
        except OSError as exc:
            log.warning("vibration: %s not set: %s", path, exc)
        finally:
            os.close(fd)
    return done


_gain_lock = threading.Lock()
_gain_wanted = None          # the newest percent not written yet
_gain_worker = None          # the thread writing it, while one runs


def _write_gains() -> None:
    """The gain thread: writes the newest wanted percent until none is left. Never raises."""
    global _gain_wanted, _gain_worker
    while True:
        with _gain_lock:
            pct, _gain_wanted = _gain_wanted, None
            if pct is None:
                _gain_worker = None
                return
        try:
            started = time.monotonic()
            if not set_pad_gain(pct):
                log.info("vibration: no pad with a strength setting found")
            took = time.monotonic() - started
            if took > 0.1:
                log.info("vibration: the pad took %.0f ms (on the gain thread, not the screen's)", took * 1000)
        except Exception:  # noqa: BLE001 - games keep the strength they had
            log.exception("vibration strength not applied")


def set_pad_gain_later(pct: int):
    """set_pad_gain(pct) on the gain thread; returns that thread. A write already running takes this percent when it
    is done (one thread at a time, newest level wins)."""
    global _gain_wanted, _gain_worker
    with _gain_lock:
        _gain_wanted = pct
        if _gain_worker is None:
            _gain_worker = threading.Thread(target=_write_gains, name="vibration-gain", daemon=True)
            _gain_worker.start()
        return _gain_worker


def wait_for_gain(timeout: float = 2.0) -> bool:
    """Waits (at most timeout s) for the gain thread to finish; True when no write is left."""
    with _gain_lock:
        worker = _gain_worker
    if worker is not None and worker is not threading.current_thread():
        worker.join(timeout)
        return not worker.is_alive()
    return True


def apply(device, level: str, conf: bool = True):
    """The level on the pad (on the gain thread, returned; None on a PC or a failure), and (conf) in knulli.conf for
    RetroArch when it differs (here, before the caller goes on: RetroArch reads it when the game starts). Never raises."""
    pct = percent(level)
    try:
        if conf and device.conf.get(CONF_KEY, "") != str(pct):
            device.conf.set(CONF_KEY, pct)
        if not device.live:
            log.info("(pc) would set the pad's vibration to %d %%", pct)
            return None
        return set_pad_gain_later(pct)
    except Exception:  # noqa: BLE001 - games keep the strength they had
        log.exception("vibration strength not applied")
        return None


def rumble_effect(ms: int = SAMPLE_MS) -> bytes:
    """struct ff_effect for one FF_RUMBLE of `ms`, both motors full (the pad's FF_GAIN makes it the chosen strength), id -1
    = a new effect. Layout: type, id, direction, trigger (button, interval), replay (length, delay) = 14 bytes, then the
    union, aligned to a pointer (it holds ff_periodic_effect's custom_data pointer) and as big as ff_periodic_effect."""
    head = struct.pack("@HhHHHHH", FF_RUMBLE, -1, 0, 0, 0, max(1, min(0xFFFF, int(ms))), 0)
    ptr = struct.calcsize("P")
    union_at = -(-len(head) // ptr) * ptr
    periodic = -(-(20 + ptr) // ptr) * ptr if ptr == 8 else 28      # 64-bit: 32 bytes, 32-bit: 28
    body = struct.pack("@HH", 0xFFFF, 0xFFFF)
    return head + bytes(union_at - len(head)) + body + bytes(periodic - len(body))


def eviocsff(size: int) -> int:
    """_IOW('E', 0x80, struct ff_effect)"""
    return (1 << 30) | (size << 16) | (ord("E") << 8) | 0x80


def _play(path: Path, ms: int) -> None:
    """Upload, play, wait, close: the kernel erases an effect when its file closes, so the file stays open for the
    rumble's length (on a thread, never the screen's). The new strength is on the pad first (the gain thread)."""
    wait_for_gain()
    try:
        import fcntl
    except ImportError:          # Windows: no pads of this kind
        return
    try:
        fd = os.open(path, os.O_RDWR | getattr(os, "O_NONBLOCK", 0))
    except OSError as exc:
        log.warning("vibration sample: %s can't be opened: %s", path, exc)
        return
    try:
        buf = bytearray(rumble_effect(ms))
        fcntl.ioctl(fd, eviocsff(len(buf)), buf, True)
        effect_id = struct.unpack_from("@h", buf, 2)[0]
        os.write(fd, struct.pack("@llHHi", 0, 0, EV_FF, effect_id, 1))
        time.sleep(ms / 1000 + 0.05)
    except OSError as exc:
        log.warning("vibration sample on %s: %s", path, exc)
    finally:
        os.close(fd)


def sample(device, level: str, sys_input: Path = SYS_INPUT, dev_input: Path = DEV_INPUT):
    """A short rumble at the level just chosen, on the first pad that has one; none for Off, none on a PC. Returns the
    thread (tests wait on it) or None. Never raises."""
    try:
        if percent(level) <= 0 or not getattr(device, "live", False):
            return None
        names = pads(sys_input)
        if not names:
            return None
        worker = threading.Thread(target=_play, args=(dev_input / names[0], SAMPLE_MS), name="vibration-sample",
                                  daemon=True)
        worker.start()
        return worker
    except Exception:  # noqa: BLE001
        log.exception("vibration sample not played")
        return None
