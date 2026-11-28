"""PC: a button set-up per controller, and the question when one that nobody knows is pressed (owner, 2026-11-23: an 8BitDo Pro 3 over
Bluetooth that SDL has no layout for did nothing, and nothing said why).

A controller is known by its SDL GUID (its kind, not its serial number). Its set-up is kept in <data_dir>/pads.json, beside the one old set-up
for all (state.json "joy_map"), which stays as it is: it still serves every pad without one of its own. A pad SDL knows keeps the standard
layout unless the user set it up; setting up one pad never changes another.

The question: the first button or hat press (never an axis: wheels and throttles rest anywhere) of a pad with no layout at all, when nothing
else is open. Its buttons mean nothing yet, so holding any of them for HOLD seconds is "Set it up"; a mouse, Enter or Esc work too.
"Not now" = until CartShelf starts again.
"""
from __future__ import annotations

import json
import logging
import time

import pygame

log = logging.getLogger(__name__)
NAME = "pads.json"
HOLD = 2.0
# Layouts SDL doesn't have, recorded by CartShelf's own set-up with the real controller (nothing copied, nothing guessed): GUID without its
# name checksum (bytes 2-3) -> its buttons by the letters printed on it. Windows' numbers: the PC build only.
KNOWN = {
    # 8BitDo Pro 3 over Bluetooth, not in X mode (owner, 2026-11-23; A is on the right)
    "03000000c82d00000960000000000000": {"h0:up": "up", "h0:down": "down", "h0:left": "left", "h0:right": "right", "b0": "a", "b1": "b", "b3": "x",
                                         "b4": "y", "b6": "l", "b7": "r", "b8": "l2", "b9": "r2", "b10": "select", "b11": "start"},
}
PRESSES = (pygame.JOYBUTTONDOWN, pygame.JOYHATMOTION)


class Pads:
    def __init__(self, data_dir):
        self.path = data_dir / NAME
        self.maps: dict = {}           # GUID -> {"name": ..., "map": {signature: action}}
        self.quiet: list = []          # GUIDs never to ask for
        self.later: set = set()        # ... this time
        self.held = None               # (instance id, since): a button of the asked-for pad
        self._load()

    def _load(self) -> None:
        from .. import safe_fs
        from ..inputs import ACTIONS
        try:
            raw = safe_fs.read_json(self.path, keeps=True)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            log.warning("%s not read: %s", NAME, exc)
            return
        if not isinstance(raw, dict):
            return
        pads = raw.get("pads")
        for guid, p in pads.items() if isinstance(pads, dict) else ():
            m = p.get("map") if isinstance(p, dict) else None
            m = {k: v for k, v in m.items() if isinstance(k, str) and v in ACTIONS} if isinstance(m, dict) else {}
            if m:
                self.maps[guid] = {"name": str(p.get("name", ""))[:60], "map": m}
        self.quiet = [g for g in raw.get("quiet") or () if isinstance(g, str)] if isinstance(raw.get("quiet"), list) else []

    def save(self) -> None:
        from .. import safe_fs
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"pads": self.maps, "quiet": self.quiet}, indent=1), encoding="utf-8")
            safe_fs.replace(tmp, self.path)
        except OSError as exc:
            log.error("%s not saved: %s", NAME, exc)
            safe_fs.save_failed(self.path)

    def buttons(self, guid) -> dict | None:
        p = self.maps.get(guid)
        return p["map"] if p else None

    @staticmethod
    def known(guid) -> dict:
        """A layout CartShelf brings for this kind of controller, or {}."""
        return KNOWN.get(f"{guid[:4]}0000{guid[8:]}".lower(), {}) if isinstance(guid, str) else {}

    def put(self, guid: str, name: str, buttons: dict) -> None:
        self.maps[guid] = {"name": name[:60], "map": dict(buttons)}
        self.quiet = [g for g in self.quiet if g != guid]
        self.save()

    def forget(self) -> None:
        self.maps, self.quiet = {}, []
        self.save()


def of(app, event):
    """(GUID, name, instance id) of the pad an event comes from, or None."""
    i = getattr(event, "instance_id", None)
    p = app.input.ids.get(i)
    return (*p, i) if p else None


def look(app, event, now: float) -> bool:
    """One joystick event (App.step): True = it belongs to the question or begins it."""
    pads = app.pads
    if event.type == pygame.JOYBUTTONUP:
        if pads.held is not None and pads.held[0] == getattr(event, "instance_id", None):
            pads.held = None
        return False
    if event.type not in PRESSES or (event.type == pygame.JOYHATMOTION and event.value == (0, 0)):
        return False
    pad = of(app, event)
    if pad is None:
        return False
    guid, name, i = pad
    asked = getattr(app.menu, "new_pad", None)
    if asked is not None:
        if asked == guid and event.type == pygame.JOYBUTTONDOWN:
            pads.held = (i, now)
            return True
        return False
    if app.input.layout(i) is not None or guid in pads.quiet or guid in pads.later or not free(app):
        return False
    ask(app, guid, name)
    if event.type == pygame.JOYBUTTONDOWN:
        pads.held = (i, now)                             # the press that asked may just be held on
    return True


def free(app) -> bool:
    return (app.mode in ("home", "shelf") and app.pointer is not None and app.pointer._carousel(app) and app.scanning is None
            and not app.pending and app.playing_now() is False and not app.fx.active(app.t) and not app.kiosk.locked)


def tick(app, now: float) -> None:
    """Once a frame: the button is held long enough."""
    pads = app.pads
    if pads.held is None:
        return
    if getattr(app.menu, "new_pad", None) is None:
        pads.held = None
    elif now - pads.held[1] >= HOLD:
        pads.held = None
        set_up(app, app.menu.new_pad)


def name_of(app, guid) -> str:
    return next((n for g, n in app.input.ids.values() if g == guid), "")


def set_up(app, guid) -> None:
    app.menu = None
    app.start_wizard(guid)


def ask(app, guid: str, name: str) -> None:
    from ..menus import Item, Menu

    def later():
        app.pads.later.add(guid)

    def never():
        app.pads.quiet.append(guid)
        app.pads.save()
    menu = Menu("New controller", [
        Item("Set it up", action=lambda: set_up(app, guid), close=True,
             help="Hold any of its buttons for 2 seconds (or Enter, or a click): then press each button it asks for."),
        Item("Not now", action=later, close=True, help="CartShelf asks again when it starts the next time."),
        Item("Don't ask for this one", action=never, close=True,
             help="Controls > Set up controller is still there."),
    ], paragraph=(f"{name[:40] or 'Controller'}: not known yet.", "If it does nothing at all, Steam may be using it: close Steam, or turn off Steam Input for this controller.")).load()
    menu.new_pad = guid
    app.menu = menu
    app.renderer._backdrop = None
    app.sounds.play("open")
    log.info("a controller without a layout: asked")
