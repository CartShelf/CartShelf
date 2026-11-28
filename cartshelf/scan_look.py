"""START > Rescan games' progress screen (owner, 2026-11-21: "a loading bar when scanning the
library from the settings menu, like Knulli does"), in the START menu's look (menu_look.py).
`progress` is app.ScanProgress: done / total systems, system (name being read), games found,
finished.

Look (owner chose "Cases on the shelf", 2026-11-21, over a plain progress bar): like the start-up
logo, one flat case per system stands on a cream shelf. Systems already read stand in their badge
colour (badges.COLOURS); the one being read drops in from above; the rest are outlines. The
cases follow library.scan's order; which system case i is comes from the scan itself (progress.ids: the PC and
Android scan their own lists). More cases than the screen is wide for: all of them get narrower (owner picked "A",
2026-11-22), so up to 20 systems on the handheld and 24 on the PC look as they always did.
"""
from __future__ import annotations

import time

import pygame

from . import menu_look as ml, motion
from .scale import px as P
from .art import ellipsize, font, text

SHELF_Y = 290                 # top of the shelf line
CASE_W, CASE_GAP = 28, 6
EDGE = 46                     # a narrowed row leaves this much, as 20 full-size cases on the handheld do
HEIGHTS = [120, 112, 120, 104, 96, 96, 110, 92, 118, 124, 100, 108]   # a varied, book-like row
WAVE_UP = 34                  # how far a case hops (#14)
DROP = 0.28                   # seconds for a case to drop onto the shelf
_drop = {"index": None, "since": 0.0}


def _colour(i: int, ids):
    from .badges import COLOURS
    colours = COLOURS.get(ids[i]) if i < len(ids) else None
    return colours[0] if colours else ml.colour(i)


def layout(total: int, w: int) -> tuple:
    """(left edge of the first case, from one case to the next, case width, whole row) in real pixels for `total` cases
    on a screen `w` wide: the usual size, or narrower cases when the shelf would run off the screen."""
    case_w, gap = P(CASE_W), P(CASE_GAP)
    step, row_w = case_w + gap, total * case_w + (total - 1) * gap
    if row_w + 2 * P(20) > w:
        row_w = w - P(EDGE)
        step = row_w / (total - gap / step)           # the same case : gap proportions
        case_w = max(1, round(step * P(CASE_W) / (P(CASE_W) + gap)))
    return (w - row_w) // 2, step, case_w, row_w


def _case(c, colour, rect, outline_only=False) -> None:
    if outline_only:
        pygame.draw.rect(c, (52, 54, 64), rect, P(2), border_radius=P(5))
        return
    pygame.draw.rect(c, colour, rect, border_radius=P(5))
    # a faint light edge so black and dark cases (Genesis, Master System, N64) stay visible
    pygame.draw.rect(c, (92, 94, 104), rect, P(1), border_radius=P(5))


def draw(c, progress, wave: bool = False) -> None:
    """`wave`: once the scan has ended well, the cases hop one after another (motion.py, #14)."""
    c.fill((18, 18, 24))
    ml.header(c, "Rescan games")
    w, h = c.get_size()
    total = max(1, progress.total)
    done = total if progress.finished else min(progress.done, total)
    now = time.monotonic()
    if _drop["index"] != done:            # a new system started: its case starts to drop
        _drop["index"], _drop["since"] = done, now
    fall = max(0.0, 1.0 - (now - _drop["since"]) / DROP)
    fall = fall * fall                    # eases in: fast at the start, settling on the shelf

    # project B (scale.py): sizes in the handheld's units through P(), positions in real pixels
    shelf_y = P(SHELF_Y)
    x0, step, case_w, row_w = layout(total, w)
    ids = progress.ids
    wave = wave and progress.finished and progress.result is not None
    for i in range(total):
        ch = P(HEIGHTS[i % len(HEIGHTS)])
        x = x0 + round(i * step)
        rect = pygame.Rect(x, shelf_y - ch, case_w, ch)
        if i < done:
            if wave:
                rect.y -= round(P(WAVE_UP) * motion.hop(i, total, motion.now() - progress.finished_at))
            _case(c, _colour(i, ids), rect)
        elif i == done and not progress.finished:
            _case(c, _colour(i, ids), rect.move(0, -int(P(60) * fall) - P(6)))
        else:
            _case(c, None, rect, outline_only=True)
    pygame.draw.rect(c, ml.CREAM, (x0 - P(20), shelf_y + P(4), row_w + P(40), P(10)), border_radius=P(5))

    if progress.finished:
        line = "Done"
    elif progress.system:
        line = "Reading " + progress.system
    else:
        line = "Looking for games"
    t = text(P(22), ellipsize(line, font(P(22)), w - P(120)), ml.CREAM)
    c.blit(t, ((w - t.get_width()) // 2, shelf_y + P(46)))
    n = progress.games
    sub = f"{done} / {total} systems      {n} game{'s' if n != 1 else ''} found"
    t = text(P(16), sub, ml.GREY)
    c.blit(t, ((w - t.get_width()) // 2, shelf_y + P(80)))
    # (App.animating is True while app.scanning is set, so the drop is redrawn every frame)
