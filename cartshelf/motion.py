"""Small motions (owner's animation batch 1, 2026-11-23): messages that slip in (#4), shelf dots that stretch (#7) and values
that roll (#3), and the setting Full / Calm / Off. Second lot: the menu's highlight glides (#1), the rescan wave (#14), paint
rises in the Cart Editor (#13). This file: what is on, and the timing. The drawing is in ui.py, menu_look.py, scan_look.py,
studio.py and (the phone's touch menu) android/mobile_menu.py.

Every motion ends by time alone, and its last picture is exactly the still one. `cfg.animations` (on / off) keeps its old
meaning and place in config.json; `cfg.motion` only says Full or Calm, so old settings and older CartShelfs both still work.
"""
from __future__ import annotations

import math
import time
from .record import record   # (not dataclasses: no exec() at import, 4b)

from .profiles import PROFILES   # (here: build() runs ~10 times a frame; SP render, 2026-12-06)
from .anim import clamp, ease_in_out, ease_out_cubic, span

# what each build shows, by name ("toast", "dots", "values"). Too slow on a device = taken out here (owner). The SP ("lite")
# has those the owner OKd after a bench (SP). A new one goes in here once the owner has seen it run
BATCH_1 = ("toast", "dots", "values")                          # owner's OK 2026-11-23
BATCH_2 = ("glide", "page", "paint", "wave")                   # #1, #2, #13, #14: owner's OK 2026-11-23, from the running PC app
BATCH_3 = ("logo", "empty", "sort", "seal", "time", "star", "tab", "desk", "lamp", "wake", "bin", "door")    # #21, #19, #10, #18, #17, #5, #11, #22, #24, #12, #15, #26: owner's OK 2026-11-23
SP = ("toast", "glide", "values", "dots", "wave", "sort",       # #4, #1, #3, #7, #14, #10: owner's OK after the bench of 8f0a6bc
      "seal", "time", "star", "tab", "wake", "door")             # #18, #17, #5, #11, #12, #26: after the bench of e5f0056; #13, #21, #24, #15 stay off there
MOVES = {"lite": SP, "pc": BATCH_1 + BATCH_2 + BATCH_3 + ("bottom",),   # (the bar glides to the next cart shape's: ui.Renderer.bottom)
         "android": BATCH_1 + BATCH_2 + BATCH_3}
START = {"lite": "calm", "pc": "full", "android": "full"}      # the setting before the user picks
HELP = {"full": "Full: everything moves.",
        "calm": "Calm: today's cart animations, and changes fade. Nothing extra.",
        "off": "Off: nothing moves, the in-game menu too. Saves a little battery."}

TOAST = 0.18
VALUE = 0.11
DOTS = 0.16
GLIDE = 0.12
STEP, STEP_CALM, STEP_LATE = 0.16, 0.12, 0.01     # a page; Calm; one row after the one above
STEP_SLOW = 0.025     # its first frame takes longer: this page just is there
PAINT = 0.30
WAVE, WAVE_HOP = 0.45, 0.20    # all of it, one case's hop; fits the 0.45 s the finished rescan screen stays anyway
UNSEEN = 1.0          # a motion nobody drew for this long is over


def now() -> float:
    return time.monotonic()


_BUILDS: dict = {}     # profile name -> its build (PROFILES is fixed once loaded)


def build(cfg) -> str:
    p = getattr(cfg, "profile", "")
    b = _BUILDS.get(p)
    if b is None:
        b = _BUILDS[p] = getattr(PROFILES.get(p), "build", "lite")
    return b


def level(cfg) -> str:
    """"full", "calm" or "off"."""
    if not cfg.animations:
        return "off"
    m = getattr(cfg, "motion", "")
    return m if m in ("full", "calm") else START.get(build(cfg), "calm")


def on(cfg, what: str) -> str:
    """The level, when this build shows that motion; else ""."""
    lv = level(cfg)
    return "" if lv == "off" or what not in MOVES.get(build(cfg), ()) else lv


def choice(cfg) -> bool:
    """The setting is Full / Calm / Off (a build with none of the motions keeps On / Off)."""
    return bool(MOVES.get(build(cfg), ()))


@record
class Timed:
    """Starts when it is first drawn."""
    seconds: float
    made: float
    start: float | None = None

    def part(self, t: float) -> float:
        if self.start is None:
            self.start = t
        return clamp((t - self.start) / self.seconds)

    def running(self, t: float) -> bool:
        if self.start is None:
            return t - self.made < UNSEEN
        return t - self.start < self.seconds


# -- #4: a message slips in ----------------------------------------------------------------------------------------------

@record
class ToastIn(Timed):
    words: str = ""
    was: int = 0                 # the width it grows (or shrinks) from; 0 = its coloured bar
    width: int = 0               # as last drawn


def toast_in(cfg, toast, before, words: str, t: float):
    """The motion of a new message. `toast` = the (words, until) showing now or None, `before` = its ToastIn or None."""
    if not on(cfg, "toast"):
        return None
    showing = toast is not None and t <= toast[1]
    if showing and toast[0] == words:
        return before                                # the same again: it just stays longer
    return ToastIn(TOAST, t, words=words, was=before.width if showing and before is not None else 0)


def toast_width(m: ToastIn, full: int, bar: int, t: float) -> int:
    start = m.was or bar
    m.width = int(round(start + (full - start) * ease_out_cubic(m.part(t))))
    return m.width


# -- #7: the shelf dots ---------------------------------------------------------------------------------------------------

@record
class Dots(Timed):
    ids: tuple = ()
    old: int = 0
    new: int = 0


def dots(cfg, before, ids: tuple, old: int, new: int, t: float):
    """The marker's motion from one shelf to another; None when it just is there (round the ends, off)."""
    if not on(cfg, "dots"):
        return None
    if before is not None and before.start is None and before.ids == ids:
        old = before.old                             # several shelves quickly: one stretch, first to last
    if old == new or (len(ids) > 2 and abs(old - new) == len(ids) - 1):
        return None
    return Dots(DOTS, t, ids=ids, old=old, new=new)


def dots_running(m, t: float) -> bool:
    """Only once its dots show: until then (the shelf's name is on their line) it waits."""
    return m is not None and m.start is not None and m.running(t)


def ends(p: float, a: float, b: float, half: float) -> tuple:
    """(left, right) of the marker going from x = a to b: its front edge goes first, its back edge follows."""
    front, back = ease_in_out(span(p, 0.0, 0.65)), ease_in_out(span(p, 0.35, 1.0))
    left, right = (back, front) if b > a else (front, back)
    return a + (b - a) * left - half, a + (b - a) * right + half


# -- #3: a value rolls ----------------------------------------------------------------------------------------------------

@record
class Roll(Timed):
    item: object = None
    old: str = ""
    new: str = ""
    way: int = 1                 # 1 = the new word comes from below (Right, A), -1 = from above (Left)
    level: str = "full"
    was: object = None           # the value before (a switch's knob)
    drawn: object = None         # the two words as pictures, made once


def roll(cfg, item, old: str, new: str, way: int, was, t: float):
    lv = on(cfg, "values")
    if not lv or item.kind not in ("choice", "toggle") or old == new:
        return None
    return Roll(VALUE, t, item=item, old=old, new=new, way=way, level=lv, was=was)


def rolling(menu, item, t: float):
    """The Roll this row is in, or None."""
    m = getattr(menu, "roll", None)
    return m if m is not None and m.item is item and m.running(t) else None


# -- #1: the menu's highlight glides ---------------------------------------------------------------------------------------

@record
class Glide(Timed):
    old: int = 0                 # rows or tiles, by number
    new: int = 0
    top: int = 0                 # the page's first row when it was pressed: scrolled = no glide
    n: int = 0
    level: str = "full"
    start_at: tuple = ()         # (column, row) and colour it leaves from
    start_col: tuple = ()
    at: tuple = ()               # as last drawn
    col: tuple = ()


def glide(cfg, menu, old: int, way: str, cols: int, t: float):
    """The highlight's motion after a press moved the choice from `old`; None = just there."""
    lv = on(cfg, "glide")
    new, n = menu.sel, len(menu.items)
    if not lv or old == new or getattr(menu, "preview", False):
        return None
    if n > 2 and abs(new - old) == n - 1 and (new > old) == (way in ("up", "left")):
        return None                                  # round the ends
    before, at, col = menu.glide, (), ()
    if before is not None and before.at and before.new == old and before.running(t):
        at, col = before.at, before.col              # from where it is now
    return Glide(GLIDE, t, old=old, new=new, top=menu.top, n=n, level=lv, start_at=at or (old % cols, old // cols),
                 start_col=col)


def gliding(menu, t: float):
    """The Glide this page is drawn with, or None (moved by a mouse, scrolled, another list, over)."""
    m = getattr(menu, "glide", None)
    if m is None or m.new != menu.sel or m.top != menu.top or m.n != len(menu.items) or not m.running(t):
        return None
    return m


def glide_to(m: Glide, cols: int, old_col, new_col, t: float) -> tuple:
    """((column, row), colour) of the highlight now."""
    q = ease_out_cubic(m.part(t))
    to = (m.new % cols, m.new // cols)
    m.at = tuple(a + (b - a) * q for a, b in zip(m.start_at, to))
    m.col = tuple(int(round(a + (b - a) * q)) for a, b in zip(m.start_col or old_col, new_col))
    return m.at, m.col


# -- #2: a menu page steps in ------------------------------------------------------------------------------------------------

@record
class Step(Timed):
    way: int = 1                 # 1 = opened (from the right), -1 = Back (from the left)
    level: str = "full"


def step(cfg, old, new, way: int, t: float):
    """The motion of page `new` after a press on page `old`; None = just there (closed, the same page rebuilt)."""
    lv = on(cfg, "page")
    if not lv or new is None or new is old or new.title == old.title or getattr(new, "preview", False):
        return None
    return Step(STEP if lv == "full" else STEP_CALM, t, way=way, level=lv)


def stepping(menu, t: float):
    m = getattr(menu, "step", None)
    return m if m is not None and m.running(t) else None


def step_at(m: Step, k: int, n: int, t: float) -> tuple:
    """(how much of its way row k of `n` still has to go, how visible it is), both 0..1."""
    if m.level == "calm":
        return 0.0, m.part(t)
    late = min(STEP_LATE, STEP / 2 / max(1, n - 1)) / STEP
    q = ease_out_cubic(span(m.part(t), k * late, 1.0 - (n - 1 - k) * late))
    return 1.0 - q, q


# -- #14: the rescan wave ---------------------------------------------------------------------------------------------------

def hop(i: int, total: int, age: float) -> float:
    """How far up (0..1) case i of `total` is, `age` seconds after the scan ended."""
    late = (WAVE - WAVE_HOP) * i / (total - 1) if total > 1 else 0.0
    return math.sin(math.pi * clamp((age - late) / WAVE_HOP))


# -- #13: paint rises -------------------------------------------------------------------------------------------------------

@record
class Paint(Timed):
    old: object = None           # the cart as it was showing, flat
    new: object = None           # and repainted, once it has been drawn
    edge: object = None          # the bright edge, only where the two differ
    shown: object = None         # the last picture made
