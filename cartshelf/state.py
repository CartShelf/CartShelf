"""Favorites, recents, play stats, shelf positions and the button map, kept in state.json."""
from __future__ import annotations

import json
import logging
import os
from .record import asdict, field, record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)
MAX_RECENTS = 30
MIN_PLAY_S = 5           # a game that ends sooner (it didn't start, a crash) adds no time
MAX_PLAY_S = 24 * 3600   # one session counts at most a day (a handheld left on in a game)


def played_text(secs: int) -> str:
    """ "6 h 40 min played", "25 min played", "2 h played"; "" under a minute (shown under a game's title)."""
    minutes = int(secs) // 60
    if minutes < 1:
        return ""
    if minutes < 60:
        return f"{minutes} min played"
    h, m = divmod(minutes, 60)
    return f"{h} h {m} min played" if m else f"{h} h played"


@record
class State:
    favorites: list = field(default_factory=list)
    recents: list = field(default_factory=list)
    positions: dict = field(default_factory=dict)
    last_shelf: str | None = None
    joy_map: dict = field(default_factory=dict)
    asked_triggers: bool = False   # asked once for L2 / R2 (added 2026-11-21) on an older button map
    xy_right: bool = False         # this map's X and Y are settled (App._mend_buttons): looked at once, or made here. Never changed again
    # play stats (owner, 2026-11-22): game key -> {"n": times started, "secs": seconds played, "last": unix time}
    plays: dict = field(default_factory=dict)
    # games the user hid (owner, 2026-11-22, item 4): off every shelf, search and Random; never gamelist.xml
    hidden: list = field(default_factory=list)
    # games a scan found that the library had never seen (newgames.py, item 9): newest first, until played
    new_games: list = field(default_factory=list)
    # the user's own notes (filters.py, items 5a + 10): key -> "playing" / "plan" / "beaten" / "dropped", key -> 1-5
    status: dict = field(default_factory=dict)
    stars: dict = field(default_factory=dict)
    # RetroAchievements: the award last seen per game (seal_stamp.py): {"user": ..., "games": {key: award}}
    awards: dict = field(default_factory=dict)
    # this game's file name under its title, over its shelf's (file_names.py, owner 2026-11-25): key -> true / false
    file_names: dict = field(default_factory=dict)
    # your own names for games (game_names.py, owner 2026-11-25): key -> the name; the file is never renamed
    names: dict = field(default_factory=dict)
    path: Path | None = field(default=None, repr=False)

    @classmethod
    def load(cls, path: Path) -> "State":
        state = cls(path=path)
        try:
            raw = safe_fs.read_json(path, keeps=True)
        except FileNotFoundError:
            return state
        except (OSError, ValueError) as exc:
            log.error("state.json unreadable, starting fresh: %s", exc)
            return state
        for key in ("favorites", "recents", "positions", "last_shelf", "joy_map", "asked_triggers", "xy_right", "plays", "hidden", "new_games", "status", "stars", "awards", "file_names", "names"):
            if key in raw:
                setattr(state, key, raw[key])
        return state

    def save(self) -> None:
        if self.path is None:
            return
        data = asdict(self)
        data.pop("path")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            safe_fs.replace(tmp, self.path)   # retried: Windows may hold it open
            safe_fs.save_worked(self.path)
        except OSError as exc:
            log.error("could not save state: %s", exc)
            safe_fs.save_failed(self.path)

    def is_favorite(self, key: str) -> bool:
        return key in self.favorites

    def toggle_favorite(self, key: str) -> bool:
        if key in self.favorites:
            self.favorites.remove(key)
            return False
        self.favorites.append(key)
        return True

    def started(self, key: str, when: float | None = None) -> None:
        """A game was started: one more play, and when (and it isn't new any more)."""
        import time
        if key in self.new_games:
            self.new_games.remove(key)
        entry = self.plays.setdefault(key, {})
        entry["n"] = int(entry.get("n", 0)) + 1
        entry["last"] = int(when if when is not None else time.time())

    def played(self, key: str, seconds: float) -> None:
        """Time in a game, once CartShelf has the screen back (not for Steam / Epic: they run apart)."""
        if seconds < MIN_PLAY_S:
            return
        entry = self.plays.setdefault(key, {})
        entry["secs"] = int(entry.get("secs", 0)) + int(min(seconds, MAX_PLAY_S))

    def play_secs(self, key: str) -> int:
        return int((self.plays.get(key) or {}).get("secs", 0))

    def set_status(self, key: str, value: str) -> None:
        if value:
            self.status[key] = value
        else:
            self.status.pop(key, None)

    def set_stars(self, key: str, n: int) -> None:
        if n:
            self.stars[key] = max(1, min(5, int(n)))
        else:
            self.stars.pop(key, None)

    def is_hidden(self, key: str) -> bool:
        return key in self.hidden

    def set_hidden(self, key: str, on: bool) -> None:
        if on and key not in self.hidden:
            self.hidden.append(key)
        elif not on and key in self.hidden:
            self.hidden.remove(key)

    def add_recent(self, key: str) -> None:
        if key in self.recents:
            self.recents.remove(key)
        self.recents.insert(0, key)
        del self.recents[MAX_RECENTS:]
