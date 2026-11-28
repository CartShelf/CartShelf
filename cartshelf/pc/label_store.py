"""PC: how big CartShelf's own label cache (<data>/cache/labels) may grow, and what may leave it (owner, 2026-11-23: labels are kept at the size they
are shown now; the owner's 1306 pictures are some 680 MB then, and the 238 MB of the old size would have stayed for ever).

Only files NAME.rsc with a 32-digit hex NAME, right in that folder, are ever removed: no folders, links, art, backups or anything else. They are copies:
one that is missing is made again from the game's own picture. Only while the background preparation (art.ArtCache.start_prep) has nothing left to do
and no game runs, so every game's new picture exists first; BATCH a time, a log line each.

  left over   not a picture of the library now, and either from before the pictures got their present size (SIZES remembers since when), or neither
              written nor read for DAYS (an unplugged ROM drive doesn't cost its pictures at once; reading marks a file once a day)
  too much    above CAP: the ones longest unused, down to FULL of it. Above FULL, or with less than FREE on the disk, the preparation stops making
              more (a picture is then made when it is looked at), so nothing is made only to be removed again

The handheld and Android never import this."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import time
from pathlib import Path

log = logging.getLogger("cartshelf")
CAP, FULL, FREE = 1024 ** 3, 0.9, 2 * 1024 ** 3      # 1 GB holds a library of this size with room; a smaller cap would make and drop the same ones
DAYS, BATCH = 14, 5
LOOK, KEYS_FOR, REST = 60.0, 3600.0, 3600.0                        # s: between looks at the folder; how long the list of pictures in use is good; nothing to do
NAME = re.compile(r"[0-9a-f]{32}\.rsc")
SIZES = "labels-size.json"


def _ours(entry) -> bool:
    """A plain file of ours: never a folder, a link or a junction."""
    if not NAME.fullmatch(entry.name) or not entry.is_file(follow_symlinks=False):
        return False
    return not getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


class Keeper:
    """One for an ArtCache (its `keeper`), which tells it what it needs: `keys()` -> the file names of the library's pictures now."""

    def __init__(self, folder, size: int, keys, clock=time.time, free=lambda p: shutil.disk_usage(p).free):
        self.folder, self.size, self.keys, self.clock, self.free = Path(folder), size, keys, clock, free
        self.files: list = []            # (last used, bytes, path), the oldest first
        self.total, self.looked = 0, None
        self.used, self.used_at = frozenset(), None
        self.read_now: set = set()       # marked today (CartShelf may run for weeks)
        self.read_day = clock()
        self.rest = None                 # when nothing was left to do
        self.full_said = self.over = False
        self.since = self._since()

    def _since(self) -> float:
        """When the pictures got their present size (cache/labels-size.json)."""
        path = self.folder.parent / SIZES
        try:
            got = json.loads(path.read_text(encoding="utf-8"))
            if got["size"] == self.size:
                return float(got["since"])
        except (KeyError, OSError, TypeError, ValueError):
            pass
        now = self.clock()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"size": self.size, "since": now}), encoding="utf-8")
        except OSError as exc:                     # not remembered: nothing counts as of the old size
            log.warning("label cache: %s not written: %s", SIZES, exc)
            return 0.0
        return now

    def resized(self, size: int) -> None:
        """Another Games size: its pictures are the ones in use; the other size's go once these are made."""
        self.size, self.used_at, self.rest, self.full_said = size, None, None, False
        self.since = self._since()

    def _look(self, anew: bool = False) -> None:
        now = self.clock()
        if not anew and self.looked is not None and 0 <= now - self.looked < LOOK:
            return
        files = []
        try:
            st = os.lstat(self.folder)
            if not stat.S_ISLNK(st.st_mode) and not getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                with os.scandir(self.folder) as found:
                    for e in found:
                        try:
                            if _ours(e):
                                s = e.stat(follow_symlinks=False)
                                files.append((s.st_mtime, s.st_size, e.path))
                        except OSError:
                            continue
        except OSError:
            pass
        self.files, self.looked = sorted(files), now
        self.total = sum(f[1] for f in files)

    # -- art.ArtCache asks
    def read(self, path) -> None:
        """A kept picture was used: marked, once a day."""
        name, now = str(path), self.clock()
        if not 0 <= now - self.read_day < 86400:
            self.read_now.clear()
            self.read_day = now
        if name in self.read_now:
            return
        self.read_now.add(name)
        try:
            if now - os.stat(name).st_mtime > 86400:
                os.utime(name, (now, now))
        except OSError:
            pass

    def room(self) -> bool:
        """May the preparation make another one?"""
        self._look()
        try:
            ok = self.total < CAP * FULL and self.free(self.folder if self.folder.exists() else self.folder.parent) > FREE
        except OSError:
            ok = True
        if not ok and not self.full_said:
            self.full_said = True
            log.info("label cache: %d MB, no more are made ahead", self.total >> 20)
        return ok

    def wrote(self, size: int) -> None:
        self.total += size

    def tidy(self) -> int:
        """Nothing left to prepare: a few files may go. How many went."""
        now = self.clock()
        if self.rest is not None and 0 <= now - self.rest < REST:
            return 0
        self.rest, size = None, self.size
        gone = self._round(now)
        if self.size != size:                      # another Games size meanwhile (the main thread): looked at anew
            self.used_at = None
        elif not gone:
            self.rest = now
        return gone

    def _round(self, now: float) -> int:
        self._look()
        if not self.files:
            return 0
        if self.used_at is None or not 0 <= now - self.used_at < KEYS_FOR:
            size = self.size
            self.used, self.used_at = frozenset(self.keys()), now
            if self.size != size:
                return 0
        if not self.used:                                  # no library (yet, or its drive is away): nothing is left over for sure
            return 0
        go = []
        for when, size, path in self.files:
            if len(go) >= BATCH:
                break
            if os.path.basename(path) not in self.used and (when < self.since or now - when > DAYS * 86400):
                go.append((when, size, path, "left over"))
        left = self.total
        if not go:
            self.over = left > CAP or self.over and left > CAP * FULL
            if self.over:
                go = [(*f, "too much") for f in self.files[:BATCH]]
        gone = bytes_ = 0
        for f in go:
            self.files.remove(f[:3])
            try:
                st = os.lstat(f[2])
                if st.st_mtime != f[0]:                # used meanwhile
                    continue
                os.unlink(f[2])
            except OSError:                            # held open: another time
                continue
            gone, bytes_ = gone + 1, bytes_ + f[1]
        self.total -= bytes_
        if gone:
            log.info("label cache: %d files removed (%s), %d KB; %d MB left", gone, go[0][3], bytes_ >> 10, self.total >> 20)
        return gone
