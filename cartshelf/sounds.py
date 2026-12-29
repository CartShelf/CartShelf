"""Subtle interface sounds (2026-11-19, owner's request: "similar to Steam Big Picture",
with a setting to turn them off).

Valve's sounds are theirs, so nothing is copied: every sound here is synthesized at
start-up from a few sine tones with soft attacks and quick decays (pure Python, no
files, no numpy). The feel aimed for: short rounded "tocks" for moving, a soft two-note
chime for choosing, a gentle downward glide for going back, quiet overall.

Modes (Config.sounds): "all" (default since 2026-11-19: menus plus moving along the
shelves and the Systems page), "menus" (START menu only), "off" (the mixer isn't even
opened). Shelves use their own lighter ticks ("nav", "nav_home").

The mixer is closed while a game or the diagnostics run, so CartShelf never holds the
sound device, and opened again afterwards (suspend / resume).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import struct
import sys
import time
from array import array
from pathlib import Path

import pygame

from . import sound_guard

log = logging.getLogger(__name__)

VOLUME = 0.5          # on top of each sound's own (already low) level
_CLOSERS: list = []   # every "sound-close" thread started (main.quick_exit asks stuck() before running the exit handlers)


def stuck() -> bool:
    """A mixer close still running: SDL's audio thread is stuck, and anything that ends SDL (pygame.quit, pygame's own exit
    handler) would wait for it for good (SP 4 2026-12-19, rc4: TERM logged exit 143, then the process never ended)."""
    return any(t.is_alive() for t in _CLOSERS)


def let_go(wait: float = 2.0) -> bool:
    """The mixer, if it is still open, closed on a thread of its own before the exit handlers run (main.quick_exit, after an error too).
    False = it doesn't close: without WirePlumber pygame's own clean-up waited for good (SP 4 2026-12-29, TERM ignored)."""
    if stuck():
        return False
    if sys.modules.get("pygame.mixer") is not None and pygame.mixer.get_init():
        import threading
        t = threading.Thread(target=Sounds._close, name="sound-close", daemon=True)
        t.start()
        _CLOSERS.append(t)
        t.join(wait)
    return not stuck()


MENU_SOUNDS = {"move", "change", "select", "back", "open", "close", "toggle"}


def _tone(rate: int, ms: float, parts, attack_ms: float = 1.5, tau_ms: float = 12.0,
          level: float = 0.2, start_ms: float = 0.0, out=None):
    """Add a decaying tone to `out` (a list of floats). `parts`: (start Hz, end Hz,
    weight) per partial; the pitch glides from start to end."""
    n = int(rate * (start_ms + ms) / 1000)
    if out is None:
        out = [0.0] * n
    elif len(out) < n:
        out.extend([0.0] * (n - len(out)))
    s0 = int(rate * start_ms / 1000)
    count = n - s0
    attack = max(1, int(rate * attack_ms / 1000))
    tau = rate * tau_ms / 1000
    phases = [0.0] * len(parts)
    for i in range(count):
        env = (i / attack if i < attack else 1.0) * math.exp(-i / tau)
        if i > count - 32:                      # no click at the very end
            env *= (count - i) / 32
        x = i / max(1, count - 1)
        v = 0.0
        for k, (f0, f1, w) in enumerate(parts):
            phases[k] += 2 * math.pi * (f0 + (f1 - f0) * x) / rate
            v += w * math.sin(phases[k])
        out[s0 + i] += v * env * level
    return out


def _designs(rate: int) -> dict:
    t = _tone
    return {
        # moving between items: a short, rounded tick with a little body under it
        "move": t(rate, 34, [(1760, 1620, 1.0), (3520, 3240, 0.12)], tau_ms=7, level=0.20,
                  out=t(rate, 34, [(430, 400, 1.0)], tau_ms=9, level=0.07)),
        # scrolling through games: lighter and shorter than "move", since holding the D-pad
        # plays it ~14 times a second
        "nav": t(rate, 22, [(2093, 1975, 1.0), (4186, 3950, 0.08)], attack_ms=1, tau_ms=4.5, level=0.15,
                 out=t(rate, 22, [(523, 494, 1.0)], attack_ms=1, tau_ms=6, level=0.05)),
        # moving between consoles on the Systems page: a little deeper and rounder
        "nav_home": t(rate, 40, [(1175, 1047, 1.0), (2350, 2094, 0.1)], attack_ms=2, tau_ms=10, level=0.16,
                      out=t(rate, 40, [(294, 262, 1.0)], attack_ms=2, tau_ms=12, level=0.07)),
        # changing a value (left / right on a setting)
        "change": t(rate, 36, [(1380, 1300, 1.0), (2760, 2600, 0.1)], tau_ms=8, level=0.20),
        # a switch flipping
        "toggle": t(rate, 26, [(1500, 1500, 1.0)], tau_ms=5, level=0.17,
                    out=t(rate, 30, [(2100, 2100, 1.0)], tau_ms=6, level=0.11, start_ms=14)),
        # choosing: a warm, welcoming rising chord (G5 - C6 - E6), each note a little later
        # and ringing a little longer, with a soft octave below for body. ~0.3 s (owner asked
        # for it "a little longer and more welcoming", 2026-11-19).
        "select": t(rate, 230, [(1319, 1319, 1.0), (2638, 2638, 0.06)], attack_ms=6, tau_ms=85,
                    level=0.12, start_ms=70,
                    out=t(rate, 220, [(1047, 1047, 1.0), (523, 523, 0.25)], attack_ms=5, tau_ms=70,
                          level=0.12, start_ms=35,
                          out=t(rate, 200, [(784, 784, 1.0), (392, 392, 0.3)], attack_ms=4, tau_ms=55,
                                level=0.12))),
        # going back: a gentle glide down
        "back": t(rate, 80, [(1046, 784, 1.0), (2092, 1568, 0.08)], tau_ms=26, level=0.16),
        # the menu opening / closing: a soft swell up / down
        "open": t(rate, 120, [(587, 988, 1.0), (1174, 1976, 0.1)], attack_ms=8, tau_ms=45, level=0.15),
        "close": t(rate, 100, [(988, 587, 1.0), (1976, 1174, 0.1)], attack_ms=4, tau_ms=35, level=0.14),
    }


# The made sounds kept on the card (owner 2026-12-03: "Sounds and theme" took 1.3-1.4 s of every start after a game on the SP, and
# making them is pure Python maths on a thread that competes with the start-up): <CACHE>/sounds-<key>.bin, the key from this file's
# own text, the mixer's format and VOLUME, so any change to the sounds makes them again. App sets CACHE; None = nothing kept.
CACHE = [None]
_MAGIC = b"CSSND1"


def _cache_file(fmt):
    folder = CACHE[0]
    if folder is None or fmt is None:
        return None
    try:
        src = Path(__file__).read_bytes()
    except OSError:
        return None
    key = hashlib.sha256(src + repr((tuple(fmt), VOLUME)).encode("utf-8")).hexdigest()[:16]
    return Path(folder) / f"sounds-{key}.bin"


def load(fmt) -> dict | None:
    """{name: raw bytes} kept by an earlier start for this format, or None."""
    path = _cache_file(fmt)
    if path is None:
        return None
    try:
        data = path.read_bytes()
        if not data.startswith(_MAGIC):
            return None
        n = struct.unpack("<I", data[len(_MAGIC):len(_MAGIC) + 4])[0]
        at = len(_MAGIC) + 4
        index = json.loads(data[at:at + n].decode("utf-8"))
        at += n
        raw = {}
        for name, size in index:
            raw[name] = data[at:at + size]
            at += size
        if at != len(data) or set(raw) != set(_designs(8)):     # (names only: _designs at 8 Hz is a handful of samples)
            return None
        return raw
    except (OSError, ValueError, struct.error, TypeError):
        return None


def save(fmt, raw: dict) -> None:
    """Keep the made sounds for the next start (whole or not at all); older kept sounds go."""
    path = _cache_file(fmt)
    if path is None:
        return
    try:
        path.parent.mkdir(exist_ok=True)              # (only cache/ in the data folder: one that is gone is never made again)
        index = json.dumps([[name, len(b)] for name, b in raw.items()]).encode("utf-8")
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(_MAGIC + struct.pack("<I", len(index)) + index + b"".join(raw.values()))
        from . import safe_fs
        safe_fs.replace(tmp, path)                  # (retried while Windows holds it a moment)
        for old in path.parent.glob("sounds-*.bin"):
            if old != path:
                old.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("sounds not kept: %s", exc)


class Sounds:
    def __init__(self, mode: str = "menus"):
        self.mode = mode
        self._sounds: dict = {}
        self._raw: dict = {}      # name -> bytes, kept to rebuild after suspend / resume
        self._maker = None
        self._unsaved = None      # the format of sounds made but not kept on the card yet (_keep_made)
        self._format = None
        self.ok = False
        self._closer = None       # the thread closing the mixer (suspend); alive past its wait = the sound device is stuck
        self._reopen = False      # an open was skipped while it closed: the next sound tries again
        self._asked = 0.0         # when that was tried last while it was still closing
        if mode != "off":
            self._open(sound_guard.START_WAIT)

    def closing(self) -> bool:
        """The mixer is still closing on its thread (normally done within the suspend's wait; alive after it = stuck in ALSA).
        Nothing touches pygame.mixer meanwhile: a second call into SDL's audio would wait on the same stuck thread."""
        return self._closer is not None and self._closer.is_alive()

    def _open(self, wait: float = 0.0) -> None:
        # (a sound system that doesn't answer would hold the whole program here for good: sound_guard.py, SP 4 2026-12-29)
        # The guard is asked first: a mixer that can't close waits for WirePlumber too, and ends once it runs again (SP 4 2026-12-29: silent
        # after a game until CartShelf's next start, because nobody asked while it was closing)
        if not sound_guard.ready(wait) or self.closing():
            self.ok, self._reopen = False, True
            return
        self._reopen = False
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            self._format = pygame.mixer.get_init()
            self._sounds = {}
            self.ok = True
        except (pygame.error, ValueError, TypeError) as exc:
            log.warning("menu sounds off (no sound device?): %s", exc)
            self.ok = False
            return
        if not self._raw and self._maker is None:
            kept = load(self._format)
            if kept is not None:          # made at an earlier start: no maths at all
                self._raw = kept
                return
            # making them is pure Python maths (~15 ms on a PC, far more on the RG SP):
            # done in the background so start-up isn't slower; silent until ready
            import threading
            self._maker = threading.Thread(target=self._make, args=(self._format,), name="sound-make", daemon=True)
            self._maker.start()

    def _make(self, fmt) -> None:
        rate, size, channels = fmt
        raw = {}
        for name, wave in _designs(rate).items():
            pcm = array("h", (max(-32767, min(32767, int(v * VOLUME * 32767))) for v in wave))
            if channels == 2:
                both = array("h", [0]) * (len(pcm) * 2)
                both[0::2] = pcm
                both[1::2] = pcm
                pcm = both
            raw[name] = pcm.tobytes()
        self._raw = raw   # one assignment: play() sees all or nothing
        self._unsaved = fmt   # kept by the main thread at the next sound (_keep_made), never from this thread

    def _keep_made(self) -> None:
        """The sounds just made, kept on the card for the next start: on the main thread (from _sound), once after they were made.
        Never from the maker thread: its write could land while the data folder is being removed (a test's temp folder: "The
        directory is not empty", test_welcome 2026-12-03)."""
        if self._unsaved is not None and self._raw:
            fmt, self._unsaved = self._unsaved, None
            save(fmt, self._raw)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        if mode == "off":
            self.suspend()
        elif not self.ok:
            self._open()

    def _ready(self) -> bool:
        """Open, or opened now if an earlier open was skipped while the mixer was still closing."""
        if not self.ok and self._reopen and self.mode != "off":
            if self.closing():                 # (stuck: every press would look through the running programs)
                if time.monotonic() - self._asked < self.ASK_AGAIN_S:
                    return False
                self._asked = time.monotonic()
            self._open()
        return self.ok

    def play(self, name: str) -> None:
        if not self._ready() or self.mode == "off":
            return
        if self.mode == "menus" and name not in MENU_SOUNDS:
            return
        self._sound(name)

    def play_nav(self, name: str) -> None:
        """A sound for moving around the shelves / Systems page (mode "all" only)."""
        if self.mode == "all":
            self.play_any(name)

    def play_any(self, name: str) -> None:
        if self._ready() and self.mode != "off":
            self._sound(name)

    def _sound(self, name: str) -> None:
        self._keep_made()
        snd = self._sounds.get(name)
        if snd is None:
            data = self._raw.get(name)
            if data is None:
                return        # still being made
            try:
                snd = self._sounds[name] = pygame.mixer.Sound(buffer=data)
            except pygame.error:
                return
        snd.play()

    ASK_AGAIN_S = 1.0     # between two tries to open while the mixer is still closing
    CLOSE_WAIT_S = 2.0    # how long suspend waits for the mixer to close (normally ~0.2 s on the SP)

    def suspend(self, wait: float | None = None) -> None:
        """Let go of the sound device (a game is starting, or CartShelf rests). The close runs on a "sound-close" thread that
        suspend waits for up to `wait` s (CLOSE_WAIT_S): SP 4 2026-12-19 (0.9.15 rc3), a game started outside CartShelf while
        it went to rest left SDL's audio thread stuck writing to ALSA, and pygame.mixer.quit() on the main thread waited for it
        for good (frozen screen, TERM ignored). Past the wait CartShelf goes on without sound; closing() keeps every other
        mixer call away until that thread ends."""
        self._sounds = {}
        self.ok = False
        self._reopen = False
        wait = self.CLOSE_WAIT_S if wait is None else wait
        if not self.closing():
            try:
                if not pygame.mixer.get_init():
                    return
            except pygame.error:
                return
            import threading
            self._closer = threading.Thread(target=self._close, name="sound-close", daemon=True)
            self._closer.start()
            _CLOSERS[:] = [t for t in _CLOSERS if t.is_alive()] + [self._closer]
        self._closer.join(wait)
        if self._closer.is_alive():
            log.warning("sound device still closing after %.1f s (its audio thread is stuck): going on without sound", wait)

    @staticmethod
    def _close() -> None:
        try:
            pygame.mixer.quit()
        except pygame.error:
            pass

    def resume(self) -> None:
        if self.mode != "off":
            self._open()
