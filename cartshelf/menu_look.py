"""The START menu's look (owner's choice 2026-11-21, option C "Tiles + shelf lines", replacing
slot's spaced-capitals style). Colours come from the start-up logo (logo.py).

- The main menu (Menu.tiles) is a 4-column grid of tiles, each with a small icon drawn in
  code; the chosen tile is cream. Left / right move one tile, up / down one row.
- Every other START-menu page is a list: each row sits on a thin line like a shelf, the
  chosen row gets a coloured bar on the left, a thicker cream line, and its value in a
  coloured pill.
Both share a header (small logo + page title), a help line and key hints bottom left.
Tiles and rows are cached as finished pictures, so a frame only blits them.
Project B (scale.py): the numbers are the handheld's units, drawn through Px() at the canvas scale.
"""
from __future__ import annotations

import math
import time

import pygame

from . import logo, motion, pointer, scale
from .anim import ease_out_cubic
from .art import ellipsize, fast, font, text
from .scale import px as Px

CREAM = logo.CREAM
INK = (24, 24, 30)                      # dark text on cream
GREY = (150, 152, 160)
DIM = (110, 112, 120)
LINE = (60, 62, 72)
TILE = (30, 32, 42)
PAL = [c for c, _ in logo.TALL]         # red, yellow, green, blue

COLS, TILE_W, TILE_H, GAP_X, GAP_Y = 4, 152, 96, 14, 12
TILE_ROWS = 3                           # rows shown at once
TILE_TOP = 84
ROW_TOP, ROW_PITCH, ROWS = 96, 38, 8
HELP_Y, HINT_Y = 418, 452
HINT_RESERVE = [0]                      # px at the hint row's right end that something else uses (ui: the bottom-right status)
HELP_SIZE = 16                          # the help line's letters (15 until 2026-12-18: owner, "a tiny bit bigger")
STEP_FROM = 44                          # how far a page's rows step in from
PARA, PARA_PITCH, PARA_AIR = 18, 25, 10    # a page's sentences: their letters, lines, and the air under them
WORDS = (206, 206, 200)
VALUED = ("choice", "toggle", "slider", "text", "info")

TITLES = {"Main Menu": "Menu"}

_cache: dict = {}


def _keep(key, make):
    img = _cache.get(key)
    if img is None:
        if len(_cache) > 300:
            _cache.clear()
        img = _cache[key] = make()
    return img


def kept(key) -> bool:
    return key in _cache


def colour(i: int):
    return PAL[i % len(PAL)]


# -- icons (drawn 2x, then smoothed) -------------------------------------------------------

def _icon_draw(name, s, col, k):
    """One icon on surface s (centre = middle of s), k = scale."""
    cx, cy = s.get_width() // 2, s.get_height() // 2
    P = lambda x, y: (cx + x * k, cy + y * k)    # noqa: E731
    R = lambda x, y, w, h: pygame.Rect(cx + x * k, cy + y * k, w * k, h * k)    # noqa: E731
    hole = (0, 0, 0, 0)
    if name == "favorite":
        pts = []
        for j in range(10):
            r = 17 if j % 2 == 0 else 7
            a = -math.pi / 2 + j * math.pi / 5
            pts.append(P(r * math.cos(a), r * math.sin(a) + 1))
        pygame.draw.polygon(s, col, pts)
    elif name == "colour":
        pygame.draw.circle(s, col, P(0, 5), 11 * k)
        pygame.draw.polygon(s, col, [P(0, -17), P(-10, 1), P(10, 1)])
    elif name == "game":
        pygame.draw.rect(s, col, R(-19, -13, 38, 26), border_radius=int(6 * k))
        pygame.draw.polygon(s, hole, [P(-5, -7), P(-5, 7), P(7, 0)])
    elif name == "display":
        pygame.draw.rect(s, col, R(-19, -15, 38, 25), int(4 * k), border_radius=int(4 * k))
        pygame.draw.rect(s, col, R(-6, 12, 12, 4))
    elif name == "network":
        for r in (8, 15, 22):
            pygame.draw.arc(s, col, R(-r, -r + 9, 2 * r, 2 * r), 0.85, 2.29, int(4 * k))
        pygame.draw.circle(s, col, P(0, 9), 4 * k)
    elif name == "controllers":
        pygame.draw.rect(s, col, R(-21, -10, 42, 20), border_radius=int(10 * k))
        pygame.draw.rect(s, hole, R(-13, -2, 9, 3))
        pygame.draw.rect(s, hole, R(-10, -5, 3, 9))
        pygame.draw.circle(s, hole, P(10, 0), 3 * k)
    elif name == "achievements":
        pygame.draw.polygon(s, col, [P(-14, -15), P(14, -15), P(9, 2), P(-9, 2)])
        pygame.draw.rect(s, col, R(-3, 2, 6, 8))
        pygame.draw.rect(s, col, R(-11, 10, 22, 5), border_radius=int(2 * k))
    elif name == "art":
        pygame.draw.rect(s, col, R(-15, -16, 30, 32), border_radius=int(4 * k))
        pygame.draw.rect(s, hole, R(-9, -9, 18, 14), border_radius=int(2 * k))
    elif name == "interface":
        for j in range(3):
            pygame.draw.rect(s, col, R(-18, -13 + j * 11, 36, 4), border_radius=int(2 * k))
            pygame.draw.circle(s, col, P(-8 + j * 9, -11 + j * 11), 5 * k)
    elif name == "info":
        pygame.draw.circle(s, col, P(0, 0), 17 * k, int(4 * k))
        pygame.draw.rect(s, col, R(-2, -3, 5, 12))
        pygame.draw.circle(s, col, P(0.5, -9), 3 * k)
    elif name == "rescan":
        pygame.draw.arc(s, col, R(-15, -15, 30, 30), 0.4, 5.3, int(4 * k))
        pygame.draw.polygon(s, col, [P(15, -12), P(15, 1), P(4, -4)])
    elif name == "quit":
        pygame.draw.arc(s, col, R(-15, -13, 30, 30), -0.95, 4.1, int(4 * k))
        pygame.draw.rect(s, col, R(-2, -18, 5, 16), border_radius=int(2 * k))
    elif name == "play":
        pygame.draw.polygon(s, col, [P(-11, -16), P(-11, 16), P(16, 0)])
    elif name == "sort":                                    # bars, longest first, and an arrow down
        for j, w in enumerate((20, 14, 8)):
            pygame.draw.rect(s, col, R(-18, -14 + j * 11, w, 5), border_radius=int(2 * k))
        pygame.draw.rect(s, col, R(9, -15, 5, 22))
        pygame.draw.polygon(s, col, [P(3, 5), P(20, 5), P(11.5, 16)])
    elif name == "edit":                                    # a pencil
        pygame.draw.polygon(s, col, [P(-16, 16), P(-13, 5), P(-5, 13)])
        pygame.draw.polygon(s, col, [P(-11, 3), P(5, -13), P(13, -5), P(-3, 11)])
        pygame.draw.polygon(s, col, [P(7, -15), P(10, -18), P(18, -10), P(15, -7)])
    elif name == "folder":                                  # a folder with a plus
        pygame.draw.rect(s, col, R(-19, -14, 17, 10), border_radius=int(3 * k))
        pygame.draw.rect(s, col, R(-19, -9, 38, 24), border_radius=int(4 * k))
        pygame.draw.rect(s, hole, R(-8, 1, 16, 4))
        pygame.draw.rect(s, hole, R(-2, -5, 4, 16))
    elif name == "hide":                                    # an eye, struck out
        pygame.draw.polygon(s, col, [P(-20, 0)] + [P(x, -12 * math.cos(x / 20 * math.pi / 2)) for x in range(-16, 17, 4)]
                            + [P(20, 0)] + [P(x, 12 * math.cos(x / 20 * math.pi / 2)) for x in range(16, -17, -4)])
        pygame.draw.circle(s, hole, P(0, 0), 8 * k)
        pygame.draw.circle(s, col, P(0, 0), 4 * k)
        pygame.draw.polygon(s, hole, [P(-17, 13), P(13, -17), P(19, -11), P(-11, 19)])
        pygame.draw.polygon(s, col, [P(-16, 16), P(14, -14), P(17, -11), P(-13, 19)])
    elif name == "trash":
        pygame.draw.rect(s, col, R(-5, -18, 10, 5), border_radius=int(2 * k))
        pygame.draw.rect(s, col, R(-15, -15, 30, 5), border_radius=int(2 * k))
        pygame.draw.polygon(s, col, [P(-12, -7), P(12, -7), P(10, 18), P(-10, 18)])
        for x in (-5, 2):
            pygame.draw.rect(s, hole, R(x, -3, 3, 16))
    elif name == "uninstall":                               # a box, crossed
        pygame.draw.rect(s, col, R(-17, -15, 34, 8), border_radius=int(2 * k))
        pygame.draw.rect(s, col, R(-15, -5, 30, 22), border_radius=int(3 * k))
        for a, b in ((-1, 1), (1, -1)):
            pygame.draw.polygon(s, hole, [P(a * 8 + 2 * b, -2), P(a * 8 - 2 * b, 1), P(-a * 8 - 2 * b, 14), P(-a * 8 + 2 * b, 11)])
    elif name == "remove":
        pygame.draw.circle(s, col, P(0, 0), 17 * k)
        pygame.draw.rect(s, hole, R(-9, -2, 18, 5))
    elif name == "storage":                                 # an SD card
        pygame.draw.polygon(s, col, [P(-13, -18), P(7, -18), P(14, -11), P(14, 18), P(-13, 18)])
        for j in range(4):
            pygame.draw.rect(s, hole, R(-9 + j * 5, -14, 3, 8))
    elif name == "update":                                  # an arrow down into a tray
        pygame.draw.rect(s, col, R(-3, -18, 6, 18))
        pygame.draw.polygon(s, col, [P(-11, -2), P(11, -2), P(0, 10)])
        pygame.draw.rect(s, col, R(-17, 12, 34, 5), border_radius=int(2 * k))
    elif name == "gear":
        pygame.draw.circle(s, col, P(0, 0), 13 * k)
        for j in range(8):
            a = j * math.pi / 4
            pygame.draw.polygon(s, col, [P(17 * math.cos(a + d), 17 * math.sin(a + d)) for d in (-0.22, 0.22)]
                                + [P(10 * math.cos(a + d), 10 * math.sin(a + d)) for d in (0.35, -0.35)])
        pygame.draw.circle(s, hole, P(0, 0), 6 * k)
    else:   # anything new: a plain dot
        pygame.draw.circle(s, col, P(0, 0), 9 * k)


ICONS = {"Favorite": "favorite", "Cart colour": "colour", "Game Settings": "game",
         "Display & Sound": "display", "Network": "network", "Controllers": "controllers",
         "RetroAchievements": "achievements", "Cart Art & Scraping": "art", "Interface": "interface",
         "System Information": "info", "Rescan games": "rescan", "Quit": "quit",
         # layout "A" (owner, 2026-11-21): the 8 START tiles
         "This game": "favorite", "This program": "favorite", "Look": "interface", "Games & Library": "rescan",
         "Controls & Wi-Fi": "controllers", "Controls": "controllers", "Accounts": "achievements",
         "System": "gear", "This shelf": "colour", "This system": "game",
         # the handheld's 12 (owner, 2026-12-18)
         "Wi-Fi": "network", "Storage": "storage", "Updates": "update", "Power": "quit",
         # a game's own menu (hold_menu.py; the PC's card)
         "Play": "play", "Open": "play", "Sort": "sort", "Sort systems": "sort", "About this game": "info", "Info": "info", "Cart Editor": "edit",
         "Add to folder": "folder", "Folder": "folder", "New folder...": "folder", "Hide": "hide",
         # the desk's card (game_card.open_desk)
         "Desk Editor": "edit", "Background": "interface"}
STARTS = (("Move to ", "trash"), ("Uninstall", "uninstall"), ("Remove", "remove"))     # "Move to trash...", "Remove from Puzzles" ...


def icon_name(label: str) -> str:
    """The icon of a row with these words, "" (a dot) when it has none."""
    return ICONS.get(label) or next((name for start, name in STARTS if label.startswith(start)), "")


def icon(name: str, col) -> pygame.Surface:
    def make():
        k = 2 if scale.S == 1 else 2 * scale.S
        big = pygame.Surface((int(48 * k), int(44 * k)), pygame.SRCALPHA)
        _icon_draw(name, big, col, k)
        return pygame.transform.smoothscale(big, (Px(48), Px(44)))
    return _keep(("icon", name, col, scale.S), make)


# -- shared pieces -------------------------------------------------------------------------

def header(c, title: str, about=None) -> None:
    """The logo and the page's name. `about` (a page about one game: This game, its Settings / Controls / Shortcuts, owner 2026-12-19
    "so you know what game you're modifying"): () -> (its cart or disc picture, its name), shown in a small window in the top-left
    corner in place of the logo, or the top-right one (ABOUT_CORNER)."""
    t = text(Px(26), TITLES.get(title, title), CREAM)
    if about is not None and ABOUT_CORNER[0] == "left":
        win = about_window(c, about)
        c.blit(win, (Px(16), Px(10)))
        c.blit(t, (Px(16) + win.get_width() + Px(18), Px(44) - t.get_height() // 2))
        return
    mark = _keep(("logo", scale.S), lambda: logo.draw(0.32))
    c.blit(mark, (Px(22), Px(16)))
    c.blit(t, (Px(136), Px(44) - t.get_height() // 2))
    if about is not None:
        win = about_window(c, about)
        c.blit(win, (c.get_width() - Px(16) - win.get_width(), Px(10)))


ABOUT_CORNER = ["right"]         # "right" (beside the logo, as This system's console picture) | "left" (in place of the logo); owner's pick 2026-12-19
ABOUT_H, ABOUT_W = 68, 230       # the window's height and its widest (handheld units)


def about_window(c, about) -> pygame.Surface:
    """A small outlined box: the game's cart / disc (or the system's console) as on the shelf, and its name (two lines at most)."""
    pic, name, *_ = about()
    h = Px(ABOUT_H)
    key = ("about", id(pic), name, scale.S)

    def make():
        ph = h - Px(12)
        img = pic
        if img is not None and img.get_height() > 0:
            w = max(1, round(img.get_width() * ph / img.get_height()))
            if w > Px(92):                           # a wide one (a GBA cart): by its width
                w, ph2 = Px(92), max(1, round(img.get_height() * Px(92) / img.get_width()))
            else:
                ph2 = ph
            img = pygame.transform.smoothscale(img, (w, ph2))
        f = font(Px(16))
        room = Px(ABOUT_W) - Px(24) - (img.get_width() + Px(10) if img is not None else 0)
        lines = wrap(name, f, room, 2)
        tw = max(f.size(ln)[0] for ln in lines) if lines else 0
        width = Px(12) + (img.get_width() + Px(10) if img is not None else 0) + tw + Px(12)
        s = pygame.Surface((width, h), pygame.SRCALPHA)
        pygame.draw.rect(s, TILE, s.get_rect(), border_radius=Px(10))      # the outlined box stays; no white card behind the
        pygame.draw.rect(s, LINE, s.get_rect(), Px(2), border_radius=Px(10))   # picture (owner 2026-12-19)
        x = Px(12)
        if img is not None:
            s.blit(img, (x, (h - img.get_height()) // 2))
            x += img.get_width() + Px(10)
        lh = f.get_linesize()
        y = (h - lh * len(lines)) // 2
        for k, ln in enumerate(lines):
            s.blit(text(Px(16), ln, CREAM), (x, y + k * lh))
        return s
    return _keep(key, make)


def wrap(words: str, f, max_w: int, lines: int = 2) -> list:
    out, line = [], ""
    for w in words.split():
        if line and f.size(line + " " + w)[0] > max_w:
            out.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    out.append(line)
    if len(out) > lines:
        out = out[:lines - 1] + [ellipsize(" ".join(out[lines - 1:]), f, max_w)]
    return out


def _help_lines(c, words: str) -> tuple:
    """(lines, pitch) of a help line: up to two lines; at Large / Largest up to three, further apart (owner 2026-12-18: the
    bigger letters must not cut a help short, SP 4 "Hide this system")."""
    from .art import TEXT_SCALE
    k = TEXT_SCALE[0]
    lines = wrap(words, font(Px(HELP_SIZE)), c.get_width() - Px(100), 3 if k > 1.0 else 2)
    return lines, (Px(18) if k <= 1.0 else round(Px(18) * k))


def help_line(c, words: str, y: int | None = None) -> None:
    """The chosen item's help, centred, up to two lines (the second one under y; real pixels, None = HELP_Y). A third line
    (Large / Largest) moves the block up a line, so it never reaches the B / A hints."""
    if y is None:
        y = Px(HELP_Y)
    if words:
        lines, pitch = _help_lines(c, words)
        y -= max(0, len(lines) - 2) * pitch
        for j, ln in enumerate(lines):
            t = text(Px(HELP_SIZE), ln, GREY)
            c.blit(t, ((c.get_width() - t.get_width()) // 2, y + j * pitch - Px(4) - t.get_height() // 2))


def hints(c, pairs, y: int | None = None) -> None:
    """Cream keycaps with dark letters, each followed by its word, from the left. Round badges
    for a controller, square keycaps with the real key names for a keyboard (hint_keys.py).
    `y` in real pixels (None = HINT_Y)."""
    from . import hint_keys
    if y is None:
        y = Px(HINT_Y)
    x = Px(24)

    def wide(k):
        return sum(max(round(Px(20) * k), text(round(Px(13) * k), hint_keys.name(key), INK, True).get_width() + round(Px(12) * k))
                   + Px(6) + text(round(Px(15) * k), word, CREAM, True).get_width() + Px(18) for key, word in pairs) - Px(18)
    k = hint_keys.fit_k(wide, c.get_width() - 2 * Px(24) - HINT_RESERVE[0])   # (Large / Largest: as big as the row holds)
    for key, word in pairs:
        w = hint_keys.key(c, x, y, key, Px(13), INK, CREAM, Px(20), Px(12), Px(20), k=k)
        label = text(round(Px(15) * k), word, CREAM, True)
        c.blit(label, (x + w + Px(6), y - label.get_height() // 2))
        pointer.hit((x, y - Px(12), w + Px(6) + label.get_width(), Px(24)), "hint", key)   # mouse / touch
        x += w + Px(6) + label.get_width() + Px(18)


def hint_for(item):
    return {"submenu": ("A", "Open"), "choice": ("< >", "Change"), "toggle": ("< >", "Change"),
            "slider": ("< >", "Change"), "action": ("A", "Select"), "text": ("A", "Type")}.get(
        item.kind if item else "")


def _chevron(c, x, y, col, size=None, d=1):
    size = Px(6) if size is None else size
    pygame.draw.polygon(c, col, [(x - size * d, y - size), (x, y), (x - size * d, y + size)])


# -- the main menu: tiles ------------------------------------------------------------------

TILE_EDGE, NARROW_GAP_X = 16, 10   # a canvas too narrow for the grid (640 wide, RG35XX SP): this much room at each side
_TILE_FIT = [TILE_W, GAP_X]       # the tile width and gap in use (units): narrower on a narrow canvas (tile_rect sets it)


def _fit(width: int) -> tuple:
    """(tile width, gap) in units for a canvas `width` pixels wide: the usual 152 / 14 when they fit (the SP's 720, the PC),
    else tiles shrunk so the four columns keep TILE_EDGE at each side (640 -> 144 / 10)."""
    units = width / scale.S
    if COLS * TILE_W + (COLS - 1) * GAP_X <= units - 2 * TILE_EDGE:
        return TILE_W, GAP_X
    return int((units - 2 * TILE_EDGE - (COLS - 1) * NARROW_GAP_X) // COLS), NARROW_GAP_X


def tile_rect(i: int, top_row: int, width: int = 720) -> pygame.Rect:
    """`width`: the canvas width; the grid is centred (852 on the PC build, 2026-11-22), narrower tiles below 720 (_fit)."""
    _TILE_FIT[:] = _fit(width)
    tw, th, gx, gy = Px(_TILE_FIT[0]), Px(TILE_H), Px(_TILE_FIT[1]), Px(GAP_Y)
    x0 = (width - (COLS * tw + (COLS - 1) * gx)) // 2
    row, col = divmod(i, COLS)
    return pygame.Rect(x0 + col * (tw + gx), Px(TILE_TOP) + (row - top_row) * (th + gy), tw, th)


def _tile(item, i: int, chosen: bool, plate: bool = True) -> pygame.Surface:
    """`plate` False = only what is printed on it (the gliding highlight is its plate)."""
    on = item.value if item.kind == "toggle" else None

    def make():
        tw, th = Px(_TILE_FIT[0]), Px(TILE_H)
        s = pygame.Surface((tw, th), pygame.SRCALPHA)
        if plate:
            pygame.draw.rect(s, CREAM if chosen else TILE, s.get_rect(), border_radius=Px(14))
        ic = icon(ICONS.get(item.label, ""), colour(i))
        s.blit(ic, ((tw - ic.get_width()) // 2, Px(14)))
        ink = INK if chosen else CREAM
        label = item.label
        f16 = font(Px(16))
        lines = [label] if f16.size(label)[0] <= tw - Px(16) else label.replace(" & ", " &\n").split("\n")
        for j, ln in enumerate(lines[:2]):
            t = f16.render(ellipsize(ln, f16, tw - Px(12)), True, ink)
            s.blit(t, ((tw - t.get_width()) // 2, Px(70) - (len(lines) - 1) * Px(9) + j * Px(18) - t.get_height() // 2))
        if on is not None:   # a toggle tile (Favorite): a small ON / OFF pill in the corner
            words = "ON" if on else "OFF"
            t = font(Px(12)).render(words, True, INK if on else CREAM)
            r = pygame.Rect(tw - t.get_width() - Px(22), Px(8), t.get_width() + Px(14), Px(18))
            pygame.draw.rect(s, colour(i) if on else (70, 72, 84), r, border_radius=Px(9))
            s.blit(t, (r.x + Px(7), r.centery - t.get_height() // 2))
        return fast(s)
    return _keep(("tile", item.label, i, chosen, on, scale.S, plate) + ((_TILE_FIT[0],) if _TILE_FIT[0] != TILE_W else ()), make)


def warm_glide(menu) -> None:
    """The gliding highlight's pictures, made before the first press (ui.warm_menu)."""
    for i, item in enumerate(menu.items):
        _tile(item, i, True, plate=False)


def _stepped(c, m, s: pygame.Surface, at, k: int, n: int) -> None:
    """Tile or row k of the page's `n`, where it belongs or (motion.Step) still on its way there."""
    if m is None:
        c.blit(s, at)
        return
    to_go, part = motion.step_at(m, k, n, motion.now())
    c.blit(s if part >= 1 else _faded(s, part), (at[0] + round(Px(STEP_FROM) * to_go * m.way), at[1]))


def _faded(s: pygame.Surface, part: float) -> pygame.Surface:
    s = s.copy()
    s.set_alpha(int(255 * part))
    return s


def _tile_glide(c, menu, m) -> None:
    """The cream square on its way over the tiles (all drawn unchosen); Calm: it fades from one to the other."""
    w, t = c.get_width(), motion.now()
    if m.level == "calm":
        q = m.part(t)
        for i, part in ((m.old, 1 - q), (m.new, q)):
            if 0 <= i // COLS - menu.top < TILE_ROWS:
                c.blit(_faded(_tile(menu.items[i], i, True), part), tile_rect(i, menu.top, w))
        return
    (col, row), _ = motion.glide_to(m, COLS, CREAM, CREAM, t)
    r = tile_rect(menu.top * COLS, menu.top, w)
    r.x += round(col * (r.w + Px(_TILE_FIT[1])))
    r.y += round((row - menu.top) * (r.h + Px(GAP_Y)))
    pygame.draw.rect(c, CREAM, r, border_radius=Px(14))
    clip = c.get_clip()
    for i, item in enumerate(menu.items):
        at = tile_rect(i, menu.top, w)
        if 0 <= i // COLS - menu.top < TILE_ROWS and at.colliderect(r):
            c.set_clip(clip.clip(at.clip(r)))
            c.blit(_tile(item, i, True, plate=False), at)
    c.set_clip(clip)


def draw_tiles(c, menu) -> None:
    n = len(menu.items)
    rows = (n + COLS - 1) // COLS
    row = menu.sel // COLS
    if row < menu.top:
        menu.top = row
    elif row >= menu.top + TILE_ROWS:
        menu.top = row - TILE_ROWS + 1
    menu.top = max(0, min(menu.top, max(0, rows - TILE_ROWS)))
    header(c, menu.title)
    shown = []
    menu.lit = tile_rect(menu.sel, menu.top, c.get_width()) if menu.items else None   # the idle spotlight's pool (lamp.py)
    m = motion.gliding(menu, motion.now())
    step = motion.stepping(menu, motion.now())
    for i, item in enumerate(menu.items):
        r = tile_rect(i, menu.top, c.get_width())
        if 0 <= i // COLS - menu.top < TILE_ROWS:
            _stepped(c, step, _tile(item, i, i == menu.sel and m is None), r, i - menu.top * COLS,
                     min(n - menu.top * COLS, TILE_ROWS * COLS))
            shown.append(r)
    if m is not None:
        _tile_glide(c, menu, m)
    if shown:                                  # mouse / touch (pointer.py): the grid, then each tile
        pointer.hit(shown[0].unionall(shown[1:]), "panel")
        for i, r in enumerate(shown):
            pointer.hit(r, "tile", menu.top * COLS + i)
    mid = c.get_width() // 2
    if menu.top > 0:
        pygame.draw.polygon(c, GREY, [(mid - Px(7), Px(76)), (mid + Px(7), Px(76)), (mid, Px(69))])
    if menu.top + TILE_ROWS < rows:
        y = tile_rect((menu.top + TILE_ROWS) * COLS, menu.top, c.get_width()).y - Px(GAP_Y) + Px(4)
        pygame.draw.polygon(c, GREY, [(mid - Px(7), y), (mid + Px(7), y), (mid, y + Px(7))])
    item = menu.items[menu.sel] if menu.items else None
    words = item.help if item else ""
    help_line(c, words, _help_middle(c, words, max((r.bottom for r in shown), default=0)))
    second = hint_for(item)
    hints(c, [("B", "Back")] + ([second] if second else []))


def _help_middle(c, words: str, grid_bottom: int):
    """The help line centred between the grid's bottom and the hint keycaps' top (owner, 2026-12-18: with 12 tiles it sat close
    under the last row). Never higher than HELP_Y (a short grid keeps it where it was)."""
    if not words or not grid_bottom:
        return None
    lines, pitch = _help_lines(c, words)
    n = len(lines)
    keys_top = Px(HINT_Y) - Px(10)
    first = (grid_bottom + keys_top) // 2 - (n - 1) * pitch // 2 + Px(4)      # (help_line draws each line Px(4) above its y)
    return max(Px(HELP_Y), first + max(0, n - 2) * pitch)     # (help_line moves a third line's block up again)


def tile_move(menu, a: str) -> bool:
    """left / right = one tile (wrapping), up / down = one row (staying in the column if it
    can). Returns True if the selection moved."""
    n = len(menu.items)
    cols = getattr(menu, "cols", 0) or COLS            # game_card.py: 2
    before = menu.sel
    if a in ("left", "right"):
        menu.sel = (menu.sel + (1 if a == "right" else -1)) % n
    elif a in ("up", "down"):
        step = cols if a == "down" else -cols
        target = menu.sel + step
        if 0 <= target < n:
            menu.sel = target
        elif a == "down" and menu.sel // cols < (n - 1) // cols:
            menu.sel = n - 1          # a short last row: go to its last tile
    return menu.sel != before


# -- every other page: rows on shelf lines -------------------------------------------------

def _value_words(item) -> str:
    if getattr(item, "right", ""):
        return item.right
    if item.kind == "toggle":
        return "On" if item.value else "Off"
    if item.kind == "slider":
        return f"{int(item.value or 0)}{getattr(item, 'unit', '%')}"
    if item.kind in VALUED:
        return ellipsize(item.shown(), font(Px(18)), Px(260))
    return ""


def _row(item, i: int, chosen: bool, width: int, words=None, mark: bool = True, h: int | None = None) -> pygame.Surface:
    """`mark` False = chosen, but its bar and line are elsewhere (gliding). `h`: the row's height in px (default the menus' pitch;
    the in-game menu's rows are closer, ingame/kit.ROW_PITCH)."""
    words = _value_words(item) if words is None else words
    sw = item.swatch() if item.kind == "slider" and getattr(item, "swatch", None) else None
    from .menus import choosable
    line = not choosable(item)                     # it only says something: no row's line, quieter words, its value easy to read
    key = ("row", item.label, item.kind, line, i, chosen, words, width, tuple(sw) if sw else None,
           item.lo, item.hi, scale.S, mark, h)

    def make():
        nonlocal h
        h = h or Px(ROW_PITCH)
        s = pygame.Surface((width, h), pygame.SRCALPHA)
        cy = h // 2 - Px(2)
        base = h // 2 + Px(15) - Px(2)
        if chosen and mark:
            _mark(s, 0, 0, width, colour(i))
        elif not line:
            pygame.draw.rect(s, LINE, (0, base + Px(1), width, Px(1)))
        f20 = font(Px(18 if line else 20))
        label = f20.render(ellipsize(item.label, f20, Px(360)), True, CREAM if chosen else GREY)
        s.blit(label, (Px(20), cy - label.get_height() // 2))
        right = width
        if item.kind == "submenu":
            _chevron(s, right, cy, CREAM if chosen else DIM)
        elif item.kind == "slider":
            t = font(Px(18)).render(words, True, CREAM if chosen else DIM)
            s.blit(t, (right - t.get_width(), cy - t.get_height() // 2))
            bar = pygame.Rect(right - Px(64) - Px(140), cy - Px(2), Px(140), Px(4))   # same place on every row
            pygame.draw.rect(s, LINE, bar, border_radius=Px(2))
            span = max(1, item.hi - item.lo)
            fill = int(bar.w * (int(item.value or 0) - item.lo) / span)
            pygame.draw.rect(s, colour(i) if chosen else DIM, (bar.x, bar.y, fill, bar.h), border_radius=Px(2))
            if sw:
                pygame.draw.rect(s, sw, (bar.x - Px(26), cy - Px(8), Px(16), Px(16)), border_radius=Px(3))
        elif words:
            if chosen and item.kind in ("choice", "toggle", "text"):
                t = font(Px(18)).render(words, True, INK)
                w = t.get_width() + Px(28)
                pill = pygame.Rect(right - w, cy - Px(14), w, Px(28))
                pygame.draw.rect(s, colour(i), pill, border_radius=Px(14))
                s.blit(t, (pill.x + Px(14), cy - t.get_height() // 2))
            else:
                t = font(Px(18)).render(words, True, CREAM if chosen else WORDS if line else DIM)
                s.blit(t, (right - t.get_width(), cy - t.get_height() // 2))
        return fast(s)
    return _keep(key, make)


def _mark(c, x: int, y: int, width: int, col) -> None:
    """The chosen row's bar and cream line, on a row whose top left is (x, y)."""
    h = Px(ROW_PITCH)
    cy, base = h // 2 - Px(2), h // 2 + Px(15) - Px(2)
    pygame.draw.rect(c, CREAM, (x, y + base, width, Px(3)), border_radius=Px(2))
    pygame.draw.rect(c, col, (x, y + cy - Px(13), Px(8), Px(26)), border_radius=Px(3))


def _roll(c, m, i: int, right: int, cy: int) -> None:
    """A value on its way from its old word to the new one (motion.py): in its pill, up or down; Calm: one pill fades
    into the other. `cy` = the row's middle, as in _row."""
    if m.drawn is None:
        f = font(Px(18))
        m.drawn = f.render(m.old, True, INK), f.render(m.new, True, INK)
    old, new = m.drawn
    q = ease_out_cubic(m.part(motion.now()))
    h, pad = Px(28), Px(14)

    def pill(w, parts) -> pygame.Surface:
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(s, colour(i), s.get_rect(), border_radius=pad)
        for t, dy in parts:
            s.blit(t, ((w - t.get_width()) // 2, h // 2 - t.get_height() // 2 + dy))
        return s

    if m.level == "calm":
        for t, alpha in ((old, 1 - q), (new, q)):
            s = pill(t.get_width() + 2 * pad, [(t, 0)])
            s.set_alpha(int(255 * alpha))
            c.blit(s, (right - s.get_width(), cy - pad))
        return
    w = int(round(old.get_width() + (new.get_width() - old.get_width()) * q)) + 2 * pad
    off = int(round(h * q))
    c.blit(pill(w, [(old, -off * m.way), (new, (h - off) * m.way)]), (right - w, cy - pad))


def paragraph(menu, width: int) -> list:
    """The lines of the page's sentences on a canvas `width` wide (menus.Menu.paragraph)."""
    f, wide, out = font(Px(PARA)), width - Px(120), []
    for words in getattr(menu, "paragraph", ()):
        for ln in wrap(words, f, wide, 4):
            while f.size(ln)[0] > wide:                # a path without a space: parted after one of its folders
                n = next(k for k in range(len(ln) - 1, 0, -1) if f.size(ln[:k])[0] <= wide or k == 1)
                n = max(ln.rfind(chr(92), 1, n), ln.rfind("/", 1, n)) + 1 or n
                out.append(ln[:n])
                ln = ln[n:]
            out.append(ln)
    return out


def draw_rows(c, menu) -> None:
    from .menus import choosable
    n = len(menu.items)
    lines = paragraph(menu, c.get_width())
    down = len(lines) * PARA_PITCH + PARA_AIR if lines else 0          # handheld units
    fit = max(1, ROWS - -(-down // ROW_PITCH))
    can = [i for i, it in enumerate(menu.items) if choosable(it)]
    if menu.sel < menu.top:
        menu.top = menu.sel
    elif menu.sel >= menu.top + fit:
        menu.top = menu.sel - fit + 1
    if can and menu.sel == can[0] and menu.sel < fit:          # the lines above the first choice, below the last: nothing else brings them back
        menu.top = 0
    elif can and menu.sel == can[-1] and n - fit <= menu.sel:
        menu.top = n - fit
    menu.top = max(0, min(menu.top, n - fit))                  # (rows went: the page is full from its end)
    header(c, menu.title, getattr(menu, "about", None))
    row_top = Px(ROW_TOP) + Px(getattr(menu, "low", 0)) + Px(down)     # `low`: the rows begin that much lower (pc/background_look.py)
    for k, ln in enumerate(lines):
        c.blit(text(Px(PARA), ln, WORDS), (Px(60), Px(ROW_TOP - 14) + k * Px(PARA_PITCH)))
    if getattr(menu, "extra", None) is not None:
        menu.extra(c, menu)
    x, width = Px(40), c.get_width() - Px(80)
    shown = min(n, fit)
    pitch = Px(ROW_PITCH)
    if shown:
        pointer.hit((x, row_top - pitch // 2 + Px(2), width, shown * pitch), "panel")
    g = motion.gliding(menu, motion.now()) if menu.sel in can else None
    step = motion.stepping(menu, motion.now())
    menu.lit = pygame.Rect(x, row_top + (menu.sel - menu.top) * pitch - pitch // 2 + Px(2), width, pitch) \
        if menu.sel in can and menu.top <= menu.sel < menu.top + shown else None
    for k in range(shown):
        i = menu.top + k
        y = row_top + k * pitch
        m = motion.rolling(menu, menu.items[i], motion.now()) if i == menu.sel else None
        words, at = None if m is None else "", (x, y - pitch // 2 + Px(2))
        _stepped(c, step, _row(menu.items[i], i, i == menu.sel and i in can, width, words, mark=g is None), at, k, shown)
        if m is not None:
            _roll(c, m, i, x + width, y - pitch // 2 + Px(2) + pitch // 2 - Px(2))
        if i in can:
            _row_hits(menu.items[i], i, x, y - pitch // 2 + Px(2), width, pitch)
    if g is not None and g.level == "calm":             # its bar and line fade out, the new row's in
        q = g.part(motion.now())
        for i, part in ((g.old, 1 - q), (g.new, q)):
            if menu.top <= i < menu.top + shown:
                s = pygame.Surface((width, pitch), pygame.SRCALPHA)
                _mark(s, 0, 0, width, colour(i))
                s.set_alpha(int(255 * part))
                c.blit(s, (x, row_top + (i - menu.top) * pitch - pitch // 2 + Px(2)))
    elif g is not None:
        (_, row), col = motion.glide_to(g, 1, colour(g.old), colour(g.new), motion.now())
        _mark(c, x, row_top + round((row - menu.top) * pitch) - pitch // 2 + Px(2), width, col)
    mid = c.get_width() // 2
    if menu.top > 0:
        pygame.draw.polygon(c, GREY, [(mid - Px(7), Px(76)), (mid + Px(7), Px(76)), (mid, Px(69))])
    if menu.top + shown < n:
        y = row_top + shown * pitch - Px(8)
        pygame.draw.polygon(c, GREY, [(mid - Px(7), y), (mid + Px(7), y), (mid, y + Px(7))])
    if n == 0 and not lines:
        t = text(Px(18), "Nothing here", GREY)
        c.blit(t, ((c.get_width() - t.get_width()) // 2, Px(200)))
    item = menu.items[menu.sel] if menu.items else None
    help_line(c, item.help if item else "")
    second = hint_for(item)
    hints(c, [("B", "Back")] + ([second] if second else []) + ([("Y", item.alt_words)] if item is not None and getattr(item, "alt", None) is not None else []))


RED = PAL[0]
ASK_TOP, ASK_W, ASK_H, ASK_PITCH = 118, 380, 46, 60       # a question: its sentences, its two buttons


def ask_button(c, r, words: str, chosen: bool, danger: bool) -> None:
    """A question's button: Cancel cream, the doing one red; filled when it is the chosen one."""
    col = RED if danger else CREAM
    pygame.draw.rect(c, col if chosen else TILE, r, border_radius=Px(12))
    pygame.draw.rect(c, CREAM if chosen else col if danger else LINE, r, Px(3 if chosen else 2), border_radius=Px(12))
    f = font(Px(20))
    t = text(Px(20), ellipsize(words, f, r.w - Px(24)), INK if chosen else col if danger else GREY)
    c.blit(t, t.get_rect(center=r.center))


def _middle(words: str, f, wide: int) -> str:
    """A path too long for its place loses its middle: where it is and the file's name stay."""
    if f.size(words)[0] <= wide:
        return words
    for n in range(len(words) - 1, 8, -1):
        got = words[:n // 3] + "..." + words[-(n - n // 3):]
        if f.size(got)[0] <= wide:
            return got
    return ellipsize(words, f, wide)


CARD_H = 76               # a form's card: two rows


def _card(c, item, i: int, chosen: bool, x: int, cy: int, width: int) -> None:
    """Its picture (a ? without one), its name, a line under it, and what A does at the right."""
    pic, name, line = item.card()
    right, col = x + width, colour(i)
    if chosen:
        pygame.draw.rect(c, CREAM, (x, cy + Px(34), width, Px(3)), border_radius=Px(2))
        pygame.draw.rect(c, col, (x, cy - Px(28), Px(8), Px(56)), border_radius=Px(3))
    else:
        pygame.draw.rect(c, LINE, (x, cy + Px(35), width, Px(1)))
    t = font(Px(18)).render(item.label, True, INK if chosen else GREY)
    w = t.get_width() + Px(28)
    pygame.draw.rect(c, col if chosen else LINE, (right - w, cy - Px(14), w, Px(28)), 0 if chosen else Px(2), border_radius=Px(14))
    c.blit(t, (right - w + Px(14), cy - t.get_height() // 2))
    box = pygame.Rect(x + Px(20), cy - Px(25), Px(50), Px(50))
    if pic is not None:
        pw, ph = pic.get_size()
        k = min(box.w / max(1, pw), box.h / max(1, ph))
        got = pygame.transform.smoothscale(pic, (max(1, round(pw * k)), max(1, round(ph * k))))
        c.blit(got, got.get_rect(center=box.center))
    else:
        pygame.draw.rect(c, LINE, box, Px(2), border_radius=Px(10))
        q = text(Px(26), "?", DIM)
        c.blit(q, q.get_rect(center=box.center))
    tx, room = x + Px(84), right - w - Px(16) - (x + Px(84))
    c.blit(text(Px(20), ellipsize(name, font(Px(20)), room), CREAM if chosen or pic is not None else GREY), (tx, cy - Px(24)))
    c.blit(text(Px(14), _middle(line, font(Px(14)), room), GREY), (tx, cy + Px(4)))


def draw_form(c, menu) -> None:
    """A page that makes something: the card of what it is about, its rows (dim while they mean nothing yet), then one big button."""
    from .menus import choosable
    header(c, menu.title)
    x, width, y = Px(40), c.get_width() - Px(80), Px(ROW_TOP - 22)
    last = len(menu.items) - 1
    menu.lit = None
    for i, item in enumerate(menu.items):
        on, chosen = choosable(item), i == menu.sel
        chosen = chosen and on
        if item.card is not None:
            cy = y + Px(CARD_H) // 2
            _card(c, item, i, chosen, x, cy, width)
            if chosen:
                menu.lit = pygame.Rect(x, y, width, Px(CARD_H))
            if on:
                pointer.hit((x, y, width, Px(CARD_H)), "row", i)
            y += Px(CARD_H) + Px(8)
        elif i == last:
            pic = getattr(menu, "picture", None)
            if pic is not None:                                # what it will make, before the button
                s = pic(Px(70))
                c.blit(s, s.get_rect(midtop=(c.get_width() // 2, y + Px(12))))
                y += Px(70) + Px(16)
            r = pygame.Rect(0, 0, Px(ASK_W), Px(ASK_H))
            r.center = (c.get_width() // 2, y + Px(38))
            col = colour(3)
            if chosen:
                menu.lit = r.copy()
            pygame.draw.rect(c, col if chosen else TILE if on else (0, 0, 0), r, 0 if on else Px(2), border_radius=Px(12))
            pygame.draw.rect(c, CREAM if chosen else col if on else LINE, r, Px(3 if chosen else 2), border_radius=Px(12))
            t = text(Px(20), ellipsize(item.says() if item.says is not None else item.label, font(Px(20)), r.w - Px(24)), INK if chosen else CREAM if on else DIM)
            c.blit(t, t.get_rect(center=r.center))
            if on:
                pointer.hit(r, "row", i)
        else:
            s = _row(item, i, chosen, width, None if on else "")
            if not on:
                s = s.copy()
                s.set_alpha(95)
            c.blit(s, (x, y))
            if chosen:
                menu.lit = pygame.Rect(x, y, width, Px(ROW_PITCH))
            if on:
                _row_hits(item, i, x, y, width, Px(ROW_PITCH))
            y += Px(ROW_PITCH)
    item = menu.items[menu.sel]
    help_line(c, item.help)
    second = hint_for(item)
    if item.card is not None:
        second = ("A", item.label.rstrip(" ."))
    elif menu.sel == last:
        second = ("A", item.label)
    hints(c, [("B", "Back"), *([second] if second else []), *([("Y", item.alt_words)] if item.alt is not None else [])])


def draw_question(c, menu) -> None:
    """menus.ask_first: the title asks, what goes and what stays, then Cancel and the doing button."""
    header(c, menu.title)
    f, wide, y = font(Px(20)), c.get_width() - Px(180), Px(ASK_TOP)
    said = [ln for words in menu.paragraph for ln in wrap(words, f, wide, 3)][:5]
    for ln in said:
        t = text(Px(20), ln, CREAM)
        c.blit(t, ((c.get_width() - t.get_width()) // 2, y))
        y += Px(28)
    y = max(Px(258), y + Px(44))
    for i, item in enumerate(menu.items):
        r = pygame.Rect(0, 0, Px(ASK_W), Px(ASK_H))
        r.center = (c.get_width() // 2, y + i * Px(ASK_PITCH))
        words = f"{item.label}:  <  {item.shown()}  >" if item.kind == "choice" else item.label   # a choice on the question (File sharing's time)
        ask_button(c, r, words, i == menu.sel, i == len(menu.items) - 1)
        if i == menu.sel:
            menu.lit = r.copy()
        pointer.hit(r, "row", i)
    item = menu.items[menu.sel]
    help_line(c, item.help)
    hints(c, [("B", "Cancel"), ("< >", "Change") if item.kind == "choice" else ("A", "Cancel" if menu.sel == 0 else "Do it")])


def _row_hits(item, i, x, y, width, h) -> None:
    """Mouse / touch (pointer.py): the row, its value's two halves (previous / next), a slider's bar."""
    pointer.hit((x, y, width, h), "row", i)
    if item.kind in ("choice", "toggle"):
        half = Px(150)
        pointer.hit((x + width - 2 * half, y, half, h), "value", (i, -1))
        pointer.hit((x + width - half, y, half, h), "value", (i, 1))
    elif item.kind == "slider":
        pointer.hit((x + width - Px(64) - Px(140), y, Px(140), h), "slider", i)


def draw(c, menu) -> None:
    first = menu.step if getattr(menu, "step", None) is not None and menu.step.start is None else None
    began = time.perf_counter()
    menu.lit = None                     # the chosen tile / row / button, set by the looks below: the idle spotlight's pool (lamp.py)
    if getattr(menu, "tiles", False):
        draw_tiles(c, menu)
    elif getattr(menu, "question", 0.0):
        draw_question(c, menu)
    elif getattr(menu, "form", False):
        draw_form(c, menu)
    elif getattr(menu, "numbered", False):       # a page of numbered steps (share_saves.py)
        from . import share_saves
        share_saves.draw(c, menu)
    elif getattr(menu, "custom_draw", None) is not None:     # a page that draws itself (ra_menus' Achievements list, 2026-11-28)
        menu.custom_draw(c, menu)
    else:
        draw_rows(c, menu)
    if first is not None and time.perf_counter() - began > motion.STEP_SLOW:
        menu.step = None                # too slow here for a page of see-through rows: it just is there


def clear() -> None:
    _cache.clear()
