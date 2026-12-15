"""CartShelf's built-in look for a NEW install (owner, 2026-11-22: "my SP theme as CartShelf's default,
for all builds, public included").

`apply(cfg)` runs once, at start-up of the real app (not headless runs: tests, previews, the self-test,
diagnostics keep the plain defaults), only when the data folder has none of CartShelf's settings files
(config.json, state.json, theme.json, desk.json). It writes the owner's look there, so an existing install
never changes (its files, or its lack of a theme, are left exactly as they are) and the Theme / Config
defaults and the presets (Classic, Midnight, ...) stay what they were.

Since 2026-12-15 (owner: "I want my blue wall with the shelf. Please make this the default theme for all fresh installs"; it was the
Desk look of 2026-11-21 before), from the owner's RG SP as it was that day:
  theme   their whole look: the soft blue house wall with the still shelf across it ("off" = Stationary edgeless, wall_scene.MOTIONS:
          the one that is quick on a handheld), cartridge-bay bar per console, warm amber highlight, their console colours.
          NOT: the per-game carts, labels and shapes (tied to their own games, and scraped pictures), the shuffle, the Ports carts'
          colour (as drawn, the Deck's black: owner 2026-12-02, "make it black pls"; theme.Theme.load takes the old blue off an
          install that still has it, PORTS_BLUE), desk_shelf (a real shelf on the desk, which is too slow on a handheld).
  desk    two stickers: Gumbo, the owner's cat (PICTURES: a picture of ours, copied into <data>/stickers so it is an own sticker like
          any other, own_stickers.py), where the owner has it, and the rocket (code-drawn, desk_look.py).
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

THEME = {"preset": "custom", "scene": "wall", "wall_paint": "blue", "wall_shelf": "off", "desk_style": "metal", "desk_wood": "walnut",
         "bar_mode": "carts", "bar_style": "system",
         "accent_mode": "custom", "accent_hue": 38, "accent_sat": 70, "accent_val": 85,
         "console_systems": {"nes": {"colour": "#e8e2d4", "finish": "solid"},
                             "ports": {"colour": "#484a4e", "finish": "glossy", "page": False},
                             "psx": {"colour": "#26345e", "finish": "solid"},
                             "dreamcast": {"colour": "#28282c", "finish": "glossy"},
                             "c64": {"colour": "#c9a445", "finish": "solid"},
                             "n64": {"colour": "#2f9e5c", "finish": "clear"},
                             "gb": {"colour": "#eec62a", "finish": "solid"},
                             "megadrive": {"colour": "#222224", "finish": "solid"}}}
PICTURES = ("gumbo.png",)     # assets/stickers/<name>, copied to <data>/stickers/<name>
STICKERS = [{"sticker": "own:gumbo.png", "x": 104, "y": 120, "angle": 345, "peel": False},
            {"sticker": "rocket", "x": 600, "y": 120, "angle": 0, "peel": False}]
CONFIG = {"start_on": "home", "games_zoom": "large"}


MOVED = ".moved-from-retroshelf"   # pc/data_move.MARKER: a folder moved from the name before is never new, whatever is (not) in it  # OLD-NAME


def is_new(data_dir) -> bool:
    """Nothing of CartShelf's has been here: none of its settings files, and not a folder the rename's move made (owner's data,
    2026-11-28: a moved folder whose settings an uninstall had removed got the built-in look written over the rest).
    Asked once a start, before anything is written; never worked out from what a file holds: a config.json with only the welcome page's
    choices is an install that is there already, and keeps its look (owner, 2026-12-15). A folder it can't look into is not new."""
    data = Path(data_dir)
    try:
        return not any((data / name).exists() for name in (MOVED, *SETTINGS_FILES))
    except OSError as exc:
        log.warning("%s can't be looked into, its look stays as it is: %s", data, exc)
        return False


def _write(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    safe_fs.replace(tmp, path)


def _pictures(data: Path) -> None:
    """The built-in look's own sticker pictures into <data>/stickers. One already there stays; one that can't be copied is only not
    shown (own_stickers.picture), the rest of the look is written all the same."""
    from .config import PROJECT_ROOT
    from .own_stickers import FOLDER
    for name in PICTURES:
        try:
            to = data / FOLDER / name
            if not to.exists():
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes((PROJECT_ROOT / "assets" / "stickers" / name).read_bytes())
        except OSError as exc:
            log.warning("built-in sticker %s not copied: %s", name, exc)


def apply(cfg, new: bool = False) -> bool:
    """Write the built-in look into a new install's data folder; True if it did. Never raises. `new`: the caller asked is_new before
    anything was saved (App: the handheld's welcome page writes config.json first, welcome.first_start)."""
    data = Path(cfg.data_dir)
    try:
        if not (new or is_new(data)):
            return False
        data.mkdir(parents=True, exist_ok=True)
        from .theme import Theme
        theme = Theme(path=data / "theme.json")
        for key, value in THEME.items():
            setattr(theme, key, json.loads(json.dumps(value)))   # a copy: never share the dicts
        theme.save()
        _pictures(data)
        _write(data / "desk.json", {"version": 1, "stickers": STICKERS})
        from .config import save_setting
        for key, value in CONFIG.items():
            save_setting(cfg, key, value)                      # config.json, and this run's cfg
        log.info("new install: CartShelf's built-in look written to %s", data)
        return True
    except Exception as exc:  # noqa: BLE001 - a new install still starts with the plain defaults
        log.warning("built-in look not written: %s", exc)
        return False
