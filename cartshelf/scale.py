"""Drawing scale (project B, owner-approved 2026-11-22).

Every on-screen size in the drawing code is written in the handheld's units (the RG SP's 720x480 canvas). The PC
build draws the same look 1.5x bigger on a 1280x720 canvas, so text, carts and pictures are drawn at that size
instead of being scaled up afterwards. Drawing code says:

    from . import scale
    font(scale.px(20))                       # sizes, positions, gaps, line widths, font sizes (whole pixels)
    x += scale.pxf(12.5)                     # floats (motion distances)

Never `from .scale import S`: that copies the value once; read `scale.S`. Widths taken from the canvas
(c.get_width(), Renderer.w) are already in real pixels and need no px().

S == 1 (the handheld, the PC dev run, and the PC build until project B's last step): px / pxf return the number
UNCHANGED (same value, same type), so nothing drawn on the SP can move by a pixel. config.load_config sets S from
the profile (or CARTSHELF_DRAW_SCALE on a PC, a developer switch while project B is being built).
"""
from __future__ import annotations

from collections import namedtuple

import pygame

S = 1.0

# (collections.namedtuple, not typing.NamedTuple: the same tuple, and typing was 36 ms of every start on the SP; lean imports 2026-12-05)
Art = namedtuple("Art", ("cart", "console", "mb"), defaults=(260, 220, 0), module=__name__)
Art.__doc__ = """How tall carts (with their labels) and consoles are drawn once, in pixels, and the memory for the carts' pictures (0: only counts, as ever).
    A number of the build / device (profiles.art_for), not of S: a phone and a TV draw at the same S."""


OLD = Art()              # the handheld's: every picture word for word what it always was
ART = OLD


def set_scale(s: float, art: Art = OLD) -> None:
    global S, ART
    S = float(s) if s and s > 0 else 1.0
    ART = art


def finer(h: float, least: int) -> float:
    """How much taller than the handheld's base a picture is drawn (1.0 up to that): details of a set pixel size grow with it."""
    return h / least if ART != OLD and h > least else 1.0


def px(n):
    """A size in the handheld's units -> whole pixels on this canvas (n itself when S == 1)."""
    if S == 1:
        return n
    return int(round(n * S))


def pxf(n):
    """A size in the handheld's units -> pixels as a float (n itself when S == 1)."""
    if S == 1:
        return n
    return n * S


def size(w, h) -> tuple:
    """A surface size in the handheld's units -> pixels (at least 1 x 1)."""
    if S == 1:
        return (w, h)
    return (max(1, px(w)), max(1, px(h)))


def _edge(v: float, k: float) -> int:
    return int(round(v * k))


class Pen:
    """pygame.draw for a drawing written in the handheld's units, on a surface made at scale k (default scale.S).
    k == 1: every call goes to pygame.draw with exactly the arguments given (the SP draws what it always drew).
    Otherwise rectangles keep their edges together (each edge rounded on its own, so neighbours still touch), line
    widths and radii scale, and pixel() draws a k x k block."""

    def __init__(self, surf, k: float | None = None):
        self.s = surf
        self.k = S if k is None else float(k)

    def _r(self, rect):
        k = self.k
        x, y, w, h = rect
        x0, y0 = _edge(x, k), _edge(y, k)
        return pygame.Rect(x0, y0, max(1, _edge(x + w, k) - x0), max(1, _edge(y + h, k) - y0))

    def _w(self, width):
        return width if not width else max(1, int(round(width * self.k)))

    def _p(self, pt):
        return (pt[0] * self.k, pt[1] * self.k)

    def rect(self, colour, rect, width=0, border_radius=0, **corners):
        if self.k == 1:
            return pygame.draw.rect(self.s, colour, rect, width, border_radius, **corners)
        corners = {n: (int(round(v * self.k)) if v > 0 else v) for n, v in corners.items()}
        return pygame.draw.rect(self.s, colour, self._r(rect), self._w(width),
                                int(round(border_radius * self.k)) if border_radius > 0 else border_radius, **corners)

    def ellipse(self, colour, rect, width=0):
        if self.k == 1:
            return pygame.draw.ellipse(self.s, colour, rect, width)
        return pygame.draw.ellipse(self.s, colour, self._r(rect), self._w(width))

    def circle(self, colour, centre, radius, width=0, **quarters):
        if self.k == 1:
            return pygame.draw.circle(self.s, colour, centre, radius, width, **quarters)
        return pygame.draw.circle(self.s, colour, self._p(centre), radius * self.k, self._w(width), **quarters)

    def line(self, colour, start, end, width=1):
        if self.k == 1:
            return pygame.draw.line(self.s, colour, start, end, width)
        return pygame.draw.line(self.s, colour, self._p(start), self._p(end), self._w(width))

    def lines(self, colour, closed, points, width=1):
        if self.k == 1:
            return pygame.draw.lines(self.s, colour, closed, points, width)
        return pygame.draw.lines(self.s, colour, closed, [self._p(p) for p in points], self._w(width))

    def aaline(self, colour, start, end, *a):
        if self.k == 1:
            return pygame.draw.aaline(self.s, colour, start, end, *a)
        return pygame.draw.aaline(self.s, colour, self._p(start), self._p(end), *a)

    def polygon(self, colour, points, width=0):
        if self.k == 1:
            return pygame.draw.polygon(self.s, colour, points, width)
        return pygame.draw.polygon(self.s, colour, [self._p(p) for p in points], self._w(width))

    def arc(self, colour, rect, start, stop, width=1):
        if self.k == 1:
            return pygame.draw.arc(self.s, colour, rect, start, stop, width)
        return pygame.draw.arc(self.s, colour, self._r(rect), start, stop, self._w(width))

    def pixel(self, x, y, colour):
        if self.k == 1:
            return self.s.set_at((x, y), colour)
        self.s.fill(colour, self._r((x, y, 1, 1)))


def surface_bytes(surf) -> int:
    return surf.get_width() * surf.get_height() * surf.get_bytesize() if isinstance(surf, pygame.Surface) else 0


def trim(cache, max_items: int, budget_mb: float, keep=(), always: bool = False) -> None:
    """Drop the oldest entries of an insertion-ordered cache (OrderedDict / dict) while it holds more than
    `max_items`, or (only when drawing above 1x, project B) more than `budget_mb` of pictures: at 1.5x every cached
    picture is 2.25x the pixels, so a count alone let the PC hold 2.25x the memory (pc-speed-2026-11-22.md).
    S == 1: exactly the count rule it always had. `keep`: keys never dropped (e.g. the shared desk). `always`: the budget at any scale."""
    def drop_oldest() -> bool:
        for k in cache:
            if k not in keep:
                del cache[k]
                return True
        return False

    while len(cache) > max_items:
        if not drop_oldest():
            return
    if S == 1 and not always:
        return
    budget = budget_mb * 2 ** 20
    total = sum(surface_bytes(v) for v in cache.values())
    while total > budget and len(cache) > 1:
        first = next((k for k in cache if k not in keep), None)
        if first is None:
            return
        total -= surface_bytes(cache[first])
        del cache[first]


def canvas_size(width: int, height: int, s: float) -> tuple:
    """The canvas for a profile's size in the handheld's units at scale s: (852, 480) at 1.5 -> (1280, 720).
    Whole multiples of 8 so a 16:9 canvas stays exactly 16:9."""
    if s == 1:
        return width, height
    return int(round(width * s / 8)) * 8, int(round(height * s / 8)) * 8


from . import one_pixel  # noqa: E402,F401 - the guard round pygame's smoothscale
