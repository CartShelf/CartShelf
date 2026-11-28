"""Share saves (owner's pick B, 2026-11-23): a list of the ways to have the same saves on several devices, each with its steps on one page.
Help only: CartShelf copies no saves itself and asks no server (the handheld's switch for Knulli's Syncthing: syncthing_switch.py). System > Backup & restore > Share saves (its last row).

A page of steps is an ordinary menu (menu.steps as the phone's folder steps, android/folder_help.py: a finger gets that page); with
`numbered` a pad / keyboard gets the numbers too (draw). Said only what was looked up on 2026-11-23: knulli.org/configure/syncthing,
docs.libretro.com/guides/retroarch-cloud-sync, github.com/rommapp (Argosy), 1Retro's own description, dolphin-emu.org
(controlling-global-user-directory). Not checked: RomM on Knulli. Guides disagree about RetroArch's folder on Android, hence "some".
"""
from __future__ import annotations

import pygame

from . import menu_look as ml
from . import syncthing_switch
from .art import font, text
from .scale import px as P

TITLE = "Share saves"
CARE = "Make a backup of your saves first: a save deleted on one device is deleted on all. Let them sync before you play on another one."


def ways(app) -> list:
    """(name, its line, the steps, a note)."""
    from .menus import android_build, pc_build
    if pc_build(app):
        first = ["Get Syncthing from syncthing.net, on this PC and on the other device.", "Open its page on each, and set a user name and password there."]
    elif android_build(app):
        first = ["Get a Syncthing app for Android: syncthing.net says which.", "Turn it on, here and on the other device."]
    else:
        first = ["Turn Syncthing on (Knulli has it built in), here and on the other device.",
                 "Open its web page on a PC, and set a user name and password there first."]
    where = "Share the folder /userdata/saves." if not (pc_build(app) or android_build(app)) else "Share your emulators' saves folder."
    return [("Syncthing", "Free, no cloud: your devices talk to each other.",
             first + ["Add the other device (both must be on, on the same network).", where + " Never all your ROMs: that can block a card for hours."],
             CARE),
            ("RetroArch Cloud Sync", "Free. Needs a WebDAV server of your own. RetroArch's games only.",
             ["In RetroArch: Settings, Saving, Cloud Sync: on.", "Cloud Sync Backend: WebDAV. Type your server's address, user and password there.",
              "The same on every device. Leave RetroArch's folder settings the same on all.", "Let it finish before you close RetroArch."],
             "Some Android versions of RetroArch are said not to have it. " + CARE),
            ("RomM", "Free. Your own server at home, with its own apps.",
             ["Set up a RomM server on a PC or NAS that stays on (romm.app).", "Android: its app Argosy. Handhelds: look at Grout.",
              "Pair the device there. Saves then go up and come down by themselves."],
             "Not checked: RomM on Knulli. " + CARE),
            ("1Retro", "A cloud service: a free tier, more for money.",
             ["Make an account on their website. CartShelf has no part in it.", "Their app watches your emulators' save folders and uploads what is new.",
              "Look at their list first: is your device and emulator on it?"],
             CARE)]


def menu(app):
    from .menus import Menu, submenu
    items = [submenu(name, lambda w=(name, line, steps, note): page(app, *w), line) for name, line, steps, note in ways(app)]
    if syncthing_switch.here(app):                   # the handheld's own switch, with the steps behind it
        steps = items[0].action
        items[0] = submenu(syncthing_switch.TITLE, lambda: syncthing_switch.menu(app, steps), items[0].help)
    items.append(submenu("Phones and private folders", lambda: page(app, "Phones and private folders", "Why a phone's saves can't always be shared.", [
        "Dolphin (newer versions) keeps its data in its own folder: Android lets no other app in, and it goes when Dolphin is removed.",
        "RetroArch: depends on the version. Look where its Saves folder is: Settings, Directory.",
        "A folder called Android/data/... is private. One like RetroArch/saves can be shared.",
        "Private: use the emulator's own sync or export."], ""), "Dolphin and some RetroArch versions."))
    return Menu(TITLE, items)


def page(app, title: str, intro: str, steps: list, note: str):
    from .menus import Item, Menu, info
    m = Menu(title, [info(f"{i + 1}.  {w}", lambda: "") for i, w in enumerate(steps)] + [Item("Got it", action=lambda: app.on_action("b"))], sel=len(steps))
    m.steps, m.numbered = (intro, list(steps), note), True
    return m


def draw(c, menu) -> None:
    """The page for a pad or a keyboard (menu_look.draw)."""
    menu.sel = len(menu.items) - 1               # A = Got it, whatever was pressed
    intro, steps, note = menu.steps
    ml.header(c, menu.title)
    x, wide = P(40), c.get_width() - P(80)
    y = P(84)
    for ln in ml.wrap(intro, font(P(16)), wide, 2):
        s = text(P(16), ln, ml.GREY)
        c.blit(s, (x, y))
        y += s.get_height() + P(2)
    y += P(10)
    for i, words in enumerate(steps):
        lines = [text(P(17), ln, ml.CREAM) for ln in ml.wrap(words, font(P(17)), wide - P(44), 3)]
        high = sum(s.get_height() + P(1) for s in lines)
        tall = max(P(30), high)
        mid = y + tall // 2
        pygame.draw.circle(c, ml.colour(i), (x + P(14), mid), P(14))
        n = text(P(16), str(i + 1), ml.INK)
        c.blit(n, n.get_rect(center=(x + P(14), mid)))
        yy = mid - high // 2
        for s in lines:
            c.blit(s, (x + P(44), yy))
            yy += s.get_height() + P(1)
        y += tall + P(10)
    if note:
        for ln in ml.wrap(note, font(P(14)), wide, 3):
            s = text(P(14), ln, (240, 168, 48))
            c.blit(s, (x, y + P(4)))
            y += s.get_height() + P(2)
    ml.hints(c, [("B", "Back")])
