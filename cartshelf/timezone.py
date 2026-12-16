"""Time zone (Knulli's system.timezone), so the clock CartShelf shows is the local time (2026-12-16, the owner picked it
from the Knulli settings survey).

Knulli keeps the zone in knulli.conf `system.timezone` and applies it at boot (S26system: `batocera-config tz <zone>`
links /etc/localtime). CartShelf writes the same key and runs the same command, so the zone holds after a reboot and
EmulationStation shows it too. glibc only re-reads /etc/localtime when TZ changes, so this process also sets TZ and
calls time.tzset(): the clock changes at once, and games started afterwards get the zone too.

"Find my time zone" runs Knulli's own `timezone detect` (it asks ipapi.co for the zone of the network's address), in a
thread so the menu never waits; nothing is sent unless the user picks it.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

KEY = "system.timezone"
ZONEINFO = Path("/usr/share/zoneinfo")
_NAME = re.compile(r"^(UTC|[A-Z][A-Za-z_]+(/[A-Za-z0-9_+\-]+){1,2})$")

# The row's places, west to east (sorted by their offset now, so DST moves them with the clock). One city per
# common zone; a zone set elsewhere (EmulationStation, knulli.conf) is added to the list as itself.
ZONES = (
    ("Pacific/Honolulu", "Honolulu"), ("America/Anchorage", "Alaska"), ("America/Los_Angeles", "Los Angeles"),
    ("America/Phoenix", "Phoenix"), ("America/Denver", "Denver"), ("America/Chicago", "Chicago"),
    ("America/Mexico_City", "Mexico City"), ("America/New_York", "New York"), ("America/Toronto", "Toronto"),
    ("America/Halifax", "Halifax"), ("America/St_Johns", "Newfoundland"), ("America/Sao_Paulo", "Sao Paulo"),
    ("America/Argentina/Buenos_Aires", "Buenos Aires"), ("Atlantic/Azores", "Azores"), ("UTC", "UTC"),
    ("Europe/London", "London"), ("Europe/Dublin", "Dublin"), ("Europe/Lisbon", "Lisbon"),
    ("Europe/Paris", "Paris"), ("Europe/Berlin", "Berlin"), ("Europe/Madrid", "Madrid"), ("Europe/Rome", "Rome"),
    ("Europe/Amsterdam", "Amsterdam"), ("Europe/Stockholm", "Stockholm"), ("Europe/Warsaw", "Warsaw"),
    ("Africa/Lagos", "Lagos"), ("Africa/Johannesburg", "Johannesburg"), ("Africa/Cairo", "Cairo"),
    ("Europe/Athens", "Athens"), ("Europe/Helsinki", "Helsinki"), ("Europe/Istanbul", "Istanbul"),
    ("Europe/Moscow", "Moscow"), ("Asia/Dubai", "Dubai"), ("Asia/Karachi", "Karachi"), ("Asia/Kolkata", "India"),
    ("Asia/Dhaka", "Dhaka"), ("Asia/Bangkok", "Bangkok"), ("Asia/Jakarta", "Jakarta"), ("Asia/Singapore", "Singapore"),
    ("Asia/Manila", "Manila"), ("Asia/Shanghai", "China"), ("Asia/Hong_Kong", "Hong Kong"), ("Asia/Taipei", "Taipei"),
    ("Asia/Seoul", "Seoul"), ("Asia/Tokyo", "Tokyo"), ("Australia/Perth", "Perth"), ("Australia/Adelaide", "Adelaide"),
    ("Australia/Brisbane", "Brisbane"), ("Australia/Sydney", "Sydney"), ("Pacific/Auckland", "Auckland"),
)
NAMES = dict(ZONES)


def valid(zone: str) -> bool:
    """A zone name Knulli can apply: the shape of one (no paths, no spaces) and, on the device, a zoneinfo file."""
    zone = (zone or "").strip()
    if not _NAME.fullmatch(zone) or ".." in zone:
        return False
    return not ZONEINFO.is_dir() or (ZONEINFO / zone).is_file()


def current(device) -> str:
    """The zone set now: knulli.conf, else /etc/timezone on the device (Knulli's default leaves the key out)."""
    zone = (device.conf.get(KEY) or "").strip()
    if zone:
        return zone
    if getattr(device, "live", False):
        try:
            zone = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        except OSError:
            zone = ""
    return zone or "UTC"


def offset(zone: str, now: float | None = None) -> str:
    """'UTC-5', 'UTC+5:30', 'UTC' for a zone now; '' when this Python can't read it (a PC without tzdata)."""
    minutes = _minutes(zone, now)
    if minutes is None:
        return ""
    if minutes == 0:
        return "UTC"
    sign = "+" if minutes > 0 else "-"
    h, m = divmod(abs(minutes), 60)
    return f"UTC{sign}{h}" + (f":{m:02d}" if m else "")


def _minutes(zone: str, now: float | None = None):
    if zone == "UTC":
        return 0
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        when = datetime.fromtimestamp(time.time() if now is None else now, ZoneInfo(zone))
        return int(when.utcoffset().total_seconds() // 60)
    except Exception:            # no tzdata (Windows without the tzdata package), an unknown zone
        return None


def label(zone: str, now: float | None = None) -> str:
    """'New York (UTC-5)': the city, else the zone's last part with spaces."""
    name = NAMES.get(zone) or zone.rsplit("/", 1)[-1].replace("_", " ")
    off = offset(zone, now)
    return f"{name} ({off})" if off and off != name else name


def options(device, now: float | None = None) -> list:
    """The row's choices: the places west to east; the zone set now is always one of them. (Find it is its own
    row: as a choice, moving past it would look the zone up on the network each time.)"""
    zones = [z for z, _ in ZONES]
    here = current(device)
    if here not in zones:
        zones.append(here)
    order = {z: i for i, z in enumerate(zones)}
    zones.sort(key=lambda z: (_minutes(z, now) if _minutes(z, now) is not None else 0, order[z]))
    return [(z, label(z, now)) for z in zones]


def apply(device, zone: str) -> bool:
    """Set the zone: knulli.conf (kept over reboots), Knulli's tz command (/etc/localtime), this process's clock."""
    zone = (zone or "").strip()
    if not valid(zone):
        log.warning("time zone refused: %r", zone)
        return False
    device.conf.set(KEY, zone)
    if getattr(device, "live", False):
        from .device import helper
        device.run(helper("config"), "tz", zone)
        os.environ["TZ"] = zone          # glibc re-reads the zone only when TZ changes (see the module note)
        if hasattr(time, "tzset"):
            time.tzset()
    log.info("time zone: %s", zone)
    return True


def detect(device, timeout: float = 8) -> str:
    """Knulli's `timezone detect` (needs Wi-Fi), checked; '' when it found nothing usable."""
    from .device import helper
    out = (device.run(helper("timezone"), "detect", timeout=timeout) or "").strip().splitlines()
    zone = out[-1].strip() if out else ""
    return zone if valid(zone) else ""


def show(app, zone: str) -> None:
    """The open page's Time zone row shows the zone just found (SP 4 rc4, 2026-12-16: it kept the old one until the page was
    reopened). Only plain assignments, so it is safe from the lookup's thread."""
    menu = getattr(app, "menu", None)
    for item in getattr(menu, "items", None) or []:
        if getattr(item, "label", "") == "Time zone":
            item.options = options(app.device)
            item.value = zone


def find(app, done=None) -> threading.Thread:
    """Find my time zone: detect in a thread, apply, say what happened. `done(zone)` for tests."""
    device = app.device

    def work():
        zone = detect(device)
        if zone and apply(device, zone):
            show(app, zone)
            app.notify(f"Time zone: {label(zone)}")
        else:
            app.notify("Couldn't find the time zone. Is Wi-Fi on? Pick a place instead.", 3.5)
        if done:
            done(zone)

    app.notify("Finding your time zone...")
    t = threading.Thread(target=work, name="timezone-find", daemon=True)
    t.start()
    return t


HELP = "Sets the clock to your local time: pick the nearest place (left / right)."
FIND_HELP = "Looks your time zone up over Wi-Fi with Knulli's lookup (the website ipapi.co sees your address) and sets it."


def row(app):
    """The Time zone row (handheld only)."""
    from .menus import Item
    return Item("Time zone", "choice", options=options(app.device), get=lambda: current(app.device),
                set=lambda value: apply(app.device, value), help=HELP)


def find_row(app):
    """The Find my time zone row (handheld only): one press, then a message says what it found."""
    from .menus import Item
    return Item("Find my time zone", action=lambda: find(app), help=FIND_HELP)
