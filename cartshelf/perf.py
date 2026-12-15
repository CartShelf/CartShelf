"""Frame timing during normal use, written to <data_dir>/perf.log.

Added 2026-11-19: the owner felt lag while navigating by hand that the diagnostics
benchmarks never showed (they run flat out, so the CPU stays at full speed and nothing
waits for input). This records what really happens: how long each frame's work takes,
how long from a button press to the picture changing, and the slowest frames with what
was going on (mode, shelf, carts drawn, label loading, CPU speed). Every 30 seconds of
use adds one summary line; the diagnostics print the end of the file.

Cheap on purpose: two clock reads per frame and a list append. CPU speed is read only
for slow frames and once per summary.
"""
from __future__ import annotations

import gc
import os
import sys
import threading
import time
from pathlib import Path

SLOW_MS = 33.0          # a frame this slow is a visibly dropped frame
WINDOW_S = 30.0         # one summary line per this much running time
MAX_BYTES = 256_000     # perf.log is cut in half when it grows past this
CPU_FREQ = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")


def cpu_mhz() -> int | None:
    try:
        return int(CPU_FREQ.read_text().strip()) // 1000
    except (OSError, ValueError):
        return None


def stats(values: list) -> tuple:
    """(avg, 95th, worst) of a list of numbers; zeros when empty."""
    if not values:
        return 0.0, 0.0, 0.0
    s = sorted(values)
    return sum(s) / len(s), s[min(len(s) - 1, int(len(s) * 0.95))], s[-1]


SCREEN_STALL_MS = 250.0  # a frame whose showing alone took this long (and most of it) is a "screen stall"
STALL_S = 0.3           # a frame still running after this long: the watchdog notes where the main thread is (0.5 until
                        # 2026-12-02: the eject's ~0.5 s frames after a game ended before it looked, "no Python line seen")


def where(frame, depth: int = 6) -> list:
    """The innermost `depth` calls of a Python frame, short: "file.py:line function"."""
    out = []
    while frame is not None and len(out) < depth:
        code = frame.f_code
        out.append(f"{os.path.basename(code.co_filename)}:{frame.f_lineno} {code.co_name}")
        frame = frame.f_back
    return out


class Watchdog:
    """2026-11-22 (SP perf.log: 1.4-9.3 s frames with nothing drawn): a small thread that, when one frame
    has been running for STALL_S, saves where the main thread is, so perf.log names the cause. It looks
    every `every` s and only reads a stack then: nothing else, nothing written from here. If the main
    thread sits in C code holding the interpreter, the look happens as soon as it lets go."""

    def __init__(self, ident: int, stall: float = STALL_S, every: float = 0.1, clock=time.perf_counter):
        self.ident, self.stall, self.every, self.clock = ident, stall, every, clock
        self.began = None
        self.stack = None
        self._stop = False
        self.thread = None

    def start(self) -> "Watchdog":
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="perf-watchdog", daemon=True)
            self.thread.start()
        return self

    def stop(self) -> None:
        self._stop = True

    def begin(self, at: float) -> None:
        self.stack = None
        self.began = at

    def end(self):
        """The stack saved during the frame that just ended, or None."""
        self.began = None
        stack, self.stack = self.stack, None
        return stack

    def look(self) -> None:
        began = self.began
        if began is not None and self.stack is None and self.clock() - began >= self.stall:
            frame = sys._current_frames().get(self.ident)
            self.stack = where(frame) if frame is not None else ["(main thread not found)"]

    def _run(self) -> None:
        while not self._stop:
            time.sleep(self.every)
            try:
                self.look()
            except Exception:   # noqa: BLE001 - never let the watchdog end in an error
                pass


class StackSampler:
    """Where a stretch of time goes (the diagnostics' start-up check): samples a thread's stack every
    `every` s and counts how often each CartShelf function was on it."""

    def __init__(self, ident: int | None = None, every: float = 0.02):
        self.ident = ident if ident is not None else threading.get_ident()
        self.every = every
        self.samples = 0
        self.counts: dict = {}
        self._stop = threading.Event()
        self.thread = None

    def start(self) -> "StackSampler":
        self.thread = threading.Thread(target=self._run, name="perf-sampler", daemon=True)
        self.thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.wait(self.every):
            frame = sys._current_frames().get(self.ident)
            if frame is None:
                continue
            self.samples += 1
            seen = set()
            while frame is not None:
                code = frame.f_code
                if "cartshelf" in code.co_filename.replace("\\", "/"):
                    name = f"{os.path.basename(code.co_filename)} {code.co_name}"
                    if name not in seen:
                        seen.add(name)
                        self.counts[name] = self.counts.get(name, 0) + 1
                frame = frame.f_back

    def stop(self, top: int = 12) -> list:
        """[(function, share of the time 0..1)] most first."""
        self._stop.set()
        if self.thread is not None:
            self.thread.join(1.0)
        n = max(1, self.samples)
        return [(name, c / n) for name, c in sorted(self.counts.items(), key=lambda kv: -kv[1])[:top]]


class Perf:
    def __init__(self, path: Path | None):
        self.path = Path(path) if path else None
        self._reset(time.perf_counter())
        self.press_at: float | None = None
        self.marks: list = []         # (phase, time.perf_counter()) within the current frame
        self._parts: list = []        # (name, ms) within the current frame (part): Android only, none elsewhere
        self._part_at = 0.0
        self.gc_ms = 0.0              # garbage collection inside the current frame
        self._gc_at = None
        self.watchdog = None
        self.started = time.strftime("%Y-%m-%d %H:%M:%S")
        self._write(f"--- CartShelf started {self.started}")

    def _reset(self, now: float) -> None:
        self.window_start = now
        self.work: list = []          # ms of work per frame while something moved
        self.idle_frames = 0
        self.latency: list = []       # ms from a button press to the new picture on screen
        self.slow: list = []          # (ms, what was happening, cpu MHz)
        self.cpu: list = []

    def watch(self, ident: int | None = None) -> None:
        """Start the stall watchdog for the thread `ident` (the main loop's) and time the garbage collector."""
        if self.watchdog is None:
            self.watchdog = Watchdog(ident if ident is not None else threading.get_ident()).start()
        if self._gc_cb not in gc.callbacks:
            gc.callbacks.append(self._gc_cb)

    def _gc_cb(self, phase, info) -> None:
        if phase == "start":
            self._gc_at = time.perf_counter()
        elif self._gc_at is not None:
            self.gc_ms += (time.perf_counter() - self._gc_at) * 1000
            self._gc_at = None

    def begin(self, at: float) -> None:
        """A frame's work starts (after its wait for input)."""
        self.marks = []
        self._parts.clear()
        self._part_at = at
        self.gc_ms = 0.0
        if self.watchdog is not None:
            self.watchdog.begin(at)

    def skip(self) -> None:
        """This frame isn't counted (a game or the self-test ran in it)."""
        if self.watchdog is not None:
            self.watchdog.end()

    def mark(self, phase: str) -> None:
        self.marks.append((phase, time.perf_counter()))

    def part(self, name: str) -> None:
        """What just ended inside "update" (a fixed word): the time since the last part, or the frame's start. Slow lines end
        with the parts; a frame without any is written as ever. "" only starts the clock."""
        now = time.perf_counter()
        if name and len(self._parts) < 20:
            self._parts.append((name, (now - self._part_at) * 1000))
        self._part_at = now

    def _parts_words(self) -> str:
        return ", parts " + " ".join(f"{n} {ms:.0f}" for n, ms in self._parts) + " ms" if self._parts else ""

    def _show_ms(self) -> float:
        """Time between the "draw" and "show" marks (App.present) in this frame, ms; 0 without them."""
        at = dict(self.marks)
        return (at["show"] - at["draw"]) * 1000 if "show" in at and "draw" in at else 0.0

    def _phases(self, start: float) -> str:
        """", update 3 / draw 12 / show 4 ms, gc 0 ms" from this frame's marks."""
        if not self.marks:
            return ""
        parts, last = [], start
        for phase, at in self.marks:
            parts.append(f"{phase} {(at - last) * 1000:.0f}")
            last = at
        return ", " + " / ".join(parts) + f" ms, gc {self.gc_ms:.0f} ms"

    def press(self, at: float) -> None:
        """A button press was read at `at` (time.perf_counter())."""
        if self.press_at is None:
            self.press_at = at

    def frame(self, start: float, end: float, moving: bool, context) -> None:
        """One frame's work ran from `start` to `end` (after the picture was shown).
        `context` is called only for slow frames, to describe them."""
        ms = (end - start) * 1000
        if moving:
            self.work.append(ms)
        else:
            self.idle_frames += 1
        if self.press_at is not None:
            self.latency.append((end - self.press_at) * 1000)
            self.press_at = None
        stack = self.watchdog.end() if self.watchdog is not None else None
        if ms >= SLOW_MS and len(self.slow) < 40:
            what = context() + self._phases(start) + self._parts_words()
            if self._show_ms() >= max(SCREEN_STALL_MS, ms / 2):
                # most of it was putting the picture on the screen (C code: the display waking, the flip):
                # counted apart from CartShelf's own work (SP perf.log 2026-11-22: "show 2321 ms")
                what = "screen stall, " + what
            if stack is None and ms >= STALL_S * 1000 and self.watchdog is not None:
                stack = ["(no Python line seen: the time went in C code, e.g. the screen or a file)"]
            self.slow.append((ms, what, cpu_mhz(), stack))
        if end - self.window_start >= WINDOW_S:
            self.flush(end)

    def flush(self, now: float | None = None) -> None:
        now = time.perf_counter() if now is None else now
        if self.work or self.latency or self.slow:
            avg, p95, worst = stats(self.work)
            lat = stats(self.latency)
            mhz = cpu_mhz()
            line = (f"{time.strftime('%H:%M:%S')} {len(self.work)} moving frames: avg {avg:.1f} ms,"
                    f" 95th {p95:.1f}, worst {worst:.1f} | slow (>{SLOW_MS:.0f} ms) {len(self.slow)}"
                    f" | press->screen avg {lat[0]:.0f} ms, worst {lat[2]:.0f} ms (n={len(self.latency)})"
                    f" | idle frames {self.idle_frames}" + (f" | cpu now {mhz} MHz" if mhz else ""))
            lines = [line]
            for ms, what, c, stack in sorted(self.slow, key=lambda s: -s[0])[:8]:
                lines.append(f"    slow {ms:.0f} ms: {what}" + (f", cpu {c} MHz" if c else ""))
                lines += [f"      at {s}" for s in (stack or [])]
            self._write("\n".join(lines))
        self._reset(now)

    def _write(self, text: str) -> None:
        if self.path is None:
            return
        try:
            if self.path.is_file() and self.path.stat().st_size > MAX_BYTES:
                keep = self.path.read_text(encoding="utf-8", errors="replace")[-MAX_BYTES // 2:]
                self.path.write_text(keep[keep.find("\n") + 1:], encoding="utf-8")
            with self.path.open("a", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            self.path = None   # read-only card or similar: stop trying
