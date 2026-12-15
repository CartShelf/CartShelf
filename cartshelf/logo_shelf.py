"""The start-up logo becomes the shelf (owner's animation #21, 2026-11-23): once start-up is really finished, the nine cases spread along
the width, the line under them grows and drops into the plank, "CartShelf" fades, the first page appears behind and the cases fade.
550 ms; a press ends it and works at once. SP ("lite"): the page opens up and down from the plank line instead of fading in.
Calm: the start-up picture fades into the page, 200 ms (SP: none). Drawn over the finished page, after everything else.
Only after CartShelf's own start-up picture (App.splash): not with the owner's splash.png, not in headless runs.
"""
from __future__ import annotations

import math
from .record import record   # (not dataclasses: motion.Timed is a record, 4b)

import pygame

from . import logo, motion, scene
from .anim import ease_in_out, span
from .scale import px as P

SECONDS, CALM = 0.55, 0.20
SPREAD = 0.65                          # the cases and the line have arrived
PAGE = (0.40, 0.95)                    # the page fades in
OPEN = (0.60, 1.00)                    # SP: the page opens from the plank line
CASES = (0.62, 0.90)                   # the cases (and the line, now in the plank) fade
WORDS = 0.30                           # "CartShelf" and the step's name have gone
EDGE, HOP = 0.09, 12                   # the first / last case's place, as a part of the width; how high a case hops


@record
class Opening(motion.Timed):
    level: str = "full"
    lite: bool = False
    splash: object = None              # the start-up picture as it was shown last
    back: object = None                # its backdrop alone
    cases: tuple = ()                  # ((picture, x, bottom y), ...)
    line: tuple = ()                   # (left, right, y, height)


def own_picture(app) -> bool:
    """CartShelf's own start-up picture (with the logo) is on the screen."""
    from .boot_look import place
    return getattr(app, "_splash_bg", None) is not None and \
        getattr(app, "_splash_bar_y", None) == place(*app.canvas.get_size()).bar_y


def start(app):
    """The motion, when start-up is finished and its picture is still on the canvas; None = straight to the page."""
    level = motion.on(app.cfg, "logo")
    lite = motion.build(app.cfg) == "lite"
    if not level or not own_picture(app) or (level == "calm" and lite):
        return None
    from .boot_look import _case_columns, place
    w, h = app.canvas.get_size()
    where = place(w, h)                                    # as App.splash
    full = logo.draw(where.zoom)
    lx, ly = where.at
    base = P(logo.BASE * where.zoom) + P(2 * where.zoom)
    cases = []
    for x0, x1 in _case_columns(where.zoom):
        pic = full.subsurface(pygame.Rect(x0, 0, x1 - x0, base).clip(full.get_rect())).copy()
        cases.append((pic, lx + x0, ly + base))
    bar = full.subsurface((0, base, full.get_width(), full.get_height() - base)).get_bounding_rect(min_alpha=40)
    line = (lx + bar.x, lx + bar.right, ly + base + bar.y, bar.h)
    return Opening(SECONDS if level == "full" else CALM, motion.now(), level=level, lite=lite, splash=app.canvas.copy(),
                   back=scene.backdrop(w, h), cases=tuple(cases), line=line)


def plank_y(app) -> int:
    """Where the plank's top is on the first page."""
    from . import compact_look
    from .ui import FLOOR
    w, h = app.canvas.get_size()
    return compact_look.layout(h, app)["floor"] if compact_look.is_compact(w, h) else P(FLOOR) - P(6)


def draw(app) -> None:
    """Over the finished page on app.canvas."""
    m, c = app.opening, app.canvas
    p = m.part(motion.now())
    if p >= 1 or not m.running(motion.now()) or m.splash.get_size() != c.get_size():
        app.opening = None
        return
    w, h = c.get_size()
    if m.level == "calm":
        m.splash.set_alpha(int(255 * (1 - p)))
        c.blit(m.splash, (0, 0))
        return
    top = plank_y(app)
    if m.lite:
        q = ease_in_out(span(p, *OPEN))
        up, down = int(top * (1 - q)), int(top + (h - top) * q)
        c.blit(m.back, (0, 0), (0, 0, w, up))
        c.blit(m.back, (0, down), (0, down, w, h - down))
    else:
        hide = 1 - span(p, *PAGE)
        if hide > 0:
            m.back.set_alpha(int(255 * hide))
            c.blit(m.back, (0, 0))
            m.back.set_alpha(None)                       # a shared picture (scene.backdrop)
    if p < WORDS:
        m.splash.set_alpha(int(255 * (1 - p / WORDS)))
        y = m.line[2] + m.line[3] + P(2)                 # only what is under the logo
        c.blit(m.splash, (0, y), (0, y, w, h - y))
    q, left = ease_in_out(span(p, 0.0, SPREAD)), 1 - span(p, *CASES)
    if left <= 0:
        return
    ground = m.line[2] + (top - m.line[2]) * q
    _line(c, m, q, ground, left, app)
    n = len(m.cases)
    for i, (pic, x, bottom) in enumerate(m.cases):
        to = w * (EDGE + (1 - 2 * EDGE) * i / (n - 1)) - pic.get_width() / 2
        hop = math.sin(math.pi * q) * P(HOP) * (1.0 if i % 2 else 0.5)
        pic.set_alpha(int(255 * left))
        c.blit(pic, (round(x + (to - x) * q), round(ground - (m.line[2] - bottom) - pic.get_height() - hop)))


def _line(c, m, q: float, y: float, alpha: float, app) -> None:
    x0, x1, _, height = m.line
    left, right = round(x0 * (1 - q)), round(x1 + (c.get_width() - x1) * q)
    wood = app.theme.wood()
    col = tuple(int(a + (b - a) * q) for a, b in zip(logo.CREAM, wood))
    s = pygame.Surface((max(1, right - left), height), pygame.SRCALPHA)
    pygame.draw.rect(s, col, s.get_rect(), border_radius=int(height / 2 * (1 - q)))
    s.set_alpha(int(255 * alpha))
    c.blit(s, (left, round(y)))
