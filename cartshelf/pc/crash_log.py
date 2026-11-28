"""PC: an error nothing caught is written down before CartShelf goes (2026-11-24: the .exe has no console, its box was the only trace).
<data>/crash.log, the newest last, at most KEEP of them; retroshelf.log has it too. The built program says so in a box and ends (no second box by  [RENAME-STEP2]
PyInstaller). A hard crash (in pygame, a driver): fault.log, by Python's faulthandler; what the last run left is fault-last.log. "closed" in retroshelf.log =  [RENAME-STEP2]
a normal end; a program that is stopped from outside (Task Manager, a virus scanner) writes nothing, so that line is missing.

A user may send these files to someone: log-ins, keys, the query of an address and the home folder's name never go in (clean). Nothing is sent by itself."""
from __future__ import annotations

import json
import logging
import platform
import re
import sys
import threading
import time
import traceback
from pathlib import Path
from urllib.parse import quote, quote_plus

NAME, KEEP, RULE = "crash.log", 10, "=" * 60
FAULTS, LAST = "fault.log", "fault-last.log"
SECRET = re.compile(r"""(?ix) (?<![\w-]) (?! \w* (?:Error|Exception) \b) [\w-]* (?: pass | pwd | secret | token | key | ssid | auth | cookie | credential |
                        devid | session ) [\w-]* ["']? \s* [=:] .* """)                # (KeyError: is an error's name)
QUERY = re.compile(r"\?[\w%.\[\]-]+=.*")          # an address's query, to the end of the line (a value may hold spaces)
WHO = re.compile(r"//[^/\s@]+@")                      # an address's user:password@
_file: list = [None]
log = logging.getLogger(__name__)


def _values(data_dir) -> list:
    """The log-ins themselves, as they may stand in an error's words."""
    try:
        raw = json.loads((Path(data_dir) / "accounts.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    found = {v for v in raw.values() if isinstance(v, str) and len(v) > 2} if isinstance(raw, dict) else set()
    return sorted({w for v in found for w in (v, quote(v), quote(v, safe=""), quote_plus(v), repr(v)[1:-1], json.dumps(v)[1:-1])}, key=len, reverse=True)


def _home(words: str) -> str:
    home = str(Path.home())
    for h in {home, home.replace("\\", "\\\\"), home.replace("\\", "/")}:
        words = re.sub(re.escape(h), "~", words, flags=re.IGNORECASE)
    return words


def clean(kind, value, tb, data_dir) -> str:
    """The traceback without anything secret. Our own source lines stay as they are; an error's words are cut."""
    secret = _values(data_dir)
    out = []
    for part in traceback.TracebackException(kind, value, tb).format():
        for v in secret:
            part = part.replace(v, "***")
        if not part.startswith('  File "'):
            part = "\n".join(SECRET.sub("***", QUERY.sub("?***", WHO.sub("//***@", line))) for line in part.split("\n"))
        out.append(_home(part))
    return "".join(out)


def write(data_dir, kind, value, tb, where: str = "") -> None:
    """Never raises."""
    try:
        from .. import __version__
        words = clean(kind, value, tb, data_dir)
        log.error("not caught%s:\n%s", where, words)
        path = Path(data_dir) / NAME
        old = path.read_text(encoding="utf-8", errors="replace").split(RULE + "\n")[1:] if path.is_file() else []
        head = f"CartShelf {__version__}, {time.strftime('%Y-%m-%d %H:%M:%S')}, {platform.platform()}, " \
               f"{'program' if getattr(sys, 'frozen', False) else 'source'}{where}\n"
        path.write_text("".join(RULE + "\n" + x for x in [*old, head + words][-KEEP:]), encoding="utf-8")
    except Exception:  # noqa: BLE001 - the error itself goes on
        pass


def threads(data_dir) -> None:
    """A thread's error ends only the thread: written down too. The built program has no console for what was there before."""
    was = threading.excepthook

    def hook(args):
        if args.exc_type is not SystemExit:
            write(data_dir, args.exc_type, args.exc_value, args.exc_traceback, f", thread {getattr(args.thread, 'name', '?')}")
        if sys.stderr is not None:
            was(args)
    threading.excepthook = hook


def faults(data_dir) -> None:
    """Hard crashes to fault.log, all threads. Never raises; a folder that can't be written = none. A second CartShelf can't take the first one's
    (Windows: the open file isn't renamed) and adds to it."""
    import faulthandler
    path = Path(data_dir) / FAULTS
    try:
        if path.is_file() and path.stat().st_size:
            path.replace(path.with_name(LAST))
            log.warning("the last run ended in a hard crash or had one: %s", LAST)
    except OSError:
        pass
    try:
        _file[0] = open(path, "a", encoding="utf-8")           # (kept open: faulthandler writes to its number)
        faulthandler.enable(file=_file[0], all_threads=True)
    except Exception:  # noqa: BLE001
        log.warning("no %s", FAULTS)


def box(data_dir, report=None) -> None:
    """The built program only: there is no console to say it. `report`: where RetroShelf-report.zip was saved (pc/report_zip.py), to send."""  # RENAME-STEP2
    try:
        import ctypes
        import pygame
        pygame.display.quit()                      # not behind a full-screen window
        ctypes.windll.user32.MessageBoxW(None, "CartShelf ran into a problem and has to close.\n\n"
                                         f"What happened is written in:\n{Path(data_dir) / NAME}"
                                         + (f"\n\nA report was saved, to send to whoever helps you:\n{report}" if report else ""),
                                         "CartShelf", 0x10 | 0x10000)   # (an error; in front)
    except Exception:  # noqa: BLE001
        pass


def run(data_dir, go) -> None:
    """go(); an error it doesn't catch is written down and goes on (the source), or is said in a box and ends the program (the built one)."""
    threads(data_dir)
    faults(data_dir)
    try:
        go()
        log.info("closed")
    except SystemExit:
        log.info("closed")
        raise
    except Exception:
        write(data_dir, *sys.exc_info())
        from . import report_zip
        saved = report_zip.write(data_dir, force=True)         # (now, on this thread: the program is about to end)
        if not getattr(sys, "frozen", False):
            raise
        box(data_dir, saved)
        sys.exit(1)
