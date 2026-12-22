"""The night light's tint on the screen, without the cost (2026-12-21).

App.warmth_tint() is a colour every pixel is multiplied by. pygame's own way, canvas.fill(tint, BLEND_RGB_MULT), works through
the canvas pixel by pixel on the CPU: 24.9 ms a frame on the RG SP (SP 4; a plain fill: 0.5 ms), so with the night light on
moving frames took ~45 ms instead of ~17. Three ways, all the same multiplication (at most 1 of 255 apart per channel, rounding):

    gpu   the graphics chip multiplies the finished frame as it is shown (gpu_carts.GpuCarts: one rectangle over everything,
          SDL_BLENDMODE_MOD). The canvas stays untinted, App._tint_due holds the colour until App._present puts it on. Used
          whenever the window has an SDL renderer CartShelf holds (Knulli). It also reaches the turned carts and discs the GPU
          draws after the canvas, which the canvas's own tint never did.
    sdl   no renderer (other systems, a refused screen): SDL's compiled blit with a colour multiplier, onto the canvas itself
    fill  pygame's own way, where SDL can't be reached or pygame's is the quicker one (PCs: it is vectorised there)

Between sdl and fill the quicker one is measured once per pixel format, on a small strip. Remote command `warmth`: the level, the
way (an A/B in one run) and what each way costs here."""
from __future__ import annotations

import ctypes
import logging
import time

import pygame

log = logging.getLogger(__name__)

WAY = [None]          # None = the best there is; "gpu" / "sdl" / "fill": asked for by the remote command
STRIP = (720, 24)     # what the two CPU ways are timed on
_sdl = [None]         # the library, or False when it can't be used
_best: dict = {}      # pixel format -> "sdl" / "fill"


def _lib():
    if _sdl[0] is None:
        try:
            from .gpu_carts import _sdl_path
            lib = ctypes.CDLL(_sdl_path())
            vp, i, u32, u8 = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32, ctypes.c_uint8
            for name, res, args in (("SDL_CreateRGBSurfaceFrom", vp, [vp, i, i, i, i, u32, u32, u32, u32]),
                                    ("SDL_SetSurfaceColorMod", i, [vp, u8, u8, u8]),
                                    ("SDL_SetSurfaceBlendMode", i, [vp, i]),
                                    ("SDL_UpperBlit", i, [vp, vp, vp, vp]),
                                    ("SDL_FreeSurface", None, [vp])):
                fn = getattr(lib, name)
                fn.restype, fn.argtypes = res, args
            _sdl[0] = lib
        except (OSError, AttributeError) as exc:
            log.info("night light: SDL not reached (%s): pygame's own tint", exc)
            _sdl[0] = False
    return _sdl[0] or None


def _format(surf) -> tuple:
    return surf.get_bitsize(), surf.get_masks()


def _by_sdl(surf, rgb) -> bool:
    """The surface's pixels copied onto themselves through SDL's colour multiplier. False = not done."""
    lib = _lib()
    if lib is None or surf.get_bitsize() != 32 or surf.get_masks()[3]:       # (screens and canvases: 32 bits, no alpha)
        return False
    w, h = surf.get_size()
    surf.lock()
    made = []
    try:
        for _ in range(2):          # two headers over the same pixels: from, onto (nothing is copied or allocated for them)
            s = lib.SDL_CreateRGBSurfaceFrom(surf._pixels_address, w, h, 32, surf.get_pitch(), *surf.get_masks())
            if not s:
                return False
            made.append(s)
        return (lib.SDL_SetSurfaceBlendMode(made[0], 0) == 0 and lib.SDL_SetSurfaceColorMod(made[0], *rgb) == 0
                and lib.SDL_UpperBlit(made[0], None, made[1], None) == 0)
    finally:
        for s in made:
            lib.SDL_FreeSurface(s)
        surf.unlock()


def _by_fill(surf, rgb) -> None:
    surf.fill(rgb, special_flags=pygame.BLEND_RGB_MULT)


def _quicker(surf) -> str:
    """"sdl" or "fill" for this pixel format, timed once (best of three each)."""
    key = _format(surf)
    got = _best.get(key)
    if got is None:
        strip = pygame.Surface(STRIP, 0, surf)
        strip.fill((200, 150, 100))
        took = {"sdl": [], "fill": []}
        for _ in range(3):
            t0 = time.perf_counter()
            ok = _by_sdl(strip, (255, 235, 210))
            t1 = time.perf_counter()
            _by_fill(strip, (255, 235, 210))
            took["sdl"].append(t1 - t0 if ok else float("inf"))
            took["fill"].append(time.perf_counter() - t1)
        got = _best[key] = "sdl" if min(took["sdl"]) < min(took["fill"]) else "fill"
        log.info("night light: on the CPU by %s", got)
    return got


def tint(surf, rgb) -> None:
    """`surf` multiplied by `rgb`, on the CPU."""
    way = WAY[0] if WAY[0] in ("sdl", "fill") else _quicker(surf)
    if way == "fill" or not _by_sdl(surf, rgb):
        _by_fill(surf, rgb)


def at_present(app) -> bool:
    """This frame's tint can wait for the graphics chip. Not while a picture that has its tint already lies over the live frame
    (App._held, after a game) or the untinted start-up picture fades into the page (App.opening): the canvas gets it there."""
    from .gpu_carts import GPU
    if WAY[0] in ("sdl", "fill") or getattr(app, "_held", None) is not None or getattr(app, "opening", None) is not None:
        return False
    win = getattr(app, "window", None)
    return win is not None and win.get_size() == app.canvas.get_size() and GPU.can_show()


def cost(surf, rgb, times: int = 5) -> dict:
    """{"sdl": ms, "fill": ms}: the median of each CPU way over a picture of `surf`'s size (remote `warmth time`)."""
    out = {}
    pic = surf.copy()
    for name, way in (("sdl", _by_sdl), ("fill", _by_fill)):
        took = []
        for _ in range(times):
            t0 = time.perf_counter()
            done = way(pic, rgb)
            took.append((time.perf_counter() - t0) * 1000)
        if done is not False:
            out[name] = sorted(took)[times // 2]
    return out
