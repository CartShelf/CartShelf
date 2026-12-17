"""File checks that never stop CartShelf (2026-11-21).

The RG SP's games card got damaged (exFAT, after hard resets): listing
roms/nds/media/labels gave "[Errno 5] Input/output error", and Path.is_file() raised it
(Python only hides "not found" errors there). The library scan stopped and CartShelf
crashed 6 s into start-up. Every check here answers False / [] for an unreadable item and
logs ONE warning per folder, so a damaged folder costs its pictures, never the start-up.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

_warned: set = set()


UNTRUSTED_MOUNT = 448               # Windows: "the path cannot be traversed because it contains an untrusted mount point"


def warn(path, exc) -> None:
    """One warning per folder for unreadable items. A link Windows won't let CartShelf follow (an EmuDeck media folder that is a
    junction into storage\\downloaded_media; owner's PC 2026-11-28: 60 "damaged card?" warnings) isn't damage: said once a run, as
    information. Those pictures still come: ES-DE's downloaded_media is read directly (library.EXTRA_MEDIA)."""
    folder = os.path.dirname(str(path)) or str(path)
    if getattr(exc, "winerror", None) == UNTRUSTED_MOUNT:
        if "untrusted" not in _warned:
            _warned.add("untrusted")
            log.info("links Windows won't follow (untrusted mount point), skipped, e.g. %s; the art they lead to is read from "
                     "ES-DE's downloaded_media itself", folder)
        return
    if folder not in _warned:
        _warned.add(folder)
        log.warning("unreadable, skipped (damaged card?): %s: %s", folder, exc)


def is_file(path) -> bool:
    try:
        return Path(path).is_file()
    except OSError as exc:
        warn(path, exc)
        return False


def is_dir(path) -> bool:
    try:
        return Path(path).is_dir()
    except OSError as exc:
        warn(os.path.join(str(path), "."), exc)
        return False


def exists(path) -> bool:
    try:
        return Path(path).exists()
    except OSError as exc:
        warn(path, exc)
        return False


def listdir(path) -> list:
    """The folder's entries as Paths, [] if it can't be read."""
    try:
        return [Path(path) / name for name in os.listdir(path)]
    except FileNotFoundError:
        return []
    except OSError as exc:
        warn(os.path.join(str(path), "."), exc)
        return []


# Saves that failed (owner's pick, 2026-11-23: say so instead of only logging it). One message per failure streak: the
# first failure of a file sets TELL, then nothing until that file was saved again.
_failing: set = set()
TELL = [False]
SAVE_FAILED = "Couldn't save that change: it is gone after a restart"


def save_failed(path) -> None:
    if str(path) not in _failing:
        _failing.add(str(path))
        TELL[0] = True


def save_worked(path) -> None:
    _failing.discard(str(path))


def tell_once() -> bool:
    """True once after a save began to fail (App.update shows SAVE_FAILED)."""
    told, TELL[0] = TELL[0], False
    return told


# Settings files that were there but couldn't be read. What is in memory then is NOT what they hold, so:
#   _lost      read once and kept in memory (state, theme, ...): not written over until they were read again (a restart)
#   _blocked   read again before each change (config, folders, ...): not written over until a read works
#   _damaged   readable, but no settings: a copy is kept (unreadable/DATE/NAME, the newest KEPT) before the first new one is written
# Copies are for the person: nothing reads them, they are in no backup. PRIVATE files (log-ins) never get one: a damaged one is left as it is
# until the person signs out (App.sign_out). SAYS: what the app tells, once (App.update).
_lost: set = set()
_blocked: set = set()
_damaged: set = set()
KEPT, UNREADABLE = 3, "unreadable"
SAYS: list = []


class Said(str):
    """One of SAYS: what is told, and the folder it is about."""
    folder = ""


NAMES = {"state.json": "favourites and play time", "theme.json": "look and colours", "desk.json": "desk stickers", "folders.json": "custom folders",
         "config.json": "settings", "accounts.json": "accounts", "pads.json": "controller set-ups", "moonlight.json": "streaming settings", "background.json": "desktop background",
         "custom_shelves.json": "added programs", "rom_folders.json": "game folders", "not_sure.json": "your answers about files",
         "found_emulators.json": "chosen emulators", "controls.json": "button mappings"}
PRIVATE = ("accounts.json",)
NO_BACKUP = PRIVATE + ("moonlight.json", "background.json")
CANT_READ = ("Can't read", "Left as they are. Restart to try again", ", or System > Backup & restore")
SIGN_OUT = "Left as they are. Accounts > Sign out starts a new file"
DAMAGED = ("Damaged", "New ones started, the old file is kept", ". System > Backup & restore may help")
READS = 8 if os.name == "nt" else 1      # Windows: another program holds a file for a moment (0.2 s at most). The handheld never waits.


def read_json(path, keeps: bool = False, wait: float = 0.025) -> dict:
    """A settings file. `keeps`: read once, then kept in memory. FileNotFoundError, OSError or ValueError as ever. (utf-8-sig: some editors put a
    mark before the text when a person changes it by hand.)"""
    import json
    import time
    name, mine = str(path), _lost if keeps else _blocked
    for attempt in range(READS):
        try:
            got = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if not isinstance(got, dict):
                raise ValueError("no settings in it")
            mine.discard(name)
            _damaged.discard(name)
            return got
        except FileNotFoundError:
            mine.discard(name)
            raise
        except PermissionError:
            if attempt < READS - 1:
                time.sleep(wait)
                continue
            _say(path, mine, CANT_READ)
            raise
        except OSError:
            _say(path, mine, CANT_READ)
            raise
        except ValueError:
            _say(path, _damaged, DAMAGED)
            raise


def _say(path, where, words) -> None:
    """Two messages (a message is one line): "Can't read: favourites and play time", then what helps, once for all files."""
    name, known = Path(path).name, str(path) in where or words is CANT_READ and (str(path) in _lost or str(path) in _blocked)
    where.add(str(path))
    if not known:
        if name in NAMES:
            what, helps, more = words
            helps += "" if name in NO_BACKUP else more
            if name in PRIVATE and words is DAMAGED:
                helps = SIGN_OUT
            if helps in SAYS:
                SAYS.remove(helps)
            for line in (f"{what}: {NAMES[name]}", helps):
                SAYS.append(Said(line))
                SAYS[-1].folder = os.path.normcase(str(Path(path).parent))


def only_for(*folders) -> None:
    """A new App tells what is about its own data only (another one ran in this process before: tests, the self-test)."""
    mine = {os.path.normcase(str(f)) for f in folders if f}
    SAYS[:] = [s for s in SAYS if s.folder in mine]


def damaged(path) -> bool:
    return str(path) in _damaged


def forget(path) -> None:
    """The person puts another file there (a restore, which keeps the old one itself)."""
    for x in (_lost, _blocked, _damaged):
        x.discard(str(path))


def _guard(dst) -> None:
    """Before a file is written over. Raises = it stays, and this save failed."""
    name = str(dst)
    if name in _lost or name in _blocked:
        raise OSError(f"{Path(dst).name} couldn't be read, so it isn't written over")
    if name not in _damaged:
        return
    if Path(dst).name in PRIVATE:
        raise OSError(f"{Path(dst).name} is damaged and left as it is")
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        _copy(Path(dst))
    log.warning("%s was damaged: a copy was kept", name)
    _damaged.discard(name)


def copies(path) -> list:
    """The kept copies of a settings file, oldest first."""
    path = Path(path)
    return [d / path.name for d in sorted(listdir(path.parent / UNREADABLE)) if is_file(d / path.name)]


def _copy(path: Path) -> None:
    import shutil
    import time
    to = path.parent / UNREADABLE / time.strftime("%Y%m%d-%H%M%S") / path.name
    to.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(path, to)
    except OSError:
        try:
            to.unlink(missing_ok=True)         # half a copy is none
            to.parent.rmdir()
        except OSError:
            pass
        raise
    try:
        shutil.copymode(path, to)              # (a card or shared storage may refuse)
    except OSError:
        pass
    for old in copies(path)[:-KEPT]:
        try:
            old.unlink()
            old.parent.rmdir()                 # only when nothing else is in it
        except OSError:
            pass


def replace(src, dst, tries: int = 8, wait: float = 0.025) -> None:
    """os.replace that survives Windows briefly holding the target open (virus scanner, search
    indexer): "[WinError 5] Access is denied" for a moment. Found by the settings self-test
    (2026-11-21): ~1 theme save in 50 was lost on the PC. Retries for up to ~0.2 s, then raises."""
    import time
    for attempt in range(tries):
        try:
            _guard(dst)
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(wait)

