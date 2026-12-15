"""The user's own stickers (owner, 2026-11-28: "set up the stickers so it is easy to add new ones without a whole new build").

A PNG put in <data_dir>/stickers/ (the PC: %APPDATA%\\CartShelf\\stickers; the handheld: /userdata/system/cartshelf/stickers) is a sticker
on the Desk Editor's sheet, after the built-in ones, the next time the editor opens: no build, no restart. Its placement name is
"own:<file name>" (desk.json), and it moves, turns, sizes, peels and comes off like the others. A file that is gone or can't be read is
skipped quietly: nothing drawn, never an error. The pictures live only in the data folder; the one that comes
with CartShelf (Gumbo, assets/stickers) is copied there on a new install (first_run.py).
"""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

PREFIX = "own:"
FOLDER = "stickers"
EXTS = (".png",)
MOST = 24                      # own stickers on the sheet at most (the first 24 by name)

_root: list = []
_pictures: dict = {}           # name -> the picture trimmed to what shows, or None (gone / unreadable): read once per opening


def use(data_dir) -> None:
    """Where the data folder is (App, at start)."""
    _root[:] = [Path(data_dir)]


def folder() -> Path | None:
    return _root[0] / FOLDER if _root else None


def is_own(name) -> bool:
    return isinstance(name, str) and name.startswith(PREFIX)


def names() -> list:
    """The own stickers there now, by file name ("own:<file>"); read when the Desk Editor opens. Forgets the pictures read before, so a
    changed or new file shows as it is now."""
    _pictures.clear()
    d = folder()
    try:
        files = sorted((p.name for p in d.iterdir() if p.is_file() and p.suffix.lower() in EXTS and not p.name.startswith(".")),
                       key=str.casefold) if d is not None and d.is_dir() else []
    except OSError:
        files = []
    return [PREFIX + f for f in files[:MOST]]


def path(name: str) -> Path | None:
    d = folder()
    file = name[len(PREFIX):] if is_own(name) else ""
    if d is None or not file or Path(file).name != file:      # a plain file name only: never a path out of the folder
        return None
    return d / file


def title(name: str) -> str:
    """What the editor's header calls it: the file's name without its ending, - and _ as spaces ("pebble-by-friend.png" -> "Pebble by friend")."""
    stem = Path(name[len(PREFIX):]).stem.replace("-", " ").replace("_", " ").strip()
    return (stem[:1].upper() + stem[1:]) if stem else "Sticker"


def picture(name: str):
    """The picture, trimmed to its visible part (a plain SRCALPHA surface), or None when it's gone or can't be read. Read once (until
    names() is called again), so drawing never opens the file twice."""
    if name in _pictures:
        return _pictures[name]
    got = None
    p = path(name)
    if p is not None:
        try:
            import pygame
            img = pygame.image.load(str(p))           # (never converted for the screen: valid across a reopened one, as desk_look's)
            box = img.get_bounding_rect() if img.get_flags() & pygame.SRCALPHA else img.get_rect()
            if box.w and box.h:
                got = pygame.Surface(box.size, pygame.SRCALPHA)
                got.blit(img, (0, 0), box)
        except Exception as exc:  # noqa: BLE001 - a broken picture is skipped, never an error
            log.info("own sticker %s not shown: %s", name, exc)
            got = None
    _pictures[name] = got
    return got
