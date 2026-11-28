"""PC: a right click on a cart opens that game's own menu as a small card beside it (owner's pick B, 2026-11-23); the shelf stays to be seen.
The rows are hold_menu's (the phone's sheet shows the same). An ordinary menu in a grid of COLS: keys and pads move in it, B / Esc and a
click outside close it. Never in a locked kiosk (hold_menu.can): the right click is START there, as everywhere else on the screen.
"""
from __future__ import annotations

import pygame

from . import hold_menu, menu_look as ml, pointer
from .art import ellipsize, font, text
from .scale import px as P

COLS = 2
W, H, LOW, GAP, HEAD, EDGE = 112, 72, 50, 8, 38, 14          # handheld units; a tile is never lower than LOW
FILL, LINE, TILE = (18, 19, 26), (70, 72, 88), (34, 36, 46)
SHORT = {"About this game": "About"}


def open_for(app, i: int) -> bool:
    """The card for the game at place `i` on the shelf, which becomes the chosen one. False: none (START then)."""
    if app.mode != "shelf" or not hold_menu.open_for(app, i):
        return False
    app.menu.card, app.menu.tiles, app.menu.cols = True, True, COLS
    return True


def open_desk(app) -> None:
    """PC: a right click on the bare desk or house wall (pointer.desk_click; owner, 2026-11-26: "a small window ... do not open
    right away"): the same card, titled after the scene, with the Desk Editor first and Theme > Background beside it."""
    from . import menus
    from .menus import Item, Menu
    title = "House wall" if app.theme.scene == "wall" else "Desk"
    menu = Menu(title, [Item("Desk Editor", action=app.open_desk_editor, close=True, help="Stick, move and turn stickers and posters."),
                        menus.submenu(menus.BACKGROUND, lambda: menus.background_page(app), "What is behind the carts, and its colours.")])
    menu.card, menu.tiles, menu.cols = True, True, COLS
    app.menu = menu.load()
    app.sounds.play("open")


def card_rect(c, menu) -> tuple:
    """(the card, a tile's height) on this canvas."""
    w, h = c.get_size()
    rows = max(1, -(-len(menu.items) // COLS))
    tall = min(P(H), max(P(LOW), (h - 2 * P(EDGE) - P(HEAD) - P(GAP)) // rows - P(GAP)))
    wide = COLS * P(W) + (COLS + 1) * P(GAP)
    r = pygame.Rect(0, 0, wide, P(HEAD) + rows * (tall + P(GAP)))
    r.x = min(w // 2 + P(96), w - P(EDGE) - wide)
    r.y = max(P(EDGE), min(P(44), h - P(EDGE) - r.h))
    return r, tall


def draw(c, app) -> None:
    menu = app.menu
    veil = pygame.Surface(c.get_size())
    veil.set_alpha(90)
    c.blit(veil, (0, 0))
    r, tall = card_rect(c, menu)
    pygame.draw.rect(c, FILL, r, border_radius=P(16))
    pygame.draw.rect(c, LINE, r, max(1, P(1)), border_radius=P(16))
    c.blit(text(P(18), ellipsize(menu.title, font(P(18)), r.w - P(28)), ml.CREAM), (r.x + P(14), r.y + P(10)))
    pointer._hits.clear()                                # nothing of the shelf is under the mouse now
    w, h = c.get_size()                                  # a click outside: closed (around it: a panel gives way to anything under it)
    for x in ((0, 0, w, r.y), (0, r.bottom, w, h - r.bottom), (0, r.y, r.x, r.h), (r.right, r.y, w - r.right, r.h)):
        pointer.hit(x, "action", "b")
    pointer.hit(r, "panel")
    for i, item in enumerate(menu.items):
        t = pygame.Rect(r.x + P(GAP) + (i % COLS) * (P(W) + P(GAP)), r.y + P(HEAD) + (i // COLS) * (tall + P(GAP)), P(W), tall)
        chosen = i == menu.sel
        ink = (24, 24, 30) if chosen else ml.CREAM
        pygame.draw.rect(c, ml.CREAM if chosen else TILE, t, border_radius=P(12))
        pic = ml.icon(ml.icon_name(item.label), ml.colour(i))
        k = P(26) / pic.get_height()
        pic = pygame.transform.smoothscale(pic, (round(pic.get_width() * k), P(26)))
        words = SHORT.get(item.label, item.label)
        if item.kind == "toggle":
            words += ": On" if item.value else ""
        lines = ml.wrap(words, font(P(14)), t.w - P(10), 2)
        line_h = font(P(14)).get_linesize()
        top = t.y + max(P(3), (t.h - P(26) - P(3) - line_h * len(lines)) // 2)
        c.blit(pic, pic.get_rect(midtop=(t.centerx, top)))
        for j, words in enumerate(lines):
            s = text(P(14), words, ink)
            c.blit(s, s.get_rect(midtop=(t.centerx, top + P(26) + P(3) + j * line_h)))
        pointer.hit(t, "tile", i)
