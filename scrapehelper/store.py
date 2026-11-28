"""Where the helper keeps its own things on THIS PC (never on the card, never shipped).

  %APPDATA%\\RetroShelfHelper\\settings.json   the user's SteamGridDB key, search-name fixes  [RENAME-STEP2]
  %LOCALAPPDATA%\\RetroShelfHelper\\cache\\     API answers and downloaded covers (re-runs  [RENAME-STEP2]
                                               don't ask the servers again)

CARTSHELF_HELPER_HOME moves both (tests use it). The SteamGridDB key is the user's own
(SteamGridDB's terms: personal, non-commercial use); it is never written to the card or logged.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

SGDB_KEY_PAGE = "https://www.steamgriddb.com/profile/preferences/api"
SKRAPER_PAGE = "https://www.skraper.net/"


_MOVED: list = []


def home() -> Path:
    env = os.environ.get("CARTSHELF_HELPER_HOME")
    if env:
        return Path(env)
    from cartshelf.pc import data_move
    base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    if not _MOVED:
        _MOVED.append(data_move.move_once(base / "RetroShelfHelper", base / "CartShelfHelper"))   # (the rename, once)  # RENAME-STEP2
    new = base / "CartShelfHelper"
    return new if new.exists() or not (base / "RetroShelfHelper").is_dir() else base / "RetroShelfHelper"  # RENAME-STEP2: not moved (yet)


def cache_dir() -> Path:
    env = os.environ.get("CARTSHELF_HELPER_HOME")
    if env:
        return Path(env) / "cache"
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "CartShelfHelper" / "cache"       # (a cache: made again, not moved)


class Settings:
    """Small JSON file. Unknown keys are kept, so newer versions don't lose older settings."""

    # owner, 2026-11-22: every art option ON by default (cart pictures incl. the SteamGridDB box art for
    # Switch / GC / Wii / Epic, animated covers, video previews, fitting); key-based sources simply stay
    # idle until the user enters a key. "Delete art not in use" is an action, never a default.
    DEFAULTS = {"sgdb_key": "", "queries": {}, "card": "", "look": "shelf",
                # the guide (2026-11-22)
                "place": "card", "art": True, "videos": True, "tidy": True, "replace": False, "covers": True, "shapes": True,
                "quality": "small", "length": 10,   # owner, 2026-11-22: 10 s loops by default
                "sound": False, "keep_originals": False,
                "groups": ["retro", "pcemu", "ports", "store"],
                # older one-page window
                "ports": True, "retro": False, "fit": True}

    def __init__(self, path: Path | None = None):
        self.path = path or home() / "settings.json"
        self.data = dict(self.DEFAULTS)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data.update(raw)
        except (OSError, ValueError):
            pass
        if not isinstance(self.data.get("queries"), dict):
            self.data["queries"] = {}

    def __getitem__(self, k):
        return self.data.get(k, self.DEFAULTS.get(k))

    def __setitem__(self, k, v):
        self.data[k] = v

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
        from cartshelf import safe_fs
        safe_fs.replace(tmp, self.path)   # retried: Windows may hold the file a moment
