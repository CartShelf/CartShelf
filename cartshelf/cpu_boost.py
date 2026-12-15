"""A short CPU floor after a still screen (RG SP only; manager-approved option A, 2026-12-06).

Why: a still screen draws almost nothing (redraw.py), so the kernel's schedutil governor lets the CPU sink to its lowest
clock (480 MHz on the RG SP). The first frames after the next press then run there: the Systems page draws ~40 ms a frame
at 480 MHz against ~19 ms at 1008 (diagnostics, beta 6897d77: "frames while moving" 5 over 33 ms).

What: the first press after STILL_S without one raises the policy's scaling_min_freq to FLOOR_KHZ; HOLD_S after the last
press it goes back to the value it had. Nothing runs while the screen is still, so a resting CartShelf keeps the lowest
clock (battery). Rules (games first):
- drop() before a game starts, at exit (also atexit), and on the way to sleep; the App calls it there;
- a value we raised is noted in MARK (/tmp): if CartShelf ended without putting it back (a crash, a kill), the next start
  puts it back from there; /tmp and the kernel's own value both go at a reboot;
- any error reading or writing it turns the floor off for this run (logged once) after trying to put the value back;
- CARTSHELF_CPU_BOOST=off turns it off; only the RG SP's profile on the device turns it on (for_app).
"""
from __future__ import annotations

import atexit
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

POLICY = "/sys/devices/system/cpu/cpufreq/policy0"
MARK = "/tmp/cartshelf_cpu_floor"        # the min it had, while ours is set
FLOOR_KHZ = 1008000
STILL_S = 0.5      # a press after this long without one raises the floor
HOLD_S = 1.5       # dropped this long after the last press
ENV = "CARTSHELF_CPU_BOOST"


class Boost:
    def __init__(self, enabled: bool, policy=POLICY, mark=MARK, floor: int = FLOOR_KHZ):
        self.enabled = bool(enabled) and os.environ.get(ENV, "").strip().lower() != "off"
        self.min_path = Path(policy) / "scaling_min_freq"
        self.max_path = Path(policy) / "scaling_max_freq"
        self.mark = Path(mark)
        self.floor = floor
        self.saved: int | None = None       # the min it had before ours; None = ours isn't set
        self.last_input = float("-inf")
        self._exit_hooked = False
        if self.enabled:
            self._recover()

    @property
    def raised(self) -> bool:
        return self.saved is not None

    def on_input(self, now: float) -> None:
        """A press (any button / key). The first after a still screen raises the floor."""
        if not self.enabled:
            return
        still = now - self.last_input >= STILL_S
        self.last_input = now
        if still and not self.raised:
            self._raise()

    def tick(self, now: float, busy: bool = False) -> None:
        """Every frame: drops the floor HOLD_S after the last press, once nothing moves any more (`busy`: the press's
        own motion, e.g. a long scroll, still runs)."""
        if self.raised and not busy and now - self.last_input >= HOLD_S:
            self.drop()

    def drop(self) -> None:
        """Puts the min back (a game starts, exit, sleep, idle). Safe to call any time, any number of times."""
        if self.saved is None:
            return
        saved, self.saved = self.saved, None
        try:
            self.min_path.write_text(str(saved))
            self.mark.unlink(missing_ok=True)
        except OSError as exc:
            self._off(f"putting back the CPU minimum failed: {exc}")

    # -- inside --------------------------------------------------------------------------------------------------------

    def _raise(self) -> None:
        try:
            now_min = int(self.min_path.read_text().strip())
            top = int(self.max_path.read_text().strip())
            floor = min(self.floor, top)
            if now_min >= floor:                     # already that high (someone else's setting): leave it alone
                return
            self.mark.write_text(str(now_min))       # first: a crash after the write below can still be undone
            self.saved = now_min
            self.min_path.write_text(str(floor))
        except (OSError, ValueError) as exc:
            self._off(f"raising the CPU minimum failed: {exc}")
            return
        if not self._exit_hooked:
            atexit.register(self.drop)
            self._exit_hooked = True

    def _recover(self) -> None:
        """A floor left by a CartShelf that ended without putting it back: put it back now."""
        try:
            if not self.mark.is_file():
                return
            old = int(self.mark.read_text().strip())
            self.min_path.write_text(str(old))
            self.mark.unlink(missing_ok=True)
            log.warning("CPU minimum put back to %s kHz (left raised by the last run)", old)
        except (OSError, ValueError) as exc:
            self._off(f"putting back the last run's CPU minimum failed: {exc}")

    def _off(self, why: str) -> None:
        log.warning("CPU floor off for this run: %s", why)
        if self.saved is not None:
            saved, self.saved = self.saved, None
            try:
                self.min_path.write_text(str(saved))
                self.mark.unlink(missing_ok=True)
            except OSError:
                pass
        self.enabled = False


def for_app(cfg) -> Boost:
    """The App's: on only for the RG SP's profile on the device itself."""
    from .config import on_device
    return Boost(getattr(cfg, "profile", "") == "rg34xx-sp" and on_device())
