"""Power off / Restart, safe for the SD card (owner, 2026-12-05: "Yes, check + harden").

Before the `sync` and the shutdown command (App._system), CartShelf's own background writers end first, so no file is
half-written when the card goes: the label threads, the start-up art preparation, the kept shells and shape sizes
(ArtCache.stop), the storage count, the RetroAchievements badge downloads, and the one-off job threads (rescans, the
device job, the update download ...). They get TOTAL_S in all (the menu is waiting on screen); whatever still runs then
is named in the log, and the shutdown goes on (it is the user's choice; the sync and Knulli's own shutdown still run).
A few things that otherwise wait for the App's end are written now: the perf log and an unsaved warmth setting.

Then flush_card: sync, and an fsync on the card that makes fuse-exfat write the card's metadata (see there).

If the shutdown then doesn't happen, reopen() lets the pictures load again (the rest starts again on its own when it is
next wanted), so CartShelf goes on as before with its "didn't work" note.
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)

TOTAL_S = 2.0


def step(name: str) -> None:
    """One line per step, with the seconds since the handheld started (custom.sh's stop part writes the same), so a slow power off
    shows where its time went."""
    from .handoff import uptime
    up = uptime()
    log.info("power: step %s at %s", name, "?" if up is None else "%.2f" % up)


def _one_shot_names() -> set:
    from . import handoff, storage_view
    return set(handoff.JOB_THREADS) | {"art-fetch", "ra-badges", storage_view.THREAD}


def _try(what, fn, *args):
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001 - one writer that won't stop never stops the power off
        log.exception("power: %s", what)
        return None


def stop_writers(app, total: float = TOTAL_S, now=time.monotonic) -> list:
    """Stop CartShelf's background writers and wait for them (at most `total` s in all). The names of what still runs
    (logged), [] when all of it has ended."""
    end = now() + total

    def left() -> float:
        return max(0.0, end - now())

    # 1) everything is asked to stop first, so they all wind down together
    storage = getattr(app, "_storage", None)
    if storage is not None:
        _try("storage count", storage.stop)
    from . import ra_badges
    _try("badges", ra_badges.cancel_all)
    updates = getattr(app, "_updates", None)
    if updates is not None:
        for u in updates:
            if hasattr(u, "_stop") and isinstance(u._stop, bool):
                u._stop = True                     # (self_update's download checks it between pieces; its .part is checked)
    # 2) what otherwise waits for the App's end
    perf = getattr(app, "perf", None)
    if perf is not None:
        _try("perf log", perf.flush)
    if getattr(app, "_warmth_save", None):
        from .config import save_setting
        try:
            save_setting(app.cfg, "warmth", app.cfg.warmth)
            app._warmth_save = None                # (written: the App's end needn't again)
        except Exception:  # noqa: BLE001
            log.exception("power: warmth")
    # 3) wait, all within `total`
    still = []
    art = getattr(getattr(app, "renderer", None), "art", None)
    if art is not None and _try("pictures", art.stop, left()) is False:
        still.append("pictures")
    if storage is not None:
        _try("storage count", storage.join, left())
    names = _one_shot_names()
    me = threading.current_thread()
    for t in threading.enumerate():
        if t is not me and t.name in names and t.is_alive():
            t.join(left())
            if t.is_alive():
                still.append(t.name)
    sounds = getattr(app, "sounds", None)
    maker = getattr(sounds, "_maker", None)
    if isinstance(maker, threading.Thread) and maker is not me and maker.is_alive():
        maker.join(left())                         # (the made sounds are kept on the card when it ends)
        if maker.is_alive():
            still.append("sounds")
    took = total - left()
    if still:
        log.warning("power: still running after %.1f s: %s (synced anyway)", took, ", ".join(sorted(set(still))))
    else:
        log.info("power: background writers ended (%.2f s)", took)
    return sorted(set(still))


def flush_card(path, call=None) -> bool:
    """Everything CartShelf wrote really on the card before the command (operator's read of Knulli, 2026-12-05): the games card
    is exFAT through FUSE (mount.exfat-fuse), and Knulli's halt ends with `umount -a -r -f`, which can abort the FUSE daemon
    with its card metadata unwritten; a plain sync only hands the kernel's pages to the daemon. fuse-exfat's fsync (v1.2.8 to
    master, read in its source) writes every changed directory entry (exfat_flush_nodes), the cluster bitmap (exfat_flush)
    and fsyncs the device: for the WHOLE card, whichever file is asked. So: sync (pages to the daemon), then fsync one of
    our own files on the card (`path`: state.json). True when the fsync worked."""
    import os
    import subprocess
    from pathlib import Path
    (call or subprocess.call)(["sync"])
    if path is None:
        log.warning("power: no state file to flush the card with (synced only)")
        return False
    for p in (Path(path), Path(path).parent):     # (no state.json yet: its folder; fuse-exfat's fsyncdir is the same flush)
        try:
            fd = os.open(str(p), os.O_RDONLY)
        except OSError:
            continue
        try:
            os.fsync(fd)
            log.info("power: card flushed (fsync %s)", p.name)
            return True
        except OSError as exc:
            log.warning("power: card flush (fsync %s) failed: %s", p, exc)
        finally:
            os.close(fd)
    log.warning("power: card not flushed (%s)", path)
    return False


def reopen(app) -> None:
    """The shutdown didn't happen: the pictures load again (stop_writers closed them)."""
    art = getattr(getattr(app, "renderer", None), "art", None)
    if art is not None and hasattr(art, "reopen"):
        _try("pictures again", art.reopen)
