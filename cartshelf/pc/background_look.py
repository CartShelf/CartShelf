"""PC: what background.py draws over the picture: the bar at the top edge, the right click's small panel, the line about open windows, and its two
pages' words and map (owner's OK on the mock-ups, 2026-11-23). draw() returns what a click can hit: [(rect, name)], later ones on top.
All buttons are alike; the one under the mouse is lit (background.py says how far), a pressed one is smaller and darker, the one a pad or keys are on
has a cream edge. Words here are drawn FOUR times as big and made smaller: small sizes of the font put letters on whole pixels ("w indows")."""
from __future__ import annotations

from collections import OrderedDict

import pygame

from ..art import ellipsize, font, mix, text
from ..scale import px as P

CREAM, DARK, LINE, TILE, LIT, LOW, GREY = (240, 234, 222), (18, 19, 26), (70, 72, 88), (46, 48, 60), (92, 98, 124), (30, 32, 42), (150, 152, 160)
REST, WHITE, WORDS = (214, 209, 200), (255, 255, 255), (205, 200, 190)
FOUR = 4
BAR, WORD, TITLE, ROW, GAP = 35, 12, 13, 27, 7         # handheld units: the bar's height, its words, the panel's rows (smaller: owner, 2026-11-23)
LINES_LOW, LINES_TOP, LINE_PITCH = 165, 92, 27          # handheld units
_even: OrderedDict = OrderedDict()


def even(size: int, words: str, colour) -> pygame.Surface:
    key = (size, words, tuple(colour))
    s = _even.get(key)
    if s is None:
        big = font(size * FOUR).render(words, True, colour)
        s = _even[key] = pygame.transform.smoothscale(big.convert_alpha() if pygame.display.get_surface() else big,
                                                      (max(1, round(big.get_width() / FOUR)), max(1, round(big.get_height() / FOUR))))
        while len(_even) > 80:
            _even.popitem(last=False)
    else:
        _even.move_to_end(key)
    return s


def _wide(size: int, words: str) -> int:
    return round(font(size * FOUR).size(words)[0] / FOUR)


def _button(c, r, words, back, focus) -> None:
    lit, down = round(back.lit.get(words, 0.0) * 8) / 8, back.pressed == words and back.mouse == words       # in steps: the words are kept
    if down:
        r = r.inflate(-P(4), -P(2))
    pygame.draw.rect(c, mix(mix(TILE, LIT, lit), LOW, .6 if down else 0), r, border_radius=P(7))
    if focus or lit:
        pygame.draw.rect(c, CREAM if focus else mix(TILE, CREAM, lit * .75), r, max(1, P(2 if focus else 1)), border_radius=P(7))
    s = even(P(WORD), words, mix(REST, WHITE, lit))
    if s.get_width() <= r.w:
        c.blit(s, s.get_rect(center=r.center))
    else:
        c.blit(s, (r.x, r.centery - s.get_height() // 2), (0, 0, r.w, s.get_height()))


def draw(c, back, now: float) -> list:
    hits = []
    if now < back.bar_until:
        hits += _bar(c, back, now)
    if now < back.line_until:
        s = text(P(14), back.line, CREAM)
        r = pygame.Rect(P(14), P(BAR + 8), s.get_width() + P(28), P(34))
        pygame.draw.rect(c, DARK, r, border_radius=P(9))
        c.blit(s, s.get_rect(midleft=(r.x + P(14), r.centery)))
    if back.panel is not None:
        hits += _panel(c, back)
    return hits


def _bar(c, back, now) -> list:
    from .background import SLIDE_S
    h = P(BAR)
    top = -round(h * max(0.0, 1 - (now - back.bar_from) / SLIDE_S))
    r = pygame.Rect(0, top, c.get_width(), h)
    pygame.draw.rect(c, DARK, r)
    pygame.draw.line(c, (90, 92, 108), r.bottomleft, r.bottomright, max(1, P(1)))
    hits, x, rows = [(r, "bar")], c.get_width() - P(12), back.rows()
    for i, words in reversed(list(enumerate(rows))):
        w = _wide(P(WORD), words) + P(22)
        b = pygame.Rect(x - w, top + P(4), w, h - P(8))
        _button(c, b, words, back, back.focus == i and back.panel is None)
        hits.append((b, words))
        x = b.x - P(6)
    title = "CartShelf is your background"
    if _wide(P(TITLE), title) < x - P(28):
        s = even(P(TITLE), title, CREAM)
        c.blit(s, s.get_rect(midleft=(P(16), r.centery)))
    return hits


def _panel(c, back) -> list:
    rows = back.rows(panel=True)
    w = max(_wide(P(WORD), x) for x in rows) + P(38)
    r = pygame.Rect(0, 0, w, P(GAP) + len(rows) * P(ROW + GAP))
    r.topleft = back.panel
    r.clamp_ip(c.get_rect().inflate(-P(16), -P(16)))
    pygame.draw.rect(c, DARK, r, border_radius=P(10))
    pygame.draw.rect(c, LINE, r, max(1, P(1)), border_radius=P(10))
    hits = [(r, "panel")]
    for i, words in enumerate(rows):
        b = pygame.Rect(r.x + P(GAP), r.y + P(GAP) + i * P(ROW + GAP), r.w - 2 * P(GAP), P(ROW))
        _button(c, b, words, back, back.focus == i)
        hits.append((b, words))
    return hits


def lines(c, pairs) -> None:
    """The how-to page's words, above its rows."""
    w = c.get_width()
    for i, (a, b) in enumerate(pairs):
        y = P(LINES_TOP) + i * P(LINE_PITCH)
        for x, words, col in ((P(60), a, WORDS), (P(60) + w // 5, b, GREY)):
            s = text(P(16), ellipsize(words, font(P(16)), w - x - P(40)), col)
            c.blit(s, (x, y))


def display_map(c, mons, sel: int) -> None:
    """Which display is which: as they stand in Windows, the chosen row's one lit."""
    if len(mons) > 3:
        return                                              # the rows need the room
    area = pygame.Rect(0, 0, round(c.get_width() * .34), P(110))
    area.bottomright = (c.get_width() - P(48), c.get_height() - P(84))
    l, t = min(m.rect[0] for m in mons), min(m.rect[1] for m in mons)
    r, b = max(m.rect[2] for m in mons), max(m.rect[3] for m in mons)
    k = min(area.w / max(1, r - l), area.h / max(1, b - t))
    x0, y0 = area.right - round((r - l) * k), area.bottom - round((b - t) * k)
    for i, m in enumerate(mons):
        box = pygame.Rect(x0 + round((m.rect[0] - l) * k), y0 + round((m.rect[1] - t) * k), round((m.rect[2] - m.rect[0]) * k), round((m.rect[3] - m.rect[1]) * k))
        box = box.inflate(-P(4), -P(4))
        pygame.draw.rect(c, (64, 92, 84) if i == sel else TILE, box, border_radius=P(8))
        pygame.draw.rect(c, CREAM if i == sel else LINE, box, max(1, P(2 if i == sel else 1)), border_radius=P(8))
        s = text(max(P(14), min(P(36), box.h // 2)), str(m.number), CREAM if i == sel else GREY)
        c.blit(s, s.get_rect(center=box.center))
