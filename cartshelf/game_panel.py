"""This game / a system's panel in CartShelf's START menu, looking like the in-game menu (owner 2026-12-18, picks A + "one page"):
tabs This game | Settings | Controls | Shortcuts, L1 / R1 between them, and a "Change for" row (This game / Every <system> game) at the
top of Settings, Controls and Shortcuts. From a system (Game Settings > Per-system settings > a system, or START on the Systems page
> This system) the same panel shows that system only.

- This game: the rows menus.this_game always had (favourite, achievements, info, emulator, folder ...).
- Settings: Knulli's picture and play settings for this game or this system (knulli.conf <sys>["file"].x / <sys>.x), each row's
  value grey when it comes from the level above ("Super NES: 4:3", "Every game: Off") and with an orange dot when it is set here.
  RetroArch systems only for the RetroArch rows (owner: "no rows that do nothing"); other emulators get the Emulator row.
- Controls: the in-game menu's button mapper (ingame/controls.py), the same model (ingame/menu.Menu's Controls tab) and drawing.
- Shortcuts: RetroArch's MENU + button shortcuts (shortcuts.py); only for RetroArch systems. A on a row waits for MENU + the new
  button (only the second button changes, never MENU: owner 2026-12-18); B alone gives up.

Ports have no Settings or Shortcuts (their own engine): This game and Controls only.
"""
from __future__ import annotations

import pygame

TAB_GAME, TAB_SYS, TAB_SET, TAB_CTL, TAB_SC = "This game", "This system", "Settings", "Controls", "Shortcuts"
ORANGE = (255, 166, 38)
SETTINGS = (("Aspect ratio", "ratio", "RATIOS", "Shape of the game picture."),
            ("Integer scaling", "integerscale", "ON_OFF", "Whole-pixel scaling: sharpest, may leave borders."),
            ("Smooth picture", "smooth", "ON_OFF", "Bilinear filtering."),
            ("Shader", "shaderset", "SHADERS", "Screen effects such as scanlines."),
            ("Rewind", "rewind", "ON_OFF", "Hold MENU + Left in a game to go back. Uses a little more power."),
            ("Resume prompt", "autosave", "ON_OFF", "Saves when you quit a game; next time asks Resume or Start over."))
# CartShelf's action -> Knulli's button name (shortcuts.BUTTONS); MENU and the volume keys are never a shortcut's button
ACTION_BUTTON = {"a": "a", "b": "b", "x": "x", "y": "y", "l": "pageup", "r": "pagedown", "l2": "l2", "r2": "r2",
                 "start": "start", "select": "select", "up": "up", "down": "down", "left": "left", "right": "right"}
# Change slot moves as a pair: the button pressed -> (increase, decrease)
PAIR_OF = {"up": ("up", "down"), "down": ("up", "down"), "pageup": ("pageup", "pagedown"), "pagedown": ("pageup", "pagedown"),
           "l2": ("r2", "l2"), "r2": ("r2", "l2"), "left": ("right", "left"), "right": ("right", "left")}
# the in-game Controls model's pad codes for CartShelf's actions
PAD_OF = {"up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT", "a": "A", "b": "B", "x": "X", "y": "Y",
          "l": "L1", "r": "R1", "l2": "L2", "r2": "R2", "select": "SELECT", "start": "START"}


class Ctx:
    """What a panel is about: a game (and its system) or a system alone; the level being changed; where it was opened."""

    def __init__(self, app, system, game=None, home: bool = False):
        self.app, self.system, self.game, self.home = app, system, game, home
        self.scope = "game" if game is not None else "system"
        self.capture = None          # Shortcuts: the row waiting for MENU + a button
        self.ctl = None              # Controls: the in-game model (ingame.menu.Menu), made once a panel


# -- which emulator ---------------------------------------------------------------------------------------------------------------

def emulator_of(app, sid: str, game=None) -> str:
    """The emulator that will run it: this game's line, the system's, else es_systems.cfg's default (device.cores, default first)."""
    from .menus import game_key
    conf = app.device.conf
    emu = (conf.get(game_key(game, "emulator")) if game is not None else "") or conf.get(f"{sid}.emulator") or ""
    if emu:
        return emu
    cores = app.device.cores().get(sid) or []
    if cores:
        return cores[0][0]
    return KNULLI_DEFAULT.get(sid, "libretro")      # no es_systems.cfg (the PC dev run): Knulli's own defaults


# Knulli's default emulator where it isn't RetroArch (es_systems.cfg on SP 1, 4 and 6, 2026-12-18; SP 6's fake08 PICO-8 is
# RetroArch, which es_systems.cfg tells us on that SP)
KNULLI_DEFAULT = {"nds": "advanced_drastic", "psp": "ppsspp", "pico8": "lexaloffle", "scummvm": "scummvm",
                  "saturn": "yabasanshiro", "ports": "sh"}


def is_retroarch(app, sid: str, game=None) -> bool:
    return sid != "ports" and emulator_of(app, sid, game) == "libretro"


def tabs_for(ctx) -> list:
    sid = ctx.system.id
    port = sid == "ports"
    ra = is_retroarch(ctx.app, sid, ctx.game if ctx.scope == "game" else None)
    first = [TAB_GAME] if ctx.game is not None else ([TAB_SYS] if ctx.home else [])
    return first + ([] if port else [TAB_SET]) + [TAB_CTL] + ([TAB_SC] if ra else [])


# -- opening ----------------------------------------------------------------------------------------------------------------------

def offered(app, game=None) -> bool:
    """The handheld's Knulli build (its emulators, knulli.conf, the in-game menu's look at 720 x 480); not a PC's own or demo game."""
    from . import menus
    if getattr(app, "build", "lite") != "lite" or not menus.knulli_build(app):
        return False
    return game is None or not getattr(game, "demo", False)


def open_game(app, game, tab: str = TAB_GAME):
    return build(Ctx(app, game.system, game), tab)


def open_system(app, sid: str, home: bool = False, tab: str | None = None):
    from .systems import BY_ID
    ctx = Ctx(app, BY_ID[sid], home=home)
    return build(ctx, tab or tabs_for(ctx)[0])


def build(ctx, tab: str, sel: int = 0):
    from .menus import Menu, info
    names = tabs_for(ctx)
    if tab not in names:
        tab = names[0]
    maker = {TAB_GAME: _game_rows, TAB_SYS: _system_rows, TAB_SET: _settings_rows, TAB_CTL: _ctl_rows,
             TAB_SC: _shortcut_rows}[tab]
    items = maker(ctx) or [info("", lambda: "")]
    # the page's name as before the panel: "This game" for a game's tabs, the system's name for a system's (START reopens there)
    m = Menu(tab if ctx.game is not None else ctx.system.name, items)
    m.panel, m.ptabs, m.ptab, m.ctx = True, names, names.index(tab), ctx
    m.on_press = lambda a, m=m: on_press(m, a)
    m.sel = max(0, min(sel, len(items) - 1))
    from . import menus
    if not menus.choosable(m.items[m.sel]):
        m.sel = menus.nearest(m.items, m.sel)
    return m.load()


def heading(ctx) -> str:
    """The panel's big title: the game's name, or the system's."""
    return ctx.game.title if ctx.game is not None else ctx.system.name


def _swap(menu, new) -> None:
    """The panel's page changes in place (a tab, the Change for level): the page it was opened from stays its parent."""
    app = menu.ctx.app
    new.parent = menu.parent
    app.menu = new


# -- the tabs' rows ---------------------------------------------------------------------------------------------------------------

def _game_rows(ctx):
    from . import menus
    return list(menus.this_game(ctx.app, ctx.game).items)


def _system_rows(ctx):
    from . import add_system
    return list(add_system.this_hideable(ctx.app, ctx.system).items)


def _change_for(ctx):
    """The level row (one page, owner 2026-12-18): This game / Every <system> game; only when a game is open."""
    from .menus import Item
    if ctx.game is None:
        return []

    def put(v):
        ctx.scope = v
    it = Item("Change for", "choice", options=[("game", "This game"), ("system", f"Every {ctx.system.name} game")],
              get=lambda: ctx.scope, set=put,
              help=f"Left / Right: change this game only, or every {ctx.system.name} game. The rows below follow.")
    it.level = True
    return [it]


def _words(options, value) -> str:
    return next((w for v, w in options if v == value), str(value))


def _settings_rows(ctx):
    from . import menus
    from .ingame import retroarch
    app, conf, sid = ctx.app, ctx.app.device.conf, ctx.system.id
    out = _change_for(ctx)
    game = ctx.game if ctx.scope == "game" else None
    if game is not None:
        out.append(menus.submenu("Emulator", lambda: menus.game_emulator(app, game), f"Which emulator runs {game.title} (this game only)."))
    else:
        sys_page = menus.system_settings(app, sid)
        out.append(next(it for it in sys_page.items if it.label == "Emulator"))
    from . import emu_rows
    ra = is_retroarch(app, sid, game)
    shared = None if ra else emu_rows.SHARED.get(emulator_of(app, sid, game), ())
    for label, key, table, help_text in SETTINGS:
        if key == "rewind" and sid in retroarch.NO_REWIND:
            continue                   # (owner 2026-12-18: leave it off and hidden where Knulli never rewinds)
        if shared is not None and key not in shared:
            continue                   # (owner: no rows that do nothing; this emulator doesn't read it)
        out.append(_level_row(ctx, label, key, [o for o in getattr(menus, table) if o[0] != ""], help_text))
    for label, key, options, help_text in emu_rows.rows_for(app, sid, game):
        out.append(_level_row(ctx, label, key, options, help_text))
    return out


def _level_row(ctx, label, key, options, help_text):
    """A knulli.conf row at the panel's level, its first choice "<system>: <value above>" / "Every game: <value>"."""
    from . import menus
    conf, sid = ctx.app.device.conf, ctx.system.id
    game = ctx.game if ctx.scope == "game" else None
    here = menus.game_key(game, key) if game is not None else f"{sid}.{key}"
    above = (conf.get(f"{sid}.{key}") or conf.get(f"global.{key}")) if game is not None else conf.get(f"global.{key}")
    words = _words(options, above) if above else "Default"
    inherit = f"{ctx.system.short}: {words}" if game is not None else f"Every game: {words}"
    it = menus.conf_choice(ctx.app, label, here, [("", inherit)] + list(options), help_text)
    it.dot = True                      # an orange dot when set at this level (draw)
    return it


def _shortcut_rows(ctx):
    from . import shortcuts
    from .menus import Item
    out = _change_for(ctx)
    for key, label, _ in shortcuts.ROWS:
        it = Item(label, "action", action=(lambda key=key: _start_capture(ctx, key)),
                  help="A: change it (then hold MENU and press the new button). Orange ring = changed.")
        it.shortcut = key
        out.append(it)
    out.append(Item("Reset to default", "action", right="All shortcuts", action=lambda: _reset_shortcuts(ctx),
                    help="Every shortcut back to " + ("Knulli's." if _scope_args(ctx)[0] == "all" else "the level above's.")))
    return out


def _scope_args(ctx) -> tuple:
    """(shortcuts scope, game, system id) for the panel's level."""
    if ctx.scope == "game" and ctx.game is not None:
        return "game", ctx.game, ctx.system.id
    return "system", None, ctx.system.id


def buttons(ctx) -> dict:
    from . import shortcuts
    scope, game, sid = _scope_args(ctx)
    return shortcuts.effective(ctx.app.device.conf, scope, game, sid)


def _start_capture(ctx, key: str) -> None:
    ctx.capture = key


def _reset_shortcuts(ctx) -> None:
    from . import shortcuts
    scope, game, sid = _scope_args(ctx)
    shortcuts.reset(ctx.app.device.conf, scope, game, sid)
    ctx.app.notify("Shortcuts back to default")


def _ctl_rows(ctx):
    from .menus import info
    _ctl_model(ctx)
    return [info("Controls", lambda: "")]         # (the page draws itself; a row keeps the menu machinery happy)


def _ctl_model(ctx):
    """The in-game menu's Controls tab model (ingame/menu.Menu at TAB_CTL) for this game or system."""
    if ctx.ctl is not None:
        return ctx.ctl
    from .ingame import controls, geom, menu as imenu
    app = ctx.app
    if ctx.game is not None:
        g = ctx.game
        ctl = controls.for_game(app.cfg.data_dir, g.key, ctx.system.id, ctx.system.name, str(g.path))
    else:
        store = controls.load(app.cfg.data_dir)
        ctl = {"own": False, "map": dict(store.get("systems", {}).get(ctx.system.id) or {}), "scope": "system", "key": "",
               "system": "", "system_name": ctx.system.name}     # (no "system": the level can't flip to a game)
    m = imenu.Menu([], tab=geom.TAB_CTL, ctl=ctl, csel="A")
    ctx.ctl = m
    return m


def _ctl_save(ctx) -> None:
    """The model's mapping into controls.json, as the in-game tab's changes are saved (controls.apply_changes)."""
    from .ingame import controls, kit
    app, ctl = ctx.app, ctx.ctl.ctl
    if ctx.game is not None:
        folder = kit.folder(app.cfg.data_dir)
        folder.mkdir(parents=True, exist_ok=True)
        controls.write_changes(str(folder), ctl)
        controls.apply_changes(app.cfg.data_dir)
    else:
        store = controls.load(app.cfg.data_dir)
        store = controls.apply(store, "", ctx.system.id, "system", ctl.get("map") or {})
        controls.save(app.cfg.data_dir, store)


# -- keys -------------------------------------------------------------------------------------------------------------------------

def on_press(menu, a: str):
    """The panel's own keys; None = the menu's usual handling. L1 / R1: the tabs; Controls and a Shortcuts capture take every key."""
    ctx = menu.ctx
    tab = menu.ptabs[menu.ptab]
    if ctx.capture is not None and tab == TAB_SC:
        return _capture_key(menu, a)
    if tab == TAB_CTL and a not in ("l", "r", "start"):
        got = _ctl_key(menu, a)
        if got is not None:
            return got
    if a in ("l", "r"):
        i = menu.ptab + (1 if a == "r" else -1)
        if 0 <= i < len(menu.ptabs):
            _swap(menu, build(ctx, menu.ptabs[i]))
            return "move"
        return ""
    if a in ("left", "right") and getattr(menu.items[menu.sel], "level", False):
        ctx.scope = "system" if ctx.scope == "game" else "game"
        if ctx.ctl is not None and tab != TAB_CTL:
            ctx.ctl = None
        _swap(menu, build(ctx, tab, menu.sel))
        return "change"
    return None


def _ctl_key(menu, a: str):
    from .ingame import pad
    ctx = menu.ctx
    m = _ctl_model(ctx)
    if a == "b" and not m.capture:
        return None                    # back out of the panel
    code = getattr(pad, PAD_OF.get(a, ""), None)
    if code is None:
        return ""
    if m.capture:
        got = m._ctl_capture(code)
    else:
        got = m._ctl_key(code)
    if isinstance(got, tuple) and got[0] == "ctl":
        _ctl_save(ctx)
        return "change"
    return "move" if a in ("up", "down", "left", "right") else "select" if a == "a" else ""


def _capture_key(menu, a: str):
    """Shortcuts: after A, MENU held + a button = the row's new button; B alone (or START) gives up."""
    from . import shortcuts
    ctx, app = menu.ctx, menu.ctx.app
    held = app.input.is_down("menu")
    if not held:
        if a in ("b", "start"):
            ctx.capture = None
            return "back"
        if a != "menu":
            app.notify("Hold MENU and press the new button (B alone: keep it)")
        return ""
    btn = ACTION_BUTTON.get(a)
    if btn is None:
        return ""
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
            app.notify(f"MENU + {shortcuts.BUTTONS[btn]} is {taken}'s: change that one first")
            return ""
        new = btn
    shortcuts.assign(app.device.conf, row, new, scope, game, sid)
    ctx.capture = None
    return "change"


def night_light_free(app) -> bool:
    """MENU + Left / Right is the night light, except while a Shortcuts row waits for its new button."""
    m = getattr(app, "menu", None)
    return not (m is not None and getattr(m, "panel", False) and m.ctx.capture is not None)


# -- drawing (the in-game menu's look) -------------------------------------------------------------------------------------------

def _keychip(words: str, ring: bool = False, size: int = 14) -> pygame.Surface:
    from . import menu_held as mh
    from .art import text
    t = text(size, words, mh.CHIP_INK)
    h = size + 10
    b = pygame.Surface((max(h, t.get_width() + 16), h), pygame.SRCALPHA)
    pygame.draw.rect(b, mh.CHIP, b.get_rect(), border_radius=h // 2)
    b.blit(t, ((b.get_width() - t.get_width()) // 2, (h - t.get_height()) // 2))
    s = pygame.Surface((b.get_width() + 8, h + 8), pygame.SRCALPHA)
    pygame.draw.rect(s, mh.PLATE, s.get_rect(), border_radius=(h + 8) // 2)
    s.blit(b, (4, 4))
    if ring:
        pygame.draw.rect(s, ORANGE, s.get_rect(), 3, border_radius=(h + 8) // 2)
    return s


def _combo(c, keys, right: int, cy: int, ring: bool) -> None:
    from . import menu_look as ml
    from .art import text
    parts = []
    for i, k in enumerate(keys):
        parts.append(_keychip(k, ring=ring and i == len(keys) - 1))
        if i < len(keys) - 1:
            parts.append(text(15, "+", ml.DIM))
    x = right
    for p in reversed(parts):
        x -= p.get_width()
        c.blit(p, (x, cy - p.get_height() // 2))
        x -= 4


def draw(c, app, menu) -> None:
    from . import logo, menu_look as ml
    from .art import ellipsize, font, text
    from .ingame import geom, look, screen
    w, h = c.get_size()
    veil = pygame.Surface((w, h), pygame.SRCALPHA)
    veil.fill((0, 0, 0, 110))
    c.blit(veil, (0, 0))
    pygame.draw.rect(c, screen.PANEL, (0, 0, screen.PANEL_W, h))
    pygame.draw.rect(c, (70, 72, 84), (screen.PANEL_W, 0, 2, h))
    c.blit(logo.draw(geom.LOGO_SCALE), geom.LOGO_XY)
    t = text(geom.TITLE_SIZE, ellipsize(heading(menu.ctx), font(geom.TITLE_SIZE), geom.TITLE_W), ml.CREAM)
    c.blit(t, (geom.TITLE_X, geom.TITLE_CY - t.get_height() // 2))
    c.blit(look.tab_bar(menu.ptab, menu.ptabs), geom.TABBAR)
    tab = menu.ptabs[menu.ptab]
    ctx = menu.ctx
    if tab == TAB_CTL:
        m = _ctl_model(ctx)
        v = m.view()
        if ctx.game is not None:
            v["ctl"]["scope_words"] = None
        look.ctl_page(c, v)
        pairs = (("A", "Change"), ("B", "Back"), ("L1 R1", "Tabs"))
    else:
        _rows(c, menu, ctx, tab)
        pairs = ((("A", "Change"), ("B", "Cancel")) if ctx.capture is not None else
                 (("A", "Select"), ("B", "Back"), ("L1 R1", "Tabs")))
    hs = look.hints(pairs)
    c.blit(hs, (24, geom.HINT_Y - hs.get_height() // 2))


def _rows(c, menu, ctx, tab) -> None:
    from . import menu_look as ml, menus, shortcuts
    from .art import font, text
    from .ingame import screen
    n = len(menu.items)
    pitch = 38 if n <= 7 else 31
    top, x, width = 120, 24, screen.PANEL_W - 48
    fit = max(1, (420 - top) // pitch)
    if menu.sel < menu.top:
        menu.top = menu.sel
    elif menu.sel >= menu.top + fit:
        menu.top = menu.sel - fit + 1
    menu.top = max(0, min(menu.top, max(0, n - fit)))
    btns = buttons(ctx) if tab == TAB_SC else None
    for k in range(min(fit, n - menu.top)):
        i = menu.top + k
        it = menu.items[i]
        chosen = i == menu.sel and menus.choosable(it)
        y = top + k * pitch - pitch // 2 + 2
        sc = getattr(it, "shortcut", None)
        if sc is not None:
            plain = menus.Item(it.label, "action")
            c.blit(ml._row(plain, i, chosen, width, words="", h=pitch), (x, y))
            cy = y + pitch // 2 - 2
            if ctx.capture == sc:
                t = text(16, "MENU + ...", ml.INK)
                pill = pygame.Rect(x + width - t.get_width() - 28, cy - 13, t.get_width() + 28, 26)
                pygame.draw.rect(c, ml.colour(i), pill, border_radius=13)
                c.blit(t, (pill.x + 14, cy - t.get_height() // 2))
            else:
                keys = ("MENU", shortcuts.words(btns, sc))
                _combo(c, keys, x + width, cy, shortcuts.changed(btns, sc))
            continue
        c.blit(ml._row(it, i, chosen, width, h=pitch), (x, y))
        if getattr(it, "dot", False) and it.value not in ("", None):
            from .menu_look import _value_words
            words = _value_words(it)
            ww = font(18).size(f"< {words} >" if chosen else words)[0] + (28 if chosen else 0)
            pygame.draw.circle(c, ORANGE, (x + width - ww - 10, y + pitch // 2 - 2), 4)
    item = menu.items[menu.sel] if menu.items else None
    words = item.help if item is not None else ""
    if ctx.capture is not None:
        words = "Hold MENU and press the new button. B alone keeps the one it has."
    if words:
        for j, ln in enumerate(ml.wrap(words, font(15), screen.PANEL_W - 70)[:2]):
            c.blit(text(15, ln, ml.GREY), (44, top + min(fit, n) * pitch - 4 + j * 18))
