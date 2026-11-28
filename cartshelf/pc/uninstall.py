"""PC: "Uninstall in Steam..." and "Remove or uninstall..." (owner, 2026-11-23, as drawn). CartShelf deletes nothing: it hands
over to Steam (which asks again) or to Windows' own list of programs.

UNVERIFIED until the owner has tried Steam's link once (with Cancel in Steam): Valve's wiki lists steam://uninstall/<appid>
but warns that some commands no longer work, and what it does while Steam is closed isn't known.

Own programs: only Windows' Installed apps page is opened; no uninstaller is looked up or started. A click never takes a game off
a shelf: after Steam's link, CartShelf looks every few seconds whether Steam's own record of the game is gone, and then
scans again. A drive or library folder that can't be found is never taken for "uninstalled".
"""
from __future__ import annotations

import logging
import re
import time
from pathlib import Path

log = logging.getLogger(__name__)

APPID = re.compile(r"[0-9]{1,10}")          # ASCII digits only: the only thing that ever goes into the link
WINDOWS_PAGE = "ms-settings:appsfeatures"   # Microsoft: "Launch Windows Settings"
EVERY, GIVE_UP = 3.0, 30 * 60.0             # seconds between looks after the link; when to stop looking


def appid_of(game) -> str | None:
    """A Steam game's appid, or None (anything else: no row)."""
    system = getattr(game, "system", None)
    key = getattr(game, "key", "")
    if getattr(system, "id", "") != "steam" or not isinstance(key, str) or not key.startswith("steam:"):
        return None
    appid = key[len("steam:"):]
    return appid if APPID.fullmatch(appid) else None


def steam_link(appid: str) -> str:
    if not isinstance(appid, str) or not APPID.fullmatch(appid):
        raise ValueError("not a Steam appid")
    return f"steam://uninstall/{appid}"


def _allowed(app) -> bool:
    return getattr(app, "build", "") == "pc" and not getattr(getattr(app, "kiosk", None), "locked", False)


def _open(app, link: str, owner: str, done: str) -> bool:
    """The one place a link is opened."""
    if app.cfg.dry_run or getattr(app.cfg, "demo", False):
        app.notify(f"Dry run: {link}", 3.5)
        return False
    from .. import launcher
    ok, _ = launcher.open_uri(link)
    app.notify(done if ok else f"Couldn't open {owner}", 5)
    return ok


# -- Steam ------------------------------------------------------------------------------------------------------------

def steam_items(app, game) -> list:
    """This game's last row for a Steam game ([] for everything else)."""
    from ..menus import submenu
    if appid_of(game) is None or not _allowed(app):
        return []
    return [submenu("Uninstall in Steam...", lambda: steam_page(app, game),
                    "Steam asks you first and does it. CartShelf deletes nothing.")]


def steam_page(app, game):
    from ..menus import ask_first

    def go():
        appid = appid_of(game)
        if appid is None or not _allowed(app):
            return
        record = manifest(appid)                     # looked up before: afterwards it may be gone already
        if _open(app, steam_link(appid), "Steam", "Steam asks now. Nothing? Open Steam and press again."):
            watch(app, record)
    def done():
        app.menu = None
        go()
    return ask_first(app, f"Uninstall {_short(game.title)}?", ("Steam opens and asks you again.", "Saves that are only on this PC may be lost."),
                     "Open Steam's uninstall", done, "You can still cancel in Steam.")


def _short(title: str, n: int = 44) -> str:
    """A long title, cut so the page's heading (and its question mark) stays on screen."""
    return title if len(title) <= n else title[:n - 3].rstrip() + "..."


def _back(app, page) -> None:
    app.menu = page.parent


# -- the user's own programs --------------------------------------------------------------------------------------------

def program_items(app, game, remove) -> list:
    """This game's last row for one of the user's own programs. `remove` builds the existing "Remove" question."""
    from ..menus import submenu
    if not _allowed(app):
        return []
    return [submenu("Remove or uninstall...", lambda: program_page(app, game, remove),
                    "Off the shelf only, or to Windows' list of programs.")]


def program_page(app, game, remove):
    from ..menus import Item, Menu, submenu
    page = Menu(_short(game.title), [
        Item("Cancel", action=lambda: _back(app, page), help="Nothing happens."),
        submenu("Remove from CartShelf", remove, "Removes the shelf entry only. The program stays installed."),
        Item("Open Windows' Installed apps", close=True,
             action=lambda: _open(app, WINDOWS_PAGE, "Windows' Settings", "Windows' list of programs is open"),
             help="Windows' own list of programs: find it there and uninstall it yourself."),
    ])
    return page


# -- afterwards: is it really gone? -----------------------------------------------------------------------------------------

def manifest(appid: str) -> Path | None:
    """Steam's record of an installed game, or None."""
    from . import steam
    root = steam.find_root()
    for lib in steam.library_paths(root) if root is not None else ():
        p = lib / "steamapps" / f"appmanifest_{appid}.acf"
        if p.is_file():
            return p
    return None


def gone(record: Path) -> bool:
    """Sure only when the library folder is there and the record isn't."""
    try:
        return record.parent.is_dir() and not record.is_file()
    except OSError:
        return False


def watch(app, record: Path | None, clock=time.monotonic) -> None:
    """Look now and then; once it's gone, one quiet rescan (App's existing poll for "new things arrived")."""
    if record is None:
        return
    before, until, state = app._epic_poll, clock() + GIVE_UP, {"next": clock() + EVERY, "on": True}

    def poll() -> bool:
        new = bool(before()) if before is not None else False
        now = clock()
        if state["on"] and now >= state["next"]:
            state["next"] = now + EVERY
            if gone(record):
                state["on"] = False
                log.info("a Steam game was uninstalled: scanning again")
                new = True
            elif now > until:
                state["on"] = False
        if not state["on"] and app._epic_poll is poll:
            app._epic_poll = before                  # done: as it was
        return new
    app._epic_poll = poll
