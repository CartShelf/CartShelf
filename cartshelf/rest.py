"""Rest mode: a still handheld screen nobody touches costs almost nothing (2026-12-10).

Why: the gift SPs sat at a still menu at 35-47 % CPU (screen off, nobody there) and ran warmer into every game. The loop
still woke 15 times a second: the selected cart's bob drew the whole shelf each time, the prefetch ran every frame (1-82 ms at
480 MHz in SP 2's perf.log), and the redraw module's safety probe drew a full frame every second.

What it does, on the handheld build only (the PC and Android keep their own idle rates):
- REST_S (30 s) after the last press (any event, a game's return), App.at_rest turns on: the bob stops (the cart settles, one frame),
  a video snap stops (its still label stays), and while nothing else moves or fades the loop wakes REST_FPS times a second.
  Anything that moves (a toast, an effect, a level card, the shelf name, a search caret, a loading screen) keeps its own rate.
- A press ends it at once: the wait looks for it every POLL_REST_S, so the first frame comes as quickly as ever.
- The level card (volume / brightness keys are read by osd.LevelWatcher, not as pygame events) wakes the wait itself (wake()).
- The cart prefetch stops PREFETCH_S after the last press (everything near is ready by then; it can't spin all night).
- The redraw module's safety probe waits up to PROBE_MAX s between looks while resting (1 s otherwise), and its state read
  (~380 values, ~40 ms at 480 MHz) runs every READ_S; the clock / battery / status / screen values are still compared every wake.
- A game CartShelf didn't start (an SSH test run, a script) holds the screen: CartShelf rests at once and its video snap stops, so
  no preview ffmpeg (~29 MB) and no prefetch run beside the game (SP 2, 2026-12-10: ffmpeg beside a big port broke its memory margin).
  Looked for every FOREIGN_EVERY s on the device (foreign_game: a process outside CartShelf's own tree with a game path).
- On every still screen (resting or not), the wait for a press sleeps between looks (wait_for_event): pygame.event.wait(timeout)
  looks for events every millisecond (pygame's own loop around SDL_PumpEvents + SDL_Delay(1)), ~1,000 pumps a second, the "wait"
  that cost real CPU on the SP. Now ~125 a second (50 resting); a press is seen within POLL_S (8 ms, under one 60 Hz frame).
"""
from __future__ import annotations

import os
from pathlib import Path
import threading
import time

REST_S = 30.0        # seconds without a press before the screen rests (= idle heat's IDLE_STILL_S, owner's "Stop when idle" 2026-12-08)
REST_FPS = 2         # loop wakes a second while resting and nothing moves
PREFETCH_S = 60.0    # seconds after the last press the cart prefetch keeps going
PROBE_MAX = 10.0     # redraw's safety probe: the longest gap while resting
READ_S = 10.0        # redraw: while resting, the whole state read (values) at most this often; the cheap extras every wake
                     # (r5: was 2 s; SP 3 perf.log 2026-12-10: each read 35-45 ms at 480 MHz, 15 of 60 resting wakes slow)
POLL_S = 0.008       # a still screen looks for a press this often (see wait_for_event) ...
POLL_REST_S = 0.04   # ... and while resting (r5: was 0.02; only the press that ends the rest waits for it)
FOREIGN_EVERY = 5.0  # seconds between looks for a game CartShelf didn't start (device only)
FOREIGN_FULL = 60.0  # ... and between looks that read every process again (the others read only new ones)
GAME_PATHS = ("/userdata/roms/",)    # a process with one of these in its command line is a game (emulatorlauncher -rom, a port's .sh)
OWN_APP = str(Path(__file__).resolve().parent.parent) + os.sep   # CartShelf's own folder: a Port install lives under roms/ports/,
# and its helpers (device/knulli/wifi-wake.sh ...) are no game (RG35XX SP test 2026-12-15: "a game outside CartShelf" after every start)

_WAKE = [None]       # (no longer posted: kept so drop_wakes stays harmless)
_WOKEN = threading.Event()   # wake() sets it; wait_for_event ends on it


def applies(app) -> bool:
    """The handheld build (no mouse / touch pointer)."""
    return getattr(app, "build", "lite") == "lite" and getattr(app, "pointer", None) is None


def idle_s(app, now: float | None = None) -> float:
    """Seconds since the last press / event (0 when unknown)."""
    last = getattr(app, "last_press", None)
    if last is None:
        return 0.0
    now = time.monotonic() if now is None else now
    return max(0.0, now - last)


def resting(app, now: float | None = None) -> bool:
    return applies(app) and idle_s(app, now) >= (getattr(app, "rest_s", None) or REST_S)   # (heat_guard.py: sooner when warm)


def rest_fps(app) -> int:
    """A resting screen's wakes a second (heat_guard.py: fewer when warm)."""
    return getattr(app, "rest_fps", None) or REST_FPS


def prefetch_allowed(app, now: float | None = None) -> bool:
    return not applies(app) or idle_s(app, now) < PREFETCH_S


def bob_t(app) -> float:
    """The clock the selected cart's bob follows: frozen at its rest (offset 0) while resting."""
    return 0.0 if getattr(app, "at_rest", False) else app.t


def wait_for_event(seconds: float, poll: float = POLL_S, clock=time.monotonic, sleep=time.sleep, inputs=None) -> None:
    """Until an event is queued or `seconds` pass, sleeping `poll` between looks (the events stay queued for the caller).
    `inputs` (an InputWait, resting on the device): the sleeps between looks end at once when an input device has something,
    and last up to the whole wait otherwise, so a resting screen doesn't wake 25 times a second to look (2026-12-17)."""
    import pygame
    end = clock() + seconds
    blocking = inputs is not None and inputs.ok()
    if blocking:
        sleep, poll = inputs.sleep, seconds
    while not pygame.event.peek():
        if _WOKEN.is_set():                 # wake() from another thread (the level card): draw now
            _WOKEN.clear()
            return
        left = end - clock()
        if left <= 0:
            return
        sleep(min(poll, left))


def foreign_game(proc: str = "/proc", me: int | None = None, paths=GAME_PATHS, seen: dict | None = None, own: str = OWN_APP):
    """The command line (shortened) of a running game that isn't CartShelf's own (not this process, not its children, e.g. the
    video snap's ffmpeg reading a clip under /userdata/roms), or None. ~one small read per process; never raises.
    `seen` (App keeps one): pid -> False for a process already found not to be a game, so each look reads only the processes
    started since the last one (r5: SP 3 perf.log 2026-12-10, reading every process's command line was 58-79 ms at 792 MHz,
    every 5 s). Pids that are gone are dropped from it."""
    me = os.getpid() if me is None else me
    try:
        pids = [d for d in os.listdir(proc) if d.isdigit() and int(d) != me]
    except OSError:
        return None
    if seen is not None:
        for gone in set(seen) - set(pids):
            del seen[gone]
    ours = None
    for d in pids:
        if seen is not None and d in seen:
            continue
        try:
            with open(os.path.join(proc, d, "cmdline"), "rb") as f:
                args = f.read(4096).decode("utf-8", "replace").split("\0")
        except OSError:
            continue
        argv = " ".join(args)
        if not is_game(args, paths) or (own and own in argv):
            if seen is not None:
                seen[d] = False
            continue
        if ours is None:
            ours = _ancestors(proc, me)  # what started CartShelf (PortMaster's roms/ports/CartShelf.sh) is no game
        ppid = _ppid(proc, int(d))
        if ppid is None or ppid == me or int(d) in ours:
            continue                   # ours (the video snap's ffmpeg, a device job; the script that started CartShelf): looked at again
        return argv.strip()[:120]
    return None


INTERPRETERS = ("sh", "bash", "ash", "dash", "busybox", "python", "python3")


def is_game(args, paths=GAME_PATHS) -> bool:
    """A game's command line: emulatorlauncher (argv[0] or its interpreter's script), a program under a game path, or a shell / Python
    running a script under one (a port's .sh). Not a program that only names a game path as an argument: a test's key helper
    (python3 -I -S .../cartshelf-operator/seq.py ... /userdata/roms/..., SP 1 2026-12-10, counted as a game and made CartShelf
    rest), ffmpeg reading a video snap, a copy."""
    args = [a for a in args if a]
    if not args:
        return False
    if any("emulatorlauncher" in a for a in args[:2]):
        return True
    if any(args[0].startswith(p) for p in paths):
        return True
    name = os.path.basename(args[0])
    if name.rstrip("0123456789.") not in INTERPRETERS:
        return False
    script = next((a for a in args[1:] if not a.startswith("-")), "")
    return any(script.startswith(p) for p in paths)


def _ppid(proc: str, pid: int):
    try:
        with open(os.path.join(proc, str(pid), "stat"), encoding="utf-8", errors="replace") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return None


def _ancestors(proc: str, pid: int) -> set:
    out: set = set()
    p = _ppid(proc, pid)
    while p and p not in out and len(out) < 64:
        out.add(p)
        p = _ppid(proc, p)
    return out


def wake_type():
    if _WAKE[0] is None:
        import pygame
        _WAKE[0] = pygame.event.custom_type()
    return _WAKE[0]


class InputWait:
    """The resting wait's sleep, blocked on the input devices (2026-12-17, the still-menu work cut with the heat guard).

    Polling (look, sleep POLL_REST_S, look ...) woke CartShelf 25 times a second while nobody touched the handheld; each look pumps
    SDL's events. Here the sleep is a select() on CartShelf's own read-only copies of /dev/input/event* (evdev gives every reader
    its own copy: SDL's events are not taken) and on a pipe wake() writes to, with the whole time left as its timeout. A press, a
    volume key, the lid: the sleep ends at once and SDL's look finds the press. Our copies are read empty each time so they never
    stay readable. A device that sends a stream (a sensor) can't make this spin: two looks are always at least `gap` apart, the
    old polling rate. Devices are listed again every RESCAN_S (a pad plugged in). Device only (`folder` must exist); any error and
    the old polling sleep is used for the rest of the run."""

    RESCAN_S = 10.0

    def __init__(self, folder: str = "/dev/input", gap: float = POLL_REST_S, clock=time.monotonic):
        self.folder, self.gap, self.clock = folder, gap, clock
        self.fds: dict = {}          # path -> fd
        self.listed = float("-inf")
        self.last = float("-inf")
        self.broken = not os.path.isdir(folder)
        if not self.broken:
            try:
                _pipe()                      # made before the first wait: a wake() from then on always reaches select()
            except OSError:
                self.broken = True

    def ok(self) -> bool:
        return not self.broken

    def _list(self) -> None:
        now = self.clock()
        if now - self.listed < self.RESCAN_S:
            return
        self.listed = now
        try:
            names = {os.path.join(self.folder, n) for n in os.listdir(self.folder) if n.startswith("event")}
        except OSError:
            names = set()
        for path in set(self.fds) - names:
            self._close(path)
        for path in sorted(names - set(self.fds)):
            try:
                self.fds[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
            except OSError:
                continue

    def _close(self, path) -> None:
        fd = self.fds.pop(path, None)
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass

    def _drain(self, fd) -> bool:
        """Read our copy empty; False when the device is gone."""
        try:
            while os.read(fd, 4096):
                pass
        except BlockingIOError:
            return True
        except OSError:
            return False
        return False                 # (end of file: gone)

    def sleep(self, seconds: float) -> None:
        import select
        try:
            gap = self.gap - (self.clock() - self.last)
            if gap > 0:                       # never two looks closer than the old polling rate
                time.sleep(min(gap, seconds))
                seconds -= gap
            self.last = self.clock()
            if seconds <= 0:
                return
            self._list()
            ready, _, _ = select.select(list(self.fds.values()) + [_pipe()[0]], [], [], seconds)
            for fd in ready:
                if fd == _pipe()[0]:
                    _drain_pipe()
                    continue
                if not self._drain(fd):
                    self._close(next((p for p, f in self.fds.items() if f == fd), None))
        except (OSError, ValueError) as exc:
            self.broken = True
            for path in list(self.fds):
                self._close(path)
            import logging
            logging.getLogger(__name__).warning("resting wait: back to polling (%s)", exc)
            time.sleep(min(seconds, self.gap) if seconds > 0 else 0)


_PIPE: list = []


def _pipe() -> tuple:
    """(read fd, write fd) of wake()'s pipe, made once, both non-blocking."""
    if not _PIPE:
        r, w = os.pipe()
        os.set_blocking(r, False)
        os.set_blocking(w, False)
        _PIPE.append((r, w))
    return _PIPE[0]


def _drain_pipe() -> None:
    try:
        while os.read(_pipe()[0], 64):
            pass
    except OSError:
        pass


def wake() -> None:
    """From any thread: end the main loop's wait now (something will need drawing). Never raises.
    Only a flag, no pygame call: posting a pygame event from the level-card thread while the main thread drew a video
    frame segfaulted CartShelf on SP 2 (2026-12-11 10:46, volume down during a shelf video; fault.log)."""
    _WOKEN.set()
    if _PIPE:                                 # a resting wait blocked in InputWait.sleep: end it now
        try:
            os.write(_PIPE[0][1], b"w")
        except OSError:                       # (full: a wake is already waiting to be seen)
            pass


def drop_wakes(events: list) -> list:
    """The events without wake()'s own (it only ended the wait; what it was for draws by itself)."""
    t = _WAKE[0]
    return events if t is None else [e for e in events if e.type != t]
