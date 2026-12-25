"""What a game or a console offers at once (owner's pick of the mock-ups, 2026-11-23): on Android a finger held on it opens it as a sheet by
the thumb (android/hold_sheet.py); a PC's right click is meant to open the same menu. Ordinary menus, made of the rows the menus already
have, so there is one place for each. Also the list of a shelf's sorts (the Sort button). Never in a locked kiosk."""
from __future__ import annotations

from dataclasses import dataclass

from . import add_system, console_editor, motion, sorting

SHEET = 0.22                       # s: it comes up (as pull.py's question)


@dataclass
class Hold:
    """How it is drawn as a sheet."""
    sub: str = ""
    game: object = None            # its cart beside the title
    main: bool = False             # the first item is the big one
    now: str = ""                  # the item that is so now (a list of sorts)


def _menu(app, title: str, items: list, hold: Hold):
    from .menus import Menu
    m = Menu(title, items, preview=not getattr(app.input, "tv", False)).load()         # the shelf stays to be seen; on a TV a whole page
    m.hold, m.sheet = hold, motion.Timed(SHEET, motion.now())
    return m


def can(app) -> bool:
    return not app.kiosk.locked and not app.covered() and not app.fx.active(app.t) and app.mode in ("shelf", "home")


def _leave(app, game) -> list:
    """The last rows: the trash, or on the PC what takes its place there (the user's own programs, a Steam game)."""
    from . import trash_pages
    pcm = getattr(app, "pc_menus", None)
    if pcm is not None:
        from .pc import custom, uninstall
        if custom.is_user_game(game):
            return pcm.leave_items(app, game)
        return uninstall.steam_items(app, game) + trash_pages.row(app, game)
    return trash_pages.row(app, game)


def _is_here(app, game) -> bool:
    """`game` is still the chosen one on its shelf (a row may have taken it off: Favorite off on Favorites, a folder, a filter)."""
    return app.mode == "shelf" and app.game is not None and app.game.key == game.key


def _in_view(app, shelf) -> bool:
    return app.mode == "home" and bool(app.shelves) and app.shelves[min(app.home_i, len(app.shelves) - 1)].id == shelf.id


def _press(app, a: str, still) -> None:
    """A button, but only on what the menu was opened for."""
    if still():
        app.on_action(a)


def game_items(app, game) -> list:
    """The rows of a game's menu (menus.Item), for the phone's sheet and the PC's right click alike."""
    from .menus import Item, folder_items, hide_item, info_item, program
    shelf = app.shelf

    def favorite(v):
        app.set_favorite(game, v)
        if not _is_here(app, game):
            app.menu = None                              # it has left this shelf: so has its menu
    items = [Item("Open" if program(app, game) else "Play", action=lambda: _press(app, "a", lambda: _is_here(app, game)), close=True),
             Item("Favorite", "toggle", get=lambda: app.state.is_favorite(game.key), set=favorite)]
    if sortable(app):
        items.append(Item("Sort", "submenu", action=lambda: sort_menu(app, shelf), get=lambda: sorting.NAMES.get(app.sort_of(shelf.id), "")))
    demo = getattr(game, "demo", False)                  # PC: a made-up game (pc/demo_games.py): only its looks
    if demo:
        items.pop(1)                                     # (no favourite)
    else:
        items.append(info_item(app, game))           # the Info card at once (fewest clicks, 2026-11-28)
    if app.kiosk.allows("cart_studio"):
        items.append(Item("Cart Editor", action=lambda: _press(app, "y", lambda: _is_here(app, game)), close=True))
    if demo:
        return items
    hide = hide_item(app, game)
    hide.label = "Hide"
    items += folder_items(app, game) + [hide] + _leave(app, game)
    return items


def game_menu(app, game):
    return _menu(app, game.title, game_items(app, game), Hold(game.system.name if game.system else "", game, True))


def system_menu(app, shelf):
    from .menus import Item, submenu, this_folder, this_game
    n = len(shelf.games)
    if getattr(shelf, "program", None) is not None:         # PC: one of the user's own programs, no shelf
        game = shelf.program
        return _menu(app, shelf.title, [Item("Open", action=lambda: _press(app, "a", lambda: _in_view(app, shelf)), close=True),
                                        submenu("This program", lambda: this_game(app, game)),
                                        Item("Sort systems", "submenu", action=lambda: systems_sort_menu(app),
                                             get=lambda: sorting.SYSTEM_NAMES.get(getattr(app.cfg, "systems_sort", "default"), ""))],
                     Hold("Program", game, True))
    items = [Item("Open", action=lambda: _press(app, "a", lambda: _in_view(app, shelf)), close=True),
             Item("Sort systems", "submenu", action=lambda: systems_sort_menu(app),
                  get=lambda: sorting.SYSTEM_NAMES.get(getattr(app.cfg, "systems_sort", "default"), ""))]
    if app.kiosk.allows("cart_studio") and console_editor.offered(getattr(shelf.system, "id", "")):
        items.append(Item("Colours", action=lambda: _press(app, "y", lambda: _in_view(app, shelf)), close=True))
    added = add_system.added_empty(app)
    if shelf.id.startswith("folder-"):
        items.append(submenu("This folder", lambda: this_folder(app, shelf)))
    elif added is not None:
        items.append(submenu(add_system.THIS, lambda: add_system.this_system(app, added)))
    if add_system.offered(app):
        items.append(submenu(add_system.TITLE, lambda: add_system.page(app)))
    from .menus import file_names_row
    items += file_names_row(app, shelf)              # "File names on <system>": inline (owner's pick A, 2026-11-28)
    if shelf.system is not None and shelf.system.id != add_system.ADD_ID and add_system.added_empty(app) is None:
        items.append(Item("Hide", action=lambda: add_system.set_hidden(app, shelf.system, True), close=True, help=add_system.HIDE_HELP))
    return _menu(app, shelf.title, items, Hold(f"{n} game{'s' if n != 1 else ''}{_size(app, shelf)}", None, True))


def _size(app, shelf) -> str:
    """ " · 4.1 GB" after a console's game count, from Storage's last finished count (System Information); "" before one,
    and for shelves that aren't a console's own (manager's pick A, 2026-12-05: here, not on the Systems page drawn every
    frame)."""
    system = getattr(shelf, "system", None)
    if system is None or shelf.id != system.id:
        return ""
    from . import storage_view
    scan = storage_view.for_app(app)
    return scan.system_words(system) if scan is not None else ""


def sortable(app) -> bool:
    shelf = app.shelf if app.mode == "shelf" else None
    return shelf is not None and shelf.id not in sorting.FIXED and len(shelf.games) > 1


def _list(app, title, sub, names, now, pick):
    from .menus import Item
    items = [Item(words, action=lambda n=name: pick(n), close=True) for name, words in names]
    m = _menu(app, title, items, Hold(sub, now=dict(names).get(now, "")))
    m.sel = next((i for i, (n, _) in enumerate(names) if n == now), 0)
    return m


def sort_menu(app, shelf=None):
    shelf = shelf or app.shelf

    def pick(name):
        if app.mode == "shelf" and app.shelf is not None and app.shelf.id == shelf.id:
            app.set_sort(name)
    mixed = sorting.mixed(getattr(shelf, "all_games", shelf.games))
    names = [(n, sorting.NAMES[n]) for n in sorting.SORTS if mixed or n not in sorting.MIXED_ONLY]
    return _list(app, "Sort", f"{shelf.title} shelf", names, app.sort_of(shelf.id), pick)


def systems_sort_menu(app):
    names = [(n, sorting.SYSTEM_NAMES[n]) for n in sorting.SYSTEM_SORTS]
    return _list(app, "Sort systems", "The Systems page", names, getattr(app.cfg, "systems_sort", "default"), app.set_systems_sort)


def open_for(app, i: int) -> bool:
    """The menu of the thing at place `i` on the shelf / Systems page, which becomes the chosen one; False = it has none."""
    if not can(app):
        return False
    if app.mode == "home":
        if not 0 <= i < len(app.shelves) or add_system.is_bay(app.shelves[i]):
            return False
        app.home_i = i
        app.menu = system_menu(app, app.shelves[i])
    else:
        if app.shelf is None or not 0 <= i < len(app.shelf.games):
            return False
        app.set_index(i)
        app.menu = game_menu(app, app.shelf.games[i])
    app.renderer._backdrop = None
    app.sounds.play("open")
    return True


OVER = ("menu", "page", "switcher", "resume_prompt", "studio", "search", "entry", "wizard", "desk_editor", "kiosk_screen", "combo_entry", "code_entry", "lock_shown",
        "loading", "scanning", "filter_pick", "_spin", "poster_pick")


def by_remote(app) -> bool:
    """A TV remote has few keys: OK held opens the menu of the chosen game or console, with Search and the Menu as its last rows (owner)."""
    from .menus import Item
    if not open_for(app, app.home_i if app.mode == "home" else app.index):
        return False
    m = app.menu
    m.items += [Item("Search", action=lambda: app.on_action("l"), close=True), Item("Menu", action=lambda: app.open_menu(), close=True)]
    m.load()
    return True


def open_sort(app) -> None:
    if can(app) and sortable(app):
        app.menu = sort_menu(app)
        app.renderer._backdrop = None
        app.sounds.play("open")
