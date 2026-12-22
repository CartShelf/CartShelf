"""Console pictures for the systems page, drawn in code.

These are stylised, generic drawings (no logos). Your own pictures replace
them: a PNG with a transparent background named <system id>.png (or
favorites.png / recents.png) in <data_dir>/consoles/ or the app's
assets/consoles/ (tools/import_consoles.py prepares them).
"""
from __future__ import annotations

import math
from collections import OrderedDict
from pathlib import Path

import pygame

from . import safe_fs
from .art import mix, shade, vgrad

BASE_H = 220


def base_h() -> int:
    from . import scale
    return scale.ART.console


_finer = [1.0]           # how much taller than BASE_H the picture being drawn is (scale.finer): lines and corners of a set size grow with it


def _f(n: int) -> int:
    return n if _finer[0] == 1 else max(1, round(n * _finer[0]))


def _body(s, rect, colour, r, top_f=1.18, bottom_f=0.80, outline=True):
    """`r`: a whole number = the handheld's pixels, a float = already in this picture's."""
    rect, r = pygame.Rect(rect), _f(r) if isinstance(r, int) else r
    if rect.w <= 0 or rect.h <= 0:
        return rect
    mask = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=int(r))
    grad = vgrad(rect.size, shade(colour, top_f), shade(colour, bottom_f))
    grad.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    s.blit(grad, rect.topleft)
    if outline:
        pygame.draw.rect(s, shade(colour, 0.5), rect, _f(2), border_radius=int(r))
    return rect


def _lines(s, x, y, w, h, n, colour, vertical=False):
    for i in range(n):
        if vertical:
            px = int(x + (i + .5) * w / n)
            pygame.draw.line(s, colour, (px, y), (px, y + h), _f(2))
        else:
            py = int(y + (i + .5) * h / n)
            pygame.draw.line(s, colour, (x, py), (x + w, py), _f(2))


def _dpad(s, cx, cy, size, colour):
    t = size / 3
    pygame.draw.rect(s, colour, (cx - t / 2, cy - size / 2, t, size), border_radius=_f(2))
    pygame.draw.rect(s, colour, (cx - size / 2, cy - t / 2, size, t), border_radius=_f(2))


def _screen(s, rect, bezel, glass, r=6):
    rect = pygame.Rect(rect)
    pygame.draw.rect(s, bezel, rect, border_radius=_f(r))
    inner = rect.inflate(-rect.w * .22, -rect.h * .2)
    pygame.draw.rect(s, glass, inner, border_radius=_f(2))
    hl = pygame.Surface(inner.size, pygame.SRCALPHA)
    pygame.draw.polygon(hl, (255, 255, 255, 40), [(0, 0), (inner.w * .5, 0), (inner.w * .2, inner.h), (0, inner.h)])
    s.blit(hl, inner.topleft)
    return inner


# -- home consoles ----------------------------------------------------------

def _nes(s, w, h):
    _body(s, (0, h * .22, w, h * .78), (196, 196, 198), 8)
    _body(s, (w * .07, h * .28, w * .86, h * .34), (172, 172, 176), 4)
    _lines(s, w * .1, h * .3, w * .8, h * .3, 6, (150, 150, 154))
    _body(s, (0, h * .66, w, h * .34), (64, 64, 70), 6)
    for i in range(2):
        pygame.draw.rect(s, (24, 24, 28), (w * (.56 + i * .16), h * .78, w * .1, h * .1), border_radius=_f(3))
    pygame.draw.circle(s, (220, 40, 40), (int(w * .12), int(h * .82)), max(2, int(h * .02)))
    for i in range(2):
        pygame.draw.rect(s, (200, 200, 204), (w * (.18 + i * .13), h * .78, w * .1, h * .08), border_radius=_f(2))


def _snes(s, w, h):
    _body(s, (0, h * .3, w, h * .7), (190, 190, 196), 28)
    _body(s, (w * .18, h * .16, w * .64, h * .3), (176, 176, 182), 14)
    pygame.draw.rect(s, (40, 40, 46), (w * .3, h * .22, w * .4, h * .06), border_radius=_f(4))
    for fx, col in ((.12, (128, 104, 186)), (.78, (160, 140, 210))):
        pygame.draw.rect(s, col, (w * fx, h * .4, w * .1, h * .08), border_radius=_f(4))
    _body(s, (w * .04, h * .7, w * .92, h * .24), (150, 150, 156), 10, outline=False)
    for i in range(2):
        pygame.draw.rect(s, (36, 36, 40), (w * (.12 + i * .14), h * .76, w * .1, h * .1), border_radius=_f(4))


def _megadrive(s, w, h):
    _body(s, (0, h * .3, w, h * .7), (34, 34, 38), 22)
    c = (int(w * .5), int(h * .52))
    pygame.draw.circle(s, (22, 22, 26), c, int(h * .34))
    pygame.draw.circle(s, (60, 60, 66), c, int(h * .34), _f(3))
    pygame.draw.circle(s, (48, 48, 54), c, int(h * .22), _f(2))
    pygame.draw.rect(s, (8, 8, 10), (w * .36, h * .2, w * .28, h * .08), border_radius=_f(3))
    pygame.draw.rect(s, (200, 40, 40), (w * .08, h * .82, w * .14, h * .03))
    pygame.draw.rect(s, (90, 90, 96), (w * .74, h * .44, w * .14, h * .05), border_radius=_f(3))


def _mastersystem(s, w, h):
    pts = [(0, h * .45), (w * .1, h * .25), (w * .9, h * .25), (w, h * .45), (w, h), (0, h)]
    pygame.draw.polygon(s, (30, 30, 34), pts)
    pygame.draw.polygon(s, (70, 70, 76), pts, _f(2))
    pygame.draw.rect(s, (200, 44, 48), (0, h * .55, w, h * .1))
    _lines(s, w * .55, h * .7, w * .38, h * .22, 5, (56, 56, 62))
    pygame.draw.rect(s, (10, 10, 12), (w * .32, h * .28, w * .36, h * .07), border_radius=_f(3))


def _handheld_v(s, w, h, colour, glass):
    rect = pygame.Rect(0, 0, w, h)
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), rect, border_radius=int(w * .08),
                     border_bottom_right_radius=int(w * .3))
    grad = vgrad((w, h), shade(colour, 1.15), shade(colour, .85))
    grad.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    s.blit(grad, (0, 0))
    _screen(s, (w * .1, h * .08, w * .8, h * .42), (78, 80, 92), glass, 8)
    _dpad(s, w * .26, h * .66, w * .24, (34, 34, 38))
    for fx, fy in ((.66, .68), (.84, .62)):
        pygame.draw.circle(s, (150, 30, 70), (int(w * fx), int(h * fy)), int(w * .075))
    for fx in (.34, .52):
        pygame.draw.rect(s, (90, 90, 100), (w * fx, h * .82, w * .12, h * .025), border_radius=_f(4))
    for i in range(5):
        x = w * (.62 + i * .06)
        pygame.draw.line(s, shade(colour, .6), (x, h * .86), (x + w * .06, h * .78), _f(3))


def _gb(s, w, h):
    _handheld_v(s, w, h, (186, 186, 182), (150, 170, 80))


def _gbc(s, w, h):
    _handheld_v(s, w, h, (124, 84, 168), (120, 170, 210))


def _gba(s, w, h):
    _body(s, (0, h * .1, w, h * .8), (96, 86, 176), h * .3)
    _screen(s, (w * .28, h * .18, w * .44, h * .62), (40, 40, 52), (112, 150, 210), 8)
    _dpad(s, w * .14, h * .48, h * .26, (40, 40, 48))
    for fx, fy in ((.84, .4), (.92, .54)):
        pygame.draw.circle(s, (210, 210, 220), (int(w * fx), int(h * fy)), int(h * .07))


def _nds(s, w, h):
    _body(s, (w * .04, 0, w * .92, h * .46), (180, 180, 188), 10)
    _screen(s, (w * .2, h * .04, w * .6, h * .38), (50, 50, 58), (140, 170, 220), 4)
    pygame.draw.rect(s, (120, 120, 128), (w * .04, h * .46, w * .92, h * .05))
    _body(s, (w * .04, h * .5, w * .92, h * .5), (186, 186, 194), 10)
    _screen(s, (w * .26, h * .55, w * .48, h * .38), (50, 50, 58), (170, 200, 230), 4)
    _dpad(s, w * .14, h * .72, h * .14, (40, 40, 48))
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        pygame.draw.circle(s, (60, 60, 70), (int(w * .86 + dx * h * .045), int(h * .72 + dy * h * .045)),
                           int(h * .025))


def _n64(s, w, h):
    _body(s, (0, h * .35, w, h * .65), (64, 64, 70), 18)
    _body(s, (w * .26, h * .14, w * .48, h * .3), (78, 78, 84), 8)
    _lines(s, w * .3, h * .16, w * .4, h * .24, 5, (52, 52, 58))
    pygame.draw.rect(s, (16, 16, 18), (w * .36, h * .14, w * .28, h * .05), border_radius=_f(3))
    for fx in (.1, .78):
        pygame.draw.rect(s, (96, 96, 104), (w * fx, h * .44, w * .12, h * .08), border_radius=_f(4))
    for i in range(4):
        pygame.draw.rect(s, (26, 26, 30), (w * (.18 + i * .18), h * .78, w * .1, h * .1), border_radius=_f(4))


def _psx(s, w, h):
    _body(s, (0, h * .2, w, h * .8), (196, 196, 204), 12)
    c = (int(w * .62), int(h * .55))
    pygame.draw.circle(s, (176, 176, 186), c, int(h * .3))
    pygame.draw.circle(s, (150, 150, 160), c, int(h * .3), _f(3))
    pygame.draw.circle(s, (160, 160, 170), c, int(h * .06))
    for i in range(3):
        pygame.draw.circle(s, (140, 140, 150), (int(w * .14), int(h * (.36 + i * .14))), int(h * .045))
    _lines(s, w * .05, h * .92, w * .9, h * .04, 1, (150, 150, 160))


def _pico8(s, w, h):
    _body(s, (w * .1, 0, w * .8, h * .7), (60, 60, 68), 12)
    inner = _screen(s, (w * .16, h * .05, w * .68, h * .58), (30, 30, 36), (29, 43, 83), 6)
    pal = [(255, 0, 77), (255, 163, 0), (255, 236, 39), (0, 228, 54), (41, 173, 255), (131, 118, 156)]
    cell = inner.w / 8
    for i, col in enumerate(pal):
        pygame.draw.rect(s, col, (inner.x + cell * (1 + i), inner.y + inner.h * .55, cell, cell))
    _body(s, (0, h * .74, w, h * .26), (200, 196, 186), 8)
    for row in range(2):
        for i in range(10):
            pygame.draw.rect(s, (150, 146, 136), (w * (.06 + i * .09), h * (.79 + row * .09), w * .07, h * .06),
                             border_radius=_f(2))


def _ports(s, w, h):
    for i, col in enumerate(((60, 90, 150), (170, 90, 60), (70, 140, 100))):
        surf = pygame.Surface((int(w * .46), int(h * .86)), pygame.SRCALPHA)
        _body(surf, surf.get_rect(), col, 6)
        pygame.draw.rect(surf, shade(col, 1.4), (0, 0, surf.get_width() * .1, surf.get_height()))
        surf = pygame.transform.rotate(surf, (i - 1) * -12)
        s.blit(surf, (w * (.06 + i * .22), h - surf.get_height()))


def _favorites(s, w, h):
    _body(s, (0, 0, w, h), (52, 46, 30), 22)
    cx, cy, r = w / 2, h / 2, h * .36
    pts = [(cx + (r if i % 2 == 0 else r * .45) * math.cos(-math.pi / 2 + i * math.pi / 5),
            cy + (r if i % 2 == 0 else r * .45) * math.sin(-math.pi / 2 + i * math.pi / 5)) for i in range(10)]
    pygame.draw.polygon(s, (246, 196, 72), pts)
    pygame.draw.polygon(s, (180, 130, 40), pts, _f(3))


def _recents(s, w, h):
    _body(s, (0, 0, w, h), (30, 44, 60), 22)
    c, r = (int(w / 2), int(h / 2)), int(h * .34)
    pygame.draw.circle(s, (230, 236, 244), c, r)
    pygame.draw.circle(s, (90, 150, 200), c, r, _f(5))
    pygame.draw.line(s, (30, 40, 50), c, (c[0], c[1] - r * .7), _f(5))
    pygame.draw.line(s, (30, 40, 50), c, (c[0] + r * .5, c[1] + r * .1), _f(5))


def _all_games(s, w, h):
    """The All Games shelf (owner, 2026-11-22): three carts fanned out on a dark tile."""
    _body(s, (0, 0, w, h), (40, 40, 48), 22)
    for i, (col, ang) in enumerate((((200, 80, 80), -14), ((80, 150, 210), 0), ((230, 190, 70), 14))):
        cart = pygame.Surface((max(1, int(w * .30)), max(1, int(h * .44))), pygame.SRCALPHA)
        rect = cart.get_rect()
        pygame.draw.rect(cart, col, rect, border_radius=max(1, int(w * .03)))
        label = rect.inflate(-rect.w * .3, -rect.h * .55).move(0, -rect.h * .12)
        pygame.draw.rect(cart, (245, 240, 228), label, border_radius=max(1, int(w * .015)))
        rot = pygame.transform.rotozoom(cart, ang, 1)
        s.blit(rot, (w / 2 - rot.get_width() / 2 + (i - 1) * w * .17,
                     h / 2 - rot.get_height() / 2 + abs(i - 1) * h * .03))


def _new_games(s, w, h):
    """The New Games shelf (owner, 2026-11-22, item 9): a cart with a gold NEW ribbon."""
    from .art import text
    _body(s, (0, 0, w, h), (40, 36, 24), 22)
    cart = pygame.Rect(0, 0, int(w * .42), int(h * .56))
    cart.center = (w // 2, h // 2 + int(h * .04))
    pygame.draw.rect(s, (120, 150, 210), cart, border_radius=max(1, int(w * .03)))
    pygame.draw.rect(s, (245, 240, 228), cart.inflate(-cart.w * .3, -cart.h * .55).move(0, -cart.h * .12),
                     border_radius=max(1, int(w * .015)))
    rib = pygame.Surface((max(1, int(w * .5)), max(1, int(h * .16))), pygame.SRCALPHA)
    rib.fill((236, 190, 70))
    t = text(max(8, int(h * .11)), "NEW", (40, 30, 10), printed=True)
    rib.blit(t, ((rib.get_width() - t.get_width()) // 2, (rib.get_height() - t.get_height()) // 2))
    rib = pygame.transform.rotozoom(rib, 28, 1)
    s.blit(rib, (cart.right - rib.get_width() * .7, cart.top - rib.get_height() * .45))


CONSOLES = {
    "nes": (1.50, _nes), "snes": (1.45, _snes), "megadrive": (1.45, _megadrive),
    "mastersystem": (1.60, _mastersystem), "gb": (0.62, _gb), "gbc": (0.64, _gbc),
    "gba": (1.75, _gba), "nds": (0.95, _nds), "n64": (1.35, _n64), "psx": (1.30, _psx),
    "pico8": (1.10, _pico8), "ports": (1.20, _ports),
    "favorites": (1.0, _favorites), "recents": (1.0, _recents), "all": (1.0, _all_games),
    "new": (1.0, _new_games),
}


def console_aspect(shelf_id: str) -> float:
    return CONSOLES.get(shelf_id, CONSOLES["ports"])[0]


_PRELOADED: dict = {}   # path -> its picture, read and decoded on the "console-pictures" thread (preload); used once


def preload(shelf_ids, *folder_lists) -> "threading.Thread":
    """Read and decode each shelf's <id>.png from the first folder of each list that has one, on a thread, so the warm-up
    piece that sizes it (ConsoleCache._base > load_picture) only scales it: SP 4 2026-12-19, a still frame was 140-179 ms
    with load_picture in it. The same file, the same picture: load_picture takes the decoded one instead of reading it."""
    import threading
    lists = [list(f) for f in folder_lists]

    def run():
        import time
        for sid in shelf_ids:
            found = False
            for folders in lists:                   # (the first picture _base would use: the own ones, drawn ones, folders)
                for folder in folders:
                    path = Path(folder) / f"{sid}.png"
                    if safe_fs.is_file(path):
                        try:
                            _PRELOADED.setdefault(str(path), (time.monotonic(), pygame.image.load(str(path))))
                        except (pygame.error, OSError, ValueError):
                            pass
                        found = True
                        break
                if found:
                    break
        while len(_PRELOADED) > 64:                 # (pictures never asked for: let go of the oldest)
            _PRELOADED.pop(next(iter(_PRELOADED)), None)
    t = threading.Thread(target=run, name="console-pictures", daemon=True)
    t.start()
    return t


PRELOAD_KEEP_S = 120.0   # a preloaded picture older than this is read again (the file may have changed since)


def _preloaded(path: str):
    got = _PRELOADED.pop(path, None)
    if got is None:
        return None
    import time
    return got[1] if time.monotonic() - got[0] < PRELOAD_KEEP_S else None


def load_picture(shelf_id: str, height: int, dirs=()):
    """<shelf_id>.png from the first folder in `dirs` that has a readable one, at `height`; else None."""
    from . import scale
    for folder in dirs:
        path = Path(folder) / f"{shelf_id}.png"
        if safe_fs.is_file(path):
            try:
                img = _preloaded(str(path)) or pygame.image.load(str(path))
                if scale.finer(height, BASE_H) > 1 and BASE_H <= img.get_height() <= 2 * height:      # its own pixels: made smaller only once, when shown
                    return img.convert_alpha() if pygame.display.get_surface() else img
                tall = height if scale.finer(height, BASE_H) == 1 else max(BASE_H, min(height, img.get_height()))
                w = max(1, round(img.get_width() * tall / img.get_height()))
                return pygame.transform.smoothscale(img, (w, tall))
            except (pygame.error, OSError, ValueError, ZeroDivisionError):
                pass
    return None


def render_console(shelf_id: str, height: int | None = None, dirs=()):
    """A picture from the first folder in `dirs` that has <shelf_id>.png, else a drawing."""
    height = base_h() if height is None else height
    pic = load_picture(shelf_id, height, dirs)
    if pic is not None:
        return pic
    aspect, fn = CONSOLES.get(shelf_id, CONSOLES["ports"])
    w = int(round(height * aspect))
    s = pygame.Surface((w, height), pygame.SRCALPHA)
    from . import scale
    was, _finer[0] = _finer[0], scale.finer(height, BASE_H)
    try:
        fn(s, w, height)
    finally:
        _finer[0] = was
    return s


# SHARED icons: a system whose own icon is another shelf's drawing (assets/consoles_drawn/<that>.png). Owner 2026-12-01,
# "one cabinet for both": the arcade cabinet (tools/draw_arcade.py) is FinalBurn Neo's and MAME's own icon.
SHARED = {"fbneo": "arcade", "mame": "arcade"}
# STAND-IN icons: a system without a drawn console of its own shows another one's until the cart session draws its own
# (the generic Deck-style ports.png rather than another make's console). None left: every system has its own since
# 2026-12-01 (atari2600 / atari7800 / neogeo 2026-11-30; sega32x / ngpc / lynx / wswanc / virtualboy / saturn / dos /
# scummvm 2026-12-01). A new system without a drawing goes here until it gets one.
STAND_IN: dict = {}
ICON_OF = {**SHARED, **STAND_IN}         # what a shelf shows when it isn't its own id's picture


class ConsoleCache:
    def __init__(self, dirs=(), own=(), badge=None, drawn=(), aliases=None, special=None):
        """dirs: picture folders (the last resort before a drawing); own: the owner's
        own pictures, tried first; drawn: CartShelf's code-drawn console icons
        (assets/consoles_drawn, Shell Studio; 2026-11-21 owner: they replace the AI badges),
        tried next; badge: sid -> CartShelf badge or None (2026-11-20), tried after them."""
        self.dirs = list(dirs)
        self.own = list(own)
        self.drawn = list(drawn)
        self.badge = badge
        # shelf id -> another id's drawn picture to use when it has none of its own (PC build: Steam /
        # Epic / Minecraft without a readable launcher icon -> the Deck-style "ports" drawing)
        self.aliases = dict(aliases or {})
        # shelf id -> a picture drawn for it, or None (custom folders: folder_look.picture), tried first
        self.special = special
        self.base: dict = {}
        self.colour = None             # (shelf id, its drawn picture) -> that picture in the user's colour
        self.look: dict = {}           # shelf id -> whose drawn picture it has (wake.py); not there: another kind of picture
        self.scaled: OrderedDict = OrderedDict()

    def _base(self, shelf_id: str):
        base = self.base.get(shelf_id)
        if base is None:
            base = self.special(shelf_id) if self.special is not None else None
            if base is None and any(safe_fs.is_file(Path(d) / f"{shelf_id}.png") for d in self.own):
                base = render_console(shelf_id, base_h(), self.own)
            if base is None:
                base = load_picture(shelf_id, base_h(), self.drawn)   # None: none, or unreadable
                self.look[shelf_id] = shelf_id if base is not None else ""
                if base is not None and self.colour is not None:
                    base = self.colour(shelf_id, base)            # a colour the user chose for it (console_colours.py)
            if base is None and shelf_id in self.aliases:
                base = load_picture(self.aliases[shelf_id], base_h(), self.drawn)
                self.look[shelf_id] = self.aliases[shelf_id] if base is not None else ""
            if base is None and self.badge is not None:
                base = self.badge(shelf_id)
            if base is None:
                base = render_console(shelf_id, base_h(), self.dirs)
            self.base[shelf_id] = base
        return base

    def forget(self, shelf_id: str) -> None:
        """Redraw one system's picture (its icon changed)."""
        self.base.pop(shelf_id, None)
        self.look.pop(shelf_id, None)
        for k in [k for k in self.scaled if k[0] == shelf_id]:
            self.scaled.pop(k, None)

    def preload(self, shelf_ids):
        """Their pictures read and decoded on a thread (module preload): the user's own, CartShelf's drawn ones, the folders."""
        ids = [i for i in shelf_ids if i not in self.base]
        return preload(ids + [self.aliases[i] for i in ids if i in self.aliases], self.own, self.drawn, self.dirs)

    def aspect(self, shelf_id: str) -> float:
        base = self._base(shelf_id)
        return base.get_width() / base.get_height()

    def get(self, shelf_id: str, height: float, dim: bool = False, rest: float | None = None):
        """`rest`: the height it rests at when it looks like this (chosen / dimmed beside). While things move it is stretched from
        that one kept picture, as the carts are (art.ArtCache.get), so a console needs two smooth resizes ever. Every 24 px step on
        the way used to be its own (15-20 ms each on the SP), and with many systems they pushed each other out of `scaled`: made
        again on every pass (SP 6 0.9.18 t2: Systems page frames of 110-129 ms)."""
        q = max(8, int(round(height / 4)) * 4)
        key = (shelf_id, q, dim)
        surf = self.scaled.get(key)
        if surf is not None:
            self.scaled.move_to_end(key)
            return surf
        from .art import draft, use_draft
        from .art import DRAFT
        if rest is not None and DRAFT[0]:
            src = self.get_exact(shelf_id, max(8, int(round(rest / 4)) * 4), dim)
            return src if src.get_height() == q else \
                pygame.transform.scale(src, (max(1, round(src.get_width() * q / src.get_height())), q))
        if use_draft():   # moving, or enough exact resizes this frame: see art.draft
            return draft(lambda size: self.get_exact(shelf_id, size, dim), q)
        return self.get_exact(shelf_id, q, dim)

    def get_exact(self, shelf_id: str, q: int, dim: bool = False):
        key = (shelf_id, q, dim)
        surf = self.scaled.get(key)
        if surf is not None:
            self.scaled.move_to_end(key)
            return surf
        base = self._base(shelf_id)
        w = max(1, round(base.get_width() * q / base.get_height()))
        from .art import smoothscale
        surf = smoothscale(base, (w, q))
        if dim:
            # "less": beside the chosen console in the upright / cover look (owner's pick, 2026-11-23)
            surf.fill((205, 205, 212) if dim == "less" else (140, 140, 150), special_flags=pygame.BLEND_RGB_MULT)
        from .art import fast
        surf = fast(surf)
        self.scaled[key] = surf
        while len(self.scaled) > 120:
            self.scaled.popitem(last=False)
        return surf
