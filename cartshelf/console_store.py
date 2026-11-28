"""The Systems page's recoloured consoles, kept on disk (SP bench, 2026-11-24).

Recolouring a drawn console takes the RG SP 50 to 210 ms each (Clear, with its board, the longest): five of them made every start and every return
from a game 0.75 s longer. Their finished pictures are kept beside the carts' labels (the same raw files, read in a few ms), and
looked up by everything they depend on: the drawn picture itself (its pixels), its colour, its finish, CartShelf's and pygame's version and the drawing code. Written by
warm_up only (start, return from a game, a new size): never while colours are tried out. Only a cache: without it, or with a bad file, the picture is made
as ever."""
from __future__ import annotations

import hashlib
import importlib.util
import logging
import os
import struct
import time
from pathlib import Path

import pygame

from . import __version__, safe_fs

log = logging.getLogger(__name__)
DAYS = 30                               # not used for so long: gone (a phone's two screens, a Games size: each has its own)
MB = 40                                 # at most this much of them (the handheld's: 0.1 to 0.4 MB each; a PC's 4 MB)


def _code() -> str:
    """The drawing code's own bytes: the .py's, the .pyc's (the APK has only those), else (the .exe) the code out of the archive. Two builds with one
    version number and other drawing code never share a picture. (A file's bytes are read in a moment; taking the code apart took 10 ms on a laptop.)"""
    h = hashlib.md5()
    for name in ("console_colours", "console_shapes", "shell_finish", "scene"):
        full = f"{__package__}.{name}"
        try:
            spec = importlib.util.find_spec(full)
            try:
                data = Path(spec.origin).read_bytes()
                h.update(data[16:] if spec.origin.endswith(".pyc") else data)      # (after its header: the source's time)
            except (OSError, TypeError, ValueError, AttributeError):
                _add(h, spec.loader.get_code(full))
        except Exception as exc:  # noqa: BLE001 - the version alone then
            log.warning("no code of %s: %s", full, exc)
    return h.hexdigest()


def _add(h, code) -> None:
    h.update(code.co_code)
    h.update(repr(code.co_names).encode("utf-8"))
    for c in code.co_consts:
        if hasattr(c, "co_code"):
            _add(h, c)
        else:
            h.update((repr(sorted(map(repr, c))) if isinstance(c, frozenset) else repr(c)).encode("utf-8"))


class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.code = f"{__version__}|{pygame.version.ver}|{pygame.get_sdl_version()}|{_code()}"
        self.made: dict = {}            # (shelf id, size) -> (file, picture): not written yet
        self.used: dict = {}            # (shelf id, size) -> its file's name

    def get(self, sid: str, pic: pygame.Surface, rgb, finish: str, make) -> pygame.Surface:
        """The kept copy of `make()`."""
        raw = hashlib.md5(pygame.image.tobytes(pic, "RGBA")).hexdigest()
        key = hashlib.md5(f"{sid}|{raw}|{pic.get_size()}|{tuple(rgb)}|{finish}|{self.code}".encode("utf-8")).hexdigest()
        path = self.folder / f"{key}.rsc"
        self.used[(sid, pic.get_size())] = path.name          # (a phone's two screens: one each)
        self.made.pop((sid, pic.get_size()), None)
        if safe_fs.is_file(path):
            from .art import ArtCache
            try:
                got = ArtCache._read_raw(path)
                self._touch(path)
                return got
            except (pygame.error, OSError, ValueError, struct.error):
                log.warning("kept console %s unreadable: made anew", path.name)
        got = make()
        self.made[(sid, pic.get_size())] = (path, got)
        return got

    @staticmethod
    def _touch(path: Path) -> None:
        try:
            if path.stat().st_mtime < time.time() - 86400:          # once a day is enough
                os.utime(path)
        except OSError:
            pass

    def write(self, shown) -> None:
        """Keep what was made, for the systems `shown` (ids). First those this run used, then
        the new ones as far as there is room (MB), then the others, the latest used first; not used for DAYS: gone."""
        from .art import ArtCache
        made, self.made = self.made, {}
        used = set(self.used.values())
        try:
            old, room = [], MB * 1024 * 1024
            for f in safe_fs.listdir(self.folder) if safe_fs.is_dir(self.folder) else ():
                if f.suffix == ".part":                    # half-written
                    f.unlink(missing_ok=True)
                elif f.suffix == ".rsc":
                    st = f.stat()
                    old.append((f.name in used, st.st_mtime, st.st_size, f))
            again = {path for path, _ in made.values()}
            old = [o for o in old if o[3] not in again]                 # (a bad one, about to be written again)
            room -= sum(size for mine, _, size, _ in old if mine)
            new = []
            for (sid, _), (path, surf) in made.items():
                size = 8 + surf.get_width() * surf.get_height() * 4
                if sid in shown and size > room:
                    log.info("console %s not kept: more than %s MB of them", sid, MB)
                elif sid in shown:
                    new.append((path, surf))
                    room -= size
            for _, at, size, f in sorted((o for o in old if not o[0]), reverse=True):
                if size > room or at < time.time() - DAYS * 86400:
                    f.unlink(missing_ok=True)
                else:
                    room -= size
            for path, surf in new:
                self.folder.mkdir(parents=True, exist_ok=True)
                ArtCache._write_raw(surf, path)
        except (pygame.error, OSError) as exc:
            log.warning("consoles not kept: %s", exc)
