"""PC: "Open Scrape Helper" on START > Games & Library > Art & trailers (owner, 2026-11-25; mock-up menu-mocks/open-helper).

It starts ScrapeHelper.exe in its own window and nothing else: CartShelf stays open, sends it nothing, waits for nothing.
Where it is looked for, and only there:
    <CartShelf's folder>\\ScrapeHelper\\ScrapeHelper.exe       the installer's optional component ({app}\\ScrapeHelper)
    <the folder beside CartShelf's>\\ScrapeHelper\\ScrapeHelper.exe   the zips unpacked side by side (CartShelf-PC, ScrapeHelper)
Not found: a page says where it belongs (run the setup again and add it; or unzip it beside), and, once there is one, a row
that opens the download page in the browser. CartShelf never downloads or installs anything itself.
A source run (python main.py) has no CartShelf folder of its own: it says "not found".
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

NAME = "ScrapeHelper"
EXE = "ScrapeHelper.exe"
TITLE = "Open Scrape Helper"
HELP = "Starts the Scrape Helper in its own window. CartShelf stays."
# the public download page, once there is one (manager / owner decide); "" = the row isn't shown
DOWNLOAD_PAGE = ""
# what CartShelf's own start-up puts into its environment: not for another program
_OWN_ENV = ("CARTSHELF_", "SDL_", "PYGAME_")
DETACHED, NEW_GROUP, NO_WINDOW = 0x00000008, 0x00000200, 0x08000000


def program_folder() -> Path | None:
    """RetroShelf.exe's folder, or None for a source run."""  # RENAME-STEP2
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None


def places(folder: Path | None) -> list:
    if folder is None:
        return []
    return [folder / NAME / EXE, folder.parent / NAME / EXE]


def find(folder: Path | None = None, frozen=None) -> Path | None:
    """The Scrape Helper next to this CartShelf, or None."""
    folder = program_folder() if frozen is None and folder is None else folder
    for p in places(folder):
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def child_env(env=None) -> dict:
    """The environment for the helper: the user's own, without what CartShelf set up for itself."""
    env = dict(os.environ if env is None else env)
    return {k: v for k, v in env.items() if not k.upper().startswith(_OWN_ENV)}


def start(exe: Path, popen=subprocess.Popen) -> tuple:
    """Start it in its own window. Returns (ok, words for the toast)."""
    try:
        flags = DETACHED | NEW_GROUP if sys.platform == "win32" else 0
        popen([str(exe)], cwd=str(exe.parent), env=child_env(), creationflags=flags, close_fds=True,
              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError) as exc:
        log.warning("Scrape Helper not started: %s", type(exc).__name__)
        return False, "Couldn't start the Scrape Helper"
    log.info("Scrape Helper started")
    return True, "Scrape Helper opening in its own window"


def _blocked(app) -> bool:
    return getattr(getattr(app, "kiosk", None), "locked", False)


def items(app, folder: Path | None = None, frozen=None) -> list:
    """The row for the Art & trailers page ([] on the handheld, on Android and in a locked kiosk)."""
    if getattr(app, "build", "") != "pc" or _blocked(app):
        return []
    from ..menus import Item, Menu, submenu
    exe = find(folder, frozen)
    if exe is not None:
        def go():
            if app.cfg.dry_run or getattr(app.cfg, "demo", False):
                app.notify("Dry run: Scrape Helper", 3.5)
                return
            ok, words = start(exe)
            app.notify(words, 4)
        return [Item(TITLE, action=go, help=HELP)]

    def page():
        rows = [Item("Not found", "info", get=lambda: "beside CartShelf",
                     help="It belongs in CartShelf's folder, or beside it."),
                Item("Installed CartShelf", "info", get=lambda: "run its setup again, add Scrape Helper",
                     help="The setup offers to add only the Scrape Helper; CartShelf stays as it is."),
                Item("Unzipped CartShelf", "info", get=lambda: "unzip ScrapeHelper beside its folder",
                     help="The ScrapeHelper folder next to the CartShelf folder.")]
        if DOWNLOAD_PAGE:
            def page_open():
                if app.cfg.dry_run or getattr(app.cfg, "demo", False):
                    app.notify(f"Dry run: {DOWNLOAD_PAGE}", 3.5)
                    return
                from .. import launcher
                ok, _ = launcher.open_uri(DOWNLOAD_PAGE)
                app.notify("Opened in your browser" if ok else "Couldn't open the browser", 4)
            rows.append(Item("Open the download page", action=page_open,
                             help="Opens your browser. CartShelf downloads and installs nothing itself."))
        return Menu("Scrape Helper", rows)
    return [submenu(TITLE, page, "Not found next to CartShelf: where it goes.")]
