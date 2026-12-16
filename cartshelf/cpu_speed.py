"""Game Settings > CPU speed (owner's pick, 2026-12-16): Knulli's own CPU governor, one global row.

Why: PortMaster leaves clock raising to the CFW and the user ("a good thing to suggest in the readme"), so CartShelf
offers Knulli's setting instead of any port raising clocks itself.

What: the row writes `system.cpu.governor` in knulli.conf / batocera.conf (Batocera v33+ key, applied by Knulli at boot)
and sets each cpufreq policy's scaling_governor at once, so it works without a reboot. Stock clocks only: no governor
goes past the CPU's own top speed, and the kernel's heat throttling still applies (the no-70 C rule).
- Balanced (key removed): Knulli's default. Not written to the CPU at start-up, only when picked again from another
  choice (then schedutil, or ondemand where schedutil is missing).
- Max speed: performance (stock top clock all the time; warmer, shorter battery).
- Battery saver: conservative (slower to speed up; ondemand / powersave where missing).
At CartShelf's start a saved Max speed / Battery saver is applied again (a game's own clock script may have left
another governor behind). Only on the device (`live`); a PC run only writes its dev batocera.conf.
"""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

KEY = "system.cpu.governor"
CPUFREQ = Path("/sys/devices/system/cpu/cpufreq")
CHOICES = [("", "Balanced"), ("performance", "Max speed"), ("conservative", "Battery saver")]
# what each choice falls back to when the kernel lacks it (first one available wins)
FALLBACKS = {
    "": ("schedutil", "ondemand"),
    "performance": ("performance",),
    "conservative": ("conservative", "ondemand", "powersave"),
}
HELP = "How fast the CPU runs in games. Max speed: smoother, warmer, less battery. Stock clocks, never overclocked."


def policies(root: Path | None = None) -> list:
    root = CPUFREQ if root is None else root
    return sorted(p for p in root.glob("policy*") if (p / "scaling_governor").exists())


def pick(value: str, available: set) -> str | None:
    """The governor to use for a choice, given the kernel's list; None = none of them is there."""
    for name in FALLBACKS.get(value, (value,)):
        if name in available:
            return name
    return None


def apply(value: str, root: Path | None = None) -> bool:
    """Sets every policy's governor for a choice. False (logged) when it can't."""
    ok = True
    for pol in policies(root):
        try:
            available = set((pol / "scaling_available_governors").read_text().split())
            name = pick(value, available)
            if name is None:
                log.warning("CPU speed: no governor for %r in %s (%s)", value, pol.name, " ".join(sorted(available)))
                ok = False
                continue
            if (pol / "scaling_governor").read_text().strip() != name:
                (pol / "scaling_governor").write_text(name)
        except OSError as exc:
            log.warning("CPU speed: setting %s failed: %s", pol.name, exc)
            ok = False
    return ok


def get(conf) -> str:
    value = conf.get(KEY)
    """The row's choice: Knulli's own schedutil (in the SP's knulli.conf) or any value set elsewhere shows as Balanced."""
    return value if value in ("performance", "conservative") else ""


def set_choice(device, value: str) -> None:
    device.conf.set(KEY, value)
    if device.live:
        apply(value)


def at_start(device) -> None:
    """A saved Max speed / Battery saver, applied again at CartShelf's start (device only)."""
    value = device.conf.get(KEY)
    if device.live and value in FALLBACKS and value:
        apply(value)
