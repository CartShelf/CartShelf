"""PC: the emulator game CartShelf started and did not wait for (owner, 2026-11-23). CartShelf stays open and rests behind it
(pause.py); it never closes an emulator. Only our own process is known: a wrapper that hands over ends early, as it always did."""
from __future__ import annotations

import subprocess
import sys
import threading
import time

from .. import awake


class Playing:
    secs = None                              # how long it ran, without the time the PC slept; set when it has ended

    def __init__(self, game, proc):
        self.game, self.proc, self.started, self.ended, self.code = game, proc, time.time(), None, None
        self.seen, self.drawn = None, 0.0               # slot_show.py: since when its disc turns
        self.awake = awake.now()
        threading.Thread(target=self._wait, daemon=True).start()

    def _wait(self):
        code = self.proc.wait()
        self.secs = awake.since(self.awake)
        self.code, self.ended = code, time.time()      # ended last: it says "done"


def start(cmd, game, env):
    """(Playing, "") or (None, why not)."""
    try:
        cwd = getattr(cmd, "cwd", None)
        return Playing(game, subprocess.Popen(list(cmd), env=env, **({"cwd": cwd} if cwd else {}))), ""
    except FileNotFoundError:
        return None, f"{cmd[0]} not found"
    except OSError as exc:
        return None, str(exc)


def windows_of(pid) -> list:
    """That process's visible top-level windows without an owner."""
    import ctypes
    from ctypes import wintypes as w
    u, out = ctypes.WinDLL("user32"), []
    u.GetWindow.restype = ctypes.c_void_p
    u.GetWindow.argtypes = [ctypes.c_void_p, w.UINT]

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(h, _):
        p = w.DWORD()
        u.GetWindowThreadProcessId(w.HWND(h), ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(w.HWND(h)) and not u.GetWindow(h, 4):
            out.append(h)
        return True
    u.EnumWindows(each, 0)
    return out


def back(playing):
    """Bring the game's window to the front: True, False (Windows only flashes it) or None (there is none, or it is closing)."""
    if sys.platform != "win32" or playing.ended is not None:
        return None
    import ctypes
    from ctypes import wintypes as w
    found = windows_of(playing.proc.pid)
    if not found:
        return None
    u, h = ctypes.WinDLL("user32"), w.HWND(found[0])
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    return bool(u.SetForegroundWindow(h))
