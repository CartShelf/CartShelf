"""START > Storage on the handheld (always) / System Information's Storage row, highlighted (the PC): a coloured bar of what fills the card and, under it, the same as a paragraph
("■ Games 62% · 47.1 GB  ■ Scraped art 9% · 6.8 GB ..."), between the rows and the help line (owner's pick "In the Storage
row's info", 2026-12-04: no new page, no extra presses; the words are a paragraph, never rows). The counting is
storage_view.py's; this only draws its newest result. The paragraph is made once per result and kept."""
from __future__ import annotations

import time

import pygame

from . import storage_view
from .art import font, text
from .menu_look import GREY, HELP_Y, LINE, ROW_PITCH, ROW_TOP, ROWS, WORDS
from .scale import px as Px

BAR_H, BAR_AIR, LINE_PITCH, SIZE, CHIP = 14, 10, 19, 15, 10      # handheld units (6 rows on the SP: 3 lines fit above the help)
LIVE_EVERY = 0.5        # while counting, the paragraph is made again at most this often (its words change with every file)
_kept: dict = {}


def legend(parts, width: int, room: int) -> pygame.Surface:
    """The parts as a paragraph: a colour chip before each, flowing on as many lines as needed (at most `room`; past that,
    the sizes are left out)."""
    f = font(Px(SIZE))
    gap, chip, pitch = Px(16), Px(CHIP), Px(LINE_PITCH)

    def lay(with_sizes):
        lines, line, x = [], [], 0
        for _, name, col, n, share in parts:
            words = f"{name} {storage_view.share_words(share)}" + (f" · {storage_view.size_words(n)}" if with_sizes else "")
            w = chip + Px(6) + f.size(words)[0]
            if line and x + gap + w > width:
                lines.append((line, x))
                line, x = [], 0
            x += (gap if line else 0) + w
            line.append((col, words, w))
        if line:
            lines.append((line, x))
        return lines

    lines = lay(True)
    if len(lines) > room:
        lines = lay(False)
    s = pygame.Surface((width, max(1, len(lines)) * pitch), pygame.SRCALPHA)
    for j, (line, wide) in enumerate(lines):            # (all of them: a part is never left out)
        x, cy = (width - wide) // 2, j * pitch + pitch // 2
        for col, words, w in line:
            r = pygame.Rect(x, cy - chip // 2, chip, chip)
            pygame.draw.rect(s, col, r, border_radius=Px(2))
            if col == storage_view.PARTS[-1][2]:                  # Free: the bar's ground, so its chip gets an edge
                pygame.draw.rect(s, GREY, r, 1, border_radius=Px(2))
            t = text(Px(SIZE), words, WORDS)
            s.blit(t, (x + chip + Px(6), cy - t.get_height() // 2))
            x += w + gap
    return s


def bar(c, rect: pygame.Rect, parts) -> None:
    """The parts left to right in their colours, as wide as their shares; one that has anything is at least a pixel."""
    ground = storage_view.PARTS[-1][2]
    radius = rect.h // 2
    pygame.draw.rect(c, ground, rect, border_radius=radius)
    shown = [(col, share) for k, _, col, _, share in parts if k != "free" and share > 0]
    x = float(rect.x)
    for i, (col, share) in enumerate(shown):
        w = rect.w * share
        left, right = round(x), max(round(x) + 1, round(x + w))
        corners = {}
        if i == 0:
            corners.update(border_top_left_radius=radius, border_bottom_left_radius=radius)
        if right >= rect.right:
            right = rect.right
            corners.update(border_top_right_radius=radius, border_bottom_right_radius=radius)
        pygame.draw.rect(c, col, (left, rect.y, right - left, rect.h), **corners)
        x += w
    pygame.draw.rect(c, LINE, rect, 1, border_radius=radius)


def draw(c, menu, row, scan) -> None:
    """menu_look.draw_rows' `extra` for System Information. The page on screen starts a count (once each time it opens, and
    only when the kept one is old); the bar and its paragraph show while the Storage row is the chosen one. `row` None (the
    handheld's Storage page, 2026-12-18): always."""
    if not getattr(menu, "_counted", False):
        menu._counted = True
        scan.start()
    if row is not None and (not menu.items or not 0 <= menu.sel < len(menu.items) or menu.items[menu.sel] is not row):
        return
    res = scan.shown()
    parts = storage_view.breakdown(res)
    if not parts:
        return
    shown = min(len(menu.items), ROWS)
    top = Px(ROW_TOP) + Px(getattr(menu, "low", 0)) + (shown - 1) * Px(ROW_PITCH) + Px(ROW_PITCH) // 2 + Px(BAR_AIR)
    width = c.get_width() - Px(120)
    rect = pygame.Rect(Px(60), top, width, Px(BAR_H))
    bar(c, rect, parts)
    below = rect.bottom + Px(8)
    room = max(1, (Px(HELP_Y) - Px(14) - below) // Px(LINE_PITCH))
    key = (tuple((k, n) for k, _, _, n, _ in parts), width, room, Px(1))
    s = _kept.get("legend") if _kept.get("key") == key else None
    now = time.monotonic()
    if s is not None or (not res.get("done") and _kept.get("legend") is not None and _kept.get("room") == (width, room, Px(1))
                         and now - _kept.get("made", 0) < LIVE_EVERY):
        s = _kept["legend"]
    else:
        s = legend(parts, width, room)
        _kept.update(key=key, legend=s, made=now, room=(width, room, Px(1)))
    c.blit(s, (rect.x, below))
