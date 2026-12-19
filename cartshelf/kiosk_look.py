"""Kiosk mode screens, all drawn in code (CartShelf wording only). Logic: kiosk.py.

draw_notice(canvas, kiosk)       "Kiosk mode is on": shows the unlock combo as button chips (A to continue)
draw_combo_entry(canvas, entry)  "Choose your unlock buttons": chips for what is held now, message line
draw_try(canvas, kiosk)          PC: "Try it once", before it is turned on (owner's pick C, 2026-11-25). `keys` = the keyboard's keys too (PC)
draw_lock_icon(canvas, x, y)     small padlock for the header / bar when kiosk is locked

Sizes are in the handheld's units through scale.px (canvas width / height come from the canvas itself).
Colours come from the start-up logo like the START menu (menu_look).
"""
from __future__ import annotations

import pygame

from . import kiosk as K, scale
from .art import ellipsize, font, text
from .menu_look import CREAM, DIM, GREY, INK, LINE, PAL, TILE
from .scale import px as Px

VEIL = 215
CARD_W, CARD_H = 500, 270


def _veil(canvas):
    v = pygame.Surface(canvas.get_size(), pygame.SRCALPHA)
    v.fill((0, 0, 0, VEIL))
    canvas.blit(v, (0, 0))


def _card(canvas, title, y_off=0, w=CARD_W, h=CARD_H):
    """The dark card with a coloured top line and its title; returns its rect."""
    cw, ch = canvas.get_size()
    w, h = min(Px(w), cw - Px(24)), Px(h)
    r = pygame.Rect((cw - w) // 2, (ch - h) // 2 + y_off, w, h)
    pygame.draw.rect(canvas, TILE, r, border_radius=Px(14))
    pygame.draw.rect(canvas, LINE, r, Px(2), border_radius=Px(14))
    seg = (r.w - Px(40)) // 4
    for i, c in enumerate(PAL):
        pygame.draw.rect(canvas, c, (r.x + Px(20) + i * seg, r.y + Px(14), seg - Px(4), Px(4)), border_radius=Px(2))
    t = text(Px(26), title, CREAM)
    canvas.blit(t, (r.centerx - t.get_width() // 2, r.y + Px(30)))
    return r


def _chip(canvas, label, cx, cy, lit=True):
    """One button as a pill; returns its width."""
    f = font(Px(20))
    w = max(Px(46), f.size(label)[0] + Px(26))
    h = Px(38)
    r = pygame.Rect(cx - w // 2, cy - h // 2, w, h)
    pygame.draw.rect(canvas, CREAM if lit else (44, 46, 58), r, border_radius=h // 2)
    pygame.draw.rect(canvas, (255, 255, 255) if lit else LINE, r, Px(2), border_radius=h // 2)
    t = text(Px(20), label, INK if lit else DIM)
    canvas.blit(t, (r.centerx - t.get_width() // 2, r.centery - t.get_height() // 2))
    return w


def _chips(canvas, buttons, cx, cy, lit=True):
    """A row of chips joined by '+', centred on cx."""
    f = font(Px(20))
    labels = [K.BUTTON_NAMES.get(b, b.upper()) for b in buttons]
    widths = [max(Px(46), f.size(s)[0] + Px(26)) for s in labels]
    gap = Px(24)
    total = sum(widths) + gap * max(0, len(widths) - 1)
    x = cx - total // 2
    for i, (s, w) in enumerate(zip(labels, widths)):
        _chip(canvas, s, x + w // 2, cy, lit)
        x += w
        if i < len(labels) - 1:
            p = text(Px(20), "+", GREY)
            canvas.blit(p, (x + (gap - p.get_width()) // 2, cy - p.get_height() // 2))
            x += gap


def _lines(canvas, r, rows, y):
    """Centred text lines (size, words, colour) starting at y; returns the next y."""
    f_max = r.w - Px(40)
    for size, words, colour in rows:
        words = ellipsize(words, font(Px(size)), f_max)
        t = text(Px(size), words, colour)
        canvas.blit(t, (r.centerx - t.get_width() // 2, y))
        y += t.get_height() + Px(6)
    return y


KEY_W, KEY_H = 560, 300          # the cards with the keyboard's keys


def _cap(c, label, x, mid, lit=True) -> None:
    """A key of the keyboard: the hints' square keycap, at the chips' size; x = its left edge."""
    w, h = _cap_w(label), Px(34)
    fill = CREAM if lit else (44, 46, 58)
    pygame.draw.rect(c, tuple(int(v * 0.6) for v in fill), (x, mid - h // 2 + Px(3), w, h), border_radius=Px(5))
    pygame.draw.rect(c, fill, (x, mid - h // 2, w, h), border_radius=Px(5))
    t = text(Px(19), label, INK if lit else DIM)
    c.blit(t, (x + (w - t.get_width()) // 2, mid - t.get_height() // 2))


def _cap_w(label) -> int:
    return max(Px(40), font(Px(19)).size(label)[0] + Px(22))


def _chip_w(label) -> int:
    return max(Px(46), font(Px(20)).size(label)[0] + Px(26))


def _row(c, parts, cx, mid, lit=True) -> None:
    """Words, keys and buttons in a line, centred on cx: ("t", words, size) / ("cap", key) / ("chip", button)."""
    made = [text(Px(p[2]), p[1], GREY) if p[0] == "t" else None for p in parts]
    wide = [t.get_width() if t is not None else (_cap_w if p[0] == "cap" else _chip_w)(p[1]) for p, t in zip(parts, made)]
    gap = Px(8)
    x = cx - (sum(wide) + gap * (len(parts) - 1)) // 2
    for p, t, w in zip(parts, made, wide):
        if t is not None:
            c.blit(t, (x, mid - t.get_height() // 2))
        elif p[0] == "cap":
            _cap(c, p[1], x, mid, lit)
        else:
            _chip(c, p[1], x + w // 2, mid, lit)
        x += w + gap


def _joined(kind, labels) -> list:
    out = []
    for i, label in enumerate(labels):
        out += ([("t", "+", 19)] if i else []) + [(kind, label)]
    return out


def _ways(c, combo, cx, mid) -> None:
    """Both ways to unlock, the keyboard's first."""
    _row(c, [("t", "Keyboard: hold", 15), *_joined("cap", [K.key_name(b) for b in combo]), ("t", "then", 15), ("cap", K.key_name("start"))], cx, mid)
    _row(c, [("t", "Controller: hold", 15), *_joined("chip", [K.BUTTON_NAMES[b] for b in combo]), ("t", "then", 15), ("chip", "START")], cx, mid + Px(52))


def _hints(c, pairs, r) -> None:
    """The card's own hints, centred on its last line: what was used last, a keyboard or a controller (hint_keys.py)."""
    from . import hint_keys, pointer
    f = font(Px(15))
    from .art import TEXT_SCALE
    k = TEXT_SCALE[0]                                     # (hint_keys.key grows the key with its letters)
    size = lambda key: max(round(Px(20) * k), text(round(Px(13) * k), hint_keys.name(key), INK, True).get_width() + round(Px(12) * k))   # noqa: E731
    x = r.centerx - (sum(size(k) + Px(6) + f.size(w)[0] for k, w in pairs) + Px(22) * (len(pairs) - 1)) // 2
    mid = r.bottom - Px(24)
    for k, words in pairs:
        w = hint_keys.key(c, x, mid, k, Px(13), INK, CREAM, Px(20), Px(12), Px(20))
        t = text(Px(15), words, CREAM)
        c.blit(t, (x + w + Px(6), mid - t.get_height() // 2))
        pointer.hit((x, mid - Px(12), w + Px(6) + t.get_width(), Px(24)), "hint", k)
        x += w + Px(6) + t.get_width() + Px(22)


def _key_card(canvas, title, h=KEY_H):
    from . import pointer
    _veil(canvas)
    r = _card(canvas, title, w=KEY_W, h=h)
    if pointer.ACTIVE[0]:
        pointer._hits.clear()                                # nothing of the menu under it is pressed
    pointer.hit(canvas.get_rect(), "panel")
    return r


def draw_try(canvas, kiosk) -> None:
    """PC: kiosk mode is turned on once this has worked, so nobody is locked out by a keyboard that can't hold these together."""
    r = _key_card(canvas, "Try it once")
    _lines(canvas, r, [(17, "Kiosk mode turns on when this has worked:", GREY)], r.y + Px(74))
    _ways(canvas, kiosk.combo, r.centerx, r.y + Px(128))
    _lines(canvas, r, [(14, "Doesn't work on your keyboard? Cancel and choose other buttons first.", DIM)], r.bottom - Px(88))
    _hints(canvas, [("B", "Leave it off")], r)


def _notice_keys(canvas, kiosk) -> None:
    r = _key_card(canvas, "Kiosk mode is on", h=270)
    _lines(canvas, r, [(17, "Settings and editing are now hidden. To unlock:", GREY)], r.y + Px(74))
    _ways(canvas, kiosk.combo, r.centerx, r.y + Px(126))
    _lines(canvas, r, [(14, "Press the last one shortly. Other buttons: System > Advanced > Kiosk mode.", DIM)], r.bottom - Px(62))
    _hints(canvas, [("A", "Got it")], r)


def _entry_keys(canvas, entry) -> None:
    r = _key_card(canvas, "Choose your unlock buttons")
    _lines(canvas, r, [(16, f"Hold {K.MIN_BUTTONS} to {K.MAX_BUTTONS} of them, then press {K.key_name('start')} (a controller: START).", GREY)], r.y + Px(74))
    held, shown = entry.held, entry.held or entry.kiosk.combo
    mid = r.y + Px(124)
    _row(canvas, _joined("cap", [K.key_name(b) for b in shown]), r.centerx, mid, bool(held))
    _row(canvas, _joined("chip", [K.BUTTON_NAMES[b] for b in shown]), r.centerx, mid + Px(46), bool(held))
    if not held:
        _lines(canvas, r, [(13, "(your buttons now)", DIM)], mid + Px(68))
    if entry.message:
        _lines(canvas, r, [(16, entry.message, PAL[0])], r.y + Px(214))
    else:
        _lines(canvas, r, [(13, "Keys:  " + "    ".join(f"{K.key_name(b)} {K.BUTTON_NAMES[b]}" for b in K.COMBO_BUTTONS), DIM)], r.y + Px(216))
    _lines(canvas, r, [(13, "It works with the keyboard and with a controller.", DIM)], r.y + Px(238))
    _hints(canvas, [("START", "Save"), ("B", "Cancel")], r)


def draw_notice(canvas, kiosk, keys: bool = False) -> None:
    """Shown right after kiosk is turned on, so nobody gets locked out."""
    if keys:
        _notice_keys(canvas, kiosk)
        return
    _veil(canvas)
    r = _card(canvas, "Kiosk mode is on")
    y = _lines(canvas, r, [(17, "Settings and editing are now hidden.", GREY),
                            (17, "To unlock, hold these buttons:", GREY)], r.y + Px(78))
    _chips(canvas, kiosk.combo, r.centerx, y + Px(32))
    _lines(canvas, r, [(17, "then press START.", GREY)], y + Px(66))
    _lines(canvas, r, [(15, "Other buttons: Kiosk mode > Unlock buttons.", DIM),
                       (16, "A  Got it", CREAM)], r.bottom - Px(72))


def draw_combo_entry(canvas, entry, keys: bool = False) -> None:
    """Hold the buttons you want, then press START."""
    if keys:
        _entry_keys(canvas, entry)
        return
    _veil(canvas)
    r = _card(canvas, "Choose your unlock buttons")
    y = _lines(canvas, r, [(17, f"Hold {K.MIN_BUTTONS} to {K.MAX_BUTTONS} buttons, then press START.", GREY)],
               r.y + Px(78))
    held = entry.held
    if held:
        _chips(canvas, held, r.centerx, y + Px(34))
    else:
        _chips(canvas, entry.kiosk.combo, r.centerx, y + Px(34), lit=False)
        _lines(canvas, r, [(15, "(your buttons now)", DIM)], y + Px(62))
    if entry.message:
        _lines(canvas, r, [(17, entry.message, PAL[0])], y + Px(88))
    _lines(canvas, r, [(15, "A, B, X, Y, L1, R1, L2, R2 and SELECT can be used.", DIM),
                       (16, "B  Cancel", CREAM)], r.bottom - Px(72))


def draw_lock_icon(canvas, x, y, size=18, colour=GREY) -> None:
    """A small padlock whose top-left is (x, y)."""
    s, k = Px(size), Px(size) / 18
    body = pygame.Rect(x, y + int(8 * k), s, int(11 * k))
    pygame.draw.rect(canvas, colour, body, border_radius=max(1, int(2 * k)))
    pygame.draw.arc(canvas, colour, (x + int(3 * k), y, s - int(6 * k), int(16 * k)), 0, 3.1416, max(1, int(2.5 * k)))
    pygame.draw.circle(canvas, INK, (body.centerx, body.centery), max(1, int(2 * k)))
