"""Add a system (owner, 2026-11-23): empty systems stay hidden; the "+" bay at the far right of the Systems page (and Y on Games & Library >
Shelves > Systems without games) lists them, a switch each. One switched on shows on the Systems page with no games, and its shelf is the plus
page (empty_shelf.py). cfg.shown_systems: their ids; unknown ones are ignored and kept (another build may know them).

The bay: the PC's own (pc/custom_menus.py: programs, folders, systems) and, new, on the handheld and Android (folders, systems:
add_menu). Always last, whatever the sort; not in the shelf dots on those two; hidden in a locked kiosk and with cfg.add_button off.
"""
from __future__ import annotations

import pygame

from .scale import px as P

ADD_ID = "add"                          # the bay's shelf id
ROWS = 6                                # systems per page (+ More: nothing scrolls)
TITLE = "Add a system"
HELP = "A console with no games yet: shows it on the Systems page, ready for games."
THIS = "This system"
COLOR = (90, 92, 104)
_bay: dict = {}


def shown(cfg) -> set:
    """The systems the user added (a config.json somebody edited may hold anything); none while Systems without games is Hidden (the list is
    kept: The ones I added brings them back)."""
    got = getattr(cfg, "shown_systems", None)
    if getattr(cfg, "empty_systems", "") == "hidden" or not isinstance(got, (list, tuple)):
        return set()
    return {s for s in got if isinstance(s, str)}


# -- Shelves > Systems without games (owner's pick A, 2026-11-30, inner-menus review item 16): one row for what were three (Add a system,
#    Show empty systems, Demo games; with Show empty systems on, Add a system went away without a word) -------------------------------------
MODE_TITLE = "Systems without games"
MODES = (("hidden", "Hidden"), ("added", "The ones I added"), ("all", "All"), ("demo", "All, with demo games"))
MODE_HELP = ("Hidden: only systems with games. The ones I added: Y adds one. All: every system, with 0 games.", " Demo games: 3 made-up games on each.")


def _demos(app) -> bool:
    """Demo games are the PC's only (pc/demo_games.allowed); the handheld never imports the PC package."""
    return getattr(app, "build", "") == "pc"


def modes(app) -> list:
    return list(MODES) if _demos(app) else list(MODES[:3])


def mode(app) -> str:
    """What the row says, from cfg.empty_systems, else from the older settings (Show empty systems, Demo games, the added list)."""
    cfg = app.cfg
    if _demos(app) and cfg.demo_games is True:
        return "demo"
    got = getattr(cfg, "empty_systems", "")
    if got in ("hidden", "added", "all"):
        return got
    if cfg.show_empty_systems:
        return "all"
    return "added" if shown(cfg) else "hidden"


def set_mode(app, value: str) -> None:
    """The row's choice, written to every setting it stands for (the older ones go on meaning the same)."""
    from .config import save_setting
    if value not in dict(modes(app)):
        return
    save_setting(app.cfg, "empty_systems", value)
    save_setting(app.cfg, "show_empty_systems", value in ("all", "demo"))
    if _demos(app) and (value == "demo" or app.cfg.demo_games is True):
        from .pc import demo_games
        demo_games.set_on(app, value == "demo")               # (builds the shelves)
    else:
        app.build_shelves()


def mode_row(app):
    """Shelves' row: Left / Right choose; Y adds one (the Add a system page)."""
    from .menus import Item

    def add_one():
        if mode(app) in ("all", "demo"):
            app.notify("Every system shows already", 3)
        elif not candidates(app):
            app.notify("Every system has games", 3)
        else:
            app.open_submenu(page(app))
    return Item(MODE_TITLE, "choice", options=modes(app), get=lambda: mode(app), set=lambda v: set_mode(app, v), alt=add_one, alt_words="Add one",
                help=MODE_HELP[0] + (MODE_HELP[1] if _demos(app) else ""))


HIDE_HELP = "Takes it off the Systems page. Its games stay in All Games, Favorites, folders and search. Back: Games & Library > Shelves."


def hidden(cfg) -> set:
    """Systems the user hid (owner, 2026-11-25): off the Systems page, with their games (a config.json somebody edited may hold anything)."""
    got = getattr(cfg, "hidden_systems", None)
    return {s for s in got if isinstance(s, str)} if isinstance(got, (list, tuple)) else set()


def set_hidden(app, system, on: bool) -> None:
    from .config import save_setting
    ids = [s for s in hidden(app.cfg) if s != system.id] + ([system.id] if on else [])
    save_setting(app.cfg, "hidden_systems", sorted(ids))
    app.build_shelves()
    if on:
        app.notify(f"{system.name} is hidden. Games & Library > Shelves brings it back.", 5)


def this_hideable(app, system):
    """START on the Systems page with a system in view: its name, its games, and Hide this system."""
    from .menus import Item, Menu, info
    n = len(app.library.get(system.id, []))
    from . import art_download
    art = art_download.menus()
    menu = Menu(THIS, [info("System", lambda: system.name), info("Games", lambda: str(n))]
                + ([art.system_row(app, system)] if art is not None and n and any(map(art.can_download, app.library.get(system.id, [])))
                   else [])   # (owner 2026-12-21)
                + [Item("Hide this system", action=lambda: set_hidden(app, system, True), close=True, help=HIDE_HELP)])
    menu.pictures = [system.id] * 3
    return menu


def candidates(app) -> list:
    """Systems the list offers, by name: a ROM folder of their own and no games at all; added ones stay in it."""
    mine = shown(app.cfg)
    return sorted((s for s in app.systems if s.extensions and s.id not in (ADD_ID, "ports")
                   and (s.id in mine or not app.library.get(s.id))), key=lambda s: s.name.casefold())


def is_bay(shelf) -> bool:
    return getattr(shelf, "id", "") == ADD_ID


def wanted(app, others: bool) -> bool:
    """The bay shows. `others`: the Systems page has something else (an empty library keeps its own "No games found" screen)."""
    if not getattr(app.cfg, "add_button", True) or app.kiosk.locked:
        return False
    return app.build == "pc" or others


def offered(app) -> bool:
    """There is something to add (Show empty systems shows them all anyway)."""
    return not app.cfg.show_empty_systems and bool(candidates(app))


def system():
    from .systems import System
    return System(ADD_ID, "Add", "+", "port", COLOR, (), recursive=False)


def subtitle(app, shelf):
    """The line under the bay's name, else None."""
    if getattr(shelf, "program", None) is not None:
        return "Program"
    if not is_bay(shelf):
        games = getattr(shelf, "games", None)            # (PC: a system's made-up ones, pc/demo_games.py)
        return f"{len(games)} demo game{'s' if len(games) != 1 else ''}" if games and getattr(shelf, "system", None) is not None and getattr(games[0], "demo", False) else None
    return "programs, folders, systems" if app.build == "pc" else "folders, systems"


def dot_count(app) -> int:
    """How many shelf dots: the handheld's and Android's bay isn't one (it is the last shelf)."""
    n = len(app.shelves)
    return n - 1 if n and app.build != "pc" and is_bay(app.shelves[-1]) else n


def drawing(size=(300, 366)) -> pygame.Surface:
    """The bay (owner's pick A, 2026-11-22): an empty dashed bay with a +."""
    w, h = size
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    col, t = (226, 222, 212, 255), max(4, w // 50)
    r = pygame.Rect(t, t, w - 2 * t, h - 2 * t)
    corners = [r.topleft, r.topright, r.bottomright, r.bottomleft, r.topleft]
    dash = max(8, w // 16)
    for (ax, ay), (bx, by) in zip(corners, corners[1:]):
        n = max(2, int(((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 // dash))
        for k in range(0, n, 2):   # every other piece: a dashed line
            p0 = (ax + (bx - ax) * k / n, ay + (by - ay) * k / n)
            p1 = (ax + (bx - ax) * min(n, k + 1) / n, ay + (by - ay) * min(n, k + 1) / n)
            pygame.draw.line(s, col, p0, p1, t)
    arm, bar = h // 6, max(6, h // 18)
    pygame.draw.rect(s, col, (w // 2 - arm, h // 2 - bar // 2, 2 * arm, bar), border_radius=bar // 2)
    pygame.draw.rect(s, col, (w // 2 - bar // 2, h // 2 - arm, bar, 2 * arm), border_radius=bar // 2)
    return s


def picture(shelf_id: str, height: int):
    """The bay's picture in code, no file read (the PC keeps its own, made once in its data folder)."""
    if shelf_id != ADD_ID:
        return None
    got = _bay.get(height)
    if got is None:
        s = drawing()
        got = _bay[height] = pygame.transform.smoothscale(s, (max(1, round(s.get_width() * height / s.get_height())), height))
    return got


# -- changing ----------------------------------------------------------------------------------------------------------------

def set_shown(app, sid: str, on: bool) -> None:
    from .config import save_setting
    got = app.cfg.shown_systems
    ids = [s for s in got if isinstance(s, str) and s != sid] if isinstance(got, (list, tuple)) else []
    if on and getattr(app.cfg, "empty_systems", "") == "hidden":
        save_setting(app.cfg, "empty_systems", "added")      # one added while they were Hidden: The ones I added
    save_setting(app.cfg, "shown_systems", ids + [sid] if on else ids)
    app.build_shelves()


def added_empty(app):
    """The system in view, when the user added it and it has no games; else None."""
    shelf = app.shelf
    s = getattr(shelf, "system", None)
    if s is None or is_bay(shelf) or shelf.games or s.id not in shown(app.cfg) or app.library.get(s.id):
        return None
    return s


# -- pages -------------------------------------------------------------------------------------------------------------------

def add_menu(app):
    """A on the handheld's / Android's bay."""
    from .menus import Menu, new_folder_page, submenu
    rows = [submenu("New custom folder", lambda: new_folder_page(app),
                    "A folder on the Systems page for any games: name it and pick its colour.")]
    if offered(app):
        rows.append(submenu(TITLE, lambda: page(app), HELP))
    return Menu("Add", rows)


def wifi_row(app):
    """Android: Add games over Wi-Fi, first on this page, where people go to add things (manager, 2026-11-28: 2 taps instead of 4)."""
    if getattr(app, "build", "") != "android" or app.kiosk.locked:
        return None
    from .android import wifi_look
    from .menus import Item
    return Item(wifi_look.TITLE, action=lambda: wifi_look.open_page(app), close=True, help=wifi_look.HELP)


def page(app, start: int = 0):
    from .menus import Item, Menu, submenu
    every = candidates(app)
    wifi = wifi_row(app) if start == 0 else None
    per = ROWS - (1 if wifi else 0)                  # still nothing scrolls
    systems = every[start:start + per]
    menu = Menu(TITLE, ([wifi] if wifi else []) + [Item(s.name, "toggle", get=lambda s=s: s.id in shown(app.cfg),
                                                         set=lambda v, s=s: set_shown(app, s.id, v),
                                                         help=f"Shows {s.name} on the Systems page with no games yet. Its folder: {s.id}.")
                                                    for s in systems])
    menu.pictures = ([None] if wifi else []) + [s.id for s in systems]
    if len(every) > start + per:
        menu.items.append(submenu("More systems", lambda: page(app, start + per), "The rest."))
    return menu


def this_system(app, system):
    from .menus import Item, Menu, info

    def take_off():
        set_shown(app, system.id, False)
        app.notify(f"{system.name} is hidden again")
    menu = Menu(THIS, [info("System", lambda: system.name), info("Games", lambda: "none yet"),
                       Item("Take off the Systems page", action=take_off, close=True,
                            help="Hides it again. Nothing is deleted; it comes back by itself when it has games.")])
    menu.sel = 2
    menu.pictures = [system.id] * 3
    return menu


def extra_left(r, width: int, menu):
    """The left edge of draw_extra's picture card on a canvas `width` wide, or None when the page shows none."""
    ids = getattr(menu, "pictures", None)
    if not ids or not 0 <= menu.sel < len(ids) or ids[menu.sel] is None:
        return None
    return width - P(34) - (r.consoles.get(ids[menu.sel], P(60)).get_width() + P(24))


def draw_extra(r, c, menu) -> None:
    """The chosen system's console on a cream card (owner's pick B, 2026-11-23: black ones hardly showed), top right on the two pages
    (menu_look; the phone's touch rows have none)."""
    ids = getattr(menu, "pictures", None)
    if not ids or not 0 <= menu.sel < len(ids) or ids[menu.sel] is None:
        return
    from . import menu_look as ml
    pic = r.consoles.get(ids[menu.sel], P(60))
    box = pygame.Rect(0, 0, pic.get_width() + P(24), P(72))
    box.topright = (c.get_width() - P(34), P(6))
    pygame.draw.rect(c, ml.CREAM, box, border_radius=P(14))
    c.blit(pic, pic.get_rect(center=box.center))
