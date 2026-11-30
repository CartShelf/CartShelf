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

from cartshelf.config import load_config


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
        return 0

    code = [0]

    def start():
        from cartshelf.app import App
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
        start()
    return code[0]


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
    sys.exit(main())
