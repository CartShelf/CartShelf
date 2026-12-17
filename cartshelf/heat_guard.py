"""Heat guard: a handheld left on the menu that gets dangerously hot goes to sleep (owner, 2026-12-17).

Why: SP 1 sat on the CartShelf menu on a soft couch while charging and got warm (56-57 C at zone0). Nothing in CartShelf read the
temperature. Owner's rule: only when it sits idle on the menu, only when it is really too hot ("dangerous for the device"), no
message (it just sleeps), never during a game.

The numbers (Knulli on the RG SP, thermal zone0, SP operator 2026-12-14): the kernel slows the CPU at 60 C and harder at 70 C
(passive trip points) and powers off at 115 C (critical). Normal use: the menu at rest ~50-57 C, the hardest game legs 65-68 C
(the project's test stop is 68-69 C). So:
- SOC_C (75 C): above the kernel's firm 70 C slow-down and every game we have measured, far under its 115 C power-off. The menu
  alone can't get there in normal use; covered, sun, a hot car or a fault can.
- BATTERY_C (55 C), when the battery reports a temperature (power_supply/*/temp, tenths of a degree): lithium cells shouldn't
  charge above ~45 C and are at their limit around 60 C; a charging handheld under a blanket heats the cell more than the chip.
- Both must read hot on HOT_READS looks in a row (CHECK_S apart), so a single odd reading never sleeps it.
- Idle: no press for IDLE_S (the same 30 s after which the menu rests, rest.py), CartShelf's own screen up (no game started from
  it, no game started outside it, no game launching), and only on a live handheld (the PC and Android never sleep from here).

Sleep = knulli-suspend, what Knulli's power button runs (the power button wakes it, as always). Not when a suspend is already under
way (power key, lid, Knulli's idle sleep). Reading the temperature is one small file read every CHECK_S, only while idle on the
menu; nothing else runs.
"""
from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)

SOC_C = 75.0
BATTERY_C = 55.0
CHECK_S = 10.0
HOT_READS = 2
IDLE_S = 30.0
AFTER_WAKE_S = 120.0      # after a sleep the guard looks again only this long after the wake (it cools while asleep)
ZONES = Path("/sys/class/thermal")
POWER = Path("/sys/class/power_supply")
SLEEP_CMD = ("knulli-suspend",)


def soc_temp(zones=None):
    """zone0's temperature in C (Knulli's trip points are on it), else the hottest zone; None when none can be read."""
    root = Path(zones or ZONES)
    first = _milli(root / "thermal_zone0" / "temp")
    if first is not None:
        return first
    try:
        temps = [_milli(z / "temp") for z in sorted(root.glob("thermal_zone*"))]
    except OSError:
        return None
    temps = [t for t in temps if t is not None]
    return max(temps) if temps else None


def battery_temp(power=None):
    """The battery's temperature in C (power_supply/<battery>/temp, tenths of a degree), or None (no battery / no sensor)."""
    root = Path(power or POWER)
    try:
        supplies = sorted(d for d in root.iterdir() if d.is_dir())
    except OSError:
        return None
    for d in supplies:
        try:
            if (d / "type").read_text(encoding="ascii", errors="replace").strip() != "Battery":
                continue
            raw = int((d / "temp").read_text(encoding="ascii", errors="replace").strip())
        except (OSError, ValueError):
            continue
        c = raw / 10.0
        if -20.0 <= c <= 150.0:            # (a driver with no real sensor reports nonsense or 0 tenths: kept out of the rule below)
            return c if c != 0.0 else None
    return None


def _milli(path):
    try:
        v = int(Path(path).read_text(encoding="ascii", errors="replace").strip())
    except (OSError, ValueError):
        return None
    c = v / 1000.0 if abs(v) > 1000 else float(v)       # (millidegrees; a driver that gives whole degrees still reads right)
    return c if -20.0 <= c <= 200.0 else None


def too_hot(soc, battery) -> str | None:
    """Why it is too hot ("chip 76 C" / "battery 56 C"), or None."""
    if soc is not None and soc >= SOC_C:
        return f"chip {soc:.0f} C"
    if battery is not None and battery >= BATTERY_C:
        return f"battery {battery:.0f} C"
    return None


class Guard:
    def __init__(self, enabled: bool, read_soc=soc_temp, read_battery=battery_temp, sleep=None, suspending=None,
                 clock=time.monotonic):
        self.enabled = bool(enabled)
        self.read_soc, self.read_battery = read_soc, read_battery
        self._sleep = sleep or knulli_suspend
        self._suspending = suspending or _suspend_under_way
        self.clock = clock
        self.next_look = 0.0
        self.hot = 0                       # hot readings in a row
        self.last = None                   # (soc, battery) of the last look, for the log / diagnostics
        self.slept = 0                     # sleeps this run

    def tick(self, idle_s: float, on_menu: bool) -> bool:
        """Once a frame. `idle_s`: seconds since the last press; `on_menu`: CartShelf's own screen, no game running or starting.
        True when it just put the handheld to sleep."""
        if not self.enabled:
            return False
        now = self.clock()
        if not on_menu or idle_s < IDLE_S:
            self.hot = 0
            return False
        if now < self.next_look:
            return False
        self.next_look = now + CHECK_S
        soc, battery = self.read_soc(), self.read_battery()
        self.last = (soc, battery)
        why = too_hot(soc, battery)
        if why is None:
            if self.hot:
                log.info("heat guard: cooled again (chip %s C, battery %s C)", _c(soc), _c(battery))
            self.hot = 0
            return False
        self.hot += 1
        log.warning("heat guard: %s while idle on the menu (%d of %d looks)", why, self.hot, HOT_READS)
        if self.hot < HOT_READS:
            return False
        self.hot = 0
        if self._suspending():
            log.info("heat guard: a suspend is already under way")
            return False
        log.warning("heat guard: too hot while idle on the menu (%s): going to sleep", why)
        self.slept += 1
        self._sleep()
        self.next_look = self.clock() + AFTER_WAKE_S
        return True


def _c(v):
    return "?" if v is None else f"{v:.0f}"


def knulli_suspend() -> None:
    """knulli-suspend, waited for (it returns after the wake); never raises."""
    try:
        subprocess.run(list(SLEEP_CMD), timeout=600, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("heat guard: knulli-suspend: %s", exc)


def _suspend_under_way() -> bool:
    try:
        from .ingame.watcher import suspend_started
        return suspend_started()
    except Exception:  # noqa: BLE001 - never stop the menu over this
        return False


def for_app(app) -> Guard:
    """On only on a live Knulli handheld (the handheld's build on the device itself)."""
    from . import rest
    from .config import on_device
    device = getattr(app, "device", None)
    on = (rest.applies(app) and bool(getattr(device, "live", False)) and on_device()
          and getattr(app.cfg, "heat_guard", True) is not False)
    return Guard(on, sleep=getattr(app, "heat_sleep", None))
