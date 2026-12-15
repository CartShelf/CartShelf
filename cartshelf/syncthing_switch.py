"""The handheld's switch for Knulli's own Syncthing service (owner's OK of the mock-up, 2026-11-23): Share saves > Syncthing, on a device that
has it. Off until the user turns it on, and it asks first (the page opens on Cancel). CartShelf only runs Knulli's service commands; it never
opens Syncthing's folder (device ids, keys, log-in) and talks to nothing.

Knulli (looked up on the SP, 2026-11-23, read only): `knulli-services enable / disable NAME` edit system.services in knulli.conf (what starts
with the device), `start / stop NAME` act at once; the service has no "status", so pidof is asked. As shipped its web page listens on every
address (port 8384) without a log-in, which is what the question page says.
system.services also holds ssh and any other service: whatever was in it before stays in it (put back if a command dropped something).
"""
from __future__ import annotations

import logging
from pathlib import Path

import pygame

from . import menu_look as ml
from . import pointer
from .art import font, text
from .scale import px as P

log = logging.getLogger(__name__)
COMMAND = "/usr/bin/knulli-services"
NEEDS = (COMMAND, "/usr/bin/syncthing", "/usr/share/knulli/services/syncthing")
NAME, KEY, PORT, WAIT = "syncthing", "system.services", 8384, 25
TITLE = "Syncthing"
AMBER, GROUND = (240, 168, 48), (18, 18, 24)
ASK = (("It starts now, and every time the device starts.", ml.CREAM),
       ("Until you set a user name and password on its web page, anyone on this Wi-Fi can open that page and change what is shared. "
        "Do that first, and only use it at home.", AMBER),
       ("Share the saves folder only (/userdata/saves), never all your ROMs: that can block the card for hours.", ml.CREAM),
       ("Make a backup of your saves first: a save deleted on one device is deleted on all.", ml.CREAM),
       ("It uses Wi-Fi and some battery while it is on.", ml.GREY),
       ("CartShelf only switches it on and off. It never sees your devices, your log-in or any key.", ml.GREY))


def here(app) -> bool:
    """A live handheld whose Knulli has the service."""
    from .menus import on_device
    return on_device() and app.device.live and all(Path(p).is_file() for p in NEEDS)


def services(app) -> list:
    return app.device.conf.get(KEY).split()


def running(app) -> bool:
    return bool((app.device.run("pidof", NAME) or "").split())


def is_on(app) -> bool:
    return NAME in services(app) or running(app)


def _keep(app, before: list) -> None:
    """Nothing else may leave the list of what starts with the device (SSH is in it)."""
    now = services(app)
    lost = [s for s in before if s != NAME and s not in now]
    if lost:
        log.warning("%s: %s was dropped, put back", KEY, " ".join(lost))
        app.device.conf.set(KEY, " ".join(now + lost))


def turn(app, on: bool) -> bool:
    """On a thread. True = it is as asked."""
    before, dev = services(app), app.device
    try:
        if on:
            dev.run(COMMAND, "enable", NAME, timeout=WAIT)
            dev.run(COMMAND, "start", NAME, timeout=WAIT)
            if not running(app):                     # it doesn't start: not at the next start either
                dev.run(COMMAND, "disable", NAME, timeout=WAIT)
        else:
            dev.run(COMMAND, "stop", NAME, timeout=WAIT)
            dev.run(COMMAND, "disable", NAME, timeout=WAIT)
    finally:
        _keep(app, before)
    return (NAME in services(app) and running(app)) if on else not is_on(app)


def change(app, on: bool) -> None:
    def done(ok):
        from .menus import Menu
        if isinstance(app.menu, Menu) and app.menu.title == TITLE:
            app.menu.load()
        app.renderer._backdrop = None
        app.notify(("Syncthing is on" if on else "Syncthing is off") if ok else
                   ("Syncthing didn't start" if on else "Syncthing couldn't be turned off"), 5)
    app.background("Turning Syncthing on..." if on else "Turning Syncthing off...", lambda: turn(app, on), done)


def switch(app, on) -> None:
    if on and not is_on(app):
        ask(app)
    elif not on and is_on(app):
        change(app, False)


def menu(app, steps):
    """Share saves > Syncthing on the device. `steps`: builds its page of steps."""
    from .menus import Item, Menu, info, submenu

    def address():
        if not is_on(app):
            return "when it is on"
        ip = app.device.ip_address()
        return f"http://{ip}:{PORT}" if ip[:1].isdigit() else ip
    return Menu(TITLE, [
        Item("Syncthing", "toggle", get=lambda: is_on(app), set=lambda v: switch(app, v),
             help="Knulli's own file sharing: on now and after every restart, until you turn it off. Uses Wi-Fi and some battery."),
        info("Web page", address), info("Share only", lambda: "/userdata/saves"), info("Log-in", lambda: "set it on that page first"),
        submenu("How to set it up", steps, "The steps, one by one.")])


# -- the question ----------------------------------------------------------------------------------------------------------

def ask(app) -> None:
    sel = [0]                                        # 0 = Cancel

    def draw(c):
        pointer._hits.clear()                        # only this page's places
        pointer._shown.clear()
        w, h = c.get_size()
        c.fill(GROUND)
        pygame.draw.rect(c, AMBER, (0, 0, w, P(6)))
        pointer.hit((0, 0, w, h), "panel")
        x, wide, y = P(40), w - P(80), P(24)
        t = text(P(24), "Turn on Syncthing?", ml.CREAM)
        c.blit(t, (x, y))
        y += t.get_height() + P(8)
        for words, colour in ASK:
            for ln in ml.wrap(words, font(P(16)), wide, 4):
                s = text(P(16), ln, colour)
                c.blit(s, (x, y))
                y += s.get_height() + P(2)
            y += P(7)
        for k, label in enumerate(("Cancel", "Turn on")):
            r = pygame.Rect(x + k * P(220), h - P(90), P(200), P(34))
            pygame.draw.rect(c, ml.CREAM if sel[0] == k else (46, 46, 56), r, border_radius=P(8))
            s = text(P(15), label, ml.INK if sel[0] == k else ml.CREAM)
            c.blit(s, s.get_rect(center=r.center))
            pointer.hit(r, "action", "b" if k == 0 else "right")
        ml.hints(c, [("B", "Cancel"), ("A", "Turn on" if sel[0] else "Cancel")])

    def action(a):
        if a in ("left", "right"):
            sel[0] = 1 if a == "right" else 0
            return "stay"
        if a == "a" and sel[0] == 1:
            change(app, True)
            return "close"
        return "close" if a in ("a", "b", "start") else "stay"
    app.open_page(draw, action)
