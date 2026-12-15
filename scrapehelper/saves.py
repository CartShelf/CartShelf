"""Copy a game's PC save onto the SD card for its port, with a backup and Undo (2026-12-01, owner).

The card is in the PC, so the game can't be running on the SP. Before anything is replaced, the port's own save
(the files listed for that game) is copied to roms/ports/<port>/save_backups/<YYYYmmdd-HHMMSS>/; Undo puts exactly
that back. When the card's save is newer than the PC's, the Helper row says so in amber before the click (owner:
"Warn + Undo", no extra question).

SAVES: per Steam app id, where the PC keeps the save (under %APPDATA%), where the port wants it on the card, and
which files / folders make the save. Slay the Spire 2 = what sts2-port/port/import_pc_save.sh does: the PC's
SlayTheSpire2\\steam\\<account>\\ files go into the port's folder for its Steam stand-in's placeholder account;
settings.save (screen settings) stays the SP's own. The <account> folder name is only used to find the files:
never logged, shown or written anywhere.
Buckshot Roulette: its PC save folder wasn't found on the owner's PC (2026-12-01), so it isn't listed yet.
"""
from __future__ import annotations

import datetime
import logging
import os
import shutil
from pathlib import Path

from cartshelf import port_achievements as pa

log = logging.getLogger(__name__)

SAVES = {
    2868840: {"pc": ("SlayTheSpire2", "steam", "<account>"),
              "card": ("conf", "SlayTheSpire2", "steam", pa.STS2_STUB_ID),
              "items": ("profile.save", "profile.save.backup", "profile1", "profile2", "profile3")},
}
BACKUPS = "save_backups"


def _appdata(appdata=None) -> Path:
    return Path(appdata or os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")


def _folder(appid) -> str | None:
    return next((p["folder"] for p in pa.PORTS.values() if p["steam_appid"] == int(appid)), None)


def pc_save(appid, appdata=None) -> Path | None:
    """The PC's save folder for the game, or None. "<account>" = the most recently changed account folder."""
    spec = SAVES.get(int(appid))
    if not spec:
        return None
    here = _appdata(appdata)
    for part in spec["pc"]:
        if part == "<account>":
            try:
                subs = [d for d in here.iterdir() if d.is_dir() and d.name.isdigit()]
            except OSError:
                return None
            if not subs:
                return None
            here = max(subs, key=lambda d: d.stat().st_mtime)
        else:
            here = here / part
    return here if here.is_dir() and any((here / i).exists() for i in spec["items"]) else None


def card_save(appid, card_root) -> Path | None:
    spec, folder = SAVES.get(int(appid)), _folder(appid)
    if not spec or not folder:
        return None
    return Path(card_root, "roms", "ports", folder, *spec["card"])


def newest(base, items) -> float:
    """The newest change time among the save's files (0 = no save)."""
    best = 0.0
    for i in items:
        p = Path(base) / i
        if p.is_file():
            best = max(best, p.stat().st_mtime)
        elif p.is_dir():
            for root, _dirs, files in os.walk(p):
                for f in files:
                    try:
                        best = max(best, os.stat(os.path.join(root, f)).st_mtime)
                    except OSError:
                        pass
    return best


def state(appid, card_root, appdata=None) -> dict:
    """What the Helper row shows: {"pc": time or 0, "card": time or 0, "card_newer": bool}."""
    spec = SAVES.get(int(appid))
    if not spec:
        return {"pc": 0.0, "card": 0.0, "card_newer": False}
    src, dst = pc_save(appid, appdata), card_save(appid, card_root)
    pc = newest(src, spec["items"]) if src else 0.0
    card = newest(dst, spec["items"]) if dst else 0.0
    return {"pc": pc, "card": card, "card_newer": bool(pc and card and card > pc)}


def _copy_items(src: Path, dst: Path, items) -> int:
    n = 0
    dst.mkdir(parents=True, exist_ok=True)
    for i in items:
        s = src / i
        if s.is_dir():
            shutil.copytree(s, dst / i)
            n += 1
        elif s.is_file():
            shutil.copy2(s, dst / i)
            n += 1
    return n


def _remove_items(base: Path, items) -> None:
    for i in items:
        p = base / i
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()


def copy(appid, card_root, appdata=None, now: datetime.datetime | None = None) -> Path:
    """Backs up the card's save, then puts the PC's save in its place. Returns the backup folder (for Undo).
    ValueError when there is no PC save or the game isn't known."""
    spec = SAVES.get(int(appid))
    src, dst = pc_save(appid, appdata), card_save(appid, card_root)
    if not spec or src is None or dst is None:
        raise ValueError("no PC save for this game")
    stamp = (now or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")
    backup = Path(card_root, "roms", "ports", _folder(appid), BACKUPS, stamp)
    k = 1
    while backup.exists():
        backup = backup.with_name(f"{stamp}-{k}")
        k += 1
    backup.mkdir(parents=True)
    kept = _copy_items(dst, backup, spec["items"]) if dst.is_dir() else 0
    _remove_items(dst, spec["items"])
    copied = _copy_items(src, dst, spec["items"])
    log.info("save copied for app %s: %d items, %d kept in the backup", appid, copied, kept)
    return backup


def undo(appid, card_root, backup) -> None:
    """Puts the card's save back exactly as the backup holds it (items the backup doesn't have are removed)."""
    spec, dst = SAVES.get(int(appid)), card_save(appid, card_root)
    if not spec or dst is None or not Path(backup).is_dir():
        raise ValueError("nothing to undo")
    _remove_items(dst, spec["items"])
    _copy_items(Path(backup), dst, spec["items"])
