"""The rename (RetroShelf -> CartShelf, owner 2026-11-28): the PC's data folders move ONCE, at the first start of a CartShelf build.

    %APPDATA%\\RetroShelf          -> %APPDATA%\\CartShelf          (CartShelf PC: tools/pc_main.py, before main.py)
    %APPDATA%\\RetroShelfHelper    -> %APPDATA%\\CartShelfHelper    (the Scrape Helper: scrapehelper/store.home)
    %APPDATA%\\RetroShelfROMTools  -> %APPDATA%\\CartShelfROMTools  (ROM tools: romtools/store.home)
    %APPDATA%\\RetroShelfDemo      -> %APPDATA%\\CartShelfDemo      (the Windows demo: tools/demo_main.py)

How (move_once): copied into <new>.part, every file checked against the old one (size and SHA-256), then <new>.part is renamed to
<new> in one step, so <new> is either missing or whole. The old folder is never deleted or changed, except for one note file in it
(NOTE) saying where everything went. Nothing happens when <new> is there already (moved before, or a fresh install), or when there
is no old folder.
- The ROM folder inside the old data folder (CartShelf PC's default, <old>\\roms) is NOT copied (it can be many GB): config.json gets
  "roms_dir" = that folder, so the games stay where they are.
- Paths into the old folder inside the copied JSON files (config.json "roms_dir", rom_folders.json, theme.json ...) are changed to the
  new folder (except those into <old>\\roms, which stays).
- The log and report names change with the program's (RENAMES).
- A <new>.part left by a start that stopped half way is ours: removed and made again (one that is younger than BUSY_S may be
  another start's at work: this start then uses the old folder).
If anything goes wrong, nothing is switched: this start uses the old folder (the caller), and the next one tries again.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from .. import safe_fs

NOTE = "MOVED-TO-CartShelf.txt"
MARKER = ".moved-from-retroshelf"                  # in the new folder: it was moved, so it is never a new install (first_run.is_new)  # RENAME-STEP2
SETTINGS = ("config.json", "state.json", "theme.json", "desk.json", "folders.json")   # (first_run's: what a used folder has)
RENAMES = {"retroshelf.log": "cartshelf.log", "retroshelf.log.1": "cartshelf.log.1",  # RENAME-STEP2: the old names, as found
           "RetroShelf-report.zip": "CartShelf-report.zip"}  # RENAME-STEP2
SKIP = ("roms", "retroshelf.lock")                 # not copied: the ROM folder stays (config.json points to it); a lock is a run's  # RENAME-STEP2
BUSY_S = 600.0
LAST: dict = {}                                    # what the last move_once said, for the log once logging runs (log_last)


def appdata() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")


def _hash(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _files(root: Path, skip=()) -> dict:
    """{relative path: size} of every file below root (top-level `skip` names left out; links not followed)."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        if Path(dirpath) == root:
            dirnames[:] = [d for d in dirnames if d not in skip]
            filenames = [f for f in filenames if f not in skip]
        for f in filenames:
            p = Path(dirpath) / f
            if p.is_symlink():
                continue
            out[p.relative_to(root).as_posix()] = p.stat().st_size
    return out


def _norm(p) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def _moved_path(value: str, old: Path, new: Path, keep: Path) -> str:
    """A path into the old folder as the same path in the new one (one into `keep` stays); anything else as it was."""
    try:
        if not value or not os.path.isabs(value):
            return value
    except (TypeError, ValueError):
        return value
    v, o, k = _norm(value), _norm(old), _norm(keep)
    if v == k or v.startswith(k + os.sep):
        return value
    if v == o or v.startswith(o + os.sep):
        rest = os.path.normpath(value)[len(os.path.normpath(str(old))):].lstrip("\\/")
        return str(Path(new) / rest) if rest else str(new)
    return value


def _walk(obj, fix):
    if isinstance(obj, dict):
        return {k: _walk(v, fix) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_walk(v, fix) for v in obj]
    if isinstance(obj, str):
        return fix(obj)
    return obj


def _fix_json(part: Path, old: Path, new: Path) -> None:
    keep = old / "roms"
    for p in part.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue                               # (not ours to mend: copied as it was)
        fixed = _walk(data, lambda s: _moved_path(s, old, new, keep))
        if fixed != data:
            p.write_text(json.dumps(fixed, indent=1, ensure_ascii=False), encoding="utf-8")


def _keep_roms(part: Path, old: Path) -> None:
    """The old data folder's ROM folder isn't copied: config.json says where it is (when it says nothing of its own)."""
    roms = old / "roms"
    try:
        if not roms.is_dir() or not any(roms.iterdir()):
            return
    except OSError:
        return
    cfg = part / "config.json"
    try:
        data = json.loads(cfg.read_text(encoding="utf-8-sig")) if cfg.is_file() else {}
    except (OSError, ValueError):
        return                                     # (a config.json that can't be read: left as it was)
    if not isinstance(data, dict) or data.get("roms_dir"):
        return
    data["roms_dir"] = str(roms)
    cfg.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def move_once(old: Path, new: Path, skip=(), clock=time.time) -> str:
    """See the module's words. Returns "nothing" (no old folder, or the new one is there), "moved", "busy" (another start's copy in
    progress) or "failed: <why>"."""
    old, new = Path(old), Path(new)
    if new.exists() or not old.is_dir():
        return "nothing"
    part = new.with_name(new.name + ".part")
    try:
        if part.exists():
            if clock() - part.stat().st_mtime < BUSY_S:
                return "busy"
            shutil.rmtree(part)                    # a start that stopped half way: our own unfinished copy
        shutil.copytree(old, part, symlinks=True, ignore=lambda d, names: [n for n in names if Path(d) == old and n in skip])
        want, got = _files(old, skip), _files(part, skip)
        if want != got:
            raise OSError(f"{len(set(want) ^ set(got))} files differ after copying")
        for rel in want:
            if _hash(old / rel) != _hash(part / rel):
                raise OSError(f"{rel} differs after copying")
        for was, now in RENAMES.items():
            if (part / was).is_file() and not (part / now).exists():
                safe_fs.replace(part / was, part / now)
        _fix_json(part, old, new)
        if "roms" in skip:
            _keep_roms(part, old)
        (part / MARKER).write_text(f"copied from {old}\n", encoding="utf-8")
        if not any((old / name).exists() for name in SETTINGS):
            LAST["warning"] = "the old folder had none of the settings files (config.json, theme.json ...): removed before the move?"
        os.rename(part, new)
    except Exception as exc:                       # noqa: BLE001 - nothing switched: the caller uses the old folder this time
        shutil.rmtree(part, ignore_errors=True)
        return f"failed: {exc}"
    try:
        (old / NOTE).write_text(f"What was in this folder was copied to {new} when CartShelf (the new name of RetroShelf) first started;\n"
                                "the move changed nothing here except this note. CartShelf uses that folder now; this one may be deleted.\n",
                                encoding="utf-8")
    except OSError:
        pass                                       # (a note that can't be written: the move stands)
    return "moved"


def run(old_name: str = "RetroShelf", new_name: str = "CartShelf", skip=SKIP) -> Path:  # RENAME-STEP2: the old name
    """The PC's data folder, moved when needed: the folder this start should use (the old one when the move didn't happen)."""
    old, new = appdata() / old_name, appdata() / new_name
    LAST.clear()
    LAST.update(result=move_once(old, new, skip), old=str(old), new=str(new))
    return old if LAST["result"] != "moved" and not new.exists() and old.is_dir() else new


def log_last(log) -> None:
    """Once logging runs (main.py): what the move did, when it did anything."""
    if LAST.get("warning"):
        log.warning("data folder: %s", LAST["warning"])
    if LAST.get("result") and LAST["result"] != "nothing":
        log.info("data folder: %s (%s -> %s)", LAST["result"], LAST.get("old"), LAST.get("new"))
