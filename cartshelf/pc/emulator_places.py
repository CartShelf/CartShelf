"""Where the user's emulators may be, when nothing says it (owner, 2026-11-25): looked through once, reading only, cheapest first:
  1. Windows' App Paths;  2. the uninstall list (its InstallLocation and DisplayIcon only: an UninstallString is never read);
  3. the Start menu's and the desktop's shortcuts (their target, read from the file);  4. RetroArch in a Steam library;
  5. folders people use (Emulators, Emulation, Games ... on each drive; Desktop, Documents, Downloads), two levels deep.
Nothing found is ever started to see what it is: names only (emulator_list.py). Links, network places and folders that are only in the cloud are left
alone; a time and a number of folders are its limit, each folder people use has its share of it. A game's start never waits for it: what is known so
far counts, the rest comes while the search goes on (its own thread). Off unless RetroShelf.exe switched it on (tools/pc_main.py), so no test reads this PC.  [RENAME-STEP2]
"""
from __future__ import annotations

import logging
import os
import struct
import threading
import time
from pathlib import Path

from . import emulator_list

log = logging.getLogger(__name__)

ENV = "CARTSHELF_FIND_EMULATORS"     # "1" = may look (RetroShelf.exe only)  # RENAME-STEP2
MOST_DIRS, MOST_S = 3000, 10.0        # folders people use; seconds for all of it
USUAL = ("Emulators", "Emulator", "Emulation", "Emus", "Games", r"Games\Emulators", r"Games\Emulation", r"Emulation\tools\launchers")
HOME = ("Desktop", "Documents", "Downloads", r"Documents\Emulators", r"Documents\Emulation", "Emulators", "Emulation")
STEAM = {"RETROARCH": r"RetroArch\retroarch.exe"}
_SKIP_DIRS = {"node_modules", ".git", "__pycache__", "venv", ".venv", "steamapps", "windowsapps", "$recycle.bin", "system volume information"}
# hidden, system, a link, or (a folder that is) only in the cloud: FILE_ATTRIBUTE_HIDDEN, SYSTEM, REPARSE_POINT, OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS
_ELSEWHERE = 0x400 | 0x1000 | 0x40000 | 0x400000
_LEAVE = 0x2 | 0x4 | _ELSEWHERE
_DRIVES: dict = {}                    # "C" -> it is in this PC (or plugged into it)


def _here(path) -> bool:
    """On a drive of this PC: not the network (a mapped letter is asked what it is, not looked into), not a disc."""
    text = str(path)
    if text[1:3] not in (":\\", ":/"):
        return False
    letter = text[0].upper()
    if letter not in _DRIVES:
        _DRIVES[letter] = _kind(letter) in (2, 3)        # removable, fixed
    return _DRIVES[letter]


def _kind(letter: str) -> int:
    try:
        import ctypes
        return int(ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\"))
    except (OSError, AttributeError):
        return 0


def _plain(path) -> bool:
    """A folder to look into: on this PC, and neither it nor one it lies in is a link or only in the cloud."""
    if not _here(path):
        return False
    p = Path(path)
    for part in (p, *p.parents):
        try:
            st = os.lstat(part)
        except (OSError, ValueError):
            return False
        if getattr(st, "st_file_attributes", 0) & _ELSEWHERE:
            return False
    return True


def there(path) -> bool:
    """A program that is there now. Never raises."""
    try:
        return _here(path) and Path(path).is_file()
    except (OSError, ValueError):
        return False


def lnk_target(path) -> str | None:
    """A shortcut's local target (MS-SHLLINK: header, ID list, LinkInfo); None = none, or not readable."""
    try:
        with open(path, "rb") as f:
            data = f.read(1 << 16)
        if len(data) < 76 or struct.unpack_from("<I", data, 0)[0] != 0x4C:
            return None
        flags, pos = struct.unpack_from("<I", data, 20)[0], 76
        if flags & 0x01:
            pos += 2 + struct.unpack_from("<H", data, pos)[0]
        if not flags & 0x02:
            return None
        _, header, info = struct.unpack_from("<III", data, pos)
        if not info & 0x01:
            return None
        if header >= 0x24:
            at = pos + struct.unpack_from("<I", data, pos + 28)[0]
            end = at
            while data[end:end + 2] not in (b"\0\0", b""):
                end += 2
            return data[at:end].decode("utf-16-le", "replace") or None
        at = pos + struct.unpack_from("<I", data, pos + 16)[0]
        return data[at:data.index(b"\0", at)].decode("mbcs" if os.name == "nt" else "latin-1", "replace") or None
    except (OSError, struct.error, ValueError):
        return None


class Windows:
    """What this PC says. (Tests hand in their own.)"""

    def __init__(self):
        import winreg
        self.w = winreg

    def _keys(self, hive, path):
        w = self.w
        try:
            with w.OpenKey(hive, path) as k:
                for i in range(5000):
                    try:
                        yield path + "\\" + w.EnumKey(k, i)
                    except OSError:
                        return
        except OSError:
            return

    def _value(self, hive, path, name):
        try:
            with self.w.OpenKey(hive, path) as k:
                got = self.w.QueryValueEx(k, name)[0]
            return got if isinstance(got, str) else ""
        except OSError:
            return ""

    def app_paths(self):
        base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
        for hive in (self.w.HKEY_CURRENT_USER, self.w.HKEY_LOCAL_MACHINE):
            for key in self._keys(hive, base):
                yield self._value(hive, key, "")

    def installed(self):
        """(InstallLocation, DisplayIcon) of each program in the uninstall list. No other value is read."""
        base = r"Microsoft\Windows\CurrentVersion\Uninstall"
        for hive, path in ((self.w.HKEY_CURRENT_USER, "Software\\" + base), (self.w.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + base),
                           (self.w.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + base)):
            for key in self._keys(hive, path):
                yield self._value(hive, key, "InstallLocation"), self._value(hive, key, "DisplayIcon")

    def shortcut_folders(self):
        env = os.environ
        menu = r"Microsoft\Windows\Start Menu\Programs"
        return [Path(p) for p in (os.path.join(env.get("APPDATA") or "\0", menu), os.path.join(env.get("ProgramData") or "\0", menu),
                                  os.path.join(env.get("USERPROFILE") or "\0", "Desktop"), os.path.join(env.get("PUBLIC") or "\0", "Desktop")) if "\0" not in p]

    def steam(self):
        from . import steam
        root = steam.find_root()
        return [Path(p) / "steamapps" / "common" for p in steam.library_paths(root)] if root is not None else []

    def usual(self):
        import ctypes
        import string
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        drives = [f"{c}:\\" for i, c in enumerate(string.ascii_uppercase) if mask & (1 << i) and _here(f"{c}:\\")]
        home = os.environ.get("USERPROFILE")
        return ([Path(home) / h for h in HOME] if home else []) + [Path(d) / u for d in drives for u in USUAL]


def _local(text) -> str:
    """A path as Windows wrote it somewhere: no quotes, no icon number; "" for the network, or nothing."""
    text = str(text or "").strip()
    if text.startswith('"'):
        text = text[1:].partition('"')[0]
    elif text.rpartition(",")[2].strip().lstrip("-").isdigit():
        text = text.rpartition(",")[0]
    text = os.path.expandvars(text.strip())
    return text if _here(text) else ""


def _entries(folder):
    try:
        with os.scandir(folder) as it:
            return list(it)
    except (OSError, ValueError):
        return []


def _leave(entry) -> bool:
    try:
        st = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    return bool(getattr(st, "st_file_attributes", 0) & _LEAVE) or entry.is_symlink()


class Index:
    """emulator id -> its programs, the most certain place first. It fills while the search goes on; `done`: that was all."""

    def __init__(self, here, clock=time.monotonic, run=True):
        self.here, self.clock, self.found, self.seen = here, clock, {}, set()
        self.dirs, self.done, self.end = 0, False, None
        if run:
            self.run()

    def run(self) -> None:
        self.end = self.clock() + MOST_S
        for job in (self._app_paths, self._installed, self._shortcuts, self._steam, self._usual):
            try:
                if not self._late():
                    job()
            except Exception as exc:   # noqa: BLE001 - one place that can't be read is no reason to find nothing
                log.info("emulators: %s not read (%s)", job.__name__[1:], exc)
        self.done = True

    def _late(self) -> bool:
        return self.clock() > self.end

    def _take(self, path) -> None:
        text = str(path)
        if not _here(text):
            return
        name = text.replace("/", "\\").rpartition("\\")[2]
        for e in emulator_list.by_program(name):
            key = e.id, os.path.normcase(os.path.normpath(text))
            if key in self.seen:
                continue
            self.seen.add(key)
            p = Path(os.path.normpath(text))
            try:
                good = p.is_file() and all((p.parent / n).exists() for n in e.needs)
            except (OSError, ValueError):              # no permission, a drive that doesn't answer: this one only
                good = False
            if good:
                self.found.setdefault(e.id, []).append(p)

    def _app_paths(self):
        for text in self.here.app_paths():
            if self._late():
                return
            self._take(_local(text))

    def _installed(self):
        for place, icon in self.here.installed():
            if self._late():
                return
            self._take(_local(icon))
            folder = _local(place)
            if folder and _plain(folder):
                self._folder(folder)

    def _folder(self, folder) -> list:
        """The programs in it; the folders in it, to go on."""
        more = []
        for e in _entries(folder):
            try:
                low = e.name.lower()
                if low.endswith(".exe"):
                    if emulator_list.by_program(low) and not _leave(e):
                        self._take(e.path)
                elif e.is_dir(follow_symlinks=False) and low not in _SKIP_DIRS and not _leave(e):
                    more.append(e.path)
            except OSError:
                continue
        return more

    def _shortcuts(self):
        n = 0
        for folder in self.here.shortcut_folders():
            todo = [(str(folder), 0)] if _plain(folder) else []
            while todo and n < MOST_DIRS and not self._late():
                at, deep = todo.pop()
                n += 1
                for e in _entries(at):
                    try:
                        if e.name.lower().endswith(".lnk"):
                            if not _leave(e):                   # (one that is only in the cloud isn't opened)
                                self._take(_local(lnk_target(e.path)))
                        elif deep < 3 and "." not in e.name[-5:] and e.is_dir(follow_symlinks=False) and not _leave(e):
                            todo.append((e.path, deep + 1))
                    except OSError:
                        continue

    def _steam(self):
        for common in self.here.steam():
            for rel in STEAM.values():
                self._take(Path(common) / rel)

    def _usual(self):
        was, roots = {k: len(v) for k, v in self.found.items()}, list(self.here.usual())
        for k, root in enumerate(roots):
            left = len(roots) - k                              # each its share of what is left
            dirs, now = self.dirs + max(1, (MOST_DIRS - self.dirs) // left), self.clock()
            end = now + (self.end - now) / left
            todo = [(str(root), 0)] if _plain(root) else []
            while todo:
                if self.dirs >= min(dirs, MOST_DIRS) or self.clock() > end:
                    log.info("emulators: %s is big, the rest of it was left", root)
                    break
                at, deep = todo.pop(0)
                self.dirs += 1
                for more in self._folder(at):
                    if deep < 2:
                        todo.append((more, deep + 1))
        for k, v in self.found.items():                         # of several copies lying about: the newest
            n = was.get(k, 0)
            v[n:] = sorted(v[n:], key=_age)


def _age(p) -> float:
    try:
        return -p.stat().st_mtime
    except OSError:
        return 0.0


_index: list = [None]
_lock = threading.Lock()


def allowed() -> bool:
    return os.environ.get(ENV) == "1" and os.name == "nt"


def index():
    """This PC's: begun once, on its own thread, and handed out at once as far as it is. None where it may not be looked."""
    with _lock:
        if _index[0] is None and allowed():
            ix = _index[0] = Index(None, run=False)

            def work():
                began = time.monotonic()
                try:
                    ix.here = Windows()
                    ix.run()
                finally:
                    ix.done = True
                log.info("emulators found: %s (%.1f s)", sorted(ix.found), time.monotonic() - began)
            threading.Thread(target=work, name="find-emulators", daemon=True).start()
        return _index[0]


def wait(seconds: float) -> bool:
    """For a thread that may: until the search is done (False: still not)."""
    ix, end = index(), time.monotonic() + seconds
    while ix is not None and not ix.done and time.monotonic() < end:
        time.sleep(0.05)
    return ix is None or ix.done


def known() -> bool:
    """Nothing more will come."""
    ix = _index[0]
    return ix is None and not allowed() or ix is not None and ix.done


def forget() -> None:
    """Look again (a stick may be plugged in now)."""
    with _lock:
        _index[0] = None
        _DRIVES.clear()


def warm() -> None:
    if allowed():
        index()


def find(emulator: str) -> list:
    """What is known of it now and is there now. Never waits."""
    got = index()
    return [p for p in list(got.found.get(emulator, ())) if there(p)] if got is not None else []
