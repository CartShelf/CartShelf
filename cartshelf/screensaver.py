"""Screensaver logic (2026-11-22, owner-approved; ideas from ES-DE's screensaver, no code or art taken).

No drawing here (see screensaver_look.py), no pygame, so it is testable with a fake clock.

Handheld ("lite" build, battery): after the idle time the screen DIMS; after a further delay it
goes BLANK. Nothing heavy is drawn. We never hold a wake lock or touch Knulli's own suspend
(15 min): the longest total here, 10 min + 2 min, ends before it, and Knulli's timer is its own.
PC build, the user's choice (cfg.screensaver_style, owner 2026-11-25): the lamp (lamp.py: mode "dim" with its own later times to black), or a slow
slideshow of the user's own scraped art already on disk (no downloads, no AI). With no art found it falls back to dim.

Using it from app.py (the UI session wires this):
    saver = screensaver.from_config(cfg, art=screensaver.collect_art(games))
    on every key / pad PRESS (not release):  if saver.note_input(): skip the event (it only woke the screen)
    once per frame:                          saver.update(busy=<launching, insert/eject, overlay, ssh-busy>)
    when drawing, after the normal frame:    screensaver_look.draw(canvas, saver, cache)
    frame limiter:                           cap = saver.fps_cap()  (None = no change)
    settings menu:                           MINUTE_CHOICES / BLANK_CHOICES + minute_label / blank_label
"""
from __future__ import annotations

import random
import time
from .record import record   # (not dataclasses: no exec() at import, 4b)

MINUTE_CHOICES = (0, 1, 3, 5, 10)      # idle minutes; 0 = off
BLANK_CHOICES = (0, 30, 60, 120)       # seconds from dim to blank (handheld); 0 = stay dim
DEFAULT_MINUTES = {"lite": 3, "pc": 5}
DEFAULT_BLANK_S = 60
STYLES = (("lamp", "Lamp on the shelf"), ("art", "Slideshow of my art"))      # PC
DARK_CHOICES = (5, 10, 30, 0)          # PC, the lamp: minutes until it is black; 0 = never
DEFAULT_DARK_M = 10


def dark_label(m: int) -> str:
    return f"{m} minutes" if m else "Never"


def style_of(cfg) -> str:
    style = getattr(cfg, "screensaver_style", "lamp")
    return style if style in dict(STYLES) else "lamp"


# Handheld (owner 2026-12-18: "I don't like when CartShelf goes fully dark", the spotlight on by default on every SP): the dim is the
# lamp (lamp.py) round the chosen cart and it never goes black, so an idle CartShelf never looks like a sleeping handheld. One row
# (Display & Sound > Screensaver look) also offers the plain dim, and the plain dim then black. Only "dim" saved as the style turns
# the spotlight off: a blank time saved before 0.9.14 doesn't (owner: the default for all SPs, nobody has to turn it on).
LITE_LOOKS = (("spot", "Spotlight"), ("dim", "Dim"), ("dark30", "Dim, dark after 30 s"), ("dark60", "Dim, dark after 1 min"),
              ("dark120", "Dim, dark after 2 min"))


def lite_look(cfg) -> str:
    if getattr(cfg, "screensaver_style", "lamp") != "dim":
        return "spot"
    blank = nearest(getattr(cfg, "screensaver_blank_s", 0) or 0, BLANK_CHOICES, 0)
    return f"dark{blank}" if blank else "dim"


def lite_blank(cfg) -> int:
    """Seconds from the dim to black on the handheld: 0 with the spotlight (it stays until the handheld sleeps)."""
    look = lite_look(cfg)
    return int(look[4:]) if look.startswith("dark") else 0


def lite_spotlight(cfg) -> bool:
    return lite_look(cfg) == "spot"


def dark_s(cfg) -> int:
    return nearest(getattr(cfg, "screensaver_dark_m", DEFAULT_DARK_M), DARK_CHOICES, DEFAULT_DARK_M) * 60

OFF, DIM, BLANK, SHOW = "off", "dim", "blank", "show"
FPS = {OFF: None, DIM: 10, BLANK: 4, SHOW: 30}

HOLD = 12.0        # seconds a picture is on screen (including its crossfade into the next)
FADE = 1.5         # crossfade, and the fade in from black when the show starts
MAX_ART = 200
ART_EXTS = (".png", ".jpg", ".jpeg")


def minute_label(m: int) -> str:
    return "Off" if not m else ("1 minute" if m == 1 else f"{m} minutes")


def blank_label(s: int) -> str:
    if not s:
        return "Never (stay dim)"
    return f"{s} seconds" if s < 60 else ("1 minute" if s == 60 else f"{s // 60} minutes")


def nearest(value, choices, default):
    """A saved value snapped to a valid choice (hand-edited config.json can hold anything)."""
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return v if v in choices else min(choices, key=lambda c: abs(c - v))


@record(frozen=True)
class Art:
    path: object       # Path of a picture already on disk
    title: str = ""
    system: str = ""   # system display name for the caption


def collect_art(games, limit: int = MAX_ART, rng=None) -> list:
    """The user's own pictures for the slideshow: every picture each game has (`choices`, else its
    label). Only the paths are kept; files are opened one at a time while showing. A random
    sample when there are more than `limit`."""
    rng = rng or random.Random()
    seen, out = set(), []
    for g in games:
        pics = [p for _, p in (getattr(g, "choices", ()) or ())] or [getattr(g, "label", None)]
        for p in pics:
            if p is None or not str(p).lower().endswith(ART_EXTS) or p in seen:
                continue
            seen.add(p)
            sysname = getattr(getattr(g, "system", None), "name", "") or ""
            out.append(Art(p, getattr(g, "title", ""), sysname))
    if len(out) > limit:
        out = rng.sample(out, limit)
    return out


@record(frozen=True)
class Slide:
    art: Art
    dx: float          # pan direction, -1..1
    dy: float
    zoom_in: bool
    corner: int        # caption corner 0..3, moves each picture (burn-in)


@record(frozen=True)
class Frame:
    cur: Slide
    p: float                   # 0..1 progress of the current slide (pan / zoom)
    nxt: Slide | None = None   # during the crossfade
    fade: float = 0.0          # 0..1 how much of `nxt` is visible
    np: float = 0.0            # progress of the next slide
    veil: float = 0.0          # 1..0 black fade-in at the start of the show


class Slideshow:
    """Shuffled order, fixed timing: picture i starts at i*(HOLD) and crossfades into i+1 during
    its last FADE seconds. Pure function of elapsed time, so frames are reproducible."""

    def __init__(self, art, rng=None):
        self.rng = rng or random.Random()
        self.pool = list(art)
        self.slides: list = []
        self.offset = 0            # slides dropped so far shift the timeline
        self._last_art = None
        self._extend()

    def __bool__(self):
        return bool(self.pool)

    def _extend(self):
        if not self.pool:
            return
        order = self.pool[:]
        self.rng.shuffle(order)
        if self._last_art is not None and len(order) > 1 and order[0] is self._last_art:
            order.append(order.pop(0))
        for a in order:
            self.slides.append(Slide(a, self.rng.uniform(-1, 1), self.rng.uniform(-1, 1),
                                     self.rng.random() < 0.5, (len(self.slides) + self.rng.randint(1, 3)) % 4))
        self._last_art = order[-1]

    def slide(self, i: int) -> Slide:
        while i >= len(self.slides):
            self._extend()
        return self.slides[i]

    def drop(self, path):
        """A picture failed to open: remove it from the pool and the not-yet-shown slides."""
        self.pool = [a for a in self.pool if a.path != path]
        self.slides = [s for s in self.slides if s.art.path != path]

    def frame(self, t: float) -> Frame | None:
        if not self.pool:
            return None
        t = max(0.0, t)
        i = int(t // HOLD)
        local = t - i * HOLD
        cur = self.slide(i)
        p = local / (HOLD + FADE)
        veil = max(0.0, 1.0 - t / FADE)
        if local > HOLD - FADE:
            f = (local - (HOLD - FADE)) / FADE
            return Frame(cur, p, self.slide(i + 1), f, (local - (HOLD - FADE)) / (HOLD + FADE), veil)
        return Frame(cur, p, None, 0.0, 0.0, veil)

    def upcoming(self, t: float):
        """The picture after the current one (so the look can open it ahead of the fade)."""
        return self.slide(int(max(0.0, t) // HOLD) + 1).art.path if self.pool else None


class Saver:
    def __init__(self, mode: str = DIM, minutes: int = 3, blank_s: int = DEFAULT_BLANK_S,
                 clock=time.monotonic, art=(), rng=None, on_change=None, blank_choices=BLANK_CHOICES):
        self.mode = mode if mode in (DIM, SHOW) else DIM
        self.minutes = nearest(minutes, MINUTE_CHOICES, 3)
        self.blank_choices = blank_choices
        self.blank_s = nearest(blank_s, blank_choices, DEFAULT_BLANK_S)
        self.clock = clock
        self.rng = rng
        self.on_change = on_change   # (old, new): the UI may lower the real backlight on "dim" / "blank"
        self.state = OFF
        self.slideshow = Slideshow(art, rng) if (self.mode == SHOW and art) else None
        now = clock()
        self.last_input = now
        self.since = now             # when the current state began
        self.started = now           # when the first state after OFF began (the show's clock)

    @property
    def active(self) -> bool:
        return self.state != OFF

    def set_options(self, minutes=None, blank_s=None):
        if minutes is not None:
            self.minutes = nearest(minutes, MINUTE_CHOICES, self.minutes)
        if blank_s is not None:
            self.blank_s = nearest(blank_s, self.blank_choices, self.blank_s)
        if not self.minutes and self.active:
            self._go(OFF)

    def set_mode(self, mode: str, art=()) -> None:
        """Another style (PC). One that is up ends."""
        self.mode = mode if mode in (DIM, SHOW) else DIM
        self.set_art(art)
        if self.active:
            self._go(OFF)

    def set_art(self, art):
        art = list(art)
        self.slideshow = Slideshow(art, self.rng) if (self.mode == SHOW and art) else None

    def _go(self, new):
        old, self.state = self.state, new
        now = self.clock()
        self.since = now
        if old == OFF:
            self.started = now
        if new != old and self.on_change:
            self.on_change(old, new)

    def note_input(self) -> bool:
        """Call on every key / pad press. True = this press only woke the screen: don't act on it."""
        self.last_input = self.clock()
        if self.state == OFF:
            return False
        self._go(OFF)
        return True

    def update(self, busy: bool = False):
        """Once per frame. `busy` (a game is launching, an insert / eject runs, a menu overlay, a
        scan, the SSH-busy pill) keeps the screensaver away and wakes it (that wake swallows nothing)."""
        now = self.clock()
        if busy or not self.minutes:
            self.last_input = now
            if self.state != OFF:
                self._go(OFF)
            return
        idle = now - self.last_input
        if self.state == OFF:
            if idle >= self.minutes * 60:
                self._go(SHOW if self.slideshow else DIM)
        elif self.state == DIM and self.blank_s and now - self.since >= self.blank_s:
            self._go(BLANK)

    def fps_cap(self):
        """Frames per second the app may drop to while this is up (None = leave it alone)."""
        return FPS[self.state]

    def frame(self) -> Frame | None:
        """The slideshow frame now, or None (off / dim / blank / no art)."""
        if self.state != SHOW or not self.slideshow:
            return None
        return self.slideshow.frame(self.clock() - self.started)

    def upcoming(self):
        if self.state != SHOW or not self.slideshow:
            return None
        return self.slideshow.upcoming(self.clock() - self.started)


def build_of(cfg) -> str:
    prof = getattr(cfg, "profile", None)
    if isinstance(prof, str):
        from . import profiles
        prof = profiles.PROFILES.get(prof)
    return getattr(prof, "build", "lite") or "lite"


def from_config(cfg, art=(), clock=time.monotonic, on_change=None, rng=None) -> Saver:
    """Config keys: screensaver_minutes, screensaver_blank_s (both optional; defaults per build); on the PC screensaver_style and screensaver_dark_m.
    The handheld only dims / blanks."""
    build = build_of(cfg)
    minutes = getattr(cfg, "screensaver_minutes", None)
    if minutes is None:
        minutes = DEFAULT_MINUTES.get(build, 3)
    if build == "pc":
        return Saver(SHOW if style_of(cfg) == "art" else DIM, minutes, dark_s(cfg), clock, art, rng, on_change, tuple(m * 60 for m in DARK_CHOICES))
    if build == "lite":
        return Saver(DIM, minutes, lite_blank(cfg), clock, art, rng, on_change)
    blank = getattr(cfg, "screensaver_blank_s", None)
    return Saver(DIM, minutes, DEFAULT_BLANK_S if blank is None else blank, clock, art, rng, on_change)
