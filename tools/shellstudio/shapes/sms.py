"""Master System / Game Gear lit cart (2026-12-21): the printed red grid band (spec mark "grid") and the
words printed white on it (sms.logo.json). lit.py paints only windows and screws, so the band is ink here."""
from __future__ import annotations

import pygame


def paint_grid(cart, alb, mm, rect, mk):
    R = cart.R
    x, y, w, h = mk["rect"]
    cols, rows = max(1, int(mk.get("cols", 4))), max(1, int(mk.get("rows", 1)))
    pygame.draw.rect(alb, (*R.hex_rgb(mk.get("colour", "#b01818")), 255), rect(mk["rect"]))
    ink, lw = (*R.hex_rgb(mk.get("line_colour", "#140a0a")), 255), max(1, mm(mk.get("line", 0.25)))
    for i in range(cols + 1):
        gx = mm(x + w * i / cols)
        pygame.draw.line(alb, ink, (gx, mm(y)), (gx, mm(y + h)), lw)
    for j in range(rows + 1):
        gy = mm(y + h * j / rows)
        pygame.draw.line(alb, ink, (mm(x), gy), (mm(x + w), gy), lw)


def albedo(cart, alb, mm, rect):
    for mk in cart.spec["marks"]:
        if mk.get("type") == "grid":
            paint_grid(cart, alb, mm, rect, mk)
    from .. import lit
    old, cart.R.SS = cart.R.SS, lit.SS                                # the wording at the lit map's scale
    try:
        pen = cart.R._Pen(cart.spec)
        for wd in lit.logo_wording(cart.spec) or cart.R.wording_lines(cart.spec):   # "print": white ink over the band
            if wd.get("print"):
                cart.R._wording(alb, pen, wd)
    finally:
        cart.R.SS = old
