"""Mouse and touch for CartShelf (owner-approved 2026-11-22).

Keyboard and controller are untouched: everything here ends in what a button press already does (App.on_action,
App.set_index, a menu's selection, a key on the search keyboard). Plain pygame, no Windows-only code (the Android
build reuses it for touch). Off unless the App turns it on (the PC build): then `hit()` returns at once and no
event ever reaches `Pointer`, so the handheld draws and behaves exactly as before.

How it knows what is under the pointer: while a frame is drawn, the drawing code calls
    pointer.hit(rect, kind, arg)
where it draws each clickable thing (a cart, a console, a hint, a menu tile or row, a key ...). The last finished
frame's list is what clicks and hovers are tested against, top-most (last drawn) first. Kinds:
    "item"    arg = index: a cart on the shelf / a console on the Systems page
    "hint"    arg = the hint's button label ("A", "B", "Y", "SELECT", "L / R", ...)
    "tile"    arg = index in the START menu's tile grid
    "row"     arg = index in a menu list;  "value" arg = (index, -1 | +1): the left / right half of its value
    "slider"  arg = index; the rect is the slider's bar (click / drag sets the value); or a function of 0..1 (console_editor.py)
    "press"   arg = a function: called on a click / tap
    "key"     arg = (row, col) on the search keyboard;  "entry-key" arg = (row, col) on the on-screen keyboard
    "action"  arg = an App action name ("a", "b", ...): anything that is simply one press
    "sticker" arg = index of a placed desk sticker (Desk Editor): press + drag moves it, a click selects it
    "switcher" arg = a card in the quick switcher (switcher.py): click = choose it, the chosen one again = play;
              hover = choose it after HOVER_DELAY (owner: as on the shelf);
    "switcher-out" anywhere else while it's open = close; "switcher-chip" the "Recent" chip = open it
    "pick"    arg = (index, selected index, columns; 1 = a list): a grid / list moved with the d-pad (the Cart
              Editor's tiles, chips, labels, shapes, bottoms): click = move there, the selected one again = A
    "panel"   a menu panel's area: a click there that hits nothing else does nothing (outside it = Back)

Gestures (mouse and touch alike; SDL's mouse copies of touches are ignored):
    click / tap            the thing under it (a cart: select it; the selected cart: play it)
    hover (mouse)          menus, keyboards, editors: highlight at once; a cart / console: select it after
                           HOVER_DELAY s still on it, once per movement (so passing across never scrolls wildly),
                           never while a button is held or dragging
    wheel                  shelf / Systems page: previous / next; menus: up / down
    drag / swipe           shelf / Systems page: one step per item width, a fast release flings a few more;
                           a slider: drag its value
    right-click            a cart (PC): its own menu (game_card.py); else START;  long-press (touch, LONG_PRESS s): START menu
                           (Android: on the bare desk the Desk Editor, android/desk_touch.py)
    mouse back button (X1) B
    click outside a menu   B (close / back); with a keyboard, page or editor over it: nothing (OVER_MENU)
"""
from __future__ import annotations

import time

import pygame

ACTIVE = [False]
HOVER_DELAY = 0.3          # s still on a cart / console before hover selects it
HOVER_MOVE = 6             # px the mouse must move again before hover can select the next one
SLOP = 8                   # px a press may wander and still be a click / tap (canvas pixels / scale)
LONG_PRESS = 0.6           # s: a touch held still = START
FLING_SPEED = 900.0        # px/s (canvas pixels / scale) on release = one extra step; more for faster flings
FLING_MAX = 8
CURSOR_IDLE = 3.0          # s without moving: the mouse pointer hides (it shows again on movement)

HINT_ACTIONS = {"A": "a", "B": "b", "X": "x", "Y": "y", "L": "l", "R": "r", "L2": "l2", "R2": "r2",
                "SELECT": "select", "START": "start", "L / R": "l", "LR": "l", "L R": "l", "L2 R2": "r2"}

_hits: list = []           # this frame's, being drawn
_shown: list = []          # the last finished frame's: what the pointer is tested against


_scene: list = [None]      # what those were drawn for (scene()); None = not known
# what stands over a menu: a click on nothing isn't a click outside the menu then, so it does nothing (owner, 2026-11-25: between the keyboard's
# keys it was B, a backspace). Not the kiosk cards: the PC's have their own panel, and Android's have nothing else a mouse could close them with
OVER_MENU = ("entry", "search", "studio", "desk_editor", "wizard", "loading", "page", "resume_prompt", "switcher", "scanning", "filter_pick")
OPEN = ("page", "entry", "search", "studio", "desk_editor", "switcher", "wizard", "filter_pick", "kiosk_screen", "combo_entry")


def scene(app) -> tuple:
    """What is open: the menu (that very page, and how many rows it has), or what stands over everything."""
    menu = getattr(app, "menu", None)
    return (menu, len(getattr(menu, "items", None) or ()) if menu is not None else 0, getattr(app, "mode", None),
            *(getattr(app, k, None) for k in OPEN))


def _same(a, b) -> bool:
    return all(x is y or isinstance(x, (str, int)) and x == y for x, y in zip(a, b))


def stale(app) -> bool:
    """Something else is open now than what was drawn (a page opened and the mouse moved before the next frame): nothing of it counts.
    (Friends' crash, 2026-11-24: a row of the page before was chosen on a page with fewer rows.)"""
    return _scene[0] is not None and not _same(_scene[0], scene(app))


def enable(on: bool = True) -> None:
    ACTIVE[0] = bool(on)
    _hits.clear()
    _shown.clear()
    _scene[0] = None


def begin_frame(app=None) -> None:
    """Start of a frame's drawing (Renderer.draw): the frame just finished becomes the one to test against, unless something else is open
    since: then only what is drawn now counts."""
    if not ACTIVE[0]:
        return
    new = None if app is None else scene(app)
    if new is not None and _scene[0] is not None and not _same(_scene[0], new):
        _shown.clear()
        _hits.clear()
    elif _hits:
        _shown[:] = _hits
        _hits.clear()
    _scene[0] = new


def hit(rect, kind: str, arg=None) -> None:
    """Something clickable was drawn at `rect` (canvas pixels). A no-op unless pointer input is on."""
    if not ACTIVE[0]:
        return
    _hits.append((pygame.Rect(rect), kind, arg))


def keys(rows, kind: str) -> None:
    """A keyboard's keys, drawn at `rows` (rects, row by row): each one's press area reaches to the middle of the gap to its neighbours, so there is
    nothing dead between two of them (owner, 2026-11-25); the block's own edge stays. arg = (row, col)."""
    if not ACTIVE[0]:
        return
    for r, line in enumerate(rows):
        for k, box in enumerate(line):
            top = (max(b.bottom for b in rows[r - 1]) + box.top) // 2 if r else box.top
            bottom = (box.bottom + min(b.top for b in rows[r + 1])) // 2 if r + 1 < len(rows) else box.bottom
            left = (line[k - 1].right + box.left) // 2 if k else box.left
            right = (box.right + line[k + 1].left) // 2 if k + 1 < len(line) else box.right
            hit((left, top, right - left, bottom - top), kind, (r, k))


def desk_click(app, pos) -> bool:
    """PC, a right click: on the bare desk or house wall (nothing of ours under it: no cart, console, tile, bar or hint) a small
    card opens: Desk Editor, Background (game_card.open_desk; the phone's press and hold opens it too). Not in a locked kiosk, not while
    something covers the page, not on the classic shelf's wall (no stickers there)."""
    if pos is None or getattr(app, "build", "") != "pc" or getattr(app.theme, "scene", "") not in ("desk", "wall"):
        return False
    if app.mode not in ("home", "shelf") or app.kiosk.locked or app.covered() or stale(app):
        return False
    return at(pos) is None


def at(pos) -> tuple | None:
    """(rect, kind, arg) of the top-most thing at canvas `pos`, a click on a "panel" counting only when nothing
    on it is hit; None when nothing is there."""
    panel = None
    for rect, kind, arg in reversed(_shown or _hits):
        if rect.collidepoint(pos):
            if kind == "panel":
                panel = panel or (rect, kind, arg)
                continue
            return rect, kind, arg
    return panel


def to_canvas(win_pos, shown, canvas_size):
    """A window position -> the canvas pixel under it, or None on the black bars. `shown` = (x, y, w, h) where
    App.present put the canvas in the window (None = the window is the canvas)."""
    if shown is None:
        return int(win_pos[0]), int(win_pos[1])
    x0, y0, w, h = shown
    if w <= 0 or h <= 0:
        return None
    x, y = win_pos[0] - x0, win_pos[1] - y0
    if not (0 <= x < w and 0 <= y < h):
        return None
    return int(x * canvas_size[0] / w), int(y * canvas_size[1] / h)


SQUEEZE = [None]           # android/squeeze.py while a finger is on something (or just was); None everywhere else


PULL = [None]              # android/pull.py once a finger has pulled the shelf down; None everywhere else


LIT = [None]               # android/lit_keys.py once a finger was on a key of the phone's keyboard; None everywhere else
CORNERS = [None]           # android/kiosk_corners.py once a finger touched the screen; None everywhere else


def squeezed(surf, kind: str, arg):
    """A cart's / console's picture as it shows now: smaller under a finger (Android only), else itself."""
    return surf if SQUEEZE[0] is None else SQUEEZE[0].cart(surf, kind, arg)


def squeeze_area(c, rect, kind: str, arg, radius: float, under) -> None:
    """The same for something just drawn on `under` (a colour, or a canvas-sized picture)."""
    if SQUEEZE[0] is not None:
        SQUEEZE[0].area(c, rect, kind, arg, radius, under)


def _scale() -> float:
    from . import scale
    return scale.S


# what may be open, the one that gets a press first, and the press that closes it and starts nothing (what was placed on the desk stays)
CLOSES = (("filter_pick", "b"), ("switcher", "b"), ("resume_prompt", "b"), ("page", "b"), ("kiosk_screen", "b"), ("combo_entry", "b"), ("studio", "b"),
          ("desk_editor", "start"), ("search", "select"), ("entry", "select"), ("menu", "start"))


def closing(app):
    """The press that closes what is open, or None: nothing is, or nothing that a press closes."""
    return next((a for k, a in CLOSES if getattr(app, k, None) is not None), None)


class Pointer:
    """Turns pygame mouse / touch events into CartShelf actions. One per App (PC build)."""

    EVENTS = (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION, pygame.MOUSEWHEEL,
              pygame.FINGERDOWN, pygame.FINGERUP, pygame.FINGERMOTION)

    def __init__(self):
        self.down = None           # the press in progress: dict(pos, t, source, button, moved, hit, ...)
        self.finger = None         # whose event this is (touch)
        self.wheeling = False      # an "up" / "down" that is the mouse wheel's is on its way
        self.hover = None          # (kind, arg, since) the mouse rests on
        self.hover_armed = False   # hover may select once the delay passes (re-armed by moving)
        self.hover_from = None     # where the mouse was when hover last selected
        self.last_move = 0.0
        self.mouse_pos = None      # the mouse's last canvas position
        self.cursor = None         # True / False: whether we've shown / hidden the mouse pointer
        self.last_device = None

    def busy(self, now: float | None = None) -> bool:
        """True while something here still needs frames: a press in progress (drag, long-press), a hover waiting
        out its delay, or a shown mouse pointer that hasn't hidden yet (App._wait keeps its idle frame rate up)."""
        now = time.monotonic() if now is None else now
        return (self.down is not None or (self.hover is not None and self.hover_armed)
                or (bool(self.cursor) and now - self.last_move <= CURSOR_IDLE + 0.5))

    @staticmethod
    def squeezing() -> bool:
        """Android: what a finger is (or was) on is moving, or the pulled shelf is on its way back: draw at full speed."""
        return any(m is not None and m.running() for m in (SQUEEZE[0], PULL[0], CORNERS[0], LIT[0]))

    # -- events ---------------------------------------------------------------------------------------------

    def handle(self, app, ev, now: float | None = None) -> bool:
        """One pygame event; True when it was a pointer event (handled here)."""
        if ev.type not in self.EVENTS:
            return False
        now = time.monotonic() if now is None else now
        if getattr(ev, "touch", False) and ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP,
                                                        pygame.MOUSEMOTION):
            return True            # SDL's mouse copy of a touch: the FINGER events are the real ones
        if ev.type == pygame.MOUSEWHEEL:
            if getattr(ev, "touch", False) or getattr(ev, "which", 0) == getattr(pygame, "TOUCH_MOUSEID", -1):
                return True
            self._wheel(app, ev)
            return True
        if ev.type in (pygame.FINGERDOWN, pygame.FINGERUP, pygame.FINGERMOTION):
            win = app.window.get_size() if getattr(app, "window", None) is not None else app.canvas.get_size()
            if getattr(app, "_gpu", None) is not None:   # GPU scaling: the real window is bigger than the surface
                try:
                    win = pygame.display.get_window_size() or win
                except (AttributeError, pygame.error):
                    pass
            wpos = (ev.x * win[0], ev.y * win[1])
            source, button = "touch", 1
            inp = getattr(app, "input", None)
            if ev.type == pygame.FINGERDOWN and getattr(inp, "remote", False):   # Android: no TV-remote hints on touch
                inp.last_device = "touch"
            kind = {pygame.FINGERDOWN: "down", pygame.FINGERUP: "up", pygame.FINGERMOTION: "move"}[ev.type]
        else:
            wpos = ev.pos
            source, button = "mouse", getattr(ev, "button", 0)
            kind = {pygame.MOUSEBUTTONDOWN: "down", pygame.MOUSEBUTTONUP: "up", pygame.MOUSEMOTION: "move"}[ev.type]
            if kind == "move":
                self._show_cursor(True)
                self.last_move = now
        if source == "touch" and getattr(getattr(app, "input", None), "remote", False) and hasattr(app, "kiosk"):
            from .android import kiosk_corners
            CORNERS[0] = kiosk_corners
            if kiosk_corners.feed(app, ev, now):
                return True            # both unlock corners are held
        if getattr(getattr(app, "input", None), "tv", False):
            from .android import tv                    # the TV may enlarge a smaller picture
            wpos = tv.on_canvas(wpos, app.window.get_size(), source == "mouse")
        pos = None if wpos is None else to_canvas(wpos, getattr(app, "_shown", None), app.canvas.get_size())
        self.finger = getattr(ev, "finger_id", None)
        if source == "mouse":
            self.mouse_pos = pos
        if source == "touch" and getattr(app, "desk_editor", None) is not None and self._desk(app):
            from .android import desk_touch              # two fingers: a sticker's size and turn
            if desk_touch.feed(app, self, kind, self.finger, pos, now):
                return True
        if kind == "down":
            self._press(app, pos, source, button, now)
        elif kind == "move":
            self._move(app, pos, source, now)
        else:
            self._release(app, pos, source, button, now)
        board = self._keys_on(app) if source == "touch" and kind != "move" else None
        if source == "touch" and kind != "move" and (LIT[0] is not None or board is not None):
            from .android import lit_keys
            LIT[0] = lit_keys
            found = at(pos) if kind == "down" and pos and board is not None else None
            lit_keys.finger(app, kind, self.finger, found[2] if found and found[1] in ("skey", "ekey") and found[2] != "CLEAR" else None,
                            board, now)
        if source == "touch" and self._touch(app):
            from .android import squeeze
            squeeze.event(app, self, kind, now)
        return True

    def update(self, app, now: float | None = None) -> None:
        """Once a frame: hover delay, long-press, hiding an idle mouse pointer."""
        now = time.monotonic() if now is None else now
        d = self.down
        if PULL[0] is not None:
            PULL[0].tick(app)
        if CORNERS[0] is not None:
            CORNERS[0].tick(app, now)
        if d is not None and d["source"] == "touch" and d["hit"] and d["hit"][1] == "action" and d["hit"][2] in ("left", "right") \
                and self._touch(app):
            from .android import thumbs               # an arrow by the thumb, held: it goes on
            thumbs.hold(app, self, now)
            d = self.down
        if d is not None and d["source"] == "touch" and not d["moved"] and not d.get("long") and "hold" not in d and self._touch(app) \
                and d["hit"] and d["hit"][1] == "item":
            from .android import hold_sheet           # held on a cart or a console: its own menu
            if now - d["t"] >= hold_sheet.HOLD and not (CORNERS[0] is not None and CORNERS[0].held_back(app, d["pos"])):
                d["hold"] = True                      # asked once; no = the long press, as ever
                if hold_sheet.wanted(app, d) and hold_sheet.open_for(app, d):
                    d["long"] = True
        if d is not None and d["source"] == "touch" and not d["moved"] and not d.get("long") \
                and now - d["t"] >= LONG_PRESS and not (CORNERS[0] is not None and CORNERS[0].held_back(app, d["pos"])) \
                and not (self._touch_menu(app) or self._jump(app) or self._touch_search(app) or self._touch_entry(app)
                         or self._desk(app)):         # there a slow tap is a tap
            d["long"] = True
            on_desk = False
            if self._touch(app):
                from .android import desk_touch       # the bare desk: its editor (owner, 2026-11-24)
                on_desk = desk_touch.hold(app, d)
            if not on_desk:
                app.on_action("start")
        if self.hover is not None and stale(app):
            self.hover = None
        if self.hover is not None and self.hover_armed and self.down is None:
            kind, arg, since = self.hover
            if kind in ("item", "switcher") and now - since >= HOVER_DELAY:
                self.hover_armed = False
                self.hover_from = self.mouse_pos     # it must move on from here before hover selects again
                if kind == "item":
                    self._select_item(app, arg, sound=True)
                elif getattr(app, "switcher", None) is not None and arg != app.switcher.index:
                    app.switcher.pointer("switcher", arg)     # choose it (a click on the chosen card plays)
                    self._switcher_settle(app)
        back = getattr(app, "back", None)
        behind = back is not None and back.on    # PC: the desktop's background keeps the pointer, but for a pad or keys that act on it (owner)
        if self.cursor and now - self.last_move > CURSOR_IDLE and self.down is None and not behind:
            self._show_cursor(False)
        dev = getattr(getattr(app, "input", None), "last_device", None)
        if dev != self.last_device:
            if self.last_device is not None and self.cursor and not (behind and not back.acted):
                self._show_cursor(False)      # a key or pad was used: the pointer gets out of the way
            self.last_device = dev

    # -- press / move / release --------------------------------------------------------------------------------

    def _press(self, app, pos, source, button, now):
        if source == "mouse" and button == 3:
            close = closing(app)
            if close is not None:                      # owner: a right click while something is open only closes it
                app.on_action(close)
                return
            found = at(pos) if pos and getattr(app, "build", "") == "pc" and self._carousel(app) and not stale(app) else None
            if found is not None and found[1] == "item":
                from . import game_card                # PC: on a cart, its own menu (owner, 2026-11-23)
                if game_card.open_for(app, found[2]):
                    return
            if desk_click(app, pos):                   # PC: on the bare desk / house wall, its card (owner, 2026-11-26)
                from . import game_card
                game_card.open_desk(app)
                return
            app.on_action("start")
            return
        if source == "mouse" and button in (6, 8):      # X1, the "back" side button (pygame 2: 6; some: 8)
            # on the on-screen keyboard it closes it without saving, like the right click (owner's pick A, 2026-11-30): "back" never
            # means a letter, and B there deletes one
            app.on_action("select" if getattr(app, "entry", None) is not None else "b")
            return
        if source == "mouse" and button != 1:
            return
        self.hover_armed = False
        if PULL[0] is not None:
            PULL[0].drop()
        was = self.down
        self.down = {"pos": pos, "t": now, "source": source, "button": button, "moved": False, "scene": scene(app),
                     "hit": at(pos) if pos and not stale(app) else None, "steps": 0, "trail": [(now, pos)], "last": pos,
                     "finger": self.finger,
                     "two": source == "touch" and was is not None and was["source"] == "touch" and was["finger"] != self.finger and now - was["t"] < 10}
        found = self.down["hit"]
        if found and found[1] == "slider":
            self._slider(app, found, pos)
        if found and found[1] == "skey" and self._touch_search(app):      # a key types as it goes down: two thumbs overlap
            self.down["long"] = True
            from .android import touch_search
            touch_search.tap(app, "skey", found[2])
        if found and found[1] == "ekey" and self._touch_entry(app):       # the same for names and log-ins
            self.down["long"] = True
            from .android import touch_entry
            touch_entry.press(app, found[2])
        if found and found[1] == "sticker" and getattr(app, "desk_editor", None) is not None:
            self.down["sticker"] = found[2]

    def _move(self, app, pos, source, now):
        d = self.down
        if d is None:
            if source == "mouse" and pos is not None:
                self._hover(app, pos, now)
            return
        if pos is None or d["pos"] is None:
            return
        if source == "touch" and self.finger != d.get("finger") and self._touch(app):
            return                                    # another finger's way, measured from this one's start, would be a wild drag
        dx, dy = pos[0] - d["pos"][0], pos[1] - d["pos"][1]
        slop = SLOP * _scale()
        if not d["moved"] and (abs(dx) > slop or abs(dy) > slop):
            d["moved"] = True
        d["trail"].append((now, pos))
        d["trail"] = [p for p in d["trail"] if now - p[0] <= 0.12]
        d["last"] = pos
        if d.get("keys"):
            return                                    # an arrow is held: no drag from there
        found = d["hit"]
        if found and found[1] in ("slider", "sticker") and not _same(d.get("scene") or scene(app), scene(app)):
            return                                    # held while something else came: it isn't there any more
        if found and found[1] == "slider":
            self._slider(app, found, pos)
            return
        if not d["moved"]:
            return
        if self._touch_menu(app):
            from .android import mobile_menu       # the phone's touch menu: the list follows the finger
            mobile_menu.scroll(app, pos[1] - d.get("menu_y", d["pos"][1]))
            d["menu_y"] = pos[1]
            return
        if d.get("sticker") is not None:
            self._drag_sticker(app, d, pos)
            return
        if self._touch_entry(app):
            return                                    # nothing scrolls there
        if self._touch_search(app):
            from .android import touch_search
            if d["hit"] is None or d["hit"][1] != "skey":     # a finger sliding over the keys scrolls nothing
                touch_search.scroll(app, pos[1] - d.get("menu_y", d["pos"][1]))
            d["menu_y"] = pos[1]
            return
        if self._jump(app):
            from .android import jump_back
            jump_back.scroll(app, pos[1] - d.get("menu_y", d["pos"][1]))
            d["menu_y"] = pos[1]
            return
        if getattr(app, "switcher", None) is not None:
            from . import switcher as switcher_mod
            steps = int((dx / _scale()) / switcher_mod.SWIPE_STEP)
            if steps != d.get("sw_steps", 0):
                app.switcher.swipe((steps - d.get("sw_steps", 0)) * switcher_mod.SWIPE_STEP)
                d["sw_steps"] = steps
                self._switcher_settle(app)
            return
        if self._touch(app) and source == "touch" and self._carousel(app):
            from .android import flick, pull
            if "pull" not in d and not flick.waits(app, d, dx, dy, now):      # decided once, when it can't be a flick any more
                d["pull"] = d["steps"] == 0 and pull.starts(app, d["pos"], dx, dy)
                if d["pull"]:
                    PULL[0], d["pull_at"] = pull, (dy, now)      # the way until now is made up for softly: no jump
            if d.get("pull"):
                pull.move(app, dy - d["pull_at"][0] * max(0.0, 1 - (now - d["pull_at"][1]) / flick.CATCH))
                return
        if self._carousel(app):
            pitch = self._pitch()
            want = int(-dx / pitch) if pitch > 0 else 0   # drag right = earlier items
            if self._touch(app):
                from .android import drag
                want = drag.follow(d, dx / drag.dp(app), now - d["t"]) if abs(dx) > abs(dy) else d["steps"]
            while d["steps"] < want:
                d["steps"] += 1
                app.on_action("right")
            while d["steps"] > want:
                d["steps"] -= 1
                app.on_action("left")
        elif self._menu_list(app):
            pitch = self._pitch("row", vertical=True)
            want = int(-dy / pitch) if pitch > 0 else 0
            while d["steps"] < want:
                d["steps"] += 1
                app.on_action("down")
            while d["steps"] > want:
                d["steps"] -= 1
                app.on_action("up")

    def _release(self, app, pos, source, button, now):
        d, self.down = self.down, None
        if d is None or (source == "mouse" and button != 1):
            return
        if d.get("long"):
            return                                    # a long-press already opened START
        if d["moved"]:
            if d.get("pull"):
                PULL[0].release(app)
                return
            if (source == "touch" and pos is not None and d["pos"] is not None and self._carousel(app)
                    and getattr(app, "switcher", None) is None and hasattr(app, "open_switcher")):
                from . import switcher as switcher_mod
                if switcher_mod.edge_swipe(d["pos"][1], pos[1], app.canvas.get_height()):
                    if not self._touch(app):          # Android: that swipe is the phone's Home gesture (owner)
                        app.open_switcher()           # a swipe up from the bottom edge: the recent games
                    return
            if d.get("dragged") and getattr(app, "desk_editor", None) is not None and app.desk_editor.held:
                app.on_action("a")                    # put it down where it was dropped (the editor's own A)
            elif self._flicked(app, d, pos, source, now):
                pass
            elif self._carousel(app) and not self._drag_end(app, d, pos, now):
                self._fling(app, d, now)
            self.hover_from = pos
            return
        if stale(app) or not _same(d.get("scene") or scene(app), scene(app)):
            return                                    # what was pressed isn't there any more: not a tap on what came instead
        found = at(pos) if pos else None
        if found is None or found[1] == "panel":
            if found is None and self._has_menu(app) and not any(getattr(app, k, None) is not None for k in OVER_MENU):
                app.on_action("b")                   # outside the menu: back / close
            return
        if (self._jump(app) or self._touch_search(app) or self._touch_entry(app)) and (d["hit"] or (0, 0, 0))[1:] != found[1:]:
            return                                    # the list came up (or moved) under the finger: not a tap on it
        self._click(app, found, pos)

    # -- what a click / hover does -------------------------------------------------------------------------------

    @staticmethod
    def _key(app, kind, arg) -> bool:
        """The keyboard's key (row, col) is the chosen one, if it has one (its layers differ)."""
        board = getattr(app, "search" if kind == "key" else "entry", None)
        if board is None:
            return False
        rows = board.rows
        if not (0 <= arg[0] < len(rows) and 0 <= arg[1] < len(rows[arg[0]])):
            return False
        board.row, board.col = arg
        return True

    @staticmethod
    def _choose(app, i) -> bool:
        """The menu's row / tile `i` is the chosen one, if it has one."""
        menu = getattr(app, "menu", None)
        if menu is None or not 0 <= i < len(menu.items):
            return False
        from .menus import choosable
        item = menu.items[i]
        if (getattr(item, "kind", "") == "info" or getattr(item, "off", None) is not None) and not choosable(item):
            return False                              # a line that only says something, what means nothing yet: nothing is ever on it
        if menu.sel != i:
            menu.sel = i
        return True

    def _click(self, app, found, pos):
        rect, kind, arg = found
        if getattr(app, "scanning", None) is not None:
            return                                    # the rescan page has nothing to press (what is left is the page before)
        if kind == "item":
            if self._carousel(app) and arg == self._selected(app):
                app.on_action("a")
            elif self._carousel(app):
                self._select_item(app, arg, sound=True)
        elif kind == "hint":
            act = HINT_ACTIONS.get(str(arg).upper())
            if act == "select" and app.mode == "home" and self._carousel(app):
                if not app.covered():
                    app.random_game()                 # "Hold: Random" there: a click can't hold it (owner, 2026-11-25)
            elif act:
                app.on_action(act)
        elif kind == "action":
            app.on_action(arg)
        elif kind == "tile":
            if self._choose(app, arg):
                app.on_action("a")
        elif kind == "row":
            if self._choose(app, arg):
                item = app.menu.items[arg]
                if item.kind in ("choice", "toggle"):
                    app.on_action("right")
                elif item.kind not in ("slider", "info"):
                    app.on_action("a")
        elif kind == "value":
            i, step = arg
            if self._choose(app, i):
                app.on_action("right" if step > 0 else "left")
        elif kind == "press":
            arg()
        elif kind == "slider" and app.menu is not None:
            self._slider(app, found, pos)
        elif kind in ("key", "entry-key"):
            if self._key(app, kind, arg):
                app.on_action("a")
        elif kind == "pick":
            target, current, cols = arg
            if target == current:
                app.on_action("a")
            else:
                self._goto(app, target, current, cols)
        elif kind in ("switcher", "switcher-out") and getattr(app, "switcher", None) is not None:
            self._switcher_result(app, app.switcher.pointer(kind, arg))
        elif kind == "edo" and self._touch_entry(app):
            from .android import touch_entry
            touch_entry.tap(app, arg)
        elif kind == "found" and self._touch_search(app):
            from .android import touch_search
            touch_search.tap(app, kind, arg)
        elif kind == "jump" and self._jump(app):      # the phone's list: one tap plays that row
            if isinstance(arg, int) and 0 <= arg < len(app.switcher):
                app.switcher.index = arg
                self._switcher_result(app, app.switcher.pointer("switcher", arg))
        elif kind == "sort":                          # Android: the shelf's Sort button (hold_menu.py)
            from . import hold_menu
            hold_menu.open_sort(app)
        elif kind == "switcher-chip" and hasattr(app, "open_switcher"):
            app.open_switcher()
        elif kind == "sticker" and getattr(app, "desk_editor", None) is not None:
            ed = app.desk_editor
            if not ed.held and not ed.sheet:
                ed.selected = arg                     # a click selects it (A lifts it, as with the pad)

    def _drag_sticker(self, app, d, pos):
        """Desk Editor: the pressed sticker follows the pointer (lifted on the first move, as A would)."""
        ed = app.desk_editor
        if ed.sheet:
            return
        if not d.get("dragged"):
            if ed.held and ed.selected != d["sticker"]:
                app.on_action("a")                    # put the one in hand down first
            if not ed.held:
                ed.selected = d["sticker"]
                app.on_action("a")                    # lift it (on top, held)
            d["dragged"] = True
            p = ed.chosen
            ux, uy = self._desk_units(app, d["pos"])
            d["grab"] = (p.x - ux, p.y - uy)
        p = ed.chosen
        if p is None:
            return
        ux, uy = self._desk_units(app, pos)
        p.x, p.y = ux + d["grab"][0], uy + d["grab"][1]
        p.clamp()
        ed.changed = True

    @staticmethod
    def _desk_units(app, pos):
        """A canvas position -> the desk's own 720 x 480 units (desk_look._at the other way round); upright its band's."""
        ed = app.desk_editor
        if ed.field is not None and ed.chosen is not None:
            return ed.field.units(pos, ed.chosen)
        from . import scale
        s = scale.S
        dx = (app.canvas.get_width() - round(720 * s)) // 2
        return (pos[0] - dx) / s, pos[1] / s

    @staticmethod
    def _switcher_settle(app):
        if not getattr(app.cfg, "animations", True):
            app.switcher.settle()

    def _switcher_result(self, app, result):
        """What the switcher said after a click: as App._switcher_action does for a button."""
        self._switcher_settle(app) if app.switcher is not None else None
        if result == "close":
            app.switcher = None
        elif result:
            _, game = result
            app.switcher = None
            app.play_from_recents(game)

    def draw(self, app, canvas) -> None:
        """App.render, after the shelf / Systems page: the "Recent" chip (quick switcher) for the mouse / touch,
        only where the switcher can open and nothing covers the screen."""
        if self._touch(app):
            from .android import pull, side_row
            pull.draw(canvas, app)
            if CORNERS[0] is not None:
                CORNERS[0].draw_rings(canvas, app)
            row = getattr(getattr(app, "renderer", None), "side_row", None)
            if row is not None:
                side_row.draw(canvas, app, row)
        from .compact_look import is_compact
        if (self._carousel(app) and getattr(app, "switcher", None) is None and not is_compact(*canvas.get_size())     # there it is in the row
                and not getattr(getattr(app, "start_hold", None), "down", False)):
            if self._touch(app):
                from .android import recent_chip
                recent_chip.draw(canvas, app)
                return
            if getattr(getattr(app, "input", None), "tv", False):
                return                                # a TV: nothing to point with
            from . import switcher_look
            switcher_look.draw_chip(canvas)

    @staticmethod
    def _goto(app, target, current, cols):
        """Move a grid / list selection (the Cart Editor's tiles, chips, lists) with the same presses a pad
        would use: up / down a row (`cols` per row; 1 = a list), then left / right within it."""
        if cols <= 1:
            step = "down" if target > current else "up"
            for _ in range(abs(target - current)):
                app.on_action(step)
            return
        rows, cols_ = target // cols - current // cols, target % cols - current % cols
        for _ in range(abs(rows)):
            app.on_action("down" if rows > 0 else "up")
        for _ in range(abs(cols_)):
            app.on_action("right" if cols_ > 0 else "left")

    def _hover(self, app, pos, now):
        if stale(app):
            self.hover = None
            return
        if self.hover_from is not None and abs(pos[0] - self.hover_from[0]) + abs(pos[1] - self.hover_from[1]) \
                < HOVER_MOVE * _scale():
            return                                   # hasn't moved since hover last selected
        self.hover_from = None
        found = at(pos)
        if found is None:
            self.hover = None
            return
        _, kind, arg = found
        if kind == "switcher":                  # the quick switcher's cards: the same calm hover as the shelf
            sw = getattr(app, "switcher", None)
            if sw is not None and arg != sw.index:
                if self.hover is None or self.hover[:2] != (kind, arg):
                    self.hover = (kind, arg, now)
                self.hover_armed = True
            else:
                self.hover = None
            return
        if kind == "item":
            if self._carousel(app) and arg != self._selected(app):
                if self.hover is None or self.hover[:2] != (kind, arg):
                    self.hover = (kind, arg, now)
                self.hover_armed = True
            else:
                self.hover = None
            return
        self.hover = (kind, arg, now)
        if kind in ("tile", "row") or kind == "value" or kind == "slider" and not callable(arg):
            self._choose(app, arg[0] if kind == "value" else arg)
        elif kind in ("key", "entry-key"):
            self._key(app, kind, arg)
        elif kind == "pick":
            target, current, cols = arg
            if target != current:
                self._goto(app, target, current, cols)
                listed = _shown or _hits
                listed[:] = [(r, k, ((a[0], target, a[2]) if k == "pick" else a)) for r, k, a in listed]

    def _wheel(self, app, ev):
        step = ev.y if ev.y else -ev.x
        if not step or getattr(app, "entry", None) is not None:
            return                    # the on-screen keyboard: the wheel moved the chosen key (owner's pick A, 2026-11-30: nothing)
        if getattr(app, "switcher", None) is not None:
            app.switcher.wheel(step)
            self._switcher_settle(app)
            return
        ed = getattr(app, "desk_editor", None)
        if ed is not None and not ed.sheet and not getattr(ed, "picking", False) and ed.chosen is not None:
            ed.turn(1 if step < 0 else -1)            # Desk Editor: the wheel turns the chosen sticker or poster (owner, 2026-11-25)
            return
        if self._carousel(app):
            app.on_action("left" if step > 0 else "right")
        elif self._has_menu(app) or getattr(app, "studio", None) is not None:
            self.wheeling = True                  # (studio: "up" from the wheel is never more than a step up)
            try:
                app.on_action("up" if step > 0 else "down")
            finally:
                self.wheeling = False

    def _flicked(self, app, d, pos, source, now) -> bool:
        """Android + finger: a flick up / down on a shelf changes the system (android/flick.py)."""
        if source != "touch" or not self._touch(app) or not self._carousel(app) or self.finger != d.get("finger"):
            return False                              # (another finger's lift: the way between two fingers is no flick)
        from .android import flick
        return flick.end(app, d, pos, now)

    def _drag_end(self, app, d, pos, now) -> bool:
        """Android + finger: android/drag.py's rule for the end of a shelf drag."""
        if not self._touch(app) or pos is None or d["pos"] is None:
            return False
        from .android import drag
        k = drag.dp(app)
        more = drag.extra((pos[0] - d["pos"][0]) / k - d.get("slip", 0.0), (pos[1] - d["pos"][1]) / k, d["steps"], drag.speed(d["trail"], now) / k)
        for _ in range(abs(more)):
            app.on_action("right" if more > 0 else "left")
        return True

    @staticmethod
    def _fling_steps(d) -> int:
        """Steps the speed at the end adds: + = later items."""
        trail = d["trail"]
        if len(trail) < 2 or trail[-1][1] is None or trail[0][1] is None:
            return 0
        dt = max(1e-3, trail[-1][0] - trail[0][0])
        v = (trail[-1][1][0] - trail[0][1][0]) / dt / _scale()
        n = min(FLING_MAX, int(abs(v) / FLING_SPEED))
        return -n if v > 0 else n

    def _fling(self, app, d, now):
        n = self._fling_steps(d)
        for _ in range(abs(n)):
            app.on_action("right" if n > 0 else "left")

    def _slider(self, app, found, pos):
        rect, _, i = found
        if callable(i):                                  # a slider of its own (console_editor.py): i(0..1)
            if pos is not None:
                i(max(0.0, min(1.0, (pos[0] - rect.x) / max(1, rect.w))))
            return
        menu = app.menu
        if menu is None or pos is None or not (0 <= i < len(menu.items)):
            return
        menu.sel = i
        item = menu.items[i]
        frac = max(0.0, min(1.0, (pos[0] - rect.x) / max(1, rect.w)))
        want = round(item.lo + frac * (item.hi - item.lo))
        guard = 400
        while int(item.value or 0) != want and guard:
            before = int(item.value or 0)
            app.on_action("right" if want > before else "left")
            guard -= 1
            if int(item.value or 0) == before:
                break                                   # its own steps can't land exactly: close enough

    # -- the App's state -----------------------------------------------------------------------------------

    @staticmethod
    def _has_menu(app) -> bool:
        return getattr(app, "menu", None) is not None

    @staticmethod
    def _overlay(app) -> bool:
        return any(getattr(app, k, None) is not None for k in
                   ("menu", "search", "entry", "studio", "desk_editor", "wizard", "loading", "page",
                    "resume_prompt", "kiosk_screen", "combo_entry", "switcher", "scanning", "filter_pick"))

    def _carousel(self, app) -> bool:
        return not self._overlay(app) and getattr(app, "mode", None) in ("home", "shelf")

    @staticmethod
    def _touch(app) -> bool:
        """Android, and the last input was a finger."""
        inp = getattr(app, "input", None)
        return bool(getattr(inp, "remote", False) and getattr(inp, "last_device", None) == "touch")

    def _desk(self, app) -> bool:
        """The Desk Editor is on screen (Android and a finger only: android/desk_touch.py)."""
        return (self._touch(app) and getattr(app, "desk_editor", None) is not None
                and not any(getattr(app, k, None) for k in ("loading", "scanning", "page", "resume_prompt", "switcher", "menu", "entry", "wizard",
                                                            "search", "studio", "kiosk_screen", "combo_entry")))

    def _jump(self, app) -> bool:
        """The phone's Jump back in list is on screen (Android and a finger only: android/jump_back.py); not while
        something that came up later has the screen."""
        return (self._touch(app) and getattr(app, "switcher", None) is not None
                and not any(getattr(app, k, None) for k in ("page", "resume_prompt", "kiosk_screen"))
                and all(getattr(app, k, None) is None for k in (
                    "loading", "scanning", "wizard", "entry", "search", "studio", "desk_editor", "menu", "combo_entry")))

    def _touch_search(self, app) -> bool:
        """The phone's search page is on screen (Android and a finger only: android/touch_search.py)."""
        return (self._touch(app) and getattr(app, "search", None) is not None
                and not any(getattr(app, k, None) for k in (
                    "loading", "scanning", "page", "resume_prompt", "switcher", "menu", "entry", "wizard", "kiosk_screen",
                    "combo_entry", "studio", "desk_editor")))

    def _touch_entry(self, app) -> bool:
        """The phone's page for names and log-ins is on screen (Android and a finger only: android/touch_entry.py)."""
        return (self._touch(app) and getattr(app, "entry", None) is not None
                and not any(getattr(app, k, None) for k in ("loading", "scanning", "page", "resume_prompt", "wizard", "kiosk_screen",
                                                            "combo_entry")))

    def _keys_on(self, app):
        """The keyboard whose keys light up now (search, or a name; never a password's), or None."""
        if self._touch_entry(app):
            return None if app.entry.secret else app.entry
        return app.search if self._touch_search(app) else None

    def _touch_menu(self, app) -> bool:
        """The phone's touch menu is on screen (Android and a finger only: android/mobile_menu.py)."""
        return (self._touch(app) and getattr(app, "menu", None) is not None and getattr(app, "entry", None) is None
                and getattr(app, "wizard", None) is None and getattr(app, "kiosk_screen", None) is None)

    def _menu_list(self, app) -> bool:
        m = getattr(app, "menu", None)
        return m is not None and not getattr(m, "tiles", False)

    @staticmethod
    def _selected(app):
        return app.home_i if app.mode == "home" else app.index

    @staticmethod
    def _select_item(app, i, sound=False):
        if app.mode == "home":
            n = len(app.shelves)
            new = max(0, min(n - 1, i))
            if new != app.home_i:
                app.home_i = new
                if sound:
                    app.sounds.play_nav("nav_home")
        else:
            before = app.index
            app.set_index(i)
            if sound and app.index != before:
                app.sounds.play_nav("nav")

    @staticmethod
    def _pitch(kind="item", vertical=False) -> float:
        """The distance between neighbouring items as drawn (canvas px): one drag step."""
        rects = sorted((r for r, k, a in _shown or _hits if k == kind), key=lambda r: r.centery if vertical else r.centerx)
        gaps = [(b.centery - a.centery) if vertical else (b.centerx - a.centerx) for a, b in zip(rects, rects[1:])]
        gaps = [g for g in gaps if g > 0]
        if gaps:
            return min(gaps)
        return 150 * _scale() if not vertical else 38 * _scale()

    def _show_cursor(self, on: bool) -> None:
        if self.cursor == on:
            return
        self.cursor = on
        try:
            pygame.mouse.set_visible(on)
        except pygame.error:
            pass
