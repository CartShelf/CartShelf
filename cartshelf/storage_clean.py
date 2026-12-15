"""Free up space (owner's pick "New page + trash", 2026-12-05; mock: notes storage-cleaner-mock-note-2026-12-05.md): A on
System Information > Storage opens the biggest games, largest first, each with its size and when it was last played. A on
one is trash_pages' own Move to trash (Cancel first, hold to confirm; it says what it frees and that saves, states and art
stay). The last row is the trash, where emptying frees the space.

Nothing is walked here: the sizes are the last finished count's (storage_view keeps the big game files and what each disc
list names, cache/storage-games.json), so the page opens at once and says "from the last count (as of ...)". Only games
romdelete may move are listed (no ports, arcade sets, store games, programs).
Where the trash is off (trash_pages.ON: Android until its own check) the Storage row stays as it was.
"""
from __future__ import annotations

import os
import posixpath
import time

from . import romdelete, storage_view, trash_pages

ROWS = 30                 # the biggest games listed (manager, 2026-12-05)
DEPTH = 4                 # disc lists naming lists (m3u > cue > bin), as romdelete.members allows
TITLE = "Free up space"


def offered(app, scan) -> bool:
    """A on Storage opens the page: a count is possible here and games can be moved."""
    if scan is None or not trash_pages.enabled(app):
        return False
    kiosk = getattr(app, "kiosk", None)
    return kiosk is None or kiosk.allows("hide_game")


# -- sizes -----------------------------------------------------------------------------------------------------------------

def measure(rel: str, data: dict, seen=None, depth: int = 0) -> tuple:
    """(bytes, files) of the game whose file is `rel` (under the ROMs folder, lower case), with what its lists name."""
    seen = set() if seen is None else seen
    if rel in seen:
        return 0, 0
    seen.add(rel)
    size, n = int(data["files"].get(rel, 0)), 1
    if rel.endswith(storage_view.LISTS) and depth < DEPTH:
        folder = posixpath.dirname(rel)
        for name in data["lists"].get(rel, ()):
            name = str(name).replace("\\", "/")
            if romdelete._escapes(name):
                continue
            more, k = measure(posixpath.normpath(posixpath.join(folder, name)).lower(), data, seen, depth + 1)
            size, n = size + more, n + k
    return size, n


def _rel(path, prefix: str):
    p = os.path.normcase(os.path.abspath(str(path)))
    if not p.startswith(prefix):
        return None
    return p[len(prefix):].replace(os.sep, "/").lower()


def biggest(app, data: dict, most: int = ROWS) -> list:
    """[(bytes, files, game)], biggest first: the games in the library that may be moved, sized from the kept count."""
    root = str(data.get("root") or app.cfg.roms_dir)
    prefix = os.path.join(os.path.normcase(os.path.abspath(root)), "")
    out, keys = [], set()
    for g in app.all_games():
        if g.key in keys or not romdelete.offered(g):
            continue
        keys.add(g.key)
        rel = _rel(g.path, prefix)
        if rel is None:
            continue
        size, n = measure(rel, data)
        if size > 0:
            out.append((size, n, g))
    out.sort(key=lambda t: (-t[0], str(t[2].title).lower()))
    return out[:most]


# -- words -----------------------------------------------------------------------------------------------------------------

def ago(when, now: float) -> str:
    """ "14 Aug, 3 months ago", "today", "never"."""
    if not when:
        return "never"
    days = int(max(0, now - float(when)) // 86400)
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    day = time.strftime("%d %b", time.localtime(float(when))).lstrip("0")
    if days < 31:
        span = f"{days} days ago"
    elif days < 365:
        span = f"{days // 30} month{'s' if days // 30 != 1 else ''} ago"
    else:
        span = f"{days // 365} year{'s' if days // 365 != 1 else ''} ago"
    return f"{day}, {span}"


def _system(game) -> str:
    system = getattr(game, "system", None)
    return str(getattr(system, "short", "") or getattr(system, "name", "") or "")


def _last(app, game):
    state = getattr(app, "state", None)
    plays = getattr(state, "plays", None) or {}
    return (plays.get(game.key) or {}).get("last")


# -- the page --------------------------------------------------------------------------------------------------------------

def page(app, scan, sel: int = 0, now=None):
    from .menus import Item, Menu, submenu
    now = time.time() if now is None else now
    place = "drive" if trash_pages._build(app) == "pc" else "card"
    trash = trash_pages.uses_trash(app)
    where = "Move to trash" if trash else "Move to Recycle Bin"
    data = scan.games() if scan is not None else None
    items = []
    if data is None:
        said = (f"Still counting what's on the {place}. Your biggest games show here when it's done."
                if scan is not None and scan.running else
                f"Not counted yet: Storage counts what's on the {place} when System Information is open.")
    else:
        found = biggest(app, data)
        said = (f"Your biggest games, from the last count (as of {storage_view.when_words(data['at'], now)}). "
                f"A on one: {where}, asks first.") if found else "No games to list: none of them is big enough to matter."
        for size, n, g in found:
            words = f"{_system(g)} · {n} file{'s' if n != 1 else ''} · last played {ago(_last(app, g), now)}. " \
                    "Its saves, states and art stay."
            items.append(Item(f"{g.title} · {_system(g)}" if _system(g) else str(g.title),
                              action=lambda g=g: _move(app, scan, g), help=words, right=storage_view.size_words(size)))
    if trash:
        gone = romdelete.entries(trash_pages.roots(app))
        if gone:
            size = storage_view.size_words(sum(e.size for e in gone))
            items.append(submenu(f"Trash: {trash_pages._count(gone)}, {size}", lambda: trash_pages.trash_menu(app),
                                 f"Still on the {place} until you empty the trash: emptying it frees the {size}."))
    m = Menu(TITLE, items, paragraph=(said,))
    m.sel = max(0, min(sel, len(items) - 1))
    return m


def _move(app, scan, game) -> None:
    """trash_pages' Move to trash for this game; once it's done this page comes back without it."""
    here = app.menu

    def back():
        m = page(app, scan, getattr(here, "sel", 0))
        m.parent = getattr(here, "parent", None)
        return m.load()
    trash_pages.ask_move(app, game, back=back)
