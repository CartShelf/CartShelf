"""Press-code lock screens, drawn in code (logic: press_lock.py; looks follow kiosk_look's cards).

draw_lock(canvas, lock)         "Locked": one dot per press of the code, filled as they are pressed; the wrong / wait line.
                                Covers the whole screen (no games show behind it).
draw_entry(canvas, entry)       "Choose a press code" / "Press it again": the presses so far as button chips.
"""
from __future__ import annotations

import pygame

from . import press_lock as P
from .art import font
from .kiosk_look import _card, _chip, _lines, _veil
from .menu_look import CREAM, DIM, GREY, LINE, PAL
from .scale import px as Px

LOCK_BG = (14, 14, 20)


def _dots(canvas, n, filled, cx, cy) -> None:
    r, gap = Px(9), Px(26)
    x = cx - gap * (n - 1) // 2
    for i in range(n):
        if i < filled:
            pygame.draw.circle(canvas, CREAM, (x + i * gap, cy), r)
        else:
            pygame.draw.circle(canvas, LINE, (x + i * gap, cy), r, Px(2))


def draw_lock(canvas, lock) -> None:
    canvas.fill(LOCK_BG)
    r = _card(canvas, "Locked", h=230)
    y = _lines(canvas, r, [(17, "Enter your press code.", GREY)], r.y + Px(78))
    _dots(canvas, lock.length, len(lock.typed), r.centerx, y + Px(30))
    if lock.message:
        _lines(canvas, r, [(17, lock.message, PAL[0])], y + Px(62))
    _lines(canvas, r, [(15, "D-pad, A, B, X, Y and the shoulder buttons", DIM)], r.bottom - Px(44))


def _chip_row(canvas, buttons, cx, cy) -> None:
    labels = P.names(buttons)
    f = font(Px(20))
    widths = [max(Px(46), f.size(s)[0] + Px(26)) for s in labels]
    gap = Px(10)
    x = cx - (sum(widths) + gap * max(0, len(widths) - 1)) // 2
    for s, w in zip(labels, widths):
        _chip(canvas, s, x + w // 2, cy)
        x += w + gap


def draw_entry(canvas, entry) -> None:
    _veil(canvas)
    r = _card(canvas, "Press it again" if entry.again else "Choose a press code", h=300)
    y = _lines(canvas, r, [(17, f"Press {P.MIN_PRESSES} to {P.MAX_PRESSES} buttons, then START.", GREY)], r.y + Px(78))
    if entry.typed:
        _chip_row(canvas, entry.typed, r.centerx, y + Px(30))
    else:
        _lines(canvas, r, [(15, "D-pad, A, B, X, Y, L1, R1, L2, R2", DIM)], y + Px(20))
    if entry.message:
        _lines(canvas, r, [(17, entry.message, PAL[0])], y + Px(62))
    _lines(canvas, r, [(14, f"Forgot it later? Put {P.UNLOCK_FILE} on the games SD card.", DIM),
                       (16, "SELECT  " + ("Clear" if entry.typed else "Cancel"), CREAM)], r.bottom - Px(66))
