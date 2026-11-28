"""Games no source had art for, remembered on this PC for a while, so a re-run doesn't ask again (2026-11-25).

A game is asked again when its file changes, the user adds a source (a key or a login), "Replace pictures I already
have" is ticked, or DAYS have passed. Only "every source answered: nothing" is remembered: never an error, nor a game
whose picture was named but didn't come (Asked).
"""
from __future__ import annotations

import hashlib
import json
import time

from . import store

DAYS = 14


class Asked:
    """The requests of one lookup: `clean` while every one was a plain answer (200 or 404; a picture's own address gave a
    picture). The scraper goes on to its next source after anything else, so its "nothing" alone isn't a miss."""

    def __init__(self, get):
        self.get = get
        self.start()

    def start(self):
        self.count, self.clean = 0, True

    def __call__(self, url):
        from cartshelf import scraper
        self.count += 1
        try:
            status, body = self.get(url)
        except BaseException:
            self.clean = False
            raise
        api = url.startswith((scraper.SS_API + "jeuInfos.php", scraper.TGDB_API))     # (a picture may be under SS_API too)
        if status not in (200, 404) or (status == 200 and not api and not scraper.image_ext(body)):
            self.clean = False
        return status, body

    @property
    def sure(self) -> bool:
        return self.count > 0 and self.clean


class Misses:
    def __init__(self, sources: str, clock=time.time):
        self.file = store.cache_dir() / "art-misses.json"
        self.sources, self.clock = sources, clock
        try:
            raw = json.loads(self.file.read_text(encoding="utf-8"))
            raw = raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            raw = {}
        now = clock()
        self.seen = {k: t for k, t in raw.items() if isinstance(t, (int, float)) and 0 <= now - t < DAYS * 86400}

    def _key(self, game) -> str:
        """Names the game without storing its name; "" when the file can't be read."""
        try:
            st = game.path.stat()
        except OSError:
            return ""
        text = f"{self.sources}|{game.system.id}|{game.path.name}|{st.st_size}|{int(st.st_mtime)}"
        return hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()

    def has(self, game) -> bool:
        key = self._key(game)
        return bool(key) and key in self.seen

    def add(self, game) -> None:
        key = self._key(game)
        if key:
            self.seen[key] = self.clock()

    def save(self) -> None:
        from cartshelf import safe_fs
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(".part")
            tmp.write_text(json.dumps(self.seen), encoding="utf-8")
            safe_fs.replace(tmp, self.file)
        except OSError:
            pass        # only means asking again next time
