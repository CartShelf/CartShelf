"""Games & Library > Emulators (PC build; owner, 2026-11-25): which emulators were found, where, for which systems; "Choose a program ..." for one that
wasn't. A choice is one line in a file of CartShelf's own (emulator_choices.py); emulators.json and the emulator's own files are never touched, nothing is
started here."""
from __future__ import annotations

from pathlib import Path

from . import emulator_choices, emulator_list, emulator_places

FILTER = "Programs\0*.exe\0All files\0*.*\0\0"


def _shorts(app, ids) -> str:
    from ..systems import for_build
    return ", ".join(s.short for s in for_build("pc") if s.id in ids)


def _few(app, ids) -> str:
    """For a row: up to three, else how many."""
    return _shorts(app, ids) if len(ids) <= 3 else f"{len(ids)} systems"


def _plays(table, emulator: str) -> list:
    """The systems the table starts with it."""
    from .emulators import emulators_in
    return [sid for sid, cmds in table.systems.items() if any(emulator in emulators_in(c) for _, c in cmds)]


def found(cfg) -> list:
    """[(Emulator, its program, systems)] of those that are here."""
    from .. import pc
    table, finder = pc.emulator_table(cfg)
    out = []
    for e in emulator_list.EMULATORS:
        exe = finder.exe(e.id)
        if exe is not None:
            out.append((e, exe, _plays(table, e.id)))
    return out


def without(app) -> list:
    """The systems that have ROM games and nothing to start them."""
    from .. import pc
    from ..systems import for_build
    from . import emulators
    table, finder = pc.emulator_table(app.cfg)
    out = []
    for s in for_build("pc"):
        games = [g for g in (getattr(app, "library", None) or {}).get(s.id, ()) if not getattr(g, "uri", None) and not pc.is_shortcut(g)] if s.extensions else []
        if games:
            try:
                emulators.resolve(table, s.id, games[0].path, finder, roms_dir=app.cfg.roms_dir)
            except emulators.Missing:
                out.append(s)
    return out


def own(cfg, emulator: str) -> str:
    """The program the user chose for it here, or ""."""
    return emulator_choices.read(cfg, "chosen").get(emulator, "")


def set_own(cfg, emulator: str, program: str) -> bool:
    """The user's program for it, before every other place it may be; "" = as found again. What is written in emulators.json by hand isn't touched."""
    return emulator_choices.write(cfg, "chosen", emulator, program)


def _refused(program: str) -> str:
    """Why this can't be an emulator, or ""."""
    import sys
    p = Path(program)
    if p.suffix.lower() != ".exe":
        return "Choose the emulator's .exe file"
    if set(program) & set("%") or program[1:3] not in (":\\", ":/"):
        return "That place can't be used: choose a program on a drive of this PC"
    try:
        if not p.is_file():
            return "That program isn't there"
    except OSError:
        return "That program can't be read"
    if getattr(sys, "frozen", False) and p.resolve().parent == Path(sys.executable).resolve().parent:
        return "That is CartShelf itself"
    return ""


def _say(app, words: str) -> None:
    app.notify(words, 4)


def choose(app, emulator: str = "", program: str | None = None, then=None) -> None:
    """Windows' own Open dialog, then whose it is: the emulator asked for, or the one its name says, or the list. `then()` when it was saved."""
    from .custom_menus import _window, pick_file
    name = emulator_list.BY_ID[emulator].name if emulator else ""
    if program is None:
        program = pick_file(f"Choose {name}" if name else "Choose an emulator", FILTER, _window())
    if not program:
        return
    why = _refused(program)
    if why:
        _say(app, why)
        return
    may = [emulator_list.BY_ID[emulator]] if emulator else emulator_list.by_program(Path(program).name)
    if len(may) == 1:
        _use(app, may[0], program, then)
    else:
        app.open_submenu(_which(app, program))


def _which(app, program: str):
    from ..menus import Item, Menu
    return Menu(f"What is {Path(program).name}?", [
        Item(e.name, action=lambda e=e: _use(app, e, program), help=f"Starts {_shorts(app, e.plays)} games the way {e.name} wants it." if e.plays else
             "CartShelf doesn't start games with this one yet.") for e in emulator_list.EMULATORS])


def _use(app, e, program: str, then=None) -> None:
    if set_own(app.cfg, e.id, program):
        _say(app, f"{e.name}: {program}")
        _back(app)
        if then is not None:
            then()


def _back(app) -> None:
    """The Emulators page, as things are now, whatever page of it was open."""
    page_, mine = app.menu, None
    while page_ is not None:
        if page_.title == TITLE and mine is None:
            mine = page_
            page_.items, page_.paragraph = rows(app), words(app)
            page_.load()
        elif getattr(page_, "again", None) is not None:          # a game's Emulator page: what it can be started with now
            page_.items = page_.again()
            page_.load()
        page_ = page_.parent
    if mine is not None:
        app.menu = mine


def _one(app, e, exe, plays):
    from ..menus import Item, Menu, info
    mine = own(app.cfg, e.id)
    items = [info("Program", lambda: str(exe)), info("Starts", lambda: _shorts(app, plays) or "nothing yet"),
             Item("Choose another program ...", action=lambda: choose(app, e.id), help="Opens Windows' file window: mouse or keyboard. CartShelf remembers it; nothing else changes.")]
    if mine:
        def as_found():
            if set_own(app.cfg, e.id, ""):
                _back(app)
        items.append(Item("As found", action=as_found, help=f"Forgets your choice ({mine})."))
    return Menu(e.name, items)


def look_again(app) -> None:
    from .. import pc

    def work():
        emulator_places.forget()
        return emulator_places.wait(emulator_places.MOST_S + 5)

    def done(_):
        pc.emulator_table(app.cfg, refresh=True)
        _say(app, f"Emulators: {len(found(app.cfg))} found")
        _back(app)
    app.background("Looking for emulators...", work, done)


TITLE = "Emulators"


def rows(app) -> list:
    from ..menus import Item, info, submenu
    items = []
    for e, exe, plays in found(app.cfg):
        items.append(submenu(f"{e.name}   {_few(app, plays) or 'found only'}", lambda e=e, exe=exe, plays=plays: _one(app, e, exe, plays), str(exe)))
    items += [info(s.name, lambda: "no emulator found") for s in without(app)]
    items += [Item("Choose a program ...", action=lambda: choose(app), help="An emulator that wasn't found: choose its .exe. Opens Windows' file window: mouse or keyboard."),
              Item("Look again", action=lambda: look_again(app), help="After you installed or moved an emulator. Reads names only; nothing is started.")]
    return items


def words(app) -> tuple:
    """Above the rows."""
    if not emulator_places.known():
        return ("Still looking: Look again shows the rest.",)
    return () if found(app.cfg) else ("No emulator was found: choose yours.",)


def page(app):
    from ..menus import Menu
    return Menu(TITLE, rows(app), paragraph=words(app))
