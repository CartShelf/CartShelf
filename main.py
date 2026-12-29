#!/usr/bin/env python3
"""Start CartShelf.

On a Knulli device it runs full screen and launches games for real.
On a PC it opens a window, reads ./dev_roms and only shows the launch command.
"""
import argparse
import logging
import os
import sys

# Windows: we scale the picture ourselves, so stop Windows' display scaling
# (125%, 150%...) from stretching the window again and blurring it.
os.environ.setdefault("SDL_WINDOWS_DPI_AWARENESS", "permonitorv2")


def skip_pkg_resources(device_roms="/userdata/roms") -> bool:
    """The handheld (a Knulli card): pygame's pkgdata imports pkg_resources only to find its own files inside a zipped package, and
    falls back to a plain file path without it (pygame 2.5.2 on the SP, read 2026-11-29). That import was 1.4 s of the 3.9 s that
    importing CartShelf took on the SP: blocked before pygame is imported. Nothing in CartShelf uses pkg_resources."""
    if not os.path.isdir(device_roms) or "pkg_resources" in sys.modules:
        return False
    sys.modules["pkg_resources"] = None     # "import pkg_resources" now raises ImportError
    return True


skip_pkg_resources()


def wait_for_go(path, step=0.005) -> None:
    """After a game the start loop (device/knulli/cartshelf-loop.sh, start_early) starts this while it still cleans up behind the game:
    reading the program takes the SP over a second. Until the loop leaves the file `path` nothing but imports happens: no screen, no pad, no
    clocks, no settings, no log. The loop gone = this copy goes too."""
    import time
    parent = os.getppid()
    import cartshelf.app  # noqa: F401 - the long part
    if os.environ.get("CARTSHELF_READ"):       # (reading the card changes nothing on it; after the program, whose many small files wait
        from cartshelf import read_ahead       # behind the big ones otherwise: the card's driver takes one request at a time)
        read_ahead.start(os.environ["CARTSHELF_READ"])
    while not os.path.exists(path):
        if os.getppid() != parent:
            os._exit(0)
        time.sleep(step)


if __name__ == "__main__" and os.environ.get("CARTSHELF_GO"):
    wait_for_go(os.environ.pop("CARTSHELF_GO"))

from cartshelf.config import load_config


ALREADY_RUNNING = 77   # exit code: another CartShelf holds the lock (device/knulli/custom.sh, CartShelf.sh)


def main() -> int:
    p = argparse.ArgumentParser(description="CartShelf frontend")
    p.add_argument("--roms", help="ROM folder (default: /userdata/roms or ./dev_roms)")
    p.add_argument("--data", help="settings folder (default: /userdata/system/cartshelf or ./dev_data)")
    size = p.add_mutually_exclusive_group()
    size.add_argument("--windowed", action="store_true", help="run in a window")
    size.add_argument("--fullscreen", action="store_true",
                      help="fill the screen (F11 or Alt+Enter switches while running)")
    p.add_argument("--scale", type=float, help="window size multiplier")
    run = p.add_mutually_exclusive_group()
    run.add_argument("--dry-run", dest="dry_run", action="store_true", default=None,
                     help="show launch commands instead of running them")
    run.add_argument("--live", dest="dry_run", action="store_false",
                     help="really launch games")
    p.add_argument("--selftest", action="store_true",
                   help="settings self-test: try every CartShelf setting off-screen on a copy of the "
                        "settings, write <data>/selftest.txt, then exit (cartshelf/selftest.py)")
    args = p.parse_args()

    if args.selftest:   # before the single-instance lock: the running CartShelf starts it
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                            handlers=[logging.StreamHandler(sys.stdout)])
        from cartshelf import selftest
        data = args.data or load_config(args.roms).data_dir
        return selftest.run(data, args.roms)

    cfg = load_config(args.roms, args.data, args.dry_run, args.windowed, args.scale, args.fullscreen)
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    from cartshelf.profiles import PROFILES
    pc_build = getattr(PROFILES.get(cfg.profile), "build", "") == "pc"
    if pc_build:
        import cartshelf
        from cartshelf.pc import log_rotate
        log_file = log_rotate.Handler(cfg.data_dir / cartshelf.LOG_NAME)      # PC: a new file at ~1 MB, one old kept (friend report 2026-11-28)
    else:
        import cartshelf
        log_file = logging.FileHandler(cfg.data_dir / cartshelf.LOG_NAME, encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[log_file, logging.StreamHandler(sys.stdout)],
    )
    from cartshelf import __version__
    # (a run's first line: pc/report_zip.py splits the log into runs at "roms=... data=..." and reads the version from it)
    logging.info("roms=%s data=%s dry_run=%s version=%s", cfg.roms_dir, cfg.data_dir, cfg.dry_run, __version__)
    logging.info("canvas %sx%s, drawn x%g, profile %s", cfg.width, cfg.height, cfg.draw_scale, cfg.profile)   # (load_config ran before the log was set up)
    from cartshelf import fb_layout
    fb_layout.log_held()          # a crashed game's screen layout put back during load_config (fb_layout.py)
    if pc_build:
        from cartshelf.pc import autostart, data_move
        data_move.log_last(logging)               # (the rename's one-time move of the data folder, when it did anything)
        if autostart.exe_path() is not None:      # (the built program only: a Python run never touches the registry)
            try:
                autostart.migrate()               # "Start with Windows" from before the rename keeps working under the new name
            except OSError as exc:
                logging.warning("start with Windows: not moved to the new name (%s)", exc)

    lock = single_instance(cfg.data_dir / "cartshelf.lock")
    if lock is False:
        logging.warning("CartShelf is already running: this copy exits")
        # (77 to the start scripts: custom.sh then waits for that copy instead of taking an end for "Exit to EmulationStation")
        return ALREADY_RUNNING if os.environ.get("CARTSHELF_SWAP") else 0

    code = [0]

    def start():
        from cartshelf.app import App
        if not pc_build:
            from cartshelf import read_ahead
            read_ahead.start(cfg.data_dir / "cache")      # (after a game wait_for_go did already)
        code[0] = App(cfg).run() or 0   # cartshelf.handoff.EXIT: a game handed to the start loop (device/knulli/cartshelf-loop.sh)
    from cartshelf.profiles import PROFILES
    if getattr(PROFILES.get(cfg.profile), "build", "") == "pc":
        from cartshelf import ffmpeg_get
        from cartshelf.pc import crash_log, running, single
        ffmpeg_get.use(cfg.data_dir)            # FFmpeg fetched on first need lives here (not bundled: ffmpeg_get.py)
        running.hold()        # "CartShelf runs" for the Scrape Helper, without it looking at any process (pc/running.py)
        if running.second() and single.on_second_start():      # another one runs: its window comes forward (pc/single.py)
            logging.info("CartShelf is already running: this start brought it forward and quits")
            return 0
        from cartshelf.pc import report_zip
        report_zip.refresh(cfg.data_dir)      # CartShelf-report.zip, kept up to date by itself (owner, 2026-11-25; pc/report_zip.py)
        crash_log.run(cfg.data_dir, start)
    else:
        _fault_log(cfg.data_dir)
        _game_logs(cfg)
        _term_handler()
        _QUICK_EXIT[0] = True
        try:
            start()
        except Exception:         # (its words went to console.log only, and cartshelf.log just stopped; SP 5 2026-12-24)
            logging.critical("CartShelf ended with an error", exc_info=True)
            raise
        if _TERM[0]:
            logging.info("closed by SIGTERM: exit 143 (the start script starts CartShelf again, not EmulationStation)")
            return 143
    return code[0]


_TERM = [False]
_QUICK_EXIT = [False]


def quick_exit(code) -> None:
    """The handheld: end without Python's own teardown (SP 5 2026-12-18 14:10: exit 143 logged after a SIGTERM, then a segfault
    one second later "Garbage-collecting, <no Python frame>": pygame / SDL objects freed after their subsystems were gone).
    Everything that matters is already done when main() returns (state saved, the CPU values put back in App.run's finally);
    the exit handlers still run (pygame.quit, cpu_boost.drop), the log is flushed, then os._exit with the same code, so the
    garbage collector never walks the half-closed pygame objects."""
    if code is None:
        code = 0
    elif not isinstance(code, int):
        code = 1
    try:
        from cartshelf import ending, sounds
        stuck = sounds.stuck() if ending.SKIP[0] else not sounds.let_go()
    except BaseException:  # noqa: BLE001
        stuck = False
    from cartshelf import ending
    if ending.SKIP[0]:
        pass                              # (pygame's own exit handler would take it down after all: App.run said why not)
    elif stuck:   # (SP 4 2026-12-19, rc4: pygame's exit handler waited for good on SDL's audio thread stuck in ALSA)
        logging.warning("exit %s without the exit handlers: the sound device is stuck closing", code)
    else:
        try:
            import atexit
            atexit._run_exitfuncs()
        except BaseException:  # noqa: BLE001 - the exit code is what the start script needs
            pass
    _flush_and_exit(code)


def _flush_and_exit(code) -> None:
    try:
        logging.shutdown()
        sys.stdout.flush()
        sys.stderr.flush()
    except BaseException:  # noqa: BLE001
        pass
    os._exit(code)


def _term_handler() -> None:
    """The handheld: a SIGTERM (a runner's kill, an install) ends CartShelf as before (state saved, a normal close) but with exit
    143, so custom.sh starts CartShelf again once no game runs instead of EmulationStation (SP 2 2026-12-10: SDL's own handler
    turned TERM into a quit event and an exit 0, which reads as "Exit to EmulationStation"). Set before pygame starts: SDL
    leaves a handler that isn't the default one in place."""
    import signal

    def on_term(signum, frame):
        if _TERM[0]:                  # a second TERM: the first didn't end it (SP 4 rc4: stuck in SDL's clean-up), end now
            logging.warning("second SIGTERM: exit 143 now")
            _flush_and_exit(143)
        _TERM[0] = True
        try:
            from cartshelf import ending
            ending.TERM[0] = True         # (143 is what the closing note says then)
            import pygame
            if pygame.display.get_init() or pygame.get_init():
                pygame.event.post(pygame.event.Event(pygame.QUIT))
                return
        except Exception:  # noqa: BLE001 - no event queue yet: end at once
            pass
        raise SystemExit(143)

    try:
        signal.signal(signal.SIGTERM, on_term)
    except (ValueError, OSError, AttributeError):    # not the main thread / no SIGTERM here
        pass


def _fault_log(data_dir) -> None:
    """The handheld: a hard crash (a segfault in pygame / SDL / a driver) writes every thread's Python stack into fault.log (SP 1
    2026-12-10: exit 139 with no traceback, ~8 s after a test's port ended). Kept small: a file over 256 KB starts again. Costs
    nothing while CartShelf runs."""
    from cartshelf import core_dump
    try:
        import faulthandler
        path = data_dir / "fault.log"
        if core_dump.last_run_crashed(path):
            logging.info(core_dump.after_crash(data_dir))   # the kernel log's end, before a hard reset loses it
            _CRASHED[0] = True
        if path.exists() and path.stat().st_size > 256 * 1024:
            path.unlink()
        f = open(path, "a", encoding="utf-8")
        f.write(f"--- CartShelf started {__import__('time').strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.flush()
        _FAULT[0] = f                       # kept open: faulthandler writes to its number
        faulthandler.enable(file=f, all_threads=True)
    except Exception as exc:  # noqa: BLE001 - never stops a start
        logging.warning("fault log not set up: %s", exc)
    for line in (core_dump.use_helper(data_dir), core_dump.tidy()):    # cores where the kernel can't write them; only the newest
        if line:
            logging.info(line)
    logging.info(core_dump.enable(data_dir))     # a native crash's core too (on unless the card is low or core_dumps says off)


_FAULT = [None]


def _game_logs(cfg) -> None:
    """The handheld, after CartShelf's own crash: its report zip (crash_report.py), shown at the first frame. (The old logs go once the
    shelf shows: gamelog.tidy_later.)"""
    if not _CRASHED[0]:
        return
    try:
        from cartshelf import game_memory, gamelog
        if game_memory.handheld(cfg) and gamelog.days(cfg) > 0:
            path = gamelog.own_crash_report(str(cfg.data_dir))
            logging.info("after a crash: report %s", path or "not written")
    except Exception as exc:  # noqa: BLE001 - never stops a start
        logging.warning("no report of the crash: %s", exc)


_CRASHED = [False]


def single_instance(path):
    """Hold a lock so only one CartShelf runs. 2026-11-19: two copies once ran at the
    same time on the device (one from boot, one from Ports); both took every button
    press and launched the same game twice. Returns the open lock file, False if
    another copy holds it, or None where locking isn't available (Windows)."""
    try:
        import fcntl
    except ImportError:
        return None
    f = open(path, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    return f   # kept open (and locked) until CartShelf exits


if __name__ == "__main__":
    _code = main()
    if _QUICK_EXIT[0]:
        quick_exit(_code)
    sys.exit(_code)
