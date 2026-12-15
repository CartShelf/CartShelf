"""The first-launch page (owner, 2026-12-01: "before taking over a users SP on start up do we ask them on first cartshelf launch?"; layout
"B: form + big Continue", "Wording OK"). Once, on a Knulli handheld, at CartShelf's very first start (a fresh data folder: no config.json),
before CartShelf changes anything in Knulli's files:

    Start CartShelf at power-on                  Off      (menus.power_on: custom.sh, Knulli's boot)
    Let CartShelf control dimming and sleep      Off      (cfg.sleep_control: knulli_saver's start-up sync)
    In-game menu (tap MENU in a game)            Off      (cfg.ingame_menu: RetroArch's network commands in knulli.conf, cartshelf/ingame)
                 [ Continue ]                              "Each of these can be changed later in Settings."

Presses: everything Off = 1 (the cursor starts on Continue); START and B are Continue too, from any row (no dead end). A new install
is saved with all three Off the moment it is seen (`first_start`, before App writes anything else), so quitting halfway, or a power cut,
still leaves Knulli as it was; cfg.welcome = "pending" until Continue, then "done". Existing installs (config.json already there: the
owner's SP, the gift SPs) never see it and keep every value they have (sleep_control and ingame_menu default to True when missing)."""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

TITLE = "Welcome to CartShelf"
NOTE = "Each of these can be changed later in Settings."
UPDATES = ""          # its place for one line about updating CartShelf later from its Updates rows (owner, 2026-12-01; the Updates
                      # rows are another session's design): said after NOTE once it is written here, nothing else to change
POWER_ON = "Start CartShelf at power-on"
SLEEP = "Let CartShelf control dimming and sleep"
INGAME = "In-game menu (tap MENU in a game)"
CONTINUE = "Continue"


def applies(cfg, headless: bool) -> bool:
    """A Knulli handheld itself, started for real (not a PC, a phone, a dry run, the demo or a test's headless App)."""
    from . import game_memory
    from .config import on_device
    return (not headless and game_memory.handheld(cfg) and on_device() and not getattr(cfg, "dry_run", False)
            and not getattr(cfg, "demo", False))


def first_start(cfg, headless: bool) -> bool:
    """At the very top of App.__init__: a fresh data folder on the handheld is saved at once with all three choices Off and the page
    pending (nothing else may write config.json first). True when this is that first start."""
    if not applies(cfg, headless) or (Path(cfg.data_dir) / "config.json").exists():
        return False
    from .config import save_setting
    for key, value in (("sleep_control", False), ("ingame_menu", False), ("welcome", "pending")):
        save_setting(cfg, key, value)
    log.info("first start on this handheld: Knulli's files are left as they are until a choice on the welcome page is On")
    return True


def pending(app) -> bool:
    return getattr(app.cfg, "welcome", "") == "pending"


def page(app):
    """The page itself (menus.Menu, form): three toggles, then Continue."""
    from . import knulli_saver
    from .device import boot_enabled
    from .ingame import setting as ingame
    from .menus import Item, Menu, boot_script_installed, power_on
    cfg = app.cfg
    ig = ingame.item(app)                                   # its own setter: save + RetroArch's line in knulli.conf (one writer)
    ig.label = INGAME
    items = [
        Item(POWER_ON, "toggle", get=lambda: boot_script_installed() and boot_enabled(cfg.data_dir), set=lambda v: power_on(app, v),
             help="Turn on the handheld straight into CartShelf. Off: you start CartShelf from Ports."),
        Item(SLEEP, "toggle", get=lambda: getattr(cfg, "sleep_control", True) is not False, set=lambda v: knulli_saver.set_control(app, v),
             help="CartShelf's Screensaver and Sleep after settings, instead of Knulli's battery saver."),
        ig,
        Item(CONTINUE, action=lambda: finish(app), help=f"{NOTE} {UPDATES}" if UPDATES else NOTE),
    ]
    menu = Menu(TITLE, items, form=True, sel=len(items) - 1)

    def keys(a):
        if a in ("b", "start"):                            # Continue too (owner's OK): never a dead end
            finish(app)
            return "select"
        return None
    menu.on_press = keys
    return menu


def finish(app) -> None:
    from .config import save_setting
    save_setting(app.cfg, "welcome", "done")
    app.menu = None
    log.info("welcome page done: power-on %s, dimming and sleep %s, in-game menu %s",
             *("on" if v else "off" for v in (_power_on(app), getattr(app.cfg, "sleep_control", True), getattr(app.cfg, "ingame_menu", True))))


def _power_on(app) -> bool:
    from .device import boot_enabled
    from .menus import boot_script_installed
    try:
        return bool(boot_script_installed() and boot_enabled(app.cfg.data_dir))
    except OSError:
        return False
