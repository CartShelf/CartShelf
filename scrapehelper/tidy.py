"""Which pictures the helper made (a manifest), and "Delete art not in use" (owner, 2026-11-22).

Manifest: <data_dir>/scrapehelper_files.json {"<path relative to data_dir>": {"kind", "bytes"}}. Every
picture a run writes is added (record_fresh: images in the helper's folders newer than the run's start).
Only files listed there can ever be deleted: never the user's own pictures, Skraper's, gamelist's or
ES-DE's (they're outside the manifest).

In use (agreed with the UI functionality session): what CartShelf draws for each game right now
(art.label_choice with the place's theme.json and its cart-photo setting), every Cart Editor choice
(theme.cart_games[*]["label"]: deleting one would silently change that cart), the shape picture that
serves the game's current shape, and logo.json files (tiny; they go with their picture folder).
Also in use (2026-11-28): every current Choose-covers pick (scrapehelper_picks.json), and the Cart Editor's choices on a
card, named there by the handheld's path.

Clips (owner, 2026-11-28, "Clips too"): only clips the helper made (videos/_helper.json, unchanged) for games that are no
longer on their shelf, and only on a shelf that still has games here.

Deleting (the list page, ui_extra.TidyPage): to the Recycle Bin where Windows keeps one (a fixed drive). Where it has
none (an SD card, a USB stick) only after the user's own "can't be undone" yes. If the Recycle Bin fails, nothing is
deleted for good instead.
"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

MANIFEST = "scrapehelper_files.json"
FOLDERS = ("labels", "cartphotos", "boxart", "covers", "shapes")
IMAGE_EXTS = (".png", ".jpg", ".jpeg")


class Manifest:
    def __init__(self, card):
        self.root = Path(card.data)
        self.file = self.root / MANIFEST
        try:
            raw = json.loads(self.file.read_text(encoding="utf-8"))
            self.entries = raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            self.entries = {}

    def rel(self, path) -> str:
        return Path(os.path.relpath(path, self.root)).as_posix()

    def add(self, path, kind: str) -> None:
        try:
            size = Path(path).stat().st_size
        except OSError:
            return
        self.entries[self.rel(path)] = {"kind": kind, "bytes": size}

    def forget(self, path) -> None:
        self.entries.pop(self.rel(path), None)

    def files(self) -> list:
        """(path, bytes) of every listed file that still exists."""
        out = []
        for rel, info in self.entries.items():
            p = self.root / rel
            if p.is_file():
                out.append((p, p.stat().st_size))
        return out

    def save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_name(MANIFEST + ".part")
        tmp.write_text(json.dumps(self.entries, indent=0, ensure_ascii=False), encoding="utf-8")
        from cartshelf import safe_fs
        safe_fs.replace(tmp, self.file)   # retried: Windows may hold the file a moment


def record_fresh(card, since: float) -> int:
    """Add every picture in the helper's folders written at or after `since` (this run)."""
    m = Manifest(card)
    n = 0
    for sub in FOLDERS:
        root = Path(card.data) / sub
        if not root.is_dir():
            continue
        for f in root.rglob("*"):
            if f.suffix.lower() in IMAGE_EXTS and f.is_file() and f.stat().st_mtime >= since - 2:
                if m.rel(f) not in m.entries:
                    m.add(f, sub)
                    n += 1
    if n:
        m.save()
    return n


def load_theme(card):
    """The place's theme.json + cart-photo setting, as CartShelf would use them."""
    from cartshelf import art
    from cartshelf.theme import Theme
    try:
        cfg = json.loads((Path(card.data) / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        cfg = {}
    art.use_cart_photos(cfg.get("cart_art", "skraper") not in ("cartshelf", "retroshelf"))  # (the second: saved before the rename)
    return Theme.load(Path(card.data) / "theme.json")


def in_use(card, theme, games: list) -> set:
    """normcase'd paths CartShelf uses right now (see the module docstring)."""
    from cartshelf import art, shapes
    from .shapeart import (COMPOSE_FILES, KINDS, LABEL_ASPECT, LOGO_FROM, SQUARE_FILE, main_picture, port_on_card, ratio,
                           shape_dir)
    keep = set()

    def add(p):
        if p:
            keep.add(os.path.normcase(os.path.abspath(p)))
    for g in games:
        kind, path = art.label_choice(theme, g)
        add(path)
        main, aspect = main_picture(theme, g, card)
        add(main)
        if port_on_card(card, g):     # kept for any shape picked later, offline on the handheld (+ its square art)
            for name in (*COMPOSE_FILES, SQUARE_FILE):
                add(shape_dir(card, g) / name)
        media = shapes.shape_for(theme, g)
        la = LABEL_ASPECT.get(media)
        if la is None:
            continue
        folder = shape_dir(card, g)
        best, best_r = None, ratio(aspect, la) if aspect else float("inf")
        for k, (ka, _, _) in KINDS.items():
            f = folder / f"{k}.jpg"
            if f.is_file() and ratio(ka, la) < best_r:
                best, best_r = f, ratio(ka, la)
        if best_r > 1.0 and best is not None:
            add(best)
        if best_r > LOGO_FROM:        # CartShelf may draw the logo over background (or the square) here
            for name in (*COMPOSE_FILES, SQUARE_FILE):
                add(folder / name)
    for info in ((theme.cart_games or {}).values() if theme is not None else ()):
        label = (info or {}).get("label")
        if label and label != "text":
            add(label)
    return keep


def _keep_more(card, keep: set) -> None:
    """Also in use: every current Choose-covers pick (scrapehelper_picks.json, also one still waiting for theme.json), and
    the Cart Editor's choices on a card, which theme.json names by the handheld's path (/userdata/system/cartshelf/..., or the
    old folder's: saved before the move, copied with it)."""
    from .picks import HANDHELD_DATA, HANDHELD_OLD, LEDGER, _load
    for e in _load(Path(card.data) / LEDGER).values():
        if isinstance(e, dict) and isinstance(e.get("file"), str) and e["file"]:
            keep.add(os.path.normcase(os.path.abspath(Path(card.data) / e["file"])))
    theme = _load(Path(card.data) / "theme.json")
    for info in (theme.get("cart_games") or {}).values():
        label = info.get("label") if isinstance(info, dict) else None
        for base in (HANDHELD_DATA, HANDHELD_OLD):
            if isinstance(label, str) and label.startswith(base + "/"):
                keep.add(os.path.normcase(os.path.abspath(Path(card.data) / label[len(base) + 1:])))


def unused(card, theme, games: list) -> list:
    """(path, bytes) of helper-made pictures nothing uses now (never logo.json, never unlisted files)."""
    keep = in_use(card, theme, games)
    _keep_more(card, keep)
    return sorted((p, b) for p, b in Manifest(card).files()
                  if p.suffix.lower() in IMAGE_EXTS and os.path.normcase(os.path.abspath(p)) not in keep)


# -- the list page (owner, 2026-11-28: "Clips too": only clips the helper made, for games that are gone) ---------------
@dataclass
class Item:
    path: Path
    bytes: int
    shelf: str                 # system id
    name: str                  # the game's file stem (or the folder's name)
    what: str                  # "Box art", "Shape art", "Square art", "Logo on art", "Your pick", "Clip", ...
    clip: bool = False


WHAT = {"labels": "Label scan", "cartphotos": "Cart photo", "boxart": "Box art", "covers": "Cover", "altart": "Your pick"}
SHAPE_WHAT = {"hero.jpg": "Logo on art", "logo.png": "Logo on art", "square.jpg": "Square art"}


def describe(card, path: Path) -> tuple:
    """(shelf, name, what) of a file in the data folder, from where it lies."""
    parts = Path(os.path.relpath(path, card.data)).parts
    top = parts[0] if parts else ""
    shelf = parts[1] if len(parts) > 2 else ""
    if top in ("shapes", "altart") and len(parts) > 3:
        return shelf, parts[2], SHAPE_WHAT.get(parts[-1].lower(), "Shape art") if top == "shapes" else WHAT[top]
    if top == "videos":
        return shelf, Path(parts[-1]).stem, "Clip"
    return shelf, Path(parts[-1]).stem, WHAT.get(top, "Picture")


def gone_clips(card, games: list) -> list:
    """The helper's own clips (videos/_helper.json, unchanged since it made them) whose game is no longer on its shelf.
    Only for a shelf that still has games here: a shelf whose folder is missing (a card's folder not found, a ROM
    folder moved) says nothing about its clips, so they stay. Never a clip the helper didn't make (clips.py)."""
    from .clips import Clips
    from .covers import load_record, preview_rel
    vdir = Path(card.data) / "videos"
    own = Clips(vdir)
    here = {preview_rel(g) for g in games}
    shelves = {r.split("/", 1)[0] for r in here}
    covers, trailers = load_record(vdir), _json(vdir / "_trailers.json")
    out = []
    for rel in sorted(own.made):
        if rel in here or rel.split("/", 1)[0] not in shelves or not own.is_made(rel):
            continue
        f = vdir / rel
        what = "Steam trailer" if rel in trailers else "Animated cover" if rel in covers else "Clip"
        out.append(Item(f, f.stat().st_size, rel.split("/", 1)[0], Path(rel).stem, what, clip=True))
    return out


def unused_items(card, theme, games: list, clips: bool = True) -> list:
    """Everything the page offers: the helper's pictures nothing uses, then (clips=True) its clips of games that are gone."""
    out = []
    for p, b in unused(card, theme, games):
        shelf, name, what = describe(card, p)
        out.append(Item(p, b, shelf, name, what))
    return out + (gone_clips(card, games) if clips else [])


def _json(f: Path) -> dict:
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


DRIVE_FIXED = 3


def recycle_bin_here(path) -> bool:
    """Whether Windows keeps a Recycle Bin for this drive: fixed drives only. An SD card or a USB stick has none (a
    delete there can't be undone), and neither has a network folder."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        drive = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
        return ctypes.windll.kernel32.GetDriveTypeW(drive) == DRIVE_FIXED
    except Exception:
        return False


def removable(path) -> bool:
    """True where a delete can't be undone (no Recycle Bin there)."""
    return not recycle_bin_here(path)


def to_recycle_bin(paths: list) -> bool:
    """Windows' own delete with undo (SHFileOperationW, FOF_ALLOWUNDO), no dialogs. False = failed."""
    if sys.platform != "win32" or not paths:
        return False
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
    joined = "\0".join(os.path.abspath(p) for p in paths) + "\0\0"
    op = SHFILEOPSTRUCTW(None, FO_DELETE, joined, None,
                         FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI, False, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted


def delete(card, files: list, for_good: bool = False) -> tuple:
    """Delete `files` ((path, bytes) or Item) -> (count, bytes, where). where: "recycle bin"; "deleted" (for_good, only
    where there is no Recycle Bin); "failed" (the Recycle Bin said no: nothing is deleted for good instead); "ask"
    (no Recycle Bin and not for_good: nothing done). Only files the helper listed are ever touched, and each one gone
    is dropped from its record (the manifest; a clip from _helper.json and its credits)."""
    files = [(f.path, f.bytes) if isinstance(f, Item) else f for f in files]
    allowed = {os.path.normcase(os.path.abspath(p)) for p, _ in Manifest(card).files()}
    from .clips import Clips
    vdir = Path(card.data) / "videos"
    clips = Clips(vdir)
    allowed |= {os.path.normcase(os.path.abspath(vdir / r)) for r in clips.made if clips.is_made(r)}
    files = [(p, b) for p, b in files if os.path.normcase(os.path.abspath(p)) in allowed]
    if not files:
        return 0, 0, "deleted"
    paths = [p for p, _ in files]
    if recycle_bin_here(paths[0]):
        if not to_recycle_bin(paths):
            return 0, 0, "failed"
        where = "recycle bin"
    elif for_good:
        where = "deleted"
        for p in paths:
            try:
                p.unlink()
            except OSError:
                pass
    else:
        return 0, 0, "ask"
    gone = [(p, b) for p, b in files if not p.exists()]
    _forget(card, [p for p, _ in gone])
    return len(gone), sum(b for _, b in gone), where


def _forget(card, paths: list) -> None:
    from .clips import Clips
    from .covers import load_record, save_record
    m = Manifest(card)
    vdir = Path(card.data) / "videos"
    clips, covers, trailers = Clips(vdir), load_record(vdir), _json(vdir / "_trailers.json")
    n_cov, n_tr = len(covers), len(trailers)
    for p in paths:
        m.forget(p)
        try:
            rel = Path(os.path.relpath(p, vdir)).as_posix()
        except ValueError:
            continue
        if rel in clips.made:
            clips.made.pop(rel)
            clips.dirty = True
            covers.pop(rel, None)
            trailers.pop(rel, None)
    m.save()
    clips.save()
    if len(covers) != n_cov:
        save_record(vdir, covers)
    if len(trailers) != n_tr:
        from .trailers import _save
        _save(vdir / "_trailers.json", trailers)
