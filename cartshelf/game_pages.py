"""This game / This system as regular CartShelf pages (owner 2026-12-19: "Make it look regular. Redo it all."; no in-game-menu
look on top of the shelf, that look is only for MENU inside a game). Replaces the tabbed panel of 0.9.14 (game_panel.py).

START > This game:   Favorite, (Achievements), Info, Settings >, Controls >, Shortcuts >, folder, Hide ...
                     (Settings takes the old Emulator row and While playing; ports: Controls only)
  Settings:          Change for (This game / Every <system> game, Left / Right), Emulator, the rows its emulator really reads
                     (emu_rows), the Game Boy colour rows (every-system level), While playing (this game)
  Controls:          Change for, one row per button (Left / Right: what it acts as), the port's hold rows and speed, Reset
  Shortcuts:         Change for, one row per MENU + button shortcut (A, then hold MENU and press the new button), Reset
Systems page > START > This system: the system's lines + Settings >, Controls >, Shortcuts >, Hide this system.
Game Settings > Per-system settings > a system: its Settings page, with Controls > and Shortcuts > at its end.

Pages about one game show it (its cart or disc and its name) in a small window at the top (menu_look.about_window; owner 2026-12-19).
"""
from __future__ import annotations

from . import menus, xy_keys
from .menus import Item, Menu, info, submenu

SETTINGS, CONTROLS, SHORTCUTS = "Settings", "Controls", "Shortcuts"
# CartShelf's action -> Knulli's button name (shortcuts.BUTTONS); MENU and the volume keys are never a shortcut's button
ACTION_BUTTON = {"a": "a", "b": "b", "x": "x", "y": "y", "l": "pageup", "r": "pagedown", "l2": "l2", "r2": "r2",
                 "start": "start", "select": "select", "up": "up", "down": "down", "left": "left", "right": "right"}
# Change slot moves as a pair: the button pressed -> (increase, decrease)
PAIR_OF = {"up": ("up", "down"), "down": ("up", "down"), "pageup": ("pageup", "pagedown"), "pagedown": ("pageup", "pagedown"),
           "l2": ("r2", "l2"), "r2": ("r2", "l2"), "left": ("right", "left"), "right": ("right", "left")}
# Controls: the buttons with a row (the D-pad stays as it is: any other button can act as one of its ways)
CTL_ROWS = ("A", "B", "X", "Y", "L1", "R1", "L2", "R2", "SELECT", "START")


class Ctx:
    """What the pages are about: a game (and its system) or a system alone, and the level being changed (shared by its pages)."""

    def __init__(self, app, system, game=None):
        self.app, self.system, self.game = app, system, game
        self.scope = "game" if game is not None else "system"
        self.capture = None          # Shortcuts: the row waiting for MENU + a button


# -- which emulator ---------------------------------------------------------------------------------------------------------------

def _file(game) -> str:
    return game.path.name if game is not None else ""


def _level_game(ctx):
    return ctx.game if ctx.scope == "game" else None


def emulator_of(app, sid: str, game=None) -> str:
    from . import emu_rows
    return emu_rows.emulator(app.device.conf, app.device.cores(), sid, _file(game))


def is_retroarch(app, sid: str, game=None) -> bool:
    from . import emu_rows
    return emu_rows.is_retroarch(app.device.conf, app.device.cores(), sid, _file(game))


def is_ds(ctx) -> bool:
    """DraStic runs it: its MENU-combos live in drastic.cfg (drastic_keys.py), one set for every DS game."""
    from . import drastic_keys
    return drastic_keys.is_drastic(emulator_of(ctx.app, ctx.system.id, _level_game(ctx)))


def has_settings(ctx) -> bool:
    return ctx.system.id != "ports"           # ports run their own engine (owner 2026-12-18: Controls only)


def has_shortcuts(ctx) -> bool:
    return ctx.system.id != "ports" and (is_retroarch(ctx.app, ctx.system.id, _level_game(ctx)) or is_ds(ctx))


def offered(app, game=None) -> bool:
    """The handheld's Knulli build (its emulators, knulli.conf); not a PC's own or demo game."""
    if getattr(app, "build", "lite") != "lite" or not menus.knulli_build(app):
        return False
    return game is None or not getattr(game, "demo", False)


# -- the small window: which game -------------------------------------------------------------------------------------------------

def about(app, game):
    """() -> (the game's cart / disc picture as the shelf draws it: CartShelf's carts or the user's own pictures, its name)."""
    def get():
        pic = None
        try:
            pic = app.renderer.art.get(game, 120)
        except Exception:  # noqa: BLE001 - the window still names the game
            pic = None
        return pic, game.title
    return get


def about_system(app, system):
    """() -> (the system's console as the Systems page draws it: CartShelf's or the user's own picture, its name)."""
    def get():
        try:
            pic = app.renderer.consoles.get(system.id, 120)
        except Exception:  # noqa: BLE001 - the window still names the system
            pic = None
        return pic, system.name
    return get


def _showing(app, game, build):
    """A page under This game, with the game's small window (SP 4 2026-12-19: Melee's Custom launch settings had none)."""
    def make():
        page = build()
        if page is not None and getattr(page, "about", None) is None:
            page.about = about(app, game)
        return page
    return make


def _mark(page, ctx):
    """The small window at the top right (owner 2026-12-19): the game on a game's pages, the console on a system's."""
    page.about = about(ctx.app, ctx.game) if ctx.game is not None else about_system(ctx.app, ctx.system)
    page.ctx = ctx
    return page


# -- This game / This system ------------------------------------------------------------------------------------------------------

def _section_rows(ctx) -> list:
    out = []
    name = ctx.game.title if ctx.game is not None else ctx.system.name
    if has_settings(ctx):
        out.append(submenu(SETTINGS, lambda: settings_page(ctx),
                           f"Emulator, picture and play settings for {name}" + (" or every " + ctx.system.short + " game."
                                                                                if ctx.game is not None else ".")))
    out.append(submenu(CONTROLS, lambda: controls_page(ctx), "Which button does what in the game."))
    if has_shortcuts(ctx):
        out.append(submenu(SHORTCUTS, lambda: shortcuts_page(ctx), "MENU + a button in the game: save, load, rewind, quit ..."))
    return out


def this_game(app, game) -> Menu:
    """START > This game: its usual rows, with Settings / Controls / Shortcuts where the Emulator row was."""
    page = menus.this_game(app, game)
    if not offered(app, game) or page.title != "This game":
        return page
    ctx = Ctx(app, game.system, game)
    items = [it for it in page.items if it.label not in ("Emulator", "While playing")]   # (both are on Settings now)
    tail = {it.label for it in menus.folder_items(app, game) + [menus.hide_item(app, game)]}
    at = next((i for i, it in enumerate(items) if it.label in tail or it.label.endswith("shape")), len(items))
    for it in items:                    # its other pages (Custom launch settings, Emulator, folders ...) show the game too
        if it.kind == "submenu" and it.action is not None:
            it.action = _showing(app, game, it.action)
    new = _section_rows(ctx)
    items[at:at] = new
    while len(items) > menus.THIS_GAME_ROWS + 1:     # (8 rows on This game: the owner's "Allow 8 rows"); a shelf-shape row gives way
        shape = next((i for i, it in enumerate(items) if it.label.endswith("shape")), None)
        if shape is None:
            break
        items.pop(shape)
    out = Menu("This game", items)
    if getattr(page, "rebuild", None) is not None:
        out.rebuild = lambda: this_game(app, game)
    return _mark(out, ctx)


def this_system(app, system) -> Menu:
    """The Systems page > START > This system: its lines, then Settings / Controls / Shortcuts, then Hide this system."""
    from . import add_system
    page = add_system.this_hideable(app, system)
    if not offered(app):
        return page
    ctx = Ctx(app, system)
    items = list(page.items)
    hide = next((i for i, it in enumerate(items) if it.label.startswith("Hide")), len(items))
    items[hide:hide] = _section_rows(ctx)
    return _mark(Menu(page.title, items), ctx)      # (the console: in the small window, not add_system's per-row card)


def system_page(app, sid: str) -> Menu:
    """Game Settings > Per-system settings > a system: its Settings, with Controls > and Shortcuts > at the end."""
    from .systems import BY_ID
    if not offered(app):
        return menus.system_settings(app, sid)
    ctx = Ctx(app, BY_ID[sid])
    return settings_page(ctx, ends=True)


# -- Settings ---------------------------------------------------------------------------------------------------------------------

def _rebuild(ctx, make) -> None:
    """The page in view made again in place (the level changed, a shortcut moved): same parent, same row."""
    app = ctx.app
    old = app.menu
    new = make()
    new.parent = old.parent if old is not None else None
    new.sel = min(old.sel, len(new.items) - 1) if old is not None else 0
    new.top = getattr(old, "top", 0)
    if not menus.choosable(new.items[new.sel]):
        new.sel = menus.nearest(new.items, new.sel)
    app.menu = new.load()


def _change_for(ctx, remake) -> list:
    """The level row: This game / Every <system> game (Left / Right); only on a game's pages."""
    if ctx.game is None:
        return []

    def put(v):
        if v != ctx.scope:
            ctx.scope = v
            _rebuild(ctx, remake)
    return [Item("Change for", "choice", options=[("game", "This game"), ("system", f"Every {ctx.system.short} game")],
                 get=lambda: ctx.scope, set=put,
                 help=f"Left / Right: change this game only, or every {ctx.system.name} game. The rows below follow.")]


def settings_page(ctx, ends: bool = False) -> Menu:
    from . import emu_rows
    app, conf, sid = ctx.app, ctx.app.device.conf, ctx.system.id
    out = _change_for(ctx, lambda: settings_page(ctx, ends))
    game = _level_game(ctx)
    if game is not None:
        out.append(submenu("Emulator", _showing(app, game, lambda: menus.game_emulator(app, game)),
                           f"Which emulator runs {game.title} (this game only)."))
    else:
        sys_page = menus.system_settings(app, sid)
        out.append(next(it for it in sys_page.items if it.label == "Emulator"))
    rows = emu_rows.model(conf, app.device.cores(), sid, ctx.system.short, _file(game), "game" if game is not None else "system")
    colours = menus.screen_colours(app, sid) if game is None else []
    for r in rows:
        it = menus.conf_choice(app, r["label"], r["here"], [("", r["inherit"])] + r["options"], r["help"])
        out.append(it)
        if r["key"] == "shaderset" and colours:     # the Game Boy colour rows after Shader, as on the old per-system page
            out += colours
            colours = []
    out += colours
    if game is not None:
        from . import game_memory, handoff
        if game_memory.handheld(app.cfg) and menus.on_device():
            out.append(handoff.game_item(app, game))
    if ends:
        out += [r for r in _section_rows(ctx) if r.label != SETTINGS]
    title = ctx.system.name if ends else SETTINGS
    return _mark(Menu(title, out), ctx)


# -- Controls ---------------------------------------------------------------------------------------------------------------------

def _ctl_data(ctx) -> dict:
    """The mapping at the page's level, as the in-game Controls tab has it (controls.for_game / the system's)."""
    from .ingame import controls
    app = ctx.app
    if ctx.game is not None:
        g = ctx.game
        ctl = controls.for_game(app.cfg.data_dir, g.key, ctx.system.id, ctx.system.name, str(g.path))
        if not ctl.get("own"):
            store = controls.load(app.cfg.data_dir)
            if ctx.scope == "system":
                ctl["map"] = dict(store.get("systems", {}).get(ctx.system.id) or {})
            else:
                ctl["map"] = dict(store.get("games", {}).get(g.key) or store.get("systems", {}).get(ctx.system.id) or {})
            ctl["scope"] = ctx.scope
        return ctl
    store = controls.load(app.cfg.data_dir)
    return {"own": False, "map": dict(store.get("systems", {}).get(ctx.system.id) or {}), "scope": "system", "key": "",
            "system": ctx.system.id, "system_name": ctx.system.name}


def _ctl_save(ctx, ctl: dict) -> None:
    """Into controls.json, as the in-game tab's changes are saved (controls.apply_changes: holds, speeds, a port's .gptk too)."""
    from .ingame import controls, kit
    app = ctx.app
    if ctx.game is not None:
        folder = kit.folder(app.cfg.data_dir)
        folder.mkdir(parents=True, exist_ok=True)
        ctl = dict(ctl, scope=ctx.scope, system=ctx.system.id)
        controls.write_changes(str(folder), ctl)
        controls.apply_changes(app.cfg.data_dir)
    else:
        store = controls.load(app.cfg.data_dir)
        store = controls.apply(store, "", ctx.system.id, "system", ctl.get("map") or {})
        controls.save(app.cfg.data_dir, store)


def controls_page(ctx, ends: bool = False) -> Menu:
    from .ingame import controls
    ctl = _ctl_data(ctx)
    if ctl.get("own"):
        page = Menu(CONTROLS, [], paragraph=(f"{ctx.game.title} has its own Controls page: open it in the game.",))
        return _mark(page, ctx)
    out = _change_for(ctx, lambda: controls_page(ctx))
    targets = [(t, controls.words(xy_keys.name(t))) for t in map(xy_keys.name, controls.TARGETS)]

    def row(name):
        def get():
            return (ctl.get("map") or {}).get(name, name)

        def put(v):
            m = dict(ctl.get("map") or {})
            if v == name:
                m.pop(name, None)
            else:
                m[name] = v
            ctl["map"] = m
            _ctl_save(ctx, ctl)
        return Item(controls.words(xy_keys.name(name)) if name not in ("SELECT", "START") else name.title(), "choice", options=targets,
                    get=get, set=put, help="Left / Right: what the {0} button does in the game. {0} = as it is.".format(xy_keys.name(name)))
    out += [row(xy_keys.name(n)) for n in CTL_ROWS]
    for key, label, *_ in ctl.get("hold_rows") or ():
        out.append(_hold_row(ctx, ctl, key, label))
    out += [_toggle_row(ctx, ctl, key, label, words) for key, label, words in ctl.get("toggle_rows") or ()]
    if ctl.get("speed") is not None:
        lo, hi, step, unit = (list(ctl.get("speed_range") or [1, 15, 1, ""]) + ["", ""])[:4]

        def set_speed(v):
            ctl["speed"] = int(v)
            _ctl_save(ctx, ctl)
        out.append(Item("Pointer speed" if ctl.get("speed_kind") == "gptk" else "Speed", "slider", lo=lo, hi=hi, step=step, unit=unit,
                        get=lambda: ctl["speed"], set=set_speed, help="How fast the pointer moves."))

    def reset():
        ctl["map"] = {}
        if isinstance(ctl.get("holds"), dict):
            ctl["holds"] = controls.default_holds(ctl)
        if isinstance(ctl.get("toggles"), dict):
            ctl["toggles"] = dict.fromkeys(ctl["toggles"], False)
        if ctl.get("speed") is not None:
            ctl["speed"] = ctl.get("speed_default", ctl["speed"])
        _ctl_save(ctx, ctl)
        ctx.app.notify("Controls back to normal")
        _rebuild(ctx, lambda: controls_page(ctx))
    out.append(Item("Reset to default", "action", right="All buttons", action=reset, help="Every button back to itself."))
    return _mark(Menu(CONTROLS, out), ctx)


def _toggle_row(ctx, ctl, key, label, words):
    """A port's own on / off row (controls.toggle_rows): the in-game tab's, for before the game."""
    def put(v):
        ctl["toggles"] = {**(ctl.get("toggles") or {}), key: bool(v)}
        _ctl_save(ctx, ctl)
    return Item(label, "toggle", get=lambda: bool((ctl.get("toggles") or {}).get(key)), set=put, help=words)


def _hold_row(ctx, ctl, key, label):
    from .ingame import controls
    allowed = controls.choices(key, ctl)

    def put(v):
        holds = dict(ctl.get("holds") or {})
        other = next((k for k, b in holds.items() if b == v and k != key and v != "NONE"), None)
        if other is not None:                       # held by another row: the two swap (Galaxy thread's rule)
            give = holds.get(key)
            if give not in controls.choices(other, ctl):
                used = {b for k, b in holds.items() if k != other} | {v}
                give = next((b for b in controls.choices(other, ctl) if b not in used), give)
            holds[other] = give
        holds[key] = v
        ctl["holds"] = holds
        _ctl_save(ctx, ctl)
        if other is not None:
            _rebuild(ctx, lambda: controls_page(ctx))
    return Item(label, "choice", options=[(b, controls.words(xy_keys.name(b))) for b in allowed],
                get=lambda: (ctl.get("holds") or {}).get(key, ""), set=put, help="Hold this button in the game for it.")


# -- Shortcuts --------------------------------------------------------------------------------------------------------------------

def _scope_args(ctx) -> tuple:
    """(shortcuts scope, game, system id) for the page's level."""
    if ctx.scope == "game" and ctx.game is not None:
        return "game", ctx.game, ctx.system.id
    return "system", None, ctx.system.id


def buttons(ctx) -> dict:
    from . import shortcuts
    if is_ds(ctx):
        from . import drastic_keys
        return drastic_keys.now(ctx.app.cfg.data_dir)
    scope, game, sid = _scope_args(ctx)
    return shortcuts.effective(ctx.app.device.conf, scope, game, sid)


def _combo_words(ctx, btns, key) -> tuple:
    """(its words "MENU + Y", Knulli's own words when changed else "")."""
    from . import shortcuts
    if is_ds(ctx):
        from . import drastic_keys
        b, d = btns.get(key), drastic_keys.DEFAULTS.get(key)
        now = "MENU + " + shortcuts.BUTTONS.get(xy_keys.name(b), b) if b else "None"
        was = ("MENU + " + shortcuts.BUTTONS.get(xy_keys.name(d), d) if d else "None") if drastic_keys.changed(btns, key) else ""
        return now, was
    w = xy_keys.words("MENU + " + shortcuts.words(btns, key))[7:]
    now = "None" if w == "None" else "MENU + " + w
    was = ""
    if shortcuts.changed(btns, key):
        was = xy_keys.words("MENU + " + shortcuts.words(shortcuts.DEFAULTS, key))
    return now, was


def shortcuts_page(ctx) -> Menu:
    from . import shortcuts
    ctx.capture = None
    btns = buttons(ctx)
    if is_ds(ctx):
        from . import drastic_keys
        rows = drastic_keys.ROWS
        out = []
        para = ("DraStic keeps one set of shortcuts for every DS game.",)
    else:
        rows = shortcuts.ROWS
        out = _change_for(ctx, lambda: shortcuts_page(ctx))
        para = ()
    for key, label, _ in rows:
        now, was = _combo_words(ctx, btns, key)
        it = Item(label, "action", right=now, action=(lambda key=key: _start_capture(ctx, key)),
                  help=("A: change it, then hold MENU and press the new button." + (f" Knulli's: {was}." if was else "")))
        it.shortcut = key
        out.append(it)
    out.append(Item("Reset to default", "action", right="All shortcuts", action=lambda: _reset_shortcuts(ctx),
                    help="Every shortcut back to " + ("Knulli's." if is_ds(ctx) or ctx.game is None or ctx.scope == "system"
                                                      else f"Every {ctx.system.short} game's.")))
    page = Menu(SHORTCUTS, out, paragraph=para)
    page.on_press = lambda a, page=page: on_press(page, a)
    return _mark(page, ctx)


def _start_capture(ctx, key: str) -> None:
    ctx.capture = key
    page = ctx.app.menu
    for it in page.items:
        if getattr(it, "shortcut", None) == key:
            it.right = "Hold MENU + press ..."
            it.help = "Hold MENU and press the new button. B alone keeps the one it has."


def _reset_shortcuts(ctx) -> None:
    from . import shortcuts
    if is_ds(ctx):
        from . import drastic_keys
        drastic_keys.reset_all(ctx.app.cfg.data_dir)
        ctx.app.notify("DS shortcuts back to default")
    else:
        scope, game, sid = _scope_args(ctx)
        shortcuts.reset(ctx.app.device.conf, scope, game, sid)
        ctx.app.notify("Shortcuts back to default")
    _rebuild(ctx, lambda: shortcuts_page(ctx))


def on_press(page, a: str):
    """While a shortcut waits for its new button every key is the page's: MENU held + a button = the new one; B alone gives up."""
    ctx = page.ctx
    if ctx.capture is None:
        return None
    return _capture_key(ctx, a)


def _capture_key(ctx, a: str):
    from . import shortcuts
    app = ctx.app
    held = app.input.is_down("menu")
    if not held:
        if a in ("b", "start"):
            ctx.capture = None
            _rebuild(ctx, lambda: shortcuts_page(ctx))
            return "back"
        if a != "menu":
            app.notify("Hold MENU and press the new button (B alone: keep it)")
        return ""
    pressed = ACTION_BUTTON.get(a)
    if pressed is None:
        return ""
    btn = (xy_keys.name if is_ds(ctx) else xy_keys.knulli)(pressed)          # (its name in DraStic's file / to Knulli)
    if is_ds(ctx):
        from . import drastic_keys
        taken = drastic_keys.set_row(app.cfg.data_dir, ctx.capture, btn)
        if taken:
            app.notify(f"MENU + {shortcuts.BUTTONS[pressed]} is {taken}'s: change that one first")
            return ""
    else:
        scope, game, sid = _scope_args(ctx)
        now = shortcuts.effective(app.device.conf, scope, game, sid)
        row = ctx.capture
        if row == "slot":
            new = PAIR_OF.get(btn)
            if new is None:
                app.notify("Change slot needs a pair: Up / Down, Left / Right, L1 / R1 or L2 / R2")
                return ""
        else:
            taken = shortcuts.taken_by_pair(now, row, btn)
            if taken:
                app.notify(f"MENU + {shortcuts.BUTTONS[pressed]} is {taken}'s: change that one first")
                return ""
            new = btn
        shortcuts.assign(app.device.conf, row, new, scope, game, sid)
    ctx.capture = None
    _rebuild(ctx, lambda: shortcuts_page(ctx))
    return "change"


def night_light_free(app) -> bool:
    """MENU + Left / Right is the night light, except while a shortcut waits for its new button."""
    m = getattr(app, "menu", None)
    ctx = getattr(m, "ctx", None) if m is not None else None
    return not (ctx is not None and getattr(ctx, "capture", None) is not None)
