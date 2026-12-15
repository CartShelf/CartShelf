"""Demo games (owner, 2026-11-24): made-up games on the systems the user has none for, to see the shelves. PC build only; asked at the first start,
"All, with demo games" in Games & Library > Shelves > Systems without games (add_system.mode, 2026-11-30), off for everyone who was never asked
(cfg.demo_games: None / True / False).

They are no files and never in App.library: App.build_shelves asks `games` for a system whose library list is empty, and nothing else does. So the
library cache, New Games, All Games, Favorites, Recently Played, folders, play stats, the screensaver, RetroAchievements, art downloads, the trash and
"are there games?" never see them. A real game found for a system: its demo games are gone with the same build_shelves. Their keys ("demo:...") are no
system's. What could still reach one from its shelf asks `is_demo`: launch (no emulator, no play count), favourite, hide, info, folders, trash, emulator,
search, Random. The Cart Editor and Cart colour work; their settings are kept under the demo key and nothing else has it.

Three titles of ours a system (Duskridge, Cubeloom, Voltfist: owner 2026-11-28), each with a label drawn for that cart shape in code by
tools/draw_demo_labels90.py into assets/demo_labels; a label that isn't there: printed. "Asked at the first start", and once on an install with the file MARKER beside
the program (a build with demo games)."""
from __future__ import annotations

import re
from ..record import record   # (Game is a record, not a dataclass: 4b)
from pathlib import Path

from ..library import Game

PREFIX = "demo:"
LINE = "Demo game: nothing to start"
ONLY_LOOKS = "Demo game: only its looks can change"
PILL = "Demo games"
TITLE, WORDS = "Demo games", "Made-up games on every system you have no games for. They go when you add your own."
NOWHERE = Path("<demo game>")              # no file, and no name a file can have on Windows

NEW3 = ("Duskridge", "Cubeloom", "Voltfist")   # owner 2026-11-28 ("Yes, switch them"): the 90s labels, tools/draw_demo_labels90.py
GAMES = {                                  # system -> (the label's shape, its titles)
    "nes": ("tall", NEW3),
    "snes": ("strip", NEW3),
    "megadrive": ("squat", NEW3),
    "mastersystem": ("strip", NEW3),
    "gb": ("squat", NEW3),
    "gbc": ("squat", NEW3),
    "gba": ("wide", NEW3),
    "nds": ("square", NEW3),
    "n64": ("square", NEW3),
    "psx": ("disc", NEW3),
    "pcengine": ("hucard", NEW3),
    "pcenginecd": ("disc", NEW3),
    "dreamcast": ("disc", NEW3),
    "psp": ("disc", NEW3),
    "c64": ("strip", NEW3),
    "pico8": ("pico8", NEW3),
    "gamegear": ("strip", NEW3),
    "segacd": ("disc", NEW3),
    "fbneo": ("squat", NEW3),       # the board's label is a little wider than tall
    "mame": ("squat", NEW3),
    "neogeo": ("board", NEW3),         # its own cart (2026-11-30): a label wider than squat, narrower than the HuCard's
    "atari2600": ("squat", NEW3),      # the Atari cart (2026-11-30): its label is nearly square
    "atari7800": ("squat", NEW3),
    "saturn": ("disc", NEW3),
    "sega32x": ("squat", NEW3),
    "ngpc": ("squat", NEW3),
    "scummvm": ("strip", NEW3),
    "dos": ("strip", NEW3),
    "lynx": ("wide", NEW3),            # its own card (2026-12-01): a wide label
    "wswanc": ("squat", NEW3),
    "virtualboy": ("squat", NEW3),
    "ps2": ("disc", NEW3),
    "gc": ("disc", NEW3),
    "wii": ("disc", NEW3),
    "wiiu": ("disc", NEW3),
    "ps3": ("disc", NEW3),
    "n3ds": ("square", NEW3),
    "switch": ("switchcard", NEW3),
    "xbox": ("disc", NEW3),
}
MARKER = "ask_demo_games.txt"
FOLDER = Path(__file__).resolve().parent.parent.parent / "assets" / "demo_labels"
_made: dict = {}


@record
class DemoGame(Game):
    demo: bool = True


def is_demo(game) -> bool:
    return getattr(game, "demo", False) is True


def allowed(app) -> bool:
    """This build has them (the handheld and Android never)."""
    return getattr(app, "build", "") == "pc"


def on(app) -> bool:
    kiosk = getattr(app, "kiosk", None)
    return allowed(app) and app.cfg.demo_games is True and not getattr(app.cfg, "demo", False) and not (kiosk is not None and kiosk.locked)


def games(app, system) -> list:
    """A system's demo games, when it has none of the user's (hidden ones count) and they are on. The same ones every time: pictures and the place stay."""
    if not on(app) or system.id not in GAMES or app.library.get(system.id):
        return []
    if _made.get(system.id, (None,))[0] is not system:
        _made[system.id] = (system, [_game(system, title) for title in GAMES[system.id][1]])
    return list(_made[system.id][1])


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def key_of(sid: str, title: str) -> str:
    return f"{PREFIX}{sid}:{slug(title)}"


def picture(sid: str, title: str) -> Path:
    return FOLDER / f"{slug(title)}--{GAMES[sid][0]}.png"


def _game(system, title: str) -> DemoGame:
    pic = picture(system.id, title)
    pic = pic if pic.is_file() else None
    return DemoGame(system, NOWHERE, title, pic, key_of(system.id, title), "label", (("label", pic),) if pic is not None else ())


def shelf_of(app):
    """The shelf in view when it is one of demo games."""
    if not allowed(app) or not app.shelves:
        return None
    shelf = app.shelf if app.mode == "shelf" else app.shelves[min(app.home_i, len(app.shelves) - 1)]
    return shelf if shelf is not None and shelf.games and is_demo(shelf.games[0]) else None


def refused(app, game) -> bool:
    """What a demo game has none of (favourite, info, folder ...): says so."""
    if not is_demo(game):
        return False
    app.notify(ONLY_LOOKS, 3)
    return True


# -- the question and the switch ----------------------------------------------------------------------------------------------

def set_on(app, value: bool) -> None:
    from ..config import save_setting
    save_setting(app.cfg, "demo_games", bool(value))
    app.build_shelves()
    app.renderer._warmed.clear()


def switch(app) -> list:
    """A demo game's This game (Games & Library > Shelves has it as "All, with demo games": add_system.mode_row)."""
    from ..menus import Item
    if not allowed(app):
        return []
    return [Item(TITLE, "toggle", get=lambda: app.cfg.demo_games is True, set=lambda v: set_on(app, v), help=WORDS)]


def ask(app, then=None):
    """The first start's question, before the page `then` makes (the ROM folder's); None = answered already."""
    from ..menus import Item, Menu
    if not allowed(app) or app.cfg.demo_games is not None or getattr(app.cfg, "demo", False):
        return None
    after = then().load() if then is not None else None

    def answer(value):
        set_on(app, value)
        app.menu = after
    return Menu("Show demo games?", [
        Item("Yes, on systems without games", action=lambda: answer(True), help=WORDS),
        Item("No", action=lambda: answer(False), help="Later: START > Games & Library > Shelves > Systems without games.")], parent=after)      # B: no answer, on to that page


def marker():
    """The file a build with demo games's installer lays beside the program, or None. It stays there: the answer in config.json ends the asking."""
    import sys
    path = Path(sys.executable).parent / MARKER
    return path if getattr(sys, "frozen", False) and path.is_file() else None


def ask_again(app):
    """An install that is there already: asked once when the marker is (not in a locked kiosk, not behind the desktop's icons)."""
    back = getattr(app, "back", None)
    if marker() is None or app.kiosk.locked or (back is not None and back.on):
        return None
    return ask(app)


def this_game(app, game):
    """START > This game: only what can change."""
    from ..menus import Menu, cart_colour_row, info
    return Menu("This game", [info(game.title, lambda: "demo game"),
                              cart_colour_row(app, game),
                              *switch(app)])
