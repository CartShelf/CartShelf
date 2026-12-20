"""File sharing on the handheld (owner, 2026-12-15): one row on Controls & Wi-Fi for Knulli's own Samba service, so a PC on the same Wi-Fi
can open the device's /userdata folder as \\\\<IP>\\share (Knulli's standard log-in: root / linux). Off until the user turns it on.
The row is Off / On (owner, 2026-12-15). Turning it on asks first on CartShelf's own question page (menu_look.draw_question, as
menus.ask_first): Cancel (chosen), how long (Left / Right: 30 min default, 1 hour, 2 hours, 4 hours, Never off; owner: an auto-off, or never),
Turn on; because anyone on that Wi-Fi can then open, change or delete every file. Off is at once. CartShelf only runs Knulli's service
commands; it never reads or changes the log-in.

Knulli: `knulli-services enable / disable samba` edit system.services in knulli.conf (what starts with the device), `start / stop samba` act
at once; no "status", so pidof smbd is asked. Read on SP 1 (2026-12-15, read only): system.services held only ssh services, Knulli listed
samba as off, nothing listened on 445; the commented system.samba.enabled=0 line is not what turns it off; share "share" = /userdata,
guests refused (root / linux). SP 4 (2026-12-15, 0.9.7): 445 and 139 open and close, knulli.conf as before, Explorer opens the share.
Never off = enable + start (on after a restart too). A time = start only, NOT in the start-up list (a restart ends it as well), plus a
detached `sleep; stop` (_start_timer) that outlives CartShelf, which closes for some games. Its token in <data>/file_sharing_off has to
still match, so a newer choice leaves an older timer with nothing to do. A timer found past its time (slept through) is ended when the row
is read. system.services also holds ssh and any other service: whatever was in it before stays in it (put back if a command dropped something).
"""
from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)
COMMAND = "/usr/bin/knulli-services"
SMBD = ("/usr/sbin/smbd", "/usr/bin/smbd", "/usr/share/knulli/services/samba", "/usr/share/batocera/services/samba")   # any one
NAME, DAEMON, KEY, WAIT = "samba", "smbd", "system.services", 25
LABEL = "File sharing"
USER, PASSWORD = "root", "linux"                    # Knulli's standard log-in (the same on every device)
OPTIONS = [("30", "30 min"), ("60", "1 hour"), ("120", "2 hours"), ("240", "4 hours"), ("never", "Never off")]
TIMER = "file_sharing_off"                          # in the data folder while a timer runs: "<minutes> <off at, epoch s> <token>"


def here(app) -> bool:
    """A live handheld whose Knulli has the service command and Samba (its smbd or its service file)."""
    from .menus import on_device
    return on_device() and app.device.live and Path(COMMAND).is_file() and any(Path(p).is_file() for p in SMBD)


def services(app) -> list:
    return app.device.conf.get(KEY).split()


AHEAD_S = 2.0          # a look_ahead answer stands this long (the START menu's warm-up builds its rows right after it)
_AHEAD = [0.0, None]   # [when, running or None]


def running(app) -> bool:
    if _AHEAD[1] is not None and time.monotonic() - _AHEAD[0] < AHEAD_S:
        return _AHEAD[1]
    return _pidof(app)


def _pidof(app) -> bool:
    return bool((app.device.run("pidof", DAEMON) or "").split())


def look_ahead(app) -> None:
    """On a thread (ui.Renderer.warm_menu_steps): whether Samba runs, for the next AHEAD_S s, so building the START menu on
    the main thread runs no program (SP 4 2026-12-19: pidof in a 300 ms still frame). Never used by turn()."""
    _AHEAD[:] = [time.monotonic(), _pidof(app)]


def is_on(app) -> bool:
    return NAME in services(app) or running(app)


def address(app) -> str:
    ip = app.device.ip_address()
    return f"\\\\{ip}\\share" if ip[:1].isdigit() else ""


def drop_address(app) -> str:
    """Where friends drop games (drop_sort.py): its own share when samba_drop set it up, else the folder in "share"."""
    from . import drop_sort, samba_drop
    ip = app.device.ip_address()
    ip = ip if ip[:1].isdigit() else "<this device's IP>"
    own = samba_drop.ready() or (not running(app) and samba_drop.worked_before(app.cfg.data_dir))
    return f"\\\\{ip}\\{samba_drop.SHARE}" if own else f"\\\\{ip}\\share\\{drop_sort.FOLDER}"


def label(want: str) -> str:
    return dict(OPTIONS).get(want, want)


# -- the timer -------------------------------------------------------------------------------------------------------------

def _timer(app) -> Path:
    return Path(app.cfg.data_dir) / TIMER


def timer(app):
    """(minutes, off at) of the running timer, or None."""
    try:
        mins, at, _token = _timer(app).read_text(encoding="utf-8").split()
        return int(mins), float(at)
    except (OSError, ValueError):
        return None


def _clear_timer(app) -> None:
    try:
        _timer(app).unlink()
    except OSError:
        pass


def _start_timer(app, minutes: int) -> None:
    token = f"{time.time_ns():x}"
    f = _timer(app)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"{minutes} {time.time() + minutes * 60:.0f} {token}\n", encoding="utf-8")
    script = (f'sleep {minutes * 60}; set -- $(cat "$0" 2>/dev/null); [ "$3" = "{token}" ] || exit 0; '
              f'{COMMAND} stop {NAME}; {COMMAND} disable {NAME}; rm -f "$0"')
    subprocess.Popen(["/bin/sh", "-c", script, str(f)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)


def until(app) -> str:
    """ "until 17:28" / "until 5:28 PM" for a running timer, else ""."""
    t = timer(app)
    if t is None:
        return ""
    lt = time.localtime(t[1])
    if getattr(app.cfg, "clock_24h", True):
        return f"until {lt.tm_hour}:{lt.tm_min:02d}"
    return f"until {(lt.tm_hour - 1) % 12 + 1}:{lt.tm_min:02d} {'AM' if lt.tm_hour < 12 else 'PM'}"


# -- on / off ----------------------------------------------------------------------------------------------------------------

def mode(app) -> str:
    """What the row shows: "off", "never" (on, also after a restart) or the minutes of the running timer."""
    if not is_on(app):
        if timer(app) is not None:
            _clear_timer(app)                        # ended by its timer or a restart: nothing left to say
        return "off"
    t = timer(app)
    if NAME in services(app) or t is None:
        return "never"                               # also: started some other way, with no timer of ours
    if t[1] <= time.time():                          # its time has passed (the device slept through it): off now
        return "off" if turn(app, "off") else "never"
    return str(t[0])


def _keep(app, before: list) -> None:
    """Nothing else may leave the list of what starts with the device (SSH is in it)."""
    now = services(app)
    lost = [s for s in before if s != NAME and s not in now]
    if lost:
        log.warning("%s: %s was dropped, put back", KEY, " ".join(lost))
        app.device.conf.set(KEY, " ".join(now + lost))


def turn(app, want) -> bool:
    """On a thread. `want`: "off", "never" or minutes as a string (True = never, False = off). True = it is as asked."""
    want = {True: "never", False: "off"}.get(want, want)
    _AHEAD[1] = None                                  # (what it is now, from here on: never an answer from before)
    before, dev = services(app), app.device
    try:
        _clear_timer(app)                            # any older timer: nothing to do now
        if want == "off":
            dev.run(COMMAND, "stop", NAME, timeout=WAIT)
            dev.run(COMMAND, "disable", NAME, timeout=WAIT)
        else:
            if want == "never":
                dev.run(COMMAND, "enable", NAME, timeout=WAIT)
            elif NAME in services(app):              # a time: out of the start-up list, so a restart ends it too
                dev.run(COMMAND, "disable", NAME, timeout=WAIT)
            if not running(app):
                dev.run(COMMAND, "start", NAME, timeout=WAIT)
            if not running(app):                     # it doesn't start: not at the next start either
                if NAME in services(app):
                    dev.run(COMMAND, "disable", NAME, timeout=WAIT)
            elif want != "never":
                _start_timer(app, int(want))
            if running(app):                         # the drop folder as a share of its own (samba_drop.py)
                from . import drop_sort, samba_drop
                samba_drop.apply(app.cfg.data_dir, drop_sort.folder_for(app.cfg))
    finally:
        _keep(app, before)
    if want == "off":
        return not is_on(app)
    return running(app) and (NAME in services(app)) == (want == "never")


def help_line(app) -> str:
    m = mode(app)
    if m == "off":
        return "Copy games from a PC or phone into Drop games here. Only on Wi-Fi you trust, never public Wi-Fi."
    when = "on until you turn it off" if m == "never" else f"on {until(app)}"
    return f"Drop games in {drop_address(app)}, user {USER}, password {PASSWORD}, {when}. Never on public Wi-Fi."


def _refresh(app) -> None:
    from .menus import Menu
    menu = app.menu
    if isinstance(menu, Menu):
        for it in menu.items:
            if it.label == LABEL:
                it.help = help_line(app)
        menu.load()


def change(app, want: str) -> None:
    def done(ok):
        _refresh(app)
        app.renderer._backdrop = None
        if not ok:
            app.notify("File sharing couldn't be turned off" if want == "off" else "File sharing didn't start", 6)
        elif want == "off":
            app.notify("File sharing is off", 6)
        else:
            app.notify(f"File sharing is on: {drop_address(app)}" + ("" if want == "never" else f", {until(app)}"), 6)
    app.background("Turning file sharing off..." if want == "off" else "Turning file sharing on...", lambda: turn(app, want), done)


def switch(app, on) -> None:
    if on and not is_on(app):
        ask(app)                                     # the question first, with how long
    elif not on and is_on(app):
        change(app, "off")


def items(app) -> list:
    """The row for Controls & Wi-Fi, on a handheld that has it (else none)."""
    from .menus import Item
    if not here(app):
        return []
    return [Item(LABEL, "toggle", get=lambda: is_on(app), set=lambda v: switch(app, v), help=help_line(app))]


# -- the question (CartShelf's own look: menu_look.draw_question) -----------------------------------------------------------

def lines(app) -> list:
    from . import device_name                         # the name on Wi-Fi (Controls & Wi-Fi > Network renames it, 2026-12-16)
    return [f"This device is {device_name.current(app)} on Wi-Fi. Drop games in {drop_address(app)} ({USER} / {PASSWORD}) "
            "from a PC or phone: they sort themselves.",
            "Only on Wi-Fi you trust, never public Wi-Fi: anyone on it can reach your files."]


def _how_long_help(want: str) -> str:
    return ("It stays on, also after a restart, until you turn it off." if want == "never" else
            f"It turns off by itself after {label(want)}, or at a restart.")


def ask(app) -> None:
    from . import motion
    from .menus import Item, Menu
    parent = app.menu

    def cancel():
        app.menu = page.parent

    def go():
        app.menu = page.parent
        change(app, page.items[1].value)

    def pick(v):
        page.items[1].help = _how_long_help(v)
    page = Menu("Turn on file sharing?", [
        Item("Cancel", action=cancel, help="Nothing happens."),
        Item("Turn off after", "choice", options=list(OPTIONS), set=pick, value="30", help=_how_long_help("30")),
        Item("Turn on", action=go, help="Only on Wi-Fi you trust: anyone on it can reach your files.")],
        paragraph=tuple(lines(app)), question=motion.now() or 1e-9)
    if parent is not None:
        parent.load()                                # the row says Off until it is on (Cancel leaves it so)
    page.parent = parent
    app.menu = page                                  # not open_submenu: its load() would empty the time (no get)
