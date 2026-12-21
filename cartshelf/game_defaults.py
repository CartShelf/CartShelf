"""Game Settings that are on out of the box (owner, 2026-12-18: "put it on by default for all systems ... so that you don't even
have to go switch anything in the settings").

Rewind: Knulli leaves global.rewind unset, and an unset rewind is off (emulatorlauncher writes rewind_enable=false), so MENU+Left
did nothing until the person found Game Settings > Rewind. CartShelf sets global.rewind=1 ONCE per handheld, only where the key is
absent: a person's own Off ("0") or On stays, and a later "Default" choice is not undone (the one-time mark in <data>/defaults.json).
Knulli's launcher still turns rewind on only for cores that can do it (its no-rewind systems, or in newer versions cores whose
save states aren't serialized), so those stay as they were. The DS gets nds.rewind=0 the same once-only way: its save states are
megabytes, and rewinding them every frame costs more than the H700 has spare. Save / load state and the other MENU shortcuts are
Knulli's and on by default; CartShelf changes none of them.
A gift that updates from an older CartShelf gets this at its first start of the new version (the mark isn't there yet)."""
from __future__ import annotations

import json
import logging

log = logging.getLogger(__name__)

MARK = "defaults.json"
VERSION = 1
# (key, value): set once where absent
DEFAULTS = (("global.rewind", "1"), ("nds.rewind", "0"))


def _done(data_dir) -> int:
    return _mark(data_dir, "game_settings")


def apply(conf, data_dir) -> list:
    """The defaults into knulli.conf (conf: device.BatoceraConf) where absent, once. Returns what was set. Never raises."""
    if _done(data_dir) >= VERSION:
        return []
    changed = []
    try:
        for key, value in DEFAULTS:
            if conf.get(key, "") == "" and conf.set(key, value):
                changed.append(f"{key}={value}")
    except Exception as exc:  # noqa: BLE001 - a setting must never stop a start
        log.warning("game setting defaults not set: %s", exc)
        return changed
    from .config import update_json
    if update_json(data_dir / MARK, {"game_settings": VERSION}):
        log.info("game setting defaults: %s", ", ".join(changed) or "nothing to set (already chosen)")
    return changed


# Text size (owner, 2026-12-20: "make large the new default for the text size ... switch everyone"):
# Look > Text size becomes Large ONCE per handheld, new and updated alike; any size picked afterwards stays.
TEXT_SIZE = 110          # menus.HANDHELD_TEXT_SIZES' Large (owner 2026-12-20, 14:13 UTC: "do large as the new default")
TEXT_VERSION = 1


def _mark(data_dir, key) -> int:
    try:
        return int(json.loads((data_dir / MARK).read_text(encoding="utf-8")).get(key, 0))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0


def text_size_once(cfg) -> bool:
    """cfg.text_size = Large and saved, once (the mark "text_size" in <data>/defaults.json). True = switched now. Never raises."""
    data_dir = getattr(cfg, "data_dir", None)
    if not data_dir or _mark(data_dir, "text_size") >= TEXT_VERSION:
        return False
    from .config import save_setting, update_json
    try:
        old = cfg.text_size
        save_setting(cfg, "text_size", TEXT_SIZE)
    except Exception as exc:  # noqa: BLE001 - a setting must never stop a start
        log.warning("text size default not set: %s", exc)
        return False
    if update_json(data_dir / MARK, {"text_size": TEXT_VERSION}):
        log.info("text size: Large by default (was %s %%)", old)
    return True


def text_at_start(app) -> None:
    """Large text once, on a Knulli handheld (live device); before the first letters are drawn (app.text_percent)."""
    device = getattr(app, "device", None)
    if device is not None and getattr(device, "live", False) and getattr(app, "build", "") == "lite":
        text_size_once(app.cfg)


def at_start(app) -> None:
    """On a Knulli handheld (live device), at every start; does its work once."""
    device, cfg = getattr(app, "device", None), getattr(app, "cfg", None)
    if device is None or not getattr(device, "live", False) or getattr(app, "build", "") != "lite":
        return
    if getattr(cfg, "data_dir", None):
        apply(device.conf, cfg.data_dir)
