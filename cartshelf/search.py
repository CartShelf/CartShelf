"""Search every system's games (owner, 2026-11-21: L1 or R1 opens it on the shelf and the
Systems page; matches show live as you type; OK puts them on a "Search" shelf).

`find(games, query)` does the matching; `Search` is the open search screen (query, on-screen
keyboard, live matches); `draw` paints it in the START menu's look (menu_look.py).
"""
from __future__ import annotations

import re
import unicodedata

import pygame

from . import menu_look as ml
from . import pointer
from .art import ellipsize, font, text
from .scale import px as P

ROWS = ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm")
SPECIAL = ("SPACE", "DEL", "OK")
LIVE = 5            # matches listed while typing
KEY_W, KEY_H, KEY_GAP = 52, 34, 6
KB_TOP = 240
WIDE_16_9 = 852      # canvas width (handheld units) of 16:9; only canvases wider than this + 16 centre the box


def fold(s: str) -> str:
    """Lower case, accents and punctuation gone, so "Pokémon" matches "pokemon"."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()
    s = s.replace("'", "")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def find(games, query: str) -> list:
    """Games whose title has every typed word, best first: title starts with the query,
    then a word starts with it, then anywhere; ties by title. Each game once."""
    q = fold(query)
    if not q:
        return []
    words = q.split()
    found, seen = [], set()
    for g in games:
        if g.key in seen:
            continue
        title = fold(g.title)
        if not all(w in title for w in words):
            continue
        seen.add(g.key)
        if title.startswith(q):
            rank = 0
        elif all(re.search(r"\b" + re.escape(w), title) for w in words):
            rank = 1
        else:
            rank = 2
        found.append((rank, g.title.casefold(), g.system.id, g))
    found.sort(key=lambda t: t[:3])
    return [t[3] for t in found]


class Search:
    """The open search screen. `action` returns "done" (show the matches on a shelf),
    "close" or None."""

    def __init__(self, games, query: str = ""):
        self.games = games
        self.query = query
        self.row, self.col = 1, 0
        self.results = find(games, query)

    @property
    def rows(self) -> list:
        return [list(r) for r in ROWS] + [list(SPECIAL)]

    def _set(self, q: str):
        self.query = q[:40]
        self.results = find(self.games, self.query)

    def press_key(self, key: str):
        if key == "SPACE":
            if self.query and not self.query.endswith(" "):
                self._set(self.query + " ")
        elif key == "DEL":
            self._set(self.query[:-1])
        elif key == "OK":
            return "done" if self.results else None
        else:
            self._set(self.query + key)
        return None

    def action(self, a: str):
        rows = self.rows
        if a in ("up", "down"):
            self.row = (self.row + (-1 if a == "up" else 1)) % len(rows)
            self.col = min(self.col, len(rows[self.row]) - 1)
        elif a in ("left", "right"):
            self.col = (self.col + (-1 if a == "left" else 1)) % len(rows[self.row])
        elif a == "a":
            return self.press_key(rows[self.row][self.col])
        elif a == "b":                       # delete; on an empty search, close
            if not self.query:
                return "close"
            self._set(self.query[:-1])
        elif a == "y":
            self.press_key("SPACE")
        elif a == "start":
            return "done" if self.results else None
        elif a in ("select", "l", "r"):
            return "close"
        return None

    def type_text(self, s: str):
        """A real keyboard (PC)."""
        self._set(self.query + s.lower())


# -- drawing ------------------------------------------------------------------------------

def _key_rects(rows, width=720):
    """Real pixels; `width` = the canvas width (sizes in the handheld's units through P, project B)."""
    key_w, key_h, gap = P(KEY_W), P(KEY_H), P(KEY_GAP)
    out = []
    for r, keys in enumerate(rows):
        widths = [key_w * (3 if k == "SPACE" else 2 if len(k) > 1 else 1) + (gap * (2 if k == "SPACE" else 1) if len(k) > 1 else 0)
                  for k in keys]
        total = sum(widths) + gap * (len(keys) - 1)
        x = (width - total) // 2   # centred on the canvas (852 wide on the PC build)
        y = P(KB_TOP) + r * (key_h + gap)
        line = []
        for w in widths:
            line.append(pygame.Rect(x, y, w, key_h))
            x += w + gap
        out.append(line)
    return out


def draw(c, s: Search, backdrop=None) -> None:
    if backdrop is not None:
        c.blit(backdrop, (0, 0))
    else:
        c.fill((18, 18, 24))
    ml.header(c, "Search")
    # the typed words in a cream box (project B: handheld units through P; centred on a wider canvas)
    dx = (c.get_width() - P(720)) // 2
    box = pygame.Rect(dx + P(250), P(26), P(430), P(38))
    if box.right > c.get_width() - P(16):   # a canvas narrower than 720 (640, RG35XX SP): the box ends short of the edge
        box.width = c.get_width() - P(16) - box.x
    if c.get_width() > P(WIDE_16_9 + 16):
        # wider than 16:9 (Android phones, flexible width 2026-11-22): the box is centred like the keyboard;
        # the SP (720) and the PC (1280) keep it beside the title exactly as before
        box.centerx = c.get_width() // 2
    clear = P(136) + text(P(26), "Search", ml.CREAM).get_width() + P(14)     # Text size Large / Largest (2026-12-18), 640:
    if box.x < clear:                                                       # never over the title (the box starts later)
        box.width, box.x = box.right - clear, clear
    pygame.draw.rect(c, ml.CREAM, box, border_radius=P(10))
    shown = ellipsize(s.query, font(P(24)), box.w - P(40)) if s.query else ""
    words = text(P(24), shown + "_", ml.INK)
    c.blit(words, (box.x + P(16), box.centery - words.get_height() // 2))
    # how many match, at the right end of the box; live matches under it
    n = len(s.results)
    count = ("" if not s.query else
             f"{n} game{'s' if n != 1 else ''}" if n else "No games match")
    if count:
        t = text(P(16), count, ml.DIM)
        c.blit(t, (box.right - P(14) - t.get_width(), box.centery - t.get_height() // 2))
    y = P(84)
    for i, g in enumerate(s.results[:LIVE]):
        col = ml.colour(i)
        pygame.draw.rect(c, col, (dx + P(60), y + P(4), P(4), P(18)), border_radius=P(2))
        more = n - LIVE if i == LIVE - 1 and n > LIVE else 0
        title = ellipsize(g.title, font(P(20)), P(420) if more else P(470))
        c.blit(text(P(20), title, ml.CREAM), (dx + P(74), y))
        tag = text(P(16), (g.system.name if g.system else "") if not more else f"+ {more} more", ml.GREY)
        c.blit(tag, (dx + P(660) - tag.get_width(), y + P(3)))
        pygame.draw.line(c, ml.LINE, (dx + P(60), y + P(26)), (dx + P(660), y + P(26)), P(1))
        y += P(29)
    # keyboard
    rows = s.rows
    boxes = _key_rects(rows, c.get_width())
    pointer.keys(boxes, "key")                         # mouse / touch (pointer.py)
    for r, line in enumerate(boxes):
        for k, rect in enumerate(line):
            key = rows[r][k]
            chosen = (r, k) == (s.row, s.col)
            fill = ml.CREAM if chosen else ml.TILE
            if key == "OK" and not chosen and s.results:
                fill = ml.colour(2)
            pygame.draw.rect(c, fill, rect, border_radius=P(8))
            label = text(P(18) if len(key) > 1 else P(22), key.upper() if len(key) == 1 else key,
                         ml.INK if chosen or (key == "OK" and s.results) else ml.CREAM)
            c.blit(label, (rect.centerx - label.get_width() // 2, rect.centery - label.get_height() // 2))
    ml.hints(c, (("A", "Type"), ("B", "Delete"), ("Y", "Space"), ("START", "Show"), ("SELECT", "Close")))
