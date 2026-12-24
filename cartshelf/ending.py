"""The last moments of CartShelf on the handheld (2026-12-25: exit 139 as it closed, five times on two SPs, each time in a thread that
was still busy, each time after everything was saved).

`stop`   every background job is told to end at once, before anything is put away.
`note`   once all is saved: <data>/handoff/closing holds the exit code CartShelf is about to end with. If it crashes after that, the
         start loop (device/knulli/cartshelf-loop.sh) goes on as if it had ended that way: a game that was being started still starts.
`busy`   the threads still at work after a short wait. While there are any, pygame isn't taken down under them: CartShelf ends without
         that clean-up (`SKIP`; main.quick_exit) and the kernel takes back the screen, the sound and the memory, as after a kill."""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

TERM = [False]          # ending because of a SIGTERM (main.py): the exit code is 143, whatever App.run returns
SKIP = [False]          # pygame's clean-up is left out (main.quick_exit too)
NOTE = "closing"
WAIT_S = 0.3
PATIENT = {"perf-watchdog", "levels", "remote-status", "foreign-game"}    # they only look at a file or the clock now and then


def stop(app) -> None:
    """Tell the jobs that download, draw or read pictures to end. Nothing here waits."""
    for job in (app.job, getattr(getattr(app, "poster_pick", None), "job", None)):
        flag = getattr(job, "_cancel", None)       # (scraper.ScrapeJob, ArtFetch; the flag itself: ArtFetch.cancel waits for its writing)
        if flag is not None:
            flag.set()
    if app.preload is not None:
        app.preload.stop()


def note(data_dir, code: int) -> None:
    if os.environ.get("CARTSHELF_HANDOFF") is None:           # (not started by the start loop: nobody reads it)
        return
    try:
        path = Path(data_dir) / "handoff" / NOTE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{143 if TERM[0] else int(code or 0)}\n", encoding="ascii")
    except OSError as exc:
        log.warning("closing note not written: %s", exc)


def busy(wait: float = WAIT_S, clock=time.monotonic) -> list:
    """Names of the threads still at work, after at most `wait` s. One that waits for work (threading.py's own wait) isn't."""
    end = clock() + wait
    while True:
        frames = sys._current_frames()
        names = []
        for t in threading.enumerate():
            if t in (threading.current_thread(), threading.main_thread()) or t.name in PATIENT:
                continue
            at = frames.get(t.ident)
            if at is None or os.path.basename(at.f_code.co_filename) == "threading.py" and at.f_code.co_name == "wait":
                continue
            names.append(t.name)
        del frames
        if not names or clock() >= end:
            return names
        time.sleep(0.02)
