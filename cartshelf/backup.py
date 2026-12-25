"""Back up and restore CartShelf's own data (owner-approved 2026-11-22). Both builds; standard library only.

What is in a backup (an ALLOW-LIST, nothing else is ever read): state.json (favourites, play time, hidden, positions),
theme.json, desk.json, folders.json, config.json, emulators.json, pads.json, and the PC's custom_shelves.json (the programs
the user added), rom_folders.json (extra ROM folders), not_sure.json (the user's answers about unclear files) and
found_emulators.json (the emulator programs chosen on CartShelf's pages). Every other data file is listed in LEFT_OUT
with its reason (tests/test_backup_covers.py fails when a new one is in neither). NEVER accounts.json, and any field whose name looks
like a secret (password / token / key / credential ...) is dropped from a copy before it is written: a backup can be
shared, mailed or put on a cloud drive. Not included: ROMs, pictures, labels, caches (they can be rebuilt or are big). One kind of
picture IS included (owner, 2026-11-28): the user's own stickers, <data_dir>/stickers/*.png (own_stickers.py), as "stickers/<file>.png",
as they are: PNGs only (their signature checked), STICKER_MAX each, STICKER_MOST at most; on restore a name must be exactly
"stickers/<plain file name>.png" (no folder, no "..", nothing hidden) or the whole backup is refused.

The zip: those files + `retroshelf-backup.json` (format version, when, app, each file's SHA-256 + size).  [RENAME-STEP2]
Made in <data_dir>/backups/retroshelf-backup-YYYYMMDD-HHMMSS.zip (or any `dest`), written to a temp name first.  [RENAME-STEP2]

Restore is SAFE, in this order, and stops with nothing changed if any step fails:
  1. `inspect(zip)`: a readable zip, our manifest, ONLY allow-listed names (accounts.json or a path like ../x refuses
     the whole backup), sizes under a cap, SHA-256 of every file matches, every file is a JSON object, no secret-looking
     field.
  2. `plan_restore(zip, data_dir)`: what will happen per file (replace / add / same), for the confirm screen.
  3. `restore(zip, data_dir, confirmed=True)`: refuses unless `confirmed` (the UI's yes). Writes each file to a temp
     name first, keeps the old file as NAME.bak (an older .bak is kept too: .bak2, .bak3 ...), then replaces. If the
     replace of one file fails, the files already replaced are put back from their .bak.
Files in the data folder that the backup does not hold are left alone. The running app holds state / theme in memory
and would overwrite the restored files on its next save, so after `restore()` the app must reload them or restart
(see HOOKS).

HOOKS (for the UI session), START > System > Backup & restore (kind "submenu" or one page):
    from . import backup
    "Back up now"      -> path = backup.make_backup(self.cfg.data_dir); toast f"Saved {path.name}"
    "Restore ..."      -> choose from backup.list_backups(data_dir) (+ any .zip the user places there), then
                          plan = backup.plan_restore(zip, data_dir); backup.draw(canvas, view) shows the confirm card
                          (backup.confirm_view(plan)); only on A / yes: result = backup.restore(zip, data_dir, confirmed=True)
                          then App.reload_settings() and backup.after_restore(app, result), show result.summary.
    A refused backup: BackupError.problems = lines to show.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

FILES = ("state.json", "theme.json", "desk.json", "folders.json", "config.json", "emulators.json", "pads.json",
         "custom_shelves.json", "rom_folders.json", "not_sure.json", "found_emulators.json", "controls.json")
# read only at start-up or when CartShelf looks for games: after a restore that changes one, after_restore reads
# them again and rescans by itself (owner, 2026-11-28: fewest clicks; no "restart CartShelf")
NEEDS_RESCAN = ("custom_shelves.json", "rom_folders.json", "not_sure.json", "found_emulators.json", "emulators.json")
# every other *.json CartShelf names, and why it is not in a backup (a new one goes here or into FILES)
LEFT_OUT = {
    "art_asked.json": "cache/: the games Download art by itself already asked the art sites about (App._art_asked); another handheld asks again",
    "accounts.json": "log-ins: never in a backup",
    "fit.json": "posters/: where the titles are in this handheld's own art pictures (smart_crop.py), by path and time; found again when needed",
    "run.json": "game-logs/<run>/ and crash reports (gamelog.py): this handheld's game logs, deleted after the kept days",
    "last-crash.json": "game-logs/: the newest crash report's note, shown once at CartShelf's next frame (gamelog.py)",
    "knulli-saver-before.json": "knulli_saver.py: this handheld's own Knulli dim / sleep values from before CartShelf took over; another handheld's mean nothing",
    "idle_light.json": "idle_light.py: this handheld's brightness while its light is down for idle; gone at the next press or start",
    "lock-state.json": "press_lock.py: this boot's id and sleep clock at the last unlock; means nothing after a restore",
    "defaults.json": "game_defaults.py: that rewind's default was set once on this handheld's knulli.conf; that file isn't in a backup",
    "layer-probe.json": "the in-game layer's answer for this board + screen (ingame/layer.probe): asked again on another handheld",
    "game.json": "the in-game menu's name line for the game starting now (ingame/kit.py): made again before every game",
    "layer-map.json": "the running button layer's mapping, from the in-game menu (ingame/remap.py): gone after the game",
    "drastic_keys.json": "DS shortcuts waiting for DraStic to close (drastic_keys.py): written into drastic.cfg after the game",
    "controls-changes.json": "the in-game menu's Controls tab edits, saved into controls.json by CartShelf after the game (ingame/controls.py)",
    "cartshelf-controls-support.json": "written by a port (our Galaxy) next to its program: what its controls file can hold; never ours",
    "cartshelf-controls.json": "a port's own hold buttons and pointer speed, kept in that port's folder (ingame/controls.py), made again from controls.json",
    "changes.json": "the in-game menu's edits for This game, applied once by CartShelf after the game (ingame/extras.py)",
    "ach-fresh.json": "a fresher RetroAchievements list from the in-game menu, saved by CartShelf after the game (ingame/extras.py)",
    "ach-now.json": "the in-game menu's achievements list for its drawing child (ingame/watcher.py): made again when needed",
    "ach-refresh.json": "when the in-game menu last asked RetroAchievements (its pacing; ingame/watcher.py)",
    "achievements.json": "port_achievements.py: kept in each port's own folder on the card (roms/ports/<port>/), not in the data folder",
    ".options.json": "launch_options.py: a port's launch-settings declaration (<stem>.options.json), shipped with the port in roms/ports/.cartshelf/, not in the data folder",
    "cartshelf-backup.json": "the backup's own list of what is in it",
    "store.json": "port_store.py: the private port store's list as last fetched (port_store/); fetched again with the key",
    "installed.json": "port_store.py: which store version of each port is on this handheld's card (port_store/): this card's own",
    "needs.json": "port_store.py: which of the user's own game files each installed port needs (port_store/): written at each install",
    "cartshelf-files.json": "port_files.py: the same, in a hand-copied port's own folder under roms/ports: comes with the port, only read",
    "journal.json": "port_store.py: the last port update's roll-back list, beside the backed-up files it names (port_store/backup/)",
    "retroshelf-backup.json": "a backup's own list, in one made before the rename (2026-11-28): read, never made",  # RENAME-STEP2
    # this device's own: wrong or harmful on another one
    "known_games.json": "what this library's scans have seen; an older or foreign one would flood New Games",
    "moonlight.json": "pairing with one PC; its keys are not backed up",
    "choice.json": "ffmpeg/choice.json: whether this device fetches FFmpeg (asked once per device)",
    "background.json": "this PC's display and desktop background",
    "android.json": "hand-written paths of this device's RetroArch",
    "cores.json": "which cores ran on this device; restored elsewhere it would hide the missing-core question",
    "folder_help.json": "which folders were opened to emulators on this device",
    "android_out.json": "what was open when the app was left",
    "index.json": "cache/shells/index.json: which kept cart shells were used when (shell_store.py); a cache, made again",
    "whats_new.json": "whats_new.py: the release notes shipped inside the app, not a settings file",
    "drop_folder.json": "drop_sort.py: the drop folder's waiting questions and files already reported on this card",
    "set-aside.json": "update/set-aside.json: CartShelf versions that didn't start on this handheld (self_update.py); about this card's install, not the user's",
    "place.json": "handoff/place.json: where the user was while a game runs; read once when CartShelf comes back (handoff.py)",
    # a copy, or made again by itself
    "scan-report-games.json": "the game names of the last PC scan report; the next report writes it again",
    "desk_more.json": "a copy of desk.json's own 'more', which the backup carries",
    "library.json": "cache of the last scan",
    "moonlight_apps.json": "cache of the paired PC's game list",
    "picture_sizes.json": "cache",
    "labels-size.json": "cache",
    "missing.json": "cache of covers that were not found",
    "progress.json": "RetroAchievements progress, fetched again after signing in",
    "hashnames.json": "RetroAchievements' supported file names per game (ra_progress), fetched again on the shelf",
    "hashes.json": "cache of game file hashes",
    "storage.json": "cache/storage.json: the last count of what fills this card (storage_view.py); counted again",
    "storage-games.json": "cache/storage-games.json: the biggest game files of that count (Free up space); counted again",
    # not settings in the data folder
    "carts.json": "ships with the cart pictures",
    "build.json": "ships inside the Android app",
    "logo.json": "lies beside a game's pictures, which are not backed up",
    "manifest.json": "the trash's own list, beside the ROMs",
    "Config.json": "another program's file, only read",
    "RiotClientInstalls.json": "another program's file, only read",
}
STICKERS = "stickers/"              # the user's own sticker pictures (own_stickers.py): <data>/stickers/*.png in the zip as stickers/<file>
STICKER_MAX = 2 * 1024 * 1024       # each (a sticker is a few KB to a few hundred)
STICKER_MOST = 64
PNG = b"\x89PNG\r\n\x1a\n"


def is_sticker(name) -> bool:
    """A sticker picture's name in a backup: exactly "stickers/<plain file name>.png" (no folder, no path trick, nothing hidden)."""
    if not isinstance(name, str) or not name.startswith(STICKERS):
        return False
    file = name[len(STICKERS):]
    return (bool(file) and not any(ch in file for ch in "/\\:") and not file.startswith(".") and file.lower().endswith(".png")
            and file == Path(file).name)


def _target(root: Path, name: str) -> Path:
    """Where a backup's file goes in the data folder."""
    return root / "stickers" / name[len(STICKERS):] if is_sticker(name) else root / name


MANIFEST = "cartshelf-backup.json"
OLD_MANIFEST = "retroshelf-backup.json"         # a backup made before the rename (2026-11-28): restored the same  # RENAME-STEP2
APPS = ("CartShelf", "RetroShelf")              # the manifest's "app": this name, or the one before the rename  # RENAME-STEP2
FORMAT = 1
FOLDER = "backups"
MAX_FILE = 8 * 1024 * 1024          # per file; real files are a few KB to ~1 MB (play stats of a big library)
SECRET = re.compile(r"pass(word|wd)?|secret|token|api[_-]?key|dev[_-]?key|credential|auth|cookie|^key$|_key$|^key_",
                    re.IGNORECASE)


class BackupError(Exception):
    """A backup could not be made / was refused. `problems` = short lines for the screen."""

    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


@dataclass
class Result:
    restored: list = field(default_factory=list)
    kept: list = field(default_factory=list)          # .bak names written
    changed: list = field(default_factory=list)       # the restored files whose contents differ from before

    @property
    def summary(self) -> str:
        n = len(self.restored)
        return f"Restored {n} file{'s' if n != 1 else ''}; old ones kept as .bak"


# -- making a backup -----------------------------------------------------------------------------------

def scrub(value, dropped: list | None = None, where: str = ""):
    """A copy of a parsed settings file without any TOP-LEVEL field whose name looks like a secret (the names go in
    `dropped`). Only the top level: deeper keys are game keys, shelf ids and the like ("Key Master.nes"), real data."""
    if not isinstance(value, dict):
        return value
    out = {}
    for k, v in value.items():
        if SECRET.search(str(k)):
            if dropped is not None:
                dropped.append(f"{where}{k}")
            continue
        out[k] = v
    return out


def has_secret(value) -> bool:
    d: list = []
    scrub(value, d)
    return bool(d)


def _stamp(now) -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now if now is not None else time.time()))


def make_backup(data_dir, dest=None, now=None) -> Path:
    """Write a backup zip of CartShelf's own files that exist; returns its path. Raises BackupError."""
    data = Path(data_dir)
    members: dict = {}
    dropped: list = []
    for name in FILES:
        p = data / name
        try:
            raw = p.read_bytes()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise BackupError(f"{name} could not be read ({exc.__class__.__name__})")
        try:
            parsed = json.loads(raw.decode("utf-8-sig"))
        except ValueError:
            log.warning("backup: %s is not valid JSON, left out", name)
            continue
        if not isinstance(parsed, dict):
            continue
        clean = json.dumps(scrub(parsed, dropped, f"{name}:"), indent=1).encode("utf-8")
        members[name] = clean
    members.update(_sticker_members(data / "stickers"))
    if not members:
        raise BackupError("Nothing to back up yet")
    when = now if now is not None else time.time()
    manifest = {"app": "CartShelf", "format": FORMAT, "created": int(when),
                "files": {n: {"sha256": hashlib.sha256(b).hexdigest(), "size": len(b)} for n, b in members.items()}}
    dest = Path(dest) if dest else data / FOLDER / f"cartshelf-backup-{_stamp(when)}.zip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFEST, json.dumps(manifest, indent=1))
            for n, b in members.items():
                z.writestr(n, b)
        from . import safe_fs
        safe_fs.replace(tmp, dest)
    except OSError as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise BackupError(f"Could not write the backup ({exc.__class__.__name__})")
    if dropped:
        log.info("backup: left out secret-looking fields: %s", ", ".join(dropped))
    return dest


def _sticker_members(folder: Path) -> dict:
    """{"stickers/<file>.png": bytes} of the user's own stickers, as they are; a file that isn't a PNG, is too big or can't be read is
    left out (said in the log), never an error."""
    out: dict = {}
    try:
        files = sorted((p for p in folder.iterdir() if p.is_file() and is_sticker(STICKERS + p.name)), key=lambda p: p.name.casefold()) \
            if folder.is_dir() else []
    except OSError:
        return out
    for p in files[:STICKER_MOST]:
        try:
            raw = p.read_bytes()
        except OSError as exc:
            log.warning("backup: sticker %s not read (%s), left out", p.name, exc.__class__.__name__)
            continue
        if len(raw) > STICKER_MAX or not raw.startswith(PNG):
            log.info("backup: sticker %s left out (not a PNG, or over %d MB)", p.name, STICKER_MAX >> 20)
            continue
        out[STICKERS + p.name] = raw
    return out


def list_backups(data_dir) -> list:
    """[(path, created unix time, size bytes)] newest first, from <data_dir>/backups/*.zip."""
    out = []
    try:
        for p in (Path(data_dir) / FOLDER).glob("*.zip"):
            try:
                st = p.stat()
            except OSError:
                continue
            out.append((p, int(st.st_mtime), st.st_size))
    except OSError:
        return []
    out.sort(key=lambda t: (-t[1], t[0].name))
    return out


# -- checking a backup ---------------------------------------------------------------------------------

def _read(path) -> tuple:
    """(manifest, {name: bytes}) or BackupError with every problem found."""
    problems: list = []
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise BackupError("Not a CartShelf backup (cannot open the zip)")
    with z:
        names = z.namelist()
        own = next((m for m in (MANIFEST, OLD_MANIFEST) if m in names), None)      # (one made before the rename: its old name)
        if own is None:
            raise BackupError("Not a CartShelf backup (no manifest)")
        try:
            info = z.getinfo(own)
            if info.file_size > MAX_FILE:
                raise BackupError("Backup manifest is too big")
            manifest = json.loads(z.read(own).decode("utf-8"))
        except BackupError:
            raise
        except (ValueError, zipfile.BadZipFile, OSError):
            raise BackupError("Backup manifest is damaged")
        if not isinstance(manifest, dict) or manifest.get("app") not in APPS \
                or not isinstance(manifest.get("files"), dict):
            raise BackupError("Not a CartShelf backup (wrong manifest)")
        if manifest.get("format") != FORMAT:
            raise BackupError("Made by a newer CartShelf; update it first")
        data: dict = {}
        for n in names:
            if n in (MANIFEST, OLD_MANIFEST) or n.endswith("/"):
                continue
            if n not in FILES and not is_sticker(n):
                problems.append(f"Unexpected file refused: {n}")
        if sum(is_sticker(n) for n in manifest["files"]) > STICKER_MOST:
            problems.append(f"More than {STICKER_MOST} stickers")
        for n, meta in manifest["files"].items():
            sticker = is_sticker(n)
            if n not in FILES and not sticker:
                problems.append(f"Unexpected file refused: {n}")
                continue
            if n not in names:
                problems.append(f"{n} is missing from the zip")
                continue
            if z.getinfo(n).file_size > (STICKER_MAX if sticker else MAX_FILE):
                problems.append(f"{n} is too big")
                continue
            try:
                raw = z.read(n)
            except (zipfile.BadZipFile, OSError, RuntimeError):
                problems.append(f"{n} is damaged")
                continue
            if not isinstance(meta, dict) or hashlib.sha256(raw).hexdigest() != meta.get("sha256"):
                problems.append(f"{n} does not match its checksum")
                continue
            if sticker:                                          # a picture, as it was: only a PNG
                if raw.startswith(PNG):
                    data[n] = raw
                else:
                    problems.append(f"{n} is not a PNG picture")
                continue
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except ValueError:
                problems.append(f"{n} is not valid JSON")
                continue
            if not isinstance(parsed, dict):
                problems.append(f"{n} has the wrong shape")
            elif has_secret(parsed):
                problems.append(f"{n} holds a secret-looking field; refused")
            else:
                data[n] = raw
        if not manifest["files"]:
            problems.append("The backup is empty")
    if problems:
        raise BackupError(problems)
    return manifest, data


def inspect(path) -> dict:
    """Validate a backup; returns {"created": unix time, "files": {name: size}} or raises BackupError."""
    manifest, data = _read(path)
    return {"created": int(manifest.get("created", 0) or 0), "files": {n: len(b) for n, b in data.items()}}


def _same(target: Path, raw: bytes) -> bool:
    """The file there holds what the backup's does (the layout of the text doesn't count; a picture: byte for byte)."""
    try:
        if target.suffix.lower() == ".png":
            return target.read_bytes() == raw
        return json.loads(target.read_text(encoding="utf-8-sig")) == json.loads(raw)
    except (OSError, ValueError):
        return False


def _order(data: dict) -> list:
    """The backup's files in the order they are planned and restored: the settings files, then the stickers by name."""
    return [n for n in FILES if n in data] + sorted((n for n in data if is_sticker(n)), key=str.casefold)


def plan_restore(path, data_dir) -> dict:
    """What a restore would do: {"created", "items": [(name, "replace" | "add" | "same")]}; raises BackupError."""
    manifest, data = _read(path)
    items = []
    for n in _order(data):
        target = _target(Path(data_dir), n)
        if not target.exists():
            items.append((n, "add"))
        else:
            items.append((n, "same" if _same(target, data[n]) else "replace"))
    return {"created": int(manifest.get("created", 0) or 0), "items": items}


# -- restoring ------------------------------------------------------------------------------------------

def _bak_name(target: Path) -> Path:
    p = target.with_name(target.name + ".bak")
    i = 2
    while p.exists():
        p = target.with_name(f"{target.name}.bak{i}")
        i += 1
    return p


def restore(path, data_dir, confirmed: bool = False) -> Result:
    """Put the backup's files into data_dir. Needs `confirmed=True` (the user said yes). All-or-nothing in the
    sense that a failure puts back what was replaced; the checks all happen before the first write."""
    if confirmed is not True:
        raise BackupError("Restore needs the user's confirmation")
    from . import safe_fs
    manifest, data = _read(path)                 # validated before anything is touched
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    staged: dict = {}
    result = Result()
    try:
        for n in _order(data):
            target = _target(root, n)
            target.parent.mkdir(parents=True, exist_ok=True)       # (stickers/: the first one restored makes it)
            tmp = target.with_name(target.name + ".restore-tmp")
            tmp.write_bytes(data[n])
            staged[n] = tmp
    except OSError as exc:
        _drop(staged.values())
        raise BackupError(f"Could not stage the files ({exc.__class__.__name__}); nothing changed")
    done: list = []                              # (target, bak or None)
    try:
        for n, tmp in staged.items():
            target = _target(root, n)
            if not _same(target, data[n]):
                result.changed.append(n)
            bak = None
            if target.exists():
                bak = _bak_name(target)
                bak.write_bytes(target.read_bytes())
            safe_fs.forget(target)
            safe_fs.replace(tmp, target)
            done.append((target, bak))
            result.restored.append(n)
            if bak:
                result.kept.append(bak.name)
    except OSError as exc:
        for target, bak in reversed(done):
            try:
                if bak is not None:
                    safe_fs.replace(bak, target)
                else:
                    target.unlink()
            except OSError:
                log.error("restore: could not put %s back", target.name)
        _drop(staged.values())
        raise BackupError(f"Restore failed ({exc.__class__.__name__}); the old files were put back")
    return result


def after_restore(app, result: Result) -> None:
    """After restore() and App.reload_settings(): what is only read at start-up or at a scan is read again, 0 presses.
    All of it is the PC's (added programs, extra game folders and file answers, the emulator table, controller
    set-ups; the code is in pc/); the handheld and Android have nothing to do."""
    if getattr(app, "build", "") != "pc":
        return
    changed = set(getattr(result, "changed", ()))
    if "pads.json" in changed and getattr(app, "pads", None) is not None:
        from .pc import pads
        app.pads = pads.Pads(app.cfg.data_dir)        # read once at start-up: the old set-ups would be saved back
        app.input.use_pads(app.pads)
    if not changed & set(NEEDS_RESCAN):
        return
    try:
        from . import pc
        from .systems import for_build
        pc.emulator_table(app.cfg, refresh=True)                        # chosen emulators
        app.systems = pc.visible_systems(for_build("pc"))              # the added programs' own storage shelves
        app.scan_systems = app.systems
    except Exception as exc:  # noqa: BLE001 - the files are restored; the next start reads them anyway
        log.warning("after the restore: %s", exc)
    app.scanning = None              # a scan under way began before the files were put back: its result is dropped
    app.rescan_now()


def _drop(paths) -> None:
    for p in paths:
        try:
            Path(p).unlink()
        except OSError:
            pass


# -- screens ---------------------------------------------------------------------------------------------

NAMES = {"state.json": "Favourites, play time, hidden games", "theme.json": "Look and colours",
         "desk.json": "Desk stickers", "folders.json": "Custom folders", "config.json": "Settings",
         "emulators.json": "Emulator choices", "pads.json": "Controller set-ups",
         "custom_shelves.json": "Added programs", "rom_folders.json": "Game folders and your answers",
         "not_sure.json": "Game folders and your answers", "found_emulators.json": "Emulator choices",
         "controls.json": "Settings"}     # (the button mapper's: under Settings, so the restore list keeps its length)


def _when(ts) -> str:
    return time.strftime("%d %b %Y, %H:%M", time.localtime(ts)) if ts else "unknown date"


def confirm_view(plan: dict) -> dict:
    """The lines the confirm card shows for plan_restore()'s result."""
    word = {"replace": "will be replaced", "add": "will be added", "same": "already the same"}
    rows: dict = {}                                       # files that share a line show the strongest news among them
    rank = {"same": 0, "add": 1, "replace": 2}
    for n, how in plan["items"]:
        label = NAMES.get(n) or ("Your own stickers" if is_sticker(n) else n)     # (all the stickers: one line)
        if label not in rows or rank[how] > rank[rows[label]]:
            rows[label] = how
    return {"mode": "confirm", "created": _when(plan["created"]),
            "lines": [(label, word[how], how) for label, how in rows.items()]}


def list_view(backups: list, selected: int = 0, message: str = "", more=None) -> dict:
    """`more`: (name, what it is) of one last row under the backups (Share saves: owner's fewest-clicks rule, no page
    of two rows in front of this one)."""
    return {"mode": "list", "message": message, "selected": selected, "more": more,
            "items": [(p.name, _when(ts), size) for p, ts, size in backups[:5]]}


LINES_H = 184          # the confirm card's room for its lines (up to six keep their 28 apart)


def draw(c, view: dict) -> None:
    """"list": Back up now + the saved backups; "confirm": the restore confirm card. Sizes via scale.px()."""
    import pygame
    from . import menu_look, pointer
    from .art import ellipsize, font, text
    from .scale import px as Px
    W = c.get_width()
    CREAM, GREY, TRACK, PANEL = menu_look.CREAM, menu_look.GREY, menu_look.LINE, menu_look.TILE
    gold = menu_look.PAL[1]
    margin = Px(24)
    if view["mode"] == "confirm":
        menu_look.header(c, "Restore backup")
        box = pygame.Rect(margin, Px(84), W - 2 * margin, Px(296))
        pygame.draw.rect(c, PANEL, box, border_radius=Px(10))
        c.blit(text(Px(20), "Replace your settings with this backup?", CREAM), (box.x + Px(18), box.y + Px(14)))
        c.blit(text(Px(14), f"Saved {view['created']}", GREY), (box.x + Px(18), box.y + Px(44)))
        pitch = min(28.0, LINES_H / max(1, len(view["lines"])))
        for i, (label, how, kind) in enumerate(view["lines"]):
            y = box.y + Px(76 + int(i * pitch))
            col = gold if kind == "replace" else CREAM if kind == "add" else GREY
            c.blit(text(Px(15), label, CREAM), (box.x + Px(18), y))
            t = text(Px(15), how, col)
            c.blit(t, (box.right - Px(18) - t.get_width(), y))
        note = "Your current files are kept as .bak. Accounts and keys are never touched."
        c.blit(text(Px(13), note, GREY), (box.x + Px(18), box.bottom - Px(30)))
        for i, words in enumerate(("Cancel", "Restore")):
            r = pygame.Rect(0, 0, Px(220), Px(38))
            r.center = (W // 2 + (i * 2 - 1) * Px(122), Px(408))
            menu_look.ask_button(c, r, words, view.get("ask", 0) == i, i == 1)
            if view.get("press") is not None:
                pointer.hit(r, "press", lambda i=i: view["press"](i))
        menu_look.hints(c, [("B", "Cancel"), ("A", ("Cancel", "Restore")[view.get("ask", 0)])])
        return
    menu_look.header(c, "Backup & restore")
    items = view["items"]
    pitch = Px(40)
    rows = [("Back up now", "Save your settings to a zip", "")] + [(n, d, fmt_kb(s)) for n, d, s in items]
    if view.get("more"):
        rows.append((view["more"][0], view["more"][1], ">"))
    for i, (name, sub, right) in enumerate(rows):
        y = Px(90) + i * pitch
        chosen = i == view["selected"]
        if chosen:
            pygame.draw.rect(c, CREAM, (margin, y, W - 2 * margin, pitch - Px(4)), border_radius=Px(6))
        ink = menu_look.INK if chosen else CREAM
        sub_ink = (70, 72, 80) if chosen else GREY
        c.blit(text(Px(16), ellipsize(name, font(Px(16)), W - 2 * margin - Px(240)), ink), (margin + Px(12), y + Px(3)))
        c.blit(text(Px(12), sub, sub_ink), (margin + Px(12), y + Px(21)))
        if right:
            t = text(Px(13), right, sub_ink)
            c.blit(t, (W - margin - Px(12) - t.get_width(), y + Px(11)))
    if not items:
        y = Px(90) + len(rows) * pitch + Px(6)
        c.blit(text(Px(14), "No saved backups yet.", GREY), (margin + Px(12), y))
    if view.get("message"):
        t = text(Px(14), view["message"], gold)
        c.blit(t, ((W - t.get_width()) // 2, Px(396)))
    menu_look.hints(c, [("A", "Select"), ("B", "Back")])


def fmt_kb(n) -> str:
    return f"{max(1, round(n / 1024))} KB"
