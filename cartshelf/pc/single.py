"""PC: one CartShelf at a time (manager's pick A, 2026-11-25; the owner may still choose B or C:
single-instance-proposal-2026-11-25.md).

A second start finds that CartShelf already holds its name (pc/running.py: CreateMutexW said "already exists"). Then:
  "front" (A)  the first CartShelf's window is found by OUR window class and exact title (FindWindowW: SDL's "SDL_app",
               "CartShelf"), restored if minimised and brought to the front; this start quits. Never by its process.
               In background mode the first one stays where it is (behind everything, as that mode wants; its icon by
               the clock and F11 bring it out); this start quits.
  "say"   (B)  a small Windows message "CartShelf is already open", then quit.
  "allow" (C)  as before 0.9.1: the second CartShelf runs beside the first.
SECOND is the one line to change for B or C. Windows only; the handheld keeps its own lock (main.single_instance).
"""
from __future__ import annotations

import logging
import sys
import time

log = logging.getLogger(__name__)

SECOND = "front"
CLASS, TITLE = "SDL_app", "CartShelf"
WAIT_S, STEP_S = 3.0, 0.1                    # the first one may still be opening its window
TOOL = 0x80                                  # WS_EX_TOOLWINDOW: background mode's window (desk_win._tool)
SW_RESTORE = 9
SAID = "CartShelf is already open."


def _user32():
    import ctypes
    from ctypes import wintypes as w
    u = ctypes.WinDLL("user32")
    u.FindWindowW.restype = w.HWND
    u.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.GetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int]
    u.IsIconic.argtypes = u.IsWindowVisible.argtypes = u.SetForegroundWindow.argtypes = [w.HWND]
    u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    u.MessageBoxW.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT]
    return u


def first_window(u, wait_s: float = WAIT_S, sleep=time.sleep):
    """The first CartShelf's window, or None (it closed meanwhile, or never showed one in time)."""
    end = time.monotonic() + wait_s
    while True:
        h = u.FindWindowW(CLASS, TITLE)
        if h:
            return h
        if time.monotonic() >= end:
            return None
        sleep(STEP_S)


def front(u, h) -> str:
    """Bring it forward. Returns what happened: "background" (left where it is), "front", "flashed" (Windows didn't allow
    the focus change: its taskbar button flashes instead)."""
    if u.GetWindowLongPtrW(h, -20) & TOOL:
        return "background"
    if u.IsIconic(h):
        u.ShowWindow(h, SW_RESTORE)
    return "front" if u.SetForegroundWindow(h) else "flashed"


def on_second_start(u=None, mode: str | None = None, sleep=time.sleep) -> bool:
    """Called when another CartShelf already runs. True = this start should quit now; False = carry on (C)."""
    mode = mode or SECOND
    if mode == "allow" or (sys.platform != "win32" and u is None):
        return False
    try:
        u = u or _user32()
    except (AttributeError, OSError):
        return mode != "allow"
    if mode == "say":
        u.MessageBoxW(None, SAID, "CartShelf", 0x40 | 0x10000)          # information, in front
        return True
    h = first_window(u, sleep=sleep)
    log.info("CartShelf is already running: %s", front(u, h) if h else "its window wasn't found")
    return True
