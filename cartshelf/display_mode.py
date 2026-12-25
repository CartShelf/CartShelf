"""How CartShelf's window is opened on a PC: Windowed, Borderless or Full screen (owner, 2026-11-22).

Config key `display_mode`: "windowed" | "borderless" | "fullscreen" (saved in config.json). Older configs only
have `fullscreen` (True/False): that still decides when `display_mode` is missing, so nothing changes for an
existing setup. F11 / Alt+Enter switch between a window and the last full-screen kind (borderless or
fullscreen). The handheld always runs full screen and never reads this.

  windowed     a normal window, scaled by App.window_scale()
  borderless   a frameless window exactly the size of the desktop, at its top-left corner: looks full screen,
               but Alt+Tab and other windows behave like a normal window (no display mode change)
  fullscreen   SDL's real full screen
"""
from __future__ import annotations

MODES = ("windowed", "borderless", "fullscreen")
NAMES = {"windowed": "Window", "borderless": "Borderless full screen", "fullscreen": "Full screen"}
FULL = ("borderless", "fullscreen")


def mode_of(cfg) -> str:
    """The mode to open with: `display_mode` if it's a known one, else what the old `fullscreen` flag says."""
    if getattr(cfg, "window_now", False):      # PC: the background mode was left (or couldn't begin): a window for this run, nothing saved
        return "windowed"
    mode = getattr(cfg, "display_mode", None)
    if mode in MODES:
        return mode
    return "fullscreen" if getattr(cfg, "fullscreen", False) else "windowed"


def toggled(cfg) -> str:
    """F11 / Alt+Enter: a window <-> the last full-screen kind (default: real full screen)."""
    mode = mode_of(cfg)
    if mode in FULL:
        return "windowed"
    if getattr(cfg, "window_now", False) and getattr(cfg, "display_mode", None) in FULL:
        return cfg.display_mode
    last = getattr(cfg, "last_full_mode", None)
    return last if last in FULL else "fullscreen"


WIDEST_NARROW = 720       # canvas B: an area narrower than 3:2 (4:3, 5:4) keeps the 16:9 canvas with strips (no compact layout on a PC)


def canvas_units(mode: str, area, normal):
    """Canvas B (owner, 2026-11-25: no strips at the sides): the canvas in the handheld's units for this kind of window.
    A window keeps `normal` (16:9, 852 x 480: its window is made in that shape); full screen, borderless and the background
    mode take the shape of `area` (w, h) at 480 units tall: 16:10 -> 768, 21:9 -> 1120. Narrower than 3:2: `normal`."""
    units_h = normal[1]
    if mode == "windowed" or not area or area[0] <= 0 or area[1] <= 0:
        return tuple(normal)
    w = int(round(area[0] * units_h / area[1]))
    return tuple(normal) if w < WIDEST_NARROW else (w, units_h)


def window_args(mode: str, windowed_size, desktop_size):
    """(size, pygame flags, mouse visible, window position or None) for pygame.display.set_mode."""
    import pygame
    if mode == "fullscreen":
        return (0, 0), pygame.FULLSCREEN, False, None
    if mode == "borderless":
        return tuple(desktop_size), pygame.NOFRAME, False, (0, 0)
    return tuple(windowed_size), 0, True, None


def desktop_size():
    """The main desktop's size, (1280, 720) if pygame can't say."""
    import pygame
    try:
        sizes = pygame.display.get_desktop_sizes()
        if sizes:
            return tuple(sizes[0])
    except (AttributeError, pygame.error):
        pass
    info = pygame.display.Info()
    return (info.current_w, info.current_h) if info.current_w > 0 else (1280, 720)


FILL = 0.95          # PC: sharp scaling's whole-number step must reach this much of the fit, else the picture fills the screen (owner,
#                      2026-11-23: 2x on 2880x1800 left a border all round; it was 0.85, which the handheld and Android keep in App.present)


def plan_for(window_size, canvas_size, sharp: bool):
    """How the GPU shows the canvas in a window of `window_size` (pc-speed-2026-11-22: scaling on the CPU was 9.4 of
    a ~12 ms frame at 3072x1728; SDL's renderer does it in ~2). Same look as App.present's CPU path:
      None                          no GPU plan: the window is the canvas's size, or sharp scaling with a whole-number
                                    step that leaves a border (CPU path: crisp pixels + black bars, exactly as before)
      {"kind": "direct", ...}       the canvas IS the screen surface; SDL scales it (nearest for sharp, linear else)
      {"kind": "mid", "n": n, ...}  smooth scaling at 2x or more: a whole-number nearest step on the CPU (as today),
                                    the rest linear on the GPU (today's smoothscale of the same step)"""
    cw, ch = canvas_size
    k = min(window_size[0] / cw, window_size[1] / ch)
    if abs(k - 1) < 1e-9:
        return None
    sharp = sharp and k >= 1 and int(k) / k >= FILL
    if sharp:
        if abs(k - round(k)) > 1e-6:
            return None
        return {"kind": "direct", "quality": "nearest", "logical": (cw, ch), "window": tuple(window_size)}
    if k >= 2:
        n = int(k)
        return {"kind": "mid", "n": n, "quality": "linear", "logical": (cw * n, ch * n), "window": tuple(window_size)}
    return {"kind": "direct", "quality": "linear", "logical": (cw, ch), "window": tuple(window_size)}


def open_gpu(mode: str, windowed_size, canvas_size, sharp: bool, at=None, hidden=True, keep=None, on=None):
    """Open the window with SDL scaling the picture on the GPU (pygame SCALED). Returns (display surface, plan), or
    None when there's no GPU plan for this size or anything fails (the caller opens the CPU way: open_window).
    `at` = (left, top, right, bottom): frameless there and still hidden (the background mode; pc/background.py shows it)."""
    import os
    import pygame
    if not hasattr(pygame, "SCALED") or os.environ.get("CARTSHELF_GPU") == "0":   # 0: the CPU way (comparing)
        return None
    try:
        if pygame.display.get_driver() in ("dummy", "offscreen"):   # headless (tests, previews): no GPU to use
            return None
    except pygame.error:
        return None
    desk = desktop_size() if on is None else on[1][2:]
    target = tuple(windowed_size) if mode == "windowed" else desk
    corner = (0, 0) if on is None else on[1][:2]
    if at is not None:
        mode, corner, target = "borderless", (at[0], at[1]), (at[2] - at[0], at[3] - at[1])
    plan = plan_for(target, canvas_size, sharp)
    if plan is None:
        return None
    try:
        os.environ["SDL_RENDER_SCALE_QUALITY"] = plan["quality"]     # read by SDL when the scaled texture is made
        if mode == "borderless":
            os.environ["SDL_VIDEO_WINDOW_POS"] = f"{corner[0]},{corner[1]}"
        elif keep is not None:             # the window stays where it is (App.reopen_display)
            os.environ["SDL_VIDEO_WINDOW_POS"] = f"{keep[0]},{keep[1]}"
            os.environ.pop("SDL_VIDEO_CENTERED", None)
        else:
            os.environ.pop("SDL_VIDEO_WINDOW_POS", None)
            os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
        flags = pygame.SCALED | {"fullscreen": pygame.FULLSCREEN, "borderless": pygame.NOFRAME}.get(mode, 0) | (pygame.HIDDEN if at and hidden else 0)
        surface = pygame.display.set_mode(plan["logical"], flags, **({"display": on[0]} if on is not None and mode == "fullscreen" else {}))
        win = _window_object()
        if win is None:
            raise AttributeError("no SDL window object")
        if mode != "fullscreen":
            if target[0] < plan["logical"][0] or target[1] < plan["logical"][1]:
                win.minimum_size = (1, 1)          # pygame holds a SCALED window at the picture's own size at least
            win.size = target
            if mode == "borderless":
                win.position = corner
            elif keep is not None:
                win.position = keep
            else:
                win.position = corner_for(target, desk, on) or (corner[0] + (desk[0] - target[0]) // 2, corner[1] + (desk[1] - target[1]) // 2)
        # SDL's logical-size presentation would only scale by whole numbers (a 2.4x window showed a 2x picture
        # with a wide black frame): switch it off and fit the picture ourselves with a centred viewport of the
        # canvas's shape. Mouse positions then arrive in window pixels (gpu_shown maps them).
        plan["renderer"] = _renderer_of(win)
        plan["renderer"].logical_size = (0, 0)
        plan["fitted"] = None
        gpu_shown(plan)
        pygame.mouse.set_visible(mode == "windowed" or at is not None)
        return surface, plan
    except (pygame.error, AttributeError, TypeError, ValueError, OSError):
        return None


def _renderer_of(win):
    import warnings
    from pygame._sdl2 import video
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return video.Renderer.from_window(win)


def viewport_for(window_size, logical_size, low: bool = False, lift: int = 0) -> tuple:
    """The centred rect of the canvas's shape inside the window (black bars on the other sides): (x, y, w, h). `low`: on the window's
    bottom edge, all spare height above (the background mode: the bar sat 42 px above the taskbar; owner, 2026-11-24)."""
    ww, wh = window_size
    lw, lh = logical_size
    room = wh - lift if low else wh                     # an auto-hiding taskbar that is out: the picture fits above it, nothing is cut off
    k = min(ww / lw, room / lh)
    w, h = int(round(lw * k)), int(round(lh * k))
    return ((ww - w) // 2, room - h if low else (wh - h) // 2, w, h)


def gpu_shown(plan, low: bool = False, lift: int = 0) -> tuple:
    """Each frame (App.present) for a GPU plan: refits the viewport if the window's size changed (a drag, full
    screen on a 16:10 monitor) and returns where the canvas is shown, in window pixels: pointer.py maps the
    mouse with it."""
    import pygame
    size = pygame.display.get_window_size()
    if plan.get("fitted") != size or plan.get("low", False) != low or plan.get("lift", 0) != lift:
        rect = viewport_for(size, plan["logical"], low, lift)
        plan["renderer"].set_viewport(pygame.Rect(rect))
        plan["fitted"], plan["shown"], plan["low"], plan["lift"] = size, rect, low, lift
    return plan["shown"]


def handle():
    """The window's handle (Windows), or None."""
    import pygame
    try:
        return pygame.display.get_wm_info().get("window")
    except pygame.error:
        return None


def place():
    """(position, size) of the window, or None."""
    win = _window_object()
    try:
        return (tuple(win.position), tuple(win.size)) if win is not None else None
    except Exception:  # noqa: BLE001
        return None


def on_display():
    """(SDL's number of the display the window is on, (x, y, w, h)), or None: the first one, or not known."""
    import ctypes
    import sys
    win = _window_object()
    if sys.platform != "win32" or win is None:
        return None
    try:
        sdl = ctypes.CDLL("SDL2.dll")                  # the one pygame has loaded
        sdl.SDL_GetWindowFromID.restype = ctypes.c_void_p
        n = sdl.SDL_GetWindowDisplayIndex(ctypes.c_void_p(sdl.SDL_GetWindowFromID(win.id)))
        r = (ctypes.c_int * 4)()
        return (n, tuple(r)) if n > 0 and sdl.SDL_GetDisplayBounds(n, r) == 0 else None
    except (OSError, AttributeError):
        return None


def fits(where) -> bool:
    """Some of `where` (place()) is on a display that is there, and it is no bigger than that one."""
    (x, y), (w, h) = where
    return any(min(x + w, dx + dw) - max(x, dx) >= 100 and min(y + h, dy + dh) - max(y, dy) >= 40 and w <= dw and h <= dh
               for dx, dy, dw, dh in _displays())


def put(where) -> None:
    """The window back at `where` (place()), if that is still on some display."""
    import pygame
    win = _window_object()
    if win is None or where is None:
        return
    (px, py), _ = where
    try:
        if fits(where):
            win.position = (px, py)
    except (pygame.error, AttributeError, TypeError, ValueError):
        pass


def _work(on=None):
    """(the work area of the display `on` (on_display(); None = the main one): l, t, r, b, what a window's frame takes there: l, t, r, b) in real pixels, or None: not on Windows' own desktop
    (headless), or not known."""
    import sys
    import pygame
    try:
        if sys.platform != "win32" or pygame.display.get_driver() != "windows":
            return None
        from .pc import desk_win
        return desk_win.work_of(on[1] if on is not None else None)
    except Exception:  # noqa: BLE001 - only the window's size depends on it
        return None


def room(on=None):
    """(w, h) of the largest picture whose whole window, with its frame, lies on that display beside the taskbar; None = not known."""
    got = _work(on)
    if got is None:
        return None
    (l, t, r, b), (fl, ft, fr, fb) = got
    w, h = r - l - fl - fr, b - t - ft - fb
    return (w, h) if w > 0 and h > 0 else None


def corner_for(size, desk, on=None):
    """Where a window's picture goes so that all of the window lies beside the taskbar; None = the middle of the display is fine (or not known)."""
    got = _work(on)
    if got is None:
        return None
    (l, t, r, b), (fl, ft, fr, fb) = got
    (w, h), (ox, oy) = size, on[1][:2] if on is not None else (0, 0)
    x, y = ox + (desk[0] - w) // 2, oy + (desk[1] - h) // 2
    if x - fl >= l and x + w + fr <= r and y - ft >= t and y + h + fb <= b:
        return None
    return max(l + fl, l + fl + (r - l - fl - fr - w) // 2), max(t + ft, t + ft + (b - t - ft - fb - h) // 2)      # the title bar is never off the screen


def _displays() -> list:
    """Every display's place on the desktop (Windows; else the main one at 0, 0)."""
    import sys
    if sys.platform == "win32":
        try:
            from .pc.desk_win import Desk
            return [(m.rect[0], m.rect[1], m.rect[2] - m.rect[0], m.rect[3] - m.rect[1]) for m in Desk().monitors()]
        except Exception:  # noqa: BLE001
            pass
    return [(0, 0, *desktop_size())]


_KEPT = [None]      # the newest window object: SDL's window points at it (below)


def _window_object():
    """The display's SDL window (pygame-ce: pygame.Window; older: pygame._sdl2.video.Window), or None.

    It is kept here for good. pygame 2.5 stores a bare pointer to it in SDL's window, without a reference, and puts that object
    into every window and key event ("window"): once it was dropped, each such event wrote into memory that belonged to
    something else by then, and any thread could crash later at a harmless line (found with valgrind, 2026-12-25)."""
    import warnings
    import pygame
    try:
        if hasattr(pygame, "Window") and hasattr(pygame.Window, "from_display_module"):
            win = pygame.Window.from_display_module()
        else:
            from pygame._sdl2 import video
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                win = video.Window.from_display_module()
        _KEPT[0] = win          # (SDL's window points at the new one already: the one before may go)
        return win
    except Exception:  # noqa: BLE001 - only the window's size depends on it
        return None


def show(canvas, display, plan):
    """App.present for a "mid" plan: the whole-number nearest step into the screen surface (the GPU does the rest)."""
    import pygame
    pygame.transform.scale(canvas, display.get_size(), display)


def open_window(mode: str, windowed_size, at=None, hidden=True, on=None):
    """Open the window for `mode`; returns the display surface. Borderless sits at the desktop's corner."""
    import os
    import pygame
    size, flags, mouse, pos = window_args(mode, windowed_size, desktop_size() if on is None else on[1][2:])
    if on is not None and pos is not None:
        pos = on[1][:2]
    if at is not None:                     # the background mode: there, still hidden
        size, flags, mouse, pos = (at[2] - at[0], at[3] - at[1]), pygame.NOFRAME | (pygame.HIDDEN if hidden else 0), True, (at[0], at[1])
    elif mode == "windowed":
        pos = corner_for(size, desktop_size() if on is None else on[1][2:], on)          # beside the taskbar, on a small screen
    if pos is not None:
        os.environ["SDL_VIDEO_WINDOW_POS"] = f"{pos[0]},{pos[1]}"
        os.environ.pop("SDL_VIDEO_CENTERED", None)
    else:
        os.environ.pop("SDL_VIDEO_WINDOW_POS", None)
        os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
    window = pygame.display.set_mode(size, flags, **({"display": on[0]} if on is not None and mode in ("fullscreen", "windowed") and at is None else {}))
    pygame.mouse.set_visible(mouse)
    return window
