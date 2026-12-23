"""A Steam game CartShelf started (2026-12-23): Steam only gets a link, so nothing of ours ends when the game does, and the cart came out at the
start, behind the loading screen. On Linux the game's own process is looked for among this user's: Steam runs every game under its "reaper", with
"SteamLaunch AppId=<number>" on the command line; without one, any process Steam gave the game's number to (SteamGameId). On Windows
Steam keeps the answer in the user's registry (HKCU\\Software\\Valve\\Steam: Apps\\<number>, "Running", and "RunningAppID"). It stands in for
playing.Playing. Nothing is written, stopped or asked of Steam.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time

from .. import awake

log = logging.getLogger(__name__)
LOOK_S = 0.5
WAIT_S = 180.0             # Steam may start, sync saves or prepare the game first; not seen by then: it didn't start, or can't be told
_LINK = re.compile(r"^steam://(?:rungameid|run)/(\d+)", re.I)


def number(uri: str) -> int | None:
    """The number Steam's processes carry for this link; a game added to Steam by hand has it in the upper half."""
    m = _LINK.match(uri or "")
    n = int(m.group(1)) if m else 0
    return (n >> 32 if n >> 32 else n) or None


def _read(path: str) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(1 << 17)
    except OSError:                      # gone meanwhile, or another user's
        return b""


def running(n: int, proc: str = "/proc", known: int | None = None) -> int | None:
    """A process of that game, or None. `known`: the one found last time, looked at first."""
    launch, given = b"AppId=%d" % n, b"SteamGameId=%d" % n

    def reaper(pid) -> bool:
        words = _read(f"{proc}/{pid}/cmdline").split(b"\0")
        return b"SteamLaunch" in words and launch in words
    if known is not None and reaper(known):
        return known
    try:
        pids = [int(d) for d in os.listdir(proc) if d.isdigit()]
    except OSError:
        return None
    for pid in pids:
        if reaper(pid):
            return pid
    me = os.getpid()
    return next((pid for pid in pids if pid != me and given in _read(f"{proc}/{pid}/environ").split(b"\0")), None)


def running_windows(n: int, known: int | None = None, value=None) -> int | None:
    """The same from Steam's own notes in the registry: the game's number while it runs, else None."""
    value = value or _registry
    return n if value(rf"{_STEAM}\Apps\{n}", "Running") == 1 or value(_STEAM, "RunningAppID") == n else None


_STEAM = r"Software\Valve\Steam"


def _registry(key: str, name: str):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


class SteamPlaying:
    asked, proc, code, secs = False, None, 0, None

    def __init__(self, game, n: int, look=running, sleep=time.sleep, clock=time.monotonic, trusted: bool = True):
        self.game, self.number, self.started, self.ended = game, n, time.time(), None
        self.seen, self.drawn = None, 0.0               # slot_show.py
        self.there = False                              # its process was seen: until then another game may be started
        self.never = False                              # it never was
        self._trusted = trusted
        self._dropped = False
        self._how = look, sleep, clock
        threading.Thread(target=self._watch, name="steam-game", daemon=True).start()

    @property
    def holds(self) -> bool:
        """It keeps another game from starting. Not on Windows: a note Steam left behind (it crashed) would do so for good, and a click on the
        same game goes to Steam again, which knows best."""
        return self.there and self._trusted

    def drop(self) -> None:
        self._dropped = True

    def _watch(self) -> None:
        look, sleep, clock = self._how
        began, pid = clock(), None
        while not self._dropped:
            pid = look(self.number, known=pid)
            if pid is not None:
                if not self.there:
                    self.started, since = time.time(), awake.now()
                    self.there = True
                    log.info("Steam game %d runs", self.number)
            elif self.there:
                sleep(LOOK_S)
                if look(self.number) is None:           # (a launcher may hand over to the game)
                    self.secs = awake.since(since)
                    log.info("Steam game %d has ended", self.number)
                    self.ended = time.time()            # last: it says "done"
                    return
            elif clock() - began >= WAIT_S:
                log.info("Steam game %d wasn't seen", self.number)
                self.never = True
                self.ended = time.time()
                return
            sleep(LOOK_S)


def start(uri: str, game, platform: str | None = None):
    """The game to wait for, or None: another system, or not one of Steam's links."""
    import sys
    system, n = platform or sys.platform, number(uri)
    if not n or not system.startswith(("linux", "win32")):
        return None
    return SteamPlaying(game, n) if system.startswith("linux") else SteamPlaying(game, n, look=running_windows, trusted=False)
