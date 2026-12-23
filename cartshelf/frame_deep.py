"""`frames deep`: what a slow frame really spent its time on, beside frame_times' parts (2026-12-22: a shelf scrolled 10-20 s after a game
is slower, and neither the clock nor the library's picture preparation explains it). For tests only; nothing here runs while it is off.

More columns per frame (COLUMNS), after frame_times' own:
  index, cam       the picked game and where the shelf is between two: the same place slow in every run, or the same moment?
  cpu_ms           processor time of the drawing thread in the frame's work (without "wait")
  runq_ms          ready to run, but another program or thread had the core (Linux: schedstat)
  gc_ms            the garbage collector
  cpu_parts        processor ms per part, "covers 9.1 flip 0.6"; a part's clock time less this = it waited (Python's lock, the card, the screen)
  calls            costly calls on the drawing thread, "turn 2x 8.4": count and ms (one inside another is in both)
  counts           carts read / taken / stood in / fitted; "built:<what>" for each cart drawn in the frame, not by a label thread
                   (printed = no picture, photo, cover = a picture for our cart's label)
  threads          processor ms of CartShelf's other threads during the frame, "art-prep 6.2", from 0.3 ms
  doing            slow frames (SLOW_MS): where those threads were when it ended
  others           cores used by every other program, over the last OTHERS_S
Turned on by the remote command, or by the file NEXT before a game: then the CartShelf that comes back after it records from its first frame.
"""
from __future__ import annotations

import os
import sys
import threading
import time

COLUMNS = ("index", "cam", "cpu_ms", "runq_ms", "gc_ms", "cpu_parts", "calls", "counts", "threads", "doing", "others")
CSV = "/tmp/cartshelf_deep.csv"
NEXT = "/tmp/cartshelf_frames_deep"
SLOW_MS = 25.0
OTHERS_S = 0.5


class Deep:
    def __init__(self):
        self.main = threading.get_ident()
        self.cpu_at = self.wait_cpu = 0.0
        self.parts: dict = {}
        self.calls: dict = {}
        self.clocks: dict = {}               # thread ident -> (its clock, seconds at the last look)
        self.sched = f"/proc/self/task/{threading.get_native_id()}/schedstat"
        self.runq = self.gc = 0.0
        self.built: list = []
        self.others, self._others_at, self._stat = "", 0.0, None
        self._undo: list = []
        self._gc_at = None

    # -- a frame -----------------------------------------------------------------------------------------------------------
    def begin(self) -> None:
        self.parts, self.calls, self.gc, self.built = {}, {}, 0.0, []
        self.cpu_at = time.thread_time()

    def cut(self, name: str) -> None:
        now = time.thread_time()
        self.parts[name] = self.parts.get(name, 0.0) + (now - self.cpu_at) * 1000
        if name == "wait":                   # the frame's work starts here: the others are counted from now too
            self.runq = self._runq()
            self._threads()
        self.cpu_at = time.thread_time()

    def row(self, app, work_ms: float) -> list:
        busy = self._threads()
        names = {t.ident: t.name for t in threading.enumerate()}
        busy = sorted(((ms, i) for i, ms in busy.items() if ms >= 0.3), reverse=True)
        doing = ""
        if work_ms >= SLOW_MS and busy:
            stacks = sys._current_frames()
            doing = "; ".join(f"{names.get(i, '?')}: {_where(stacks.get(i))}" for _, i in busy[:4])
        cpu = sum(ms for p, ms in self.parts.items() if p != "wait")
        return [getattr(app, "index", ""), round(getattr(app, "cam", 0.0), 2), round(cpu, 2), round(self._runq() - self.runq, 2),
                round(self.gc, 2), " ".join(f"{p} {ms:.1f}" for p, ms in self.parts.items() if ms >= 0.3 and p != "wait"),
                " ".join(f"{n} {c}x {ms:.1f}" for n, (c, ms) in self.calls.items() if ms >= 0.2), " ".join(self.built + _counts(app)),
                " ".join(f"{names.get(i, '?')} {ms:.1f}" for ms, i in busy), doing, self._others()]

    def _runq(self) -> float:
        try:
            with open(self.sched, encoding="ascii") as f:
                return int(f.read().split()[1]) / 1e6
        except (OSError, ValueError, IndexError):
            return 0.0

    def _threads(self) -> dict:
        """{ident: processor ms since the last look} of the other Python threads (their own clocks: exact, /proc's step is 10 ms)."""
        out, now = {}, {}
        for t in threading.enumerate():
            i = t.ident
            if i is None or i == self.main:
                continue
            try:
                clock = self.clocks[i][0] if i in self.clocks else time.pthread_getcpuclockid(i)
                at = time.clock_gettime(clock)
            except (OSError, AttributeError, OverflowError):      # (just ended, or not known on this system)
                continue
            now[i] = (clock, at)
            if i in self.clocks:
                out[i] = (at - self.clocks[i][1]) * 1000
        self.clocks = now
        return out

    def _others(self):
        now = time.monotonic()
        if now - self._others_at < OTHERS_S:
            return self.others
        try:
            with open("/proc/stat", encoding="ascii") as f:
                v = [int(x) for x in f.readline().split()[1:9]]
            total = (v[0] + v[1] + v[2] + v[5] + v[6] + v[7]) / os.sysconf("SC_CLK_TCK") - time.process_time()
        except (OSError, ValueError, IndexError, AttributeError):
            return ""
        if self._stat is not None:
            self.others = round(max(0.0, total - self._stat) / (now - self._others_at), 2)
        self._stat, self._others_at = total, now
        return self.others

    # -- the costly calls, wrapped only while it is on ---------------------------------------------------------------------
    def wrap_all(self) -> None:
        import gc
        import pygame
        from . import art, gpu_carts, gpu_layers, tilt3d
        for owner, name, word in ((tilt3d, "_turn", "turn"), (art, "render_media", "cart"), (art, "_at_rest", "size"), (art, "text", "text"),
                                  (pygame.transform, "smoothscale", "smooth"), (pygame.transform, "scale", "scale"), (pygame.image, "load", "load"),
                                  (art.ArtCache, "_label_args", "which-art"), (art.ArtCache, "look_ahead", "look-ahead"),
                                  (gpu_carts.GpuCarts, "_upload", "upload"), (gpu_carts.GpuCarts, "_draw_cart", "gpu-cart"), (gpu_layers, "play", "layers")):
            self._wrap(owner, name, word)
        self._wrap_base(art.ArtCache)
        gc.callbacks.append(self._gc_cb)

    def _wrap_base(self, owner) -> None:
        real, deep = owner._base, self

        def base(cache, game):
            before = cache.built_last
            surf = real(cache, game)
            if cache.built_last > before and threading.get_ident() == deep.main:
                args = cache._label_args(game)
                kind = "printed" if args is None else args[4] if args[4] in ("photo", "plain") else "cover"
                deep.built.append(f"built:{kind}")
            return surf
        self._undo.append((owner, "_base", real))
        owner._base = base

    def _wrap(self, owner, name: str, word: str) -> None:
        real = getattr(owner, name, None)
        if real is None:
            return
        deep = self

        def timed(*a, **k):
            if threading.get_ident() != deep.main:
                return real(*a, **k)
            t = time.perf_counter()
            try:
                return real(*a, **k)
            finally:
                n, ms = deep.calls.get(word, (0, 0.0))
                deep.calls[word] = (n + 1, ms + (time.perf_counter() - t) * 1000)
        timed.__wrapped__ = real                 # (cart_store.code_sig: the same drawing code, recorder on or off)
        self._undo.append((owner, name, real))
        setattr(owner, name, timed)

    def _gc_cb(self, phase, info) -> None:
        if phase == "start":
            self._gc_at = time.perf_counter()
        elif self._gc_at is not None:
            self.gc += (time.perf_counter() - self._gc_at) * 1000
            self._gc_at = None

    def unwrap(self) -> None:
        import gc
        for owner, name, real in reversed(self._undo):
            setattr(owner, name, real)
        self._undo.clear()
        if self._gc_cb in gc.callbacks:
            gc.callbacks.remove(self._gc_cb)


def _where(frame) -> str:
    """The innermost lines of CartShelf's own code a thread was in: "art.py:2103 _tidy_labels < art.py:2290 _prep_run"."""
    out = []
    while frame is not None and len(out) < 3:
        path = frame.f_code.co_filename.replace("\\", "/")
        if "/cartshelf/" in path:
            out.append(f"{path.rsplit('/', 1)[1]}:{frame.f_lineno} {frame.f_code.co_name}")
        frame = frame.f_back
    return " < ".join(out)


def _counts(app) -> list:
    art = getattr(getattr(app, "renderer", None), "art", None)
    got = [(w, getattr(art, a, 0)) for w, a in (("read", "loaded_last"), ("taken", "taken_last"), ("stand-in", "made_last"), ("fitted", "fits_last"))]
    return [f"{w} {n}" for w, n in got if n]


def asked() -> bool:
    """NEXT is there: record from the first frame. It counts once."""
    try:
        os.unlink(NEXT)
        return True
    except OSError:
        return False
