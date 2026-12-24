"""Games whose file is gone leave the shelf by themselves (2026-12-24, SP 6: a port's launcher was moved away and its cart stayed, up to
START > Rescan games). The library is only read again at a start, never after a game: the way back is short on purpose.

- Watch.tick (App._poll_background): the shelf on screen is looked at once it is still, each time it is entered and after a game: on a
  thread, only that shelf's own games (MOST at most, the ones around the chosen game first), never the whole card. Looked at twice,
  CONFIRM_S apart.
- at_start (App.launch): a game that is started and isn't there: said in plain words, taken off, nothing is run or counted.
Off the shelf only: play time, favourites, folders and looks are kept by the game's key (state.json and the others drop nothing), so all
of it is back when a scan finds the file again (every start, or Rescan games).

A games card that is missing for a moment never empties a shelf. A game counts as gone only when the system says "no such file" (a read
error says nothing) AND its folder still lists AND other known games are there; more than half of what was looked at missing at once
looks like a card, not like a tidy-up, and is left alone. keep_old does the same for a whole scan's result.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

CALM_S = 1.5         # the shelf still this long first
CONFIRM_S = 3.0      # a second look this much later
AGAIN_S = 30.0       # the same shelf not again within this time (after a game: at once)
MOST = 200           # games looked at in one go
LIST_FROM = 4        # this many games in one folder: the folder is listed once, instead of asking for each file
WITNESSES = 8        # other games asked whether the card is there


def missing(path) -> bool | None:
    """True: no such file or folder. None: can't be told (a read error)."""
    try:
        os.stat(path)
        return False
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        return None


def is_file_game(game) -> bool:
    """A game that is a file or folder here (not a link into a launcher, a made-up one, or an app's document)."""
    return not hasattr(game, "uri") and not getattr(game, "demo", False) and "://" not in str(game.path)


def _under(path, folder) -> bool:
    try:
        Path(path).relative_to(folder)
        return True
    except ValueError:
        return False


def _top(path, roms: Path) -> Path:
    """The system's folder: roms/<system>, or the game's own folder outside roms."""
    path = Path(path)
    if _under(path, roms):
        parts = path.relative_to(roms).parts
        return roms / parts[0] if len(parts) > 1 else roms
    return path.parent


def _lists(folder) -> bool:
    """The folder can be read and holds something (an unplugged card's mount point is empty)."""
    try:
        with os.scandir(folder) as entries:
            return next(entries, None) is not None
    except OSError:
        return False


def _any_there(paths) -> bool:
    step = max(1, len(paths) // WITNESSES)
    return any(missing(p) is False for p in paths[::step][:WITNESSES])


def really(path, known, roms, started: bool = False) -> bool:
    """`path` is missing: is it really gone, or is the card? `known`: every known game's path. `started`: one game somebody started, so
    another system's games are witnesses enough even when nothing else is left in its own folder."""
    roms = Path(roms)
    top = _top(path, roms)
    if not _lists(top):
        return False
    others = [p for p in known if p != path]
    beside = [p for p in others if _under(p, top)]
    if beside and (_any_there(beside) or not started):
        return _any_there(beside)
    return _any_there([p for p in others if _under(p, roms)])


def look(games, breathe=lambda: None) -> list:
    """The ones of `games` whose file isn't there."""
    folders: dict = {}
    for g in games:
        folders.setdefault(str(Path(g.path).parent), []).append(g)
    out = []
    for folder, some in folders.items():
        breathe()
        if len(some) >= LIST_FROM:
            try:
                names = {name.casefold() for name in os.listdir(folder)}
            except (FileNotFoundError, NotADirectoryError):
                names = set()
            except OSError:
                continue                                   # can't be read: says nothing about its games
            some = [g for g in some if Path(g.path).name.casefold() not in names]
        for g in some:
            breathe()
            if missing(g.path):
                out.append(g)
    return out


def find(games, known, roms, breathe=lambda: None, wait=time.sleep) -> list:
    """The games of a shelf that are gone for good (this module's rules). On a thread."""
    first = look(games, breathe)
    if not first:
        return []
    wait(CONFIRM_S)
    twice = look(first, breathe)
    if len(twice) > 3 and len(twice) * 2 > len(games):
        log.warning("%d of %d games of a shelf can't be found: that looks like the card, nothing is taken off", len(twice), len(games))
        return []
    return [g for g in twice if really(g.path, known, roms)]


def keep_old(old: dict, new: dict, roms) -> bool:
    """A scan's result `new` against the library so far. True: every game file is gone at once: the card, so the old library stays. A
    system whose folder can't be read just now keeps its games (put into `new`)."""
    roms = Path(roms)

    def files(library):
        return [g for games in library.values() for g in games if is_file_game(g) and _under(g.path, roms)]
    had = files(old)
    if len(had) >= 2 and not files(new):
        return True
    for sid, games in old.items():
        mine = [g for g in games if is_file_game(g) and _under(g.path, roms)]
        if not mine or new.get(sid):
            continue
        try:
            os.listdir(_top(mine[0].path, roms))
        except (FileNotFoundError, NotADirectoryError):
            continue                                       # the folder was taken away
        except OSError as exc:
            log.warning("%s can't be read just now (%s): its %d games stay", sid, exc, len(mine))
            new[sid] = list(games)
    return False


def applies(app) -> bool:
    cfg = app.cfg
    return app.build != "android" and not getattr(cfg, "dry_run", False) and not getattr(cfg, "demo", False)


def _place(app) -> tuple:
    return ("on the card", "games card") if app.build == "lite" else ("there", "games folder")


def _known(app) -> list:
    return [g.path for games in app.library.values() for g in games if is_file_game(g)]


def take_off(app, games) -> int:
    """These games off every shelf, and out of next time's quick start. Nothing saved about them is touched. -> how many."""
    from . import library_cache
    keys = {g.key for g in games}
    count = 0
    for some in app.library.values():
        left = [g for g in some if g.key not in keys]
        count += len(some) - len(left)
        some[:] = left
    if not count:
        return 0
    log.info("no longer there, off the shelves: %s", ", ".join(sorted(keys)[:8]) + (", ..." if len(keys) > 8 else ""))
    now = {sid: list(some) for sid, some in app.library.items()}
    cfg = app.cfg
    # (its name: a game started this moment waits for no half-written list, handoff.JOB_THREADS)
    threading.Thread(target=library_cache.save, args=(library_cache.path_for(cfg.data_dir), now, cfg.roms_dir, cfg.labels_dir),
                     name="quiet-rescan", daemon=True).start()
    for key in keys:
        app.renderer.art.forget(key)
    app.renderer._warmed.clear()
    app.build_shelves()
    if app.mode == "shelf" and (app.shelf is None or not app.shelf.games):
        app.mode = "home"
    app.cam, app.home_cam = float(app.index), float(app.home_i)      # the next game is there at once, no scrolling
    return count


def at_start(app, game) -> bool:
    """App.launch: True when `game` isn't there; then it was said, and nothing may be started."""
    if not applies(app) or getattr(app, "playing", None) is not None or not is_file_game(game):
        return False
    if not any(g.key == game.key for games in app.library.values() for g in games) or not missing(game.path):
        return False
    app.gone.left = game.key
    log.warning("started, but its file isn't there: %s", game.path)
    if really(game.path, _known(app), app.cfg.roms_dir, started=True):
        take_off(app, [game])
        app.notify(f"This game is no longer {_place(app)[0]}. It's off the shelf now, play time is kept.", 6)
    else:
        app.notify(f"Can't find this game right now. Check the {_place(app)[1]}, then try again.", 6)
    return True


class Watch:
    """The look at the shelf on screen. One per App."""

    def __init__(self):
        self.shelf = None            # the id of the shelf this visit was looked at
        self.seen: dict = {}         # shelf id -> when
        self.calm = None             # still since
        self.found: list | None = None      # the thread's answer, until it is applied
        self.busy = False
        self.left = None             # the key of the game at_start took off (or couldn't find): no cart comes out of the slot

    def just_left(self, game) -> bool:
        left, self.left = self.left, None
        return left == game.key

    def after_game(self) -> None:
        self.shelf, self.seen = None, {}

    def tick(self, app, now: float) -> None:
        if not applies(app):
            return
        if app.mode != "shelf":
            self.shelf = None
        if self.found is None and (self.busy or app.mode != "shelf" or app.shelf is None or app.shelf.id == self.shelf):
            self.calm = None
            return
        if not self._still(app):
            self.calm = None
            return
        if self.found is not None:
            self._apply(app)
            return
        if self.calm is None:
            self.calm = now
        if now - self.calm < CALM_S:
            return
        shelf = app.shelf
        self.shelf, self.calm = shelf.id, None
        if now - self.seen.get(shelf.id, -AGAIN_S) < AGAIN_S or shelf is getattr(app, "store_shelf", None):
            return
        self.seen[shelf.id] = now
        self._start(app, shelf)

    @staticmethod
    def _still(app) -> bool:
        preload = getattr(app, "preload", None)
        return (app._quiet_ok() and app._quiet is None and not getattr(app, "_quiet_steps", None) and not app.loading
                and app.page is None and getattr(app, "playing", None) is None and getattr(app, "foreign_game", None) is None
                and getattr(app, "_held", None) is None and (preload is None or preload.ended))

    def _start(self, app, shelf) -> None:
        at = app.index
        near = sorted(range(len(shelf.games)), key=lambda i: abs(i - at))
        games = [g for g in (shelf.games[i] for i in near) if is_file_game(g)][:MOST]
        if not games:
            return
        known, roms, breathe = _known(app), app.cfg.roms_dir, app._breather(most=10.0)
        self.busy = True

        def work():
            found = []
            try:
                found = find(games, known, roms, breathe)
            except Exception:  # noqa: BLE001 - only this look is lost
                log.exception("the look for games that are gone failed")
            self.found = found or None
            self.busy = False
        threading.Thread(target=work, name="gone-look", daemon=True).start()

    def _apply(self, app) -> None:
        found, self.found = self.found, None
        found = [g for g in found if missing(g.path)]            # (a menu was open since: once more)
        n = take_off(app, found) if found else 0
        if n == 1:
            app.notify(f"No longer {_place(app)[0]}: {found[0].title}", 4)       # (a long title is cut, never the words)
        elif n:
            app.notify(f"{n} games are no longer {_place(app)[0]}. They're off the shelf now.", 4)
