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
from pathlib import Path

log = logging.getLogger(__name__)

IDLE_PERCENT = 10
FILE = "idle_light.json"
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

    # the saver's on_change(old, new)
    def on_change(self, old: str, new: str) -> None:
        from . import screensaver as ss
        try:
            if old == ss.OFF and new != ss.OFF:
                self.down()
            elif new == ss.OFF:
                self.up()
        except Exception:  # noqa: BLE001 - the light must never stop CartShelf
            log.exception("idle light")

    def down(self) -> None:
        idle = percent_of(self.cfg)
        if not idle or self.saved is not None:
            return
        now = self.device.live_brightness()
        if now is None or now <= idle:
            return
        if not self.device.set_backlight(idle):
            return
        self.saved, self.set_to = int(now), idle
        self._write({"level": self.saved, "set": idle})
        log.info("idle: backlight %d %% -> %d %%", self.saved, idle)

    def up(self) -> None:
        if self.saved is None:
            return
        saved, set_to = self.saved, self.set_to
        self.saved = self.set_to = None
        self._forget()
        now = self.device.live_brightness()
        if now is not None and abs(now - set_to) > SLACK:
            log.info("idle: backlight changed while idle (%d %%), kept", now)
            return
        self.device.set_backlight(saved)
        log.info("idle: backlight back to %d %%", saved)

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
            self.device.set_backlight(max(1, min(100, level)))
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
