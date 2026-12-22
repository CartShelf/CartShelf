"""CartShelf's own small background scripts on the handheld (device/knulli/*.sh), told apart from games, and the ones an update left
behind replaced (2026-12-22).

custom.sh starts wifi-wake.sh once at power-on, from the app folder CartShelf runs from then. The first built-in update of an install
under roms/ports puts the new version into system/cartshelf/app and starts it, while the helper runs on from the old folder. A shell
running a script under /userdata/roms is a game to rest.foreign_game, so CartShelf rested beside "a game" until the next power-on
(SP 5, 0.9.15 -> 0.9.17). So:
- is_helper: a command line that runs one of our scripts, from any CartShelf folder, is never a game;
- refresh: at a start, a helper of ours that isn't this version's is ended and this version's started. Only a process that certainly
  is ours (stale) gets a TERM, never a kill -9, and the Wi-Fi helper only while it does nothing but wait: ended between its Wi-Fi off
  and on, it would leave Wi-Fi off.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time

log = logging.getLogger(__name__)

APP = Path(__file__).resolve().parent.parent
# where custom.sh / CartShelf.sh look for CartShelf (pick_app)
APPS = ("/userdata/roms/ports/cartshelf/app", "/userdata/system/cartshelf/app",
        "/userdata/roms/ports/retroshelf/app", "/userdata/system/retroshelf/app")   # OLD-NAME: folders from before the rename
NAMES = frozenset(("cartshelf-loop.sh", "charger-pause.sh", "core-save.sh", "custom.sh", "game-exit-key.sh", "power-key.sh",
                   "ra-firewall.sh", "volume-key.sh", "wifi-wake.sh"))       # device/knulli/ (tests check the list)
WIFI, CHARGER = "wifi-wake.sh", "charger-pause.sh"
SHELLS = ("sh", "bash", "ash", "dash", "busybox")
_SCRIPT = re.compile(r"(/.+)/device/knulli/([^/]+)")

WAIT_S = 120.0       # the Wi-Fi helper is waited for this long until it only sleeps with a connection there; else the next start
STEP_S = 3.0         # ... looked at this often
IDLE_SLEEP_S = 10    # its wait between looks is `sleep 20`; the sleeps inside its work are 4 s at most
END_S = 3.0          # after a TERM


def script_of(args) -> tuple | None:
    """(app folder, script name) when this command line is a shell running one of CartShelf's scripts, else None."""
    args = [a for a in args if a]
    if len(args) < 2 or os.path.basename(args[0]) not in SHELLS:
        return None
    m = _SCRIPT.fullmatch(next((a for a in args[1:] if not a.startswith("-") and a not in SHELLS), ""))
    return (m[1], m[2]) if m and m[2] in NAMES else None


def is_helper(args) -> bool:
    return script_of(args) is not None


def _args(proc, pid) -> list:
    try:
        return (Path(proc) / str(pid) / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")
    except OSError:
        return []


def _certain(app: str) -> bool:
    """A CartShelf app folder: one of the known places, or a folder that holds the app."""
    return app in APPS or app == str(APP) or all(os.path.isfile(os.path.join(app, f)) for f in ("main.py", "cartshelf/__init__.py"))


def _current(proc, pid, script: Path) -> bool:
    """Is it this version's script? By its path, and by the file the shell holds open: after an update in the same folder that one
    is app.prev's, or deleted."""
    found = script_of(_args(proc, pid))
    if found is None or f"{found[0]}/device/knulli/{found[1]}" != str(script):
        return False
    fds = Path(proc) / str(pid) / "fd"
    try:
        links = [os.readlink(fds / n) for n in os.listdir(fds)]
    except OSError:
        return True                        # (can't tell: left alone)
    links = [x for x in links if script.name in x]
    return not links or any(os.path.realpath(x) == os.path.realpath(script) for x in links)


def running(name: str, mode: str, proc="/proc") -> list:
    """The pids of our helper `name` in its `mode` ("run", "watch"), started from a folder that certainly is CartShelf's."""
    out = []
    try:
        pids = sorted(int(d) for d in os.listdir(proc) if d.isdigit())
    except OSError:
        return out
    for pid in pids:
        args = _args(proc, pid)
        found = script_of(args)
        if found and found[1] == name and args[2:3] == [mode] and _certain(found[0]):
            out.append(pid)
    return out


def _waiting(proc, pid) -> bool:
    """The Wi-Fi helper is in its wait between two looks: its only child is a long `sleep`."""
    from .rest import _ppid
    try:
        kids = [d for d in os.listdir(proc) if d.isdigit() and _ppid(str(proc), int(d)) == pid]
    except OSError:
        return False
    args = _args(proc, kids[0]) if len(kids) == 1 else []
    try:
        return len(args) > 1 and "sleep" in [os.path.basename(a) for a in args[:2]] and \
            float(next(a for a in reversed(args) if a)) >= IDLE_SLEEP_S
    except ValueError:
        return False


def _connected(routes) -> bool:
    """There is a default route: the helper isn't in the middle of bringing Wi-Fi back (nor is Wi-Fi off by its own hand)."""
    try:
        lines = Path(routes).read_text(encoding="ascii", errors="replace").splitlines()[1:]
    except OSError:
        return False
    return any(x.split()[1:2] == ["00000000"] for x in lines)


def _end(proc, pid, name, mode, kill, sleep) -> bool:
    """TERM, then up to END_S for it to go. True when it is gone."""
    if pid not in running(name, mode, proc):
        return True
    try:
        kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except OSError as exc:
        log.warning("old helper %s (pid %d) not ended: %s", name, pid, exc)
        return False
    for _ in range(int(END_S / 0.1)):
        if pid not in running(name, mode, proc):
            return True
        sleep(0.1)
    log.warning("old helper %s (pid %d) is still there after a TERM: left alone", name, pid)
    return False


def refresh_wifi(data_dir, proc="/proc", app=APP, routes="/proc/net/route", popen=None, kill=os.kill, sleep=time.sleep) -> str:
    """The Wi-Fi helper of another version or folder ended and this one's started: "replaced", "later" (it was at work or there was
    no connection all the while: the next start looks again) or "" (nothing to do)."""
    script = Path(app) / "device" / "knulli" / WIFI
    if not script.is_file():
        return ""
    old = [p for p in running(WIFI, "run", proc) if not _current(proc, p, script)]
    if not old:
        return ""
    for pid in old:
        waited = 0.0
        while not (_connected(routes) and _waiting(proc, pid)):
            if pid not in running(WIFI, "run", proc):
                break
            if waited >= WAIT_S:
                log.info("the Wi-Fi helper from before the update is busy or there is no connection: replaced at a later start")
                return "later"
            sleep(STEP_S)
            waited += STEP_S
        if not _end(proc, pid, WIFI, "run", kill, sleep):
            return "later"
    if not running(WIFI, "run", proc):
        _start_wifi(script, data_dir, popen)
    log.info("the Wi-Fi helper from before the update replaced (pid %s)", ", ".join(map(str, old)))
    return "replaced"


def _start_wifi(script, data_dir, popen=None) -> None:
    """As custom.sh starts it at power-on; in its own session, so it stays while CartShelf is closed for a game."""
    (popen or subprocess.Popen)(["/bin/bash", str(script), "run", str(data_dir)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def refresh_charger(data_dir, proc="/proc", app=APP, kill=os.kill, sleep=time.sleep, start=None) -> str:
    """The same for the charger watcher (knulli_saver.py starts it again when its choice is set)."""
    script = Path(app) / "device" / "knulli" / CHARGER
    old = [p for p in running(CHARGER, "watch", proc) if not _current(proc, p, script)]
    if not old or not script.is_file():
        return ""
    if not all([_end(proc, p, CHARGER, "watch", kill, sleep) for p in old]):
        return "later"
    if start is None:
        from .knulli_saver import charger_watch as start
    start(data_dir)
    log.info("the charger watcher from before the update replaced")
    return "replaced"


def refresh(data_dir) -> None:
    for job in (refresh_charger, refresh_wifi):
        try:
            job(data_dir)
        except Exception as exc:  # noqa: BLE001 - a thread's error must not end the app
            log.warning("helpers not looked at (%s): %s", job.__name__, exc)


def start(data_dir) -> threading.Thread:
    """refresh on its own thread (it can wait minutes for the Wi-Fi helper's quiet moment; normal priority, which a helper inherits)."""
    t = threading.Thread(target=refresh, args=(data_dir,), name="own-helpers", daemon=True)
    t.start()
    return t
