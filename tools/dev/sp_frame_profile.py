"""Where a still frame's time goes, measured on the device itself (manager, 2026-11-28: the SP's Systems page and START menu draw
45-90 ms a frame at its low clock, and a PC can't show why).

    python3 sp_frame_profile.py [--app DIR] [--data DIR] [--roms DIR] [--frames 30] [--top 15]

On the RG SP (the SP operator runs it, e.g. copied to /tmp): --app /userdata/system/retroshelf/app (the default there). It never  [RENAME-STEP2]
touches the live settings or the real screen: like the settings self-test (selftest.sandbox) it draws into a TEMPORARY COPY of the
settings files (config, theme, state, desk, folders, the saved library), with the picture folders linked read only, off-screen (the
dummy / offscreen video driver, else plain surfaces), Knulli's commands off (Device(live=False)), the remote launch / command files
not read, games never started (dry run). The copy is removed at the end; the data folder is only read.
Prints, per scene (Systems page, START menu over it: the first frame of three openings, then still frames, a shelf): the frame time
(avg / median / worst ms), the pixels each frame blits onto the screen (and how many of them blended), and the top functions by their
own time per frame (cProfile). Plus the CPU clock before and after (scaling_cur_freq), pygame / SDL / Python versions.
A PC run (tests, or to compare): --data dev_data --roms dev_roms --app . (the repo).
"""
from __future__ import annotations

import argparse
import cProfile
import io
import os
import pstats
import shutil
import statistics
import sys
import time
from pathlib import Path

SP_APP = "/userdata/system/retroshelf/app"  # RENAME-STEP2
SP_DATA = "/userdata/system/retroshelf"  # RENAME-STEP2
SP_ROMS = "/userdata/roms"
FREQ = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")


def cpu_mhz() -> str:
    try:
        return f"{int(FREQ.read_text().split()[0]) // 1000} MHz"
    except (OSError, ValueError, IndexError):
        return "unknown"


def counted_surface(pygame):
    """A Surface that counts what is blitted / filled onto it (pixels, and how many of them blended)."""
    class Counted(pygame.Surface):
        tally = [0, 0, 0]                       # calls, pixels, blended pixels

        def blit(self, src, dest, area=None, special_flags=0):
            r = super().blit(src, dest, area, special_flags)
            n = r.w * r.h
            blended = bool(src.get_flags() & pygame.SRCALPHA) or src.get_alpha() not in (None, 255) or special_flags
            Counted.tally[0] += 1
            Counted.tally[1] += n
            Counted.tally[2] += n if blended else 0
            return r

        def fill(self, color, rect=None, special_flags=0):
            r = super().fill(color, rect, special_flags)
            Counted.tally[0] += 1
            Counted.tally[1] += r.w * r.h
            return r
    return Counted


def make_app(data: Path, roms: Path | None):
    """The self-test's way to a safe App: (app, tmp copy, driver, undo)."""
    from cartshelf import remote_cmd, selftest
    from cartshelf.app import App
    from cartshelf.config import load_config
    from cartshelf.device import Device
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    driver = selftest.pick_driver()
    undo = selftest._surfaces_only() if driver is None else None
    tmp = selftest.sandbox(data)
    cfg = load_config(str(roms) if roms else None, str(tmp), dry_run=True)
    cfg.dry_run = True
    app = App(cfg, headless=True)
    app.device = Device(tmp, live=False)
    app.remote_dir = None
    app.remote_cmd = remote_cmd.Channel(None)
    return app, tmp, driver, undo


def measure(app, label: str, frames: int, top: int, Counted, before=None, first_only=False) -> list:
    """Lines for one scene: times, pixels, top functions. `before`: called before each frame (an opening); `first_only`: time only
    the frame after it."""
    import pygame  # noqa: F401
    old = app.canvas
    app.canvas = Counted(old.get_size(), old.get_flags(), old)
    times, pixels = [], []
    prof = cProfile.Profile()
    for _ in range(frames):
        if before:
            before()
        Counted.tally[:] = [0, 0, 0]
        t = time.perf_counter()
        prof.enable()
        app.render()
        prof.disable()
        times.append((time.perf_counter() - t) * 1000)
        pixels.append(tuple(Counted.tally))
    app.canvas = old
    screen = old.get_width() * old.get_height()
    calls = statistics.mean(p[0] for p in pixels)
    px = statistics.mean(p[1] for p in pixels)
    blended = statistics.mean(p[2] for p in pixels)
    out = [f"== {label}: {len(times)} frames, avg {statistics.mean(times):.1f} ms, median {statistics.median(times):.1f}, "
           f"worst {max(times):.1f} | onto the screen a frame: {calls:.0f} blits/fills, {px / screen:.2f} screens of pixels, "
           f"{blended / screen:.2f} blended"]
    s = io.StringIO()
    st = pstats.Stats(prof, stream=s)
    rows = sorted(((k, v) for k, v in st.stats.items() if Path(k[0]).name != Path(__file__).name),   # (not this tool's own counting)
                  key=lambda kv: -kv[1][2])[:top]                    # (file, line, name) -> (cc, nc, tottime, cumtime, callers)
    for (file, line, name), (cc, nc, tt, ct, _) in rows:
        where = f"{Path(file).name}:{line} {name}" if file != "~" else name
        if "Counted.blit" in where or "Counted.fill" in where:
            where = "Surface.blit / fill onto the screen (the pixels themselves)"
        out.append(f"   {tt * 1000 / len(times):7.2f} ms own  {ct * 1000 / len(times):7.2f} ms with calls  {nc / len(times):6.1f}x  {where}")
    return out


def run(app_dir: Path, data: Path, roms: Path | None, frames: int, top: int, out=print) -> int:
    sys.path.insert(0, str(app_dir))
    if not (data / "config.json").is_file() and not (data / "theme.json").is_file():
        out(f"no settings in {data}: nothing to copy")
        return 2
    started = cpu_mhz()
    app, tmp, driver, undo = make_app(data, roms)
    try:
        import pygame
        Counted = counted_surface(pygame)
        out(f"CartShelf frame profile: profile {app.cfg.profile}, {sum(len(g) for g in app.library.values())} games, "
            f"{len(app.shelves)} shelves, {app.canvas.get_width()}x{app.canvas.get_height()}, "
            f"{('the ' + driver + ' video driver') if driver else 'no display (plain surfaces)'}; "
            f"pygame {pygame.version.ver}, SDL {'.'.join(map(str, pygame.get_sdl_version()))}, Python {sys.version.split()[0]}; "
            f"CPU {started} at the start")
        lines = []
        app.mode = "home"
        for _ in range(10):
            app.render()
        lines += measure(app, "Systems page, still", frames, top, Counted)

        def opening():
            app.menu = None
            app.render()
            app.open_menu()
        lines += measure(app, "START menu over the Systems page: its first frame (3 openings)", 3, top, Counted, opening)
        lines += measure(app, "START menu over the Systems page, still", frames, top, Counted)
        app.menu = None
        shelf = next((i for i, s in enumerate(app.shelves) if s.games and not getattr(s, "program", None)
                      and s.id not in ("search", "favorites", "recents", "new", "all")), None)
        if shelf is not None:
            app.enter_shelf(shelf)
            for _ in range(10):
                app.render()
            lines += measure(app, f"shelf {app.shelves[shelf].id}, still", frames, top, Counted)
        for line in lines:
            out(line)
        out(f"CPU {cpu_mhz()} at the end. The settings copy is removed; {data} was only read.")
        return 0
    finally:
        try:
            import pygame
            pygame.quit()
        except Exception:  # noqa: BLE001
            pass
        if undo is not None:
            undo()
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    on_sp = Path(SP_APP).is_dir()
    ap.add_argument("--app", default=SP_APP if on_sp else str(Path(__file__).resolve().parents[2]),
                    help="the folder holding the cartshelf package (default: the SP's app, else this repo)")
    ap.add_argument("--data", default=SP_DATA if on_sp else None, help="the data folder to copy settings from (only read)")
    ap.add_argument("--roms", default=SP_ROMS if on_sp else None, help="the ROM folder (only read)")
    ap.add_argument("--frames", type=int, default=30)
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args()
    if not a.data:
        ap.error("--data is needed off the device")
    return run(Path(a.app), Path(a.data), Path(a.roms) if a.roms else None, max(1, a.frames), max(1, a.top))


if __name__ == "__main__":
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from _usage import logged                  # (the PC's usage log; the SP has none)
    except ImportError:
        sys.exit(main())
    sys.exit(logged("sp_frame_profile", main))
