"""CartShelf's built-in look for a NEW install (owner, 2026-11-22: "my SP theme as CartShelf's default,
for all builds, public included").

`apply(cfg)` runs once, at start-up of the real app (not headless runs: tests, previews, the self-test,
diagnostics keep the plain defaults), only when the data folder has none of CartShelf's settings files
(config.json, state.json, theme.json, desk.json). It writes the owner's look there, so an existing install
never changes (its files, or its lack of a theme, are left exactly as they are) and the Theme / Config
defaults and the presets (Classic, Midnight, ...) stay what they were.

From the owner's RG SP (2026-11-21, manager's notes sp-theme/):
  theme   the "Desk" preset's values (it IS the owner's theme: desk scene, walnut, cartridge-bay bar per
          console, warm amber highlight; wall / shelf at the classic values). The Ports carts were blue here until
          2026-12-02 (owner: "why is the default ports color blue? make it black pls"): now as drawn, the Deck's
          black; theme.Theme.load takes that blue off an install that still has it (PORTS_BLUE).
          NOT the owner's per-game cart colours (tied to their own games).
  desk    the two stickers on the owner's desk (code-drawn stickers, desk_look.py).
  config  start on the Systems page, large carts on the games shelf.
          NOT: console_art "own" (the default stays CartShelf's drawn consoles), per-system sort orders
          (made for the owner's library), the 12-hour clock (a locale choice: the 24-hour default stays),
          the old badge icon settings (removed with the AI art).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)

SETTINGS_FILES = ("config.json", "state.json", "theme.json", "desk.json", "folders.json")

THEME = {"preset": "desk", "scene": "desk", "desk_wood": "walnut", "bar_mode": "carts", "bar_style": "system",
         "accent_mode": "custom", "accent_hue": 38, "accent_sat": 70, "accent_val": 85}
STICKERS = [{"sticker": "alien", "x": 432, "y": 144, "angle": 0, "peel": False},
            {"sticker": "star5", "x": 88, "y": 120, "angle": 0, "peel": False}]
CONFIG = {"start_on": "home", "games_zoom": "large"}


MOVED = ".moved-from-retroshelf"   # pc/data_move.MARKER: a folder moved from the name before is never new, whatever is (not) in it  # OLD-NAME


def is_new(data_dir) -> bool:
    """Nothing of CartShelf's has been here: none of its settings files, and not a folder the rename's move made (owner's data,
    2026-11-28: a moved folder whose settings an uninstall had removed got the built-in look written over the rest)."""
    data = Path(data_dir)
    if (data / MOVED).exists():
        return False
    return not any((data / name).exists() for name in SETTINGS_FILES)


def _write(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    safe_fs.replace(tmp, path)


def apply(cfg) -> bool:
    """Write the built-in look into a new install's data folder; True if it did. Never raises."""
    data = Path(cfg.data_dir)
    try:
        if not is_new(data):
            return False
        data.mkdir(parents=True, exist_ok=True)
        from .theme import Theme
        theme = Theme(path=data / "theme.json")
        for key, value in THEME.items():
            setattr(theme, key, json.loads(json.dumps(value)))   # a copy: never share the dicts
        theme.save()
        _write(data / "desk.json", {"version": 1, "stickers": STICKERS})
        from .config import save_setting
        for key, value in CONFIG.items():
            save_setting(cfg, key, value)                      # config.json, and this run's cfg
        log.info("new install: CartShelf's built-in look written to %s", data)
        return True
    except Exception as exc:  # noqa: BLE001 - a new install still starts with the plain defaults
        log.warning("built-in look not written: %s", exc)
        return False
