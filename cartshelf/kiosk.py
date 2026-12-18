"""Kiosk mode (owner spec 2026-11-22): a locked-down CartShelf for gifts, kids and shared machines.

OFF by default everywhere. When ON (and not unlocked) the menus show only: play, Favorites / Recents,
brightness / volume, battery (header icon, never a menu), sleep / power off. Hidden: Settings (system,
emulators, accounts, Wi-Fi, updates), Cart Studio, hide / delete game, art downloads, folder make / delete.

No drawing here (kiosk_look.py), no pygame, no file access: the app saves `cfg.kiosk` / `cfg.kiosk_combo`.

Unlock: HOLD the combo buttons, then press START. Default Y + L2 + R2 (Y is the Cart Studio button, which
kiosk blocks anyway, and L2 / R2 only jump letters, so a failed try changes nothing). The user can pick
their own with ComboEntry. The combo is shown (kiosk_look.draw_notice) when kiosk is turned on, so nobody
gets locked out; it is stored in plain config.json, so a PC user can always read or clear it there.

Using it from app.py (the UI session wires this; exact lines in the hook note):
    kiosk = kiosk.from_config(cfg)
    START pressed:   if kiosk.on_start(lambda a: inputs.is_down(a)): open the full menu (it just unlocked)
                     else open main_menu with items filtered by kiosk.allowed(page_title, item.label)
    menu closed:     kiosk.relock()
    Y / cart editor, hide, folder edit, art download: `if not kiosk.allows("cart_studio"): return`
    shelf Y: same.  Menu builder: items = kiosk.filter_items(menu.title, items)
    settings:        kiosk.menu_items(app) -> Items for System > Advanced; kiosk.to_config() -> dict to save.
"""
from __future__ import annotations

PAGE = "Kiosk mode"     # its page (menus.advanced) and its switch
DEFAULT_COMBO = ("y", "l2", "r2")
MIN_BUTTONS, MAX_BUTTONS = 2, 4

# Buttons a combo may use. No d-pad (menus), no START (it is the confirm), no Menu / Function (Knulli's modifier).
COMBO_BUTTONS = ("a", "b", "x", "y", "l", "r", "l2", "r2", "select")

BUTTON_NAMES = {"a": "A", "b": "B", "x": "X", "y": "Y", "l": "L1", "r": "R1", "l2": "L2", "r2": "R2",
                "select": "SELECT", "start": "START"}

# Features the UI gates one by one (menus have their own page / item allow-list below).
FEATURES = ("settings", "cart_studio", "hide_game", "delete_game", "art_download", "folder_edit",
            "emulator_choice", "rescan", "quit")

# What a locked kiosk lets through: page title -> item labels. A page not listed here shows nothing,
# so any page or item added later is hidden until someone decides it belongs (safe by default).
ALLOWED = {
    "Main Menu": ("This game", "Display & Sound", "Power", "System"),
    "This program": ("Favorite",),                    # PC: one of the user's own programs, in a folder
    "This game": ("Favorite",),                       # no Cart colour, Emulator, folders, Hide
    "Display & Sound": ("Brightness", "Volume"),      # no sounds / night light / window options
    "System": ("Sleep", "Power off", "Reboot"),       # no info, diagnostics, advanced, quit to ES
    "Power": ("Sleep", "Power off", "Reboot"),        # the handheld's Power tile (2026-12-18): the same, no quit to ES
}


def normalize_combo(value) -> tuple:
    """A saved combo (list / tuple / "a+b" text) as a clean tuple of valid buttons, in COMBO_BUTTONS order;
    anything unusable (hand-edited config.json) falls back to the default so nobody is locked out."""
    if isinstance(value, str):
        value = value.replace(",", "+").split("+")
    try:
        names = {str(v).strip().lower() for v in (value or ())}
    except TypeError:
        return DEFAULT_COMBO
    names.discard("")
    if not names or not names <= set(COMBO_BUTTONS) or not MIN_BUTTONS <= len(names) <= MAX_BUTTONS:
        return DEFAULT_COMBO
    return tuple(b for b in COMBO_BUTTONS if b in names)


def combo_text(combo) -> str:
    """'Y + L2 + R2' (SP button names) for screens and help lines."""
    return " + ".join(BUTTON_NAMES.get(b, b.upper()) for b in combo)


def key_name(button: str) -> str:
    """The keyboard's key for a button (PC), as the hints call it."""
    from .hint_keys import KEYBOARD
    return KEYBOARD[{"l": "L", "r": "R"}.get(button, BUTTON_NAMES[button])]


def keys_text(combo) -> str:
    """'V + 1 + 2': the same on the keyboard."""
    return " + ".join(key_name(b) for b in combo)


def unlock_text(combo, keys: bool = False) -> str:
    """How to unlock, for help lines and messages; `keys`: with the keyboard's (PC)."""
    if not keys:
        return f"hold {combo_text(combo)}, then press START"
    return f"hold {keys_text(combo)}, then press {key_name('start')} (controller: hold {combo_text(combo)}, then START)"


def combo_problem(buttons) -> str | None:
    """Why a set of held buttons can't be the combo, or None when it can."""
    held = set(buttons)
    if held - set(COMBO_BUTTONS):
        return "Use A, B, X, Y, L1, R1, L2, R2 or SELECT."
    if len(held) < MIN_BUTTONS:
        return f"Hold at least {MIN_BUTTONS} buttons."
    if len(held) > MAX_BUTTONS:
        return f"Hold at most {MAX_BUTTONS} buttons."
    return None


class Kiosk:
    def __init__(self, enabled: bool = False, combo=DEFAULT_COMBO, can_lock: bool = True, touch: bool = False):
        self.enabled = bool(enabled)
        self.can_lock = bool(can_lock)     # False: Android started without a controller (no way to unlock)
        self.touch = bool(touch)           # Android: two fingers in the corners unlock it (tried once when turned on)
        self.combo = normalize_combo(combo)
        self.unlocked = False          # this session only; never saved, so a restart locks again

    # -- state ------------------------------------------------------------------------------------------
    @property
    def locked(self) -> bool:
        return self.enabled and self.can_lock and not self.unlocked

    def set_enabled(self, on: bool) -> bool:
        """Turn kiosk on / off. Turning it ON locks at once (call relock-free: the owner just chose it) and
        returns True so the app shows the combo notice; turning it OFF clears the unlock and returns False."""
        on = bool(on)
        changed_on = on and not self.enabled
        if on:
            self.can_lock = True           # the row is only there with a way to unlock
        self.enabled = on
        self.unlocked = False
        return changed_on

    def set_combo(self, combo) -> str | None:
        """Save a new combo; returns the problem text when the buttons don't work (combo unchanged)."""
        problem = combo_problem(combo)
        if problem:
            return problem
        self.combo = normalize_combo(combo)
        return None

    def relock(self) -> None:
        self.unlocked = False

    def to_config(self) -> dict:
        """The two keys the app saves with config.save_setting."""
        out = {"kiosk": self.enabled, "kiosk_combo": list(self.combo)}
        if self.touch:
            out["kiosk_touch"] = True
        return out

    # -- unlocking --------------------------------------------------------------------------------------
    def combo_held(self, is_down) -> bool:
        """`is_down(action) -> bool` (inputs.is_down). Exactly the combo's buttons count: others held too
        (e.g. pressing every button at once) don't unlock."""
        if not all(is_down(b) for b in self.combo):
            return False
        return not any(is_down(b) for b in COMBO_BUTTONS if b not in self.combo)

    def on_start(self, is_down) -> bool:
        """Call when START is pressed. True = the combo was held and kiosk just unlocked (open the full menu)."""
        if self.locked and self.combo_held(is_down):
            self.unlocked = True
            return True
        return False

    # -- what is allowed --------------------------------------------------------------------------------
    def allows(self, feature: str) -> bool:
        """Feature gate for things that aren't menu rows (shelf Y = Cart Studio, hide / delete, art, folders)."""
        if feature not in FEATURES:
            raise KeyError(feature)
        return not self.locked

    def allowed(self, page: str, item: str) -> bool:
        """Is the row called `item` on the page titled `page` shown? Everything is when kiosk is off or unlocked."""
        if not self.locked:
            return True
        return item in ALLOWED.get(page, ())

    def page_allowed(self, page: str) -> bool:
        return not self.locked or page in ALLOWED

    def filter_items(self, page: str, items: list) -> list:
        """`items` (menus.Item list) without the rows kiosk hides."""
        if not self.locked:
            return items
        kept = [it for it in items if self.allowed(page, it.label)]
        if page == "Main Menu" and any(it.label == "Power" for it in kept):    # the handheld (2026-12-18): Sleep / Power off are
            kept = [it for it in kept if it.label != "System"]                 # on Power; its System holds nothing kiosk allows
        return kept

    def menu_items(self, app) -> list:
        """Rows for System > Advanced (only reachable when not locked). `app` is optional: when it has
        `show_kiosk_notice()` / `ask_kiosk_combo()` they are called (the UI session provides them)."""
        from .menus import Item

        def turn(on):
            if on and not self.enabled and getattr(app, "try_kiosk_touch", lambda: False)():
                return                     # a finger on Android: on only after the corners have worked
            if self.set_enabled(on):
                getattr(app, "show_kiosk_notice", lambda: None)()
            getattr(app, "save_kiosk", lambda k: None)(self)
            self._rows_again(app)          # Lock now comes and goes with it

        def lock_now():
            self.relock()

        # "Lock now" only while kiosk mode is on (owner's pick A, 2026-11-30, inner-menus review item 24): with it off the row only closed
        # the menu and locked nothing
        lock = [Item("Lock now", action=lock_now, close=True, help="Hides the settings again right away.")] if self.enabled else []

        keys = getattr(app, "build", "") == "pc"
        corners = None
        if getattr(app, "build", "") == "android" and app.pointer is not None and app.pointer._touch(app):
            from .android import kiosk_corners, pads
            corners = kiosk_corners.UNLOCK
            if not pads.connected(app):    # no buttons to choose or to press
                return [Item("Kiosk mode", "toggle", get=lambda: self.enabled, set=turn, help=f"Hides settings and editing. {corners}"), *lock]
        return [
            Item("Kiosk mode", "toggle", get=lambda: self.enabled, set=turn,
                 help="Hides settings and editing. " + (corners or f"Unlock: {unlock_text(self.combo, keys)}.")),
            Item("Unlock buttons", action=lambda: getattr(app, "ask_kiosk_combo", lambda: None)(),
                 help=f"Now {combo_text(self.combo)} + START{f', on the keyboard {keys_text(self.combo)} + ' + key_name('start') if keys else ''}. Choose your own."),
            *lock,
        ]

    def _rows_again(self, app) -> None:
        """The Kiosk mode page, if it is open (or under what turning it on opened), with this state's rows."""
        menu = getattr(app, "menu", None)
        while menu is not None and menu.title != PAGE:
            menu = menu.parent
        if menu is not None:
            menu.items = self.menu_items(app)
            menu.sel = min(menu.sel, len(menu.items) - 1)
            menu.load()


class ComboEntry:
    """The 'choose your unlock buttons' screen. Feed it the held buttons every frame (`update(held)`) and
    START presses (`confirm()`); kiosk_look.draw_combo_entry draws it. It remembers the biggest set held so
    letting go one button at a time before START still counts."""

    def __init__(self, kiosk: Kiosk):
        self.kiosk = kiosk
        self.held: tuple = ()
        self.best: tuple = ()
        self.message = ""
        self.done = False

    def update(self, is_down) -> None:
        now = tuple(b for b in COMBO_BUTTONS if is_down(b))
        if now:
            if len(now) >= len(self.best) or not set(now) <= set(self.best):
                self.best = now
            self.held = now
        else:
            self.held = ()

    def confirm(self) -> bool:
        """START pressed: save the buttons held (or the largest set held a moment ago). True = saved, screen done."""
        buttons = self.best or self.held
        problem = combo_problem(buttons) if buttons else "Hold the buttons you want, then press START."
        if problem:
            self.message = problem
            self.best = ()
            return False
        self.kiosk.set_combo(buttons)
        self.message = ""
        self.done = True
        return True

    def cancel(self) -> None:
        self.done = True


def from_config(cfg, can_lock: bool = True) -> Kiosk:
    """Kiosk state from a Config (or any object / dict with `kiosk` and `kiosk_combo`); off when absent."""
    get = (lambda k, d=None: cfg.get(k, d)) if isinstance(cfg, dict) else (lambda k, d=None: getattr(cfg, k, d))
    return Kiosk(enabled=bool(get("kiosk", False)), combo=get("kiosk_combo", DEFAULT_COMBO),
                 can_lock=can_lock, touch=bool(get("kiosk_touch", False)))
