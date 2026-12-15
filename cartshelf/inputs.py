"""Turns keyboard and gamepad events into actions.

Gamepad buttons are stored as signatures so any controller layout works:
  "b3"        button 3
  "h0:up"     hat 0 pressed up
  "a1:+"      axis 1 pushed positive
The first-run button setup screen records which signature is which action.
"""
from __future__ import annotations

import logging
import os

import pygame

log = logging.getLogger("cartshelf")
ACTIONS = ("up", "down", "left", "right", "a", "b", "x", "y",
           "l", "r", "l2", "r2", "select", "start", "menu")
DIRECTIONS = ("up", "down", "left", "right")

KEYMAP = {
    pygame.K_UP: "up", pygame.K_DOWN: "down",
    pygame.K_LEFT: "left", pygame.K_RIGHT: "right",
    pygame.K_RETURN: "a", pygame.K_z: "a",
    pygame.K_BACKSPACE: "b", pygame.K_ESCAPE: "b", pygame.K_x: "b",
    pygame.K_c: "x", pygame.K_v: "y",
    pygame.K_q: "l", pygame.K_PAGEUP: "l",
    pygame.K_w: "r", pygame.K_PAGEDOWN: "r",
    pygame.K_1: "l2", pygame.K_2: "r2",
    pygame.K_SPACE: "select",
    pygame.K_TAB: "start", pygame.K_m: "start",
    pygame.K_LSHIFT: "menu", pygame.K_RSHIFT: "menu",   # the RG SP's Menu / Function key
}

# Android (A12, Android session 2026-11-23): a TV remote has only the D-pad, OK, Back and sometimes Menu, and a phone
# has Back. SDL names Android's keys: DPAD_CENTER (the remote's OK) = SDLK_SELECT, BACK = SDLK_AC_BACK (the entry
# point traps it, so Back doesn't close the app), MENU = SDLK_MENU. Only on Android (Input(remote=...)): the handheld
# and the PC keep KEYMAP alone. OK held for HOLD_FOR_START s = START (a remote has no START), so OK's "a" fires
# when it is let go, not when it is pressed.
K_SELECT = getattr(pygame, "K_SELECT", 0x40000077)         # SDL_SCANCODE_SELECT (119) as a keycode
REMOTE_KEYS = {pygame.K_AC_BACK: "b", pygame.K_MENU: "start"}
OK_KEYS = (K_SELECT,)
HOLD_FOR_START = 0.6

AXIS_ON = 0.6
AXIS_OFF = 0.35
REPEAT_DELAY = 0.32
REPEAT_RATE = 0.07


# A PC with no button map (owner, 2026-11-22: "keyboard controls for the PC demo and optional
# controller if my friend wants"): plugged-in pads work at once through SDL's standard gamepad
# mapping (pygame._sdl2.controller: buttons by position, Xbox-style names). If that module is
# missing, raw joystick numbers of a typical Xbox-style pad are used instead (XBOX_JOY).
XBOX_JOY = {"b0": "a", "b1": "b", "b2": "x", "b3": "y", "b4": "l", "b5": "r", "b6": "select",
            "b7": "start", "b8": "menu", "h0:up": "up", "h0:down": "down", "h0:left": "left",
            "h0:right": "right", "a0:-": "left", "a0:+": "right", "a1:-": "up", "a1:+": "down",
            "a2:+": "l2", "a5:+": "r2"}
PAD_ON, PAD_OFF = 0.6, 0.35    # stick / trigger thresholds (of full scale)


def _pad_tables():
    """(buttons, axes) for SDL game controllers, or (None, None) if pygame lacks them."""
    try:
        P = pygame
        buttons = {P.CONTROLLER_BUTTON_A: "a", P.CONTROLLER_BUTTON_B: "b", P.CONTROLLER_BUTTON_X: "x",
                   P.CONTROLLER_BUTTON_Y: "y", P.CONTROLLER_BUTTON_LEFTSHOULDER: "l",
                   P.CONTROLLER_BUTTON_RIGHTSHOULDER: "r", P.CONTROLLER_BUTTON_START: "start",
                   P.CONTROLLER_BUTTON_BACK: "select", P.CONTROLLER_BUTTON_GUIDE: "menu",
                   P.CONTROLLER_BUTTON_DPAD_UP: "up", P.CONTROLLER_BUTTON_DPAD_DOWN: "down",
                   P.CONTROLLER_BUTTON_DPAD_LEFT: "left", P.CONTROLLER_BUTTON_DPAD_RIGHT: "right"}
        axes = {P.CONTROLLER_AXIS_LEFTX: ("left", "right"), P.CONTROLLER_AXIS_LEFTY: ("up", "down"),
                P.CONTROLLER_AXIS_TRIGGERLEFT: (None, "l2"), P.CONTROLLER_AXIS_TRIGGERRIGHT: (None, "r2")}
        return buttons, axes
    except AttributeError:
        return None, None


ARROWS = (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT)


class Input:
    def __init__(self, joy_map: dict | None = None, pad_defaults: bool = False, remote: bool | None = None):
        """`pad_defaults` (PCs only): without a button map, pads work through SDL's standard
        mapping, so no button setup is needed. The device keeps its recorded map only.
        `remote`: the Android remote / Back keys (REMOTE_KEYS, OK_KEYS); None = on when the profile is android."""
        if remote is None:
            remote = os.environ.get("CARTSHELF_PROFILE") == "android"
        self.remote = remote
        self.ok_since = None       # when the remote's OK went down (held long enough = START)
        self.ok_fired = False      # START already sent for this press
        self.tv = False            # a TV (android/tv.py): its remote's OK held = "hold", and its arrows stay a remote's
        self.joy_map = dict(joy_map or {})
        self.pads = None           # PC: the set-ups per controller (pc/pads.py); None everywhere else: one for all
        self.ids: dict = {}        # instance id -> (GUID, name); standard: those SDL has a layout for
        self.standard: set = set()
        self.pad_defaults = pad_defaults
        self.pad_buttons, self.pad_axes = _pad_tables() if pad_defaults else (None, None)
        self.controllers: list = []
        self.active: set = set()
        self.held: dict = {}
        self.down: set = set()     # actions whose button is held now (MENU + Left/Right)
        # "pad" or "keyboard": what was pressed last, so the hints show controller buttons or the
        # keyboard's keys (hint_keys.py; owner 2026-11-22)
        self.last_device = "pad"
        self.joysticks: list = []
        self.opened: dict = {}     # number in SDL's list -> joystick
        self.logged = None         # the controllers last written to the log (names), None = not yet
        self.open_joysticks()

    def open_joysticks(self) -> None:
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        before = self.joysticks, self.controllers      # let go only after the new ones are open: else SDL closes a pad in use and forgets its buttons
        self.joysticks, self.opened = [], {}
        for i in range(pygame.joystick.get_count()):
            try:
                joy = pygame.joystick.Joystick(i)
                joy.init()
            except pygame.error as exc:        # it went away since it was counted (undocked, Bluetooth): the others go on
                log.warning("controller %d not opened: %s", i, exc)
                continue
            self.joysticks.append(joy)
            self.opened[i] = joy
        self._note_ids()
        sdl_known = self._open_controllers() if self.pad_defaults else None
        self._log_pads(sdl_known)
        del before

    def _log_pads(self, sdl_known) -> None:
        """The controllers in the log: at start and whenever the list changes (friend's PC, 2026-11-27: a pad that didn't work left no line).
        Names only (and whether SDL knows its buttons), never a GUID, serial or path."""
        def name(i, joy):
            try:
                got = " ".join(str(joy.get_name() or "").split())[:60] or "no name"
            except pygame.error:
                got = "no name"
            if sdl_known is not None:
                got += " (SDL layout)" if i in sdl_known else " (no SDL layout)"
            return got
        now = sorted(name(i, j) for i, j in self.opened.items())
        if now == self.logged:
            return
        if self.logged is None:
            log.info("controllers at start: %s", "; ".join(now) if now else "none")
        else:
            from collections import Counter
            was, got = Counter(self.logged), Counter(now)
            log.info("controllers changed: plugged in %s | gone %s | now %d: %s", "; ".join((got - was).elements()) or "none",
                     "; ".join((was - got).elements()) or "none", len(now), "; ".join(now) or "none")     # (report_zip's about.txt reads "now")
        self.logged = now

    def _note_ids(self) -> None:
        if self.pads is not None:
            self.ids = {j.get_instance_id(): (j.get_guid(), j.get_name()) for j in self.joysticks}

    def use_pads(self, pads) -> None:
        """PC: each controller its own set-up."""
        self.pads = pads
        self.open_joysticks()

    def own(self, event) -> dict | None:
        """The set-up of the very pad an event comes from (PC), if it has one."""
        p = self.ids.get(getattr(event, "instance_id", None)) if self.pads is not None else None
        return self.pads.buttons(p[0]) if p else None

    def known(self, event) -> dict:
        """The layout CartShelf brings for that pad, when SDL has none (PC)."""
        i = getattr(event, "instance_id", None)
        p = self.ids.get(i) if self.pads is not None and i not in self.standard else None
        return self.pads.known(p[0]) if p else {}

    def layout(self, instance: int):
        """What that pad's buttons mean now: a map, "standard", or None = nothing."""
        p = self.ids.get(instance)
        own = self.pads.buttons(p[0]) if p and self.pads is not None else None
        return own or self._map() or (self.pads.known(p[0]) if p and self.pads is not None else None) or ("standard" if instance in self.standard else None)

    def _open_controllers(self) -> set | None:
        """Opens SDL's game controllers; the numbers (in SDL's list) of those SDL has a layout for, None = no SDL controller support."""
        self.controllers, self.standard = [], set()
        known = set()
        if self.pad_buttons is None:
            return None
        try:
            from pygame._sdl2 import controller
            if not controller.get_init():
                controller.init()
            for i in range(pygame.joystick.get_count()):
                if i in self.opened and controller.is_controller(i):
                    known.add(i)
                    self.controllers.append(controller.Controller(i))
                    if self.pads is not None:
                        self.standard.add(self.opened[i].get_instance_id())
        except Exception:   # no SDL game-controller support: raw XBOX_JOY numbers instead
            self.pad_buttons = self.pad_axes = None
            self.controllers = []
            return None
        return known

    def _map(self) -> dict:
        """The joystick map in use: the recorded one, else (PC, no SDL pads) typical Xbox numbers."""
        if self.joy_map:
            return self.joy_map
        if self.pad_defaults and self.pad_buttons is None:
            # only when SDL game controllers aren't available at all: a joystick SDL merely doesn't
            # know (a keyboard receiver, a wheel) mustn't get Xbox buttons and phantom presses
            # (found by the .exe demo session: a "Keychron Link" receiver listed as a joystick)
            return XBOX_JOY
        return {}

    def pad(self, event) -> list:
        """(action, pressed) pairs from an SDL game-controller event (PC, no button map)."""
        if not (self.pad_defaults and not self.joy_map and self.pad_buttons is not None) or self.own(event):
            return []
        t = event.type
        if t in (pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP):
            action = self.pad_buttons.get(event.button)
            return [(action, t == pygame.CONTROLLERBUTTONDOWN)] if action else []
        if t == pygame.CONTROLLERAXISMOTION and event.axis in self.pad_axes:
            neg, pos = self.pad_axes[event.axis]
            v = event.value / 32767
            prefix = f"p{event.axis}:"
            on = set()
            for sign, action, inside in (("-", neg, v < 0), ("+", pos, v > 0)):
                sig = prefix + sign
                limit = PAD_OFF if sig in self.active else PAD_ON
                if action and inside and abs(v) >= limit:
                    on.add(sig)
            names = {prefix + "-": neg, prefix + "+": pos}
            return [(names[s], pressed) for s, pressed in self._diff(prefix, on)]
        return []

    def reset(self) -> None:
        self.active.clear()
        self.held.clear()
        self.down.clear()
        self.ok_since = None
        self.ok_fired = False

    def is_down(self, action: str) -> bool:
        return action in self.down

    # -- raw gamepad signatures ---------------------------------------------

    def _diff(self, prefix: str, now_on: set) -> list:
        before = {s for s in self.active if s.startswith(prefix)}
        out = [(s, True) for s in sorted(now_on - before)]
        out += [(s, False) for s in sorted(before - now_on)]
        self.active -= before - now_on
        self.active |= now_on
        return out

    def raw(self, event) -> list:
        """(signature, pressed) pairs for one gamepad event."""
        t = event.type
        if t == pygame.JOYBUTTONDOWN:
            return [(f"b{event.button}", True)]
        if t == pygame.JOYBUTTONUP:
            return [(f"b{event.button}", False)]
        if t == pygame.JOYHATMOTION:
            x, y = event.value
            prefix = f"h{event.hat}:"
            on = set()
            if x < 0:
                on.add(prefix + "left")
            elif x > 0:
                on.add(prefix + "right")
            if y > 0:
                on.add(prefix + "up")
            elif y < 0:
                on.add(prefix + "down")
            return self._diff(prefix, on)
        if t == pygame.JOYAXISMOTION:
            prefix = f"a{event.axis}:"
            v = event.value
            on = set()
            for sign, inside in (("+", v > 0), ("-", v < 0)):
                sig = prefix + sign
                limit = AXIS_OFF if sig in self.active else AXIS_ON
                if inside and abs(v) >= limit:
                    on.add(sig)
            return self._diff(prefix, on)
        return []

    # -- actions ------------------------------------------------------------

    def _press(self, action: str, now: float, out: list) -> None:
        out.append(action)
        self.down.add(action)
        if action in DIRECTIONS:
            self.held[action] = now + REPEAT_DELAY

    def _remote(self, event, now: float, out: list) -> bool:
        """The Android remote / Back keys; True when the event was one of them."""
        key = getattr(event, "key", None)
        if key in OK_KEYS:
            self.last_device = "remote"
            if event.type == pygame.KEYDOWN:
                if self.ok_since is None:          # key repeats while held don't restart the clock
                    self.ok_since, self.ok_fired = now, False
            else:
                if self.ok_since is not None and not self.ok_fired:
                    self._press("a", now, out)     # a short press: A, on release
                    self.down.discard("a")
                self.ok_since, self.ok_fired = None, False
            return True
        action = REMOTE_KEYS.get(key)
        if action is None:
            return False
        if event.type == pygame.KEYDOWN:   # last_device stays: a phone's Back gesture is this key too (Z Flip 8)
            if self.tv:
                self.last_device = "remote"
            self._press(action, now, out)
        else:
            self.held.pop(action, None)
            self.down.discard(action)
        return True

    def actions(self, event, now: float) -> list:
        out: list = []
        if self.remote and event.type in (pygame.KEYDOWN, pygame.KEYUP) and self._remote(event, now, out):
            return out
        if event.type == pygame.KEYDOWN:
            action = KEYMAP.get(event.key)
            if action:
                self.last_device = "remote" if self.tv and event.key in ARROWS else "keyboard"
                self._press(action, now, out)
        elif event.type == pygame.KEYUP:
            action = KEYMAP.get(event.key)
            if action:
                self.held.pop(action, None)
                self.down.discard(action)
        elif event.type in (getattr(pygame, "CONTROLLERBUTTONDOWN", -1), getattr(pygame, "CONTROLLERBUTTONUP", -1),
                            getattr(pygame, "CONTROLLERAXISMOTION", -1)):
            for action, pressed in self.pad(event):
                if pressed:
                    self.last_device = "pad"
                    self._press(action, now, out)
                else:
                    self.held.pop(action, None)
                    self.down.discard(action)
        else:
            joy_map = self.own(event) or self._map() or self.known(event)
            for sig, pressed in self.raw(event):
                action = joy_map.get(sig)
                if not action:
                    continue
                if pressed:
                    self.last_device = "pad"
                    self._press(action, now, out)
                else:
                    self.held.pop(action, None)
                    self.down.discard(action)
        return out

    def repeats(self, now: float) -> list:
        out = []
        if self.ok_since is not None and not self.ok_fired and now - self.ok_since >= HOLD_FOR_START:
            self.ok_fired = True                   # OK held: START, and no A when it is let go
            out.append("hold" if self.tv else "start")
        for action, due in list(self.held.items()):
            if now >= due:
                out.append(action)
                self.held[action] = now + REPEAT_RATE
        return out
