"""The Cart Editor's "Bottom bar" page (owner's idea and OK of picture 1A, 2026-11-24): the colour and finish of the bar under this game, with the real
bar across the bottom of the screen, as it would look where you are. First the colour, then its finish (owner, 2026-11-24, on a TV: with every
step kept, the finish under the colours couldn't be reached without changing the colour): A on a colour keeps it and goes on to the finish, A there keeps
that and is done; B goes back a step, what only showed is forgotten. A finger's tap and a click keep at once. It is the CONSOLE's setting (console_colours.Setting, the same as the Console Editor's and
the menu's): every game with that bar has it. A game that may change its shape also chooses here whose bar it has (studio's "bottom" page).

No tile where the bar is off in Look, on a program's plain icon, or where no bar can take a colour (Studio.bar_tile). Studio.page: "bar", and its
sliders "bar_custom". The wide layout is here (handheld, PC, TV, a pad); a finger's is android/cart_touch.py, from this same `Page`.
"""
from __future__ import annotations

from types import SimpleNamespace

import pygame

from . import bars, console_colours as cc, console_editor as ce, pointer, shapes
from . import menu_look as ml
from .art import ellipsize, font, text
from .scale import px as P

PAGES = ("bar", "bar_custom")
FINISH = [f for f, _ in cc.FINISHES]


class Page(ce.ConsoleEditor):
    """What the page knows and does; never App.studio itself (that stays the Studio `st`)."""
    chip = 48
    fewer = 0                            # a finger on a narrow screen: so many columns (android/cart_touch.py)

    def __init__(self, st, sid: str):
        self.st = st
        super().__init__(st.app, sid)
        self.focus = "grid"              # "which" (whose bar), "grid", "finish"
        self.fin = self._fin()           # where one is in the finishes; `grid` in the colours: shown there, kept with A

    @property
    def grid_cols(self) -> int:
        return self.fewer or (5 if len(self.colours()) <= 10 else 6)

    def rows(self) -> list:
        return (["which"] if self.st.may_change() else []) + ["grid", "finish"]

    def whose(self) -> str:
        """Whose bar, on a game that may choose."""
        own = self.st.own_bottom()
        return dict(shapes.bottom_choices(self.st.pc)).get(own, own) if own else f"Match shape ({self.short()})"

    def short(self) -> str:
        from .menus import system_of
        try:
            return system_of(self.app, self.sid).short
        except StopIteration:
            return self.sid

    def scope(self, name: str) -> str:
        base = shapes.base_of(self.st.game.system)
        if shapes.flexible(self.sid):                                  # the Deck's bar: Ports, Steam, Epic, Minecraft and programs have it
            return "for every game with this bar"
        if base.id != self.sid and not self.st.may_change():          # Game Gear: the Master System's bar
            return f"shared with {name}"
        return f"for every {name} game"

    def note(self) -> str:
        """What to say when the bars have one colour for all: another colour here ends that (console_colours.Setting)."""
        from .theme import BAR_NAMES
        style = self.app.theme.bar_style
        if style == "system":
            return ""
        return f"Bar colour is {dict(BAR_NAMES).get(style, style)} now. A colour here: all bars match their console."

    # -- what is kept, and what only shows

    def _fin(self) -> int:
        return FINISH.index(self.it.finish) if self.it.finish in FINISH else 0

    def back_to_picked(self) -> None:
        self.grid, self.fin = self._place(), self._fin()

    def done(self) -> None:
        self.st.page = "list"
        self.app.sounds.play("back")

    def back_to_colours(self) -> None:
        self.focus = "grid"
        self.back_to_picked()

    def shown(self):
        if self.focus == "grid":
            return self.colour_shown()
        if self.focus == "finish" and FINISH[self.fin] != self.it.finish:
            return self.it.colour, FINISH[self.fin]
        return None

    def finish_shown(self) -> str:
        got = self.shown()
        return self.it.finish if got is None else got[1] or cc.SOLID

    # -- what it changes: nothing of the cart, unless carts match their console

    def change(self, do, rise: bool = True) -> None:
        do()
        self.version += 1
        from . import cart_console
        if cart_console.in_use(self.app.theme):
            self.st.version += 1

    def choose(self, i: int) -> None:
        self.focus = "grid"
        super().choose(i)
        self.fin = self._fin()

    def set_finish(self, finish: str) -> None:
        self.change(lambda: self.it.set_finish(finish))
        self.back_to_picked()                    # another plastic than a preset's own makes it Custom

    def action(self, a: str) -> None:
        st, snd = self.st, self.app.sounds.play
        if st.page == "bar_custom":
            if a in ("up", "down"):
                self.row = (self.row + (1 if a == "down" else -1)) % len(cc.SLIDERS)
                snd("move")
            elif a in ("left", "right"):
                self.slide(self.row, self.it.hsv[self.row] + (ce.STEP if a == "right" else -ce.STEP))
                snd("change")
            elif a in ("a", "b"):
                self.back_to_picked()
                st.page = "bar"
                self.focus = "finish" if a == "a" and not ce.by_finger(self.app) else "grid"     # on to its finish
                snd("select" if a == "a" else "back")
            return
        if a == "x":                             # the colour that shows, in the next finish: kept
            if self.focus == "grid" and self.shown() is not None:
                self.choose(self.grid)
            self.change(self.it.next_finish)
            self.back_to_picked()
            snd("change")
        elif a == "b" and self.focus == "finish" and not ce.by_finger(self.app):       # (a finger's Done: after a tap on a finish too)
            self.back_to_colours()
            snd("back")
        elif a == "b":
            st.page = "list"
            snd("back")
        elif self.focus == "which":
            if a == "down":
                self.focus = "grid"
                snd("move")
            elif a in ("a", "right"):
                st.page = "bottom"
                snd("select")
        elif self.focus == "finish":
            to = self.fin + {"left": -1, "right": 1}.get(a, 0)
            if a == "up":
                self.back_to_colours()
                snd("move")
            elif to != self.fin and 0 <= to < len(FINISH):
                self.fin = to
                snd("move")
            elif a == "a":
                if FINISH[self.fin] != self.it.finish:
                    self.set_finish(FINISH[self.fin])
                st.page = "list"
                snd("select")
        else:
            self._in_grid(a, snd)

    def _in_grid(self, a: str, snd) -> None:
        items, cols = self.colours(), self.grid_cols
        if a == "a":
            if items[self.grid][0] == cc.CUSTOM:
                self.row, self.st.page = 0, "bar_custom"
                snd("select")
            elif ce.by_finger(self.app):          # the chosen one tapped again: done
                self.st.page = "list"
                snd("back")
            else:
                if self.grid != self.picked:
                    self.choose(self.grid)
                self.focus = "finish"
                self.back_to_picked()
                snd("select")
            return
        to = self.grid + {"left": -1, "right": 1, "up": -cols, "down": cols}.get(a, 0)
        if a == "up" and to < 0:
            if "which" in self.rows():
                self.focus = "which"
                self.back_to_picked()
                snd("move")
        elif a == "down" and self.grid // cols == (len(items) - 1) // cols:
            return                               # the finish comes after a colour: with A
        elif a in ("left", "right", "up", "down"):
            to = min(to, len(items) - 1)
            if to >= 0 and to != self.grid:
                self.grid = to
                snd("move")


# -- the wide layout ------------------------------------------------------------------------------------------------------------

def draw_bar(c, r, app, st, sid: str) -> None:
    """The real bar at the bottom of `c`, its slot as wide as this game's cart."""
    w = r._live_cart_w(app) if app.game is st.game else None
    theme = st.bar().theme_shown() if st.page == "bar" else app.theme
    bars.draw_bar_back(c, theme, 0, sid, w)
    bars.draw_bar_front(c, r, theme, r.battery(), r.charging(), 0, system_id=sid, cart_w=w)
    bars.CHOSEN[0] = app.theme


def hints(st) -> list:
    page = st.bar()
    if st.page == "bar_custom":
        return [("B", "Back"), ("< >", "Change"), ("A", "Then the finish")]
    if page.focus == "finish":
        return [("B", "Colours"), ("A", "Use it")]
    done = "Open" if page.focus == "which" else "Sliders" if page.colours()[page.grid][0] == cc.CUSTOM else "Use it, then the finish"
    return [("B", "Back"), ("A", done)]


def draw(r, c, app, st, panel_x: int, panel_w: int) -> None:
    """The page in the Cart Editor's panel, and the bar under everything."""
    page = st.bar()
    low = r.h - bars.bar_height(app.theme, page.sid)
    area = pygame.Rect(panel_x + P(16), P(80), panel_w - P(32), low - P(88))
    t = text(P(17), "Bottom bar", ml.CREAM)
    c.blit(t, area.topleft)
    room = area.w - t.get_width() - P(12)
    words = next((w for w in (page.scope(page.title), page.scope(page.short())) if font(P(15)).size(w)[0] <= room), page.scope(page.short()))
    s = text(P(15), ellipsize(words, font(P(15)), room), ml.GREY)
    c.blit(s, (area.right - s.get_width(), area.y + t.get_height() - s.get_height()))
    area.y, area.h = area.y + P(30), area.h - P(30)
    box = SimpleNamespace(upright=False, wide=True, d=None, panel=pygame.Rect(panel_x, 0, panel_w, r.h), area=area,
                          size=lambda units, dp: P(units), gap=lambda units, dp: P(units))
    if st.page == "bar_custom":
        area.y, area.h = area.y + P(10), area.h - P(10)
        ce._sliders(c, page, box)
    else:
        _choices(c, page, box)
    draw_bar(c, r, app, st, page.sid)
    ml.hints(c, hints(st), low - P(17))


def _choices(c, page: Page, box) -> None:
    area = box.area
    if "which" in page.rows():
        rect, on = pygame.Rect(area.x, area.y, area.w, P(32)), page.focus == "which"
        pygame.draw.rect(c, ml.CREAM if on else ml.TILE, rect, border_radius=P(9))
        a = text(P(14), "Which console", ml.INK if on else ml.GREY)
        c.blit(a, a.get_rect(midleft=(rect.x + P(12), rect.centery)))
        b = text(P(14), ellipsize(page.whose(), font(P(14)), rect.w - a.get_width() - P(56)), ml.INK if on else ml.CREAM)
        c.blit(b, b.get_rect(midright=(rect.right - P(24), rect.centery)))
        x, y = rect.right - P(16), rect.centery
        pygame.draw.polygon(c, ml.INK if on else ml.CREAM, [(x, y - P(5)), (x, y + P(5)), (x + P(7), y)])
        pointer.hit(rect, "press", lambda: _press(page, "which", "a"))
        area.y, area.h = area.y + P(40), area.h - P(40)
    note = ml.wrap(page.note(), font(P(13)), area.w, 3) if page.note() else []
    area.h -= P(40) + len(note) * P(17)
    ce._grid(c, page, box)                                  # as on the Console Editor's page
    y, g = area.y + min(area.h, -(-len(page.colours()) // page.grid_cols) * P(page.chip) + P(32)) + P(4), P(5)
    w = (area.w - g * (len(FINISH) - 1)) // len(FINISH)
    for i, (finish, name) in enumerate(cc.FINISHES):
        rect, on = pygame.Rect(area.x + i * (w + g), y, w, P(32)), finish == (page.it.finish if page.focus == "finish" else page.finish_shown())
        pygame.draw.rect(c, ml.CREAM if on else ml.TILE, rect, border_radius=P(10))
        t = text(P(14), name, ml.INK if on else ml.CREAM)
        c.blit(t, t.get_rect(center=rect.center))
        pointer.hit(rect, "press", lambda finish=finish: _finish(page, finish))
    if page.focus == "finish":
        pygame.draw.rect(c, ml.CREAM, pygame.Rect(area.x + page.fin * (w + g), y, w, P(32)).inflate(P(8), P(8)), P(2), border_radius=P(13))
    for k, line in enumerate(note):
        t = text(P(13), line, ml.GREY)
        c.blit(t, (area.x, y + P(40) + k * P(17)))


def _press(page: Page, focus: str, a: str) -> None:
    page.focus = focus
    page.app.on_action(a)


def _finish(page: Page, finish: str) -> None:
    page.focus = "finish"
    if finish != page.it.finish:
        page.set_finish(finish)
        page.app.sounds.play("change")
