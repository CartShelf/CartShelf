"""Console colours (owner's #27, 2026-11-23): another body colour for a system's bottom bar ("Match console"), solid or clear. The
bars (the first sheets' look), their menu page, and CartShelf's drawn console on the Systems page (recolour; a switch per system).

theme.json: console_systems = {"n64": {"colour": "#7a3fa6", "finish": "clear", "hsv": [...], "page": false}}; nothing stored = as drawn, pixel for pixel.
Presets and Reset to Classic keep it. Only a console's own bar takes part (bars.CONSOLE_BARS); bars.py asks `chosen`. Own photos and badges never change.

Presets are known colours only (owner; sources in animation-ideas/batch7.md part 3), plain names, colours by eye; every system has the sliders.
The key is the console whose bar is drawn: a Steam game in the N64's cart shape gets the N64's (owner). Two kinds of plastic: solid, clear (our
own made-up board, chips and tracks under it, none where the clock and the battery stand; not a copy of any console's).
"""
from __future__ import annotations

import random
from collections import Counter

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale

SOLID, GLOSSY, CLEAR = "solid", "glossy", "clear"
FINISHES = ((SOLID, "Matte"), (GLOSSY, "Glossy"), (CLEAR, "Clear"))           # (the saved word for Matte stays "solid")
PALETTES = {
    "n64": (("Charcoal", "#3e3e42", SOLID), ("Clear blue", "#5fb6d6", CLEAR), ("Clear red", "#d0364c", CLEAR),
            ("Clear orange", "#ee8a2c", CLEAR), ("Clear green", "#2f9e5c", CLEAR), ("Clear purple", "#7a3fa6", CLEAR),
            ("Smoke", "#4c4e54", CLEAR), ("Gold", "#c9a445", SOLID)),
    "wii": (("White", "#ececef", SOLID), ("Black", "#26262b", SOLID), ("Red", "#c02a30", SOLID), ("Light blue", "#7cc7e6", SOLID)),
    "gba": (("Blue-purple", "#6a5fae", SOLID), ("White", "#e8e8ea", SOLID), ("Black", "#2a2a2e", SOLID), ("Clear pink", "#d8468e", CLEAR),
            ("Clear pale blue", "#7fb7d8", CLEAR), ("Silver", "#b6b8be", SOLID), ("Blue", "#2c4ea0", SOLID), ("Red", "#b92a30", SOLID),
            ("Pale pink", "#e7b3c6", SOLID), ("Green", "#6cb04c", SOLID), ("Purple", "#7a4ea8", SOLID), ("Orange", "#ea8a34", SOLID)),
    "gbc": (("Purple", "#6a3e9c", SOLID), ("Red-pink", "#c2284e", SOLID), ("Lime green", "#8fc63a", SOLID), ("Yellow", "#f0cf1d", SOLID),
            ("Teal", "#1d93a6", SOLID), ("Clear purple", "#7a5ab8", CLEAR), ("Clear", "#d6d8dc", CLEAR), ("Clear green", "#5fae4c", CLEAR)),
    "gc": (("Blue-purple", "#4b4a9c", SOLID), ("Black", "#2a2a2e", SOLID), ("Silver", "#b4b6bc", SOLID), ("Orange", "#e8862c", SOLID),
           ("Gold", "#c9a860", SOLID)),
    "psx": (("Grey", "#c6c6ca", SOLID), ("White", "#eeeef0", SOLID), ("Dark blue", "#26345e", SOLID), ("Black", "#2a2a2e", SOLID)),
    "ps2": (("Black", "#1f1f24", SOLID), ("Clear deep blue", "#2c50a8", CLEAR), ("Silver", "#b8babf", SOLID), ("White", "#ececee", SOLID),
            ("Pale pink", "#eec2cc", SOLID), ("Pale blue", "#a9d4dc", SOLID)),
    "nes": (("White", "#e8e2d4", SOLID),),
    "gb": (("Red", "#c02c34", SOLID), ("Green", "#2c8a4a", SOLID), ("Yellow", "#eec62a", SOLID), ("Black", "#2a2a2e", SOLID),
           ("Blue", "#2c56a8", SOLID), ("White", "#ecebe6", SOLID), ("Clear", "#d4d6da", CLEAR), ("Silver", "#b6b8be", SOLID),
           ("Gold", "#c9a860", SOLID), ("Pink", "#e8a0bc", SOLID), ("Clear purple", "#7a5ab8", CLEAR)),
    "megadrive": (("Black", "#222224", SOLID), ("Grey", "#8e8e92", SOLID), ("White", "#e8e8e8", SOLID)),
    "mastersystem": (("Black", "#222224", SOLID), ("Pink", "#e58fb4", SOLID), ("White", "#e6e6e2", SOLID)),
    "gamegear": (("Black", "#2c2c30", SOLID), ("Blue", "#2f63b4", SOLID), ("Light blue", "#78bfe0", SOLID), ("Red", "#bf2c34", SOLID),
                 ("Yellow", "#ecc42c", SOLID), ("White", "#e8e8e6", SOLID)),
    "nds": (("Silver", "#caced4", SOLID), ("White", "#eeeef0", SOLID), ("Black", "#28282c", SOLID), ("Blue", "#5c8fd0", SOLID),
            ("Pale blue", "#a8d0e4", SOLID), ("Navy", "#2c345e", SOLID), ("Pink", "#eab0c4", SOLID), ("Red", "#b42c34", SOLID),
            ("Lime green", "#a8d23c", SOLID), ("Orange", "#ea8a34", SOLID)),
    "n3ds": (("Light blue", "#3fa8b8", SOLID), ("Black", "#28282c", SOLID), ("Red", "#c02c34", SOLID), ("Pink", "#e9a8bc", SOLID),
             ("White", "#ededef", SOLID), ("Deep blue", "#2c4ea0", SOLID), ("Purple", "#5c3c7a", SOLID), ("Silver", "#b8babf", SOLID)),
    "switch": (("White", "#ececee", SOLID), ("Grey", "#7c7e84", SOLID), ("Yellow", "#f0d238", SOLID), ("Turquoise", "#2fb8ae", SOLID),
               ("Coral", "#f0968c", SOLID), ("Blue", "#5064b8", SOLID)),
    "wiiu": (("White", "#eeeef1", SOLID), ("Black", "#26262b", SOLID)),
    "pcengine": (("Black", "#28282c", SOLID), ("White", "#e8e6e0", SOLID), ("Dark grey", "#5c5e64", SOLID),
                 ("Light grey", "#c4c4c6", SOLID)),
    "pcenginecd": (("Black", "#28282c", SOLID), ("White", "#e8e6e0", SOLID)),
    "dreamcast": (("White", "#eaeae6", SOLID), ("Black", "#28282c", SOLID), ("Metallic blue", "#5a86b8", SOLID),
                  ("Clear pink", "#e89ab8", CLEAR), ("Clear blue", "#6fb0dc", CLEAR)),
    "psp": (("Black", "#26262c", SOLID), ("White", "#ececee", SOLID), ("Silver", "#b8babf", SOLID), ("Pink", "#e8a0b8", SOLID),
            ("Lavender", "#b4a0d0", SOLID), ("Pale blue", "#9cc4e0", SOLID), ("Deep red", "#8e2430", SOLID), ("Blue", "#2c5cc0", SOLID),
            ("Red", "#c22c34", SOLID), ("Green", "#4ca83c", SOLID), ("Yellow", "#f0ce2c", SOLID), ("Mint green", "#a8dcc0", SOLID)),
    "ps3": (("Black", "#1b1b1f", SOLID), ("White", "#ececee", SOLID), ("Silver", "#b4b6bb", SOLID), ("Red", "#b02a32", SOLID),
            ("Blue", "#5a8cc8", SOLID)),
    "xbox": (("Black", "#262629", SOLID), ("Clear", "#d4d8da", CLEAR), ("Clear green", "#4fa03c", CLEAR), ("Ice blue", "#a0cfe0", SOLID),
             ("Blue", "#2c5cb0", SOLID)),
    "c64": (("Beige", "#b8a686", SOLID), ("Off-white", "#ddd8cc", SOLID), ("Gold", "#c9a445", SOLID)),
}
SLIDERS = (("Hue", 355, "°"), ("Richness", 100, "%"), ("Brightness", 100, "%"))
DRAWN, CUSTOM = "drawn", "custom"
NEAR_BLACK, WHITE = (12, 12, 14), (255, 255, 255)
FREE = 124                          # units at each end of a clear bar without parts under it
# consoles whose Clear finish shows a board inside on the Systems page (owner's pick A, 2026-11-24): one at a time, each
# looked at by the owner first; the others' Clear stays the plain see-through shell
SEE_THROUGH = ("n64", "gbc", "gb", "gba", "dreamcast", "xbox", "ps2")
# consoles whose keys and screen left a thin edge of the drawn body's colour in every other colour (owner, 2026-11-24: the GBC's
# yellow; then the other light bodies' pale one): there the colour reaches under the parts' soft edges. Not the GBA: its pale keys stand in dark
# wells, and a bright edge round them is worse. Dark bodies' dark edge reads as an outline
OWN_EDGES = ("gbc", "snes", "psp", "wiiu", "pico8", "wii", "pcenginecd", "gb", "nes", "pcengine", "dreamcast", "psx", "c64")
STRAYS = ("gbc",)                   # ... and lines of that colour inside its dark parts
STRAY = (34, 34, 38)                # the colour of those parts
BOARD_LIGHT = 0.5                   # how much of it shows (A; the bars show all of theirs)
DULL = 1.6                          # the battery's green against the plastic: less than this and it is filled in the text's colour
_boards: dict = {}


def palette(sid: str) -> tuple:
    return PALETTES.get(sid, ())


def drawn_body(sid):
    """The colour its bar is drawn in; None = no bar of its own (Game Gear and Sega CD show the Master System's and the PC Engine CD's:
    shapes.bottom_of; their presets are for their consoles on the Systems page)."""
    from . import bars
    return bars.CONSOLE_BARS[sid]["body"] if sid in bars.CONSOLE_BARS else None


def has_console(sid) -> bool:
    """CartShelf has drawn it, so the Systems page's can take a colour."""
    from .console_shapes import SHAPES
    return sid in SHAPES


def start_colour(sid) -> str:
    """Where the sliders start: the bar's own colour, else the drawn console's."""
    from .console_shapes import SHAPES
    body = drawn_body(sid)
    return "#%02x%02x%02x" % tuple(body) if body is not None else SHAPES[sid][1]


def parse(value):
    """"#rrggbb" -> (r, g, b); None for anything else (theme.json may have been edited)."""
    if isinstance(value, str) and len(value) == 7 and value[0] == "#":
        try:
            return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            return None
    return None


def entry(theme, sid) -> dict:
    got = getattr(theme, "console_systems", None)
    got = got.get(sid) if isinstance(got, dict) else None
    return got if isinstance(got, dict) else {}


def chosen(theme, sid):
    """((r, g, b), finish) of the system's own colour; None = as drawn."""
    e = entry(theme, sid)
    rgb = parse(e.get("colour"))
    return None if rgb is None else (rgb, _finish(e))


def _finish(e: dict) -> str:
    return e["finish"] if e.get("finish") in (GLOSSY, CLEAR) else SOLID


def name_of(theme, sid) -> str:
    """Its place in the palette: its name, CUSTOM or DRAWN."""
    e = entry(theme, sid)
    if parse(e.get("colour")) is None:
        return DRAWN
    if "hsv" in e:                          # mixed with the sliders, whatever it came to
        return CUSTOM
    finish = _finish(e)
    return next((n for n, c, f in palette(sid) if c == e["colour"].lower() and f == finish), CUSTOM)


class Setting:
    """One system's colour as the menu page and the Console Editor change it; every change is saved and shows at once."""

    def __init__(self, app, sid: str, changed=None):
        self.app, self.sid, self.after = app, sid, changed

    @property
    def theme(self):
        return self.app.theme

    def _table(self) -> dict:
        if not isinstance(self.theme.console_systems, dict):
            self.theme.console_systems = {}
        return self.theme.console_systems

    def _changed(self) -> None:
        th = self.theme
        if chosen(th, self.sid) is not None and drawn_body(self.sid) is not None and th.bar_style != "system":
            th.bar_style = "system"                     # it is the console's own bar (as the hue slider does)
        th.save()
        self.app.renderer._backdrop = None
        self.app.renderer.consoles.forget(self.sid)
        from . import cart_console
        if cart_console.in_use(th):                     # carts that match their console
            self.app.renderer.art.clear()
            self.app.renderer._warmed.clear()
        if self.after is not None:
            self.after()

    def _keep(self, **values) -> None:
        self._table()[self.sid] = {**entry(self.theme, self.sid), **values}
        self._changed()

    @property
    def name(self) -> str:
        return name_of(self.theme, self.sid)

    @property
    def colour(self) -> str:
        return entry(self.theme, self.sid)["colour"] if chosen(self.theme, self.sid) else start_colour(self.sid)

    @property
    def finish(self) -> str:
        got = chosen(self.theme, self.sid)
        return got[1] if got else SOLID

    @property
    def follows(self) -> bool:
        return follows(self.theme, self.sid)

    @property
    def hsv(self) -> list:
        from .shells import hex_to_hsv, hsv_to_hex
        kept = entry(self.theme, self.sid).get("hsv")              # the sliders' own numbers, as cart_colour_menu keeps them
        if isinstance(kept, list) and len(kept) == 3 and hsv_to_hex(*kept) == self.colour:
            return list(kept)
        return list(hex_to_hsv(self.colour))

    def pick(self, name: str) -> None:
        if name == DRAWN:
            self._table().pop(self.sid, None)
            self._changed()
        elif name == CUSTOM:
            self._keep(colour=self.colour, finish=self.finish, hsv=self.hsv)
        else:
            _, value, finish = next(p for p in palette(self.sid) if p[0] == name)
            page = {"page": False} if entry(self.theme, self.sid).get("page") is False else {}
            self._table()[self.sid] = {"colour": value, "finish": finish, **page}
            self._changed()

    def set_hsv(self, i: int, v: int) -> None:
        from .shells import hsv_to_hex
        now = self.hsv
        now[i] = v
        self._keep(colour=hsv_to_hex(*now), hsv=now, finish=self.finish)

    def set_finish(self, finish: str) -> None:
        self._keep(colour=self.colour, finish=finish)

    def next_finish(self) -> None:
        order = [f for f, _ in FINISHES]
        self.set_finish(order[(order.index(self.finish) + 1) % len(order)])

    def set_follows(self, on: bool) -> None:
        if chosen(self.theme, self.sid):
            self._keep(page=bool(on))
        elif self.after is not None:
            self.after()

    def reset(self) -> None:
        self._table().pop(self.sid, None)
        self._changed()
        self.app.notify("As drawn again")


# -- the clear plastic -------------------------------------------------------------------------------------------------------

def board(w: int, h: int) -> pygame.Surface:
    """What shows through clear plastic: a made-up board, chips and tracks (the mock-up's, seed 5). Made once a size."""
    s = _boards.get((w, h))
    if s is not None:
        return s
    rg, u = random.Random(5), max(1, h // 58)
    keep = FREE * u

    def taken(x0, x1):                   # the clock's and the battery's place stays free
        return x0 < keep or x1 > w - keep
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((46, 74, 60))
    for _ in range(w * h // (900 * u * u)):
        x, y = rg.randrange(0, w, 6 * u), rg.randrange(4 * u, max(5 * u, h), 5 * u)
        n, c = rg.randrange(16 * u, 80 * u), (92, 124, 96)
        if taken(x, x + n + 6 * u):
            continue
        pygame.draw.line(s, c, (x, y), (x + n, y), u)
        pygame.draw.line(s, c, (x + n, y), (x + n + 6 * u, y + 6 * u), u)
    for _ in range(w * h // (3600 * u * u) + 3):
        cw, ch = rg.randrange(16, 46) * u, rg.randrange(9, 18) * u
        x, y = rg.randrange(-10, w), rg.randrange(2 * u, max(3 * u, h - ch + 1))
        if taken(x - u, x + cw + u):
            continue
        for k in range(x, x + cw, 4 * u):
            s.fill((196, 196, 200), (k, y - 2 * u, 2 * u, ch + 4 * u))
        s.fill((20, 20, 24), (x, y, cw, ch))
    for _ in range(w * h // (5200 * u * u) + 2):
        x, y, q = rg.randrange(w), rg.randrange(4 * u, h), rg.randrange(4, 7) * u
        if not taken(x - q, x + q):
            pygame.draw.circle(s, (150, 152, 160), (x, y), q)
    for k in range(0, w, max(1, w // 5)):
        if taken(k + 16 * u, k + 24 * u):
            continue
        pygame.draw.circle(s, (170, 172, 176), (k + 20 * u, h - 9 * u), 4 * u)
        pygame.draw.line(s, (80, 82, 88), (k + 17 * u, h - 9 * u), (k + 23 * u, h - 9 * u), u)
    if len(_boards) > 3:
        _boards.clear()
    _boards[(w, h)] = s
    return s


def clear_body(body, w: int) -> pygame.Surface:
    """A bar's plastic (bars._body_layer) when it is see-through."""
    from . import bars
    from .scale import px as P
    from .scene import _shade, _vgrad
    h = P(bars.LAYER_H)
    under = board(w, h)
    s = under.copy()
    tint = pygame.Surface((w, h), pygame.SRCALPHA)
    tint.fill((*body, 153))
    s.blit(tint, (0, 0))
    deep = under.copy()
    deep.fill(body, special_flags=pygame.BLEND_RGB_MULT)
    deep.set_alpha(120)
    s.blit(deep, (0, 0))
    s.blit(_vgrad(w, h, (70, 70, 70), (0, 0, 0)), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    s.blit(_vgrad(w, h, (255, 255, 255), (190, 190, 190)), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    bars._hline(s, _shade(body, 0.45), 0)
    bars._hline(s, tuple(min(255, v + 90) for v in body), 1)
    bars._hline(s, tuple(min(255, v + 50) for v in body), 2)
    bars._hline(s, _shade(body, 0.6), bars.LAYER_H - 1)
    glow = pygame.Surface((w, P(16)), pygame.SRCALPHA)
    glow.fill((255, 255, 255, 26))
    s.blit(glow, (0, P(3)))
    return s


def glossy_body(body, w: int) -> pygame.Surface:
    """A bar's plastic, polished (owner's #28): a shine band in the top third, above the clock's line; a soft light along the bottom."""
    from . import bars
    from .scale import px as P
    from .scene import _shade, _vgrad
    from .shell_finish import _fade
    h = P(bars.LAYER_H)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.blit(_vgrad(w, h, _shade(body, 1.0), _shade(body, 0.8)), (0, 0))
    s.blit(_fade(w, P(19), (255, 255, 255, 130), (255, 255, 255, 48)), (0, P(2)))
    s.blit(_fade(w, P(9), (255, 255, 255, 0), (255, 255, 255, 60)), (0, P(48)))
    bars._hline(s, _shade(body, 0.4), 0)
    bars._hline(s, tuple(int(v + (255 - v) * 0.75) for v in body), 1)
    return s


def polish(pic: pygame.Surface, mask: pygame.Surface, body) -> None:
    """The Systems page's console, polished in place: only where `mask` (its body) is, so screens, buttons and slots have no shine."""
    from .shell_finish import _clip, _fade, shine
    w, h = pic.get_size()
    light = (0.3 * body[0] + 0.59 * body[1] + 0.11 * body[2]) / 255
    deep = pygame.Surface((w, h), pygame.SRCALPHA)
    deep.fill((0, 0, 0, round(30 * (1 - 0.7 * light))))          # (white stays white)
    pic.blit(_clip(deep, mask), (0, 0))
    cut = (-.35, .30, 1.7, .95) if w > 0.6 * h else (-1.2, .34, 3.4, .95)        # a narrow one: the reflection's edge not steep
    pic.blit(shine(w, h, mask, top=.5, cut=cut, strength=112), (0, 0))
    low = int(h * .16)
    glow = pygame.Surface((w, h), pygame.SRCALPHA)
    glow.blit(_fade(w, low, (255, 255, 255, 0), (255, 255, 255, 44)), (0, h - low))
    pic.blit(_clip(glow, mask), (0, 0))
    edge = pygame.mask.from_surface(pic, 120).outline()
    if len(edge) > 2:
        rim = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.lines(rim, (255, 255, 255, 105), True, edge, max(1, round(h / 147)))
        pic.blit(rim, (0, 0))


# -- the console on the Systems page (only its body changes; buttons and screens stay) ----------------------------------------

def follows(theme, sid) -> bool:
    """Its console on the Systems page has the colour too (on once a colour is picked)."""
    return chosen(theme, sid) is not None and entry(theme, sid).get("page", True) is not False


def body_mask(pic: pygame.Surface, sid: str, reach: bool = True) -> pygame.Surface:
    """White where the body is, with soft edges; the rest see-through. The size of `pic`. `reach`: under the parts' edges too (OWN_EDGES)."""
    from .console_shapes import SHAPES
    (mm_w, mm_h), _, parts, ink_colour = SHAPES[sid]
    w, h = pic.get_size()
    k = 3
    big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
    big.fill((255, 255, 255, 255))
    fx, fy = w * k / mm_w, h * k / mm_h
    for x, y, pw, ph, r, body in parts:
        rect = pygame.Rect(round(x * fx), round(y * fy), max(1, round(pw * fx)), max(1, round(ph * fy)))
        if not body and reach and sid in OWN_EDGES:                        # its soft edge is mixed with the drawn body: that takes the colour too
            rim = max(4, round(h * k / 190))                 # (`big` is k times the picture)
            rect.inflate_ip(-min(rim, rect.w // 3), -min(rim, rect.h // 3))
        elif not body:
            rect.inflate_ip(2, 2)                                # its soft edge too
        pygame.draw.rect(big, (255, 255, 255, 255 if body else 0), rect, border_radius=min(round(r * fx), rect.w // 2, rect.h // 2))
    mask = pygame.transform.smoothscale(big, (w, h))
    mask.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
    if ink_colour:                                               # printed words
        words = pygame.mask.from_threshold(pic, parse(ink_colour), (70, 70, 70, 255))
        mask.blit(words.to_surface(setcolor=(0, 0, 0, 255), unsetcolor=(0, 0, 0, 0)), (0, 0), special_flags=pygame.BLEND_RGBA_SUB)
    return mask


def _dark_strays(shape: pygame.Surface, pic: pygame.Surface, mask: pygame.Surface, own) -> None:
    """Thin lines of the drawn body's colour inside a dark part (the GBC's screen frame and keys): part of the frame instead."""
    found = pygame.mask.Mask(pic.get_size())
    for f in (1.0, .85, .7, .55, .4):
        for pale in (0, 48):                                     # as drawn, and mixed with the pale screen beside it
            colour = tuple(max(round(v * f), pale) for v in own)
            found.draw(pygame.mask.from_threshold(pic, colour, (32, 32, 32, 255)), (0, 0))
    found.erase(pygame.mask.from_surface(mask, 100), (0, 0))
    shape.blit(found.to_surface(setcolor=(*STRAY, 255), unsetcolor=(0, 0, 0, 0)), (0, 0))


def console_board(w: int, h: int) -> pygame.Surface:
    """What shows through a clear console: a made-up board in the bars' drawing language (tracks, chips, parts, gold pins at the
    foot). Laid out on a 200-high grid, so it is the same board at every size. A console more than twice as wide as high (the PS2) is shown
    low, its width filling the box (ui.CONSOLE_W): a lower grid, so its parts are not tiny beside the others'."""
    rg = random.Random(11)
    tall = 200 if w <= 2 * h else max(60, round(200 * 340 / 210 * h / w))
    k = h / tall
    wide = round(w / k)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((46, 74, 60))

    def at(v):
        return int(v * k)

    def box(x, y, bw, bh, colour):
        s.fill(colour, (at(x), at(y), max(1, at(x + bw) - at(x)), max(1, at(y + bh) - at(y))))
    line = max(1, round(k))
    for _ in range(wide * tall // 800):
        x, y, n = rg.randrange(0, max(1, wide), 6), rg.randrange(4, tall, 5), rg.randrange(16, 80)
        pygame.draw.line(s, (92, 124, 96), (at(x), at(y)), (at(x + n), at(y)), line)
        pygame.draw.line(s, (92, 124, 96), (at(x + n), at(y)), (at(x + n + 6), at(y + 6)), line)
    for _ in range(wide * tall // 3000 + 3):
        cw, ch = rg.randrange(16, 46), rg.randrange(9, 18)
        x, y = rg.randrange(-10, max(1, wide)), rg.randrange(2, tall - ch)
        for leg in range(x, x + cw, 4):
            box(leg, y - 2, 2, ch + 4, (196, 196, 200))
        box(x, y, cw, ch, (20, 20, 24))
    for _ in range(wide * tall // 4500 + 2):
        pygame.draw.circle(s, (150, 152, 160), (at(rg.randrange(max(1, wide))), at(rg.randrange(tall))), max(1, at(rg.randrange(4, 7))))
    for x in range(int(wide * .15), int(wide * .85), 6):
        box(x, tall - 20, 3, 14, (206, 172, 74))
    return s


def _board_inside(shape: pygame.Surface, pic: pygame.Surface, mask: pygame.Surface, level: bytes, own: int, rgb) -> None:
    """The board seen through the clear shell, on `shape` in place: inside the rim, only where the body is; never over keys and
    slots (much darker than the body) or panels and printed words (brighter)."""
    from .scene import _vgrad
    from .shell_finish import shape_of
    w, h = pic.get_size()
    rim = max(3, round(h * .03))
    if w <= 2 * rim or h <= 2 * rim:
        return
    inner = pygame.Surface((w, h), pygame.SRCALPHA)
    inner.blit(pygame.transform.smoothscale(shape_of(pic), (w - 2 * rim, h - 2 * rim)), (rim, rim))
    inner.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    table = bytes(max(0, min(255, round(255 * min((v - .45 * own) / (.14 * own), (1.16 * own - v) / (.10 * own))))) for v in range(256))
    plain = bytearray(b"\xff" * (w * h * 4))
    plain[3::4] = level.translate(table)
    inner.blit(pygame.image.frombytes(bytes(plain), (w, h), "RGBA"), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    inner.fill((255, 255, 255, round(255 * BOARD_LIGHT)), special_flags=pygame.BLEND_RGBA_MULT)
    under = console_board(w, h)                                  # through the plastic: clear_body's recipe
    lay = under.copy()
    tint = pygame.Surface((w, h), pygame.SRCALPHA)
    tint.fill((*rgb, 153))
    lay.blit(tint, (0, 0))
    under.fill(rgb, special_flags=pygame.BLEND_RGB_MULT)
    under.set_alpha(120)
    lay.blit(under, (0, 0))
    lay.blit(_vgrad(w, h, (70, 70, 70), (0, 0, 0)), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    lay.blit(_vgrad(w, h, (255, 255, 255), (190, 190, 190)), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    holes = level.translate(bytes(min(255, round(255 * (v / own) ** 2)) for v in range(256)))      # moulded details darker than the body
    shade = bytearray(bytes([255]) * (w * h * 4))                                                        # (a speaker's holes) show on the board
    shade[0::4] = shade[1::4] = shade[2::4] = holes
    lay.blit(pygame.image.frombytes(bytes(shade), (w, h), "RGBA"), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    lay.blit(inner, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    shape.blit(lay, (0, 0))


def recolour(pic: pygame.Surface, sid: str, rgb, finish: str = SOLID) -> pygame.Surface:
    """CartShelf's drawn console with its body in `rgb`: its own light and dark kept."""
    from .console_shapes import SHAPES
    if sid not in SHAPES:
        return pic
    dot = pygame.Surface((1, 1), pygame.SRCALPHA)
    dot.fill(parse(SHAPES[sid][1]))
    own = max(12, pygame.transform.grayscale(dot).get_at((0, 0))[0])      # how bright the body is drawn
    w, h = pic.get_size()
    raw = pygame.image.tobytes(pic, "RGBA")
    level = pygame.image.tobytes(pygame.transform.grayscale(pic), "RGBA")[0::4]
    lut = []
    for c in range(3):
        table = bytearray(256)
        for v in range(256):
            f = v / own
            dark = rgb[c] * f
            light = rgb[c] + (255 - rgb[c]) * 0.45
            q = max(0.0, min(1.0, (f - 1.15) / 0.35))            # brighter parts: towards white, not over it
            table[v] = max(0, min(255, round(min(255, dark) * (1 - q) + light * q)))
        lut.append(bytes(table))
    out = bytearray(len(raw))
    for c in range(3):
        out[c::4] = level.translate(lut[c])
    out[3::4] = raw[3::4]
    tinted = pygame.image.frombytes(bytes(out), (w, h), "RGBA")
    if finish == CLEAR:                                          # light along the top and the bottom edge
        band = pygame.Surface((1, h), pygame.SRCALPHA)
        for y in range(h):
            p = y / max(1, h - 1)
            band.set_at((0, y), (255, 255, 255, round(88 * max(0.0, 1 - p / 0.20) + 110 * max(0.0, (p - 0.70) / 0.30))))
        tinted.blit(pygame.transform.scale(band, (w, h)), (0, 0))
    mask = body_mask(pic, sid)
    tinted.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    shape = pygame.Surface((w, h), pygame.SRCALPHA)              # nothing beside the console
    shape.blit(pic, (0, 0))
    shape.blit(tinted, (0, 0))
    if sid in STRAYS:
        _dark_strays(shape, pic, mask, parse(SHAPES[sid][1]))
    if finish == CLEAR and sid in SEE_THROUGH:
        inside = body_mask(pic, sid, reach=False) if sid in OWN_EDGES else mask      # no board on the parts' own edges
        _board_inside(shape, pic, inside, level, own, rgb)
    if finish == GLOSSY:
        dark = bytes(0 if v < 0.74 * own else 255 if v > 0.84 * own else round(255 * (v - 0.74 * own) / (0.10 * own)) for v in range(256))
        lit = bytearray(pygame.image.tobytes(mask, "RGBA"))          # keys, vents and slots moulded in the body: no shine either
        lit[3::4] = bytes(min(m, q) for m, q in zip(lit[3::4], level.translate(dark)))
        polish(shape, pygame.image.frombytes(bytes(lit), (w, h), "RGBA"), rgb)
    edge = bytearray(pygame.image.tobytes(shape, "RGBA"))
    edge[3::4] = raw[3::4]
    return pygame.image.frombytes(bytes(edge), (w, h), "RGBA")


# -- what can be read on it ----------------------------------------------------------------------------------------------------

def _linear(c) -> float:
    return c / 255 / 12.92 if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4


_LINEAR = [_linear(c) for c in range(256)]   # the same numbers, worked out once (ink() reads ~800 pixels: SP 4 2026-12-19, ~110 ms)


def luminance(rgb) -> float:
    v = [_LINEAR[c] if type(c) is int and 0 <= c < 256 else _linear(c) for c in rgb[:3]]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def _ratio(la: float, lb: float) -> float:
    """contrast() from two luminances (the same sum)."""
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def contrast(a, b) -> float:
    return _ratio(luminance(a), luminance(b))


def under_text(layer: pygame.Surface) -> list:
    """The plastic's pixels under the clock (left) and the battery (right)."""
    from .scale import px as P
    w, h = layer.get_size()
    y0, y1 = h // 2 - P(7), h // 2 + P(15)
    step = max(1, P(2))
    xs = list(range(P(18), P(76), step)) + list(range(w - P(112), w - P(18), step))
    return [layer.get_at((x, y))[:3] for x in xs if 0 <= x < w for y in range(y0, y1, step)]


def ink(layer: pygame.Surface) -> tuple:
    """(text colour, the battery's fill or None = its green): the better of near-black and white on this plastic, on average."""
    from .battery_icon import GREEN, GREEN_ON_LIGHT
    px = under_text(layer)
    seen = [(luminance(p), n) for p, n in Counter(px).items()]                             # (each plastic colour once)

    def on_it(lt):
        return sum(n * _ratio(lt, lp) for lp, n in seen) / len(px)
    mean = [on_it(luminance(NEAR_BLACK)), on_it(luminance(WHITE))]
    text = NEAR_BLACK if mean[0] >= mean[1] else WHITE
    green = GREEN_ON_LIGHT if text is NEAR_BLACK else GREEN
    lg = luminance(green)
    return text, (text if on_it(lg) < DULL else None)
