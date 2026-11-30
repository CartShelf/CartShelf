"""PC: CartShelf as the desktop background (owner, 2026-11-23). Off by default; Windows only; the handheld and Android never import this.

An ordinary frameless window over ONE display's work area, kept behind every other window (desk_win.py). Nothing in Windows is changed: not the
wallpaper, not the icons, and it never starts with Windows by itself (that setting is apart).

INPUT counts only while CartShelf has the keyboard focus AND no window is in front of it on its display. Counted: visible windows above ours that
overlap its work area. Not counted: the desktop, taskbars, tool windows, click-through overlays, hidden or cloaked ones. Anything unclear = counted.
A window that gets BELOW ours (Windows puts a new window of a program in the background right behind the window with the focus, and that may be
ours, at the very bottom) is not left there: we go below it, as soon as it is shown and at every look. A program that keeps going to the bottom
itself is not fought with: after SINKS times in 10 s only once in CALM s, until nothing was below ours for QUIET s.
ONE THING OPEN AT A TIME (owner): the bar, the right click's panel, a cart's card, START, search, an editor. A right click while one is open only
closes it; opening one closes the bar and the panel.
Always there: the icon by the clock, F11 (with focus); the bar at the top edge and the right click while nothing of CartShelf's is open. With windows open a double click minimises them
on this display (setting), "Put my windows back" restores them. Nothing is ever closed.
NOT ABLE TO ACT = a still picture: no drawing, clips, sounds or prefetch (pause.py). Scans and downloads run on in their own threads and are
applied on coming back: stopping a half-written file would be worse than finishing it.
THE CHOSEN DISPLAY IS MISSING = a normal window on the main display; back when it has been there for 3 s, unless the window was moved or it was left.
A crash: `live` is still set at the next start, which then opens a normal window.
"""
from __future__ import annotations

import json
import logging
import sys
import time

import pygame

from .. import safe_fs

log = logging.getLogger("cartshelf")
TOP = 4                 # window pixels at the top edge that bring the bar
LEFT_S = 1.2            # the bar goes this long after the mouse has left it (owner); BAR_S: the mouse rests on it
BAR_S, LINE_S, SLIDE_S, FIRST_S = 2.0, 4.0, 0.15, 3.0     # FIRST_S: drawn after opening, also without focus
LOOK = 0.5              # seconds a look at the windows in front holds
SETTLE, RETURN = 0.5, 3.0
SINKS, SINK_LOOK, CALM, QUIET = 8, 0.25, 30.0, 60.0
DROP_AFTER = 60.0       # seconds paused until the drawn pictures are let go
NEAR = 8
NAME = "background.json"
CLICKS = ("double", "one", "nothing")
SHOW_INFO = "Show how to leave each time"     # the one row for the info page's setting, on both pages (2026-11-30)
TITLE = "Desktop background"      # its page and row (owner's pick A, 2026-11-30: it was "Background mode", beside Theme's own "Background")
REFUSED = "Windows did not allow the desktop background: a normal window"
INPUT = (pygame.KEYDOWN, pygame.KEYUP, pygame.TEXTINPUT, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION, pygame.MOUSEWHEEL,
         pygame.FINGERDOWN, pygame.FINGERUP, pygame.FINGERMOTION, pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP, pygame.JOYHATMOTION,
         pygame.JOYAXISMOTION, pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP, pygame.CONTROLLERAXISMOTION)
KEYS = (pygame.KEYDOWN, pygame.KEYUP, pygame.TEXTINPUT, pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP, pygame.JOYHATMOTION, pygame.JOYAXISMOTION,
        pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP, pygame.CONTROLLERAXISMOTION)
KEYS_S, LIT_S = 6.0, 0.12
PRESS = (pygame.KEYDOWN, pygame.JOYBUTTONDOWN, pygame.CONTROLLERBUTTONDOWN)
TIP = "CartShelf (your background)"
LEAVE, CLOSE, BACK, MENU = "Leave desktop background", "Close CartShelf", "Put my windows back", "Menu"


class Saved:
    """background.json in the data folder: this PC's own, so in no backup and not in config.json. Anything unreadable = the defaults."""
    DEFAULTS = {"on": False, "live": False, "display": "", "click": "double", "info": True}     # live: still set at a start = it crashed

    def __init__(self, data_dir):
        self.path = data_dir / NAME
        self.__dict__.update(self.DEFAULTS)
        try:
            got = safe_fs.read_json(self.path, keeps=True)
        except (OSError, ValueError):
            return
        for key, plain in self.DEFAULTS.items():
            if isinstance(got, dict) and type(got.get(key)) is type(plain):
                setattr(self, key, got[key])
        if self.click not in CLICKS:
            self.click = "double"

    def put(self, **values) -> None:
        self.__dict__.update(values)
        tmp = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps({k: getattr(self, k) for k in self.DEFAULTS}, indent=1), encoding="utf-8")
            safe_fs.replace(tmp, self.path)
        except OSError:
            log.warning("background mode: %s could not be saved", NAME)


def find(monitors, ident):
    """The monitor with this id, or None; two with the same id are unclear = None."""
    got = [m for m in monitors if m.id == ident]
    return got[0] if len(got) == 1 else None


def redraws(e) -> bool:
    """Ctrl + F11 (App.reopen_display): always let through."""
    return e.type in (pygame.KEYDOWN, pygame.KEYUP) and e.key == pygame.K_F11 and bool(e.mod & pygame.KMOD_CTRL)


def leaves(e) -> bool:
    return e.type == pygame.KEYDOWN and (e.key == pygame.K_F11 and not e.mod & pygame.KMOD_CTRL or e.key == pygame.K_RETURN and bool(e.mod & pygame.KMOD_ALT))


def area_of(m) -> tuple:
    """Where the window goes: the work area, 2 px short when that is the whole display (a hidden taskbar must still slide out)."""
    l, t, r, b = m.work
    return (l + 2, t + 2, r - 2, b - 2) if m.work == m.rect else m.work


class Background:
    def __init__(self, app, desk):
        self.app, self.desk = app, desk
        self.saved = Saved(app.cfg.data_dir)
        self.on = False                # behind the windows now
        self.missing = None            # {"rect", "since"}: on, but its display isn't connected
        self.area = None
        self.raw = []                  # what the window heard (kind, x, y, time), from inside Windows' call
        self.old_rect = None           # the normal window's place
        self.bar_until = self.line_until = self.bar_from = 0.0
        self.line, self.panel, self.hits = "", None, []
        self.mouse = self.pressed = None        # the button under the mouse / held down
        self.focus, self.keys_on = None, False  # the button a pad or keys are on, once used; the bar was opened by a key
        self.lit, self.moving, self.lit_at = {}, False, 0.0       # how far each button is lit; some are on their way
        self.painted = False           # the last drawn frame had a bar, panel or line on it
        self.click, self.taken = None, []        # the last left click; the windows minimised here, the frontmost last
        self._look = (0.0, False)      # (until, a window is in front)
        self.recheck = self.tray_next = 0.0
        self.paused_at, self.dropped, self.acted = None, False, False
        self.number_windows, self.numbers_until = [], 0.0
        self.sinks, self.sink_next = [], 0.0           # when we went below something again; not before
        self.calm, self.low_seen = False, 0.0          # we don't fight now; when something was last below ours
        self.said_single, self.fresh_until = False, 0.0
        self._taken_at = 0.0
        from .taskbar_slide import Follower
        self.under_bar = Follower(desk)
        self._wake = pygame.event.custom_type()

    # -- on and off
    def begin(self) -> None:
        """At start-up, before the window opens."""
        cfg = self.saved
        if not cfg.on:
            return
        if cfg.live:                           # it didn't end properly: a normal window this time
            log.warning("background mode: the last run did not end properly, opening a normal window")
            self.saved.put(on=False, live=False)
            self.app.cfg.window_now = True
            self.late = "CartShelf didn't close properly: a normal window this time"
            return
        m = find(self._monitors(), cfg.display)
        if m is None:
            self.missing = {"rect": None, "since": None}
            self.app.cfg.window_now = True
            self.late = "The chosen display is not connected"
            return
        self.on, self.area = True, area_of(m)
        self.saved.put(live=True)

    late = ""

    def after_start(self) -> None:
        self.fresh_until = time.monotonic() + FIRST_S
        if self.late:
            self.app.notify(self.late, 6)
            self.late = ""
        if self.missing is not None:
            self.missing["rect"] = self._rect()

    def turn_on(self) -> bool:
        app, hwnd = self.app, self._hwnd()
        if self.on or not hwnd:
            return False
        from .. import display_mode
        mons = self._monitors()
        m = find(mons, self.saved.display) or self.desk.monitor_of(hwnd) or next((x for x in mons if x.main), None)
        if m is None:
            app.notify("No display found for this", 4)
            return False
        self.old_rect = self._rect() if display_mode.mode_of(app.cfg) == "windowed" else None
        self.saved.put(on=True, live=True, display=m.id)
        self._enter(m)
        return True

    def _enter(self, m) -> None:
        app, hwnd = self.app, self._hwnd()
        if hwnd and not self.desk.attach(hwnd, self.tell, self.arrow):           # the old window first: it must never be big AND in front
            self._refused()
            app.notify(REFUSED, 5)
            return
        if hwnd:
            self.desk.sink(hwnd)
        self.on, self.missing, self.area = True, None, area_of(m)
        app._scaled = None
        try:
            app._open_display()
        except pygame.error:
            log.exception("background mode: the window could not be opened")
            self._refused()
            self._window()
            hwnd = self._hwnd()
            if hwnd:
                self.desk.show_at(hwnd, None)
        app.renderer._backdrop = None
        if not self.on:
            self.late = ""
            app.notify(REFUSED, 5)

    def opened(self) -> None:
        """App._open_display has opened the (hidden) window: put it behind everything."""
        hwnd = self._hwnd()
        if not hwnd or not self.desk.attach(hwnd, self.tell, self.arrow):
            self._refused()
            self._window()
            hwnd = self._hwnd()
            if hwnd:
                self.desk.show_at(hwnd, None)
            self.late = REFUSED                           # said at the start (after_start); while running _enter says it
            return
        self.desk.place(hwnd, self.area)
        self.show_pointer()
        self.tray_next = 0.0
        self.fresh_until = time.monotonic() + FIRST_S

    def display_reopened(self) -> None:
        """App.reopen_display: a change of the displays may not have reached us; and the place of the window that waits is a new one."""
        self.recheck = time.monotonic() + SETTLE
        if self.missing is not None:
            self.missing["rect"] = None

    def _refused(self) -> None:
        log.warning("background mode: the window can't be kept at the bottom")
        self.on, self.missing = False, None
        self.saved.put(on=False, live=False)

    def closing(self) -> None:
        """App._open_display is about to open another window. While on, the hook stays: Windows may use the same window again."""
        if not self.on:
            self.desk.detach()

    def leave(self, missing: bool = False) -> None:
        """A normal window in its old place; nothing stays behind. `missing`: its display is gone, the choice stays."""
        if not self.on and self.missing is None:
            return
        was_on, self.on = self.on, False
        self.missing = {"rect": None, "since": None} if missing else None
        self.saved.put(on=missing, live=False)
        self.panel, self.hits, self.taken, self.click = None, [], [], None
        self.bar_until = self.line_until = 0.0
        self.app.renderer.art.paused = False
        if not was_on:
            return
        self._window()
        hwnd = self._hwnd()
        if hwnd:
            self.desk.show_at(hwnd, None if missing else self._on_screen(self.old_rect), focus=not missing)
        if missing:
            self.missing["rect"] = self._rect()
            self.app.notify("The chosen display is not connected", 6)

    def end(self) -> None:
        """CartShelf (or Windows) is closing: properly."""
        self.desk.detach()
        if self.saved.live:
            self.saved.put(live=False)

    def _window(self) -> None:
        """An ordinary window for this run; the kind chosen in Display & Sound stays saved."""
        app = self.app
        self.desk.detach()
        app.cfg.window_now = True
        app._scaled = None
        app._open_display()
        if getattr(app, "renderer", None) is not None:       # (none yet while starting)
            app.renderer._backdrop = None

    def _on_screen(self, rect):
        """`rect` if its title bar is still on some display."""
        if rect is None:
            return None
        ok = any(m.rect[0] <= rect[0] + 60 < m.rect[2] and m.rect[1] <= rect[1] + 10 < m.rect[3] for m in self._monitors())
        return rect if ok else None

    def _monitors(self) -> list:
        try:
            return self.desk.monitors()
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def _hwnd():
        return pygame.display.get_wm_info().get("window") if pygame.display.get_init() else None

    def _rect(self):
        hwnd = self._hwnd()
        return self.desk.rect(hwnd) if hwnd else None

    # -- what the window hears (inside Windows' call: only noted here)
    def tell(self, kind, x, y) -> None:
        if kind == "end":
            self.end()
            return
        if kind == "shown":                               # at once, also while resting; no waking for it
            if self.on:
                self.stay_below(time.monotonic())
            return
        if (kind == "move" and y > TOP or kind == "away") and not self.hits:
            return
        self.raw.append((kind, x, y, time.monotonic()))
        try:
            pygame.event.post(pygame.event.Event(self._wake))
        except pygame.error:
            pass

    def stay_below(self, now: float) -> None:
        hwnd = self._hwnd()
        if not hwnd or not self.area or not self.desk.under(hwnd, self.area):
            return
        quiet, self.low_seen = now - self.low_seen, now
        if self.calm and quiet >= QUIET:
            self.calm, self.sinks = False, []
        if self.calm and now - self.sinks[-1] < CALM:
            return
        self.sinks = self.sinks[-SINKS + 1:] + [now]
        if not self.calm and len(self.sinks) == SINKS and now - self.sinks[0] < 10.0:
            self.calm = True
            log.info("background mode: another window keeps going below ours: once in %d s from now on", CALM)
        self.desk.sink(hwnd)

    # -- may it act, is it awake
    def clear(self, now: float, fresh: bool = False) -> bool:
        """No window in front on our display."""
        if fresh or now >= self._look[0]:
            try:
                front = bool(self.desk.in_front(self._hwnd(), self.area))
            except Exception:  # noqa: BLE001 - unclear = no input
                front = True
            self._look = (now + LOOK, front)
        return not self._look[1]

    def may_act(self, now: float, fresh: bool = False) -> bool:
        return self.desk.foreground() == self._hwnd() and self.clear(now, fresh)

    def shown(self, now: float) -> bool:
        return self.panel is not None or now < self.bar_until or now < self.line_until

    def awake(self, now: float) -> bool:
        return self.may_act(now) or self.shown(now) or self.painted or bool(self.raw) or now < self.fresh_until

    def sliding(self) -> bool:
        now = time.monotonic()
        return self.on and (now < self.bar_until and now - self.bar_from < SLIDE_S or self.moving)

    def arrow(self) -> bool:
        """The mouse is over our window (inside Windows' call): the normal arrow unless CartShelf can be used, then as everywhere in it."""
        return self.on and not self.may_act(time.monotonic())

    def show_pointer(self) -> None:
        """SDL keeps a hidden pointer hidden, also over a window that isn't used any more."""
        p = getattr(self.app, "pointer", None)
        if p is not None and not p.cursor:
            p._show_cursor(True)

    # -- every step, paused or not
    def tick(self, now: float) -> None:
        if self.numbers_until and now >= self.numbers_until:
            self._numbers_off()
        if self.missing is not None:
            self._look_for_it(now)
            return
        if not self.on:
            return
        if now >= self.sink_next:
            self.sink_next = now + SINK_LOOK
            self.stay_below(now)
        heard, self.raw = self.raw, []
        for kind, x, y, when in heard:
            if self.on:
                self._heard(kind, x, y, when)
        if not self.on:
            return
        if self.recheck and now >= self.recheck:
            self.recheck = 0.0
            self._layout()
        if self.on:
            self._taskbar(now)
        if self.on and self.desk.icon is None and now >= self.tray_next:
            self.tray_next = now + 5.0                    # the clock's corner may not be there yet (signing in)
            self.desk.tray_on(self._hwnd(), TIP)

    def _look_for_it(self, now: float) -> None:
        if now < self.recheck:
            return
        self.recheck = now + 1.0
        rect = self._rect()
        mons = tuple((m.id, m.rect, m.work) for m in self._monitors())
        if mons != self.missing.get("mons"):              # displays come and go: Windows may move our window, and others' numbers
            self.missing["mons"], self.missing["calm"] = mons, now + RETURN
        if now < self.missing["calm"] or self.missing["rect"] is None:
            self.missing["rect"] = rect
        if rect != self.missing["rect"]:                  # moved by hand, minimised: the person has other plans
            self.leave()
            return
        m = find(self._monitors(), self.saved.display)
        if m is None:
            self.missing["since"] = None
        elif self.missing["since"] is None:
            self.missing["since"] = now
        elif now - self.missing["since"] >= RETURN:
            self.saved.put(live=True)
            self._enter(m)

    def _layout(self) -> None:
        m = find(self._monitors(), self.saved.display)
        if m is None:
            self.leave(missing=True)
        elif area_of(m) != self.area:
            self._enter(m)
        else:
            self.desk.place(self._hwnd(), self.area)

    def _taskbar(self, now: float) -> None:
        """The picture on an auto-hiding taskbar. While CartShelf rests nothing is drawn anew: the still picture is shown where it belongs now."""
        f = self.under_bar
        f.tick(self.area, now, calm=not getattr(self.app.cfg, "animations", True))
        if self.paused_at is None or not f.slide.moving(now):
            return
        end = time.monotonic() + 1.0
        while f.slide.moving(time.monotonic()) and time.monotonic() < end:
            self.app.present()
            time.sleep(0.012)
        self.app.present()

    def lift(self) -> int:
        """Window pixels the picture stands above the window's bottom edge."""
        return self.under_bar.slide.lift(time.monotonic()) if self.on else 0

    def choose_display(self, ident: str) -> None:
        self.saved.put(display=ident)
        if self.on:
            self._layout()

    def _heard(self, kind, x, y, when) -> None:
        if kind == "layout":
            self.recheck = time.monotonic() + SETTLE
        elif kind == "taskbar":
            self.desk.icon, self.tray_next = None, 0.0
        elif kind == "tray":
            self._tray()
        elif kind == "move":
            what = self._hit(x, y)
            self.mouse, self.focus = what, None
            if self._open() is not None:
                pass                                      # no bar over an open menu, card or page (owner); F11 and the icon are there
            elif y <= TOP:
                self.panel = None
                self.show_bar(when)
            elif (what is not None and what != "panel" or what is None and self._above(y) and when < self.bar_until) and self.panel is None:
                self.show_bar(when)                       # (on its way down from the edge to the bar: the strip above the picture)
            else:
                self._mouse_left(when)
        elif kind == "away":
            self.mouse = None
            self._mouse_left(when)
        elif kind == "up":
            what, self.pressed = self.pressed, None
            if what is not None and self._hit(x, y) == what:
                self.do(what)
        elif kind == "left":
            self._left(x, y, when)
        elif kind == "right":
            self._right(x, y, when)

    # -- the ways out
    def rows(self, panel: bool = False) -> list:
        """What the bar / panel / tray offers now."""
        rows = ([BACK] if self._still_taken() else []) + [LEAVE]
        kiosk = getattr(self.app, "kiosk", None)
        if not (kiosk is not None and kiosk.locked):
            rows.append(CLOSE)
        return rows + ([MENU] if panel and self.clear(time.monotonic()) else [])

    def _mouse_left(self, when: float) -> None:
        if not self.keys_on:
            self.bar_until = min(self.bar_until, when + LEFT_S)

    def show_bar(self, now: float, seconds: float = BAR_S) -> None:
        if now >= self.bar_until:
            self.bar_from = now
        self.bar_until = max(self.bar_until, now + seconds)

    def do(self, row: str) -> None:
        self.panel, self.bar_until, self.focus, self.keys_on, self.pressed = None, 0.0, None, False, None
        if row == LEAVE:
            self.leave()
        elif row == CLOSE:
            self.app.quit()
        elif row == BACK:
            self.put_back()
        elif row == MENU and self.may_act(time.monotonic(), True) and not self._page_open():
            self.app.on_action("start")

    def _tray(self) -> None:
        self.panel, self.bar_until = None, 0.0
        rows = [TIP] + self.rows()
        got = self.desk.popup(self._hwnd(), rows)
        if 0 < got < len(rows):
            self.do(rows[got])

    def _hit(self, x, y):
        """What is drawn under this window place: a row's name, "bar", "panel" or None."""
        from ..pointer import to_canvas
        p = to_canvas((x, y), getattr(self.app, "_shown", None), self.app.canvas.get_size())
        if p is None:
            p = (x, 0) if y <= TOP else (-1, -1)          # the strip above the picture
        for rect, what in reversed(self.hits):
            if rect.collidepoint(p):
                return what
        return None

    def _above(self, y) -> bool:
        """In the strip above the picture."""
        shown = getattr(self.app, "_shown", None)
        return shown is not None and 0 <= y < shown[1]

    def _left(self, x, y, when) -> None:
        self.pressed = None                               # a release that never came (Alt+Tab, a lock screen) leaves nothing
        what = self._hit(x, y)
        if what in (LEAVE, CLOSE, BACK, MENU):
            self.pressed = what                           # done when it is let go there
            return
        if self.panel is not None:
            if what != "panel":
                self.panel = None
            return
        if what == "bar" or self.clear(when, True):
            return
        choice, last = self.saved.click, self.click
        self.click = (x, y, when)
        twice = last is not None and when - last[2] <= self.desk.double_click() and abs(x - last[0]) <= NEAR and abs(y - last[1]) <= NEAR
        if choice == "one" or choice == "double" and twice:
            self.click = None
            self.minimise()
        elif choice == "double" and not self.said_single:
            self.said_single = True
            self._say("Windows are open: double click here to minimise them.", when)

    def _right(self, x, y, when) -> None:
        app = self.app
        if self._hit(x, y) is not None:
            return
        if self.panel is not None:                        # one thing open at a time (owner): the first right click only closes it
            self.panel = None
            return
        if self._open() is not None:
            app.on_action(self._open())
            return
        if self._page_open() or app.pending:              # (a game starting, a scan, a controller's set-up)
            return
        if self.may_act(when, True) and app.pointer is not None:
            from .. import pointer
            pos = pointer.to_canvas((x, y), getattr(app, "_shown", None), app.canvas.get_size())
            found = pointer.at(pos) if pos and not pointer.stale(app) else None
            if found is not None and found[1] == "item" and app.pointer._carousel(app):
                app.pointer._press(app, pos, "mouse", 3, when)
                return
        self.bar_until, self.keys_on = 0.0, False
        from ..pointer import to_canvas
        self.panel = to_canvas((x, y), getattr(app, "_shown", None), app.canvas.get_size()) or (app.canvas.get_width() // 2, 60)

    def _open(self):
        """The press that closes what is open of CartShelf's own, or None (pointer.CLOSES)."""
        from ..pointer import closing
        return closing(self.app)

    def _page_open(self) -> bool:
        app = self.app
        return self._open() is not None or app.pointer is not None and app.pointer._overlay(app)

    # -- other windows on this display
    def minimise(self) -> None:
        now, stuck = time.monotonic(), 0
        taken = []
        for h in self.desk.in_front(self._hwnd(), self.area):
            if self.desk.may_minimise(h) and self.desk.minimise(h):
                taken.append((h, self.desk.owner_pid(h)))
            else:
                stuck += 1
        if taken:
            self.taken, self._taken_at = taken, now
        self._look = (0.0, True)
        if stuck:
            self._say("Some windows can't be minimised.", now)
        elif taken:
            self._say("Put them back: move the mouse to the top edge.", now)

    def _still_taken(self) -> list:
        if not all(self.desk.iconic(h) and self.desk.owner_pid(h) == pid for h, pid in self.taken):
            waiting = time.monotonic() - self._taken_at < 1.0     # the minimising has only been asked for
            if not waiting:
                self.taken = []
        return self.taken

    def put_back(self) -> None:
        taken, self.taken = self._still_taken(), []
        for h, _ in taken:                                # the frontmost last
            self.desk.put_back(h)
        self._look = (0.0, True)

    def _say(self, words: str, now: float) -> None:
        self.line, self.line_until = words, now + LINE_S

    # -- App.step's events
    def events(self, events, now: float) -> list:
        """What is left for CartShelf of these events."""
        if not self.on:
            return events
        some = any(e.type in INPUT for e in events)
        act = self.may_act(now, fresh=some)
        if self.acted and not act:
            forget_input(self.app)
            self.show_pointer()
        self.acted = act
        out = []
        for e in events:
            if e.type == self._wake:
                continue
            if e.type not in INPUT:
                out.append(e)
            elif self._mine(e, now) or not act:
                continue
            else:
                out.append(e)
        return out

    def keys(self, events) -> None:
        """While resting (a window in front, but CartShelf has the keyboard): F11 / Alt+Enter leave all the same. The event is used up."""
        for e in list(events):
            if leaves(e):
                events.remove(e)
                if self.on:
                    self.leave()

    def _mine(self, e, now) -> bool:
        if leaves(e):                                     # whatever lies in front; also with an own page open
            self.leave()
            return True
        if e.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            if e.button == 3:
                return True                               # the raw one is handled (it also comes without focus)
            return self._hit(*e.pos) is not None or self.panel is not None
        if (self.panel is not None or self.keys_on and now < self.bar_until) and e.type in KEYS and not redraws(e):
            if not self.may_act(now):
                if e.type in PRESS:
                    self.panel = None
            else:
                for a in self.app.input.actions(e, now):
                    self._key(a, now)
                self.app.input.held.clear()               # no repeats into the shelf
            return True
        if (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE and self.may_act(now) and self.app.mode == "home"
                and not self._page_open()):
            self.show_bar(now, KEYS_S)
            self.keys_on, self.focus = True, None
            return True
        return False

    def _key(self, a: str, now: float) -> None:
        """A pad or the keys in the bar (opened by Esc) or the panel."""
        rows = self.rows(panel=self.panel is not None)
        way = {"left": -1, "up": -1, "right": 1, "down": 1}.get(a)
        if way is not None:
            self.focus = (self.focus + way) % len(rows) if self.focus is not None and self.focus < len(rows) else (0 if way > 0 else len(rows) - 1)
            self.mouse = None
            if self.panel is None:
                self.show_bar(now, KEYS_S)
        elif a == "a" and self.focus is not None and self.focus < len(rows):
            self.do(rows[self.focus])
        elif a in ("b", "start"):
            self.panel, self.bar_until, self.focus, self.keys_on = None, 0.0, None, False

    # -- pausing (pause.py's Nap asks)
    def napping(self, now: float) -> None:
        if self.paused_at is None:
            self.paused_at, self.dropped = now, False
            self.show_pointer()
            log.info("background mode: resting (a scan or download in progress goes on)")
        elif not self.dropped and now - self.paused_at >= DROP_AFTER:
            self.dropped = True
            self.app.renderer.art.clear()
            self.app.renderer._warmed.clear()

    def woke(self) -> None:
        self.paused_at = None
        if self.dropped:
            self.dropped = False
            self.app.renderer.warm_up(self.app)

    # -- drawing
    def edge(self, c) -> tuple:
        """The wall's colour at the picture's sides (or its top, where the strips are above and below)."""
        w, h = c.get_size()
        if self.area is not None and (self.area[2] - self.area[0]) * h < (self.area[3] - self.area[1]) * w:
            spots = [(round((w - 1) * i / 8), 1) for i in range(9)]
        else:
            spots = [(x, round(h * y)) for x in (1, w - 2) for y in (.08, .18, .28, .38, .48)]
        got = [c.get_at(p) for p in spots]
        return tuple(sum(g[i] for g in got) // len(got) for i in range(3))

    def draw(self, c) -> None:
        now = time.monotonic()
        if self.on and self._open() is not None:          # it was opened meanwhile: the newer one stays
            self.panel, self.bar_until = None, 0.0
        if not self.on or not self.shown(now):
            self.hits, self.painted = [], False
            self.mouse = self.pressed = self.focus = None
            self.lit, self.moving, self.keys_on = {}, False, False
            return
        step, self.lit_at = min(1.0, max(0.0, now - self.lit_at) / LIT_S), now
        self.moving = False
        for name in set(self.lit) | {self.mouse}:
            goal, at = float(name == self.mouse), self.lit.get(name, 0.0)
            self.lit[name] = max(goal, at - step) if at > goal else min(goal, at + step)
            self.moving = self.moving or self.lit[name] != goal
        from . import background_look
        self.painted = True
        self.hits = background_look.draw(c, self, now)

    # -- which display is which
    def numbers(self) -> None:
        self._numbers_off()
        from ..art import text
        from ..scale import px as P
        for m in self._monitors():
            title = f"CartShelf display {m.number}"
            try:
                win = pygame.Window(title, (360, 240), hidden=True, borderless=True)
                s = win.get_surface()
                s.fill((18, 19, 26))
                words = text(P(60), str(m.number), (240, 234, 222))
                s.blit(words, words.get_rect(center=s.get_rect().center))
                win.flip()
                self.desk.show_quiet(title, ((m.rect[0] + m.rect[2]) // 2 - 180, (m.rect[1] + m.rect[3]) // 2 - 120))
                self.number_windows.append(win)
            except (pygame.error, AttributeError, OSError):
                continue
        self.numbers_until = time.monotonic() + 3.0

    def _numbers_off(self) -> None:
        for win in self.number_windows:
            try:
                win.destroy()
            except pygame.error:
                pass
        self.number_windows, self.numbers_until = [], 0.0


def forget_input(app) -> None:
    """Nothing counts as held from before: the releases went elsewhere."""
    app.input.reset()
    app._select_at = app._r_at = None
    app.start_hold = type(app.start_hold)()
    if app.pointer is not None:
        app.pointer.down = app.pointer.hover = None
        app.pointer.hover_armed = False


def start(app):
    """The Background of this app, or None (not Windows)."""
    if sys.platform != "win32":
        return None
    try:
        from . import desk_win
        back = Background(app, desk_win.Desk())
        back.begin()
        return back
    except Exception:  # noqa: BLE001 - CartShelf without it
        log.exception("background mode is not available")
        return None


# -- settings

def settings_menu(app):
    from ..menus import Item, Menu
    back, cfg = app.back, app.back.saved
    is_on = lambda: back.on or back.missing is not None  # noqa: E731

    def put(on):
        if not on:
            app.menu = None
            back.leave()
        elif cfg.info:
            app.open_submenu(info_menu(app))
        else:
            next_step(app)
    rows = [Item("CartShelf as your background", "toggle", get=is_on, set=put,
                 help="Behind your windows, until you leave it. Never starts with Windows by itself."),
            Item(SHOW_INFO, "toggle", get=lambda: cfg.info,
                 set=lambda v: cfg.put(info=bool(v)), help="The page with the ways out, before it is turned on.")]
    mons = back._monitors()
    if len(mons) > 1 or cfg.display and find(mons, cfg.display) is None and mons:
        options = [(m.id, m.name) for m in mons]
        here = cfg.display
        if here and find(mons, here) is None:
            options.append((here, "Not connected"))
        if not here:
            hwnd = back._hwnd()
            now = back.desk.monitor_of(hwnd) if hwnd else None
            here = now.id if now is not None else options[0][0]
        rows += [Item("Display", "choice", options=options, get=lambda: cfg.display or here, set=back.choose_display,
                      help="Only this one. Unplugged = a normal window until it is back."),
                 Item("Show the numbers", action=back.numbers, help="A big number on each display for 3 seconds.")]
    rows.append(Item("A click while windows are open", "choice",
                     options=[("double", "Double click minimises them"), ("one", "One click minimises them"), ("nothing", "Does nothing")],
                     get=lambda: cfg.click, set=lambda v: cfg.put(click=v),
                     help="Only windows on this display. CartShelf takes no other input while one is open."))
    return Menu(TITLE, rows)


LINES = (("Leave", "move the mouse to the top edge, or right click"), ("Always works", "the icon by the clock (F11 too, after a click on CartShelf)"),
         ("A menu is open?", "close it first: right click or B"),
         ("Your wallpaper", "isn't changed and is back at once"), ("With Windows", "it never starts by itself"))


def info_menu(app):
    """How to leave: shown before it is turned on; opens on Cancel. The four lines are words, not rows."""
    from ..menus import Item, Menu
    from . import background_look
    cfg = app.back.saved
    menu = Menu("CartShelf as your background", [
        Item("Turn it on", action=lambda: next_step(app), help="CartShelf goes behind your windows. Nothing else on this PC is changed."),
        # the same words as the setting on its page, On = shown (owner's pick A, 2026-11-30, inner-menus review item 27): it said "Never show this
        # info again", the same setting the other way round (Off here was On there)
        Item(SHOW_INFO, "toggle", get=lambda: cfg.info, set=lambda v: cfg.put(info=bool(v)),
             help=f"Off: this page isn't shown before it is turned on. Back on: Display & Sound > {TITLE} > {SHOW_INFO}."),
        Item("Cancel", action=lambda: to_settings(app))], sel=2)
    menu.low, menu.extra = background_look.LINES_LOW, lambda c, m: background_look.lines(c, LINES)
    return menu


def to_settings(app) -> None:
    menu = app.menu
    while menu is not None and menu.title != TITLE:
        menu = menu.parent
    app.menu = menu.load() if menu is not None else None


def next_step(app) -> None:
    """Turn it on; with two or more displays the question first."""
    mons = app.back._monitors()
    if len(mons) > 1:
        app.open_submenu(which_menu(app, mons))
    else:
        app.menu = None
        app.back.turn_on()


def which_menu(app, mons):
    """Which display? Opens on the one chosen before, else the one CartShelf is on."""
    from ..menus import Item, Menu
    from . import background_look
    back = app.back
    here = find(mons, back.saved.display)
    if here is None:
        hwnd = back._hwnd()
        here = back.desk.monitor_of(hwnd) if hwnd else None

    def go(ident):
        back.saved.put(display=ident)
        app.menu = None
        back.turn_on()
    rows = [Item(m.name, action=lambda m=m: go(m.id), help="CartShelf goes behind the windows of this display only.") for m in mons]
    sel = next((i for i, m in enumerate(mons) if here is not None and m.id == here.id), 0)
    menu = Menu("Which display?", rows + [Item("Show the numbers", action=lambda: back.numbers(), help="A big number on each display for 3 seconds."),
                                          Item("Cancel", action=lambda: to_settings(app))], sel=sel)
    menu.extra = lambda c, m: background_look.display_map(c, mons, m.sel)
    return menu
