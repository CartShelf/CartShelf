"""The Console Editor (owner's #27, step 3, 2026-11-23): one console's colour, like the Cart Editor. Opened with Y on the Systems page, or from
Look > Theme > Cart & console colours > a system. The console lies large on the desk with its bottom bar under it; both show the colour you are on.
On the colours moving only shows, A keeps it and goes on to the Finish tile, B forgets what only showed (owner, 2026-11-24; a finger's tap keeps at once).

Tiles: Colour (as drawn, the known presets, custom), Finish, Custom (the sliders), Systems page (follows or not). X = as drawn again, at once.
Every kept change is saved at once (console_colours.Setting, the menu page's). Where paint rises in the Cart Editor (motion.py, #13) it does here.
It lives in App.studio, with the Cart Editor's rules for everything that asks whether a whole-screen editor is open; `game` is None.
Upright screens (compact_look) have the desk above and the panel below, with words and places for a finger; a phone held sideways has those
too while a finger is used (Android's check, 2026-11-23: the hints were too small and lay in the gesture strip).
"""
from __future__ import annotations

import copy

import pygame

from . import anim, console_colours as cc, logo, motion, pointer, studio
from . import menu_look as ml
from .art import ellipsize, font, text
from .scale import px as P

COLS, TILE_COLS, STEP = 4, 2, 5
STAGE = 0.46                            # upright: the desk's part of the height
SHORT, SIDE = 600, 0.42                 # dp: a lower screen (the Flip's cover, square ones) has the desk at the left, this part of the width
TOUCH = 48                              # dp: a place for a finger


def offered(sid: str) -> bool:
    return bool(sid) and (cc.drawn_body(sid) is not None or cc.has_console(sid))


class ConsoleEditor:
    game = None                          # App.studio: not the Cart Editor
    busy = False
    shelf_only = False
    grid_cols = COLS
    chip = 60                            # handheld units: a row of the colour grid (cart_bar.py's is lower)

    def __init__(self, app, sid: str):
        self.app, self.sid = app, sid
        self.it = cc.Setting(app, sid)
        self.page = "list"               # "list", "colour", "custom"
        self.sel = 0                     # the tile
        self.row = 0                     # the slider
        self.paint = None                # motion.Paint while a new colour rises
        self.version = 0
        self.kept = None                 # (what it was drawn for, the desk's picture)
        self.cols = COLS                 # the grid's, as drawn
        self.grid = self._place()

    # -- what there is

    @property
    def title(self) -> str:
        from .menus import system_of
        try:
            return system_of(self.app, self.sid).name
        except StopIteration:
            return self.sid

    def tiles(self) -> list:
        """[(id, name, icon, what it is now)]"""
        it = self.it
        out = [("colour", "Colour", "colour", self.name_shown()), ("finish", "Finish", "favorite", dict(cc.FINISHES)[it.finish]),
               ("custom", "Custom", "interface", "Hue, richness, light")]
        if cc.drawn_body(self.sid) is not None and cc.has_console(self.sid):
            out.append(("page", "Systems page", "display", "Follows" if it.follows else "As drawn"))
        return out

    def name_shown(self) -> str:
        return {cc.DRAWN: "As drawn", cc.CUSTOM: "Custom"}.get(self.it.name, self.it.name)

    def colours(self) -> list:
        """[(name, "#rrggbb", finish)] of the grid."""
        return [(cc.DRAWN, cc.start_colour(self.sid), cc.SOLID)] + list(cc.palette(self.sid)) + [(cc.CUSTOM, None, None)]

    def _place(self) -> int:
        return next(i for i, c in enumerate(self.colours()) if c[0] == self.it.name)

    # -- what is kept, and what only shows

    @property
    def picked(self) -> int:
        """The place of the colour that is kept."""
        return self._place()

    def colour_shown(self):
        """(colour, finish) of the place in the grid when that only shows so far, (None, None) = as drawn; None = what is kept shows."""
        if self.grid == self.picked:
            return None
        name, colour, finish = self.colours()[self.grid]
        return (None, None) if name == cc.DRAWN else None if name == cc.CUSTOM else (colour, finish)

    def shown(self):
        return self.colour_shown() if self.page == "colour" else None

    def theme_shown(self):
        """The theme as it is drawn with: the real one, or a copy with what only shows."""
        got = self.shown()
        if got is None:
            return self.app.theme
        theme = copy.copy(self.app.theme)
        table = theme.console_systems if isinstance(theme.console_systems, dict) else {}
        theme.console_systems = {k: v for k, v in table.items() if k != self.sid}
        if got[0] is not None:
            page = {"page": False} if cc.entry(self.app.theme, self.sid).get("page") is False else {}
            theme.console_systems[self.sid] = {"colour": got[0], "finish": got[1], **page}
            if cc.drawn_body(self.sid) is not None:
                theme.bar_style = "system"
        return theme

    def done(self) -> None:
        self.page = "list"
        self.app.sounds.play("back")

    def back_to_picked(self) -> None:
        self.change(lambda: setattr(self, "grid", self.picked))

    # -- buttons

    def action(self, a: str) -> None:
        snd = self.app.sounds.play
        if self.page == "list":
            tiles = self.tiles()
            self.sel = min(self.sel, len(tiles) - 1)
            step = {"left": -1, "right": 1, "up": -TILE_COLS, "down": TILE_COLS}.get(a)
            if step is not None:
                nxt = self.sel + step
                if a in ("left", "right"):
                    nxt %= len(tiles)
                if 0 <= nxt < len(tiles) and nxt != self.sel:
                    self.sel = nxt
                    snd("move")
            elif a == "a":
                what = tiles[self.sel][0]
                if what == "finish":
                    self.change(self.it.next_finish)
                    snd("change")
                elif what == "page":
                    self.change(lambda: self.it.set_follows(not self.it.follows))
                    snd("toggle")
                else:
                    self.open(what)
                    snd("select")
            elif a == "x":
                self.change(self.it.reset)
                snd("back")
            elif a in ("b", "y", "start"):
                self.app.close_studio()
                snd("back")
        elif self.page == "colour":
            items = self.colours()
            step = {"left": -1, "right": 1, "up": -self.cols, "down": self.cols}.get(a)
            if step is not None:
                nxt = self.grid + step
                if 0 <= nxt < len(items):
                    self.change(lambda: setattr(self, "grid", nxt))
                    snd("move")
            elif a == "a" and items[self.grid][0] == cc.CUSTOM:
                self.open("custom")
                snd("select")
            elif a == "a" and not by_finger(self.app):
                if self.grid != self.picked:
                    self.change(lambda: self.it.pick(items[self.grid][0]), rise=False)       # (it shows already)
                self.page = "list"
                self.sel = next(i for i, t in enumerate(self.tiles()) if t[0] == "finish")
                snd("select")
            elif a in ("a", "b"):
                if self.shown() is not None:
                    self.back_to_picked()
                self.page = "list"
                snd("back")
        elif self.page == "custom":
            if a in ("up", "down"):
                self.row = (self.row + (1 if a == "down" else -1)) % len(cc.SLIDERS)
                snd("move")
            elif a in ("left", "right"):
                self.slide(self.row, self.it.hsv[self.row] + (STEP if a == "right" else -STEP))
                snd("change")
            elif a in ("a", "b"):
                self.page = "list"
                snd("back")

    def open(self, page: str) -> None:
        self.page = page
        if page == "colour":
            self.grid = self._place()

    def choose(self, i: int) -> None:
        self.grid = i
        self.change(lambda: self.it.pick(self.colours()[i][0]))

    def slide(self, i: int, value: float) -> None:
        self.row = i
        hi = cc.SLIDERS[i][1]
        value = max(0, min(hi, int(round(value / STEP)) * STEP))
        if value != self.it.hsv[i]:
            self.change(lambda: self.it.set_hsv(i, value), rise=False)

    def change(self, do, rise: bool = True) -> None:
        """`do` changes the colour: the new paint rises over the old (not under a moving slider)."""
        old = None
        if rise and motion.on(self.app.cfg, "paint") and self.kept is not None:
            p = self.paint
            old = p.shown if p is not None and p.running(motion.now()) and p.shown is not None else self.kept[1]
        do()
        self.version += 1
        self.paint = motion.Paint(motion.PAINT, motion.now(), old=old) if old is not None else None


# -- the desk: the console and its bar -----------------------------------------------------------------------------------------

STRIP, WHOLE, NONE = "strip", "whole", "none"          # the bar in the desk's picture: its middle with words, the whole width at the foot, not there


def bar_height(sid: str) -> int:
    from . import bars
    return P(bars.LAYER_H) if cc.drawn_body(sid) is not None else 0


def draw_bar(c, st, at, width: int) -> None:
    """The console's bar (no clock, no battery) at `at`, as drawn `width` wide: the middle of it when `at` is narrower."""
    from . import bars
    bars.CHOSEN[0] = st.theme_shown()
    slot = bars.fitted_width(st.sid) if bars.CONSOLE_BARS[st.sid]["entry"][0] == "rect" else None
    layers = bars._console_layers(st.sid, slot, width)
    part = pygame.Rect((width - at.w) // 2, 0, at.w, at.h)
    for name in ("back", "front"):
        c.blit(layers[name], at.topleft, part)
    bars.CHOSEN[0] = st.app.theme


def pictures(r, st):
    """The Systems page's pictures, or, while a colour only shows, others with it (nothing of it is kept)."""
    theme = st.theme_shown()
    if theme is st.app.theme:
        return r.consoles
    made = r.make_consoles()
    made.colour = lambda sid, pic: cc.recolour(pic, sid, *cc.chosen(theme, sid)) if cc.follows(theme, sid) else pic
    return made


def stage(r, st: ConsoleEditor, w: int, h: int, big: int | None = None, bar: str = STRIP) -> pygame.Surface:
    """The console and its bottom bar (STRIP, WHOLE, NONE), see-through around them; `w` x `h`."""
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    bar_h = bar_height(st.sid) if bar != NONE else 0
    words = P(24) if bar == STRIP else 0
    room = h - ((bar_h + words + (P(22) if bar == STRIP else 0)) if bar_h else 0)
    consoles = pictures(r, st)
    aspect = consoles.aspect(st.sid)
    tall = min(room * 0.80, w * 0.76 / aspect, big or 10 ** 6)
    pic = consoles.get_exact(st.sid, max(8, int(round(tall / 4)) * 4))
    s.blit(pic, pic.get_rect(center=(w // 2, int(room * 0.52))))
    if bar_h and bar == WHOLE:
        draw_bar(s, st, pygame.Rect(0, h - bar_h, w, bar_h), max(w, bar_least()))
    elif bar_h:
        y = h - bar_h - words
        at = pygame.Rect(P(16), y, w - P(32), bar_h)
        draw_bar(s, st, at, max(w, P(720)))
        pygame.draw.rect(s, (0, 0, 0), at, max(1, P(1)))
        t = text(P(13), "Its bottom bar", (190, 184, 170))
        s.blit(t, ((w - t.get_width()) // 2, y + bar_h + P(6)))
    return s


def bar_least() -> int:
    """A bar is never drawn narrower than that (a bigger one's middle is shown instead): its slot and its marks would meet."""
    return P(470)


def _stage(r, st: ConsoleEditor, w: int, h: int, bar: str = STRIP) -> pygame.Surface:
    """As it is drawn now: kept until something changes; new paint on its way up."""
    key = (st.version, w, h, bar)
    if st.kept is None or st.kept[0] != key:
        st.kept = (key, stage(r, st, w, h, bar=bar))
    new, m = st.kept[1], st.paint
    if m is None:
        return new
    t = motion.now()
    if m.new is None and m.old.get_size() == new.get_size():
        m.new, m.edge = new, studio._paint_edge(m.old, new)
    if m.edge is None or m.new is not new or not m.running(t):
        st.paint = None
        return new
    y = h - int(round(h * anim.ease_in_out(m.part(t))))
    below = pygame.Rect(0, y, w, h - y)
    frame = m.old.copy()
    frame.fill((0, 0, 0, 0), below)
    frame.blit(new, below, below)
    if 0 < y < h:
        line = pygame.Rect(0, y, w, max(2, h // 160))
        frame.blit(m.edge, line, line)
    m.shown = frame
    return frame


# -- the panel ------------------------------------------------------------------------------------------------------------------

def by_finger(app) -> bool:
    """Android, and the last input was a finger."""
    ptr = getattr(app, "pointer", None)
    return getattr(app, "build", "") == "android" and ptr is not None and ptr._touch(app)


class Box:
    """Where the panel's things go and how large: the wide layout in the handheld's units; upright, and sideways under a finger, in the
    screen's own (dp): `upright` is True for both, `side` = the desk is at the left. `bar`: the height of a bottom bar over the whole width (owner,
    2026-11-24); `self.bar` = where it goes: sideways at the screen's bottom (bench, panel and keys end above it), upright at the panel's top."""

    def __init__(self, r, app, bar: int = 0):
        from . import compact_look
        w, h = r.w, r.h
        wide = not compact_look.is_compact(w, h)
        self.upright = not wide or by_finger(app)
        self.side = False
        self.bar = None
        if self.upright:
            d, (left, top, right, low), ts = compact_look.metrics(app, w)
            self.d, self.ts = d, ts
            m = int(14 * d)
            foot = int(max(52 * d, 16 * d * ts * 1.3 + 12 * d))
            self.side = wide or (h - top - low) / d < SHORT
            if bar and self.side:
                self.bar, low = pygame.Rect(0, h - bar, w, bar), max(low, bar)
            if self.side:
                x, y = int(left + (w - left - right) * SIDE), top
                self.stage = pygame.Rect(left, top, x - left, h - top - low)
                self.panel = pygame.Rect(x, 0, w - x, h - bar)
                x += int(10 * d)
            else:
                x, y = left + m, int(top + (h - top - low) * STAGE)
                self.stage = pygame.Rect(0, top, w, y - top)
                self.panel = pygame.Rect(0, y, w, h - y)
                if bar:
                    self.bar = pygame.Rect(0, y - bar, w, bar)
            self.foot = pygame.Rect(x, h - low - foot - int(6 * d), w - right - m - x, foot)
            self.head = (x, y + int(10 * d))
            if wide:                                        # one line of words: every dp counts
                y = self.head[1] + font(self.size(0, 16)).get_linesize() + int(6 * d)
            else:
                y = self.head[1] + font(self.size(22, 19)).get_linesize() + font(self.size(15, 14)).get_linesize() + int(8 * d)
            self.wide = wide
            self.area = pygame.Rect(x, y, self.foot.w, max(1, self.foot.y - int(10 * d) - y))
        else:
            off = w - P(720)
            x = P(studio.PANEL_X) + off
            self.d, self.ts, self.wide = None, 1.0, True
            self.stage = pygame.Rect(0, 0, x, h - P(44))
            self.panel = pygame.Rect(x, 0, w - x, h)
            self.foot = None
            self.head = (x + P(14), P(14))
            self.area = pygame.Rect(x + P(16), P(84), w - x - P(32), P(330))

    def size(self, units: float, dp: float) -> int:
        """A text size or a length: handheld units, or dp upright."""
        return max(8, int(dp * self.d * self.ts)) if self.upright else P(units)

    def gap(self, units: float, dp: float) -> int:
        return int(dp * self.d) if self.upright else P(units)


def _fit(words: str, size: int, colour, room: float) -> pygame.Surface:
    while size > 9 and font(size).size(words)[0] > room:
        size -= 1
    return text(size, ellipsize(words, font(size), room), colour)


def _header(c, st, b: Box) -> None:
    x, y = b.head
    if b.upright and b.wide:                                     # sideways: the system, and on its page the colour
        items = st.colours()
        now = {cc.DRAWN: "As drawn", cc.CUSTOM: "Custom"}.get(items[st.grid][0], items[st.grid][0]) if st.page == "colour" else "Console Editor"
        s = _fit(now, b.size(0, 14), ml.GREY if st.page != "colour" else ml.CREAM, b.area.w * 0.45)
        t = _fit(st.title, b.size(0, 16), ml.CREAM, b.area.w - s.get_width() - b.gap(0, 10))
        c.blit(t, (x, y))
        c.blit(s, (b.area.right - s.get_width(), y + (t.get_height() - s.get_height()) // 2))
        return
    if b.upright:
        t = _fit("Console Editor", b.size(22, 19), ml.CREAM, b.area.w)
        c.blit(t, (x, y))
        s = _fit(st.title, b.size(15, 14), ml.GREY, b.area.w)
        c.blit(s, (x, y + t.get_height()))
        return
    mark = ml._keep(("editor-logo", P(1000)), lambda: logo.draw(0.26))
    c.blit(mark, (x, y))
    t = text(P(22), "Console Editor", ml.CREAM)
    c.blit(t, (x + P(96), P(30) - t.get_height() // 2))
    s = _fit(st.title, P(15), ml.GREY, b.panel.right - x - P(110))
    c.blit(s, (x + P(96), P(54) - s.get_height() // 2))


def _tiles(c, st, b: Box) -> None:
    tiles = st.tiles()
    st.sel = min(st.sel, len(tiles) - 1)
    g = b.gap(10, 8)
    tw = (b.area.w - g) // TILE_COLS
    rows = 2
    th = min(b.gap(112, 124), (b.area.h - (rows - 1) * g) // rows)
    for i, (_, name, icon, now) in enumerate(tiles):
        rect = pygame.Rect(b.area.x + (i % TILE_COLS) * (tw + g), b.area.y + (i // TILE_COLS) * (th + g), tw, th)
        chosen = i == st.sel
        pygame.draw.rect(c, ml.CREAM if chosen else ml.TILE, rect, border_radius=b.gap(14, 14))
        ic = ml.icon(icon, ml.colour(i))
        t = _fit(name, b.size(16, 16), ml.INK if chosen else ml.CREAM, tw - b.gap(12, 14))
        s = _fit(now, b.size(13, 13), (90, 92, 100) if chosen else ml.GREY, tw - b.gap(12, 14))
        left = th - t.get_height() - s.get_height() - b.gap(4, 3)
        if left >= ic.get_height() + b.gap(8, 6):               # (a short screen: only the words)
            y = rect.y + (left - ic.get_height()) // 2
            c.blit(ic, (rect.centerx - ic.get_width() // 2, y))
            y = rect.y + left - b.gap(4, 4)
        else:
            y = rect.y + left // 2
        c.blit(t, (rect.centerx - t.get_width() // 2, y))
        c.blit(s, (rect.centerx - s.get_width() // 2, y + t.get_height() + b.gap(2, 1)))
        pointer.hit(rect, "press", lambda i=i: (setattr(st, "sel", i), st.app.on_action("a")))
    if not b.upright:
        t = text(P(15), "X: back to as drawn", ml.GREY)
        c.blit(t, (b.panel.centerx - t.get_width() // 2, b.area.y + 2 * (th + g) + P(10)))


def _grid(c, st, b: Box) -> None:
    items = st.colours()
    named = not (b.upright and b.wide)                           # sideways under a finger the header has the colour's name
    name_h = b.size(18, 17) + b.gap(14, 12) if named else 0
    st.cols = cols = st.grid_cols
    if not named:                                                # as few columns as leave the rows room for a finger
        while (b.area.h // -(-len(items) // cols)) < TOUCH * b.d and b.area.w // (cols + 1) >= TOUCH * b.d:
            cols += 1
        st.cols = cols
    rows = (len(items) + cols - 1) // cols
    cw = b.area.w // cols
    ch = min(b.gap(st.chip, 66), max(1, (b.area.h - name_h) // rows))
    rad = int(min(b.gap(17, 22), cw * 0.40, ch * 0.40))
    kept = st.picked                                             # (where you are only shows, until A)
    for i, (name, colour, finish) in enumerate(items):
        x, y = b.area.x + (i % cols) * cw + cw // 2, b.area.y + (i // cols) * ch + ch // 2
        if name == cc.CUSTOM:
            wheel = ml._keep(("console-wheel", rad), lambda: _wheel(rad))
            c.blit(wheel, wheel.get_rect(center=(x, y)))
        else:
            pygame.draw.circle(c, cc.parse(colour), (x, y), rad)
            pygame.draw.circle(c, (70, 72, 84), (x, y), rad, max(1, P(1)))
            if finish == cc.CLEAR:                               # the light on clear plastic
                q = int(rad * 0.68)
                pygame.draw.arc(c, (255, 255, 255), (x - q, y - q, 2 * q, 2 * q), 0.7, 2.3, max(2, rad // 8))
        if i == st.grid and (getattr(st, "focus", "grid") == "grid" or by_finger(st.app)):
            pygame.draw.circle(c, ml.CREAM, (x, y), rad + max(3, rad // 4), max(2, rad // 7))
        if i == kept and not by_finger(st.app):
            _tick(c, x, y, rad, colour)
        pointer.hit((x - cw // 2, y - ch // 2, cw, ch), "press", lambda i=i: _tapped(st, i))
    if not named:
        return
    y = b.area.y + rows * ch + b.gap(8, 6)
    t = _fit({cc.DRAWN: "As drawn", cc.CUSTOM: "Custom: A for the sliders" if not b.upright else "Custom"}.get(items[st.grid][0], items[st.grid][0]),
             b.size(18, 17), ml.CREAM, b.area.w)
    c.blit(t, (b.area.centerx - t.get_width() // 2, y))


def _tick(c, x: int, y: int, rad: int, colour) -> None:
    """The one that is kept, dark on a light colour."""
    k = rad / 17
    ink = ml.INK if colour and cc.luminance(cc.parse(colour)) > .3 else ml.CREAM
    pts = [(x - 7 * k, y + 0 * k), (x - 2 * k, y + 5 * k), (x + 7 * k, y - 5 * k)]
    if colour is None:                                           # the wheel: dark under it
        pygame.draw.lines(c, ml.INK, False, pts, max(4, round(6 * k)))
    pygame.draw.lines(c, ink, False, pts, max(2, round(3 * k)))


def _tapped(st, i: int) -> None:
    """A click / tap on a colour keeps it and stays; on Custom: its sliders; on the kept one again: done."""
    st.focus = "grid"                    # (cart_bar.py has other rows)
    if st.colours()[i][0] == cc.CUSTOM:
        if i != st.picked:
            st.choose(i)
        elif i != st.grid:
            st.back_to_picked()
        st.app.on_action("a")            # (acts where the ring is)
    elif i == st.picked and i == st.grid:
        st.done()
    elif i == st.picked:                 # a pad or the wheel had moved on: back to it
        st.back_to_picked()
        st.app.sounds.play("move")
    else:
        st.choose(i)
        st.app.sounds.play("move")


def _wheel(rad: int) -> pygame.Surface:
    import colorsys
    k = 3
    n = 2 * rad * k
    s = pygame.Surface((n, n), pygame.SRCALPHA)
    v = pygame.math.Vector2(rad * k, 0)
    for a in range(0, 360, 6):
        col = tuple(int(q * 255) for q in colorsys.hsv_to_rgb(a / 360, 0.75, 0.92))
        mid = pygame.math.Vector2(n / 2, n / 2)
        pygame.draw.polygon(s, col, [mid, mid + v.rotate(a), mid + v.rotate(a + 7)])
    return pygame.transform.smoothscale(s, (2 * rad, 2 * rad))


def _sliders(c, st, b: Box) -> None:
    hsv = st.it.hsv
    n = len(cc.SLIDERS)
    rh = min(b.gap(58, 34) + (font(b.size(17, 16)).get_linesize() + b.gap(0, 22) if b.upright else 0), b.area.h // n)
    key = b.gap(0, TOUCH) if b.upright else 0                    # upright: - and + at the ends
    if b.upright and b.wide:
        rh = b.area.h // n
    for i, (name, hi, unit) in enumerate(cc.SLIDERS):
        y = b.area.y + i * rh
        chosen = i == st.row
        low = b.upright and b.wide                               # - and + the whole row high, the words between them
        ends = key + b.gap(0, 8) if low else 0
        t = _fit(name, b.size(17, 16), ml.CREAM if chosen else ml.GREY, (b.area.w - 2 * ends) * 0.6)
        c.blit(t, (b.area.x + ends, y))
        v = text(b.size(15, 14), f"{hsv[i]}{unit}", ml.CREAM if chosen else ml.GREY)
        c.blit(v, (b.area.right - ends - v.get_width(), y + (t.get_height() - v.get_height()) // 2))
        mid = y + t.get_height() + max(0, rh - t.get_height()) // 2 - b.gap(0, 2) if low else y + t.get_height() + max(b.gap(12, 12), (min(key, rh - t.get_height()) // 2 if key else 0))
        bar = pygame.Rect(b.area.x + key + (b.gap(0, 8) if key else 0), mid - b.gap(4, 4), b.area.w - 2 * key - (2 * b.gap(0, 8) if key else 0), b.gap(8, 8))
        pygame.draw.rect(c, (60, 62, 72), bar, border_radius=bar.h // 2)
        at = int(bar.w * hsv[i] / hi)
        pygame.draw.rect(c, ml.colour(i), (bar.x, bar.y, max(bar.h, at), bar.h), border_radius=bar.h // 2)
        pygame.draw.circle(c, ml.CREAM, (bar.x + at, mid), b.gap(9, 11))
        pointer.hit((bar.x, y, bar.w, rh), "slider", lambda f, i=i, hi=hi: st.slide(i, f * hi))
        if key:
            tall = min(rh - b.gap(0, 6), b.gap(0, 56)) if low else min(key, rh - t.get_height())
            for x, sign in ((b.area.x, -1), (b.area.right - key, 1)):
                k = pygame.Rect(x, y + (rh - tall) // 2 if low else mid - tall // 2, key, tall)
                pygame.draw.rect(c, ml.TILE, k, border_radius=b.gap(0, 12))
                q = b.gap(0, 8)
                pygame.draw.line(c, ml.CREAM, (k.centerx - q, mid), (k.centerx + q, mid), max(2, b.gap(0, 2)))
                if sign > 0:
                    pygame.draw.line(c, ml.CREAM, (k.centerx, mid - q), (k.centerx, mid + q), max(2, b.gap(0, 2)))
                pointer.hit(k, "press", lambda i=i, sign=sign: st.slide(i, st.it.hsv[i] + sign * STEP))
    y = b.area.y + n * rh + b.gap(6, 2)
    t = _fit("Moving one makes it Custom", b.size(14, 13), ml.GREY, b.area.w)
    if y + t.get_height() <= b.area.bottom:
        c.blit(t, (b.area.centerx - t.get_width() // 2, y))


def _foot(c, st, b: Box) -> None:
    """Upright: Reset (on the first page) and Done, by the thumb."""
    keys = [("Done", "b")] if st.page != "list" else [("Reset", "x"), ("Done", "b")]
    if st.shown() is not None:                                   # a pad on an upright screen: b forgets what only shows
        keys = [("Back", "b")]
    g = b.gap(0, 8)
    w = (b.foot.w - (len(keys) - 1) * g) // len(keys)
    for k, (words, act) in enumerate(keys):
        rect = pygame.Rect(b.foot.x + k * (w + g), b.foot.y, w, b.foot.h)
        main = act == "b"
        pygame.draw.rect(c, ml.CREAM if main else ml.TILE, rect, border_radius=b.gap(0, 16))
        t = _fit(words, b.size(0, 16), ml.INK if main else ml.CREAM, w - b.gap(0, 16))
        c.blit(t, t.get_rect(center=rect.center))
        pointer.hit(rect, "action", act)


def draw(r, c, app, st: ConsoleEditor) -> None:
    if by_finger(app) and st.shown() is not None:                # a pad had moved there: a finger's tap keeps at once, nothing only shows
        st.back_to_picked()
    b = Box(r, app, bar_height(st.sid))
    c.blit(studio.mat(r.w, r.h, panel=False, style=getattr(app.cfg, "backdrop", "walnut")), (0, 0))
    veil = pygame.Surface(b.panel.size, pygame.SRCALPHA)
    veil.fill(studio.PANEL)
    c.blit(veil, b.panel)
    c.blit(_stage(r, st, *b.stage.size, STRIP if b.bar is None else NONE if b.side else WHOLE), b.stage)
    if b.bar is not None and b.side:
        draw_bar(c, st, b.bar, max(b.bar.w, bar_least()))
    _header(c, st, b)
    {"list": _tiles, "colour": _grid, "custom": _sliders}[st.page](c, st, b)
    if b.upright:
        _foot(c, st, b)
        return
    what = st.tiles()[st.sel][0]
    if st.page == "list":
        ml.hints(c, [("B", "Back"), ("A", "Change" if what in ("finish", "page") else "Open"), ("X", "Reset")])
    elif st.page == "custom":
        ml.hints(c, [("B", "Back"), ("< >", "Change")])
    else:
        ml.hints(c, [("B", "Back"), ("A", "Sliders" if st.colours()[st.grid][0] == cc.CUSTOM else "Use it, then the finish")])
