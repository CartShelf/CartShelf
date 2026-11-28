"""PC: when the GPU needs a new renderer (owner's frozen window, 2026-11-23: after a change of the displays the GPU device was gone or cut off, SDL
went on "presenting" into nothing, and a window stood still while CartShelf ran on).

SDL 2.32 (read): its default renderer here is Direct3D 9. A lost device makes SDL_RenderPresent return in silence, a Reset that fails is only an
SDL error text, and pygame looks at neither. Direct3D 11 tells by SDL_RENDER_DEVICE_RESET. So App.reopen_display (pygame's set_mode makes a new
renderer in the SAME window) is asked for
  change   once, QUIET s after the last change of the displays: how many, the main one's size, the whole desktop, our own display's size, scale and
           graphics adapter; the PC slept; the screen was locked or a password box had it. Not while the mouse button is down (a dragged window)
  stall    a flip of STALL s with a display event within NEAR s of it (a change as above, mains / battery, render targets reset, another display
           under the window). A stall alone is only logged: a game starting does that too
  lost     RENDER_DEVICE_RESET at once; a renderer's own words in SDL's error text BAD_FRAMES flips in a row
Nothing is drawn, read back or waited for to find out. (Reading from the renderer: after a Reset that failed SDL's Direct3D 9 has no back buffer, and
its read would crash.) The third loss in TEN s: drawn by the CPU from then on (GDI: no device to lose). The handheld and Android never import this."""
from __future__ import annotations

import logging
import sys
import time

log = logging.getLogger("cartshelf")
STALL, NEAR, BAD_FRAMES = 0.4, 10.0, 5
QUIET = 1.0
AGAIN, AGAIN_CHANGE, AGAIN_STALL, TEN, TIMES = 30.0, 10.0, 60.0, 600.0, 3
BORN = 3.0                # a new renderer's first seconds: its own resize events and slow first flips say nothing
WORDS = ("Present", "Reset()", "BeginScene", "SwapChain", "device", "DEVICE", "CreateTexture", "LockRect", "UpdateTexture", "Direct3D", "D3D")


def bad_words(text: str) -> bool:
    return any(x in text for x in WORDS)


class GpuWatch:
    """One for each window opened with a GPU plan (App._gpu). `history`, `changes`: when it was reopened before, kept by the App."""

    def __init__(self, hwnd, history=None, changes=None, clock=time.monotonic, pc=None, full=False):
        self.clock = clock
        self.history = history if history is not None else []       # for a loss
        self.changes = changes if changes is not None else []       # because of a change
        self.pc = pc if pc is not None else Pc(hwnd, full)
        self.lost = self.changed = ""
        self.bad = 0
        self.stall_at = self.event_at = None
        self.born = clock()
        self.changed_at = 0.0
        self.state, self.next = self.pc.state(), clock() + 1.0

    def event(self, ev) -> None:
        import pygame
        if ev.type == pygame.RENDER_DEVICE_RESET:
            self.lost = "the GPU device was reset"
        elif ev.type in (pygame.RENDER_TARGETS_RESET, getattr(pygame, "WINDOWDISPLAYCHANGED", -1)):
            self._display_event(self.clock())

    def poll(self) -> None:
        """Once a second, also at rest."""
        now = self.clock()
        if now < self.next:
            return
        self.next = now + 1.0
        was, self.state = self.state, self.pc.state()
        if self.state["displays"] != was["displays"]:
            self._change(f"the displays changed: {was['displays']} -> {self.state['displays']}", now)
        elif self.state["slept"] - was["slept"] > 3:
            self._change("the PC slept", now)
        elif was["locked"] and not self.state["locked"]:
            self._change("the screen was locked", now)
        elif self.state["mains"] != was["mains"]:
            self._display_event(now)

    def _change(self, why: str, now: float) -> None:
        self.changed, self.changed_at = why, now
        self._display_event(now)

    def _display_event(self, now: float) -> None:
        if now - self.born < BORN:
            return
        self.event_at = now
        self._both(now)

    def _both(self, now: float) -> None:
        if self.stall_at is not None and self.event_at is not None and abs(self.stall_at - self.event_at) <= NEAR and not self.changed \
                and not (self.changes and now - self.changes[-1] < AGAIN_STALL):
            self.changed, self.changed_at = "a stalled frame with a display event", now

    def flipped(self, seconds: float, error: str) -> None:
        now = self.clock()
        if seconds >= STALL:
            log.info("gpu: a frame took %.0f ms to show", seconds * 1000)
            if now - self.born >= BORN:
                self.stall_at = now
                self._both(now)
        self.bad = self.bad + 1 if bad_words(error) else 0
        if self.bad >= BAD_FRAMES:
            self.lost = f"the renderer: {error[:80]}"

    def due(self) -> tuple:
        """(why a new renderer is needed now or "", is it a loss)."""
        now = self.clock()
        if not (self.lost or self.changed) or self.pc.away():
            return "", False
        if self.lost and not (self.history and now - self.history[-1] < AGAIN):
            return self.lost, True
        if self.changed and now - self.changed_at >= QUIET and not self.state["locked"] and not self.pc.held() \
                and not (self.changes and now - self.changes[-1] < AGAIN_CHANGE):
            return self.changed, False
        return "", False

    def give_up(self) -> bool:
        """Lost often lately: the CPU way from now on."""
        now = self.clock()
        self.history[:] = [t for t in self.history if now - t < TEN]
        return len(self.history) + 1 >= TIMES


class Pc:
    """A few cheap numbers of Windows, once a second (about 0.01 ms)."""

    def __init__(self, hwnd, full=False):           # full: CartShelf's own full screen (not the background mode, which windows always cover)
        self.full = full
        self.hwnd, self.u, self.seen, self.own = hwnd, None, None, ()
        self.last = {"displays": (), "slept": 0.0, "mains": None, "locked": False}
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes  # noqa: F401 - used as self.c.wintypes
            self.c, self.u, self.k = ctypes, ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
            P = ctypes.c_void_p
            for name in ("MonitorFromWindow", "OpenInputDesktop"):
                getattr(self.u, name).restype = P
            self.u.MonitorFromWindow.argtypes = [P, ctypes.c_ulong]
            self.u.OpenInputDesktop.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
            self.u.IsIconic.argtypes = self.u.CloseDesktop.argtypes = self.u.GetDpiForWindow.argtypes = [P]
            self.k.GetTickCount64.restype = ctypes.c_ulonglong

    def state(self) -> dict:
        if self.u is None:
            return dict(self.last)
        try:
            c = self.c
            size = tuple(self.u.GetSystemMetrics(i) for i in (80, 0, 1, 76, 77, 78, 79))      # how many, the main one's size, the whole desktop
            here = (size, self.u.MonitorFromWindow(self.hwnd, 2) if self.hwnd else None)
            if here != self.seen:
                self.seen, self.own = here, self._own(here[1])
            dpi = self.u.GetDpiForWindow(self.hwnd) if self.hwnd else 0
            awake = c.c_ulonglong()
            self.k.QueryUnbiasedInterruptTime(c.byref(awake))                                # without the time asleep
            power = (c.c_ubyte * 12)()
            self.k.GetSystemPowerStatus(power)
            desk = self.u.OpenInputDesktop(0, False, 0x100)                                  # refused while a lock or password screen has it
            if desk:
                self.u.CloseDesktop(desk)
            self.last = dict(displays=size + self.own + (dpi,), slept=self.k.GetTickCount64() / 1000 - awake.value / 1e7, mains=power[0], locked=not desk)
        except Exception:  # noqa: BLE001 - not known now: as before, not a change
            pass
        return dict(self.last)

    def _own(self, monitor) -> tuple:
        """Our window's display: its size, and the name of the graphics adapter it hangs on."""
        from . import desk_win as d
        if not monitor:
            return ()
        i = d._MON(size=self.c.sizeof(d._MON))
        self.u.GetMonitorInfoW.argtypes = [self.c.c_void_p, self.c.c_void_p]
        if not self.u.GetMonitorInfoW(monitor, self.c.byref(i)):
            return ()
        size = (i.rect.right - i.rect.left, i.rect.bottom - i.rect.top)
        n, dev = 0, d._DEV(size=self.c.sizeof(d._DEV))
        self.u.EnumDisplayDevicesW.argtypes = [self.c.c_wchar_p, self.c.c_ulong, self.c.c_void_p, self.c.c_ulong]
        while n < 32 and self.u.EnumDisplayDevicesW(None, n, self.c.byref(dev), 0):
            if dev.name == i.device:
                return size + (dev.string,)
            n += 1
        return size

    def away(self) -> bool:
        """Minimised, or full screen with another window in front: SDL would bring it back over that. It waits."""
        if self.u is None or not self.hwnd:
            return False
        try:
            c, w = self.c, self.c.wintypes
            if self.u.IsIconic(self.hwnd):
                return True
            if not self.full:
                return False
            self.u.GetForegroundWindow.restype = c.c_void_p
            if self.u.GetForegroundWindow() == self.hwnd:
                return False
            from . import desk_win as d
            r, i = w.RECT(), d._MON(size=c.sizeof(d._MON))
            self.u.GetWindowRect.argtypes = self.u.GetMonitorInfoW.argtypes = [c.c_void_p, c.c_void_p]
            self.u.GetWindowRect(self.hwnd, c.byref(r))
            self.u.GetMonitorInfoW(self.u.MonitorFromWindow(self.hwnd, 2), c.byref(i))
            return (r.left, r.top, r.right, r.bottom) == (i.rect.left, i.rect.top, i.rect.right, i.rect.bottom)
        except Exception:  # noqa: BLE001
            return False

    def held(self) -> bool:
        return self.u is not None and bool(self.u.GetAsyncKeyState(1) & 0x8000)
