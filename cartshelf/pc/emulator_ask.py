"""Before the first game of an emulator CartShelf found by itself (emulator_places.py): which program it is, and is that the one? (Owner, 2026-11-25, with
"but of course only for games that use emulators": never for Steam, Epic, Minecraft, shortcuts, the user's own programs or demo games.)

Not asked about: a program a rule named (EmuDeck, ES-DE, PATH, App Paths: as ever) or the user chose. Asked once for each program: another place is another
program. The answer is one line in a file of CartShelf's own (emulator_choices.py). In a locked kiosk nobody is asked and it isn't started: whoever unlocks it says
yes once."""
from __future__ import annotations

import os

from . import emulator_choices, emulator_list

_YES: set = set()         # said yes to in this run (kept also when it can't be written down)


def _same(a, b) -> bool:
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def approved(cfg, emulator: str, program) -> bool:
    if (emulator, os.path.normcase(str(program))) in _YES:
        return True
    said = emulator_choices.read(cfg, "asked").get(emulator)
    return said is not None and _same(said, program)


def approve(cfg, emulator: str, program) -> None:
    _YES.add((emulator, os.path.normcase(str(program))))
    emulator_choices.write(cfg, "asked", emulator, str(program))


def ask(app, game) -> bool:
    """True: the page is up (or a locked kiosk refused), the game doesn't start now."""
    from .. import pc
    if getattr(game, "uri", None) or getattr(game, "demo", False) or not game.system.extensions or pc.is_shortcut(game):
        return False
    return about(app, game, getattr(pc.rom_command(app.cfg, game), "found", None))


def about(app, game, found) -> bool:
    """`found`: (emulator, program) of the command that is to be started, or None. App.launch asks with its own command again: between the first
    question and the start the search may have found a program."""
    if found is None or approved(app.cfg, *found):
        return False
    if app.kiosk.locked:
        app.notify(f"{_name(found[0])} was found but not said yes to yet: unlock the kiosk and start a game with it once", 6)
        return True
    app.menu = page(app, game, *found).load()
    return True


def _name(emulator: str) -> str:
    return emulator_list.BY_ID[emulator].name if emulator in emulator_list.BY_ID else emulator.title()


def page(app, game, emulator: str, program):
    from ..menus import Item, Menu
    from . import emulators_page
    name = _name(emulator)

    def play():
        approve(app.cfg, emulator, program)
        app.start_launch(game)

    def another():
        def then():
            app.menu = None
            app.start_launch(game)
        emulators_page.choose(app, emulator, then=then)
    menu = Menu(f"Start with {name}?", [
        Item("Play", action=play, close=True, help="Asked once for this program."),
        Item("Choose another program ...", action=another, help="Opens Windows' file window: mouse or keyboard."),
        Item("Not now", action=lambda: None, close=True, help="Back to the shelf. You are asked again next time."),
    ])
    menu.paragraph = (f"CartShelf found {name} on this PC by itself and hasn't started it before.", f"Game: {game.title}", f"Found at: {program}")
    return menu
