"""PC: when CartShelf may rest (owner, 2026-11-23). Windows only; the handheld and Android never import this.

Setting "pause_when" ("Pause CartShelf"):
  hidden     (default) minimised, on another virtual desktop, or every pixel behind other windows (a full-screen game too)
  unfocused  also whenever another app is in front, even if CartShelf can be seen (the last picture stays)
  never

Careful on purpose: it only says "hidden" when sure. With the keyboard focus it never pauses, except minimised. See-through
windows (overlays), cut-out windows and windows of another shape never count as covering. One visible corner on any monitor
= not hidden. Any error = not paused. Only window positions and styles are read: no titles, no contents, no other process.
"""
from __future__ import annotations

import sys
import time

MODES = ("hidden", "unfocused", "never")
CHECK = 0.5          # seconds between looks while running (a look is a few dozen quick calls)
PAD_EVERY = 30.0     # seconds between two words to Windows that a controller is in use
STICK = 0.6          # as far as a stick counts as pushed (inputs.AXIS_ON)
WAKE = 1.0           # seconds between looks while paused; any event (focus, restore, a click) ends the wait at once


def mode_of(cfg) -> str:
    mode = getattr(cfg, "pause_when", "hidden")
    return mode if mode in MODES else "hidden"


def subtract(rect, cut) -> list:
    """`rect` minus `cut`: what is left, as rects (left, top, right, bottom)."""
    l, t, r, b = rect
    cl, ct, cr, cb = max(l, cut[0]), max(t, cut[1]), min(r, cut[2]), min(b, cut[3])
    if cl >= cr or ct >= cb:
        return [rect]
    out = [(l, t, r, ct), (l, cb, r, b), (l, ct, cl, cb), (cr, ct, r, cb)]
    return [p for p in out if p[0] < p[2] and p[1] < p[3]]


def covered(rect, above) -> bool:
    """Nothing of `rect` is left when the rects `above` it are taken away."""
    left = [rect]
    for cut in above:
        left = [p for piece in left for p in subtract(piece, cut)]
        if not left:
            return True
        if len(left) > 200:          # a mosaic of windows: not worth it
            return False
    return False


def decide(mode: str, *, minimised: bool, cloaked: bool, focused: bool, hidden: bool) -> bool:
    if mode == "never":
        return False
    if minimised:
        return True
    if focused:
        return False
    return cloaked or mode == "unfocused" or hidden


class _Win32:
    """The few read-only Windows calls."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w = ctypes, w
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.g = ctypes.WinDLL("gdi32")
        self.d = ctypes.WinDLL("dwmapi")
        P = ctypes.c_void_p
        for name in ("GetForegroundWindow", "GetWindow"):
            getattr(self.u, name).restype = P
        self.u.GetWindow.argtypes = [P, w.UINT]
        for name in ("IsIconic", "IsWindowVisible"):
            getattr(self.u, name).argtypes = [P]
        self.u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        self.u.GetWindowLongPtrW.argtypes = [P, ctypes.c_int]
        self.u.GetWindowRgnBox.argtypes = [P, P]
        self.u.GetWindowRect.argtypes = [P, P]
        self.d.DwmGetWindowAttribute.argtypes = [P, w.DWORD, P, w.DWORD]

    def foreground(self):
        return self.u.GetForegroundWindow()

    def minimised(self, h) -> bool:
        return bool(self.u.IsIconic(h))

    def cloaked(self, h) -> bool:
        v = self.w.DWORD(0)
        return self.d.DwmGetWindowAttribute(h, 14, self.c.byref(v), 4) == 0 and v.value != 0

    def rect(self, h):
        """What is really drawn (without the invisible resize borders), or None."""
        r = self.w.RECT()
        if self.d.DwmGetWindowAttribute(h, 9, self.c.byref(r), self.c.sizeof(r)) != 0:
            if not self.u.GetWindowRect(h, self.c.byref(r)):
                return None
        return (r.left, r.top, r.right, r.bottom) if r.left < r.right and r.top < r.bottom else None

    def solid(self, h) -> bool:
        ex = self.u.GetWindowLongPtrW(h, -20)
        if ex & (0x80000 | 0x20):                     # layered / click-through: may be see-through
            return False
        if ex & 0x200000 and ex & 0x8:                # composed and always on top: overlays
            return False
        r = self.w.RECT()
        return self.u.GetWindowRgnBox(h, self.c.byref(r)) == 0      # 0: no region, a plain rectangle

    def above(self, h):
        """Windows in front of `h`, nearest first."""
        n, p = 0, self.u.GetWindow(h, 3)
        while p and n < 3000:
            yield p
            n, p = n + 1, self.u.GetWindow(p, 3)

    def visible(self, h) -> bool:
        return bool(self.u.IsWindowVisible(h))


def hidden(api, hwnd) -> bool:
    mine = api.rect(hwnd)
    if mine is None:
        return False
    cuts = []
    for h in api.above(hwnd):
        if api.visible(h) and not api.minimised(h) and not api.cloaked(h) and api.solid(h):
            r = api.rect(h)
            if r is not None:
                cuts.append(r)
    return covered(mine, cuts)


class Watch:
    """`paused(now)`: cheap, looks at most every CHECK / WAKE seconds; `look_now()` after a window event."""

    def __init__(self, cfg, hwnd, api=None):
        self.cfg, self.hwnd, self.state, self.next = cfg, hwnd, False, 0.0
        self.game = lambda: False        # a game of ours runs: rest whenever another app is in front
        try:
            self.api = api if api is not None else (_Win32() if sys.platform == "win32" else None)
        except Exception:  # noqa: BLE001 - no pausing then
            self.api = None

    def look_now(self) -> None:
        self.next = 0.0

    def paused(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        if self.api is None or (mode_of(self.cfg) == "never" and not self.game()):
            self.state = False
            return False
        if now >= self.next:
            try:
                self.state = self._look()
            except Exception:  # noqa: BLE001
                self.state = False
            self.next = now + (WAKE if self.state else CHECK)
        return self.state

    def _look(self) -> bool:
        hwnd = self.hwnd() if callable(self.hwnd) else self.hwnd
        if not hwnd:
            return False
        mode, api = "unfocused" if self.game() else mode_of(self.cfg), self.api
        minimised, focused = api.minimised(hwnd), api.foreground() == hwnd
        sure = mode == "hidden" and not minimised and not focused
        return decide(mode, minimised=minimised, focused=focused, cloaked=sure and api.cloaked(hwnd),
                      hidden=sure and hidden(api, hwnd))


class Nap:
    """App.step's one gate (PC only; headless runs, the handheld and Android have none). While paused: no update, no
    drawing, no clip, no prefetch; only waiting for events, WAKE s at a time. Scans and downloads go on in their threads;
    their results are applied on the first frame back. Nothing is cleared, so that frame is a normal one."""

    def __init__(self, app, watch: Watch | None = None):
        self.app = app
        self.watch = watch if watch is not None else Watch(app.cfg, window_handle)
        self.watch.game = lambda: app.playing is not None and app.playing.ended is None
        self.since = None            # when the pause began (monotonic), None = running
        self.pads = PadUse()

    def step(self):
        """None: paused, this step is over. A list: go on, with these events first ([] = wait for events as always)."""
        import pygame
        from .. import rest
        app, now = self.app, time.monotonic()
        if app.back is not None:
            app.back.tick(now)
            if not app.running:
                return []
        rests = self._rests(now)
        if not rests:
            if self.since is not None:
                self._wake(now)
            return []
        if self.since is None:
            self._sleep(now)
        if app.back is not None and app.back.on:
            app.back.napping(now)
        if getattr(app, "gpu_watch", None) is not None:
            app.gpu_watch.poll()         # (a new renderer waits for the first frame)
        try:
            ev = pygame.event.wait(int(WAKE * 1000))
        except (SystemError, KeyError):                # (a controller went away that isn't open: rest.take_events)
            ev = rest.controller_gone()
        if ev.type == pygame.NOEVENT:
            return None
        events = [ev] + rest.take_events()
        self.pads.look(events, now)      # (behind a game they reach us as ever; nothing is asked for)
        if any(looks(pygame, e) for e in events):
            self.watch.look_now()
        now = time.monotonic()
        if app.back is not None and app.back.on:
            app.back.tick(now)
            app.back.keys(events)
            rests = self._rests(now)
        else:
            rests = self.watch.paused(now)
        if not rests:
            self._wake(now)
            return events            # nothing lost: the press or click that brought it back counts
        for ev in events:
            if ev.type == pygame.QUIT:
                app.running = False
            elif ev.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
                app.input.open_joysticks()
            elif ev.type == getattr(pygame, "WINDOWEXPOSED", -1):
                app.present()        # "unfocused" mode: the still picture again, not a new one
        return None                  # anything else isn't for a window nobody is using

    def _rests(self, now: float) -> bool:
        app = self.app
        if app.back is not None and app.back.on:           # the background mode: whenever it can't be used (owner, 2026-11-23)
            return not (app.back.awake(now) or app.pending or app.loading or app.wizard)
        return not busy(app) and self.watch.paused(now)

    def _sleep(self, now: float) -> None:
        app, self.since = self.app, now
        app.stop_video()
        app.renderer.art.paused = True
        if app.levels:
            app.levels.paused = True
        app.perf.flush()

    def _wake(self, now: float) -> None:
        app, away, self.since = self.app, now - self.since, None
        app.renderer.art.paused = False
        if app.levels:
            app.levels.paused = False
        # nothing counts as held from before: the releases went elsewhere, and a tap must not fire now (a favourite,
        # a sort, the menu) nor a press go on as a drag or a long-press
        app.input.reset()
        if app.playing is not None:                        # back from its game: the press that left it isn't for us
            app.pad_quiet = time.monotonic() + 0.5
        app._select_at = app._r_at = None
        app.start_hold = type(app.start_hold)()
        if app.pointer is not None:
            app.pointer.down = app.pointer.hover = None
            app.pointer.hover_armed = False
        for clock in ("last_input", "since", "started"):   # the screensaver's clocks stood still too
            setattr(app.saver, clock, getattr(app.saver, clock) + away)
        if app.toast:
            app.toast = (app.toast[0], app.toast[1] + away)
        app._rest = (None, 0.0)                            # a clip starts after its usual rest
        app._last_frame = time.perf_counter()              # one ordinary frame, no jump
        app.perf.skip()
        if app.back is not None:
            app.back.woke()


def let_go() -> None:
    """Windows' own times decide when the screens go off and the PC sleeps (owner, 2026-11-25: "respect the users window sleep settings"). SDL holds both
    off from its start: called after every opening of the display."""
    import pygame
    try:
        pygame.display.set_allow_screensaver(True)
    except (AttributeError, pygame.error):
        pass


def in_use() -> None:
    """One moment of use, as a key press is for Windows: its times begin anew. Nothing is held (no ES_CONTINUOUS)."""
    import ctypes
    try:
        ctypes.WinDLL("kernel32").SetThreadExecutionState(ctypes.c_uint(0x1 | 0x2))        # ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
    except (OSError, AttributeError):
        pass


class PadUse:
    """A controller is no use for Windows: a press CartShelf itself sees says so for it, at most every PAD_EVERY s. A press, a direction or a stick's push
    counts when it begins; a stick that drifts, trembles or is leant on says nothing more, nor does plugging one in."""

    def __init__(self):
        self.pushed, self.said = set(), None

    def _begins(self, ev) -> bool:
        import pygame
        t = ev.type
        if t in (pygame.JOYBUTTONDOWN, getattr(pygame, "CONTROLLERBUTTONDOWN", -1)):
            return True
        pad = getattr(ev, "instance_id", getattr(ev, "joy", 0))
        if t == pygame.JOYHATMOTION:
            key, on = ("hat", pad, getattr(ev, "hat", 0)), any(ev.value)
        elif t == pygame.JOYAXISMOTION:
            key, on = ("stick", pad, ev.axis), abs(ev.value) >= STICK
            if not on and abs(ev.value) > 0.35:
                return False                          # (inputs.AXIS_OFF: not let go yet)
            if key not in self.pushed and ("seen", *key[1:]) not in self.pushed:
                self.pushed.add(("seen", *key[1:]))   # its first word is where it rests (a trigger: -1), not a push
                if on:
                    self.pushed.add(key)
                return False
        else:
            return False
        if not on:
            self.pushed.discard(key)
            return False
        new = key not in self.pushed
        self.pushed.add(key)
        return new

    def look(self, events, now: float) -> None:
        import pygame
        if any(e.type == pygame.JOYDEVICEREMOVED for e in events):
            self.pushed.clear()
        if any([self._begins(e) for e in events]) and (self.said is None or now - self.said >= PAD_EVERY):
            self.said = now
            in_use()


def looks(pygame, ev) -> bool:
    """Events worth a look at the windows: the window's own, a key, a click, a tap. Not motion or pads."""
    return (ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.FINGERDOWN, pygame.ACTIVEEVENT)
            or pygame.event.event_name(ev.type).lower().startswith("window"))


def busy(app) -> bool:
    """Never pause in the middle of these. (Not app.playing: CartShelf rests behind a game that it did not wait for.)"""
    return bool(app.pending or app.loading or app.scanning is not None or app.wizard or app.entry
                or app._bg is not None or getattr(app, "game_running", False)
                or getattr(app, "kiosk_screen", None) or getattr(app, "combo_entry", None))


def window_handle():
    import pygame
    return pygame.display.get_wm_info().get("window") if pygame.display.get_init() else None


def start(app):
    """The Nap for this app, or None (not Windows, no real window)."""
    if sys.platform != "win32":
        return None
    nap = Nap(app)
    return nap if nap.watch.api is not None else None
