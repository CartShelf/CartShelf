"""The real backlight goes down while CartShelf is idle (owner 2026-12-18, card "Yes, about 10 %"; 0.9.14).

When the idle look starts (screensaver.py leaves OFF) the backlight is set to IDLE_PERCENT, if the person's own level is
higher; the first press (anything that ends the idle) puts back the exact level they had. Never lower than that and never
black: the spotlight must still read as "awake" (owner: an idle CartShelf must not look like a sleeping handheld).
Only the live backlight is written (Device.set_backlight), never display.brightness in knulli.conf, so a crash or a power
cut can't save the idle level as theirs. The level is also kept in <data>/idle_light.json while it is down; a start
that finds it (CartShelf ended while idle) puts it back.
A brightness key pressed while idle (Knulli's MENU + volume) changes the light itself: then the level found at wake isn't
ours any more and is kept as it is. Handheld (Knulli build) only; cfg.idle_backlight = the percent, 0 = off."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

log = logging.getLogger(__name__)

IDLE_PERCENT = 10
RISE_S, RISE_STEPS = 0.25, 4   # the light comes back with the spotlight (owner 2026-12-19: not abrupt, not long)
FILE = "idle_light.json"
OWN_S = 0.4        # s after our last change in which the screen's brightness may still read as changing
SLACK = 1          # % a read-back may differ from what was set (raw steps of 1/254)


def percent_of(cfg) -> int:
    try:
        v = int(getattr(cfg, "idle_backlight", IDLE_PERCENT))
    except (TypeError, ValueError):
        return IDLE_PERCENT
    return 0 if v <= 0 else max(1, min(100, v))


class IdleLight:
    def __init__(self, device, cfg):
        self.device, self.cfg = device, cfg
        self.saved = None          # the person's level while it is down
        self.set_to = None         # what we set
        self.path = Path(cfg.data_dir) / FILE
        self.rise = []             # [(due, percent)] still to set as the light comes back
        self.moved = None          # when we last set the light (seconds, monotonic)

    def moving(self) -> bool:
        """We are changing the light, or did a moment ago: the level card must not take it for the brightness key (a volume key
        that wakes the handheld showed the brightness card, owner 2026-12-22)."""
        return bool(self.rise) or self.moved is not None and time.monotonic() - self.moved < OWN_S

    def _set(self, percent: int) -> bool:
        self.moved = time.monotonic() + 10       # (still being set, by a program on some handhelds: not over before it is)
        try:
            return self.device.set_backlight(percent)
        finally:
            self.moved = time.monotonic()

    # the saver's on_change(old, new)
    def on_change(self, old: str, new: str) -> None:
        from . import screensaver as ss
        try:
            if old == ss.OFF and new != ss.OFF:
                self.down()
            elif new == ss.OFF:
                self.up(time.monotonic())
        except Exception:  # noqa: BLE001 - the light must never stop CartShelf
            log.exception("idle light")

    def down(self) -> None:
        self.finish()
        idle = percent_of(self.cfg)
        if not idle or self.saved is not None:
            return
        now = self.device.live_brightness()
        if now is None or now <= idle:
            return
        if not self._set(idle):
            return
        self.saved, self.set_to = int(now), idle
        self._write({"level": self.saved, "set": idle})
        log.info("idle: backlight %d %% -> %d %%", self.saved, idle)

    def up(self, now: float | None = None) -> None:
        """`now` (seconds, monotonic): rise in RISE_STEPS over RISE_S, set by tick(); None = at once."""
        if self.saved is None:
            return
        saved, set_to = self.saved, self.set_to
        self.saved = self.set_to = None
        self._forget()
        level = self.device.live_brightness()
        if level is not None and abs(level - set_to) > SLACK:
            log.info("idle: backlight changed while idle (%d %%), kept", level)
            return
        if now is None or RISE_S <= 0:
            self._set(saved)
        else:
            self.rise = [(now + RISE_S * k / RISE_STEPS, round(set_to + (saved - set_to) * k / RISE_STEPS))
                         for k in range(1, RISE_STEPS + 1)]
            self.tick(now)
        log.info("idle: backlight back to %d %%", saved)

    def tick(self, now: float) -> None:
        """Once a frame: the steps of the rise that are due (the last one is the person's exact level)."""
        due = [lv for at, lv in self.rise if at <= now + 1e-9]
        if due:
            self.rise = self.rise[len(due):]
            self._set(due[-1])

    def finish(self) -> None:
        """The rest of the rise at once (quit, idle again)."""
        if self.rise:
            level, self.rise = self.rise[-1][1], []
            self._set(level)

    def at_start(self) -> None:
        """CartShelf ended while idle (quit, crash, power off): put the person's level back."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self._forget()
        try:
            level, set_to = int(data["level"]), int(data["set"])
        except (KeyError, TypeError, ValueError):
            return
        now = self.device.live_brightness()
        if now is None or abs(now - set_to) <= SLACK:
            self._set(max(1, min(100, level)))
            log.info("idle: backlight put back to %d %% at start", level)

    def _write(self, data) -> None:
        try:
            self.path.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

    def _forget(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass
