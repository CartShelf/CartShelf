"""Turned carts drawn by the graphics chip (2026-12-20 prototype; owner: "let's try it").

Why: the 3D GBA cart (tilt3d.py) turned on the CPU costs ~7-11 ms a moving frame on the RG SP (SP 6 round 3:
29.4 ms against 22.5). pygame draws in software, but it sits on SDL2, and SDL2 can draw through the GPU (OpenGL ES
on the SP's Mali-G31). Here only the turned carts go to the GPU; everything else is still drawn by CartShelf's own
CPU code, exactly as before, and laid on as pictures:

    below  the canvas as drawn up to the first turned cart (wall, shelf, the other carts, all shadows)
    carts  each turned cart: its front as a textured mesh in perspective + its edge (the cart's real thickness) as
           shaded triangles, both one SDL_RenderGeometry call
    above  everything drawn after the first turned cart (stickers, titles, hints, bar front, toasts), on a clear layer

The picture of a cart is uploaded once (a texture per game and size, kept); a frame then costs two layer uploads
and a handful of draw calls, whatever the angle. Nothing here runs unless config `gpu_carts` is on (or
CARTSHELF_GPU_CARTS=1), the screen has an SDL renderer that isn't the software one, and the frame is a plain shelf
(no menu, keyboard, studio...). Anything else, or any error, = today's CPU path for that frame (CPU fallback).

SDL_RenderGeometry (SDL 2.0.18+) is called through ctypes on the very SDL library pygame loaded: classic pygame
2.5 (the SP's) has textures but no geometry call; pygame-ce has one, but one path for both keeps it simple.
"""
from __future__ import annotations

import ctypes
import logging
import math
import os
import re
import struct
import sys
import time
from collections import OrderedDict

import pygame

from . import gpu_layers
from . import one_pixel  # noqa: F401,E402 - the guard round pygame's smoothscale

log = logging.getLogger(__name__)

COLUMNS = 16          # front-face columns (yaw-only perspective is exact per column; 16 hides the affine seam)
COLUMN_PX = 24        # narrower carts get fewer columns: one per ~24 screen px (GBA's own density), at least MIN_COLUMNS (2026-12-21, Ports shelf)
MIN_COLUMNS = 8
BAND = os.environ.get("CARTSHELF_GPU_CARTS_BAND", "1") == "1"   # upload only the rows from the carts down (see band_top)
BAND_REFRESH = 15     # ... and the whole canvas into each texture at least this often (frames), for anything slow up there
SMOOTH = 0.8          # two steps of a cart's side that turn less than this (cosine, ~37 degrees) are one curve: the light runs on
BACK = 0.7            # the side darkens towards the back by this much, so it reads as depth, not as a flat strip
KEEP = 24             # cart textures kept (picked + neighbours of the last few games)
PIXELFORMAT_ABGR8888 = 0x16762004
BLENDMODE_MOD = 4
BAD_MOST = 3          # this many carts may fail and be left to the CPU; one more and the graphics chip itself is taken for broken


class _Vertex(ctypes.Structure):
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float),
                ("r", ctypes.c_uint8), ("g", ctypes.c_uint8), ("b", ctypes.c_uint8), ("a", ctypes.c_uint8),
                ("u", ctypes.c_float), ("v", ctypes.c_float)]


class _RendererInfo(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("flags", ctypes.c_uint32), ("num_texture_formats", ctypes.c_uint32),
                ("texture_formats", ctypes.c_uint32 * 16), ("max_texture_width", ctypes.c_int),
                ("max_texture_height", ctypes.c_int)]


class _Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("w", ctypes.c_int), ("h", ctypes.c_int)]


KNULLI_CONF = "/userdata/system/knulli.conf"
# Older Knulli has no knulli.conf: its settings file is batocera.conf, which Batocera itself has too. So it is known by its
# version line, and only the release this was tested on (Gladiator II, RG35XX SP).
OLDER_CONF = "/userdata/system/batocera.conf"
OLDER_VERSION = "/usr/share/batocera/batocera.version"
OLDER_NAMES = ("gladiator-ii",)
REFUSED: list = [None]      # why the graphics chip can't be used in this run (App._open_display): the CPU draws until CartShelf restarts

FAIL_FILE = "/tmp/cartshelf_gpu_fail"      # a test on the handheld: the next screen fails once, as the word in it says
FAILS = ("screen", "chip", "draw", "cart")     # it is refused | no graphics chip behind it | the first GPU frame can't be drawn | one cart can't


def forced_failure() -> str:
    """The failure asked for in FAIL_FILE, "" = none (always, but for a test). The file goes first, so it happens once."""
    try:
        with open(FAIL_FILE, encoding="utf-8", errors="replace") as f:
            word = f.read(20).strip().lower()
        os.unlink(FAIL_FILE)
    except OSError:
        return ""
    if word not in FAILS:
        return ""
    log.warning("gpu carts: a test asked for a failure: %s", word)
    return word


def _older_knulli() -> bool:
    if not os.path.isfile(OLDER_CONF):
        return False
    try:
        with open(OLDER_VERSION, encoding="utf-8", errors="replace") as f:
            line = f.readline(200)
    except OSError:
        return False
    line = "-".join(line.lower().replace("_", " ").replace("-", " ").split())
    return any(re.search(rf"(^|-){name}(-|$)", line) for name in OLDER_NAMES)


def wanted(cfg) -> bool:
    """CARTSHELF_GPU_CARTS=1/0 first, then config.json "gpu_carts": true/false; not set = on on Knulli (owner's pick
    2026-12-21: on by default on Knulli SPs, after SP 6 g2 met 17 ms) and off elsewhere (muOS, ROCKNIX,
    Batocera, PCs). Off for the rest of a run whose screen turned out to have no working graphics chip (REFUSED)."""
    if REFUSED[0] is not None:
        return False
    env = os.environ.get("CARTSHELF_GPU_CARTS")
    if env is not None:
        return env == "1"
    v = getattr(cfg, "gpu_carts", None)
    if v is not None:
        return bool(v)
    return os.path.isfile(KNULLI_CONF) or _older_knulli()


def _sdl_path():
    """The SDL2 library pygame itself loaded (a second copy would know nothing of pygame's window)."""
    if sys.platform == "win32":
        return "SDL2.dll"
    if sys.platform == "darwin":
        return "libSDL2-2.0.0.dylib"
    try:
        with open("/proc/self/maps") as f:
            for line in f:
                p = line.split()[-1] if line.strip() else ""
                if "libSDL2-2" in p.rsplit("/", 1)[-1] or p.endswith("libSDL2.so"):
                    return p
    except OSError:
        pass
    return "libSDL2-2.0.so.0"


def _load_sdl():
    sdl = ctypes.CDLL(_sdl_path())
    vp, i, u32 = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32
    sig = {
        "SDL_GetWindowFromID": (vp, [u32]),
        "SDL_GetRenderer": (vp, [vp]),
        "SDL_GetRendererInfo": (i, [vp, ctypes.POINTER(_RendererInfo)]),
        "SDL_MasksToPixelFormatEnum": (u32, [i, u32, u32, u32, u32]),
        "SDL_CreateTexture": (vp, [vp, u32, i, i, i]),
        "SDL_DestroyTexture": (None, [vp]),
        "SDL_UpdateTexture": (i, [vp, ctypes.POINTER(_Rect), vp, i]),
        "SDL_SetTextureBlendMode": (i, [vp, i]),
        "SDL_SetTextureScaleMode": (i, [vp, i]),
        "SDL_SetRenderDrawColor": (i, [vp, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8]),
        "SDL_RenderClear": (i, [vp]),
        "SDL_GetRenderDrawBlendMode": (i, [vp, ctypes.POINTER(i)]),
        "SDL_SetRenderDrawBlendMode": (i, [vp, i]),
        "SDL_RenderFillRect": (i, [vp, vp]),
        "SDL_RenderCopy": (i, [vp, vp, vp, vp]),
        "SDL_RenderGeometry": (i, [vp, vp, ctypes.POINTER(_Vertex), i, ctypes.POINTER(ctypes.c_int), i]),
        "SDL_RenderPresent": (None, [vp]),
        "SDL_RenderReadPixels": (i, [vp, vp, u32, vp, i]),
        "SDL_GetError": (ctypes.c_char_p, []),
        "SDL_RenderSetVSync": (i, [vp, i]),
        "SDL_GetRendererOutputSize": (i, [vp, ctypes.POINTER(i), ctypes.POINTER(i)]),
        "SDL_RenderGetViewport": (None, [vp, ctypes.POINTER(_Rect)]),
        "SDL_RenderSetViewport": (i, [vp, ctypes.POINTER(_Rect)]),
        "SDL_RenderGetScale": (None, [vp, ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float)]),
        "SDL_RenderSetScale": (i, [vp, ctypes.c_float, ctypes.c_float]),
    }
    for name, (res, args) in sig.items():
        fn = getattr(sdl, name)
        fn.restype, fn.argtypes = res, args
    return sdl


class GpuCarts:
    """One per App. Life of a frame: begin() -> [draw_media: split() at the first turned cart, cart() for each]
    -> after() for whatever draws next -> present() instead of pygame.display.flip()."""

    def __init__(self):
        self.sdl = None
        self.ren = None
        self._win_id = 0
        self.why = "not started"
        self.driver = ""
        self.active = False           # this frame may use it (begin)
        self.fail = ""                # a test's failure for this screen (forced_failure): "chip" | "draw" | "cart"
        self.paused = False           # remote `gpu off`: the CPU turn for an A/B in the same run
        self.split_done = False       # this frame has turned carts on the GPU
        self.covered = False          # ... under the canvas (rehearse): nobody sees them
        self.layers = None            # this frame's blits, when all of it is put together by the GPU (gpu_layers.py)
        self.below = None             # the canvas (drawn up to the first turned cart; shadows still go here)
        self.above = None             # the clear layer for everything after
        self.jobs: list = []
        self.bad: dict = {}          # game key -> why the GPU couldn't draw its cart: the CPU draws that one (takes)
        self._tex: OrderedDict = OrderedDict()     # (key, dim, w, h) -> (SDL_Texture*, the surface it came from)
        self._layer = {}                            # "below" / "above" -> (texture, size, format)
        self._band: dict = {}                       # ring texture -> (band top it was last filled from, frames since full, the rows above it)
        self.top = None                             # this frame's band top (band_top), None = the whole canvas
        self._edge_cache: dict = {}
        self._quads: dict = {}
        self.stats = dict(STATS0)
        # vsync (g3c): SP 6 g3b showed it OFF although attach() asked for it (only a later call took, as g2's remote
        # `gpu vsync 1` did), so present() sets it after a swap and checks SDL's answer. "gpu" (default) = on for
        # GPU frames only, off for CPU frames (they keep today's unsynced flip); "all" = always on; "off" = never.
        self.vs_pref = {"1": "gpu", "0": "off"}.get(os.environ.get("CARTSHELF_GPU_CARTS_VSYNC", "gpu"),
                                                   os.environ.get("CARTSHELF_GPU_CARTS_VSYNC", "gpu"))
        self._vs_now, self._vs_tries = None, 0
        # the canvas upload (g3c): a ring of streaming textures, one per frame in turn, so a frame never writes into
        # the texture the GPU may still be reading for the last one (SP 6 g3b: upload 2.0 -> 4.2 ms without vsync)
        self.ring = max(1, min(4, int(os.environ.get("CARTSHELF_GPU_CARTS_RING", "2") or 2)))
        self._turn = 0
        self.mode = os.environ.get("CARTSHELF_GPU_CARTS_MODE", "decal")     # "decal" (g2) / "layer" (g1)
        self.veil = 0.0
        self.flip_all = False         # remote `gpu flip 1` (a test, off by default): frames without GPU carts go through show() too, night light on or not

    # -- set-up -----------------------------------------------------------------------------------------------

    def attach(self, cfg) -> bool:
        """After the screen opened (App._open_display): find the window's SDL renderer. False = CPU path."""
        self.lost()                       # (a new screen: whatever the old renderer held went with it)
        if not wanted(cfg):
            self.why = f"off: {REFUSED[0]}" if REFUSED[0] else "off (config gpu_carts / CARTSHELF_GPU_CARTS)"
            return False
        if self.fail == "chip":
            self.fail, self.why = "", "no graphics chip (a test asked for it)"
            return False
        try:
            soft = os.environ.get("CARTSHELF_GPU_CARTS_SOFT") == "1"     # tests: SDL's software renderer stands in for a GPU
            if pygame.display.get_driver() in ("dummy", "offscreen") and not soft:
                self.why = "headless"
                return False
            from . import display_mode
            win = display_mode._window_object()
            if win is None:
                self.why = "no SDL window object"
                return False
            if self.sdl is None:
                self.sdl = _load_sdl()
            self._win_id = int(win.id)
            wp = self.sdl.SDL_GetWindowFromID(self._win_id)
            if not wp:
                self.why = "SDL library is not pygame's (no window)"
                return False
            ren = self.sdl.SDL_GetRenderer(wp)
            if not ren:
                self.why = "the window has no SDL renderer (not opened SCALED)"
                return False
            info = _RendererInfo()
            self.sdl.SDL_GetRendererInfo(ren, ctypes.byref(info))
            self.driver = (info.name or b"?").decode(errors="replace")
            if self.driver == "software" and not soft:
                self.why = "renderer is software (no GPU)"
                return False
            self.ren = ren
            self.why = "on"
            self._vs_now, self._vs_tries = None, 0      # vsync is set by present() itself, after a swap (pace)
            log.info("gpu carts: on, SDL renderer %s, max texture %sx%s", self.driver, info.max_texture_width,
                     info.max_texture_height)
            return True
        except (OSError, AttributeError, TypeError, ValueError, pygame.error) as exc:
            self.why = f"unavailable: {exc}"
            log.info("gpu carts: %s", self.why)
            return False

    def lost(self) -> None:
        """The screen is closing or was closed (a game starts: App quits the display): SDL frees the renderer and every
        texture on it, so only our pointers are dropped here; destroying them now would touch freed memory."""
        self.ren = None
        self.layers = None
        gpu_layers.lost()
        self.split_done = self.active = False
        self._tex.clear()
        self._layer.clear()
        self._band.clear()
        self.bad.clear()
        self._vs_now, self._vs_tries = None, 0

    def _forget(self):
        if self.sdl is not None:
            for tex, _ in self._tex.values():
                self.sdl.SDL_DestroyTexture(tex)
            for tex, _, _ in self._layer.values():
                self.sdl.SDL_DestroyTexture(tex)
        self._tex.clear()
        self._layer.clear()
        self._band.clear()
        gpu_layers.lost()

    # -- a frame ----------------------------------------------------------------------------------------------

    def begin(self, app, plain: bool) -> None:
        """Renderer._draw, first thing: may this frame use the GPU? `plain` = the normal shelf scene."""
        self.split_done, self.jobs, self.below, self.veil = False, [], None, 0.0
        self.top = self.layers = None         # (layers: of a frame drawn but never shown)
        self.active = plain and app.mode == "shelf" and self.ready()

    def ready(self) -> bool:
        return bool(self.ren) and not self.paused and self._same_screen()

    def take(self, layers, canvas: pygame.Surface) -> None:
        """Renderer._draw: the whole frame is in `layers` (gpu_layers.py), nothing of it on the canvas."""
        self.layers, self.below, self.split_done = layers, canvas, True

    def _same_screen(self) -> bool:
        """The renderer we hold is still the window's (a display closed and opened without App._open_display would
        leave a stale one: then the CPU path, for good, until attach())."""
        try:
            ok = pygame.display.get_init() and self.sdl.SDL_GetRenderer(self.sdl.SDL_GetWindowFromID(self._win_id)) == self.ren
        except (OSError, pygame.error):
            ok = False
        if not ok:
            log.info("gpu carts: the screen changed under us: CPU path until it opens again")
            self.lost()
        return bool(ok)

    def band_top(self, y: float) -> None:
        """shelf_fx: nothing on this frame changes above row y (the carts' tops, a jump tab, a hop: all below it). The
        canvas rows above it are the same as the last frame's, so they are not uploaded again (SP 6 2026-12-21: the full
        canvas upload was 2 of the GPU frame's 3.5 ms)."""
        y = max(0, int(y))
        self.top = y if self.top is None else min(self.top, y)

    def _check_rows(self) -> None:
        """Remote `gpu check 1`: is what the chip shows above the carts what the canvas has there? Slow (it reads the screen back)."""
        pic, want = self.read_screen(), self.below
        off = max(max(abs(a - b) for a, b in zip(pic.get_at((x, y))[:3], want.get_at((x, y))[:3]))
                  for y in range(0, min(self.top, want.get_height()), 4) for x in range(8, want.get_width(), 24))
        CHECK["frames"] += 1
        CHECK["wrong"] += off > 10
        CHECK["worst"] = max(CHECK["worst"], off)

    def forget_rows(self) -> None:
        """The whole canvas changed (its own night light tint): the next frames upload all of it, not only from band_top down."""
        self._band.clear()

    def split(self, c: pygame.Surface) -> pygame.Surface:
        """The first turned cart. "layer": from here on, draw on the clear layer (returned); the canvas stays the layer
        below. "decal" (g2, the default): go on drawing on the canvas, the GPU carts go over it (nothing that draws
        after them may cover them: Renderer._draw keeps toasts / level cards / bin drops to CPU frames)."""
        if self.mode == "decal":
            self.below, self.split_done = c, True
            return c
        if self.split_done:
            return self.above
        if self.above is None or self.above.get_size() != c.get_size():
            self.above = pygame.Surface(c.get_size(), pygame.SRCALPHA)
        self.above.fill((0, 0, 0, 0))
        self.below, self.split_done = c, True
        return self.above

    def after(self, c: pygame.Surface) -> pygame.Surface:
        """Whatever draws after the shelf's games: the layer to draw on."""
        return self.above if self.split_done and self.mode == "layer" and c is self.below else c

    def fade(self, amount: float) -> None:
        """The launch veil drawn after the games (ui._scene): in decal mode the GPU carts darken with it."""
        if self.split_done and self.mode == "decal":
            self.veil = max(0.0, min(1.0, amount))

    def cart(self, key, ref: pygame.Surface, media_thick: float, outline, edge_rgb, x: float, cy: float, width: float,
             yaw: float, pitch: float, dim: bool, alpha: float, focal: float, decal=None) -> None:
        """Queue a turned cart. `decal` = (surface, margin): its stickers / seal drawn flat round the cart's front
        (margin px on each side, screen size); drawn on the cart's front plane, so they turn with it."""
        self.jobs.append((key, ref, media_thick, outline, edge_rgb, x, cy, width, yaw, pitch, dim, alpha, focal, decal))

    def takes(self, key) -> bool:
        """This game's cart may go to the GPU (False: it failed there before, on this screen)."""
        return key not in self.bad

    def _skip(self, key, exc) -> None:
        """One cart couldn't be drawn: missing from this frame, the CPU's from the next. Several = the chip: all off."""
        log.warning("gpu carts: the CPU draws one cart after an error: %s (%s)", exc, key)
        self.bad[key] = str(exc)
        if len(self.bad) > BAD_MOST:
            raise pygame.error(f"{len(self.bad)} carts failed, the last: {exc}")

    def state(self) -> str:
        """`why`, with the carts left to the CPU (the remote `gpu` command)."""
        n = len(self.bad)
        return f"{self.why} ({n} cart{'s' if n > 1 else ''} on the CPU after an error)" if n else self.why

    def can_show(self) -> bool:
        """The window's renderer is ours: a frame can be shown through it (show), GPU carts or not (`gpu off` too)."""
        return bool(self.ren) and self._same_screen()

    def show(self, canvas: pygame.Surface, tint) -> bool:
        """Instead of pygame.display.flip() for a frame without GPU carts while the night light is on (night_light.py): the
        canvas, as the flip uploads and copies it, then the tint over it. False = nothing done (flip as usual)."""
        if not self.ren:
            return False
        sdl, ren = self.sdl, self.ren
        try:
            self._turn = (self._turn + 1) % self.ring
            pic = self._upload(f"below{self._turn}", canvas)
            sdl.SDL_SetRenderDrawColor(ren, 0, 0, 0, 255)
            sdl.SDL_RenderClear(ren)
            self._copy(pic)
            if tint:
                self._tint(tint)
            if SHOT[0] is not None:
                self.below = canvas                 # (read_screen's size)
                SHOT[1] = self.read_screen()
                SHOT[0] = None
            sdl.SDL_RenderPresent(ren)
        except (OSError, ValueError, pygame.error) as exc:
            log.warning("gpu carts: off after an error (night light): %s", exc)
            self.ren = None
            self.why = f"off after an error: {exc}"
            return False
        return True

    def rehearse(self, canvas: pygame.Surface, pictures: list) -> bool:
        """Behind the loading screen: whole GPU frames with turned carts, the canvas (the loading screen) drawn over them. Whatever the
        driver and SDL do once per start (first triangles, vsync's first switch) then isn't in the first scroll (SP 6 2026-12-22: one swap
        of 65 ms 0.9 s into the first scroll after every start; the cause isn't known, so this is a try). False: no GPU carts."""
        if not self.ren or self.paused or not pictures or not self._same_screen():
            return False
        w, h = canvas.get_size()
        square = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
        self.covered = True
        try:
            for turn in range(self.ring + 1):
                self.jobs, self.veil, self.top, self.below, self.split_done = [], 0.0, None, canvas, True
                for i, ref in enumerate(pictures):
                    self.cart(("rehearsal", i), ref, 0.12, square, (120, 120, 120), w * (i + 1) / (len(pictures) + 1), h / 2,
                              ref.get_width() * (1.0 + 0.1 * turn), 20.0 * (-1) ** i, 4.0, i > 0, 1.0, 3.0)
                if not self.present():
                    return False
        finally:
            self.covered, self.split_done, self.jobs = False, False, []
        self._band.clear()
        return True

    def _copy(self, tex) -> None:
        """A whole layer onto the screen. A refusal is an error (the CPU path from then on), not a black picture."""
        if self.fail == "draw":
            self.fail = ""
            raise pygame.error("a test asked for it")
        if self.sdl.SDL_RenderCopy(self.ren, tex, None, None) != 0:
            raise pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))

    def _tint(self, rgb) -> None:
        """Everything drawn so far multiplied by `rgb` (the night light): one rectangle. The renderer's own draw colour and
        blend mode are put back: pygame's flip clears with that colour, gpu_discs' plain triangles use that blend mode."""
        sdl, ren = self.sdl, self.ren
        was = ctypes.c_int()
        sdl.SDL_GetRenderDrawBlendMode(ren, ctypes.byref(was))
        try:
            if sdl.SDL_SetRenderDrawBlendMode(ren, BLENDMODE_MOD) != 0:
                raise pygame.error(sdl.SDL_GetError().decode(errors="replace"))
            sdl.SDL_SetRenderDrawColor(ren, *rgb, 255)
            if sdl.SDL_RenderFillRect(ren, None) != 0:
                raise pygame.error(sdl.SDL_GetError().decode(errors="replace"))
        finally:
            sdl.SDL_SetRenderDrawBlendMode(ren, was.value)
            sdl.SDL_SetRenderDrawColor(ren, 0, 0, 0, 255)

    def present(self, tint=None) -> bool:
        """Instead of pygame.display.flip() when this frame has GPU carts. False = nothing done (flip as usual). `tint`: the
        night light's colour, when the canvas hasn't got it yet (night_light.py)."""
        if not self.split_done:
            self._band.clear()                 # a CPU frame between: the textures no longer hold the rows above
            if self.ren and self.vs_pref == "gpu" and self._vs_now:
                self._pace(False)              # a CPU frame (menu, page, toast): pygame's flip, unsynced as before
            return False
        t0 = time.perf_counter()
        sdl, ren, st = self.sdl, self.ren, self.stats
        layers, self.layers = self.layers, None
        try:
            if layers is None or self.covered:
                self._turn = (self._turn + 1) % self.ring
                name = f"below{self._turn}"
                below = self._upload(name, self.below, area=self._band_area(name, self.below))
            above = self._upload("above", self.above, blend=True) if self.mode == "layer" else None
            t1 = time.perf_counter()
            sdl.SDL_SetRenderDrawColor(ren, 0, 0, 0, 255)
            sdl.SDL_RenderClear(ren)                              # (a tiled GPU like the Mali starts each frame cheapest from a clear)
            if layers is None:
                self._copy(below)
            else:
                gpu_layers.play(self, layers)
            for job in self.jobs:
                own = callable(job)            # a shape's own job (gpu_discs.DiscJob, 0.9.17)
                try:
                    if self.fail == "cart":
                        self.fail = ""
                        raise pygame.error("a test asked for it")
                    if own:
                        job(self)
                    else:
                        self._draw_cart(*job)
                except (ArithmeticError, ValueError, struct.error, pygame.error) as exc:
                    self._skip(job.key if own else job[0], exc)
            if layers is not None:
                gpu_layers.play(self, layers, above=True)
            if above is not None:
                self._copy(above)
            if self.covered:
                self._copy(below)
            if CHECK is not None and self.top and layers is None:
                self._check_rows()
            if tint:
                self._tint(tint)
            if SHOT[0] is not None:
                SHOT[1] = self.read_screen()
                SHOT[0] = None
            t2 = time.perf_counter()
            sdl.SDL_RenderPresent(ren)
            t3 = time.perf_counter()
            want = self.vs_pref in ("gpu", "all")
            if self._vs_now is not want:
                self._pace(want)                # (after a swap: the context is surely current and has shown a frame)
            st["upload_ms"] += (t1 - t0) * 1000
            st["draw_ms"] += (t2 - t1) * 1000
            st["swap_ms"] += (t3 - t2) * 1000
        except (OSError, ValueError, gpu_layers.Unsupported, pygame.error) as exc:      # any trouble: the CPU path from now on
            if layers is not None:         # (only this way of putting it together: the carts on the canvas may still work)
                gpu_layers.refused(f"shown by the CPU after an error: {exc}")
                gpu_layers.SET[0] = False
                gpu_layers.keep(False)
                log.warning("gpu layers: off after an error: %s", exc)
                return False
            log.warning("gpu carts: off after an error: %s", exc)
            self.ren = None
            self.why = f"off after an error: {exc}"
            return False
        finally:
            self.split_done = False
        self.stats["frames"] += 1
        self.stats["ms"] += (time.perf_counter() - t0) * 1000
        return True

    def _pace(self, on: bool) -> None:
        """Ask SDL for vsync on / off and keep what it reports. A refusal or no effect is retried on later frames,
        at most 30 times per screen, each logged once."""
        if self._vs_tries >= 30:
            return
        try:
            got = self.vsync(on)
        except pygame.error as exc:
            got = None
            if not self._vs_tries:
                log.info("gpu carts: vsync %s refused: %s (retrying)", "on" if on else "off", exc)
        if got is on:
            if self._vs_now is None or self._vs_tries:
                log.info("gpu carts: vsync %s%s", "on" if on else "off",
                         f" after {self._vs_tries + 1} tries" if self._vs_tries else "")
            self._vs_now, self._vs_tries = on, 0
        else:
            self._vs_tries += 1
            if self._vs_tries == 30:
                log.warning("gpu carts: vsync stays %s (SDL reports %s)", "on" if not on else "off", got)

    def vsync(self, on=None):
        """Set SDL's present-on-vblank (remote `gpu vsync 0|1`, an A/B), then return it as SDL reports it (None: unknown)."""
        if not self.ren:
            return None
        if on is not None and self.sdl.SDL_RenderSetVSync(self.ren, 1 if on else 0) != 0:
            raise pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))
        info = _RendererInfo()
        if self.sdl.SDL_GetRendererInfo(self.ren, ctypes.byref(info)) != 0:
            return None
        return bool(info.flags & 0x4)                    # SDL_RENDERER_PRESENTVSYNC

    def read_screen(self) -> pygame.Surface:
        """What is on the renderer now (tests, screenshots), as a pygame surface."""
        ow, oh = ctypes.c_int(), ctypes.c_int()            # the window's real pixels (SCALED may show it bigger)
        self.sdl.SDL_GetRendererOutputSize(self.ren, ctypes.byref(ow), ctypes.byref(oh))
        w, h = ow.value, oh.value
        buf = ctypes.create_string_buffer(w * h * 4)
        whole = _Rect(0, 0, w, h)
        vp = _Rect()
        self.sdl.SDL_RenderGetViewport(self.ren, ctypes.byref(vp))
        self.sdl.SDL_RenderGetScale(self.ren, ctypes.byref(sx := ctypes.c_float()), ctypes.byref(sy := ctypes.c_float()))
        self.sdl.SDL_RenderSetScale(self.ren, 1.0, 1.0)     # read every pixel of the window, then put the scaling back
        self.sdl.SDL_RenderSetViewport(self.ren, None)
        try:
            if self.sdl.SDL_RenderReadPixels(self.ren, ctypes.byref(whole), PIXELFORMAT_ABGR8888, buf, w * 4) != 0:
                raise pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))
        finally:
            self.sdl.SDL_RenderSetScale(self.ren, sx, sy)
            self.sdl.SDL_RenderSetViewport(self.ren, ctypes.byref(vp))
        pic = pygame.image.frombuffer(buf.raw, (w, h), "RGBA").copy()
        size = self.below.get_size()
        return pic if pic.get_size() == size else pygame.transform.smoothscale(pic, size)

    # -- textures ---------------------------------------------------------------------------------------------

    def _format(self, surf: pygame.Surface) -> int:
        r, g, b, a = surf.get_masks()
        return self.sdl.SDL_MasksToPixelFormatEnum(surf.get_bitsize(), r, g, b, a)

    def _band_area(self, name, surf):
        """The part of the canvas to upload into ring texture `name`: from the higher of this frame's band top and the
        one it was last filled from (rows that held a cart then may be plain wall now), to the bottom; None = all.
        The rows above are compared with the ones in that texture: anything may have changed them (the idle spotlight, MENU's
        symbol, a status chip), and the two textures then showed old and new in turn, a flashing strip (SP 5 2026-12-22)."""
        top, got = self.top, self._band.get(name)
        w, h = surf.get_size()
        pitch = surf.get_pitch()
        keep = min(top, h) if BAND and top and top > 0 else 0
        rows = ctypes.string_at(surf._pixels_address, keep * pitch) if keep else b""
        if not keep or got is None or got[1] >= BAND_REFRESH or name not in self._layer:
            self._band[name] = (keep, 0, rows)
            return None
        y = min(keep, got[0])
        if (rows != got[2]) if keep == got[0] else (rows[:y * pitch] != got[2][:y * pitch]):
            self._band[name] = (keep, 0, rows)
            return None
        self._band[name] = (keep, got[1] + 1, rows)
        self.stats["band_rows"] += y
        return pygame.Rect(0, y, w, h - y) if y > 0 else None

    def _upload(self, name, surf, blend=False, area=None):
        size, fmt = surf.get_size(), self._format(surf)
        got = self._layer.get(name)
        if got is None or got[1] != size or got[2] != fmt:
            if got is not None:
                self.sdl.SDL_DestroyTexture(got[0])
            tex = self.sdl.SDL_CreateTexture(self.ren, fmt, 1, size[0], size[1])      # 1 = streaming
            if not tex:
                raise pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))
            self.sdl.SDL_SetTextureBlendMode(tex, 1 if blend else 0)
            got = self._layer[name] = (tex, size, fmt)
            area = None                                 # a new texture: all of it
        self._update(got[0], surf, area)
        return got[0]

    def _update(self, tex, surf, area=None):
        surf.lock()
        try:
            addr, rect = surf._pixels_address, None
            if area is not None and area != surf.get_rect():      # a part: its first pixel, the whole surface's row length
                addr += area.y * surf.get_pitch() + area.x * surf.get_bytesize()
                rect = ctypes.byref(_Rect(area.x, area.y, area.w, area.h))
            if self.sdl.SDL_UpdateTexture(tex, rect, ctypes.c_void_p(addr), surf.get_pitch()) != 0:
                raise pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))
        finally:
            surf.unlock()
        self.stats["uploads"] += 1

    def _texture(self, key, surf):
        k = (key, surf.get_size())
        got = self._tex.get(k)
        if got is not None and got[1] is surf:
            self._tex.move_to_end(k)
            return got[0]
        if got is not None:
            self.sdl.SDL_DestroyTexture(got[0])
        if surf.get_bitsize() != 32:
            surf = surf.convert_alpha()
        tex = self.sdl.SDL_CreateTexture(self.ren, self._format(surf), 0, *surf.get_size())     # 0 = static
        if not tex:
            raise pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))
        self._update(tex, surf)
        self.sdl.SDL_SetTextureBlendMode(tex, 1)
        self.sdl.SDL_SetTextureScaleMode(tex, 1)              # linear: smooth at every angle and size
        self._tex[k] = (tex, surf)
        while len(self._tex) > KEEP:
            _, (old, _) = self._tex.popitem(last=False)
            self.sdl.SDL_DestroyTexture(old)
        return tex

    # -- one cart ---------------------------------------------------------------------------------------------

    def _edges(self, key, outline):
        """The outline's steps with their facing and light, worked out once per game: [(i, j, nx, ny, light at i, light at j)]."""
        got = self._edge_cache.get(key)
        if got is not None and got[0] is outline:
            return got[1]
        n = len(outline)
        normals = []
        for i in range(n):
            (x0, y0), (x1, y1) = outline[i], outline[(i + 1) % n]
            ln = math.hypot(x1 - x0, y1 - y0) or 1.0
            normals.append(((y1 - y0) / ln, (x0 - x1) / ln))

        def lit(at, of):                        # the light at a point: along a curve shared with the next step (no facets), else this step's own
            (nx, ny), (mx, my) = normals[of], normals[at]
            if nx * mx + ny * my > SMOOTH:
                nx, ny = (nx + mx) / 2, (ny + my) / 2
            return 0.55 + 0.35 * max(-1.0, min(1.0, -nx * 0.55 - ny * 0.8))
        segs = [(i, (i + 1) % n, *normals[i], lit(i - 1, i), lit((i + 1) % n, i)) for i in range(n)]
        self._edge_cache[key] = (outline, segs)
        if len(self._edge_cache) > 64:
            self._edge_cache.pop(next(iter(self._edge_cache)))
        return segs

    def _draw_cart(self, key, ref, thick, outline, edge_rgb, x, cy, width, yaw, pitch, dim, alpha, focal, decal=None):
        W, H = ref.get_size()
        k = width / W                              # picture pixels -> screen pixels
        a, b = math.radians(yaw), math.radians(pitch)
        ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
        f = focal * W
        T = thick * W
        al = max(0, min(255, int(255 * alpha)))
        lightness = 1.0 - self.veil                # the launch veil (decal mode)
        pack = _VERTEX.pack_into

        def proj(px, py, pz):                      # same camera as tilt3d._turn, centred on (x, cy), scaled by k
            x1 = px * ca + pz * sa
            z1 = -px * sa + pz * ca
            s = f / (f + py * sb + z1 * cb) * k
            return x + x1 * s, cy + (py * cb - z1 * sb) * s

        # the edge: outline steps joined front to back, shaded by which way they face (light from top left)
        segs = [sg for sg in self._edges(key, outline) if -sg[2] * sa * cb + sg[3] * sb < -0.02]   # facing the camera
        if segs:
            front, back = {}, {}
            for i, j, *_ in segs:
                for q in (i, j):
                    if q not in front:
                        px, py = outline[q][0] * W, outline[q][1] * H
                        front[q], back[q] = proj(px, py, 0.0), proj(px, py, T)
            buf = bytearray(_VERTEX.size * 4 * len(segs))
            o = 0
            dk = (0.6 if dim else 1.0) * lightness
            er, eg, eb = edge_rgb
            er, eg, eb = er * dk, eg * dk, eb * dk
            step, quad = _QUAD.size, _QUAD.pack_into
            for i, j, _, _, li, lj in segs:         # front i, front j, back j, back i in one go (cheaper than four packs)
                bi, bj = li * BACK, lj * BACK
                quad(buf, o, *front[i], int(er * li), int(eg * li), int(eb * li), al, 0.0, 0.0,
                     *front[j], int(er * lj), int(eg * lj), int(eb * lj), al, 0.0, 0.0,
                     *back[j], int(er * bj), int(eg * bj), int(eb * bj), al, 0.0, 0.0,
                     *back[i], int(er * bi), int(eg * bi), int(eb * bi), al, 0.0, 0.0)
                o += step
            self._geometry(None, buf, 4 * len(segs), self._quad_index(len(segs)))
        # the front: COLUMNS columns, each a quad whose corners are projected exactly
        m = int((150 if dim else 255) * lightness)
        mb = int((158 if dim else 255) * lightness)
        cols = columns(width)
        buf = bytearray(_VERTEX.size * 2 * (cols + 1))
        o = 0
        for i in range(cols + 1):
            u = i / cols
            px = (u - 0.5) * W
            t = proj(px, -H / 2, 0.0)
            bt = proj(px, H / 2, 0.0)
            pack(buf, o, t[0], t[1], m, m, mb, al, u, 0.0)
            pack(buf, o + _VERTEX.size, bt[0], bt[1], m, m, mb, al, u, 1.0)
            o += 2 * _VERTEX.size
        self._geometry(self._texture(key, ref), buf, 2 * (cols + 1), self._front_index(cols))
        if decal is not None:                       # stickers / seal on the front plane (they turn with the cart)
            surf, margin = decal
            dw, dh = surf.get_size()
            x0, y0 = (-margin - width / 2) / k, (-margin - (H * k) / 2) / k      # the decal's corner in picture pixels
            sx, sy = dw / k, dh / k
            ml = int(255 * lightness)
            buf = bytearray(_VERTEX.size * 2 * (cols + 1))
            o = 0
            for i in range(cols + 1):
                u = i / cols
                t = proj(x0 + u * sx, y0, 0.0)
                bt = proj(x0 + u * sx, y0 + sy, 0.0)
                pack(buf, o, t[0], t[1], ml, ml, ml, al, u, 0.0)
                pack(buf, o + _VERTEX.size, bt[0], bt[1], ml, ml, ml, al, u, 1.0)
                o += 2 * _VERTEX.size
            self._geometry(self._decal_texture(surf), buf, 2 * (cols + 1), self._front_index(cols))
            self.stats["decals"] += 1

    def _decal_texture(self, surf):
        """A streaming texture per decal size, refilled each frame (small: a cart's sticker area)."""
        size = surf.get_size()
        k = ("decal", size)
        got = self._tex.get(k)
        if got is None:
            tex = self.sdl.SDL_CreateTexture(self.ren, self._format(surf), 1, *size)
            if not tex:
                raise pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))
            self.sdl.SDL_SetTextureBlendMode(tex, 1)
            self.sdl.SDL_SetTextureScaleMode(tex, 1)
            got = self._tex[k] = (tex, None)
            while len(self._tex) > KEEP:
                _, (old, _) = self._tex.popitem(last=False)
                self.sdl.SDL_DestroyTexture(old)
        else:
            self._tex.move_to_end(k)
        self._update(got[0], surf)
        return got[0]

    def _quad_index(self, n):
        got = self._quads.get(n)
        if got is None:
            idx = []
            for q in range(n):
                b = 4 * q
                idx += [b, b + 1, b + 2, b, b + 2, b + 3]
            got = self._quads[n] = (ctypes.c_int * len(idx))(*idx)
        return got

    def _front_index(self, cols=COLUMNS):
        got = self._quads.get(("front", cols))
        if got is None:
            idx = []
            for i in range(cols):
                j = 2 * i
                idx += [j, j + 1, j + 3, j, j + 3, j + 2]
            got = self._quads[("front", cols)] = (ctypes.c_int * len(idx))(*idx)
        return got

    def _geometry(self, tex, buf, n, idx):
        va = (_Vertex * n).from_buffer(buf)
        if self.sdl.SDL_RenderGeometry(self.ren, tex, va, n, idx, len(idx)) == 0:
            return
        # SDL refuses a texture position even a hair outside 0..1 (rounding): brought inside and drawn once more
        out = [p for p in va if not (0.0 <= p.u <= 1.0 and 0.0 <= p.v <= 1.0)] if tex else []
        for p in out:
            p.u, p.v = max(0.0, min(1.0, p.u)), max(0.0, min(1.0, p.v))
        if not out or self.sdl.SDL_RenderGeometry(self.ren, tex, va, n, idx, len(idx)) != 0:
            raise pygame.error(self.sdl.SDL_GetError().decode(errors="replace"))


def columns(width: float) -> int:
    """Front columns for a cart drawn `width` screen px wide: COLUMNS on wide carts, fewer on narrow ones (each column's
    affine seam stays under ~24 px, as on the picked GBA, where the 35-degree-at-most turn can't show it)."""
    return max(MIN_COLUMNS, min(COLUMNS, int(width) // COLUMN_PX))


_VERTEX = struct.Struct("<ff4Bff")     # SDL_Vertex: position, colour, texture position (20 bytes)
_QUAD = struct.Struct("<ff4Bffff4Bffff4Bffff4Bff")    # four of them: one side of the edge


STATS0 = {"frames": 0, "uploads": 0, "ms": 0.0, "upload_ms": 0.0, "draw_ms": 0.0, "swap_ms": 0.0, "decals": 0,
          "band_rows": 0}    # band_rows: canvas rows not uploaded again (band_top), summed over frames
CHECK = None             # remote `gpu check 1`: {"frames", "wrong", "worst"} of the rows above the carts (_check_rows)
SHOT = [None, None]      # tests / remote: SHOT[0] = True asks the next GPU frame to read the screen into SHOT[1]
GPU = GpuCarts()         # the one in use (App sets it up; shelf_fx and ui read it)
