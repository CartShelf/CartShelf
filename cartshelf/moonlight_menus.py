"""START > Accounts > Moonlight streaming: the setup page, and the job that keeps the PC's games list fresh
(2026-11-22; new file, the UI session wires it in: see the hook note in the notes folder). Logic is moonlight.py.

The page (6 rows): Host PC (text: the PC's IP address or name) / Pair with PC (shows a 4-digit PIN to type in
Sunshine's web page, PIN tab) / Test connection (asks the PC for its games, saves them) / Stream quality /
Bitrate / Remove Moonlight. Under the rows a status card (draw_extra): the PIN while pairing, else "Paired with
<host> - 6 games - checked 2 min ago" or what went wrong.

The shelf: appears (App.systems + App.sources + the library) the moment pairing succeeds or the games list is
read; goes the moment "Remove Moonlight" is used or the host changes (then it needs a new pairing). `apply(app)` does
that swap without a ROM rescan, and registers moonlight.source in App.sources so a later rescan keeps the games.

App hooks (all optional and safe to call unconditionally; nothing happens until Moonlight is set up):
  startup(app)     in App.__init__ after systems / sources are chosen, BEFORE the library cache is read
  start(app)       after a library load / rescan: a background refresh of the games list when it is old
  poll(app, menu)  once a frame (or a second) while a menu is open: finishes pairing, redraws the PIN
  cancel(app)      before a game starts (stops a pairing that is still waiting)
Handheld only (the PC build has no Moonlight client; every hook returns at once there).
"""
from __future__ import annotations

import logging
import subprocess
import threading
import time
from pathlib import Path

from . import moonlight
from .menus import Item, Menu, ask_first, pc_build, submenu

log = logging.getLogger(__name__)

HOST_HELP = "The PC's IP address (or name) on your Wi-Fi. Give the PC a fixed address in your router."
PAIR_HELP = "Shows a 4-digit PIN. Type it in Sunshine's web page on the PC (PIN tab)."
TEST_HELP = "Asks the PC for its games and puts them on the Moonlight shelf."
QUALITY_HELP = "This handheld decodes video in software: 30 fps is smooth, 60 fps may stutter."
BITRATE_HELP = "Lower if the picture breaks up on weak Wi-Fi; higher looks sharper. Auto follows the quality."
REMOVE_HELP = "Forgets this PC and hides the shelf. Remove the client in Sunshine too if you like."
QUIT_HELP = "Leave a stream with Start + Select + L1 + R1."


# -- the job owner ---------------------------------------------------------------------------------------------

class RefreshJob(threading.Thread):
    """`moonlight list` on a thread: reads the PC's games, saves them to the cache. `ok` / `text` / `apps` after."""

    def __init__(self, data_dir, runner=moonlight.real_runner):
        super().__init__(name="moonlight-list", daemon=True)
        self.data_dir, self.runner = Path(data_dir), runner
        self.done = False
        self.ok = False
        self.apps: list = []
        self.text = ""
        self.handled = False

    def run(self) -> None:
        try:
            settings = moonlight.load(self.data_dir)
            ok, result = moonlight.list_apps(self.data_dir, settings, runner=self.runner)
            self.ok = ok
            if ok:
                self.apps = result
                moonlight.save_apps(self.data_dir, settings["host"], result)
            else:
                self.text = result
        except Exception:  # noqa: BLE001 - a thread must never die loudly
            log.exception("moonlight list failed")
            self.text = "Couldn't read the PC's games"
        self.done = True


class Controller:
    """One per data folder: the running pairing and refresh, and the last message the status card shows."""

    def __init__(self, data_dir, runner=moonlight.real_runner, popen=subprocess.Popen):
        self.data_dir = Path(data_dir)
        self.runner, self.popen = runner, popen
        self.pairing: moonlight.Pairing | None = None
        self.pairing_handled = True
        self.job: RefreshJob | None = None
        self.last: dict = {}            # {"state": "ok" | "error" | "checking", "message": str}
        self.manual_refresh = False     # the user asked (Test connection): failures are said out loud

    @property
    def refreshing(self) -> bool:
        return self.job is not None and not self.job.done

    @property
    def pairing_busy(self) -> bool:
        return self.pairing is not None and not self.pairing.done


_controllers: dict = {}


def controller(app) -> Controller:
    own = getattr(app, "moonlight", None)
    if isinstance(own, Controller):
        return own
    key = str(Path(app.cfg.data_dir).resolve())
    if key not in _controllers:
        _controllers[key] = Controller(app.cfg.data_dir)
    return _controllers[key]


def data_dir(app) -> Path:
    return Path(app.cfg.data_dir)


def _handheld(app) -> bool:
    return not pc_build(app)


# -- applying a change to the running app ------------------------------------------------------------------------

def _without(app) -> tuple:
    return tuple(s for s in app.systems if s.id != moonlight.MOONLIGHT_SYSTEM.id)


def apply(app) -> None:
    """Make the running app match the saved set-up: the shelf, the source for later rescans, the library.
    No ROM rescan; the games come from the cache file."""
    d = data_dir(app)
    moonlight.setup(app.cfg)
    app.systems = moonlight.visible_systems(_without(app), d)
    kept = tuple(s for s in app.sources if getattr(s, "__name__", "") != "moonlight_games")
    app.sources = kept + ((moonlight.source(d),) if moonlight.is_set_up(d) else ())
    found = moonlight.games(d)
    if found:
        app.library.update(found)
    else:
        app.library.pop(moonlight.MOONLIGHT_SYSTEM.id, None)
    app._library_changed()


def startup(app) -> bool:
    """App.__init__ hook: register the shelf when Moonlight is set up (so the quick-start cache reads its games and
    the first scan includes them). Does nothing on the PC build or when nothing is paired."""
    if not _handheld(app) or not moonlight.setup(app.cfg):
        return False
    d = data_dir(app)
    app.systems = moonlight.visible_systems(_without(app), d)
    app.sources = tuple(app.sources) + (moonlight.source(d),)
    return True


def start(app, force: bool = False) -> bool:
    """Background refresh of the games list: when set up, a client exists, and the list is old (or `force`).
    Returns True when a job started. Never blocks, never raises."""
    try:
        if not _handheld(app) or not moonlight.is_set_up(data_dir(app)):
            return False
        ctl = controller(app)
        if ctl.refreshing or not (force or moonlight.stale(data_dir(app))):
            return False
        if not moonlight.find_client(moonlight.load(data_dir(app))):
            return False
        ctl.job = RefreshJob(data_dir(app), ctl.runner)
        ctl.job.start()
        return True
    except Exception:  # noqa: BLE001
        log.exception("moonlight refresh not started")
        return False


def cancel(app) -> None:
    """Before a game starts: stop a pairing that is still waiting for its PIN."""
    if not _handheld(app):
        return
    ctl = controller(app)
    if ctl.pairing_busy:
        ctl.pairing.cancel()


def finish(app) -> None:
    """Finish what the threads have done (idempotent; called from poll and every time the card refreshes)."""
    ctl = controller(app)
    p = ctl.pairing
    if p is not None and p.done and not ctl.pairing_handled:
        ctl.pairing_handled = True
        if p.ok:
            moonlight.update(data_dir(app), paired=True)
            ctl.last = {"state": "ok", "message": "Paired! Reading the PC's games..."}
            app.notify("Paired with the PC", 3)
            ctl.manual_refresh = True
            start(app, force=True)
            apply(app)
        else:
            ctl.last = {"state": "error", "message": p.text or "Pairing failed"}
            app.notify(ctl.last["message"], 4)
    job = ctl.job
    if job is not None and job.done and not job.handled:
        job.handled = True
        if job.ok:
            ctl.last = {"state": "ok", "message": f"{len(job.apps)} game{'s' if len(job.apps) != 1 else ''} on the PC"}
            if ctl.manual_refresh:
                app.notify(ctl.last["message"], 3)
            apply(app)
        else:
            ctl.last = {"state": "error", "message": job.text}
            if ctl.manual_refresh:
                app.notify(job.text, 4)
        ctl.manual_refresh = False


# -- the page -----------------------------------------------------------------------------------------------------------

def _ago(seconds) -> str:
    seconds = max(0, int(seconds))
    if seconds < 90:
        return "just now"
    if seconds < 90 * 60:
        return f"{seconds // 60} min ago"
    if seconds < 36 * 3600:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} days ago"


def status_info(app) -> dict:
    """What the status card shows, read when the page opens and after each action."""
    ctl = controller(app)
    d = data_dir(app)
    s = moonlight.load(d)
    info = {"host": s["host"], "paired": s["paired"], "client": bool(moonlight.find_client(s)),
            "last": dict(ctl.last)}
    p = ctl.pairing
    if ctl.pairing_busy:
        info["pin"] = p.pin
        info["pairing"] = True
    if s["paired"]:
        cached = moonlight.load_apps(d)
        info["games"] = len(cached["apps"])
        if cached["time"]:
            info["checked"] = _ago(time.time() - cached["time"])
    if ctl.refreshing:
        info["busy"] = "Reading the PC's games..."
    return info


def _refresh(app, menu: Menu) -> None:
    finish(app)
    menu.ml_status = status_info(app)


def _host_item(app, ref: list) -> Item:
    def put(value):
        host = moonlight.clean_host(value)
        if value.strip() and not host:
            app.notify("That isn't an address (use the PC's IP like 192.168.1.50)", 3)
            return
        old = moonlight.load(data_dir(app))
        if host != old["host"]:                      # another PC needs its own pairing
            moonlight.update(data_dir(app), host=host, paired=False)
            apply(app)
        if ref:
            _refresh(app, ref[0])
    return Item("Host PC", "text", help=HOST_HELP, get=lambda: moonlight.load(data_dir(app))["host"], set=put)


def _pair(app, menu: Menu) -> None:
    ctl = controller(app)
    s = moonlight.load(data_dir(app))
    client = moonlight.find_client(s)
    if not s["host"]:
        app.notify("Enter the PC's address first (Host PC)", 3)
        return
    if not client:
        app.notify(moonlight.explain(-1, ""), 3)
        return
    if ctl.pairing_busy:
        ctl.pairing.cancel()
    ctl.pairing = moonlight.Pairing(data_dir(app), s["host"], client, popen=ctl.popen)
    ctl.pairing_handled = False
    ctl.last = {"state": "checking", "message": "Asking the PC..."}
    ctl.pairing.start()
    app.notify("Type the PIN in Sunshine's web page (PIN tab)", 4)
    _refresh(app, menu)


def _test(app, menu: Menu) -> None:
    ctl = controller(app)
    s = moonlight.load(data_dir(app))
    if not s["host"]:
        app.notify("Enter the PC's address first (Host PC)", 3)
        return
    if not s["paired"]:
        app.notify("Pair with the PC first", 3)
        return
    if not moonlight.find_client(s):
        app.notify(moonlight.explain(-1, ""), 3)
        return
    ctl.manual_refresh = True
    if not ctl.refreshing:
        ctl.job = RefreshJob(data_dir(app), ctl.runner)
        ctl.job.start()
    ctl.last = {"state": "checking", "message": "Asking the PC..."}
    _refresh(app, menu)


def _remove(app, menu: Menu) -> None:
    ctl = controller(app)
    if ctl.pairing_busy:
        ctl.pairing.cancel()
    moonlight.forget(data_dir(app))
    ctl.last = {}
    apply(app)
    app.notify("Moonlight removed", 3)
    _refresh(app, menu)


def _quality_item(app, ref: list) -> Item:
    options = [(k, v[0]) for k, v in moonlight.QUALITY.items()]

    def put(value):
        moonlight.update(data_dir(app), quality=value)
    return Item("Stream quality", "choice", options=options, help=QUALITY_HELP,
                get=lambda: moonlight.load(data_dir(app))["quality"], set=put)


def _bitrate_item(app, ref: list) -> Item:
    options = [("0", "Auto")] + [(str(n), f"{n} Mbps") for n in moonlight.BITRATES]

    def put(value):
        moonlight.update(data_dir(app), bitrate=int(value))
    return Item("Bitrate", "choice", options=options, help=BITRATE_HELP,
                get=lambda: str(moonlight.load(data_dir(app))["bitrate"]), set=put)


def page(app) -> Menu:
    ref: list = []
    items = [_host_item(app, ref)]
    menu = Menu("Moonlight", items)
    # dim and passed over until the PC's address is in (owner's pick A, 2026-11-30, inner-menus review item 10): they looked ready and only
    # said "Enter the PC's address first" when pressed. The card under the rows lists the steps.
    no_host = lambda: not (getattr(menu, "ml_status", None) or {}).get("host")    # noqa: E731 - read with the card (page open, each action)
    items.append(Item("Pair with PC", "action", help=PAIR_HELP, action=lambda: _pair(app, menu), off=no_host))
    items.append(Item("Test connection", "action", help=TEST_HELP, action=lambda: _test(app, menu), off=no_host))
    items.append(_quality_item(app, ref))
    items.append(_bitrate_item(app, ref))
    def remove():
        app.menu = menu                                  # its page again
        _remove(app, menu)
    items.append(submenu("Remove Moonlight", lambda: ask_first(app, "Remove Moonlight?", ["Forgets this PC and hides the shelf.", "You would have to pair again."],
                                                               "Remove Moonlight", remove), REMOVE_HELP))
    ref.append(menu)
    menu.ml_page = True
    _refresh(app, menu)
    return menu


def poll(app, menu) -> None:
    """Once a frame while the page is open: finishes a pairing, shows the PIN as soon as it arrives."""
    if not getattr(menu, "ml_page", False):
        return
    ctl = controller(app)
    busy = ctl.pairing_busy or ctl.refreshing or (ctl.pairing is not None and not ctl.pairing_handled) \
        or (ctl.job is not None and not ctl.job.handled)
    if busy:
        now = time.monotonic()
        if now - getattr(menu, "_ml_polled", 0.0) >= 0.5:
            menu._ml_polled = now
            _refresh(app, menu)


# -- drawing (the status card under the rows) ------------------------------------------------------------------------------

PANEL_TOP = 300          # handheld units: under 6 rows, above the help line
PANEL_H = 84


def card_lines(info: dict) -> tuple:
    """(headline, detail, colour name) for the status card; pure text, tested without pygame."""
    last = info.get("last") or {}
    if info.get("pairing"):
        pin = info.get("pin") or "..."
        return (f"PIN  {pin}", f"Type it in Sunshine's web page on the PC (PIN tab), at https://{info.get('host') or 'PC'}:47990",
                "pin")
    if info.get("busy"):
        return (info["busy"], "", "info")
    if not info.get("client"):
        return ("Moonlight isn't installed on this device", "Knulli normally includes it.", "bad")
    if not info.get("host"):
        return ("Not set up", "1 Enter the PC's address   2 Pair   3 Type the PIN in Sunshine", "info")
    if not info.get("paired"):
        text = last.get("message") if last.get("state") == "error" else "Not paired yet: choose Pair with PC"
        return (text, "Sunshine must be running on the PC, on the same Wi-Fi.", "bad" if last.get("state") == "error" else "info")
    head = f"Paired with {info['host']}"
    if info.get("games") is not None:
        head += f"  -  {info['games']} game{'s' if info['games'] != 1 else ''}"
    if info.get("checked"):
        head += f"  -  checked {info['checked']}"
    if last.get("state") == "error":
        return (head, last.get("message", ""), "bad")
    return (head, QUIT_HELP, "ok")


def draw_extra(c, menu) -> None:
    """Call after menu_look.draw(c, menu): draws the status card on the Moonlight page, else nothing."""
    if not getattr(menu, "ml_page", False):
        return
    import pygame
    from . import art
    from .menu_look import ROW_PITCH, ROW_TOP
    from .scale import px as Px
    rows = len(menu.items)
    top = min(PANEL_TOP, ROW_TOP + (rows - 1) * ROW_PITCH + ROW_PITCH // 2 + 18)
    rect = pygame.Rect(Px(40), Px(top), c.get_width() - Px(80), Px(PANEL_H))
    pygame.draw.rect(c, (24, 26, 36), rect, border_radius=Px(10))
    pygame.draw.rect(c, (60, 62, 72), rect, 1, border_radius=Px(10))
    head, detail, tone = card_lines(getattr(menu, "ml_status", {}) or {})
    colours = {"ok": (140, 220, 150), "bad": (240, 150, 140), "pin": (250, 214, 110), "info": (220, 222, 230)}
    size = 34 if tone == "pin" else 16
    c.blit(art.text(Px(size), head, colours[tone]), (rect.x + Px(16), rect.y + Px(8)))
    if detail:
        c.blit(art.text(Px(14), detail, (190, 192, 200)), (rect.x + Px(16), rect.y + rect.h - Px(30)))
