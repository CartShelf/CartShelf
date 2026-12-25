"""Finished carts kept on the card (owner, 2026-12-22: everything loaded before the shelf shows). CartShelf starts anew after most games, and drawing one cart round its label takes the RG SP 20 to 50 ms: a library of 400 is
many seconds. Here a cart is kept as it is shown: its two resting sizes (picked, dimmed neighbour) in the screen's own pixel order and the
outline of its edge, zlib-packed in one small file. Reading one back needs no drawing, and unpacking runs without Python's lock.

  * The name is a hash of everything the picture is made from: its fitted label (art.ArtCache.cache_path: the picture's file, time and size, how it is
    cut), the title, the colour and finish, the blank cart's own files, the sizes and the drawing code (CODE). Something else = another file;
    a stale one is never read, and `tidy` removes it.
  * Written once, on the "cart-writer" thread, never while a game runs, never flushed one by one. A half-written or damaged file fails zlib's
    own check: it goes, and the cart is drawn as ever.
  * At most MB of them, and fewer on a card that is nearly full (ROOM_MB, STOP_MB). preload.py says which carts are read when."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import struct
import threading
import time
import zlib

import pygame

from . import art, shell_store, shells, thread_names, tilt3d

log = logging.getLogger(__name__)

VERSION = 1
MAGIC = b"CSC1"
HEAD = struct.Struct("<4sI")            # MAGIC, the header's length; then the header (JSON), then the packed pixels
MASKS = (0xff0000, 0xff00, 0xff, -0x1000000)      # the pixel order kept: a screen's convert_alpha (the last one signed or not, see _usual)
MB = 300
ROOM_MB = 500                           # less than this free on the card: carts of no use now go, whatever their age, until there is so much
STOP_MB = 150                           # less than this: none is written (the card's last room is for saves and settings)
TIDY_DAYS = 7                           # not a cart of the library as it is, and not read or written for so long: gone
PENDING = 3000                          # drawn carts waiting to be written, at most (they are the ones in memory: waiting costs none)
BATCH = 64                              # ... packed and written at a time (~0.1 MB each)
SETTLE_S = 0.5                          # a cart is written only if nothing changed for so long after its name was made
# art.py's functions that draw a cart: other code in one of them = other files (tests/test_cart_store.py checks that none is missing)
CODE = ("render_media", "render_from_template", "_at_rest", "shell_at", "blank_cart", "tinted_cart", "_over", "generated_label", "disc_label",
        "_ring_mask", "_disc_mask", "_disc_lines", "_light_mask", "_mask", "_details", "_ridges", "label_box", "vgrad", "shade", "mix", "wrap",
        "fit_text", "_fits", "_print", "hue_colour", "_thick", "cover", "whole_photo", "plain_picture", "ellipsize")
OUTLINE = ("outline_of", "_corners")      # (tilt3d)
VALUES = ("MEDIA", "HOLES", "RINGS", "WINDOWS", "DISC_EDGE")


def _usual(surf) -> bool:
    m = surf.get_masks()
    return surf.get_bitsize() == 32 and surf.get_pitch() == surf.get_width() * 4 and tuple(m[:3]) == MASKS[:3] and m[3] & 0xffffffff == 0xff000000


_code: list = [None]


def code_sig() -> str:
    """The drawing code and its numbers."""
    if _code[0] is None:
        from .console_store import _add
        h = hashlib.md5(f"{VERSION}|{shell_store._code_sig()}|{pygame.version.ver}".encode())
        for owner, names in ((art, CODE), (tilt3d, OUTLINE)):
            for name in names:
                f = getattr(owner, name, None)
                while hasattr(f, "__wrapped__"):       # (the frame recorder's: SP 6 2026-12-22 drew every cart again after a game with it on)
                    f = f.__wrapped__
                if f is not None:
                    _add(h, f.__code__)
        h.update(repr([getattr(art, v) for v in VALUES] + [tilt3d.OUTLINE_MISS, tilt3d.OUTLINE_MOST]).encode())
        try:
            h.update(str(art._FONT_FILE.stat().st_size).encode())
        except OSError:
            pass
        _code[0] = h.hexdigest()
    return _code[0]


def free_mb(folder) -> float:
    """Room left on the card `folder` is on; one that can't be asked has plenty."""
    import shutil                     # (not at the start: tests/test_lean_start_imports.py)
    try:
        return shutil.disk_usage(folder).free / 2**20
    except OSError:
        return float("inf")


class Store:
    """One per ArtCache. `read` and `name` run on any thread; `keep` on the main one."""

    def __init__(self, cache):
        self.art = cache
        self._folder = (None, None)             # (the label folder, ours beside it)
        self._shapes: dict = {}                 # media -> what its blank cart is made of (for `_gen`)
        self._gen = -1
        self.lock = threading.Condition()
        self._waiting: list = []                # [(generation, game, real, {(q, dim): picture}, outline)]
        self._thread = None
        self.closed = False
        self.written = 0
        self.breathe = lambda: None              # before each cart packed: gives way to the screen (preload.Preloader)

    @property
    def folder(self):
        d = self.art.cache_dir                  # (asked each time: a cold test has another one)
        if d is not self._folder[0]:
            self._folder = (d, None if d is None else d.parent / "carts")
        return self._folder[1]

    # -- names ------------------------------------------------------------------------------------------------

    def _shape(self, media: str) -> str:
        """The blank cart's own files: the picture, the light over it, where its label goes."""
        if self._gen != self.art._gen:
            self._gen, self._shapes = self.art._gen, {}
        got = self._shapes.get(media)
        if got is None:
            h = hashlib.md5()
            for path, spec in art._candidates(media):
                h.update(repr(spec).encode())
                for f in (path, path.with_name(f"{media}.over.png")):
                    try:
                        h.update(f.read_bytes())
                    except OSError:
                        h.update(b"-")
                break
            got = self._shapes[media] = h.hexdigest()
        return got

    def rests(self, game, real: bool) -> list:
        """[(height, dimmed)] this cart rests at."""
        return [(q, dim) for dim in (False, True) if (q := self.art._rest_q(game, dim, real)) is not None]

    def name(self, game, real: bool) -> str | None:
        """This cart's file as it would look now; None: it can't be kept."""
        c = self.art
        rests = self.rests(game, real)
        args = c._job_args(game)
        if not rests or args is None or self.folder is None:
            return None
        if args[4] == art.PRINTED:
            label = "printed"
        else:
            path = c.cache_path(args[0], *args[1:]) or c.cache_path(art.present(args[0]), *args[1:])
            if path is None:
                return None
            label = path.stem
        media = game.system.media
        colour = shells.resolve(c.theme, game) if c.theme is not None else None
        text = "|".join(map(str, (code_sig(), label, args[4] in (art.PHOTO, art.PLAIN), game.title, game.system.short, art.label_hue(c.theme, game), colour,
                                  media, self._shape(media), art.base_h(media), rests, tilt3d.wanted(media))))
        return hashlib.md5(text.encode("utf-8", "replace")).hexdigest() + ".cart"

    # -- reading ----------------------------------------------------------------------------------------------

    def read(self, name: str):
        """({(height, dimmed): picture}, outline), or None: not kept, or damaged (then removed)."""
        path = self.folder / name
        try:
            data = path.read_bytes()
        except OSError:
            return None
        try:
            magic, n = HEAD.unpack_from(data)
            if magic != MAGIC:
                raise ValueError("not a kept cart")
            sizes, outline = json.loads(data[HEAD.size:HEAD.size + n])
            raw = memoryview(zlib.decompress(memoryview(data)[HEAD.size + n:], bufsize=max(1, sum(w * h * 4 for w, h, *_ in sizes))))
            out, at = {}, 0
            for w, h, q, dim in sizes:
                end = at + w * h * 4
                out[(q, bool(dim))] = pygame.image.frombuffer(raw[at:end], (w, h), "BGRA")
                at = end
            if at != len(raw):
                raise ValueError("another length")
            return out, None if outline is None else [tuple(p) for p in outline]
        except (ValueError, TypeError, struct.error, zlib.error, pygame.error) as exc:
            log.warning("kept cart %s unusable, drawn again: %s", name, exc)
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    # -- writing ----------------------------------------------------------------------------------------------

    def keep(self, game, sizes: dict, outline) -> None:
        """A cart just drawn by the label threads (`sizes`: as in ArtCache.scaled), to be written when there is time."""
        got = {(q, dim): surf for (_, q, dim), surf in sizes.items()}
        real = next((r for r in (self.art.real, not self.art.real) if got and set(got) == set(self.rests(game, r))), None)
        if real is None or self.closed or self.folder is None or not all(_usual(s) for s in got.values()):
            return
        with self.lock:
            if len(self._waiting) >= PENDING:
                return
            self._waiting.append((self.art._gen, game, real, got, outline))
            if self._thread is None:
                self._thread = threading.Thread(target=self._write_loop, name="cart-writer", daemon=True)
                self._thread.start()
            self.lock.notify_all()

    def _pack(self, sizes: dict, outline) -> bytes:
        rows = [(s.get_width(), s.get_height(), q, int(dim)) for (q, dim), s in sizes.items()]
        head = json.dumps([rows, outline], separators=(",", ":")).encode()
        return HEAD.pack(MAGIC, len(head)) + head + zlib.compress(b"".join(s.get_buffer().raw for s in sizes.values()), 1)

    def _write_loop(self) -> None:
        thread_names.tag()
        while True:
            with self.lock:
                while not self._waiting or self.art.paused:
                    if self.closed:
                        return
                    self.lock.wait(1.0 if self._waiting else None)
                batch = self._waiting[:BATCH]
            made = []
            for gen, game, real, sizes, outline in batch:
                if gen != self.art._gen or self.closed or self.art.paused:
                    continue
                self.breathe()
                try:
                    name = self.name(game, real)
                    if name is not None:
                        made.append((gen, name, self._pack(sizes, outline)))
                except Exception as exc:  # noqa: BLE001 - only a cache
                    log.warning("cart of %s not kept: %s", game.title, exc)
            # a colour being changed: the theme has it a moment before the drawn carts are dropped, so an old picture could get the new
            # one's name. Nothing may have been dropped for SETTLE_S after the names were made
            with self.lock:
                self.lock.wait_for(lambda: self.closed, SETTLE_S)
            if made and not self.closed and (free := free_mb(self.folder.parent)) < STOP_MB:
                log.info("carts are not kept in this run: only %.0f MB free on the card", free)
                self.closed = True
            for gen, name, data in made:
                if self.closed or self.art.paused or gen != self.art._gen:
                    break
                self._write(name, data)
            with self.lock:
                del self._waiting[:len(batch)]

    def _write(self, name: str, data: bytes) -> None:
        tmp = self.folder / f"{name}.{os.getpid()}.part"
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(data)
            from . import safe_fs
            safe_fs.replace(tmp, self.folder / name)
            self.written += 1
        except OSError as exc:
            log.warning("carts are not kept any more in this run: %s", exc)      # (a full or read-only card)
            self.closed = True
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def stop(self, timeout: float) -> bool:
        """No more writing; the file under way is finished."""
        with self.lock:
            self.closed = True
            self.lock.notify_all()
        t = self._thread
        if t is not None:
            t.join(max(0.0, timeout))
        return t is None or not t.is_alive()

    def reopen(self) -> None:
        with self.lock:
            self.closed, self._thread, self._waiting = False, None, []

    def tidy(self, names: set) -> int:
        """Files that are no cart of the library as it is now (`names`) and older than TIDY_DAYS go, and the oldest of them past MB or on
        a card with less than ROOM_MB free."""
        folder, now, others, total, gone = self.folder, time.time(), [], 0, 0
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    st = e.stat()
                    total += st.st_size
                    if e.name not in names:
                        others.append((st.st_mtime, st.st_size, e.path, e.name.endswith(".part")))
        except (OSError, TypeError):
            return 0
        short = (ROOM_MB - free_mb(folder)) * 2**20 if others else 0        # bytes to give back
        for at, size, path, part in sorted(others):
            if total <= MB * 2**20 and short <= 0 and now - at < (3600 if part else TIDY_DAYS * 86400):
                continue
            try:
                os.unlink(path)
                total -= size
                short -= size
                gone += 1
            except OSError:
                pass
        return gone
