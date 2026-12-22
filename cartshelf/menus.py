"""The START menu, laid out like Knulli's: sections with values you change in place.

Item kinds
  action   A runs it                       submenu  A opens another Menu
  choice   left/right or A cycles options  toggle   on/off
  slider   left/right by `step`            text     A opens the on-screen keyboard
  info     read-only line

Each item reads its value once when its page opens (`Menu.load`), because some
values come from shell commands, and keeps it up to date as you change it.
"""
from __future__ import annotations

import logging
import sys
from .record import field, record   # (not dataclasses: no exec() at import, 4b)

from . import __version__, add_system, video   # (share_saves: where a page needs it; typing gone: Callable is only in annotations. Lean imports, 2026-12-05)
from .config import on_device, save_setting, shown_folder
from .device import boot_enabled, boot_script_installed, set_boot_enabled
from .systems import BY_ID, SYSTEMS

DEFAULT = ("", "Default")
ON_OFF = [DEFAULT, ("1", "On"), ("0", "Off")]
RATIOS = [DEFAULT, ("auto", "Auto"), ("4/3", "4:3"), ("16/9", "16:9"), ("3/2", "3:2"),
          ("core", "Core provided"), ("squarepixel", "Square pixels"), ("full", "Full screen")]
SHADERS = [DEFAULT, ("none", "None"), ("sharp-bilinear-simple", "Sharp bilinear"),
           ("scanlines", "Scanlines"), ("retro", "Retro"), ("enhanced", "Enhanced"),
           ("curvature", "Curvature"), ("zfast", "zfast CRT")]


@record
class Item:
    label: str
    kind: str = "action"
    action: Callable | None = None
    get: Callable | None = None
    set: Callable | None = None
    options: list = field(default_factory=list)
    lo: int = 0
    hi: int = 100
    step: int = 5
    secret: bool = False
    close: bool = False
    unit: str = "%"
    swatch: Callable | None = None   # sliders: the colour being made, shown as a chip
    to_grid: bool = False            # sliders: steps land on multiples of `step` (lo and hi still count): Brightness 1 -> 5 -> 10 ...
    help: str = ""
    value: object = None
    off: Callable | None = None      # it means nothing yet: dimmed, passed over
    alt: Callable | None = None      # Y on it
    alt_words: str = ""              # what Y does (the hint)
    card: Callable | None = None     # a form's row of two heights: () -> (picture or None, its name, a line under it)
    says: Callable | None = None     # a form's last button: what stands on it
    right: str = ""                  # a word at the row's right end where a chevron or value would be ("Remove"): what A on it does

    def load(self):
        if self.get:
            self.value = self.get()

    def change(self, value):
        self.value = value
        if self.set:
            self.set(value)

    def cycle(self, d: int):
        if self.kind == "choice" and self.options:
            keys = [k for k, _ in self.options]
            i = keys.index(self.value) if self.value in keys else 0
            self.change(keys[(i + d) % len(keys)])
        elif self.kind == "toggle":
            self.change(not self.value)
        elif self.kind == "slider":
            v = int(self.value or 0)
            if self.to_grid:   # the next multiple of step that way, so a lo off the grid (1) is one step of its own
                v = (v // self.step + 1) * self.step if d > 0 else -(-v // self.step) * self.step - self.step
            else:
                v += d * self.step
            self.change(max(self.lo, min(self.hi, v)))

    def shown(self) -> str:
        if self.kind == "choice":
            named = dict(self.options).get(self.value)
            if named is None and isinstance(self.value, str) and self.value.startswith("#"):
                return "Custom"  # a colour mixed with the sliders
            return named if named is not None else str(self.value or "Default")
        if self.kind == "toggle":
            return "On" if self.value else "Off"
        if self.kind == "text":
            if not self.value:
                return "not set"
            return "set" if self.secret else str(self.value)
        if self.kind == "info":
            return str(self.value if self.value is not None else "")
        return ""


@record
class Menu:
    title: str
    items: list
    sel: int = 0
    top: int = 0
    parent: "Menu | None" = None
    preview: bool = False   # draw small and undimmed, to see changes behind it
    small_carts: bool = False   # Look pages: the carts shrink so the wall / desk behind them shows (owner 2026-12-16)
    roll: object = None     # a value rolling to its new word (motion.py)
    step: object = None     # the page stepping in (motion.py)
    glide: object = None    # the highlight on its way to the chosen row or tile (motion.py)
    tiles: bool = False     # a grid of tiles moved with the D-pad (the main menu, menu_look.py)
    paragraph: tuple = ()   # sentences under the title, each on lines of its own: no rows, nothing chooses them (owner, 2026-11-25)
    form: bool = False      # a card, rows and a big last button (menu_look.draw_form)
    question: float = 0.0   # when this question was put (ask_first): two buttons, Cancel chosen (menu_look.draw_question)

    def load(self):
        kiosk = KIOSK[0]
        if kiosk is not None and kiosk.locked:      # kiosk mode (kiosk.py): only the allowed rows of a locked kiosk
            self.items = kiosk.filter_items(self.title, self.items)
            self.sel = min(self.sel, max(0, len(self.items) - 1))
        for item in self.items:
            item.load()
        return self


_told: set = set()


def choosable(item) -> bool:
    """The cursor, the mouse and a finger may be on it. A line that only says something (Games, Battery ...) is passed over, unless it has more to say
    in its help (owner, 2026-11-25: informational text isn't selectable); so is what means nothing yet."""
    if item.off is not None and item.off():
        return False
    return item.kind != "info" or bool(item.help)


def beside(items, i: int, way: int) -> int:
    """From row `i` up (-1) or down (1), round the ends, to the next one that can be chosen; only lines: to the next one (it scrolls)."""
    n = len(items)
    return next((j for j in ((i + way * k) % n for k in range(1, n + 1)) if choosable(items[j])), (i + way) % n)


def nearest(items, i: int, way: int = 1) -> int:
    """`i`, or the row nearest to it that can be chosen (`way` first when two are as near); none = `i`."""
    n = len(items)
    return next((j for k in range(n) for j in (i + way * k, i - way * k) if 0 <= j < n and choosable(items[j])), i)


def steady(menu) -> None:
    """The chosen row and the scroll of a page and of those it was opened from are ones they have: before drawing and before a press (friends'
    crash, 2026-11-24). A wrong number never ends CartShelf; it is logged once a page."""
    while menu is not None:
        n = len(menu.items)
        sel, top = max(0, min(menu.sel, n - 1)), max(0, min(getattr(menu, "top", 0), n - 1))
        if menu.sel != sel:
            title = getattr(menu, "title", "")
            if title not in _told:
                _told.add(title)
                logging.getLogger(__name__).warning("menu %r: row %s of %d chosen, put right", title, menu.sel, n)
            menu.sel = sel
        if n and not choosable(menu.items[sel]):
            menu.sel = nearest(menu.items, sel)
        if getattr(menu, "top", 0) != top:
            menu.top = top
        menu = getattr(menu, "parent", None)


KIOSK: list = [None]       # the running App's kiosk (App.__init__ sets it); Menu.load filters with it


# -- helpers ------------------------------------------------------------------

def conf_choice(app, label, key, options, help_text="", unset=""):
    """A batocera.conf value. `unset` is what an absent key means (e.g. "0")."""
    conf = app.device.conf
    return Item(label, "choice", options=options, help=help_text,
                get=lambda: conf.get(key) or unset, set=lambda v: conf.set(key, v))


def conf_text(app, label, key, secret=False, help_text=""):
    conf = app.device.conf
    return Item(label, "text", secret=secret, help=help_text,
                get=lambda: conf.get(key), set=lambda v: conf.set(key, v.strip()))


def submenu(label, build, help_text=""):
    return Item(label, "submenu", action=build, help=help_text)


def info(label, get):
    return Item(label, "info", get=get)


# -- pages --------------------------------------------------------------------

def pc_build(app) -> bool:
    """The PC build (profile build "pc"): handheld-only pages (Knulli game settings, Wi-Fi,
    brightness / volume, RetroAchievements) are hidden there (owner, 2026-11-21)."""
    from .profiles import PROFILES
    return getattr(PROFILES.get(getattr(app.cfg, "profile", "")), "build", "lite") == "pc"


def knulli_build(app) -> bool:
    """The handheld on Knulli (profile build "lite": the RG SP, and the PC dev run of it). Knulli-only items (Game
    Settings in batocera.conf, Wi-Fi, brightness / volume, Moonlight, the framerate setting) show only here: the PC
    hides them (pc_build) and so does Android, which has neither those nor the PC-only items (Android session,
    2026-11-23)."""
    from .profiles import PROFILES
    return getattr(PROFILES.get(getattr(app.cfg, "profile", "")), "build", "lite") == "lite"


def kiosk_possible(app) -> bool:
    """Android: Kiosk mode unlocks with a controller's buttons, or by touch (two corners): its row needs one of them
    (owner, 2026-11-23); a TV remote alone has neither."""
    from .android import pads
    return pads.connected(app) or (app.pointer is not None and app.pointer._touch(app))


def android_build(app) -> bool:
    """The full app on Android (profile build "android")."""
    from .profiles import PROFILES
    return getattr(PROFILES.get(getattr(app.cfg, "profile", "")), "build", "lite") == "android"


def main_menu(app) -> Menu:
    """START: tiles, nothing scrolls (owner chose layout "A", 2026-11-21: dislikes scrolling; long lists feel overwhelming).
    The handheld: 12 tiles in the grid's 4 x 3 (owner, 2026-12-18: Storage was buried in System > System Information; Controls
    and Wi-Fi, Updates and Power have tiles of their own). The PC and Android keep layout A's 8. Pages under it: at most 7 rows."""
    pc = pc_build(app)
    items = []
    game = app.game
    folder, program = folder_in_view(app), program_in_view(app)
    if program is not None:
        items.append(submenu("This program", lambda: this_game(app, program), f"{program.title}: favourite, name, picture and where it shows."))
    elif folder is not None:     # a custom folder on the Systems page: the folder, not a game in it (folders.py)
        items.append(submenu("This folder", lambda: this_folder(app, folder),
                             f"{folder.title}: rename it, its colour, or delete it (its games stay)."))
    elif game is None and (added := add_system.added_empty(app)) is not None:
        items.append(submenu(add_system.THIS, lambda: add_system.this_system(app, added),
                             f"{added.name}: take it off the Systems page."))
    elif game is None and (shown := system_in_view(app)) is not None:
        items.append(submenu(add_system.THIS, lambda: _system_panel(app, shown.id, True),
                             f"{shown.name}: its settings, controls and shortcuts, or hide it."))
    elif game and not getattr(game, "store", None):      # (the store shelf's ports aren't here yet: port_store_ui)
        items.append(submenu("This game", lambda: _game_panel(app, game),
                             f"{game.title}: favourite, cart colour, emulator and folders."))
    knulli = knulli_build(app)
    if knulli:                      # the handheld: 12 tiles, 4 x 3, nothing scrolls (owner, 2026-12-18)
        return Menu("Main Menu", items + handheld_tiles(app), tiles=True)
    items.append(submenu("Look", lambda: look(app), "Theme, sizes, pictures and video snaps."))
    items.append(submenu("Games & Library", lambda: library_page(app),
                         art.LIBRARY_HELP if (art := _art()) else "Rescan games, and what the shelves show."))
    items.append(submenu("Display & Sound", lambda: display_sound(app),
                         "Interface sounds, night light and the window." if pc else "Interface sounds and night light."))
    items.append(submenu("Controls", lambda: controls(app), "Button setup."))
    items.append(submenu("Accounts", lambda: accounts(app), art.ACCOUNTS_HELP[1] if (art := _art()) else "RetroAchievements sign-in."))
    items.append(submenu("System", lambda: system_menu(app),
                         "Information, diagnostics, advanced options and quit."))
    return Menu("Main Menu", items, tiles=True)


def handheld_tiles(app) -> list:
    """START on the handheld after the game's own tile, most used first (owner, 2026-12-18: "in the order that would be used most
    often", This game top left): Game Settings, Display & Sound, Controls / Look, Games & Library, Wi-Fi, Storage / Accounts
    (set once), Updates, Power, System."""
    art = _art()
    return [
        submenu("Game Settings", lambda: game_settings(app), "Picture and gameplay options Knulli uses when a game starts."),
        submenu("Display & Sound", lambda: display_sound(app), "Brightness, volume, interface sounds and night light."),
        submenu("Controls", lambda: controls(app), _rows_help(lambda: controller_items(app), "Button setup",
                                                              (("Vibration", "vibration"),))),
        submenu("Look", lambda: look(app), "Theme, sizes, pictures and video snaps."),
        submenu("Games & Library", lambda: library_page(app), art.LIBRARY_HELP if art else "Rescan games, and what the shelves show."),
        submenu("Wi-Fi", lambda: wifi_page(app), _rows_help(lambda: wifi_items(app), "Wi-Fi on or off, networks",
                                                            (("File sharing", "file sharing"), ("Device name", "the device name")))),
        submenu("Storage", lambda: storage_page(app), "How full the card is, what fills it, and your biggest games to free up space."),
        submenu("Accounts", lambda: accounts(app), art.ACCOUNTS_HELP[0] if art else "RetroAchievements sign-in."),
        submenu("Updates", lambda: system_info(app, "Updates"), "Check for CartShelf and Knulli updates; versions, games, battery and IP address."),
        submenu("Power", lambda: power_page(app), "Sleep, reboot, power off, or exit to EmulationStation."),
        submenu("System", lambda: system_menu(app), "Advanced options, checks, and backup & restore."),
    ]


def _rows_help(rows, start: str, extras) -> str:
    """A tile's help that names only the rows this version has (SP 5 test, 2026-12-18: an older build has no File sharing or
    Vibration rows). `extras`: (row label, words). The device name lives on the Network row: named when device_name.py exists."""
    try:
        labels = {i.label for i in rows()}
    except Exception:                       # (never let a help line break START)
        labels = set()
    from importlib.util import find_spec
    have = [w for label, w in extras if label in labels or (label == "Device name" and find_spec(__package__ + ".device_name"))]
    if not have:
        return start + "."
    return f"{start}, {', '.join(have[:-1])} and {have[-1]}." if len(have) > 1 else f"{start} and {have[0]}."


def _report(app, name: str) -> str:
    """Where a report is: the handheld's data folder by its real name (cartshelf, or retroshelf on a card not moved yet; SP 5
    test 2026-12-18 saw the old name), %APPDATA% on the PC."""
    if pc_build(app):
        return f"{name} in %APPDATA%\\CartShelf"
    from pathlib import Path
    folder = getattr(getattr(app, "cfg", None), "data_dir", None)
    return f"system/{Path(folder).name if folder else 'cartshelf'}/{name}"


def this_game(app, game) -> Menu:
    if getattr(game, "demo", False):       # PC: a made-up game, only its looks
        from .pc import demo_games
        return demo_games.this_game(app, game)
    favorite = Item("Favorite", "toggle", help=f"Keep {game.title} on the Favorites shelf.",
                    get=lambda: app.state.is_favorite(game.key),
                    set=lambda v: app.set_favorite(game, v))
    pcm = getattr(app, "pc_menus", None)
    if pcm is not None:
        from .pc import custom
        if custom.is_user_game(game):      # PC: one of the user's own programs (not a ROM)
            return Menu("This program", [favorite] + pcm.game_items(app, game) + shelf_shape_items(app, game)
                        + folder_items(app, game)[:1]      # (seven rows: out of a folder = Show it on, or Add to folder's switch)
                        + [hide_item(app, game)] + pcm.leave_items(app, game))
    info_row = info_item(app, game)
    from . import ra_menus
    achievements = ra_menus.game_row(app, game)      # "Achievements   15 / 40" (RA session, owner's pick A): only for games that have them
    if achievements is None:                         # a port: its own / Steam's achievements (port_menus, owner 2026-12-01)
        from . import port_menus
        achievements = port_menus.game_row(app, game)
    # (no Cart colour row: Y on the shelf opens the Cart Editor, and Theme > Cart & console colours has the sliders; owner's pick A2, 2026-11-28)
    items = [favorite] + ([achievements] if achievements else []) + [info_row]
    if (art_rows := _art()) is not None and not getattr(game, "uri", "") and art_rows.can_download(game):
        items.append(art_rows.game_row(app, game))       # one game looked up again (owner 2026-12-21; a port only as its console game)
    from . import game_memory, handoff       # While playing for this game only (owner 2026-12-01), where the global row is: the handheld itself
    if knulli_build(app) and game_memory.handheld(app.cfg) and on_device():
        items.append(handoff.game_item(app, game))
    leave = []
    if pcm is not None:                 # PC: a Steam game's "Uninstall in Steam...", instead of its Emulator row
        from .pc import uninstall
        leave = uninstall.steam_items(app, game)
    launch = None
    if game.system.id == "ports":       # ports run their own engine: no Emulator row; their own launch options instead, when declared
        from . import launch_options, port_store_ui
        store_rows = port_store_ui.game_rows(app, game)      # Update / Game files from the private port store (2026-12-14)
        items += store_rows
        launch = launch_options.game_row(app, game)
        if launch is not None:
            items.append(launch)
        if store_rows and launch is None:
            launch = store_rows[0]          # (the shape row gives way for it too, below)
    elif not leave:
        items.append(submenu("Emulator", lambda: game_emulator(app, game),
                             f"Which emulator runs {game.title} (for this game only)."))
    from . import trash_pages        # ... and, last: Move to trash... / Move to Recycle Bin...
    rest = folder_items(app, game) + [hide_item(app, game)] + leave + trash_pages.row(app, game)
    shape = shelf_shape_items(app, game)
    rows = len(items) + len(shape) + len(rest)
    limit = THIS_GAME_ROWS if launch is not None else THIS_GAME_ROWS + 1
    if game.system.id == "ports" and rows > limit:  # a port's Download art gives way first (Ports > This system has it too)
        items = [it for it in items if it.label != "Download art"]
        rows = len(items) + len(shape) + len(rest)
    if rows > limit:
        shape = []                      # the shelf-wide shape row gives way (Y on the shelf still opens the Cart Editor's shapes)
    page = Menu("This game", items + shape + rest)
    if game.system.id == "ports":
        page.rebuild = lambda: this_game(app, game)      # a store job's end makes its rows again (port_store_ui.tick)
    return page


THIS_GAME_ROWS = 7     # rows on This game (layout A: 7 a page, test_menu_layout)


def info_item(app, game) -> "Item":
    """This game > Info: the game's info card at once (fewest clicks, 2026-11-28: there was an "About this game" page in between); its
    name, status, stars and file-name line change on the card itself (info_page.edit_items)."""
    return Item("Info", action=lambda: app.open_info(game),
                help="Year, file, size, play time; change its name, status and stars on the card.")


def cart_colour_row(app, game) -> "Item":
    """A Cart colour row: the Cart Editor, on its Shell colour tile; B there comes back (owner, 2026-11-25: the PC and the phone; the sliders are in
    Theme > Cart & console colours > This game's cart). The handheld: the sliders' page, as it was. Only the PC's made-up games' page has it since
    2026-11-28 (owner's pick A2: This game lost the row; Y on the shelf opens the Cart Editor)."""
    help_ = "Colour and finish of this game's cart."
    if knulli_build(app):
        return submenu("Cart colour", lambda: cart_colour_menu(app, game=game), help_)

    def edit():
        page = app.menu
        if app.game is None or app.game.key != game.key:
            app.open_submenu(cart_colour_menu(app, game=game))         # (not the cart in view: the editor is about that one)
            return
        app.menu = None
        app.open_studio(back=page)
        if app.studio is None:                                          # (something moves: nothing opened)
            app.menu = page
        else:
            app.studio.show("shell")
    return Item("Cart colour", action=edit, help="Opens the Cart Editor: the colour, finish, label and shape of this game's cart.")


def shelf_shape_items(app, game) -> list:
    """This game > "Steam cart shape" (owner, 2026-11-22): every cart on the shelf at once, through the Cart
    Editor's shape grid, which asks first. Only on a shelf whose games can change shape (Ports, Steam, Epic, Minecraft,
    the user's own), never on a mixed one (All Games, Favorites, folders ...)."""
    from . import shapes
    base = shapes.base_of(game.system)
    shelf = app.shelf if app.mode == "shelf" else None
    if shelf is None or shelf.id != base.id or not shapes.flexible(base.id) or not app.kiosk.allows("cart_studio"):
        return []

    def open_grid():
        app.open_studio()
        if app.studio is not None:
            app.studio.page, app.studio.shelf_only = "shape", True
    return [Item(f"{base.name} cart shape", action=open_grid, close=True,
                 help=f"One cart or disc shape for every game on the {base.name} shelf.")]


# -- hidden games + random (owner, 2026-11-22, item 4) -----------------------------------------------------------

HIDDEN_TITLE = "Hidden games and systems"
HIDDEN_ROWS = 6            # hidden games per page (+ More: the page stays at 7 rows)


def program(app, game) -> bool:
    """PC: one of the user's own programs."""
    if getattr(app, "pc_menus", None) is None:
        return False
    from .pc import custom
    return custom.is_user_game(game)


def hide_item(app, game) -> "Item":
    def hide():
        app.set_hidden(game, True)
    return Item("Hide this program" if program(app, game) else "Hide this game", action=hide, close=True,
                help=f"Takes {game.title} off every shelf. Games & Library > Shelves > Hidden games brings it back.")


HIDDEN_SAYS = "Off the Systems page and the shelves. A brings one back."


def hidden_page(app, start: int = 0) -> Menu:
    """Hidden systems first, then hidden games (owner, 2026-11-25). A on one brings it back at once and it leaves the list (owner's pick A,
    2026-11-30, inner-menus review item 26: they were switches, On = hidden, which read the wrong way round)."""
    by_key = {g.key: g for games in app.library.values() for g in games}
    systems = {s.id: s for s in app.systems}
    off = [systems[sid] for sid in sorted(add_system.hidden(app.cfg)) if sid in systems]
    keys = [("system", s) for s in off] + [("game", k) for k in app.state.hidden]
    menu = Menu(HIDDEN_TITLE, [])

    def again(at: int) -> None:
        """The page without the one brought back, the cursor where it was."""
        if app.menu is not menu:
            return
        page = hidden_page(app, start)
        page.parent, page.sel = menu.parent, min(at, max(0, len(page.items) - 1))
        app.menu = page.load()

    def bring_back(what, at):
        kind, key = what
        if kind == "system":
            add_system.set_hidden(app, key, False)
            app.notify(f"Back on the Systems page: {key.name}", 3)
        else:
            g = by_key.get(key)
            if g is not None:
                app.set_hidden(g, False)                 # (says so itself)
            else:
                app.state.set_hidden(key, False)
                app.state.save()
        again(at)

    def row(what, at):
        kind, key = what
        if kind == "system":
            n = len(app.library.get(key.id, []))
            return Item(key.name, action=lambda: bring_back(what, at), right="Bring back",
                        help=f"The whole system, {n} game{'s' if n != 1 else ''}: back on the Systems page.")
        g = by_key.get(key)
        title = g.title if g else key.partition(":")[2] or key
        return Item(title, action=lambda: bring_back(what, at), right="Bring back", help="Back on its shelves.")
    menu.items = [row(k, i) for i, k in enumerate(keys[start:start + HIDDEN_ROWS])]
    if len(keys) > start + HIDDEN_ROWS:
        menu.items.append(submenu("More", lambda: hidden_page(app, start + HIDDEN_ROWS), "The rest."))
    menu.paragraph = (HIDDEN_SAYS,) if menu.items else ("Nothing is hidden.",)
    return menu


# -- custom folders (folders.py, owner 2026-11-22; both builds) --------------------------------------------------

FOLDER_ROWS = 5            # folders per "Add to folder" page (the page stays at 7 rows)


def folder_in_view(app):
    """The custom folder shown on the Systems page, or None."""
    if app.mode != "home" or not app.shelves:
        return None
    shelf = app.shelves[min(app.home_i, len(app.shelves) - 1)]
    return shelf if shelf.id.startswith("folder-") else None


def system_in_view(app):
    """The system shown on the Systems page (not a folder, a program, the + bay or Favorites ...), or None."""
    if app.mode != "home" or not app.shelves:
        return None
    shelf = app.shelves[min(app.home_i, len(app.shelves) - 1)]
    system = getattr(shelf, "system", None)
    return system if system is not None and system.id != add_system.ADD_ID and getattr(shelf, "program", None) is None else None


def program_in_view(app):
    """PC: the user's own program in view on the Systems page (its game), or None."""
    if app.mode != "home" or not app.shelves:
        return None
    return getattr(app.shelves[min(app.home_i, len(app.shelves) - 1)], "program", None)


def _folders_changed(app, shelf_id=None) -> None:
    if shelf_id:
        app.renderer.consoles.forget(shelf_id)
    app.renderer._warmed.clear()
    app.build_shelves()


def folder_items(app, game) -> list:
    """This game's Folder row (owner's pick A, 2026-11-28: one inline row, no page): Left / Right puts the game in a folder, None takes it out.
    The folder it is in: the one whose shelf is in view, else the first that holds it. No folders yet: "New folder..." (a name needs the
    keyboard's page). The Systems page's + tile makes folders too."""
    if getattr(game, "demo", False):
        return []
    from . import folders
    data_dir = app.cfg.data_dir
    every = folders.load(data_dir)["folders"]
    if not every:
        return [submenu("New folder...", lambda: new_folder_page(app, game), f"Name a new folder; {game.title} goes in it.")]
    shelf = app.shelf if app.mode == "shelf" else None
    here = shelf.id[len(folders.PREFIX):] if shelf is not None and shelf.id.startswith(folders.PREFIX) else None
    names = {f["id"]: f["name"] for f in every}

    def current() -> str:
        if here is not None and folders.holds(data_dir, here, game.key):
            return here
        return next((f["id"] for f in folders.load(data_dir)["folders"] if game.key in f["games"]), "")

    def put(fid):
        was = current()
        if fid == was:
            return
        if was:
            folders.remove(data_dir, was, game.key)
        if fid:
            folders.add(data_dir, fid, game.key)
        app.notify(f"In {names.get(fid, 'Folder')}" if fid else f"Out of {names.get(was, 'the folder')}")
        _folders_changed(app)
        if was and was == here:
            app.menu = None          # it has left the folder in view: so has its menu (as "Remove from" did)
    return [Item("Folder", "choice", options=[("", "None")] + [(f["id"], f["name"]) for f in every], get=current, set=put,
                 help=f"Which of your folders {game.title} is in. None: in no folder. It stays on its own shelf too.")]


def add_to_folder(app, game, start: int = 0) -> Menu:
    """A switch per folder (on = in it), FOLDER_ROWS a page, then New folder."""
    from . import folders
    data_dir = app.cfg.data_dir
    every = folders.load(data_dir)["folders"]

    def switch(fid, name):
        def put(on):
            (folders.add if on else folders.remove)(data_dir, fid, game.key)
            app.notify(f"{'In' if on else 'Out of'} {name}")
            _folders_changed(app)
        return Item(name, "toggle", get=lambda: folders.holds(data_dir, fid, game.key), set=put,
                    help=f"On: {game.title} is in {name}. It stays on its own shelf too.")
    items = [switch(f["id"], f["name"]) for f in every[start:start + FOLDER_ROWS]]
    if len(every) > start + FOLDER_ROWS:
        items.append(submenu("More folders", lambda: add_to_folder(app, game, start + FOLDER_ROWS),
                             "Your other folders."))
    items.append(submenu("New folder...", lambda: new_folder_page(app, game),
                         f"Name a new folder; {game.title} goes in it."))
    return Menu("Add to folder", items)


def new_folder_page(app, game=None) -> Menu:
    """Name + colour, then Make it (and put `game` in it). Also the PC "+" > New custom folder page."""
    from . import folders
    state = {"name": "My folder", "colour": folders.COLOURS[len(folders.load(app.cfg.data_dir)["folders"])
                                                           % len(folders.COLOURS)][0]}
    options = [(",".join(map(str, c)), name) for c, name in folders.COLOURS]

    def colour():
        return tuple(int(v) for v in str(state["colour"]).split(",")) if isinstance(state["colour"], str) else state["colour"]

    def make():
        fid = folders.new(app.cfg.data_dir, state["name"], colour(), [game.key] if game else [])
        app.notify(f"New folder: {state['name']}" + (f" ({game.title} in it)" if game else ""), 3)
        _folders_changed(app, folders.shelf_id(fid))

    def picture(h):
        from . import folder_look
        return folder_look.draw(state["name"], colour(), h)
    page = Menu("New folder", [
        Item("Name", "text", get=lambda: state["name"], set=lambda v: state.__setitem__("name", v.strip() or "Folder"),
             help="What the folder is called on the Systems page."),
        Item("Colour", "choice", options=options, get=lambda: ",".join(map(str, state["colour"]))
             if not isinstance(state["colour"], str) else state["colour"],
             set=lambda v: state.__setitem__("colour", v), help="The folder's colour on the Systems page."),
        Item("Make it", action=make, close=True, says=lambda: f"Make {state['name']}",
             help="Make the folder" + (f" and put {game.title} in it." if game else ".")),
    ], form=True)
    page.picture = picture                    # (owner, 2026-11-25: the folder as it will look, the big button last)
    return page


def this_folder(app, shelf) -> Menu:
    """START with a custom folder in view on the Systems page: Rename, Colour, Delete (its games stay)."""
    from . import folders
    data_dir, sid = app.cfg.data_dir, shelf.id
    fid = sid[len(folders.PREFIX):]
    options = [(",".join(map(str, c)), name) for c, name in folders.COLOURS]
    current = next((f for f in folders.load(data_dir)["folders"] if f["id"] == fid), None)
    now = ",".join(map(str, current["colour"])) if current else options[0][0]
    if now not in dict(options):
        options.append((now, "Current"))

    def rename(v):
        folders.rename(data_dir, fid, v)
        _folders_changed(app, sid)

    def colour(v):
        folders.set_colour(data_dir, fid, tuple(int(c) for c in v.split(",")))
        _folders_changed(app, sid)

    def delete():
        folders.delete(data_dir, fid)
        app.notify(f"Deleted {shelf.title}: its games stay on their own shelves" + (", its programs on the Systems page" if any(program(app, g) for g in shelf.games) else ""), 3)
        _folders_changed(app, sid)

    def delete_it():
        app.menu = None
        delete()
    return Menu("This folder", [
        Item("Rename", "text", get=lambda: shelf.title, set=rename, help="Its name on the Systems page."),
        Item("Colour", "choice", options=options, get=lambda: now, set=colour, help="Its colour on the Systems page."),
        info("Games", lambda: str(len(shelf.games))),
        submenu("Delete folder", lambda: ask_first(app, f"Delete {shelf.title}?", [f"The folder {shelf.title} goes.", "Its games stay on their own shelves."],
                                                   "Delete the folder", delete_it), "Delete this folder. Its games stay where they are."),
    ])


# systems in groups of at most 7 (owner, 2026-11-21: no scrolling); only systems with games
SYSTEM_GROUPS = (
    ("Nintendo", ("nes", "snes", "n64", "gb", "gbc", "gba", "nds")),
    # missing-systems group 2 (2026-11-30): Sega has its own group (Saturn, then 32X), the PC Engines go beside PlayStation
    ("Sega", ("megadrive", "mastersystem", "gamegear", "segacd", "sega32x", "saturn", "dreamcast")),
    ("PlayStation & more", ("psx", "psp", "pcengine", "pcenginecd", "ports")),
    # missing-systems group 2 (2026-11-30): one group, so the PC's colour page keeps its seven rows
    ("Arcade & more", ("fbneo", "mame", "neogeo", "ngpc", "atari2600", "atari7800")),
    # group 4 (owner, 2026-11-30): computers and small handhelds (DOS, Lynx, WonderSwan, Virtual Boy as each lands)
    ("Computers & handhelds", ("c64", "pico8", "dos", "scummvm", "lynx", "wswanc", "virtualboy")),
)
GROUP_MAX = 7


def system_pages(app, title: str, build) -> Menu:
    """One row per system (`build(sid)` -> its page); past GROUP_MAX systems, a page per group."""
    ids = [s.id for s in SYSTEMS if s.id in app.library] or [s.id for s in SYSTEMS]
    if len(ids) <= GROUP_MAX:
        return Menu(title, [submenu(BY_ID[sid].name, (lambda sid=sid: build(sid))) for sid in ids])
    grouped = {sid for _, members in SYSTEM_GROUPS for sid in members}
    groups = [(name, [sid for sid in members if sid in ids]) for name, members in SYSTEM_GROUPS]
    rest = [sid for sid in ids if sid not in grouped]          # a system added later, not grouped yet
    if rest:
        groups.append(("Other systems", rest))
    items = []
    for name, members in groups:
        if members:
            items.append(submenu(name, (lambda name=name, members=members: Menu(name, [
                submenu(BY_ID[sid].name, (lambda sid=sid: build(sid))) for sid in members])),
                ", ".join(BY_ID[sid].short for sid in members)))
    return Menu(title, items)


def _resume_switch(app) -> Item:
    """Game Settings: auto save + the Resume / Start over question (resume.py; Knulli's global.autosave)."""
    from . import resume
    conf = app.device.conf
    return Item("Resume prompt", "toggle", get=lambda: resume.autosave_on(conf),
                set=lambda on: resume.set_autosave(conf, bool(on)),
                help="Saves when you quit a game; next time asks Resume or Start over.")


def _cpu_speed(app) -> Item:
    """Game Settings > CPU speed (owner's pick, 2026-12-16): Knulli's system.cpu.governor, applied at once (cpu_speed.py)."""
    from . import cpu_speed
    # Knulli's own value (schedutil on the SP's knulli.conf) or any other shows as Balanced (SP 4 rc3, 2026-12-16)
    return Item("CPU speed", "choice", options=list(cpu_speed.CHOICES), help=cpu_speed.HELP,
                get=lambda: cpu_speed.get(app.device.conf),
                set=lambda v: cpu_speed.set_choice(app.device, v))


def game_settings(app) -> Menu:
    return Menu("Game Settings", [
        conf_choice(app, "Aspect ratio", "global.ratio", RATIOS, "Shape of the game picture."),
        conf_choice(app, "Integer scaling", "global.integerscale", ON_OFF,
                    "Whole-pixel scaling: sharpest, may leave borders."),
        conf_choice(app, "Smooth picture", "global.smooth", ON_OFF, "Bilinear filtering."),
        conf_choice(app, "Shader", "global.shaderset", SHADERS, "Screen effects such as scanlines."),
        conf_choice(app, "Rewind", "global.rewind", ON_OFF, "Uses more power when on."),
        _resume_switch(app),
        _cpu_speed(app),
        submenu("Per-system settings", lambda: pick_system(app),
                "Override any of these, or pick the emulator, for one system."),
        *([_retroarch_row(app)] if knulli_build(app) else []),     # 9th row, scrolls (owner 2026-12-19, mock-up A)
    ])


def _game_panel(app, game) -> Menu:
    """START > This game: a regular page with Settings / Controls / Shortcuts rows on the handheld (game_pages.py; owner 2026-12-19:
    no in-game look on the shelf); the plain page on a PC build and for the PC's made-up and own games."""
    from . import game_pages
    return game_pages.this_game(app, game)


def _system_panel(app, sid: str, home: bool = False) -> Menu:
    from . import add_system, game_pages
    from .systems import BY_ID
    if game_pages.offered(app):
        return game_pages.this_system(app, BY_ID[sid]) if home else game_pages.system_page(app, sid)
    return add_system.this_hideable(app, BY_ID[sid]) if home else system_settings(app, sid)


def pick_system(app) -> Menu:
    return system_pages(app, "Per-system settings", lambda sid: _system_panel(app, sid))


def system_settings(app, sid: str) -> Menu:
    conf = app.device.conf
    items = []
    cores = app.device.cores().get(sid, [])
    if cores:
        options = [DEFAULT] + [(f"{e}/{c}", f"{c} ({e})" if c else e) for e, c in cores]

        def get_core():
            emu, core = conf.get(f"{sid}.emulator"), conf.get(f"{sid}.core")
            return f"{emu}/{core}" if emu else ""

        def set_core(value):
            emu, _, core = value.partition("/")
            conf.set(f"{sid}.emulator", emu)
            conf.set(f"{sid}.core", core)
        options = with_saved(options, get_core())
        items.append(Item("Emulator", "choice", options=options, get=get_core, set=set_core,
                          help="Which emulator runs this system. Default is Knulli's choice."))
    else:
        items.append(info("Emulator", lambda: "list appears on the device"))
    items += [
        conf_choice(app, "Aspect ratio", f"{sid}.ratio", RATIOS),
        conf_choice(app, "Integer scaling", f"{sid}.integerscale", ON_OFF),
        conf_choice(app, "Smooth picture", f"{sid}.smooth", ON_OFF),
        conf_choice(app, "Shader", f"{sid}.shaderset", SHADERS),
        *screen_colours(app, sid),
        conf_choice(app, "Rewind", f"{sid}.rewind", ON_OFF),
        conf_choice(app, "Resume prompt", f"{sid}.autosave", ON_OFF,    # the same name as Game Settings' (owner's pick A, 2026-11-30): it was "Auto save / load"
                    "Saves when you quit a game; next time asks Resume or Start over. Default: as in Game Settings."),
    ]
    return Menu(BY_ID[sid].name, items)


# Game Boy colours (Knulli settings survey item 3, 2026-12-16). Keys as Knulli's configgen reads them
# (libretroOptions.py, knulli-main): Gambatte (Knulli's GB / GBC core) reads gb.gb_colorization and
# gbc.gbc_color_correction; mGBA reads <sys>.color_correction for GB / GBC only, so the GBA row uses the
# <sys>.retroarchcore.<option> pass-through. Values are Knulli's own (es_features.yml).
GB_PALETTES = [("", "Default (green)"), ("GB - DMG", "Original Game Boy"), ("GB - Pocket", "Game Boy Pocket"),
               ("GB - Light", "Game Boy Light"), ("GB - Disabled", "Black and white"),
               ("GB - SmartColor", "Game Boy Color's pick"), ("GBC - Brown", "Brown"), ("GBC - Red", "Red"),
               ("GBC - Dark Brown", "Dark brown"), ("GBC - Pastel Mix", "Pastel mix"), ("GBC - Orange", "Orange"),
               ("GBC - Yellow", "Yellow"), ("GBC - Blue", "Blue"), ("GBC - Dark Blue", "Dark blue"),
               ("GBC - Green", "Green"), ("GBC - Grayscale", "Greyscale"), ("GBC - Inverted", "Inverted")]


def screen_colours(app, sid: str) -> list:
    """The one extra row on the Game Boy, Game Boy Color and Game Boy Advance pages (an 8th row there)."""
    conf = app.device.conf
    if sid == "gb":
        options = GB_PALETTES
        saved = conf.get("gb.gb_colorization")
        if saved and saved not in dict(options):           # set in EmulationStation: kept as a choice of its own
            options = options + [(saved, saved)]
        return [Item("Colours", "choice", options=options, get=lambda: conf.get("gb.gb_colorization"),
                     set=lambda v: conf.set("gb.gb_colorization", v),
                     help="Colours for black-and-white Game Boy games (Gambatte, Knulli's standard emulator).")]
    if sid == "gbc":
        def get():
            mgba = conf.get("gbc.color_correction")
            return conf.get("gbc.gbc_color_correction") == "always" or mgba not in ("", "OFF", "False")

        def set_(v):
            conf.set("gbc.gbc_color_correction", "always" if v else "")    # Gambatte
            conf.set("gbc.color_correction", "GBC" if v else "")           # mGBA
        return [Item("LCD colours", "toggle", get=get, set=set_,
                     help="Softer colours, like the real Game Boy Color screen.")]
    if sid == "gba":
        key = "gba.retroarchcore.mgba_color_correction"
        # Off is written as OFF, not removed: RetroArch keeps core options in one shared file
        return [Item("LCD colours", "toggle",
                     get=lambda: conf.get(key) not in ("", "OFF"),
                     set=lambda v: conf.set(key, "GBA" if v else "OFF"),
                     help="Softer colours, like the real Game Boy Advance screen (mGBA, Knulli's standard emulator).")]
    return []


def with_saved(options: list, saved: str) -> list:
    """An emulator choice saved in knulli.conf that es_systems.cfg doesn't list (e.g. set in EmulationStation:
    PICO-8's "lexaloffle/pico8_official", settings self-test on the SP 2026-11-22) stays a choice of its own,
    so the menu shows it and doesn't change it."""
    if not saved or saved in [k for k, _ in options]:
        return options
    emu, _, core = saved.partition("/")
    return options + [(saved, f"{core} ({emu})" if core else emu)]


def game_key(game, setting: str) -> str:
    """Knulli's per-game setting key: <system>["<rom file name>"].<setting>, as EmulationStation
    writes it (e.g. n64["Dr. Mario 64 (USA).zip"].emulator)."""
    return f'{game.system.id}["{game.path.name}"].{setting}'


def game_emulator(app, game) -> Menu:
    """START on a game > Emulator (owner, 2026-11-22: "build it please", after Dr. Mario 64 crashed
    on Knulli's default N64 core and needed mupen64plus): this game's emulator / core, written
    to knulli.conf the way EmulationStation does; Default removes the lines so the system's
    choice applies."""
    from .launcher import _launcher_kind
    if _launcher_kind(app.cfg) == "pc":   # PC build: the emulator table, saved in emulators.json (2026-11-22)
        from . import pc
        from .pc import emulators_page
        if pc.is_shortcut(game):
            return Menu("Emulator", [], paragraph=("This game starts with its own Windows shortcut.",))
        def rows():
            return [
                Item("Emulator", "choice", options=pc.emulator_options(app.cfg, game),
                     get=lambda: pc.game_emulator(app.cfg, game),
                     set=lambda v: pc.set_game_emulator(app.cfg, game, v),
                     help="If a game won't start or runs badly, try another. Used from its next start."),
                submenu(emulators_page.TITLE, lambda: emulators_page.page(app), "The emulators found on this PC, and choosing one that wasn't."),
            ]
        page = Menu("Emulator", rows())
        page.again = rows                    # (emulators_page: after a program was chosen there)
        return page
    if _launcher_kind(app.cfg) == "android":   # Android: RetroArch cores and standalone apps (A8, Android session)
        from .android import emulators as aemu
        return Menu("Emulator", [
            Item("Emulator", "choice", options=aemu.menu_options(game.system.id, game.key, app.cfg.data_dir),
                 get=lambda: aemu.game_choice(game.key, app.cfg.data_dir),
                 set=lambda v: aemu.set_game_choice(game.key, app.cfg.data_dir, v),
                 help="If a game won't start or runs badly, try another. Used from its next start."),
        ])
    conf = app.device.conf
    sid = game.system.id
    cores = app.device.cores().get(sid, [])
    if not cores:
        return Menu("Emulator", [info("Emulator", lambda: "list appears on the device")])
    sys_emu, sys_core = conf.get(f"{sid}.emulator"), conf.get(f"{sid}.core")
    if sys_emu:
        default = f"{sys_core} ({sys_emu})" if sys_core else sys_emu
    else:
        e, c = cores[0]
        default = f"{c} ({e})" if c else e
    options = [("", f"System default: {default}")] + [(f"{e}/{c}", f"{c} ({e})" if c else e)
                                                      for e, c in cores]

    def get_core():
        emu, core = conf.get(game_key(game, "emulator")), conf.get(game_key(game, "core"))
        return f"{emu}/{core}" if emu else ""

    def set_core(value):
        emu, _, core = value.partition("/")
        conf.set(game_key(game, "emulator"), emu)
        conf.set(game_key(game, "core"), core)
    options = with_saved(options, get_core())
    return Menu("Emulator", [
        Item("Emulator", "choice", options=options, get=get_core, set=set_core,
             help="If a game won't start or runs badly, try another. Used from its next start."),
    ])


def screensaver_page(app) -> Menu:
    """PC: Display & Sound > Screensaver (owner, 2026-11-25): when, which one, and when the lamp goes black."""
    from . import screensaver as ss
    cfg, saver = app.cfg, app.saver

    def minutes(v):
        save_setting(cfg, "screensaver_minutes", int(v))
        saver.set_options(minutes=int(v))

    def style(v):
        save_setting(cfg, "screensaver_style", v)
        app.set_saver_style()

    def dark(v):
        save_setting(cfg, "screensaver_dark_m", int(v))
        saver.set_options(blank_s=int(v) * 60)
    return Menu("Screensaver", [
        Item("Start after", "choice", options=[(m, ss.minute_label(m)) for m in ss.MINUTE_CHOICES], get=lambda: saver.minutes, set=minutes,
             help="After this long without a button, a key or the mouse. Any of them wakes it and does nothing else."),
        Item("Style", "choice", options=list(ss.STYLES), get=lambda: ss.style_of(cfg), set=style,
             help="Lamp: the light closes round the chosen cart or console and stays. Slideshow: your own games' pictures."),
        Item("Then dark after", "choice", options=[(m, ss.dark_label(m)) for m in ss.DARK_CHOICES], get=lambda: saver.blank_s // 60, set=dark,
             off=lambda: ss.style_of(cfg) != "lamp", help="The lamp, then a black screen. Never: after 5 minutes the whole page is dim.")])


def screensaver_items(app) -> list:
    """Display & Sound: the screensaver (owner-approved 2026-11-22). Handheld: dims, then blanks; PC: a page of its own. Any button wakes it (that
    press does nothing else)."""
    from . import screensaver as ss
    cfg, saver = app.cfg, app.saver
    if app.build == "pc":
        return [submenu("Screensaver", lambda: screensaver_page(app), "When it starts, and which one: the lamp on the shelf, or a slideshow of your art.")]

    def minutes(v):
        save_setting(cfg, "screensaver_minutes", int(v))
        saver.set_options(minutes=int(v))
        if knulli_build(app):        # choosing it is choosing CartShelf's control of dimming (welcome.py: a new install starts Off)
            from .knulli_saver import control, set_control
            if not control(cfg):
                set_control(app, True)
            if items and items[0].kind == "toggle":
                items[0].value = True               # (the control row above shows it at once)

    def blank(v):
        save_setting(cfg, "screensaver_blank_s", int(v))
        saver.set_options(blank_s=int(v))
    knulli = knulli_build(app)   # Knulli's own dim is off under CartShelf, its sleep kept and set here (knulli_saver.py; owner 2026-12-01)

    def words(sleep=None):
        if not knulli:
            return ("After this long without a button CartShelf goes idle (any button wakes it)." if app.build == "lite" else
                    "After this long without a button: the screen dims (any button wakes it).")
        from .knulli_saver import sleep_minutes
        return (f"After this long without a button CartShelf goes idle (Idle look); any button wakes it. Games never go idle. "
                f"The handheld still sleeps after {sleep or sleep_minutes(app.device)} minutes without a button.")
    items = []
    if knulli:                    # Off again too (2026-12-21): the welcome page's row, so the first-start choice can be changed later
        from .knulli_saver import control_item
        items.append(control_item(app))
    items += [Item("Idle after" if app.build == "lite" else "Screensaver", "choice", options=[(m, ss.minute_label(m)) for m in ss.MINUTE_CHOICES],
                  get=lambda: saver.minutes, set=minutes, help=words())]
    if app.build == "lite":       # the spotlight, on by default (owner 2026-12-18): an idle CartShelf never looks like a sleeping handheld
        def look(v):
            save_setting(cfg, "screensaver_style", "lamp" if v == "spot" else "dim")
            save_setting(cfg, "screensaver_blank_s", int(v[4:]) if v.startswith("dark") else 0)
            saver.set_options(blank_s=ss.lite_blank(cfg))
        items.append(Item("Idle look", "choice", options=list(ss.LITE_LOOKS), get=lambda: ss.lite_look(cfg), set=look,
                          help="Spotlight: the lights go down round the chosen game and stay so until the handheld sleeps, "
                               "so you can tell it is awake. Dim: the whole screen dims. Dark after: then the screen goes black."))
    else:
        items.append(Item("Then blank after", "choice", options=[(s, ss.blank_label(s)) for s in ss.BLANK_CHOICES],
                          get=lambda: saver.blank_s, set=blank, help="How long it stays dim before going dark."))
    if knulli:
        from . import knulli_saver as ks

        def sleep(v):
            ks.set_row(app, v)
            items[0].value = True                    # (set_row turned the control row On)
            items[1].help = words(int(v[0]))
        items.append(Item("Sleep after", "choice", options=ks.row_options(), get=lambda: ks.row_value(app), set=sleep,
                          help="After this long without a button the handheld goes to sleep, in games too; the power button wakes it. "
                               "\"Not charging\": on the charger it stays awake."))
        from . import lid              # Closing the lid: Sleep / Power off (Knulli's system.lid; lid.py, 2026-12-16)
        items += lid.items(app)
    return items


def display_sound(app) -> Menu:
    dev = app.device
    handheld = [] if not knulli_build(app) else [
        Item("Brightness", "slider", lo=1, hi=100, step=5, to_grid=True, get=dev.brightness, set=dev.set_brightness,   # ... 10, 5, 1 % (owner, 2026-12-01)
             help="Shortcut: MENU + volume keys."),
        Item("Volume", "slider", lo=0, hi=100, step=5, get=dev.volume, set=dev.set_volume)]
    return Menu("Display & Sound", handheld + [
        Item("Interface sounds", "choice",
             options=[("all", "Menus and shelves"), ("menus", "Menus only"), ("off", "Off")],
             get=lambda: app.cfg.sounds, set=lambda v: (save_setting(app.cfg, "sounds", v),
                                                         app.sounds.set_mode(v)),
             help="Soft clicks and chimes when you move around. Off turns them off entirely."),
        Item("Night light", "slider", lo=0, hi=100, step=10, get=lambda: app.cfg.warmth,
             set=lambda v: (setattr(app.cfg, "warmth", v), save_setting(app.cfg, "warmth", v)),
             help="Warmer colours on CartShelf's screens. Shortcut: MENU + Left / Right."),
    ] + screensaver_items(app) + window_items(app))


def redraw_items(app) -> list:
    """PC: Redraw the window, in System > Checks (moved from Display & Sound with Text size, 2026-11-25: that page keeps 7 rows)."""
    if on_device() or not pc_build(app):
        return []
    return [Item("Redraw the window", action=lambda: app.reopen_display("asked for"),
                 help="If the picture ever stands still, for example after docking. Ctrl + F11 does it too.")]


TEXT_SIZES = (80, 140)     # Text size (owner via the manager, 2026-11-25): 80 to 140 % where nothing overlaps
# The handheld's Text size (owner 2026-12-18, "like phones have"): four steps on Look, Medium = the letters as drawn before
HANDHELD_TEXT_SIZES = [(90, "Small"), (100, "Medium"), (110, "Large"), (120, "Largest")]


def handheld_text_size(percent) -> int:
    """The nearest of HANDHELD_TEXT_SIZES to `percent` (a value saved by the PC build or by hand snaps onto a step)."""
    steps = [p for p, _ in HANDHELD_TEXT_SIZES]
    try:
        percent = int(percent or 100)
    except (TypeError, ValueError):
        percent = 100
    return min(steps, key=lambda p: (abs(p - percent), p))


def window_items(app) -> list:
    """PC build only (owner, 2026-11-22; display_mode.py, PC/Lite session): how CartShelf's window opens.
    (The PC dev run of the handheld build keeps the handheld's menu, so the SP guard's pictures stay the same.)"""
    if on_device() or not pc_build(app):
        return []
    from . import display_mode
    from .pc import pause
    return [Item("Text size", "slider", lo=TEXT_SIZES[0], hi=TEXT_SIZES[1], step=10, get=lambda: app.cfg.text_size,
                 set=app.set_text_size, help=f"Letters on every page, from {TEXT_SIZES[0]} to {TEXT_SIZES[1]} %. Ctrl + 0: back to 100 %."),
            Item("Window", "choice", options=[(m, display_mode.NAMES[m]) for m in display_mode.MODES],
                 get=lambda: display_mode.mode_of(app.cfg), set=app.set_display_mode,
                 help="Window, borderless full screen or full screen. F11 switches too."),
            Item("Pause CartShelf", "choice",
                 options=[("hidden", "When hidden"), ("unfocused", "When another app is in front"), ("never", "Never")],
                 get=lambda: pause.mode_of(app.cfg), set=lambda v: save_setting(app.cfg, "pause_when", v),
                 help="Hidden = minimised or fully covered. Saves power; it goes on at once when you come back.")] + back_items(app)


def back_items(app) -> list:
    """PC on Windows: CartShelf as the desktop background (owner, 2026-11-23; off by default)."""
    if getattr(app, "back", None) is None:
        return []
    from .pc import background
    return [submenu(background.TITLE, lambda: background.settings_menu(app),
                    help_text="CartShelf behind your windows, on one display. Off unless you turn it on.")]


AUTOSTART = "Start CartShelf when Windows starts"


def autostart_items(app) -> list:
    """PC build only (owner, 2026-11-22: NEVER on by default; pc/autostart.py writes one HKCU Run value, only
    when the user switches it on here). A Python run can't register itself: an info row instead."""
    if not pc_build(app):
        return []
    from .pc import autostart
    if not autostart.available():
        return [info(AUTOSTART, lambda: "only in the installed CartShelf")]

    def put(on):
        try:
            autostart.set_on(bool(on))
        except (ValueError, OSError) as exc:
            app.notify(str(exc), 4)
    return [Item(AUTOSTART, "toggle", get=autostart.is_on, set=put,
                 help="Off unless you switch it on. Per user; removed when switched off or uninstalled.")]


def wifi_items(app) -> list:
    from . import device_name, samba_switch
    dev = app.device

    # knulli-wifi takes seconds (10.8 s on the SP, 2026-11-22): on a thread (App.background), never the screen's
    def refreshed(note):
        def done(_result):
            app.notify(note() if callable(note) else note, 3)
            if app.menu is not None:
                app.menu.load()                   # the switch, network and IP address as they are now
        return done

    def set_wifi(on):
        if not on:
            app.background("Turning Wi-Fi off...", dev.wifi_disable, refreshed("Wi-Fi off"))
        elif dev.conf.get("wifi.ssid"):
            ssid = dev.conf.get("wifi.ssid")
            app.background("Connecting...", lambda: dev.wifi_connect(ssid, dev.conf.get("wifi.key")),
                           refreshed(lambda: f"Connected to {ssid}" if connected(dev) else "Wi-Fi is on, not connected yet"))
        else:
            # no network chosen yet: the list opens at once (owner's pick A, 2026-11-30, inner-menus review item 25); it only said "Choose a
            # network first" and the switch stayed Off. This page shows the switch as it really is when the list closes.
            if app.menu is not None:
                app.menu.load()
            app.open_submenu(wifi_networks(app))
    return [
        Item("Wi-Fi", "toggle", get=dev.wifi_enabled, set=set_wifi),
        submenu("Choose network", lambda: wifi_networks(app), "Scan for networks and connect."),
        device_name.row(app, lambda: network_line(dev)),   # "SP-1 on Home (IP)"; A renames the device (2026-12-16, no new row)
        *samba_switch.items(app),
    ]


NOT_CONNECTED = "Not connected"


def connected(dev) -> bool:
    return dev.ip_address() not in ("", "not connected")


def network_line(dev) -> str:
    """The Wi-Fi page's one Network line: the network and the IP address (they were two rows until Vibration
    took one, 2026-12-08; the IP address is in System Information too). Without an address the network's name is never shown:
    it looked connected when it wasn't (owner, 2026-12-18)."""
    ip = dev.ip_address()
    if ip in ("", "not connected"):
        return NOT_CONNECTED
    ssid = dev.conf.get("wifi.ssid")
    return f"{ssid} ({ip})" if ssid else ip


def wifi_networks(app) -> Menu:
    """Saved networks first, at once (A joins without typing the password, Y forgets one), then the others in range when the
    scan (on a thread) is done. The password screen has a Save key (owner 2026-12-11: home Wi-Fi <-> phone hotspot without
    retyping, no new menus; wifi_saved.py keeps them in knulli.conf only, never as typed)."""
    from . import wifi_saved as ws
    conf = app.device.conf
    page = Menu("Choose network", [], paragraph=("Scanning for networks...",))
    scanned = []

    def joined(ssid):
        def done(result):
            app.notify(f"Connected to {ssid}" if result != "failed"
                       else f"Could not connect to {ssid}: check the password and pick it again", 4)
            rebuild()
            for shown in {id(m): m for m in (app.menu, page.parent) if m is not None and m is not page}.values():
                shown.load()                      # Controls & Wi-Fi's Network line too, open or behind this page
        return done

    def switch(ssid, password=None, keep=None):
        app.background(f"Connecting to {ssid}...", lambda: ws.switch(app.device, ssid, password, keep), joined(ssid))

    def ask(ssid):
        from .keyboard import TextEntry
        save = [ws.remember(conf)]                # the Save key: on unless it was turned off last time

        def done(key):
            ws.set_remember(conf, save[0])
            switch(ssid, key, save[0])
        app.entry = TextEntry(f"Password for {ssid}", "", done, secret=True, save=save)

    def pick(ssid, key):
        if ws.needs_password(conf, ssid, key):
            ask(ssid)
        else:
            switch(ssid)

    def drop(ssid):
        ws.forget(conf, ssid)
        app.notify(f"Forgot {ssid}", 3)
        rebuild()

    def rebuild():
        nets = ws.saved(conf)
        on = app.device.wifi_enabled()
        in_use = "In use" if on and connected(app.device) else NOT_CONNECTED
        rows = []
        for i, (ssid, key) in enumerate(nets):
            kept = not ws.needs_password(conf, ssid, key)
            rows.append(Item(ssid, action=(lambda s=ssid, k=key: pick(s, k)), right=in_use if i == 0 and on else ("Saved" if kept else ""),
                             alt=(lambda s=ssid: drop(s)) if kept else None, alt_words="Forget",
                             help="A: join without typing the password. Y: forget it." if kept else "A: join (asks for the password)."))
        have = {n for n, _ in nets}
        rows += [Item(name, action=(lambda n=name: ask(n))) for name in scanned if name not in have]
        sel = page.items[page.sel].label if page.items and page.sel < len(page.items) else None
        page.items = rows
        labels = [r.label for r in rows]
        page.sel = labels.index(sel) if sel in labels else 0
        page.top = 0
        page.load()

    def fill(names):
        scanned[:] = names or []
        page.paragraph = () if (scanned or ws.saved(conf)) else ("No networks found.",)
        rebuild()
    rebuild()
    if not app.background("Scanning for networks...", app.device.wifi_scan, fill):
        page.paragraph = ("Busy: try again in a moment.",)
    return page


ZOOM_OPTIONS = [("smallest", "Smallest"), ("small", "Small"), ("normal", "Normal"), ("large", "Large"), ("largest", "Largest")]


def controller_items(app) -> list:
    joys = app.input.joysticks
    if on_device():
        items = [Item("Set up buttons", action=app.start_wizard, close=True,
                      help="Press each button when asked so CartShelf learns your layout."),
                 Item("Set up L2 / R2", action=app.start_trigger_setup, close=True,
                      help="Just the L2 and R2 buttons (they jump between letters on the shelf).")]
    else:   # a PC: keyboard + pads work without setup (2026-11-22); setup is optional
        items = [Item("Set up controller", action=app.start_wizard, close=True,
                      help="Optional: press each button when asked, for a pad that isn't recognised.")]
        if app.state.joy_map or (getattr(app, "pads", None) is not None and app.pads.maps):
            items.append(Item("Use standard layout", action=app.forget_button_map, close=True,
                              help="Forget the button setup: pads use the standard layout again."))
    if knulli_build(app):
        items.append(vibration_item(app))
    # one line for every pad (2026-11-21: a row each could push the page past 7 rows)
    items.append(info("Controllers", lambda: ", ".join(j.get_name() for j in joys) if joys else "none detected"))
    return items


def vibration_item(app) -> Item:
    """Every game's rumble strength in one row (owner 2026-12-08: some ports' were too strong): the pad's
    force-feedback gain + RetroArch's rumble gain in knulli.conf (rumble.py)."""
    from . import rumble

    def put(level):
        save_setting(app.cfg, "vibration", level)
        rumble.apply(app.device, level)
        rumble.sample(app.device, level)          # a short rumble at the new strength (none for Off)
    return Item("Vibration", "choice", options=[(key, label) for key, label, _pct in rumble.LEVELS],
                get=lambda: getattr(app.cfg, "vibration", rumble.DEFAULT), set=put,
                help="How strongly games rumble: ports, emulators and RetroArch alike. Each change gives a short sample. Off = no rumble.")


def controls(app) -> Menu:
    """START > Controls (the handheld's Wi-Fi rows have their own tile since 2026-12-18: wifi_page)."""
    rows = controller_items(app)
    if android_build(app) and getattr(app.input, "tv", False):
        rows.append(submenu("Controller in games", lambda: controller_help(app), "It works here, but not in the game?"))
    return Menu("Controls", rows)


def wifi_page(app) -> Menu:
    """START > Wi-Fi on the handheld (split from Controls & Wi-Fi, owner 2026-12-18)."""
    return Menu("Wi-Fi", wifi_items(app))


def controller_help(app) -> Menu:
    """A TV: emulators give the first player to whatever sends the first key (RetroArch: android_input.c)."""
    from . import share_saves
    return share_saves.page(app, "Controller in games", "The first key an emulator gets makes that device player 1, the remote too.", [
        "Start the game with the controller, not with the remote.",
        "In the game, press a button on the controller first.",
        "Still nothing: close the emulator, or the game in it, and start again."], "")


def controllers(app) -> Menu:
    return Menu("Controllers", controller_items(app))


ASK_REST = 0.5             # s: a question's doing button means nothing yet (the second click of a double click, a button pressed twice)


def ask_first(app, title: str, lines, do: str, action, help_text: str = "This can't be undone.") -> Menu:
    """The one question before what can't be undone (owner, 2026-11-25): the title asks, a sentence or two say what goes and what stays, Cancel is first
    and chosen, the doing button last and red, with its own words. Cancel, B, START, a click outside: nothing happens. The menu closes only when it
    is done (`action` says how)."""
    from . import motion

    def cancel():
        app.menu = page.parent
    page = Menu(title, [Item("Cancel", action=cancel, help="Nothing happens."), Item(do, action=action, help=help_text)], paragraph=tuple(lines),
                question=motion.now() or 1e-9)
    return page


def _art():
    """Download art's menus, or None: the Android app has none (art_download.py)."""
    from . import art_download
    return art_download.menus()


def accounts(app) -> Menu:
    from . import ra_menus      # both builds (RA session, 2026-11-22): the PC page is read-only progress
    art = _art()
    items = [submenu("RetroAchievements", lambda: ra_menus.page(app), "Your progress, and sign-in for games."),
             *(art.account_rows(app) if art else ()),
             *([] if not knulli_build(app) else [submenu("Moonlight streaming", lambda: _moonlight_page(app),
                                                 "Play games from your PC on this handheld (Sunshine).")]),
             *([art.sign_out_row(app)] if art else ())]
    if knulli_build(app):                # the private port store's key (port_store.py, 2026-12-14), before Sign out
        from . import port_store_ui
        items.insert(len(items) - (1 if art else 0), port_store_ui.key_row(app))
    if len(items) == 1:          # (the phone and the TV: RetroAchievements alone) the tile opens its page, not a page of one row (fewest clicks, 2026-11-28)
        return ra_menus.page(app)
    return Menu("Accounts", items)


def _moonlight_page(app) -> Menu:
    from . import moonlight_menus     # Moonlight's own session (moonlight_menus.py)
    return moonlight_menus.page(app)


def _pref(cfg, key, after=None):
    def put(v):
        save_setting(cfg, key, v)
        if after:
            after()
    return put


def _thumb_row(app) -> bool:
    """Android and a finger, no controller (android/thumbs.py)."""
    if not android_build(app) or app.pointer is None or not app.pointer._touch(app):
        return False
    from .android import thumbs
    return thumbs.wanted(app)


def look(app) -> Menu:
    cfg, android = app.cfg, android_build(app)
    pref = lambda key, after=None: _pref(cfg, key, after)    # noqa: E731
    device = "on this device"         # (the touch menu says "on this phone")
    where = lambda name: (f"{shown_folder(cfg.data_dir, name)} {device}" if android    # noqa: E731
                          else f"{shown_folder(cfg.data_dir, name)} (see Nicer pictures.txt)")
    return Menu("Look", [
        submenu("Theme", lambda: theme_menu(app),
                "Colours of the background, the shelf and the menu highlight."),
        Item("Games size", "choice", options=ZOOM_OPTIONS,
             get=lambda: cfg.games_zoom, set=pref("games_zoom"),
             help="How big the carts are on the games shelf. X on the shelf changes it too."),
        Item("Systems size", "choice", options=ZOOM_OPTIONS,
             get=lambda: cfg.systems_zoom, set=pref("systems_zoom"),
             help="How big the consoles are on the Systems page. X there changes it too."),
        *([Item("Arrows", "toggle", get=lambda: cfg.thumb_arrows, set=pref("thumb_arrows"),
                help="Left and right buttons at the bottom of an upright screen.")] if _thumb_row(app) else []),
        Item("Cart pictures", "choice",
             options=[("skraper", "Your own pictures"), ("cartshelf", "CartShelf")],   # (stored "skraper": the old name)
             get=lambda: cfg.cart_art, set=app.set_cart_art,
             help="Your own: a photo of the game's real cart when Skraper found one, else your own blank cart picture "
                  f"with the game's label on it: one per shape, named like gba.png, in {where('carts')}. "
                  "CartShelf: its own carts, drawn in code, for every game, with the label printed on."),
        Item("Console pictures", "choice", options=[("cartshelf", "CartShelf"), ("own", "Your own pictures")],
             get=lambda: cfg.console_art, set=app.set_console_art,
             help=f"CartShelf: its own drawn consoles. Your own: pictures in {where('consoles')}."),
        Item("Video snaps", "choice", options=[(m, video.NAMES[m]) for m in video.MODES if m != "behind" or not android],
             get=lambda: app.video_mode() if android else cfg.video_snaps, set=pref("video_snaps"),
             help="Four pictures from a game's clip, on its label, after resting on it for a second." if android else
             "A game's video plays after resting on it for a second: on its label, or behind the shelf."),
        *([Item("Text size", "choice", options=HANDHELD_TEXT_SIZES,
                get=lambda: handheld_text_size(cfg.text_size), set=app.set_text_size,
                help="How big the words are on every page, the shelf and the in-game menu. "
                     "Labels and box art stay as they are.")] if knulli_build(app) else []),
        *([] if knulli_build(app) else _logo_labels_row(app)),   # the handheld has it on Download art (8 rows here)
    ])


def _logo_labels_row(app) -> list:
    """Look > Logo labels, where art is downloaded (not in the Android app: art_download.py); on the handheld it is a row of
    Download art."""
    from . import art_download
    downloads = art_download.menus()
    return [downloads.logo_labels_row(app)] if downloads else []


def library_page(app) -> Menu:
    """Games & Library (owner's tidy-up 3A, 2026-11-22): Download art and Start-up are rows of their own; Shelves
    holds only which shelves show. 7 rows on both builds (the PC's Steam trailer switch is on its art page)."""
    cfg = app.cfg
    pref = lambda key, after=None: _pref(cfg, key, after)    # noqa: E731
    pc = pc_build(app)
    rows = [
        Item("Random game", action=lambda: app.random_game(), close=True,
             help="Spins the shelf onto a random game (never a hidden one). Also: hold SELECT on a shelf."),
        Item("Rescan games", action=app.rescan_now, close=True, help="Look for new or removed ROMs."),
    ]
    if pc:   # PC: where the ROMs are (rom_setup.py)
        from . import rom_setup
        from .pc import emulators_page
        rows.append(submenu(rom_setup.TITLE, lambda: rom_setup.page(app, first=False),
                            "Where your ROMs are: found for you, chosen in Windows' folder picker, or typed."))
        rows.append(submenu(emulators_page.TITLE, lambda: emulators_page.page(app), "The emulators found on this PC, and choosing one that wasn't."))
        if (art := _art()) is not None:
            rows.append(submenu("Art & trailers", lambda: Menu("Art & trailers", art.art_items(app) + _helper_row(app) + steam_trailer_items(app)),
                                "Labels and box art for your games, the Scrape Helper, and Steam trailers."))
    else:
        if android_build(app):   # where the games are, and why a system is hidden (android/first_run.py)
            from .android import first_run
            rows.append(submenu("ROM folder", lambda: first_run.page(app), "Where CartShelf looks for games, adding "
                                "games over Wi-Fi, and the emulator apps it found."))
        if (art := _art()) is not None:
            rows.append(submenu("Download art", lambda: Menu("Download art", art.art_items(app)), art.DOWNLOAD_HELP))
        else:          # the Android app (owner, 2026-11-25): art comes from the free PC tools
            from .android import art_help
            rows.append(submenu(art_help.TITLE, lambda: art_help.page(app), art_help.HELP))
    if knulli_build(app):                # the private port store, once it accepted the key (port_store_ui, 2026-12-14)
        from . import port_store_ui
        rows += port_store_ui.library_row(app)
    rows += [
        Item("Play stats", action=app.open_stats, help="Your total play time, most played games and systems."),
        submenu("Shelves", lambda: Menu("Shelves", [
            add_system.mode_row(app),        # Systems without games (owner's pick A, 2026-11-30): was Add a system, Show empty systems, Demo games
            Item("Add button", "toggle", get=lambda: cfg.add_button, set=pref("add_button", app.build_shelves),
                 help="The + at the end of the Systems page."),
            Item("New Games shelf", "toggle", get=lambda: cfg.new_games_shelf,
                 set=pref("new_games_shelf", app.build_shelves),
                 help="Games a scan found that you haven't played yet (shown while there are some)."),
            Item("All Games shelf", "toggle", get=lambda: cfg.all_games_shelf,
                 set=pref("all_games_shelf", app.build_shelves),
                 help="One shelf of every game, after Favorites and Recently Played."),
            *(file_names_row(app, shelf_in_view(app)) if knulli_build(app) else []),   # (the PC / phone: on the system's held menu)
            submenu(f"{HIDDEN_TITLE} ({len(app.state.hidden) + len(add_system.hidden(cfg))})", lambda: hidden_page(app),
                    "What you hid: switch it off to bring it back."),
            *_trash_row(app),
        ]), "Which shelves the Systems page shows, and hidden games."),
    ]
    return Menu("Games & Library", rows)


def shelf_in_view(app):
    """The shelf being looked at: the one open, else the one chosen on the Systems page; None."""
    if app.mode == "shelf":
        return app.shelf
    shelves, i = getattr(app, "shelves", None) or [], getattr(app, "home_i", None)
    return shelves[i] if isinstance(i, int) and 0 <= i < len(shelves) else None


def file_names_row(app, shelf) -> list:
    """A system shelf's "File names on <system>" (owner's pick A, 2026-11-28: the whole shelf's setting, so not on a game's Info card): one
    inline choice. The handheld: Games & Library > Shelves, for the shelf in view; the PC and the phone: the system's held menu."""
    from . import file_names
    system = getattr(shelf, "system", None)
    if shelf is None or system is None or shelf.id != system.id or not shelf.games or not file_names.offered(shelf.games[0]):
        return []
    return [Item(f"File names on {system.name}", "choice", options=file_names.SHELF_OPTIONS, get=lambda: file_names.shelf_choice(app, system.id),
                 set=lambda v: file_names.set_shelf(app, system.id, v),
                 help=f"Every {system.name} game's file name under its title, or only those with the same title as another. Games with a choice "
                      "of their own keep it.")]


STARTUP_HELP = "What CartShelf opens on, and when it starts."


def startup_page(app) -> Menu:
    """Every start-up setting on one page (owner, 2026-11-25): System > Start-up; on the handheld System > Advanced > Start-up (System is full there)."""
    cfg = app.cfg
    rows = [Item("Start on", "choice", options=[("last", "Last system"), ("home", "Systems page")], get=lambda: cfg.start_on, set=_pref(cfg, "start_on"),
                 help="What CartShelf shows when it starts."),
            Item("Fast start-up", "toggle", get=lambda: cfg.quick_start, set=_pref(cfg, "quick_start"),
                 help="Show last time's games at once and look for new ones in the background."),
            *autostart_items(app)]
    if on_device() or boot_script_installed():
        rows.append(Item("Start at power-on", "toggle", get=lambda: boot_script_installed() and boot_enabled(cfg.data_dir), set=lambda v: power_on(app, v),
                         help="Turn on the RG SP straight into CartShelf. Off: Knulli's menu starts instead."))
    if knulli_build(app) and on_device():      # testing only, off by default (knulli_saver.py; owner 2026-12-01: Advanced is full)
        from .knulli_saver import never_item
        rows.append(never_item(app))
    return Menu("Start-up", rows)


def _trash_row(app) -> list:
    from . import trash_pages
    return trash_pages.shelves_row(app)


def _helper_row(app) -> list:
    """PC: Open Scrape Helper (pc/helper_link.py, owner 2026-11-25)."""
    if not pc_build(app):
        return []
    from .pc import helper_link
    return helper_link.items(app)


def steam_trailer_items(app) -> list:
    """PC build only (owner-approved, 2026-11-22; pc/steam_trailers.py, PC/Lite session)."""
    if not pc_build(app):
        return []
    cfg = app.cfg

    def put(on):
        save_setting(cfg, "steam_trailers", bool(on))
        from .pc import steam_trailers
        steam_trailers.configure(cfg)
        app.stop_video()
        app.rescan_now()          # the Steam games pick their trailers up again (or drop them)
    def put_epic(on):
        save_setting(cfg, "epic_covers", bool(on))
        from .pc import epic_covers
        epic_covers.configure(cfg)
        if on:
            app.rescan_now()      # fetches the covers still missing
    return [Item("Stream Steam trailers", "toggle", get=lambda: cfg.steam_trailers, set=put,
                 help="Plays a Steam game's trailer on its label after you rest on it. "
                      "Streams from Steam; nothing is saved."),
            Item("Download Epic covers", "toggle", get=lambda: getattr(cfg, "epic_covers", False), set=put_epic,
                 help="Shows each Epic game's cover from Epic's store. Only the game's store id is sent; "
                      "covers are kept in CartShelf's data folder.")]


def _animations_item(cfg) -> Item:
    from . import motion
    if not motion.choice(cfg):                   # the SP, until its bench: as it always was
        return Item("Animations", "toggle", get=lambda: cfg.animations, set=_pref(cfg, "animations"),
                    help="Cart insert / eject, rolling discs, shelf drops, the in-game menu's slide. Off saves a little battery.")

    def put(v):
        if v != "off":
            save_setting(cfg, "motion", v)
        save_setting(cfg, "animations", v != "off")
        item.help = motion.HELP[v]
    item = Item("Animations", "choice", options=[("full", "Full"), ("calm", "Calm"), ("off", "Off")],
                get=lambda: motion.level(cfg), set=put, help=motion.HELP[motion.level(cfg)])
    return item


KIOSK_DARK = "A controller can't wake a screen that Windows has turned off: a key, the mouse or a touch can."     # (owner, 2026-11-25; pc/pause.py)


def kiosk_row(app):
    """The Kiosk mode page's row (System > Advanced; on the handheld under Security), or None where it can't unlock."""
    if android_build(app) and not kiosk_possible(app):
        return None
    from .kiosk import PAGE as KIOSK_PAGE
    pc = pc_build(app)
    return submenu(KIOSK_PAGE, lambda: Menu(KIOSK_PAGE, app.kiosk.menu_items(app), paragraph=(KIOSK_DARK,) if pc else ()),
                   "Hide settings and editing (for kids, a gift, a shared machine); a button combo unlocks.")


def security_items(app) -> list:
    """System > Advanced > Security on the handheld: the press-code lock's rows, then Kiosk mode."""
    row = kiosk_row(app)
    return app.press_lock.menu_items(app) + ([row] if row is not None else [])


def clock_24h_item(app):
    return Item("24-hour clock", "toggle", get=lambda: app.cfg.clock_24h, set=_pref(app.cfg, "clock_24h"),
                help="The clock in 24-hour time (off: 12-hour).")


def clock_row(app):
    """Advanced > Clock on the handheld: 24-hour clock + Knulli's time zone (timezone.py; the owner's pick 2026-12-16)."""
    from . import timezone
    return submenu("Clock", lambda: Menu("Clock", [clock_24h_item(app), timezone.row(app), timezone.find_row(app)]),
                   "12 / 24-hour time and your time zone.")


def advanced(app) -> Menu:
    cfg = app.cfg
    pref = lambda key, after=None: _pref(cfg, key, after)    # noqa: E731
    pc = pc_build(app)
    items = [
        _animations_item(cfg),
        *([clock_row(app)] if knulli_build(app) else [clock_24h_item(app)]),     # the handheld: Clock page (time zone, 2026-12-16)
        Item("Button hints", "toggle", get=lambda: cfg.show_hints, set=pref("show_hints"),
             help="The button names along the bottom of the screen."),
    ]
    if knulli_build(app):
        items.append(conf_choice(app, "Show framerate", "global.showFPS", ON_OFF,
                                 "Frames per second in the corner while a game runs."))
        from . import game_memory, handoff       # Close CartShelf while playing (owner 2026-11-29; handoff.py): the handheld itself
        if game_memory.handheld(app.cfg) and on_device():   # (the SP profile on a PC has Sharp scaling there instead)
            items.append(handoff.setting_item(app))
            from .ingame import setting as ingame          # the in-game menu Themed / Black / Off (owner 2026-12-01), under While playing
            items.append(ingame.row(app))
    if not on_device() and not android_build(app):     # PC window scaling (Android fits the screen itself)
        items.append(Item("Sharp scaling", "toggle", get=lambda: cfg.sharp_scaling,
                          set=pref("sharp_scaling", app.resize_display),
                          help="PC only: enlarge in whole steps without smoothing, like the device screen."))
    if knulli_build(app):                       # Security (owner 2026-12-08, press-code pick A): the lock + Kiosk mode (Advanced stays at 8 rows)
        from .press_lock import PAGE as LOCK_PAGE
        items.append(submenu(LOCK_PAGE, lambda: Menu(LOCK_PAGE, security_items(app)),
                             "A press code at power-on and after sleep; Kiosk mode. Both off by default."))
    elif kiosk_row(app) is not None:
        items.append(kiosk_row(app))
    if knulli_build(app):
        items.append(submenu("Start-up", lambda: startup_page(app), STARTUP_HELP))
    return Menu("Advanced", items)


THEME_PAGES = (
    ("Bar & highlight", ("Bottom bar", "Bar colour", "Bar hue", "Highlight", "Highlight colour"),
     "The handheld-style bottom bar and the menu's highlight colour."),
)
BACKGROUND = "Background"          # Look > Theme > Background (owner's pick A, 2026-11-26)
LOOKS = [("shelf", "Shelf on a wall"), ("wall", "House wall"), ("desk", "Desk")]
SHELF_ROWS = ("Shelf", "Shelf colour", "Shelf richness", "Shelf brightness", "Shelf name")
STICKERS = "Stickers & posters"


def theme_items(app, menu) -> dict:
    """Every theme setting by label; a change redraws the shelf behind `menu` (live preview)."""
    from .theme import BAR_MODES, BAR_NAMES, DESK_STYLES, PRESET_NAMES, SCENE_NAMES, WOOD_NAMES, hsv
    from .wall_scene import MOTIONS, PAINTS, ROOM
    th = app.theme

    def room_too(v, setter):
        """The 3D room (room.py) chosen: a window light goes on the wall if there is none (window_light.ensure); then as any choice."""
        def go(value):
            if value == "room" and getattr(app, "desk", None) is not None:
                from . import desk, window_light
                if window_light.ensure(app.desk, desk.Placement):
                    desk.save(desk.path_for(app.cfg.data_dir), app.desk)
            setter(value)
        return go

    def changed():
        th.save()
        app.renderer.reset_theme()
        menu.load()  # one change can move others (e.g. a hue slider picks "custom")

    def put(name, switch=None):
        """Set a theme field; `switch` = (field, value), or several, that make it take effect."""
        def setter(value):
            setattr(th, name, value)
            if switch:
                for field_name, field_value in (switch if isinstance(switch[0], tuple) else (switch,)):
                    setattr(th, field_name, field_value)
            th.preset = "custom"
            changed()
        return setter

    def set_preset(name):
        th.apply_preset(name)       # Custom brings back the Custom look kept when a preset was picked (Theme.custom_look)
        changed()

    def slider(label, name, hi, step, switch=None, swatch=None, unit="%", help_text=""):
        return Item(label, "slider", lo=0, hi=hi, step=step, unit=unit, help=help_text,
                    get=lambda: getattr(th, name), set=put(name, switch), swatch=swatch)

    def reset_classic():
        app.menu = app.menu.parent if app.menu is not None else None      # the theme page again
        set_preset("classic")

    bg_colour = lambda: hsv(th.bg_hue, th.bg_sat, 85)            # noqa: E731
    wood_colour = th.wood
    accent_colour = lambda: hsv(th.accent_hue, th.accent_sat, th.accent_val)  # noqa: E731
    items = [
        Item("Preset", "choice", options=PRESET_NAMES, get=lambda: th.preset, set=set_preset,
             help="Start from a ready-made look, then fine-tune it below."),
        Item("Scene", "choice", options=SCENE_NAMES, get=lambda: th.scene, set=put("scene"),
             help="Shelf: a wall with a wooden shelf. Desk: the carts sit on a desk. House wall: a real shelf on a painted wall."),
        Item("Desk", "choice", options=DESK_STYLES, get=lambda: th.desk_style,
             set=put("desk_style", ("scene", "desk")), help="Wood, metal, drafting table, cutting mat or slate."),
        Item("Desk wood", "choice", options=WOOD_NAMES, get=lambda: th.desk_wood,
             set=put("desk_wood", (("desk_style", "wood"), ("scene", "desk"))), help="The desk's wood (Desk: Wood)."),
        slider("Desk colour", "desk_hue", 355, 5, (("desk_wood", "custom"), ("desk_style", "wood"), ("scene", "desk")), th.desk, "°",
               "Changing it switches Desk wood to Custom colour."),
        slider("Desk brightness", "desk_val", 100, 5, (("desk_wood", "custom"), ("desk_style", "wood"), ("scene", "desk")), th.desk),
        Item("Desk stickers", action=app.open_desk_editor, close=True,
             help="Stick, move, turn and peel stickers on your desk."),
        Item("Bottom bar", "choice", options=BAR_MODES, get=lambda: th.bar_mode, set=put("bar_mode"),
             help="A handheld-style strip with battery and clock, never on the Systems page. Cart shelves: only for cartridge games."),
        Item("Bar colour", "choice", options=BAR_NAMES, get=lambda: th.bar_style, set=put("bar_style")),
        slider("Bar hue", "bar_hue", 355, 5, ("bar_style", "custom"), th.bar, "°",
               "Changing it switches Bar colour to Custom colour."),
        Item("Wall", "choice", options=[("system", "Per system"), ("custom", "One colour")],
             get=lambda: th.bg_mode, set=put("bg_mode"),
             help="Per system: each shelf has its own colour. A wallpaper picture still wins."),
        slider("Wall colour", "bg_hue", 355, 5, ("bg_mode", "custom"), bg_colour, "°",
               "Hue of the wall. Changing it switches Background to One colour."),
        slider("Wall richness", "bg_sat", 100, 5, ("bg_mode", "custom"), bg_colour,
               help_text="How strong the colour is."),
        slider("Brightness", "bg_light", 100, 5, help_text="50 is the classic look; higher is lighter."),
        Item("Glow", "toggle", get=lambda: th.bg_glow, set=put("bg_glow"),
             help="The soft light behind the shelf."),
        Item("Wall paint", "choice", options=PAINTS, get=lambda: th.wall_paint, set=put("wall_paint", ("scene", "wall")),
             help="The house wall's paint (Scene: House wall)."),
        Item("Shelf", "choice", options=WOOD_NAMES, get=lambda: th.shelf_wood, set=put("shelf_wood")),
        Item("Real shelf", "choice", options=MOTIONS if th.scene == "desk" else MOTIONS + [ROOM],
             get=lambda: th.desk_shelf if th.scene == "desk" else th.wall_shelf,
             set=lambda v: (put("desk_shelf") if th.scene == "desk" else room_too(v, put("wall_shelf", ("scene", "wall"))))(v),
             help=("Sliding and Stationary may be slow on this device; Stationary edgeless is quick." if getattr(app, "build", "") == "lite" else
                   "A wooden shelf on brackets: it slides with the games, stands still, or stands still past both edges (edgeless).")),
        slider("Shelf colour", "shelf_hue", 355, 5, ("shelf_wood", "custom"), wood_colour, "°",
               "Changing it switches Shelf to Custom colour."),
        slider("Shelf richness", "shelf_sat", 100, 5, ("shelf_wood", "custom"), wood_colour),
        slider("Shelf brightness", "shelf_val", 100, 5, ("shelf_wood", "custom"), wood_colour),
        Item("Highlight", "choice", options=[("system", "Per system"), ("custom", "One colour")],
             get=lambda: th.accent_mode, set=put("accent_mode"),
             help="The colour of the selected line in menus."),
        slider("Highlight colour", "accent_hue", 355, 5, ("accent_mode", "custom"), accent_colour, "°"),
        submenu(COLOURS, lambda: colour_systems(app), "Colours of each system's carts and of its console's bottom bar."),
        Item("Shelf name", "choice", options=[("fade", "Fades away"), ("top", "Always, top left")], get=lambda: app.cfg.shelf_name,
             set=_pref(app.cfg, "shelf_name"), help="Fades away: the system's name shows above the bar for a moment, like slot."),
        submenu("Reset to Classic", lambda: ask_first(app, "Back to the Classic theme?", ["Your own look comes back when you pick Custom.", "Cart and console colours stay."],
                                                      "Reset to Classic", reset_classic),
                "Back to the original wood shelf and system colours (cart and console colours stay)."),
    ]
    return {it.label: it for it in items}


def theme_page(app, title: str, labels) -> Menu:
    menu = Menu(title, [], preview=True, small_carts=True)
    every = theme_items(app, menu)
    menu.items = [every[label] for label in labels]
    return menu


def background_page(app) -> Menu:
    """Look > Theme > Background (owner's pick A, 2026-11-26): its first row picks what is behind the carts, and only that
    look's own rows follow: the wood rows only for the wood desk. Changing the look or the desk rebuilds the rows."""
    from .record import replace
    menu = Menu(BACKGROUND, [], preview=True, small_carts=True)
    every = theme_items(app, menu)
    th = app.theme

    def scene():
        return th.scene if th.scene in ("shelf", "wall", "desk") else "shelf"

    def rebuilt(item):
        """The same row, and the page's rows anew after it changed (another look, another desk)."""
        def setter(value):
            item.set(value)
            menu.items = rows()
            menu.sel = min(menu.sel, len(menu.items) - 1)
            menu.load()
        return replace(item, set=setter)
    look = rebuilt(replace(every["Scene"], label=BACKGROUND, options=LOOKS, get=scene,
                           help="Behind the carts. Only what this one has is listed below."))
    desk = rebuilt(every["Desk"])
    stickers = replace(every["Desk stickers"], label=STICKERS, help="Stick, move and turn stickers and posters.")
    shelf = submenu("Shelf", lambda: theme_page(app, "Shelf", SHELF_ROWS), "The shelf's wood and colour, and how its name shows.")

    def rows():
        if scene() == "desk":
            wood = [every["Desk wood"], every["Desk colour"], every["Desk brightness"]] if th.desk_style == "wood" else []
            return [look, desk, *wood, every["Real shelf"], stickers]
        if scene() == "wall":
            return [look, every["Wall paint"], every["Real shelf"], shelf, stickers]
        return [look, every["Wall"], every["Wall colour"], every["Wall richness"], every["Brightness"], every["Glow"], shelf]
    menu.items = rows()
    return menu


def theme_menu(app) -> Menu:
    """Live theme editor: every change is drawn on the shelf behind the panel (owner, 2026-11-21: no scrolling).
    Owner's pick A (2026-11-26): Preset / Background / Bar & highlight / Cart colours / Reset to Classic."""
    from .record import replace
    menu = Menu("Theme", [], preview=True, small_carts=True)
    every = theme_items(app, menu)
    menu.items = [every["Preset"],
                  submenu(BACKGROUND, lambda: background_page(app), "Behind the carts: a shelf on a wall, the house wall or a desk.")]
    for title, labels, help_text in THEME_PAGES:
        menu.items.append(submenu(title, (lambda title=title, labels=labels: theme_page(app, title, labels)),
                                  help_text))
    menu.items += [replace(every[COLOURS], label="Cart colours", help="Each system's carts and its console's bar."), every["Reset to Classic"]]
    return menu


COLOURS = "Cart & console colours"


# the PC's and Android's own systems, beside SYSTEM_GROUPS
NEWER_GROUPS = (("Newer Nintendo", ("gc", "wii", "wiiu", "n3ds", "switch")), ("Newer PlayStation & Xbox", ("ps2", "ps3", "xbox")))
NEWER = "Newer consoles"      # the colour page's one row for both NEWER_GROUPS


def system_of(app, sid: str):
    return BY_ID.get(sid) or next(s for s in app.systems if s.id == sid)


def colour_systems(app) -> Menu:
    """As system_pages, with the PC's and Android's own systems; on a shelf it opens on that shelf's."""
    ids = [s.id for s in SYSTEMS if s.id in app.library] or [s.id for s in SYSTEMS]
    ids += [s.id for s in app.systems if s.id in app.library and any(s.id in members for _, members in NEWER_GROUPS)]

    def rows(members):
        return [submenu(system_of(app, sid).name, lambda sid=sid: system_colours(app, sid)) for sid in members]
    from . import cart_shuffle
    top = [submenu("Shuffle cart colours", lambda: cart_shuffle.page(app), "All systems at once. Back to before whenever you like.")] \
        if cart_shuffle.offered(app.cfg) else []
    if app.game is not None and not program(app, app.game):     # (the handheld too since This game lost its Cart colour row, 2026-11-28)
        top.append(submenu("This game's cart", lambda game=app.game: cart_colour_menu(app, game=game), f"{app.game.title}: mix a colour of its own, or give it to every cart of its system."))
    if len(ids) + len(top) <= GROUP_MAX:
        groups, items = (), rows(ids)
    else:
        groups = [(name, [sid for sid in members if sid in ids]) for name, members in SYSTEM_GROUPS + NEWER_GROUPS]
        rest = [sid for sid in ids if not any(sid in members for _, members in groups)]
        groups = [g for g in groups + [("Other systems", rest)] if g[1]]
        newer = [g for g in groups if g[0] in dict(NEWER_GROUPS)]
        if len(newer) > 1:       # one "Newer consoles" row opens them (owner's pick A, 2026-11-30): the page keeps 7 rows
            groups = [g for g in groups if g not in newer] + [(NEWER, [sid for _, members in newer for sid in members])]

        def page(name, members):
            if name == NEWER:
                return Menu(name, [submenu(n, lambda n=n, m=m: Menu(n, rows(m)), ", ".join(system_of(app, sid).short for sid in m))
                                   for n, m in newer])
            return Menu(name, rows(members))
        items = [submenu(name, lambda name=name, members=members: page(name, members),
                         ", ".join(system_of(app, sid).short for sid in members)) for name, members in groups]
    menu = Menu(COLOURS, top + items, preview=True)
    here = getattr(getattr(app.shelf, "system", None), "id", "") if app.mode == "shelf" else ""
    if here in ids:
        menu.sel = len(top) + (next((i for i, (_, members) in enumerate(groups) if here in members), 0) if groups else ids.index(here))
    return menu


def system_colours(app, sid: str) -> Menu:
    """One system: its carts, and (console_colours.py) its console's bottom bar, where that can take a colour."""
    from .console_colours import drawn_body, has_console
    if drawn_body(sid) is None and not has_console(sid):
        return cart_colour_menu(app, system_id=sid)
    return Menu(system_of(app, sid).name, [
        submenu("Cart colour", lambda: cart_colour_menu(app, system_id=sid), "Default cart colour and finish."),
        submenu("Console colour", lambda: console_colour_menu(app, sid), "Colour of its console, on the Systems page and its bottom bar."),
        Item("Console Editor", action=lambda: app.open_console_editor(sid), close=True, help="The console large, with its colours beside it.")],
        preview=True)


def console_colour_menu(app, sid: str) -> Menu:
    """Colour and finish of one console's bottom bar (live preview). Stored in theme.json; see console_colours.py."""
    from . import console_colours as cc
    menu = Menu("Console colour", [], preview=True)
    it = cc.Setting(app, sid, lambda: menu.load())
    items = [Item("Colour", "choice", get=lambda: it.name, set=it.pick,
                  options=[(cc.DRAWN, "As drawn")] + [(n, n) for n, _, _ in cc.palette(sid)] + [(cc.CUSTOM, "Custom")],
                  help="Its bottom bar and Systems picture." if cc.drawn_body(sid) is not None else
                  "Its picture on the Systems page.")]
    for i, (label, hi, unit) in enumerate(cc.SLIDERS):
        items.append(Item(label, "slider", lo=0, hi=hi, step=5, unit=unit, get=lambda i=i: it.hsv[i], set=lambda v, i=i: it.set_hsv(i, v),
                          swatch=lambda: cc.parse(it.colour), help="Mix your own colour."))
    items.append(Item("Finish", "choice", options=list(cc.FINISHES), get=lambda: it.finish, set=it.set_finish,
                      help="Clear: a board shows through the bar."))
    if cc.drawn_body(sid) is not None and cc.has_console(sid):
        items.append(Item("Systems page too", "toggle", get=lambda: it.follows, set=it.set_follows,
                          help="CartShelf's drawing there has it too."))
    items.append(Item("Reset", action=it.reset, help="Back to the console as drawn."))
    menu.items = items
    return menu


def cart_colour_menu(app, game=None, system_id=None) -> Menu:
    """Colour and finish of one game's cart, or a system's default (live preview).
    Stored in theme.json; see shells.py for the values."""
    from .shells import FINISHES, PALETTE, hex_to_hsv, hsv_to_hex, label_colour, parse_hex, resolve
    th = app.theme
    if game:
        store, key, title = th.cart_games, game.key, "Cart colour"
        palette, finishes, base = PALETTE, FINISHES, "default"
    else:
        store, key, title = th.cart_systems, system_id, system_of(app, system_id).name
        palette = [p for p in PALETTE if p[0] != "default"]
        finishes, base = FINISHES[1:], "original"
    from . import cart_console as own_console
    console = game.system if game else system_of(app, system_id)
    if own_console.can_match(th, console):                        # owner's #28: after the general ones
        palette = palette + [(own_console.MATCH, "Match my console")]
    palette = palette + [(own_console.PRESET + n, n) for n, _, _ in own_console.presets(console)]
    menu = Menu(title, [], preview=True)

    def value(name):
        fallback = base if name == "colour" else ("default" if game else "solid")
        return store.get(key, {}).get(name, fallback)

    def colour_now():
        """The Colour row's value: a console preset's name when the colour and its finish are one of them."""
        colour = value("colour")
        got = own_console.preset_name(console, colour, value("finish") if value("finish") != "default" else resolve_finish())
        return own_console.PRESET + got if got else colour

    def resolve_finish():
        return resolve(th, game)[1] if game else "solid"

    def put_colour(v):
        entry = store.setdefault(key, {})
        if str(v).startswith(own_console.PRESET):
            name = v[len(own_console.PRESET):]
            entry["colour"], entry["finish"] = next((c, f) for n, c, f in own_console.presets(console) if n == name)
        else:
            entry["colour"] = v
            if v == own_console.MATCH:
                entry.pop("finish", None)                      # its console's, until one is picked
        changed()

    def changed():
        entry = store.get(key, {})
        for name in [n for n, v in entry.items() if v == "default"]:
            del entry[name]
        if not entry:
            store.pop(key, None)
        from . import cart_shuffle
        cart_shuffle.picked(th, key if game else cart_shuffle.SYSTEM + key)
        th.save()
        app.renderer.art.clear()
        app.renderer._warmed.clear()
        menu.load()

    def own_colours_off():
        """Only the colours: a shape, label, bottom or shuffle mark kept in the same entry stays (owner, 2026-11-23)."""
        for name in ("colour", "finish", "dealt"):
            store.get(key, {}).pop(name, None)
        changed()

    def put(name):
        def setter(v):
            store.setdefault(key, {})[name] = v
            changed()
        return setter

    def current_rgb():
        colour = value("colour")
        if game and colour in ("default", own_console.MATCH):
            colour = resolve(th, game)[0]
        elif colour == own_console.MATCH:
            got = own_console.matched(th, console)
            colour = "#%02x%02x%02x" % got[0] if got else "original"
        if colour.startswith("#"):
            return parse_hex(colour)
        if colour == "label" and game:
            return label_colour(None, game.title)
        return (142, 142, 148)

    def current_hsv() -> list:
        """The sliders' values. The colour is saved as #rrggbb, which can't hold every hue exactly
        (175 came back as 174, settings self-test 2026-11-21), so the sliders' own numbers are saved
        beside it ("hsv") and used while they still make that same colour."""
        colour = value("colour")
        if not colour.startswith("#"):
            return [210, 40, 60]
        kept = store.get(key, {}).get("hsv")
        if isinstance(kept, list) and len(kept) == 3 and hsv_to_hex(*kept) == colour:
            return list(kept)
        return list(hex_to_hsv(colour))

    def hsv_part(i):
        def get():
            return current_hsv()[i]

        def set_(v):
            hsv = current_hsv()
            hsv[i] = v
            store.setdefault(key, {})["hsv"] = hsv
            put("colour")(hsv_to_hex(*hsv))
        return get, set_

    items = [Item("Colour", "choice", options=palette, get=colour_now, set=put_colour,
                  help="Original keeps the cart picture's own colours."
                  + (" Default follows the system." if game else ""))]
    for i, (label, hi, unit) in enumerate((("Hue", 355, "°"), ("Richness", 100, "%"), ("Brightness", 100, "%"))):
        get, set_ = hsv_part(i)
        items.append(Item(label, "slider", lo=0, hi=hi, step=5, unit=unit, get=get, set=set_,
                          swatch=current_rgb, help="Mix your own colour."))
    items.append(Item("Finish", "choice", options=finishes, get=lambda: value("finish"), set=put("finish"),
                      help="Matte, polished, see-through or sparkly."))
    if game:
        def use_for_system():
            colour, finish = resolve(th, game)
            # only the colours: the shelf's cart shape and this game's shape, label and bottom stay (2026-11-23)
            entry = {**th.cart_systems.get(game.system.id, {}), "colour": colour, "finish": finish}
            if value("colour") == own_console.MATCH:                  # they follow the console, all of them
                entry["colour"] = own_console.MATCH
                if value("finish") == "default":
                    del entry["finish"]
            th.cart_systems[game.system.id] = entry
            from . import cart_shuffle
            cart_shuffle.picked(th, cart_shuffle.SYSTEM + game.system.id)
            own_colours_off()
            app.notify(f"All {game.system.name} carts updated")
        # asks first, on the question page (owner's pick A, 2026-11-30, inner-menus review item 22): it recoloured every cart of the system
        # at once, with only a toast, and the colours they had can't be brought back
        all_of = f"Use for all {game.system.short} carts"

        def ask():
            n = len(app.library.get(game.system.id, []))

            def yes():
                use_for_system()
                app.menu = asked[0].parent.load() if asked[0].parent is not None else None     # this page again
            asked = [ask_first(app, f"Use this colour for all {game.system.short} carts?",
                               [f"Every {game.system.name} cart gets it ({n} game{'s' if n != 1 else ''}). Carts you coloured yourself keep theirs.",
                                "The colours they have now can't be brought back."], all_of, yes)]
            return asked[0]
        items.append(submenu(all_of, ask, f"Make this the default for every {game.system.name} cart. Asks first."))
        items.append(Item("Reset this cart", action=own_colours_off,
                          help="Back to the system's colours. Its shape and label stay."))
    else:
        items.append(Item("Reset", action=own_colours_off,
                          help="Back to the cart picture's own colours."))
    menu.items = items
    return menu


def power_on(app, on: bool) -> None:
    """System > Advanced > Start-up > Start at power-on. The first time, it sets the boot script up itself
    (device.install_boot), so a PortMaster install works without a PC (2026-11-20)."""
    from .config import PROJECT_ROOT
    from .device import install_boot
    if on and not boot_script_installed():
        why = install_boot(PROJECT_ROOT, app.cfg.data_dir)
        if why:
            app.notify(why, 4)
            return
        app.notify("Set up: CartShelf starts at the next power-on", 4)
    set_boot_enabled(app.cfg.data_dir, on)


def system_info(app, title: str = "System Information") -> Menu:
    """System Information (the PC, Android) / START > Updates on the handheld (title "Updates": no Storage row, Storage has its own
    tile since 2026-12-18)."""
    dev = app.device
    level = app.renderer.battery()
    android = android_build(app)     # no Knulli there; which test APK it is instead (owner's pick B, 2026-11-23)
    if android:
        from .android.app_setup import build_label
    knulli, cartshelf = info("Knulli", dev.os_version), info("CartShelf", lambda: __version__)
    if knulli_build(app) and on_device():          # the handheld: both rows check for an update on A (owner, 2026-12-01)
        knulli_row, cartshelf_row = update_rows(app)
        knulli, cartshelf = knulli_row, cartshelf_row
    storage, scan = info("Storage", lambda: dev.free_space(app.cfg.roms_dir)), None
    if title == "Updates":
        storage = None
    elif not android:                # what fills the card, under the rows while Storage is chosen (owner, 2026-12-04; Android: as before)
        from . import storage_view
        scan = storage_view.for_app(app)
        if scan is not None:
            place = "drive" if pc_build(app) else "card"
            storage = WordsRow("Storage", lambda: dev.free_space(app.cfg.roms_dir), lambda: scan.words(place))
            from . import storage_clean
            if storage_clean.offered(app, scan):        # A: Free up space (owner's pick, 2026-12-05; off where the trash is)
                storage = WordsRow("Storage", lambda: dev.free_space(app.cfg.roms_dir),
                                   lambda: f"{scan.words(place)} A: your biggest games, to free up space.",
                                   open_=lambda: storage_clean.page(app, scan))
    menu = Menu(title, [
        *([] if android else [knulli]),
        cartshelf,
        *([info("Build", build_label)] if android else []),
        info("Games", lambda: str(sum(len(v) for v in app.library.values()))),
        info("Battery", lambda: f"{level}%" if level is not None else "unknown"),
        *([storage] if storage is not None else []),
        *([] if android else [info("IP address", dev.ip_address)]),     # no use on a phone
    ])
    if scan is not None:
        def extra(c, m):
            from . import storage_look
            storage_look.draw(c, m, storage, scan)
        menu.extra = extra
    return menu


def storage_page(app) -> Menu:
    """START > Storage on the handheld (owner's pick, 2026-12-18): free space, Free up space (storage_clean's page) and Count again,
    with the card's bar and what fills it always under the rows (storage_look; it was System Information's Storage row)."""
    dev = app.device
    free = lambda: dev.free_space(app.cfg.roms_dir)      # noqa: E731
    from . import storage_view
    scan = storage_view.for_app(app)
    if scan is None:                                      # a headless run (previews, the SP guard): the plain row
        return Menu("Storage", [info("Free space", free)])
    from . import storage_clean
    items = [WordsRow("Free space", free, lambda: scan.words("card"))]
    if storage_clean.offered(app, scan):
        items.append(submenu(storage_clean.TITLE, lambda: storage_clean.page(app, scan),
                             "Your biggest games, biggest first, to move to the trash."))

    def again():
        if scan.start(force=True):
            app.notify("Counting the card again", 2)
    items.append(Item("Count again", action=again,
                      help="Counts what fills the card again. Opening this page counts by itself when the last count is old."))
    menu = Menu("Storage", items)

    def extra(c, m):
        from . import storage_look
        storage_look.draw(c, m, None, scan)
    menu.extra = extra
    return menu


def power_page(app) -> Menu:
    """START > Power on the handheld (owner, 2026-12-18): Sleep, Reboot, Power off, Exit to EmulationStation (were System's last rows)."""
    if not on_device():
        return Menu("Power", quit_items(app))

    def sleep():
        app.heat_sleep()                  # games first, then knulli-suspend; back here after the wake
        app._after_heat_sleep()
    exit_es, reboot, off = quit_items(app)
    return Menu("Power", [Item("Sleep", action=sleep, close=True, help="Sleep now; the power button wakes it."),
                          reboot, off, exit_es])


class WordsRow(Item):
    """An info row whose help (the paragraph under the rows) comes from `words()` each frame; having words, it can be chosen."""

    def __init__(self, label, get, words, open_=None):
        super().__init__(label, "submenu" if open_ is not None else "info", action=open_, get=get)
        self._words = words

    help = property(lambda self: self._words(), lambda self, v: None)
    # with a page to open (Storage > Free up space): its value stays at the right end where the chevron would be
    right = property(lambda self: str(self.value or "") if self.kind == "submenu" else "", lambda self, v: None)


class LiveRow(Item):
    """A row whose right-hand words and help come from `words()` each frame (a check or download running on a thread)."""

    def __init__(self, label, words, action):
        super().__init__(label, action=action)
        self._words = words

    right = property(lambda self: self._words()[0], lambda self, v: None)
    help = property(lambda self: self._words()[1], lambda self, v: None)


def update_rows(app) -> tuple:
    """System Information on the handheld: "Knulli <version> · Check for update" and "CartShelf <version> · Check for update"
    (owner's picks, 2026-12-01: no new page; A checks, A downloads, A restarts into it; Knulli: check only)."""
    from . import knulli_check, self_update
    if getattr(app, "_updates", None) is None:
        cs = self_update.Updater(app.cfg.data_dir)
        app._updates = (knulli_check.Checker(app.device.os_version()), cs)
    kc, cs = app._updates
    cs.refresh()                                   # a version staged since the page was last open (SP T3, 2026-12-02)
    return (LiveRow(f"Knulli {app.device.os_version()}", kc.words, lambda: kc.press(app)),
            LiveRow(f"CartShelf {self_update.name()}", cs.words, lambda: cs.press(app)))


def selftest_result(app, summary, lines) -> Menu:
    """What the settings self-test found (App.run_selftest)."""
    items = [info("Result", lambda: summary or "no report written")]
    for ln in lines[:5]:
        status, _, rest = ln.partition("  ")
        name, _, detail = rest.partition(": ")
        items.append(Item(f"{status.strip()} {name}", "info", get=lambda d=detail: d, help=rest))
    if len(lines) > 5:
        items.append(info(f"+ {len(lines) - 5} more", lambda: "in the report"))
    items.append(info("Report", lambda: _report(app, "selftest.txt")))
    return Menu("Settings self-test", items)


def quit_items(app) -> list:
    if on_device():
        return [Item("Exit to EmulationStation", action=app.quit, close=True),
                Item("Reboot", action=app.reboot, close=True),
                Item("Power off", action=app.power_off, close=True)]
    return [Item("Quit CartShelf", action=app.quit, close=True)]


def quit_menu(app) -> Menu:
    return Menu("Quit", quit_items(app))


def system_menu(app) -> Menu:
    """START > System. The handheld (2026-12-18): Advanced, Checks, Backup & restore; System Information is the Updates tile,
    Storage and Power have tiles of their own."""
    if knulli_build(app):
        page = _system_rows(app)
        advanced_row = next(i for i in page.items if i.label == "Advanced")
        page.items = [advanced_row] + [i for i in page.items if i.label in ("Checks", "Backup & restore")]
        return page
    return _system_rows(app)


def _retroarch_row(app) -> Item:
    """Game Settings > RetroArch menu: RetroArch's own settings, no game (retroarch_menu.py). On System 2026-12-18 (mock-up B);
    moved here 2026-12-19 (owner: "I don't like that you opened RetroArch from system info"; card: Game Settings, beside the
    other emulator settings, one scrolled row allowed). Handheld (Knulli) only."""
    from . import retroarch_menu
    return Item(retroarch_menu.LABEL, action=app.open_retroarch, help=retroarch_menu.HELP)   # (menu kept: back on Game Settings after)


def _system_rows(app) -> Menu:
    return Menu("System", [
        submenu("System Information", lambda: system_info(app), "Versions, games, battery, storage, IP address."),
        *([] if android_build(app) else [submenu("Checks", lambda: Menu("Checks", [      # 2026-11-22: joined so
                                                                        # System stays at 7 rows; Android: no bash /
                                                                        # self-test process inside an APK
            *([] if getattr(sys, "frozen", False) else [      # the built PC program has no Python to start it with (2026-11-24)
                Item("Run diagnostics", action=app.run_diagnostics, close=True,
                     help="Checks the device and CartShelf's speed (about a minute). "
                          "Report: " + _report(app, "diagnostics.txt"))]),
            *redraw_items(app),
            Item("Run settings self-test", action=app.run_selftest,
                 help="Tries every CartShelf setting on a copy of your settings and checks each one "
                      "(a minute or more; B stops it). Yours stay as they are. Report: "
                      + _report(app, "selftest.txt")),
            *game_log_items(app),
        ]), ("Redraw the window and the settings self-test." if redraw_items(app) else "The settings self-test.") if getattr(sys, "frozen", False)
            else ("Diagnostics, redraw the window, the settings self-test." if redraw_items(app) else "Diagnostics, the settings self-test and game logs." if game_log_items(app)
            else "Diagnostics (speed, device) and the settings self-test."))]),
        *([] if knulli_build(app) else [submenu("Start-up", lambda: startup_page(app), STARTUP_HELP)]),
        submenu("Advanced", lambda: advanced(app),
                "Animations, clock, hints, framerate, " + ("security, start-up." if knulli_build(app) else "kiosk mode.")),
        Item("Backup & restore", action=app.open_backup,          # (opens the page itself: Share saves is its last row; fewest clicks, 2026-11-28)
             help="Save your settings, favourites and play time to a zip, or put one back. Sharing saves between devices: its last row."),
        *(_old_app(app) if android_build(app) else []),
        *quit_items(app),
    ])


def game_log_items(app) -> list:
    """Checks > Game logs (the handheld; gamelog.py, owner 2026-12-21): how many days game logs, crash reports and core files stay."""
    from . import game_memory, gamelog
    if not knulli_build(app) or not game_memory.handheld(app.cfg):
        return []
    cfg = app.cfg
    options = [(d, "Off" if d == 0 else f"{d} days") for d in gamelog.DAYS]
    return [Item("Game logs", "choice", options=options, get=lambda: gamelog.days(cfg), set=_pref(cfg, "game_log_days"),
                 help="A log of every game, and a crash report to send when one crashes (in "
                      + _report(app, gamelog.CRASH_FOLDER) + "). Deleted after this many days. Off: no new logs; old ones "
                      f"stay {gamelog.DEFAULT_DAYS} days.")]


def _old_app(app) -> list:
    """Android: "Uninstall the old RetroShelf app" while it is installed (rename, owner 2026-11-28)."""
    from .android import old_app
    return old_app.items(app)


NO_WALK = {"Choose network", "Emulators"}     # opening it scans for Wi-Fi; a list as long as there are emulators


WALK_DEPTH = 6     # pages below START a walk opens (selftest.py's too: Look > Theme > Cart & console colours > group > system > Cart colour)


def walk_items(app, menu=None, depth: int = 0, seen=None):
    """Every (page, item) reachable from START (or `menu`), opening each sub-menu once; for tests and
    the settings self-test. Pages in NO_WALK are listed but not opened."""
    menu = menu if menu is not None else main_menu(app)
    seen = set() if seen is None else seen
    for item in menu.items:
        yield menu, item
        if item.kind == "submenu" and item.label not in NO_WALK and depth < WALK_DEPTH:
            key = page_path(menu) + (item.label,)   # the whole path: "Nintendo" is under two pages
            if key in seen:
                continue
            seen.add(key)
            sub = item.action()
            if sub is not None:
                sub.parent = menu
                yield from walk_items(app, sub, depth + 1, seen)


def page_path(menu) -> tuple:
    """The titles from START down to `menu`."""
    titles = []
    while menu is not None:
        titles.insert(0, menu.title)
        menu = menu.parent
    return tuple(titles)


def find_item(app, label: str, page: str | None = None):
    """The first item called `label` (on the page called `page`) anywhere in the START menu."""
    for menu, item in walk_items(app):
        if item.label == label and (page is None or menu.title == page):
            return item
    raise KeyError(label)


def place_of(menu) -> list | None:
    """Where you are in the START menu: the chosen row's label on every page from START down,
    or None for a page that isn't under START."""
    chain = []
    while menu is not None:
        chain.insert(0, menu)
        menu = menu.parent
    if not chain or chain[0].title != "Main Menu":
        return None
    return [m.items[m.sel].label if m.items else None for m in chain]


def reopen(app, place) -> Menu:
    """START again: the same page and row as last time, as far as they still exist (a page whose
    rows changed, e.g. "This game" when no game is chosen, stops there); never through NO_WALK."""
    menu = main_menu(app).load()
    for i, label in enumerate(place or []):
        labels = [it.label for it in menu.items]
        if label not in labels:
            break
        menu.sel = labels.index(label)
        item = menu.items[menu.sel]
        if i == len(place) - 1 or item.kind != "submenu" or label in NO_WALK:
            break
        sub = item.action()
        if sub is None:
            break
        sub.parent = menu
        menu = sub.load()
    return menu

