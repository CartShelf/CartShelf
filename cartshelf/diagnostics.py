"""CartShelf's own checks and speed tests, for the diagnostics report.

    python3 -m cartshelf.diagnostics

Run by "CartShelf Diagnostics" in Ports (device/knulli/CartShelf Diagnostics.sh),
which appends this output to system/cartshelf/diagnostics.txt (system/retroshelf on a card not moved yet).

It changes nothing: games are never launched (dry run is forced), nothing is
saved, and the insert animation is played without starting a game. Each part
is guarded, so one failure doesn't stop the rest. Ends with a SUMMARY of
PASS / WARN / FAIL lines.
"""
from __future__ import annotations

import gc
import os
import platform
import sys
import threading
import time
import traceback
from pathlib import Path

RESULTS: list = []
FRAME_BUDGET_MS = 1000 / 60


def check(status: str, name: str, detail: str = "") -> None:
    RESULTS.append((status, name, detail))
    print(f"[{status}] {name}" + (f": {detail}" if detail else ""))


def section(title: str) -> None:
    print(f"\n== {title}")


def guarded(title):
    def wrap(fn):
        def run(*a, **k):
            section(title)
            try:
                return fn(*a, **k)
            except Exception as exc:  # noqa: BLE001 - a report must keep going
                check("FAIL", title, f"{type(exc).__name__}: {exc}")
                traceback.print_exc(file=sys.stdout)
                return None
        return run
    return wrap


def timings(samples_ms: list) -> str:
    if not samples_ms:
        return "no samples"
    s = sorted(samples_ms)
    avg = sum(s) / len(s)
    p95 = s[min(len(s) - 1, int(len(s) * 0.95))]
    fps = f"{1000 / avg:.0f} fps possible" if avg > 0 else "too quick to time"
    return f"avg {avg:.1f} ms, 95th {p95:.1f} ms, worst {s[-1]:.1f} ms ({fps})"


def verdict(name: str, samples_ms: list) -> None:
    if not samples_ms:
        check("WARN", name, "not measured")
        return
    avg = sum(samples_ms) / len(samples_ms)
    status = "PASS" if avg <= FRAME_BUDGET_MS else "WARN" if avg <= 2 * FRAME_BUDGET_MS else "FAIL"
    check(status, name, timings(samples_ms))


# -- parts that need no pygame ---------------------------------------------------

@guarded("environment")
def environment():
    print("python:", sys.version.replace("\n", " "))
    print("platform:", platform.platform())
    print("machine:", platform.machine())
    from . import __version__
    print("cartshelf:", __version__)
    from .config import load_config, on_device
    cfg = load_config()
    print("on device:", on_device())
    print("roms:", cfg.roms_dir, "| data:", cfg.data_dir, "| fullscreen:", cfg.fullscreen)
    check("PASS" if on_device() else "WARN", "running on the device", str(on_device()))
    return cfg


@guarded("knulli settings and helpers")
def knulli():
    from .device import CUSTOM_SH, boot_enabled, boot_script_installed, device_conf, helper
    from .config import DEVICE_DATA
    conf = device_conf()
    check("PASS" if conf.is_file() else "WARN", "settings file", str(conf))
    for name in ("audio", "brightness", "wifi"):
        print(f"helper {name}: {helper(name)}")
    import shutil
    launcher = shutil.which("emulatorlauncher")
    check("PASS" if launcher else "FAIL", "emulatorlauncher", launcher or "not found: games can't start")
    installed = boot_script_installed()
    print("boot script:", CUSTOM_SH, "installed:", installed)
    if installed:
        check("PASS" if boot_enabled(DEVICE_DATA) else "WARN", "start at power-on",
              "on" if boot_enabled(DEVICE_DATA) else "switched off (disable file present)")
    copies = running_cartshelf()
    if copies is not None:
        # 2026-11-19: two CartShelfs once ran at once (boot + Ports): double launches, lag.
        # The diagnostics run from Ports, so EmulationStation itself is expected here.
        check("PASS" if not copies else "WARN", "other CartShelf running",
              f"{len(copies)}: pids {copies}" if copies else "none")


def running_cartshelf():
    """Process ids of other CartShelfs (python3 main.py in the app folder), or None
    where /proc isn't available."""
    import os
    proc = Path("/proc")
    if not proc.is_dir():
        return None
    found = []
    for d in proc.iterdir():
        parent = os.environ.get("CARTSHELF_PARENT", "")
        if not d.name.isdigit() or int(d.name) == os.getpid() or d.name == parent:
            continue   # this report, or the CartShelf that started it from its menu
        try:
            cmd = (d / "cmdline").read_bytes().split(b"\0")
            cwd = os.readlink(d / "cwd")
        except OSError:
            continue
        if any(c.endswith(b"main.py") for c in cmd) and cwd.endswith(("cartshelf/app", "retroshelf/app")):  # OLD-NAME: either app folder
            found.append(int(d.name))
    return found


@guarded("library scan")
def library(cfg):
    from .library import scan
    t0 = time.perf_counter()
    lib = scan(cfg.roms_dir, cfg.labels_dir)
    took = time.perf_counter() - t0
    total = sum(len(v) for v in lib.values())
    kinds: dict = {}
    for games in lib.values():
        for g in games:
            kinds[g.label_kind if g.label else "generated"] = kinds.get(g.label_kind if g.label else "generated", 0) + 1
    for sid, games in lib.items():
        print(f"  {sid:13} {len(games):5} games")
    print("art sources:", kinds)
    check("PASS" if total else "FAIL", "games found", f"{total} in {len(lib)} systems")
    check("PASS" if took < 3 else "WARN", "library scan time", f"{took:.2f} s")
    return lib


@guarded("emulator list (es_systems.cfg)")
def cores(cfg):
    from .config import on_device
    from .device import Device
    found = Device(cfg.data_dir, live=on_device()).cores()
    check("PASS" if found else "WARN", "emulator choices per system", f"{len(found)} systems listed")


# -- parts that need pygame --------------------------------------------------------

@guarded("pygame")
def pygame_info():
    try:
        import pygame
    except ImportError as exc:
        check("FAIL", "pygame", f"not installed ({exc}): CartShelf cannot run")
        return None
    print("pygame:", pygame.version.ver, "| SDL:", ".".join(map(str, pygame.get_sdl_version())))
    print("pygame-ce:", getattr(pygame, "IS_CE", False))
    check("PASS", "pygame", pygame.version.ver)
    return pygame


@guarded("display, controllers and pictures")
def startup(cfg, pygame):
    from .app import App
    cfg.dry_run = True               # never launch a game from the diagnostics
    from .perf import StackSampler
    sampler = StackSampler().start()   # where the start-up time goes (2026-11-22: 8.56 s on the SP)
    t0 = time.perf_counter()
    try:
        app = App(cfg, headless=True)
    finally:
        took = time.perf_counter() - t0
        top = sampler.stop()
    check("PASS" if took < 4 else "WARN", "CartShelf start-up time", f"{took:.2f} s")
    if took >= 4 and top:
        print("start-up time by function (share of the time it was running or waiting inside it):")
        for name, share in top:
            print(f"  {share * 100:5.1f}%  {name}")
    driver = pygame.display.get_driver()
    win = app.window.get_size()
    print("video driver:", driver, "| window:", win, "| canvas:", app.canvas.get_size())
    try:
        print("desktop sizes:", pygame.display.get_desktop_sizes())
    except AttributeError:
        pass
    check("PASS" if win == (720, 480) or not app.cfg.fullscreen else "WARN", "screen size",
          f"{win} (CartShelf draws 720x480)")
    message(app, pygame, "CartShelf diagnostics running...", "This takes about a minute. Please don't press any buttons.")

    joys = app.input.joysticks
    for j in joys:
        print(f"controller: {j.get_name()} | buttons {j.get_numbuttons()} hats {j.get_numhats()} axes {j.get_numaxes()}")
    check("PASS" if joys else "WARN", "controllers", f"{len(joys)} found")
    check("PASS" if app.state.joy_map else "WARN", "button setup saved",
          f"{len(app.state.joy_map)} buttons" if app.state.joy_map else "not yet (asked on first start)")

    from . import art, bars
    medias = sorted({g.system.media for games in app.library.values() for g in games})
    carts = [m for m in medias if art.template(m)]
    print("cart pictures:", carts, "| drawn carts:", [m for m in medias if m not in carts])
    consoles = [s.id for s in app.shelves if app.renderer.consoles.aspect(s.id)]
    print("console pictures checked:", len(consoles))
    bay = bars.bar_layers(app.theme, "gb")
    check("PASS", "bottom bar", "layered (cartridge bay)" if bay else "single drawn bar")
    print("theme:", {k: getattr(app.theme, k) for k in ("preset", "scene", "bar_mode", "bar_style")})
    return app


def message(app, pygame, line1, line2=""):
    from .art import font
    c = app.canvas
    app._tint_due = None          # (a plain message, not the last frame's night light)
    c.fill((20, 20, 26))
    for i, text in enumerate((line1, line2)):
        img = font(30 if i == 0 else 20).render(text, True, (240, 240, 240))
        c.blit(img, ((c.get_width() - img.get_width()) // 2, 200 + i * 44))
    app.present()
    pygame.event.pump()


def slow_frames_wanted(cfg) -> bool:
    """The scroll tests name their slowest frames only when asked: CARTSHELF_SLOW_FRAMES=1, or a file called
    slow_frames in CartShelf's data folder (for a run started from the menu). Off, nothing is watched or patched."""
    return os.environ.get("CARTSHELF_SLOW_FRAMES") == "1" or (cfg.data_dir / "slow_frames").is_file()


class SlowFrames:
    """What the slowest frames of a scroll test did (manager, 2026-11-22: worst frame 158 -> 214 ms with the same
    layers). Per frame: update / draw time, garbage collection, the pictures loaded or scaled (time, size, the line
    that asked) and where the main thread was, sampled. It costs a little time itself: compare only runs that all have
    it on."""
    EVERY = 0.004
    CALLS = (("transform", "smoothscale"), ("transform", "scale"), ("transform", "rotozoom"),
             ("transform", "gaussian_blur"), ("image", "load"))

    def __init__(self, pygame):
        self.pygame, self.rows, self.row = pygame, [], None
        self.ident = threading.get_ident()
        self._real, self._stop, self._gc_at = [], threading.Event(), None

    def __enter__(self):
        for module, name in self.CALLS:
            mod = getattr(self.pygame, module)
            real = getattr(mod, name, None)
            if real is not None:
                self._real.append((mod, name, real))
                setattr(mod, name, self._timed(name, real))
        gc.callbacks.append(self._gc)
        self._thread = threading.Thread(target=self._sample, name="slow-frames", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(1.0)
        gc.callbacks.remove(self._gc)
        for mod, name, real in self._real:
            setattr(mod, name, real)

    def _timed(self, name, real):
        def call(*args, **kw):
            row, t = self.row, time.perf_counter()
            out = real(*args, **kw)
            if row is not None and threading.get_ident() == self.ident:
                from .perf import where
                size = "x".join(map(str, out.get_size()))
                row["calls"].append(((time.perf_counter() - t) * 1000,
                                     f"{name} {size} " + " < ".join(where(sys._getframe(1), 3))))
            return out
        return call

    def _gc(self, phase, info):
        if phase == "start":
            self._gc_at = time.perf_counter()
        elif self._gc_at is not None and self.row is not None:
            self.row["gc"] += (time.perf_counter() - self._gc_at) * 1000

    def _sample(self):
        from .perf import where
        while not self._stop.wait(self.EVERY):
            row, frame = self.row, sys._current_frames().get(self.ident)
            if row is not None and frame is not None:
                at = " < ".join(where(frame, 3))
                row["at"][at] = row["at"].get(at, 0) + 1

    def begin(self, n, showing):
        self.row = {"n": n, "showing": showing, "gc": 0.0, "calls": [], "at": {}}

    def end(self, update_ms, draw_ms):
        row, self.row = self.row, None
        row.update(update=update_ms, draw=draw_ms, ms=update_ms + draw_ms)
        self.rows.append(row)

    def report(self, top=5) -> list:
        lines = [f"slowest {min(top, len(self.rows))} of {len(self.rows)} frames"
                 " (slow-frame watch on: a little slower):"]
        for r in sorted(self.rows, key=lambda r: -r["ms"])[:top]:
            lines.append(f"  frame {r['n']}: {r['ms']:.1f} ms (update {r['update']:.1f} / draw {r['draw']:.1f}, gc"
                         f" {r['gc']:.1f}), {r['showing']}, {len(r['calls'])} pictures loaded / scaled"
                         f" ({sum(ms for ms, _ in r['calls']):.1f} ms)")
            lines += [f"    {ms:6.1f} ms  {what}" for ms, what in sorted(r["calls"], reverse=True)[:4]]
            seen = sorted(list(r["at"].items()), key=lambda kv: -kv[1])[:3]
            lines += [f"    seen {k}x at {at}" for at, k in seen]
        return lines


def frames(app, pygame, count, each=None, watch=None):
    """Render and show `count` frames; returns (render ms, render+present ms) lists. `watch`: a SlowFrames or None."""
    render, total = [], []
    for n in range(count):
        if each:
            each(n)
        if watch is not None:
            watch.begin(n, showing(app))
        t0 = time.perf_counter()
        app.update(1 / 60, 0)
        mid = time.perf_counter() if watch is not None else 0.0
        app.render()
        t1 = time.perf_counter()
        if watch is not None:
            watch.end((mid - t0) * 1000, (t1 - mid) * 1000)
        app.present()
        pygame.event.pump()
        t2 = time.perf_counter()
        render.append((t1 - t0) * 1000)
        total.append((t2 - t0) * 1000)
    return render, total


def showing(app) -> str:
    """"Systems page at gba" / "shelf all at Celeste"."""
    if app.mode == "home":
        return "Systems page at " + (app.shelves[app.home_i].id if app.shelves else "-")
    return f"shelf {app.shelf.id} at {app.game.title if app.game else '-'}"


def scroll_frames(app, pygame, count, each):
    """frames() for a scroll test, naming its slowest frames when that was asked for (slow_frames_wanted)."""
    if not slow_frames_wanted(app.cfg):
        return frames(app, pygame, count, each)
    with SlowFrames(pygame) as watch:
        out = frames(app, pygame, count, each, watch)
    print("\n".join(watch.report()))
    return out


@guarded("speed: Systems page")
def bench_home(app, pygame):
    app.mode = "home"

    def scroll(n):
        if n % 15 == 0:
            app.home_i = (app.home_i + 1) % max(1, len(app.shelves))
    render, total = scroll_frames(app, pygame, 90, scroll)
    print("drawing only:", timings(render))
    verdict("Systems page, scrolling", render)
    print("drawing + showing on screen:", timings(total))


@guarded("speed: a shelf")
def bench_shelf(app, pygame, sid=None):
    ids = [s.id for s in app.shelves]
    if not ids:
        check("WARN", "shelf speed", "no shelves")
        return
    target = sid if sid in ids else max(app.shelves, key=lambda s: len(s.games)).id
    app.mode = "home"
    t0 = time.perf_counter()
    app.enter_shelf(ids.index(target))
    app.render()
    print(f"opening '{target}' (drawing its carts the first time): {(time.perf_counter() - t0) * 1000:.0f} ms")

    def scroll(n):
        if n % 8 == 0:
            app.set_index(app.index + 1)
    render, total = scroll_frames(app, pygame, 120, scroll)
    print("drawing only:", timings(render))
    verdict(f"shelf '{target}', scrolling", render)
    print("drawing + showing on screen:", timings(total))


@guarded("speed: All Games opened straight after a console shelf")
def bench_open_all(app, pygame):
    """Opening All Games with the carts around its selected game just seen on their own console's shelf (manager,
    2026-11-23, for the mixed-shelf sizes: sizes the console shelf made can't be reused by a shelf that draws them
    smaller). Everything drawn is forgotten first; then the console shelf gets 2 s to prepare itself, as in use."""
    ids = [s.id for s in app.shelves]
    if "all" not in ids or not app.shelves[ids.index("all")].games:
        print("no All Games shelf: skipped")
        return
    every = app.shelves[ids.index("all")]
    game = every.games[max(0, min(len(every.games) - 1, app.state.positions.get("all", 0)))]
    home = next((s for s in app.shelves if s.system is not None and game.key in [g.key for g in s.games]), None)
    if home is None:
        print(f"{game.title} is on no console shelf: skipped")
        return
    app.renderer.art.clear()
    app.renderer._warmed.clear()
    app.mode = "home"
    app.enter_shelf(ids.index(home.id))
    app.set_index([g.key for g in home.games].index(game.key))
    end = time.perf_counter() + 2.0 * BENCH_SCALE
    while time.perf_counter() < end:
        app.update(1 / 60, time.monotonic())
        app.render()
        app.renderer.prefetch(app)
        app.present()
        pygame.event.pump()
    app.mode = "home"
    t0 = time.perf_counter()
    app.enter_shelf(ids.index("all"))
    app.render()
    first = (time.perf_counter() - t0) * 1000
    render, _ = frames(app, pygame, 40)
    print(f"opening 'all' straight after '{home.id}' (at {game.title}): first picture {first:.0f} ms, then 40 frames: "
          f"{timings(render)}")


@guarded("speed: insert animation")
def bench_insert(app, pygame, sid):
    from . import anim
    ids = [s.id for s in app.shelves]
    if sid not in ids:
        print(f"no {sid} games: skipped")
        return
    app.mode = "home"
    app.enter_shelf(ids.index(sid))
    frames(app, pygame, 20)
    game = app.game
    kind = anim.kind_of(game.system.media)
    app.fx.add("insert", app.t, anim.INSERT[kind], key=game.key)   # played, never launched
    render, total = frames(app, pygame, int(anim.INSERT[kind] * 60) - 2)
    app.fx.clear()
    print("drawing only:", timings(render))
    verdict(f"{kind} insert animation ({sid})", render)


BENCH_SCALE = 1.0   # every pause and wait of bench_real_use (tests run it at 0.1)


@guarded("real use: pressing buttons after pauses")
def bench_real_use(app, pygame):
    """Plays like a person: waits, presses a direction, lets it settle, waits again,
    through CartShelf's real frame loop (App.step). Unlike the benchmarks above, the
    CPU slows down during the pauses and new carts' art loads as it would in use.
    Added 2026-11-19 after the owner felt lag that the benchmarks didn't show."""
    from .perf import cpu_mhz, stats
    ids = [s.id for s in app.shelves]
    target = max(app.shelves, key=lambda s: len(s.games)).id if ids else None
    results = {}

    def press(key):
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))
        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=key, mod=0, unicode="", scancode=0))

    def worst_after(key, seconds=1.0):
        # press once after a pause; the slowest frame's work in the next `seconds`
        idle(1.2)
        press(key)
        work = []
        end = time.perf_counter() + seconds * BENCH_SCALE
        while time.perf_counter() < end:
            app.step()
            work.append((time.perf_counter() - app._last_frame) * 1000)
        return work

    def idle(seconds):
        end = time.perf_counter() + seconds * BENCH_SCALE
        while time.perf_counter() < end:
            app.step()

    def blocked():
        """What would swallow a press (the bench found 0 presses on the SP, 2026-11-22)."""
        return ", ".join(name for name in ("menu", "search", "entry", "wizard", "studio", "desk_editor",
                                           "pending", "scanning", "loading")
                         if getattr(app, name, None)) or "nothing open"

    def run(label, presses, key, where, back=None, edge=None):
        """`key` moves away from the start; at `edge()` (nothing further that way) `back` is used."""
        latency, frames_ms, mhz, missed = [], [], [], 0
        for _ in range(presses):
            idle(1.2)
            mhz.append(cpu_mhz())
            before = where()
            use = back if (edge is not None and back is not None and edge()) else key
            t_post = time.perf_counter()
            press(use)
            seen = None
            end = t_post + 0.9 * max(BENCH_SCALE, 0.5)   # time for the press to land, even when sped up
            while time.perf_counter() < end:
                app.step()
                t1 = time.perf_counter()
                if seen is None and where() != before:
                    seen = (t1 - t_post) * 1000
                if seen is not None and app.animating:
                    frames_ms.append((t1 - app._last_frame) * 1000)   # the frame's work, not its wait
            if seen is not None:
                latency.append(seen)
            else:
                missed += 1
        if missed:
            print(f"{label}: {missed} of {presses} presses changed nothing on screen ({blocked()})")
        results[label] = (latency, frames_ms, [m for m in mhz if m])

    for name in ("menu", "search", "studio", "desk_editor"):   # earlier checks may leave one open
        if getattr(app, name, None):
            setattr(app, name, None)
    app.mode = "home"
    app.home_i, app.home_cam = 0, 0.0          # from the first console: there is always one to the right
    app.renderer.art.clear()
    app.renderer._warmed.clear()
    run("Systems page", 5, pygame.K_RIGHT, lambda: app.home_i, pygame.K_LEFT,
        lambda: app.home_i >= len(app.shelves) - 1)
    if target:
        app.enter_shelf(ids.index(target))
        app.set_index(0)
        app.cam = 0.0
        run(f"shelf '{target}'", 8, pygame.K_RIGHT, lambda: app.index, pygame.K_LEFT,
            lambda: app.shelf is not None and app.index >= len(app.shelf.games) - 1)
        # holding the D-pad: auto-repeat scrolls onto carts not drawn yet
        app.set_index(0)
        idle(1.2)
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0, unicode="", scancode=0))
        hold = []
        end = time.perf_counter() + 1.5 * BENCH_SCALE
        while time.perf_counter() < end:
            app.step()
            hold.append((time.perf_counter() - app._last_frame) * 1000)
        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=pygame.K_RIGHT, mod=0, unicode="", scancode=0))
        idle(0.8)
        results[f"holding right on '{target}'"] = (None, hold, [])

    # opening shelves from the Systems page (their carts' art isn't drawn yet)
    app.mode = "home"
    app.renderer.art.clear()
    app.renderer._warmed.clear()
    opening = []
    for sid in [s.id for s in app.shelves if s.system][:4]:
        app.mode = "home"
        app.home_i = ids.index(sid)
        app.home_cam = float(app.home_i)
        opening += worst_after(pygame.K_RETURN, 0.8)
        idle(0.3)
        press(pygame.K_ESCAPE)
        idle(0.6)
    results["opening a shelf"] = (None, opening, [])
    # the START menu: open it, move down a few rows, close it
    app.mode = "home"
    menu = worst_after(pygame.K_TAB, 0.6)
    for _ in range(3):
        menu += worst_after(pygame.K_DOWN, 0.3)
    press(pygame.K_TAB)
    idle(0.5)
    app.menu = None
    results["START menu"] = (None, menu, [])

    for label, (latency, frames_ms, mhz) in results.items():
        if mhz:
            print(f"{label}: CPU speed when the button was pressed: {min(mhz)}-{max(mhz)} MHz")
        if latency is not None:
            if not latency:      # no press changed the screen: say so, never a PASS with nothing measured
                check("WARN", f"{label}: press to screen", f"no press registered ({blocked()})")
            else:
                avg, _, worst = stats(latency)
                status = "PASS" if worst <= 50 else "WARN" if worst <= 100 else "FAIL"
                check(status, f"{label}: press to screen",
                      f"avg {avg:.0f} ms, worst {worst:.0f} ms ({len(latency)} presses)")
        if not frames_ms:
            check("WARN", f"{label}: frames while moving", "nothing moved: no frames to time")
            continue
        slow = sum(1 for f in frames_ms if f > 33)
        status = "PASS" if slow == 0 else "WARN" if slow <= 3 else "FAIL"
        check(status, f"{label}: frames while moving",
              f"{timings(frames_ms)}, {slow} over 33 ms")


PAGE_PASS_MS, PAGE_WARN_MS = 100, 250   # opening a page: its first frame on screen


def thread_cpu() -> dict:
    """{thread id: (name, CPU seconds so far)} for this process's threads, from /proc (Linux only; {} elsewhere).
    Names are Python's thread names where known, else the OS one."""
    import threading
    names = {getattr(t, "native_id", None): t.name for t in threading.enumerate()}
    tick = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
    out = {}
    try:
        tasks = os.listdir(f"/proc/{os.getpid()}/task")
    except OSError:
        return {}
    for tid in tasks:
        try:
            raw = Path(f"/proc/{os.getpid()}/task/{tid}/stat").read_text()
        except OSError:
            continue
        comm = raw[raw.index("(") + 1:raw.rindex(")")]
        fields = raw[raw.rindex(")") + 2:].split()
        cpu = (int(fields[11]) + int(fields[12])) / tick           # utime + stime
        out[int(tid)] = (names.get(int(tid), comm), cpu)
    return out


def process_cpu() -> dict:
    """{pid: (name, CPU seconds so far)} for every process (Linux /proc; {} elsewhere): what else is busy."""
    tick = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
    out = {}
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return {}
    for pid in pids:
        try:
            raw = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            continue
        name = raw[raw.index("(") + 1:raw.rindex(")")]
        fields = raw[raw.rindex(")") + 2:].split()
        out[int(pid)] = (name, (int(fields[11]) + int(fields[12])) / tick)
    return out


@guarded("where the Systems page's drawing goes (per layer)")
def bench_layers(app, pygame):
    """SP 2026-11-22: the Systems page got slower on the device but not on a PC (same blits, same area). This
    times every blit onto the screen by the line that makes it, while moving along the Systems page, and counts
    pictures that are not in the screen's pixel format (they copy several times slower on the RG SP)."""
    import traceback
    from collections import defaultdict
    real = app.canvas
    screen = pygame.display.get_surface()
    fmt = (screen.get_bitsize(), screen.get_masks()) if screen is not None else None
    cost = defaultdict(float)
    odd = defaultdict(int)
    count = [0]

    class Timed(pygame.Surface):
        def blit(self, src, dest, area=None, special_flags=0):
            t = time.perf_counter()
            out = pygame.Surface.blit(self, src, dest, area, special_flags)
            st = traceback.extract_stack(limit=2)[0]
            where = f"{os.path.basename(st.filename)}:{st.lineno} {st.name}"
            cost[where] += (time.perf_counter() - t) * 1000
            if fmt is not None and (src.get_bitsize(), src.get_masks()) != fmt and not src.get_flags() & pygame.SRCALPHA:
                odd[where] += 1
            elif fmt is not None and src.get_flags() & pygame.SRCALPHA and src.get_bitsize() != 32:
                odd[where] += 1
            count[0] += 1
            return out

    app.canvas = Timed(real.get_size(), 0, real)
    frames = 0
    cpu_before, procs_before, wall = thread_cpu(), process_cpu(), time.perf_counter()
    try:
        app.mode = "home"
        app.home_i, app.home_cam = 0, 0.0
        end = time.perf_counter() + 3.0 * BENCH_SCALE
        step_at = 0.0
        while time.perf_counter() < end:
            now = time.perf_counter()
            if now >= step_at:
                app.on_action("right" if app.home_i < len(app.shelves) - 1 else "left")
                step_at = now + 0.25
            app.update(1 / 60, time.monotonic())
            app.render()
            frames += 1
    finally:
        app.canvas = real
    cpu_after, wall = thread_cpu(), time.perf_counter() - wall
    if cpu_after:   # manager, 2026-11-22: a thread polling while idle would slow every frame on the SP's small cores
        print(f"threads: {len(cpu_after)}; CPU used during these {wall:.1f} s:")
        used = sorted(((cpu_after[t][1] - cpu_before.get(t, (None, 0.0))[1], cpu_after[t][0]) for t in cpu_after),
                      reverse=True)
        for secs, name in used[:8]:
            print(f"  {secs / max(0.001, wall) * 100:5.1f}%  {name}")
        busy = [(name, secs) for secs, name in used[1:] if secs / max(0.001, wall) > 0.10]   # not the main thread
        check("PASS" if not busy else "WARN", "background threads while drawing",
              "none above 10 % of a core" if not busy else
              ", ".join(f"{n} {s / wall * 100:.0f} %" for n, s in busy))
        procs = process_cpu()
        others = sorted(((procs[p][1] - procs_before.get(p, (None, procs[p][1]))[1], procs[p][0], p) for p in procs
                         if p != os.getpid()), reverse=True)
        print("other processes' CPU during the same time (the CartShelf that started this run included):")
        for secs, name, pid in others[:5]:
            print(f"  {secs / max(0.001, wall) * 100:5.1f}%  {name} ({pid})")
        busy = [(n, s_) for s_, n, _ in others if s_ / max(0.001, wall) > 0.15]
        check("PASS" if not busy else "WARN", "other processes while drawing",
              "none above 15 % of a core" if not busy else ", ".join(f"{n} {s_ / wall * 100:.0f} %" for n, s_ in busy))
    else:
        print("threads: (per-thread CPU is read from /proc: Linux only)")
    frames = max(1, frames)
    total = sum(cost.values()) / frames
    print(f"{frames} frames, {count[0] / frames:.1f} blits a frame, {total:.1f} ms a frame in blits")
    for where, ms in sorted(cost.items(), key=lambda kv: -kv[1])[:8]:
        print(f"  {ms / frames:6.2f} ms  {where}" + (f"  ({odd[where]} not in the screen's format)" if odd[where] else ""))
    slow = {w: n for w, n in odd.items() if n}
    check("PASS" if not slow else "WARN", "Systems page: pictures in the screen's format",
          "all" if not slow else ", ".join(f"{w} ({n})" for w, n in sorted(slow.items(), key=lambda kv: -kv[1])[:4]))


@guarded("opening the new pages and the biggest shelf")
def bench_pages(app, pygame):
    """Owner, 2026-11-22 ("check load times after all the new features"): how long each new page takes to open (its
    build + the first frame on screen), and the frames while it stays up; then the All Games shelf (every game) from
    the Systems page. Nothing is changed: a backup isn't made, no game starts, the resume prompt is a stand-in."""
    from . import ra_menus, resume

    def close():
        app.page = None
        app.menu = None
        app.resume_prompt = None

    def frames(seconds):
        work = []
        end = time.perf_counter() + seconds * BENCH_SCALE
        while time.perf_counter() < end:
            app.step()
            work.append((time.perf_counter() - app._last_frame) * 1000)
        return work

    def timed(label, open_page):
        close()
        idle_end = time.perf_counter() + 0.5 * BENCH_SCALE
        while time.perf_counter() < idle_end:
            app.step()
        t = time.perf_counter()
        open_page()
        app.render()
        app.present()
        first = (time.perf_counter() - t) * 1000
        after = frames(0.6)
        close()
        status = "PASS" if first <= PAGE_PASS_MS else "WARN" if first <= PAGE_WARN_MS else "FAIL"
        check(status, f"{label}: opens in", f"{first:.0f} ms, then {timings(after)}")

    shelves = [s for s in app.shelves if s.system is not None and s.games]
    game = shelves[0].games[0] if shelves else None
    app.mode = "home"
    if game is not None:
        timed("This game > Info", lambda: app.open_info(game))
        stand_in = resume.SavedState(Path(app.cfg.data_dir) / "no-such.state.auto", time.time() - 3600, 1024)
        timed("Resume prompt", lambda: setattr(app, "resume_prompt", (game, resume.ResumePrompt(game.title, stand_in))))
    timed("Play stats", app.open_stats)
    timed("Backup & restore (list)", app.open_backup)
    timed("Accounts > RetroAchievements", lambda: setattr(app, "menu", ra_menus.page(app).load()))
    ids = [s.id for s in app.shelves]
    if "all" in ids:
        close()
        app.mode = "home"
        app.home_i, app.home_cam = ids.index("all"), float(ids.index("all"))
        app.renderer.art.clear()
        app.renderer._warmed.clear()
        frames(0.3)
        t = time.perf_counter()
        app.enter_shelf(app.home_i)
        app.render()
        app.present()
        first = (time.perf_counter() - t) * 1000
        after = frames(1.0)
        slow = sum(1 for f in after if f > 33)
        n = len(app.shelves[app.home_i].games)
        status = "PASS" if first <= PAGE_PASS_MS and slow == 0 else "WARN" if first <= PAGE_WARN_MS else "FAIL"
        check(status, f"All Games shelf ({n} games): opens in", f"{first:.0f} ms, then {timings(after)}, {slow} over 33 ms")
        app.mode = "home"
    close()


@guarded("where the time goes (profile of the Systems page and a shelf)")
def profile(app, pygame):
    """Python's profiler over a short scripted session: which functions take the time
    on this device. The profiler itself slows things down; compare entries with each
    other, not with the timings above."""
    import cProfile
    import io
    import pstats

    def press(key):
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))
        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=key, mod=0, unicode="", scancode=0))

    def run(seconds):
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            app.step()

    app.menu = None
    app.mode = "home"
    prof = cProfile.Profile()
    prof.enable()
    for _ in range(4):
        press(pygame.K_RIGHT)
        run(0.6)
    press(pygame.K_RETURN)
    run(0.8)
    for _ in range(6):
        press(pygame.K_RIGHT)
        run(0.5)
    prof.disable()
    out = io.StringIO()
    pstats.Stats(prof, stream=out).sort_stats("tottime").print_stats(24)
    text = out.getvalue()
    start = text.find("ncalls")
    lines = (text[start:] if start >= 0 else text).splitlines()
    for line in lines:
        if not any(w in line for w in ("time.wait", "event.wait", "event.peek", "time.sleep")):   # the idle waits (rest.wait_for_event)
            print(line)
    press(pygame.K_ESCAPE)
    run(0.5)


@guarded("real use: perf.log (recorded while you played)")
def perf_log(cfg):
    path = cfg.data_dir / "perf.log"
    if not path.is_file():
        print("no perf.log yet: use CartShelf normally for a minute, then run the diagnostics again")
        return
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    print(f"last {min(60, len(lines))} of {len(lines)} lines:")
    for line in lines[-60:]:
        print(line)
    worst = 0
    for line in lines[-200:]:
        if "press->screen" in line:
            try:
                worst = max(worst, int(line.split("worst ")[-1].split(" ms")[0]))
            except ValueError:
                pass
    if worst:
        status = "PASS" if worst <= 50 else "WARN" if worst <= 100 else "FAIL"
        check(status, "recorded use: worst press to screen", f"{worst} ms")


@guarded("memory")
def memory():
    try:
        import resource
        kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        mb = kb / 1024
        check("PASS" if mb < 250 else "WARN", "CartShelf peak memory", f"{mb:.0f} MB (the RG SP has 1 GB)")
    except ImportError:
        print("memory: not available on this system")


def main() -> int:
    print("\n== cartshelf diagnostics (python)")
    cfg = environment()
    knulli()
    if cfg is not None:
        library(cfg)
        cores(cfg)
    pygame = pygame_info()
    app = startup(cfg, pygame) if (pygame and cfg is not None) else None
    if app is not None:
        bench_home(app, pygame)
        bench_shelf(app, pygame)
        for sid in ("gba", "n64", "psx"):
            bench_insert(app, pygame, sid)
        bench_real_use(app, pygame)
        bench_layers(app, pygame)
        bench_pages(app, pygame)
        profile(app, pygame)
        bench_open_all(app, pygame)      # after the others: it forgets every drawn cart
        memory()
        perf_log(cfg)
        message(app, pygame, "Diagnostics finished.", "The report is in system/cartshelf/diagnostics.txt")
        time.sleep(2.5)
        pygame.quit()
    print("\n== SUMMARY")
    for status, name, detail in RESULTS:
        print(f"{status:4}  {name}" + (f": {detail}" if detail else ""))
    counts = {s: sum(1 for r in RESULTS if r[0] == s) for s in ("PASS", "WARN", "FAIL")}
    print(f"\n{counts['PASS']} passed, {counts['WARN']} warnings, {counts['FAIL']} failed")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    sys.exit(main())
