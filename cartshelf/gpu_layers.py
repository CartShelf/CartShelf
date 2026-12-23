"""The whole moving picture put together by the graphics chip (2026-12-22; on since the N64 shelf on an RG35XX SP
took 16.3 ms a moving frame with it and 21.2 without, 2026-12-23).

Why: an ordinary moving frame on the RG SP (SP 6, Ports shelf) is ~19 ms, and nearly all of it is the processor copying and
blending pictures that hardly change onto the canvas (wall 2.4, bar 1.5 + 1.3, carts and shadows 5.3, words 1.5) and then
handing the finished 720x480 canvas to the graphics chip (2.1). gpu_carts.py gives the chip the turned carts only.

Here the frame's drawing code runs as always, but its canvas is a Layers: it takes the same blits and only writes them down.
GpuCarts.present then has the chip lay the pictures over each other in that order, the turned carts last, as before. Each
picture is handed to the chip once and kept there (Textures), so a moving frame hands over next to nothing. No other thread
is involved and nothing is shown later than before.

Only while something moves (wanted): the frames after it ("settle", redraw.py) are drawn on the canvas as always. So the canvas
is right whenever something reads it (the rest's probe, the menus' backdrop, the picture kept for a game, screenshots), and
menus, pages, pop-ups, the idle spotlight and games never meet this. LAST[0] says that the frame on the screen is not on the
canvas; redraw.plan then never lets it rest.

Small pictures that stay (shadow pieces, words, signs) are moved together onto sheets (Textures._sheet): SDL draws what comes from one
texture in one go, and a call per piece is dear on the SP's driver (the 3D look's shadows: ~45 pieces a frame). A sheet is filled once,
as a new texture, and never changed: writing into one the chip still draws from would make its driver copy it.

Anything a Layers can't take (pygame.draw straight onto the canvas, reading pixels, an unusual blend) is an error: that frame is
drawn on the canvas instead, and so are the next BACK_OFF_S seconds.

A picture's contents must not change after it was drawn (its alpha may: read at each blit). CHECK[0] (tests, remote `layers check`)
compares every picture with what the chip was given and counts the ones that did.

On / off: CARTSHELF_GPU_LAYERS=1/0, config.json "gpu_layers", the remote command `layers`
(`on keep`: also after a game, until the handheld restarts: KEEP)."""
from __future__ import annotations

import ctypes
import logging
import os
import time
import weakref
import zlib
from collections import deque

import pygame

log = logging.getLogger(__name__)

SET = [None]              # remote `layers on|off`: over the environment and the settings, for this run
KEEP = "/tmp/cartshelf_gpu_layers"      # there = on (a test over a game: CartShelf starts again after it)
_kept: list = [None]      # whether it was there, looked up once
LAST = [False]            # the frame on the screen was put together by the chip: the canvas doesn't have it
CHECK: list = [None]      # {"frames", "pictures", "wrong"} while checking
STATS0 = {"frames": 0, "blits": 0, "runs": 0, "uploads": 0, "upload_kb": 0.0, "sheets": 0, "refused": 0}
STATS = dict(STATS0)
BACK_OFF_S = 2.0
KEPT_MB = 16              # pictures kept on the chip (its memory is the SP's own 1 GB); the longest unused go first
SPARE_FRAMES = 3          # a dead picture's texture may be filled again after this many frames (the chip has finished with it)
SPARE_MOST = 24
SHEET_W = 512
SHEET_PX = 24000          # a picture up to this many pixels goes on a sheet...
SHEET_SEEN = 4            # ...once it was drawn in this many frames,
SHEET_FEW = 8             # with at least this many others,
SHEET_WAIT = 20           # and at most one sheet in this many frames
MULT, ADD = pygame.BLEND_RGB_MULT, pygame.BLEND_RGB_ADD

_off_until = [0.0]
_said: set = set()


class Unsupported(Exception):
    pass


def on(cfg) -> bool:
    if SET[0] is not None:
        return SET[0]
    env = os.environ.get("CARTSHELF_GPU_LAYERS")
    if env is not None:
        return env == "1"
    if _kept[0] is None:
        _kept[0] = os.path.isfile(KEEP)
    return _kept[0] or bool(getattr(cfg, "gpu_layers", True))


def keep(yes: bool) -> None:
    """`layers on keep` / off."""
    try:
        if yes:
            with open(KEEP, "w", encoding="ascii"):
                pass
        elif os.path.isfile(KEEP):
            os.unlink(KEEP)
    except OSError as exc:
        log.info("gpu layers: %s not changed: %s", KEEP, exc)
    _kept[0] = None


def wanted(app, canvas, gpu) -> bool:
    """May this frame (a plain shelf or Systems page: Renderer._draw asks only then) be put together by the chip?"""
    if not on(app.cfg) or gpu.mode != "decal" or not app.carts_moving or time.monotonic() < _off_until[0]:
        return False
    if getattr(app, "_gpu", None) is not None or getattr(app, "pointer", None) is not None:       # (PC: other ways to the screen)
        return False
    if app.start_hold.down or app.fold is not None or app.wizard is not None:       # drawn onto the canvas after this
        return False
    if app._tint_own is not None:                                  # the night light on the canvas itself
        return False
    if getattr(app, "video", None) is not None:                    # a trailer's frames: new pictures all the time
        return False
    from . import frame_times
    if getattr(frame_times._rec, "regions", None) is not None:     # (that test reads the canvas)
        return False
    win = app.window
    return win is canvas or (win is not None and win.get_size() == canvas.get_size())


def refused(why) -> None:
    STATS["refused"] += 1
    _off_until[0] = time.monotonic() + BACK_OFF_S
    said = str(why)[:120]
    if said not in _said and len(_said) < 20:
        _said.add(said)
        log.info("gpu layers: this frame on the canvas: %s", said)


class Layers:
    """What a frame is drawn on: the parts of pygame.Surface the shelf's drawing uses. Each blit is kept as
    (picture, x, y, area or None, alpha, flags); picture None = a filled rectangle, `area` its size, `alpha` its colour."""

    def __init__(self, size):
        self._size = size
        self._all = pygame.Rect((0, 0), size)
        self._clip = self._all
        self.ops: list = []
        self.above = None             # how many of them lie under the GPU's carts (None: all)

    def over_carts(self) -> None:
        """What is drawn from here on lies over the GPU's carts too (messages, the volume card, the download's pill)."""
        self.above = len(self.ops)

    def get_size(self):
        return self._size

    def get_width(self):
        return self._size[0]

    def get_height(self):
        return self._size[1]

    def get_rect(self, **kw):
        r = pygame.Rect((0, 0), self._size)
        for k, v in kw.items():
            setattr(r, k, v)
        return r

    def get_flags(self):
        return 0

    def get_clip(self):
        return self._clip.copy()

    def set_clip(self, rect=None):
        self._clip = self._all if rect is None else pygame.Rect(rect).clip(self._all)

    def __getattr__(self, name):
        raise Unsupported(f"the canvas's {name}")

    def blit(self, src, dest, area=None, special_flags=0, alpha=None):
        """`alpha` (ours): this blit's own, for a picture that is otherwise copied to be made fainter (faint)."""
        if special_flags not in (0, MULT, ADD) or src.get_colorkey() is not None:
            raise Unsupported(f"a blend ({special_flags})")
        x, y = int(dest[0]), int(dest[1])                  # (whole pixels, cut as pygame cuts them)
        w, h = src.get_size()
        ax = ay = 0
        if area is not None:
            area = pygame.Rect(area)
            part = area.clip((0, 0, w, h))
            x, y = x + part.x - area.x, y + part.y - area.y
            ax, ay, w, h = part
        if alpha is None:
            alpha = src.get_alpha()
            alpha = 255 if alpha is None else alpha
        cx, cy, cw, ch = self._clip
        if x < cx:
            ax, w, x = ax + cx - x, w - (cx - x), cx
        if y < cy:
            ay, h, y = ay + cy - y, h - (cy - y), cy
        w, h = min(w, cx + cw - x), min(h, cy + ch - y)
        out = pygame.Rect(x, y, max(0, w), max(0, h))
        if w <= 0 or h <= 0 or alpha <= 0:
            return out
        if src.get_parent() is not None:                   # a piece of a kept picture: that picture, once
            px, py = src.get_abs_offset()
            ax, ay, src = ax + px, ay + py, src.get_abs_parent()
        if CHECK[0] is not None:
            CHECK[0].setdefault("now", []).append((src, _crc(src)))
        self.ops.append((src, x, y, (ax, ay, w, h), alpha, special_flags))
        return out

    def blits(self, seq, doreturn=True):
        got = [self.blit(*item) for item in seq]
        return got if doreturn else None

    def fill(self, colour, rect=None, special_flags=0):
        if special_flags:
            raise Unsupported(f"a fill's blend ({special_flags})")
        r = (self._all if rect is None else pygame.Rect(rect)).clip(self._clip)
        if r.w > 0 and r.h > 0:
            self.ops.append((None, r.x, r.y, (0, 0, r.w, r.h), (*pygame.Color(colour)[:3], 255), 0))
        return r

    def shade(self, alpha: int) -> None:
        """Everything so far darkened (a launch's fade to black)."""
        if alpha > 0:
            self.ops.append((None, 0, 0, (0, 0, *self._size), (0, 0, 0, min(255, alpha)), 0))


def faint(c, picture, at, alpha: int) -> None:
    """`picture` (kept elsewhere: not changed) onto c at `alpha`."""
    if isinstance(c, Layers):
        c.blit(picture, at, None, 0, max(0, min(255, alpha)))
        return
    picture = picture.copy()
    picture.set_alpha(alpha)
    c.blit(picture, at)


_pads: dict = {}


def sketch(c, rect, draw, key=None) -> None:
    """For shapes drawn straight onto the canvas: draw(surface, dx, dy) with the canvas's own (0, 0) at (dx, dy) on `surface`. On the
    canvas itself that is the canvas; on Layers a small clear picture of `rect`, kept for as long as `key` (everything it is made from) stays the same."""
    if not isinstance(c, Layers):
        draw(c, 0, 0)
        return
    r = pygame.Rect(rect)
    pad = _pads.get(key) if key is not None else None
    if pad is None:
        pad = pygame.Surface((max(1, r.w), max(1, r.h)), pygame.SRCALPHA)
        draw(pad, -r.x, -r.y)
        if key is not None:
            _pads[key] = pad
            while len(_pads) > 16:
                del _pads[next(iter(_pads))]
    c.blit(pad, r.topleft)


_flat: dict = {}          # name -> (the blits, how often in a row, their one picture or None, its corner)


def flat(c: Layers, name: str, blits: list, blit_all) -> None:
    """Several blits that are the same as last frame's become one picture, laid on in one go (the bar's front: plastic, clock,
    battery, their outlines: 12 blits). blit_all(surface, blits) draws them."""
    if not blits:
        return
    key = tuple(blits)
    got = _flat.get(name)
    if got is None or got[0] != key:
        _flat[name] = (key, None, None)
        blit_all(c, blits)
        return
    if got[1] is None:
        area = pygame.Rect(blits[0][1], blits[0][0].get_size())
        for s, at, _ in blits[1:]:
            area.union_ip(pygame.Rect(at, s.get_size()))
        pic = pygame.Surface(area.size, pygame.SRCALPHA)
        blit_all(pic, [(s, (at[0] - area.x, at[1] - area.y), a) for s, at, a in blits])
        got = _flat[name] = (key, pic, area.topleft)
    c.blit(got[1], got[2])


# -- on the chip ----------------------------------------------------------------------------------------------------------

class _Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("w", ctypes.c_int), ("h", ctypes.c_int)]


def _crc(surf) -> int:
    surf.lock()
    try:
        return zlib.crc32(ctypes.string_at(surf._pixels_address, surf.get_pitch() * surf.get_height()))
    finally:
        surf.unlock()


class _Tex:
    """A texture on the chip: one picture's, or a sheet of `users` small ones."""
    __slots__ = ("tex", "kind", "bytes", "blend", "alpha", "users")

    def __init__(self, tex, kind, size):
        self.tex, self.kind, self.bytes = tex, kind, size
        self.blend = self.alpha = None
        self.users = 0            # 0: a picture's own


class _Kept:
    """A surface's place on the chip."""
    __slots__ = ("on", "x", "y", "ref", "last", "seen", "crc")

    def __init__(self, on, ref, frame, crc):
        self.on, self.x, self.y, self.ref, self.last, self.seen, self.crc = on, 0, 0, ref, frame, 1, crc


class Textures:
    """The pictures the chip has. A surface that dies gives its texture back for the next one of its size; a sheet goes with its last."""

    def __init__(self):
        self.sdl = self.ren = None
        self.clear()

    def clear(self) -> None:
        """The renderer has gone, and every texture with it: only forgotten here."""
        self.have: dict = {}           # id(surface) -> _Kept
        self.small: set = set()        # ids of those that may go on a sheet
        self.sheeted = 0               # the frame of the last sheet
        self.spare: dict = {}          # (size, format) -> [(texture, frame it was given back)]
        self.spares = 0
        self.dead: deque = deque()     # ids of surfaces that ended (from any thread: only noted there)
        self.bytes = 0
        self.frame = 0
        self.formats: dict = {}

    def begin(self, gpu) -> None:
        if gpu.ren != self.ren or gpu.sdl is not self.sdl:
            self.clear()
            self.sdl, self.ren = gpu.sdl, gpu.ren
            sdl = self.sdl
            i, vp, u8 = ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8
            sdl.SDL_SetTextureAlphaMod.restype, sdl.SDL_SetTextureAlphaMod.argtypes = i, [vp, u8]
        self.frame += 1
        while self.dead:
            key, ref = self.dead.popleft()
            got = self.have.get(key)
            if got is not None and got.ref is ref:
                self._release(key)
        if self.bytes > KEPT_MB * 1048576:
            for key in sorted(self.have, key=lambda k: self.have[k].last):
                if self.bytes <= KEPT_MB * 1048576 * 0.8 or self.have[key].last >= self.frame - 1:
                    break
                self._off(self._pop(key).on)
        if len(self.small) >= SHEET_FEW and self.frame - self.sheeted >= SHEET_WAIT:
            self._sheet()

    def _pop(self, key) -> _Kept:
        self.small.discard(key)
        return self.have.pop(key)

    def _off(self, on: _Tex) -> None:
        """One picture less on this texture: it goes with the last."""
        on.users -= 1
        if on.users <= 0:
            self.bytes -= on.bytes
            self.sdl.SDL_DestroyTexture(on.tex)

    def _release(self, key) -> None:
        on = self._pop(key).on
        if on.kind is None or self.spares >= SPARE_MOST:
            self._off(on)
            return
        self.spare.setdefault(on.kind, []).append((on.tex, self.frame))
        self.spares += 1

    def _sheet(self) -> None:
        """The small pictures of the last frame onto one new texture, row by row."""
        put, pics = [], []
        for key in self.small:
            got = self.have[key]
            surf = got.ref()
            if surf is not None and got.seen >= SHEET_SEEN and got.last >= self.frame - 1 and surf.get_alpha() in (None, 255):
                pics.append((surf.get_height(), key, surf))
        if len(pics) < SHEET_FEW:
            return
        pics.sort(key=lambda p: -p[0])
        x = y = row = 0
        for h, key, surf in pics:
            w = surf.get_width()
            if x + w > SHEET_W:
                x, y, row = 0, y + row, 0
            if y + h > SHEET_W:
                continue                                    # (the next sheet's)
            put.append((key, surf, x, y))
            x, row = x + w, max(row, h)
        sheet = pygame.Surface((SHEET_W, y + row), pygame.SRCALPHA)
        for _, surf, x, y in put:
            sheet.blit(surf, (x, y))
        on = self._texture(sheet, None)
        on.users = len(put)
        for key, _, x, y in put:
            got = self.have[key]
            self._off(got.on)
            got.on, got.x, got.y = on, x, y
            self.small.discard(key)
        self.sheeted = self.frame
        STATS["sheets"] += 1

    def _error(self):
        return pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))

    def _format(self, surf) -> tuple:
        key = (surf.get_bitsize(), surf.get_masks())
        got = self.formats.get(key)
        if got is None:
            if key[0] != 32:
                raise Unsupported(f"a picture of {key[0]} bits")
            got = self.formats[key] = self.sdl.SDL_MasksToPixelFormatEnum(key[0], *key[1])
        return got

    def _texture(self, surf, kind) -> _Tex:
        """A texture with `surf` in it; `kind`: (size, format), None = a sheet, never filled again."""
        size, form = kind or (surf.get_size(), self._format(surf))
        tex, free = None, self.spare.get(kind)
        if free and free[0][1] <= self.frame - SPARE_FRAMES:
            tex = free.pop(0)[0]
            self.spares -= 1
        else:
            tex = self.sdl.SDL_CreateTexture(self.ren, form, 0, *size)
            if not tex:
                raise self._error()
            self.sdl.SDL_SetTextureScaleMode(tex, 0)
            self.bytes += size[0] * size[1] * 4
        on = _Tex(tex, kind, size[0] * size[1] * 4)
        surf.lock()
        try:
            if self.sdl.SDL_UpdateTexture(tex, None, ctypes.c_void_p(surf._pixels_address), surf.get_pitch()) != 0:
                raise self._error()
        finally:
            surf.unlock()
        STATS["uploads"] += 1
        STATS["upload_kb"] += on.bytes / 1024
        return on

    def get(self, surf) -> _Kept:
        key = id(surf)
        got = self.have.get(key)
        if got is not None and got.ref() is surf:
            if got.last != self.frame:
                got.last = self.frame
                got.seen += 1
            return got
        if got is not None:                                 # another surface at a dead one's address
            self._release(key)
        kind = (surf.get_size(), self._format(surf))
        on = self._texture(surf, kind)
        on.users = 1
        dead = self.dead
        ref = weakref.ref(surf, lambda r, key=key: dead.append((key, r)))
        got = self.have[key] = _Kept(on, ref, self.frame, _crc(surf) if CHECK[0] is not None else None)
        w, h = kind[0]
        if w * h <= SHEET_PX and w <= SHEET_W // 2:
            self.small.add(key)
        return got


TEX = Textures()


def play(gpu, layers: Layers, above: bool = False) -> None:
    """The frame's blits, by the chip (GpuCarts.present, after the clear; `above`: those that go over the carts, after them).
    Raises pygame.error when it can't."""
    ops = layers.ops
    if layers.above is not None:
        ops = ops[layers.above:] if above else ops[:layers.above]
    elif above:
        return
    if not above:
        TEX.begin(gpu)
    sdl, ren = gpu.sdl, gpu.ren
    copy, set_alpha, set_blend = sdl.SDL_RenderCopy, sdl.SDL_SetTextureAlphaMod, sdl.SDL_SetTextureBlendMode
    src, dst = _Rect(), _Rect()
    psrc, pdst = ctypes.byref(src), ctypes.byref(dst)
    check = CHECK[0]
    if check is not None and not above:
        _check(check)
    last, runs = None, 0
    get = TEX.get
    for surf, x, y, (ax, ay, w, h), alpha, flags in ops:
        dst.x, dst.y, dst.w, dst.h = x, y, w, h
        if surf is None:
            _fill(sdl, ren, pdst, alpha)
            continue
        got = get(surf)
        on = got.on
        src.x, src.y, src.w, src.h = got.x + ax, got.y + ay, w, h
        # (a sheet always blends: solid pictures on it are solid all the same, and one blend keeps its pieces together)
        blend = 4 if flags == MULT else 2 if flags == ADD else 1 if on.kind is None or alpha < 255 or surf.get_flags() & pygame.SRCALPHA else 0
        if on.blend != blend:
            set_blend(on.tex, blend)
            on.blend = blend
        if on.alpha != alpha:
            set_alpha(on.tex, alpha)
            on.alpha = alpha
        if copy(ren, on.tex, psrc, pdst) != 0:
            raise TEX._error()
        if on is not last:
            last = on
            runs += 1
    STATS["frames"] += not above
    STATS["blits"] += len(ops)
    STATS["runs"] += runs


def _fill(sdl, ren, rect, colour) -> None:
    was = ctypes.c_int()
    sdl.SDL_GetRenderDrawBlendMode(ren, ctypes.byref(was))
    sdl.SDL_SetRenderDrawBlendMode(ren, 1 if colour[3] < 255 else 0)
    sdl.SDL_SetRenderDrawColor(ren, *colour)
    done = sdl.SDL_RenderFillRect(ren, rect)
    sdl.SDL_SetRenderDrawBlendMode(ren, was.value)
    sdl.SDL_SetRenderDrawColor(ren, 0, 0, 0, 255)
    if done != 0:
        raise TEX._error()


def _check(check) -> None:
    check["frames"] += 1
    for surf, crc in check.pop("now", ()):
        check["pictures"] += 1
        got = TEX.have.get(id(surf))
        kept = got.crc if got is not None and got.ref() is surf else None
        if _crc(surf) != crc or kept is not None and kept != crc:
            check["wrong"] += 1
            check["which"] = surf.get_size()


def lost() -> None:
    TEX.clear()
    TEX.ren = None


def state(cfg) -> str:
    n = STATS["frames"] or 1
    c = CHECK[0]
    return (f"{'on' if on(cfg) else 'off'} frames={STATS['frames']} blits={STATS['blits'] / n:.1f} runs={STATS['runs'] / n:.1f} uploads={STATS['uploads'] / n:.2f} "
            f"upload_kb={STATS['upload_kb'] / n:.1f} sheets={STATS['sheets']} refused={STATS['refused']} kept={len(TEX.have)} mb={TEX.bytes / 1048576:.1f}"
            + (f" check={c['wrong']} wrong of {c['pictures']} in {c['frames']} frames" if c is not None else ""))
