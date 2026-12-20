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

Rest cap (2026-12-17, heat guard thread: SP 1's still menu sat at 1200 MHz, ~27 % of a core, warm on a couch): while the menu rests
(rest.py: 30 s without a press, no game) the policy's scaling_max_freq is lowered to the highest listed clock at or under REST_TOP_KHZ
(792 MHz on the RG SP, whose steps are 480 / 792 / 1008 ...). Two frames a second need no more. Nothing shows: the first press lifts it BEFORE the floor goes up, and every drop() (a game
starts, exit, sleep) lifts it too. Same rules as the floor: noted in TOP_MARK first, put back from there after a crash, only ever put
back when the value is still ours (someone else's later setting stays), any error turns it off for the run.

Hands off during a game (2026-12-19, SP 4 Hollow Knight leg hit the 69 C stop): while any game runs beside a still-open CartShelf
(one started outside it, found by rest.py), nothing here writes a clock. Before, every press the game got also reached CartShelf and
raised the minimum to the floor (pinned at the game's own maximum when a port had stepped it lower, e.g. HK's hkmem heat steps) and
could lift the maximum back to the top. Now: the moment a game is seen, what is still ours is put back once (the same "only if still
ours" rule), then presses, ticks and rests do nothing until the game is gone.
"""
from __future__ import annotations

import atexit
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

POLICY = "/sys/devices/system/cpu/cpufreq/policy0"
MARK = "/tmp/cartshelf_cpu_floor"        # the min it had, while ours is set
TOP_MARK = "/tmp/cartshelf_cpu_top"      # the max it had, while the rest cap is set
REST_TOP_KHZ = 816000                    # the rest cap's ceiling: the highest listed step at or under it (792000 on the RG SP)
FLOOR_KHZ = 1008000
STILL_S = 0.5      # a press after this long without one raises the floor
HOLD_S = 1.5       # dropped this long after the last press
ENV = "CARTSHELF_CPU_BOOST"


class Boost:
    def __init__(self, enabled: bool, policy=POLICY, mark=MARK, floor: int = FLOOR_KHZ, top_mark=TOP_MARK,
                 rest_top: int = REST_TOP_KHZ):
        self.enabled = bool(enabled) and os.environ.get(ENV, "").strip().lower() != "off"
        self.min_path = Path(policy) / "scaling_min_freq"
        self.max_path = Path(policy) / "scaling_max_freq"
        self.mark = Path(mark)
        self.top_mark = Path(top_mark)
        self.floor = floor
        self.rest_top = rest_top
        self.top_saved: int | None = None   # the max it had before the rest cap; None = no cap set
        self.top_set: int | None = None     # the cap we wrote
        self.cap_on = bool(enabled) and os.environ.get(ENV, "").strip().lower() != "off"
        self.saved: int | None = None       # the min it had before ours; None = ours isn't set
        self.last_input = float("-inf")
        self.in_game = False                # a game runs beside CartShelf: hands off every clock (rest())
        self._exit_hooked = False
        if self.enabled:
            self._recover()
            self._recover_top()

    @property
    def raised(self) -> bool:
        return self.saved is not None

    def on_input(self, now: float) -> None:
        """A press (any button / key). The first after a still screen raises the floor. Nothing while a game runs."""
        if self.in_game:
            return
        self.lift()                          # first: a floor above the cap would be refused
        if not self.enabled:
            return
        still = now - self.last_input >= STILL_S
        self.last_input = now
        if still and not self.raised:
            self._raise()

    def tick(self, now: float, busy: bool = False) -> None:
        """Every frame: drops the floor HOLD_S after the last press, once nothing moves any more (`busy`: the press's
        own motion, e.g. a long scroll, still runs)."""
        if self.raised and not busy and not self.in_game and now - self.last_input >= HOLD_S:
            self.drop()

    def rest(self, on: bool, game: bool = False) -> None:
        """Every frame: `on` = the menu rests (no press for rest.REST_S, no game): the rest cap goes on; off lifts it.
        `game`: a game runs beside CartShelf: what is still ours goes back once, then hands off until it ends."""
        if game:
            if not self.in_game:
                self.drop()                  # (each only where the value is still ours / was ours)
                self.in_game = True
            return
        self.in_game = False
        if not on:
            self.lift()
        elif self.top_saved is None and self.cap_on and self.saved is None:
            self._cap()

    def lift(self) -> None:
        """The rest cap off: the max it had, if the value is still ours. Safe any time."""
        if self.top_saved is None:
            return
        saved, ours, self.top_saved, self.top_set = self.top_saved, self.top_set, None, None
        try:
            now_top = int(self.max_path.read_text().strip())
            if now_top == ours:
                self.max_path.write_text(str(saved))
            self.top_mark.unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            self._cap_off(f"lifting the CPU top clock failed: {exc}")

    def drop(self) -> None:
        """Puts the min back (a game starts, exit, sleep, idle), and the max (the rest cap). Safe to call any time, any number of times."""
        self.lift()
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

    def _cap(self) -> None:
        try:
            top = int(self.max_path.read_text().strip())
            listed = self.max_path.with_name("scaling_available_frequencies")
            freqs = sorted(int(f) for f in listed.read_text().split()) if listed.is_file() else []
            fits = [f for f in freqs if f <= self.rest_top]
            target = fits[-1] if fits else (self.rest_top if not freqs else None)
            if target is None or top <= target:      # nothing lower to go to, or already that low (someone else's setting)
                return
            low = int(self.min_path.read_text().strip())
            if target < low:                         # (a raised minimum: the cap waits)
                return
            self.top_mark.write_text(str(top))       # first: a crash after the write below can still be undone
            self.top_saved, self.top_set = top, target
            self.max_path.write_text(str(target))
        except (OSError, ValueError) as exc:
            self._cap_off(f"capping the CPU top clock failed: {exc}")
            return
        if not self._exit_hooked:
            atexit.register(self.drop)
            self._exit_hooked = True

    def _recover_top(self) -> None:
        """A rest cap left by a CartShelf that ended without lifting it: lifted now."""
        try:
            if not self.top_mark.is_file():
                return
            old = int(self.top_mark.read_text().strip())
            self.max_path.write_text(str(old))
            self.top_mark.unlink(missing_ok=True)
            log.warning("CPU top clock put back to %s kHz (left capped by the last run)", old)
        except (OSError, ValueError) as exc:
            self._cap_off(f"putting back the last run's CPU top clock failed: {exc}")

    def _cap_off(self, why: str) -> None:
        log.warning("CPU rest cap off for this run: %s", why)
        if self.top_saved is not None:
            saved, self.top_saved, self.top_set = self.top_saved, None, None
            try:
                self.max_path.write_text(str(saved))
                self.top_mark.unlink(missing_ok=True)
            except OSError:
                pass
        self.cap_on = False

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
