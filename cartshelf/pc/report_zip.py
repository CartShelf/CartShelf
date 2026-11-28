"""RetroShelf-report.zip, kept up to date by CartShelf itself (owner, 2026-11-25: "I want this report to auto save when the program runs and starts  [RENAME-STEP2]
logging stuff"; "for the friend build can it save in the folder where they ran the EXE from?"). A friend sends it; nothing is sent by itself.

Where: beside RetroShelf.exe for the zip and the friend build; the data folder (%APPDATA%\\RetroShelf) for the installed one (setup), a source run, and  [RENAME-STEP2]
whenever the program's folder can't be written or is only in the cloud (said in retroshelf.log).  [RENAME-STEP2]
When: at start (after the first lines of the log), after every scan, and on the way out after a crash. On its own thread, never while a game runs, and
only when one of its files changed.
What: the last 3 scan-report.txt, retroshelf.log (its last RUNS runs, from retroshelf.log.1 too, at most LOG_CAP; friend report 2026-11-28),  [RENAME-STEP2]
crash.log, fault-last.log (when there), and about.txt: the log's last error line on top, CartShelf's version, Windows' version, the screen's size,
which build, the controllers last named in the log and the versions of the first and last run in it. Settings are never in it. In the logs: the Windows user name is "<user>", a path is "...\\file", log-ins, keys, passwords,
tokens and an address's query are "***" (pc/crash_log's rules).
"""
from __future__ import annotations

import logging
import os
import re
import sys
import threading
import zipfile
from pathlib import Path

log = logging.getLogger(__name__)

NAME = "CartShelf-report.zip"
LOGS = ("cartshelf.log", "crash.log", "fault-last.log")
REPORTS = ("scan-report.txt", "scan-report-1.txt", "scan-report-2.txt")
MOST_LOG = 2 << 20                 # the end of a log that is bigger (the newest part)
RUNS = 3                           # retroshelf.log: only the last runs of CartShelf ...  # RENAME-STEP2
LOG_CAP = 512 << 10                # ... and at most this much of them (the newest part)
RUN_START = re.compile(r"\broot: roms=.* data=")                                   # main.py's first line of every run
VERSION = re.compile(r"\bversion=(\S+)")
ERROR = re.compile(r"\s(ERROR|CRITICAL)\s")
PADS = re.compile(r"controllers (?:at start: |changed: .* \| now \d+: )(.*)$")     # inputs.Input._log_pads
_BAD = r'\\/:*?"<>|=\r\n'
PATH = re.compile(rf"(?:(?<![A-Za-z])[A-Za-z]:|\\\\[^{_BAD}]+)[\\/](?:[^{_BAD}]*[\\/])*([^{_BAD}]*)")
_lock = threading.Lock()
_last: dict = {"sig": None}


# -- the build, and where the zip goes ---------------------------------------------------------------------------------------------------------------

def program_dir() -> Path | None:
    """The folder RetroShelf.exe is in; None for a source run."""  # RENAME-STEP2
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None


def build_kind(folder: Path | None = None) -> str:
    """ "installed" (setup: its uninstaller is beside it), "friend" (the friend build's marker is), "zip", or "source"."""
    folder = program_dir() if folder is None else folder
    if folder is None:
        return "source"
    try:
        if any(folder.glob("unins*.exe")):
            return "installed"
        from .demo_games import MARKER
        if (folder / MARKER).is_file():
            return "friend"
    except OSError:
        pass
    return "zip"


def _writable(folder: Path) -> bool:
    """A file can really be made there (Program Files, a read-only folder, Controlled folder access: no); a folder only in the cloud: no."""
    from . import rom_places
    try:
        attrs = rom_places._attributes(folder)
        if attrs is None or attrs & (0x1000 | 0x40000 | 0x400000):      # OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS
            return False
        probe = folder / f".cartshelf-write-{os.getpid()}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def where(data_dir, folder: Path | None = None, kind: str | None = None) -> Path:
    """The folder the zip goes in (see the module's words)."""
    folder = program_dir() if folder is None else folder
    kind = build_kind(folder) if kind is None else kind
    if kind in ("zip", "friend") and folder is not None:
        if _writable(folder):
            return folder
        log.info("report: the program's folder can't be written: %s goes in the data folder", NAME)
    return Path(data_dir)


# -- what goes in ------------------------------------------------------------------------------------------------------------------------------------

def _people() -> list:
    out = set()
    for v in (os.environ.get("USERNAME"), os.path.basename(os.environ.get("USERPROFILE") or "")):
        if v and len(v) >= 2:
            out.add(v)
    return sorted(out, key=len, reverse=True)


def scrub(text: str, data_dir, people: list | None = None) -> str:
    """A log's words as they may go to someone: paths "...\\file", the user name "<user>", log-ins / keys / tokens / queries "***"."""
    from . import crash_log
    people = _people() if people is None else people
    secret = crash_log._values(data_dir)
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        for v in secret:
            line = line.replace(v, "***")
        line = PATH.sub(lambda m: "...\\" + m.group(1), line)
        line = crash_log.SECRET.sub("***", crash_log.QUERY.sub("?***", crash_log.WHO.sub("//***@", line)))
        for who in people:
            line = re.sub(re.escape(who), "<user>", line, flags=re.IGNORECASE)
        out.append(line)
    return "\n".join(out)


def _read(path: Path) -> str:
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - MOST_LOG))
        data = f.read()
    text = data.decode("utf-8", "replace")
    return ("(the start of this log was left out: only its newest part)\n" + text.split("\n", 1)[-1]) if size > MOST_LOG else text


def runs(data_dir) -> list:
    """retroshelf.log.1 (pc/log_rotate's file before) and retroshelf.log, split into CartShelf's runs at their first line; the oldest first. Text  [RENAME-STEP2]
    before the first run's line (the end of a run whose start was turned over) is a run of its own."""
    text = ""
    for name in ("cartshelf.log.1", "cartshelf.log"):
        p = Path(data_dir) / name
        try:
            if p.is_file():
                got = _read(p)
                text += got if not got or got.endswith("\n") else got + "\n"
        except OSError:
            continue
    out: list = [[]]
    for line in text.replace("\r\n", "\n").split("\n"):
        if RUN_START.search(line) and out[-1]:
            out.append([])
        out[-1].append(line)
    return ["\n".join(r).strip("\n") for r in out if any(x.strip() for x in r)]


def log_report(all_runs: list) -> str:
    """The retroshelf.log that goes in the zip: the last RUNS runs, at most LOG_CAP bytes (the newest part)."""  # RENAME-STEP2
    kept = all_runs[-RUNS:]
    head = f"(only the last {RUNS} runs of CartShelf: {len(all_runs) - RUNS} older left out)\n" if len(all_runs) > RUNS else ""
    text = "\n".join(kept) + ("\n" if kept else "")
    data = text.encode("utf-8")
    if len(data) > LOG_CAP:
        text = data[-LOG_CAP:].decode("utf-8", "ignore").split("\n", 1)[-1]
        head += "(the start of this log was left out: only its newest part)\n"
    return head + text


def from_log(kept: list) -> str:
    """about.txt's lines read from the log's last runs: the controllers last named, and the first and last run's versions."""
    lines = "\n".join(kept).split("\n")
    pads = next((m.group(1) for line in reversed(lines) for m in [PADS.search(line)] if m), None)
    firsts = [r.split("\n", 1)[0] for r in kept]
    versions = [m.group(1) for line in firsts if RUN_START.search(line) for m in [VERSION.search(line)] if m]
    said = f"runs in this report: {len(kept)}"
    if versions:
        said += f" (first: {versions[0]}, last: {versions[-1]})"
    return f"controllers: {pads if pads is not None else 'not named in the log'}\n{said}\n"


def last_error(kept: list) -> str:
    """The log's last ERROR / CRITICAL line, for the top of about.txt."""
    for r in reversed(kept):
        for line in reversed(r.split("\n")):
            if ERROR.search(line):
                return f"last error: {line.strip()}\n"
    return "last error: none in these runs\n"


def about(kind: str, kept: list | None = None) -> str:
    """about.txt; `kept`: the log's runs in the zip (their last error on top, the controllers and versions below)."""
    import platform
    from .. import __version__
    try:
        from ..display_mode import desktop_size
        w, h = desktop_size()
        screen = f"{w} x {h}"
    except Exception:                               # noqa: BLE001 - no window yet (the start's report): Windows' own numbers
        screen = "unknown"
        if os.name == "nt":
            try:
                import ctypes
                w, h = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
                screen = f"{w} x {h} (Windows' main screen, scaled)" if w and h else screen
            except (OSError, AttributeError):
                pass
    return ((last_error(kept) if kept is not None else "") +
            f"CartShelf {__version__}\nbuild: {kind}\nWindows: {platform.release()} {platform.version()} {platform.machine()}\n"
            f"screen: {screen}\nPython: {platform.python_version()}\n" + (from_log(kept) if kept is not None else ""))


def _sources(data_dir) -> list:
    d = Path(data_dir)
    return [d / n for n in REPORTS + LOGS + ("cartshelf.log.1",) if (d / n).is_file()]


def _signature(files: list) -> tuple:
    out = []
    for p in files:
        try:
            st = p.stat()
            out.append((p.name, st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    return tuple(out)


def write(data_dir, folder: Path | None = None, kind: str | None = None, force: bool = False) -> Path | None:
    """Make the zip now, when a file in it changed (or force). Never raises: None = not written (said in the log)."""
    try:
        with _lock:
            kind = build_kind(folder if folder is not None else program_dir()) if kind is None else kind
            files = _sources(data_dir)
            sig = (kind, _signature(files))
            target = where(data_dir, folder, kind) / NAME
            if not force and sig == _last["sig"] and target.is_file():
                return target
            people = _people()
            part = target.with_name(NAME + ".part")
            all_runs = runs(data_dir)
            kept = all_runs[-RUNS:]
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("about.txt", scrub(about(kind, kept), data_dir, people))
                if all_runs:
                    z.writestr("cartshelf.log", scrub(log_report(all_runs), data_dir, people))
                for p in files:
                    if p.name.startswith("cartshelf.log"):
                        continue                                # (above: its last runs, from both files)
                    try:
                        z.writestr(p.name, scrub(_read(p), data_dir, people))
                    except OSError as exc:
                        z.writestr(p.name, f"(not read: {type(exc).__name__})\n")
            from .. import safe_fs
            safe_fs.replace(part, target)                       # (as scan_report: a virus scanner holding the file for a moment)
            _last["sig"] = sig
            return target
    except Exception:                                   # noqa: BLE001 - a report is never worth a failure
        log.exception("report: %s not written", NAME)
        return None


def refresh(data_dir, playing: bool = False) -> threading.Thread | None:
    """write() on a thread of its own; nothing while a game runs (the next scan or start does it)."""
    if playing:
        return None
    return start(write, "report-zip", data_dir)


_threads: list = []                # the writers still at work (start()), so the program's end and tests can wait for them
_threads_lock = threading.Lock()


def start(target, name: str, *args) -> threading.Thread:
    """A writer of the data folder's reports on a thread of its own (daemon), counted for wait()."""
    t = threading.Thread(target=target, args=args, name=name, daemon=True)
    with _threads_lock:
        _threads[:] = [x for x in _threads if x.is_alive()]
        _threads.append(t)
    t.start()
    return t


def wait(timeout: float = 5.0) -> bool:
    """Let the writers finish (at most `timeout` s in all): on the way out (App.run's end) and before a test's folder is removed; else a half-made
    RetroShelf-report.zip.part can be left, or be open while its folder goes (a test's rmtree failed on it, 2026-11-27). True = none still at work."""  # RENAME-STEP2
    import time
    end = time.monotonic() + timeout
    with _threads_lock:
        busy = list(_threads)
    for t in busy:
        if t is not threading.current_thread():
            t.join(max(0.0, end - time.monotonic()))
    left = [t.name for t in busy if t.is_alive() and t is not threading.current_thread()]
    if left:
        log.warning("report: still writing after %.0f s: %s", timeout, ", ".join(left))
    return not left
