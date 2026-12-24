"""The 3D room's finished wall shadows kept on the card (2026-12-24: coming back from a game, most of the RG35XX SP's loading screen went into drawing about 60 of
them on one core, the same ones every time). Reading one back needs no drawing.

  * The name is a hash of the picture that casts it, its colour, the screen's scale and the drawing code (CODE, VALUES in room.py and
    wall_scene.py): another picture or other code = another file, so a kept shadow is always the one that would be drawn.
  * Written on the "shadow-writer" thread once the loading screen is gone (`write`), never while a game runs. A damaged file fails zlib's own
    check: it goes, and the shadow is drawn as ever.
  * Files not used for TIDY_DAYS go, the oldest ones first past MB.
Handhelds only: preload.early puts one into room.STORE."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import struct
import threading
import time
import zlib
from pathlib import Path

import pygame

from . import scale, thread_names
from .cart_store import _usual

log = logging.getLogger(__name__)

VERSION = 1
MAGIC = b"CSS1"
HEAD = struct.Struct("<4sI")             # MAGIC, the header's length; then the header (JSON), then the packed pixels
MB = 24
TIDY_DAYS = 7
TOUCH_S = 86400.0                        # a file in use gets a new date this often at most
PENDING = 600                            # drawn ones waiting to be written, at most
CODE = {"room": ("_shadow", "_sides", "_reach", "_middle"), "wall_scene": ("blur", "_blur", "_a")}
VALUES = ("DX", "DZ", "SOFT", "DARK", "FOOT", "TURNED")
_code: list = [None]


def code_sig() -> str:
    if _code[0] is None:
        from . import room, wall_scene
        from .console_store import _add
        h = hashlib.md5(f"{VERSION}|{pygame.version.ver}|{pygame.get_sdl_version()}".encode())
        for owner, names in ((room, CODE["room"]), (wall_scene, CODE["wall_scene"])):
            for name in names:
                f = getattr(owner, name)
                while hasattr(f, "__wrapped__"):              # (a recorder's)
                    f = f.__wrapped__
                _add(h, f.__code__)
        h.update(repr([getattr(room, v) for v in VALUES]).encode())
        _code[0] = h.hexdigest()
    return _code[0]


class Store:
    """`get` runs on any thread."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.lock = threading.Lock()
        self.used: set = set()
        self.waiting: dict = {}                               # name -> the shadow, not written yet
        self.closed = False
        self.read = self.drawn = 0

    def name(self, surf, tint) -> str | None:
        if not _usual(surf):
            return None
        h = hashlib.md5(f"{code_sig()}|{surf.get_size()}|{tint}|{scale.S}".encode())
        h.update(surf.get_view("0"))
        return h.hexdigest() + ".shadow"

    def get(self, surf, tint, make):
        """The kept copy of `make()`, else `make()`, to be written later."""
        try:
            name = self.name(surf, tint)
            got = self._load(name) if name is not None else None
        except Exception as exc:  # noqa: BLE001 - only a cache
            log.warning("kept shadow not looked up: %s", exc)
            name = got = None
        if got is not None:
            with self.lock:
                self.read += 1
                self.used.add(name)
            return got
        got = make()
        with self.lock:
            self.drawn += 1
            if name is not None and not self.closed and len(self.waiting) < PENDING:
                self.waiting[name] = got
        return got

    def _load(self, name: str):
        path = self.folder / name
        try:
            data = path.read_bytes()
        except OSError:
            return None
        try:
            magic, n = HEAD.unpack_from(data)
            if magic != MAGIC:
                raise ValueError("not a kept shadow")
            ww, wh, pad, has_low, places, sizes = json.loads(data[HEAD.size:HEAD.size + n])
            raw = memoryview(zlib.decompress(memoryview(data)[HEAD.size + n:], bufsize=max(1, sum(w * h * 4 for w, h in sizes))))
            pics, at = [], 0
            for w, h in sizes:
                pics.append(pygame.image.frombuffer(raw[at:at + w * h * 4], (w, h), "BGRA"))
                at += w * h * 4
            if at != len(raw) or len(pics) != 1 + bool(has_low) + len(places):
                raise ValueError("another length")
            foot, low = pics.pop(0), pics.pop(0) if has_low else None
            return (ww, wh, low), pad, foot, [(pic, tuple(p)) for pic, p in zip(pics, places)]
        except (ValueError, TypeError, struct.error, zlib.error, pygame.error) as exc:
            log.warning("kept shadow %s unusable, drawn again: %s", name, exc)
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    @staticmethod
    def _pack(got) -> bytes | None:
        (ww, wh, low), pad, foot, pieces = got
        pics = [foot, *([low] if low is not None else []), *(pic for pic, _ in pieces)]
        if not all(_usual(p) for p in pics):
            return None
        head = json.dumps([ww, wh, pad, low is not None, [at for _, at in pieces], [p.get_size() for p in pics]], separators=(",", ":")).encode()
        return HEAD.pack(MAGIC, len(head)) + head + zlib.compress(b"".join(p.get_buffer().raw for p in pics), 1)

    def write(self, breathe=lambda: None) -> None:
        """The new ones to the card, then the old ones away, on a thread of its own."""
        threading.Thread(target=self._write, args=(breathe,), name="shadow-writer", daemon=True).start()

    def _write(self, breathe) -> None:
        thread_names.tag()
        for t in threading.enumerate():
            if t.name == "shadows":                           # (the rest of the shelf's, still being drawn: room.make_ahead)
                t.join(60.0)
        while not self.closed:
            with self.lock:
                if not self.waiting:
                    break
                name = next(iter(self.waiting))
                got = self.waiting.pop(name)
            breathe()
            try:
                data = self._pack(got)
                if data is not None:
                    self._save(name, data)
            except OSError as exc:
                log.warning("shadows are not kept any more in this run: %s", exc)      # (a full or read-only card)
                self.stop()
        if not self.closed:
            self.tidy()

    def _save(self, name: str, data: bytes) -> None:
        from . import safe_fs
        tmp = self.folder / f"{name}.{os.getpid()}.part"
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(data)
            safe_fs.replace(tmp, self.folder / name)
        except OSError:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        with self.lock:
            self.used.add(name)

    def tidy(self) -> int:
        with self.lock:
            used = set(self.used)
        now, others, total, gone = time.time(), [], 0, 0
        try:
            with os.scandir(self.folder) as entries:
                for e in entries:
                    st = e.stat()
                    total += st.st_size
                    if e.name not in used:
                        others.append((st.st_mtime, st.st_size, e.path))
                    elif now - st.st_mtime > TOUCH_S:
                        os.utime(e.path)
        except OSError:
            return 0
        for at, size, path in sorted(others):
            if total <= MB * 2**20 and now - at < TIDY_DAYS * 86400:
                continue
            try:
                os.unlink(path)
                total -= size
                gone += 1
            except OSError:
                pass
        return gone

    def stop(self) -> None:
        with self.lock:
            self.closed = True
            self.waiting.clear()
