"""The memory CartShelf holds while a game runs (owner, 2026-11-29: "I dont want users complaining that cartshelf is taking up their SP
hardware"). Option #1, CartShelf stays: just before a game it lets go of every picture it can draw again and hands the freed heap back to
the system. Option #2 (CartShelf exits during the game) builds on it; when that is off, this is what runs.

What goes (`free`): the drawn carts and the screen's pictures (Renderer.forget_screen: they were rebuilt after every game anyway, now they
go before it), and on the handheld also the wall's shadows and pieces, the stand-in carts, the start-up backdrops, the loading screen's
pieces and the labels the label threads made that nobody took yet. Then a full gc and, on Linux with glibc, malloc_trim(0): without it
Python's freed memory stays in the process (SP 2026-11-28, Dome Keeper OOM-killed: CartShelf still held 32 MB plus ~130 MB of the
game's zram). Nothing here changes a picture: each is made again, the same, the first time it is drawn after the game.

The page cache (/proc/sys/vm/drop_caches) is left alone: the kernel counts it as available and gives it to the game by itself."""
from __future__ import annotations

import gc
import logging
import sys

log = logging.getLogger(__name__)


def handheld(cfg) -> bool:
    """A Knulli handheld's profile (profiles.Profile.device): where the extra pictures go too."""
    from . import profiles
    return bool(getattr(profiles.PROFILES.get(getattr(cfg, "profile", None)), "device", False))


def rss_mb() -> float | None:
    """This process's resident memory in MB (Linux), or None."""
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def available_mb(path="/proc/meminfo") -> float | None:
    """The system's MemAvailable in MB (Linux): what a game can get. None where there is none (Windows, a damaged file)."""
    try:
        with open(path, encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


LARGE, USUAL_MOST = 2 << 20, 32 << 20        # bytes: over a screen's own picture (1.4 MB); the most glibc's own limit grows to
_M_MMAP_THRESHOLD = -3


def large_apart(on: bool) -> bool:
    """`on`: blocks over LARGE come from the system and go back to it when freed. Off: as glibc is once it has freed a large one (it then
    keeps such blocks to use again, which is quicker for the drawing). False where there is no glibc."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        return bool(ctypes.CDLL("libc.so.6").mallopt(_M_MMAP_THRESHOLD, LARGE if on else USUAL_MOST))
    except (OSError, AttributeError):
        return False


def trim() -> bool:
    """glibc's malloc_trim(0): the free heap goes back to the system. False where there is none (Windows, macOS, Android's bionic)."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        return bool(ctypes.CDLL("libc.so.6").malloc_trim(0))
    except (OSError, AttributeError):
        return False


def _loader_let_go(art_cache) -> None:
    """The label threads' finished labels nobody took, and the ones still waiting (asked again after the game)."""
    loader = art_cache.loader
    with loader.lock:
        for args in loader.jobs:
            loader.busy.discard(args)
        loader.jobs.clear()
        loader.done.clear()
        art_cache._ahead.clear()


def free(app, handheld: bool) -> dict:
    """Let go of what can be drawn again, before a game (the screen is already closed). `handheld`: also the pictures that cost more to
    make again (the SP is the one short of memory; the PC keeps them, as before). Returns {"before": MB, "after": MB, "trimmed": bool}."""
    before = rss_mb()
    r = app.renderer
    if getattr(app, "preload", None) is not None:
        app.preload.stop()
    r.art.clear(same=True)
    r._warmed.clear()
    r.forget_screen()                       # (as after the game: those pictures are rebuilt for the new screen anyway)
    if handheld:
        from . import art, loading_look, scene, tilt3d, wall_scene
        _loader_let_go(r.art)
        wall_scene.forget()
        tilt3d.before_game()
        art._standins.clear()
        scene._backdrops.clear()
        loading_look._cache.clear()        # (the loading picture is on the screen already; warm_up makes it again)
    gc.unfreeze()                           # what start-up froze (see App.__init__) can be collected now too
    gc.collect()
    trimmed = trim() if handheld else False
    after = rss_mb()
    if before is not None and after is not None:
        log.info("game memory: %.0f MB -> %.0f MB before the game%s", before, after, " (trimmed)" if trimmed else "")
    return {"before": before, "after": after, "trimmed": trimmed}
