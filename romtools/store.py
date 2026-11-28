"""Where ROM Tools keeps its own things on THIS PC (never in a library, never on a card).

  %APPDATA%\\RetroShelfROMTools\\settings.json   last folders, DAT folder, window look  [RENAME-STEP2]
  %LOCALAPPDATA%\\RetroShelfROMTools\\cache\\     scan.json (what each file is, by path + size +  [RENAME-STEP2]
                                                 date, so a rescan reads only new or changed files),
                                                 hashes.json, reports
ROMTOOLS_HOME moves both (tests use it).
"""
from __future__ import annotations

import json
import os
from pathlib import Path


_MOVED: list = []


def home() -> Path:
    env = os.environ.get("ROMTOOLS_HOME")
    if env:
        return Path(env)
    from cartshelf.pc import data_move
    base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    if not _MOVED:
        _MOVED.append(data_move.move_once(base / "RetroShelfROMTools", base / "CartShelfROMTools"))   # (the rename, once)  # RENAME-STEP2
    new = base / "CartShelfROMTools"
    return new if new.exists() or not (base / "RetroShelfROMTools").is_dir() else base / "RetroShelfROMTools"  # RENAME-STEP2: not moved (yet)


def cache_dir() -> Path:
    env = os.environ.get("ROMTOOLS_HOME")
    if env:
        return Path(env) / "cache"
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "CartShelfROMTools" / "cache"     # (a cache: made again, not moved)


def reports_dir() -> Path:
    return cache_dir().parent / "reports"


def load_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    from cartshelf import safe_fs
    safe_fs.replace(tmp, path)   # retried: Windows may hold the file a moment


class Settings:
    DEFAULTS = {"source": "", "library": "", "dats": "", "look": "shelf", "targets": [],
                "unzip": [], "m3u": True}

    def __init__(self, path: Path | None = None):
        self.path = path or home() / "settings.json"
        self.data = dict(self.DEFAULTS)
        self.data.update(load_json(self.path, {}))

    def __getitem__(self, k):
        return self.data.get(k, self.DEFAULTS.get(k))

    def __setitem__(self, k, v):
        self.data[k] = v

    def save(self) -> None:
        save_json(self.path, self.data)
