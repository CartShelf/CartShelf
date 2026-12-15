"""RetroAchievements visuals, drawn in code (2026-11-22; owner GO via the manager; no logos, no RA branding,
no AI art). Data comes from ra_progress.progress_for(key) -> (earned, total, award) | None.

Pieces (each returns a cached picture, or draws onto a canvas; the app / ui decide where):
  progress_line(earned, total, award)   THE SHELF LINE (owner 2026-11-22): its own small line under the system
                                        name: bar + "23/40" while in progress, mini seal + "Mastered" /
                                        "Completed" / "Beaten" (+ "12/18" for a beaten game not finished)
  progress_chip(earned, total, award)   a short bar + "23/40" for an info area
  progress_bar(earned, total, award, w) just the bar (any width), e.g. under a title in a "This game" page
  award_mark(award, size)               the cart's corner seal: mastered / completed / beaten; None for "none"
  mark_pos(cart_rect, mark)             where the mark sits: over the cart's top-right corner
  account_panel(c, rect, info)          the status card under the RetroAchievements rows (test result, matches)
  key_value(key)                        what the key row shows: "saved" / "not set" (never any of the key)

Colours are the start-up logo's (logo.TALL): gold = mastered / completed, green = beaten, blue = in progress.
Corner mark = the round scalloped seal (owner's pick 2026-11-22, option A of seal / folded corner / ribbon):
mastered = a filled gold seal with a cream star; completed (all, softcore) = the same seal as a gold ring;
beaten = a green seal with a cream tick. Every size is in the handheld's units through scale.px() (Px), so the
PC's 1280x720 canvas gets the same look 1.5x bigger; caches are keyed by scale.S.
"""
from __future__ import annotations

import math

import pygame

from . import logo, scale
from .art import font, text
from .scale import px as Px

CREAM = logo.CREAM
RED, GOLD, GREEN, BLUE = (c for c, _ in logo.TALL)
INK = (24, 24, 30)
GREY = (150, 152, 160)
DIM = (110, 112, 120)
TRACK = (60, 62, 72)
PANEL = (30, 32, 42)

AWARD_COLOUR = {"mastered": GOLD, "completed": GOLD, "beaten": GREEN, "none": BLUE}
AWARD_WORD = {"mastered": "Mastered", "completed": "Completed", "beaten": "Beaten", "none": ""}

_cache: dict = {}


def _keep(key, make):
    img = _cache.get(key)
    if img is None:
        if len(_cache) > 200:
            _cache.clear()
        img = _cache[key] = make()
    return img


def clear() -> None:
    _cache.clear()


def fraction(earned: int, total: int) -> float:
    if not total or total <= 0:
        return 0.0
    return max(0.0, min(1.0, earned / total))


# -- progress ---------------------------------------------------------------------------------

def progress_bar(earned: int, total: int, award: str = "none", width: int | None = None,
                 height: int | None = None) -> pygame.Surface:
    """A rounded track with the earned part filled (award colour). Sizes in real pixels (None = defaults)."""
    width = Px(90) if width is None else int(width)
    height = Px(6) if height is None else int(height)
    key = ("bar", earned, total, award, width, height, scale.S)

    def make():
        s = pygame.Surface((max(1, width), max(1, height)), pygame.SRCALPHA)
        r = height // 2
        pygame.draw.rect(s, TRACK, (0, 0, width, height), border_radius=r)
        f = fraction(earned, total)
        if f > 0:
            fill = max(height, int(round(width * f)))       # a sliver still shows as a dot
            pygame.draw.rect(s, AWARD_COLOUR.get(award, BLUE), (0, 0, fill, height), border_radius=r)
        return s
    return _keep(key, make)


def progress_chip(earned: int, total: int, award: str = "none", size: int | None = None,
                  colour=CREAM) -> pygame.Surface | None:
    """Bar + "earned/total" (+ the award word when there is one), to sit on a text line of `size` px.
    None when the game has no achievements (total 0): show nothing."""
    if not total:
        return None
    size = Px(15) if size is None else int(size)
    key = ("chip", earned, total, award, size, tuple(colour), scale.S)

    def make():
        bar = progress_bar(earned, total, award, Px(64), max(2, size * 2 // 5))
        words = f"{earned}/{total}"
        t = text(size, words, colour)
        word = AWARD_WORD.get(award, "")
        tw = text(size, word, AWARD_COLOUR.get(award, BLUE)) if word else None
        gap = Px(7)
        w = bar.get_width() + gap + t.get_width() + ((gap + tw.get_width()) if tw else 0)
        h = max(bar.get_height(), t.get_height())
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        s.blit(bar, (0, (h - bar.get_height()) // 2))
        x = bar.get_width() + gap
        s.blit(t, (x, (h - t.get_height()) // 2))
        if tw:
            s.blit(tw, (x + t.get_width() + gap, (h - tw.get_height()) // 2))
        return s
    return _keep(key, make)


LINE_SIZE = 13           # handheld px: the shelf line's text size
LINE_LIFT = 16           # handheld px: how far the title + subtitle move up while the line shows
LINE_Y = 420             # handheld px: the line's centre before any bar lift (subtitle 404-16, shelf name 436)


def progress_line(earned: int, total: int, award: str = "none", size: int | None = None) -> pygame.Surface | None:
    """The shelf's achievements line under the system name. None when the game has no achievements."""
    if not total:
        return None
    size = Px(LINE_SIZE) if size is None else int(size)
    key = ("line", earned, total, award, size, scale.S)

    def make():
        parts = []                                  # (surface, gap before)
        if award in ("mastered", "completed", "beaten"):
            parts.append((award_mark(award, size + Px(4)), 0))
            parts.append((text(size, AWARD_WORD[award], AWARD_COLOUR[award]), Px(6)))
            if award == "beaten" and earned < total:
                parts.append((text(size, f"{earned}/{total}", GREY), Px(8)))
        else:
            parts.append((progress_bar(earned, total, award, Px(70), max(2, size * 5 // 14)), 0))
            parts.append((text(size, f"{earned}/{total}", (200, 198, 190)), Px(7)))
        w = sum(p.get_width() + g for p, g in parts)
        h = max(p.get_height() for p, _ in parts)
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        x = 0
        for p, g in parts:
            x += g
            s.blit(p, (x, (h - p.get_height()) // 2))
            x += p.get_width()
        return s
    return _keep(key, make)


# -- award marks --------------------------------------------------------------------------------

def _star(surf, colour, cx, cy, r_out, r_in, points=5, rot=-math.pi / 2):
    pts = []
    for i in range(points * 2):
        r = r_out if i % 2 == 0 else r_in
        a = rot + i * math.pi / points
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pygame.draw.polygon(surf, colour, pts)


def _tick(surf, colour, cx, cy, r, width):
    pts = [(cx - r * 0.55, cy + r * 0.02), (cx - r * 0.12, cy + r * 0.45), (cx + r * 0.6, cy - r * 0.42)]
    pygame.draw.lines(surf, colour, False, pts, width)
    for p in pts:                                   # round joints / ends
        pygame.draw.circle(surf, colour, (int(p[0]), int(p[1])), max(1, width // 2))


def _symbol(surf, award, cx, cy, r, colour):
    if award == "beaten":
        _tick(surf, colour, cx, cy, r, max(2, int(r * 0.32)))
    else:
        _star(surf, colour, cx, cy, r, r * 0.45)


def _seal(award: str, d: int) -> pygame.Surface:
    """A round seal with a scalloped edge (12 bumps), drawn 3x then smoothed."""
    k = 3
    D = d * k
    s = pygame.Surface((D, D), pygame.SRCALPHA)
    c = D / 2
    col = AWARD_COLOUR[award]
    shadow = (0, 0, 0, 90)
    bumps, R = 12, D * 0.44
    for layer, (colr, off) in enumerate(((shadow, k * 1.5), (col, 0))):
        for i in range(bumps):
            a = i * 2 * math.pi / bumps
            pygame.draw.circle(s, colr, (int(c + R * math.cos(a)), int(c + off + R * math.sin(a))), int(D * 0.1))
        pygame.draw.circle(s, colr, (int(c), int(c + off)), int(R))
    if award == "completed":                         # hollow: the same seal as a ring
        pygame.draw.circle(s, INK, (int(c), int(c)), int(R * 0.72))
        pygame.draw.circle(s, col, (int(c), int(c)), int(R * 0.72), max(1, int(k * 1.2)))
    else:
        pygame.draw.circle(s, CREAM, (int(c), int(c)), int(R * 0.78), max(1, int(k * 1.3)))
    _symbol(s, award, c, c, R * 0.5, CREAM if award != "completed" else col)
    return pygame.transform.smoothscale(s, (d, d))


def award_mark(award: str, size: int | None = None) -> pygame.Surface | None:
    """The cart's corner seal for an award, `size` real px (None = 30 handheld px). None for "none"."""
    if award not in ("mastered", "completed", "beaten"):
        return None
    size = Px(30) if size is None else int(size)
    return _keep(("mark", award, size, scale.S), lambda: _seal(award, max(8, size)))


def mark_pos(cart: pygame.Rect, mark: pygame.Surface) -> tuple:
    """Top-left blit position for the seal on a cart drawn at `cart` (real px): over the top-right corner,
    a sticker on the shell, never over the middle of the label."""
    w, h = mark.get_size()
    return cart.right - w * 2 // 3, cart.top - h // 3


# -- the Accounts > RetroAchievements page ------------------------------------------------------

def key_value(key: str) -> str:
    """The Web API key row's value: never any character of the key itself."""
    return "saved" if (key or "").strip() else "not set"


def _dot(c, colour, x, y, r):
    pygame.draw.circle(c, colour, (x, y), r)


def account_panel(c, rect: pygame.Rect, info: dict) -> None:
    """The status card under the page's rows. `info` (all optional):
       state: "ok" | "error" | "untested" | "checking"; message: test_profile's text;
       matched / games / unsupported: counts (RAProgress.summary over the library); updated: "5 min ago"."""
    state = info.get("state", "untested")
    dot = {"ok": GREEN, "error": RED, "checking": GOLD}.get(state, DIM)
    pygame.draw.rect(c, PANEL, rect, border_radius=Px(10))
    x, y = rect.x + Px(16), rect.y + Px(14)
    first = info.get("message") or {"untested": f"Not tested yet: choose {info.get('test') or 'Test sign-in'}",
                                    "checking": "Checking..."}.get(state, "")
    f = font(Px(16))
    from .art import ellipsize
    t = text(Px(16), ellipsize(first, f, rect.w - Px(48)), CREAM if state == "ok" else GREY)
    _dot(c, dot, x + Px(5), y + t.get_height() // 2, Px(5))
    c.blit(t, (x + Px(18), y))
    games = int(info.get("games") or 0)
    if games:
        y2 = y + t.get_height() + Px(10)
        matched, unsupported = int(info.get("matched") or 0), int(info.get("unsupported") or 0)
        words = f"{matched} of {games} games matched"
        if unsupported:
            words += f" ({unsupported} can't be checked)"
        t2 = text(Px(14), ellipsize(words, font(Px(14)), rect.w - Px(150)), GREY)
        c.blit(t2, (x + Px(18), y2))
        bar = progress_bar(matched, games, "none", Px(90), Px(5))
        c.blit(bar, (rect.right - Px(16) - bar.get_width(), y2 + (t2.get_height() - bar.get_height()) // 2))
    if info.get("updated"):
        t3 = text(Px(13), f"Updated {info['updated']}", DIM)
        c.blit(t3, (rect.right - Px(16) - t3.get_width(), rect.y + Px(14) + (t.get_height() - t3.get_height()) // 2))


# -- the per-game Achievements page (owner's pick A, 2026-11-28: a list; 2026-12-01: bigger text, X grid, Y sort,
#    the real badges, locked ones ringed in their points' colour) ----------------------------------------------------

PAGE_ROWS = 5            # list rows on screen (6 at the old, smaller text)
PAGE_TOP = 116           # handheld px: the first row's top
PAGE_PITCH = 62
SUMMARY_Y = 92
GRID_COLS, GRID_ROWS = 9, 3          # the grid (X): 27 badges on screen
GRID_CELL, GRID_BADGE, GRID_TOP = 70, 58, 110

# Y's orders (owner 2026-12-01): RA's own, locked first (RA's order inside each), most points first (RA's order among equals)
SORTS = (("ra", "RA order"), ("locked", "Locked first"), ("points", "Most points"))
SORT_WORDS = dict(SORTS)

# A locked achievement's colour by its points (owner 2026-12-01: ranges, "just show they are higher up"), tuned to the
# values RA allows (0-5, 10, 15, 20, 25, 50, 100). Blue to magenta, no green beside red; the number always shows beside
# it. Each is at least 3.7:1 against the dark plate it sits on (WCAG's 3:1 for graphics).
BANDS = ((0, (78, 150, 245)),       # 0-4    blue    #4E96F5
         (5, (64, 200, 236)),       # 5-9    cyan    #40C8EC
         (10, (232, 222, 72)),      # 10-14  yellow  #E8DE48
         (15, (246, 178, 40)),      # 15-24  amber   #F6B228
         (25, (247, 128, 44)),      # 25-49  orange  #F7802C
         (50, (240, 72, 64)),       # 50-99  red     #F04840
         (100, (232, 74, 178)))     # 100+   magenta #E84AB2
PLATE = (26, 26, 32)                # under a ringed badge: its ring reads on the cream chosen row too
# The glow (owner 2026-12-01, pick C of A / B / C): LOCKED = the soft glow ("Softer as shown"), EARNED = about half of
# it; both in the badge's band colour. (halo alpha of its 3 steps, ring alpha); the port page uses the same two.
GLOW_LOCKED = ((18, 34, 50), 230)
GLOW_EARNED = ((9, 17, 25), 150)


def band_colour(points) -> tuple:
    try:
        p = int(points or 0)
    except (TypeError, ValueError):
        p = 0
    out = BANDS[0][1]
    for start, col in BANDS:
        if p >= start:
            out = col
    return out


# Ports (port_menus, 2026-12-01): Steam gives no points, so the third order is the rarest first (Steam's global %).
PORT_SORTS = (("game", "Game's order"), ("locked", "Locked first"), ("rare", "Rarest first"))
PORT_SORT_WORDS = dict(PORT_SORTS)


def sorted_rows(rows: list, sort: str) -> list:
    """`rows` (RA's / the game's order) in Y's order `sort` (SORTS, PORT_SORTS)."""
    rows = list(rows)
    if sort == "locked":
        rows.sort(key=lambda a: bool(a.get("earned")))                  # stable: RA's order inside each group
    elif sort == "points":
        rows.sort(key=lambda a: -int(a.get("points") or 0))            # stable: RA's order among equal points
    elif sort == "rare":
        rows.sort(key=lambda a: (a.get("pct") is None, a.get("pct") or 0.0))     # no % known: last
    return rows


def _value(a: dict) -> str:
    """What stands where the points go: a port row's own "value" ("1.2%" / ""), else its points."""
    return str(a["value"]) if "value" in a else str(int(a.get("points") or 0))


def _colour(a: dict) -> tuple:
    """The ring's colour: a port row's own "colour" (its rarity band / silver), else its points' band."""
    return a.get("colour") or band_colour(a.get("points"))


def grid_move(n: int, sel: int, way: str) -> int:
    """The chosen badge after a press in the grid (GRID_COLS across); the same one when it can't move."""
    if way == "left":
        return sel - 1 if sel % GRID_COLS else sel
    if way == "right":
        return sel + 1 if sel % GRID_COLS < GRID_COLS - 1 and sel + 1 < n else sel
    if way == "up":
        return sel - GRID_COLS if sel >= GRID_COLS else sel
    if way == "down":
        if sel + GRID_COLS < n:
            return sel + GRID_COLS
        return n - 1 if sel // GRID_COLS < (n - 1) // GRID_COLS else sel      # the last row is short: its last badge
    if way in ("l", "r"):                                                     # a screenful
        step = GRID_COLS * GRID_ROWS
        return max(0, sel - step) if way == "l" else min(n - 1, sel + step)
    return sel


def _ring(out, col, glow=GLOW_LOCKED) -> None:
    """A badge's ring in `col`: a thin ring and a faint halo, at `glow`'s strength (GLOW_LOCKED / GLOW_EARNED)."""
    d = out.get_width()
    w = max(1, Px(2))
    halo = pygame.Surface((d, d), pygame.SRCALPHA)
    for k, alpha in enumerate(glow[0]):
        pygame.draw.rect(halo, (*col, alpha), out.get_rect().inflate(-2 - k * 2, -2 - k * 2), w,
                         border_radius=max(2, d // 6 - k))
    out.blit(halo, (0, 0))
    pygame.draw.rect(out, (*col, glow[1]), out.get_rect().inflate(-Px(8), -Px(8)), w, border_radius=max(2, d // 10))


def _framed(d: int, points, earned: bool, colour=None) -> pygame.Surface:
    """A d x d plate with a ring in `colour` (default: `points`' band): earned fainter, locked the soft glow (pick C).
    The port page passes its rarity band's colour (silver when unknown): ports have no points."""
    out = pygame.Surface((d, d), pygame.SRCALPHA)
    pygame.draw.rect(out, PLATE, out.get_rect(), border_radius=max(2, d // 6))
    _ring(out, colour or band_colour(points), GLOW_EARNED if earned else GLOW_LOCKED)
    return out


def _glow_lock(s, cx: int, cy: int, d: int, col) -> None:
    """A padlock in `col` with a faint glow of it (the drawn stand-in's locked mark; as soft as the ring)."""
    g = pygame.Surface((d * 2, d * 2), pygame.SRCALPHA)
    for k in range(10, 0, -1):
        pygame.draw.circle(g, (*col, 10 + (10 - k) * 5), (d, d), int(d * 0.25 + d * 0.075 * k))
    small = pygame.transform.smoothscale(g, (max(1, d // 3), max(1, d // 3)))
    s.blit(pygame.transform.smoothscale(small, (d * 2, d * 2)), (cx - d, cy - d))
    bw, bh = int(d * 0.62), int(d * 0.46)
    body = pygame.Rect(cx - bw // 2, cy - bh // 2 + int(d * 0.12), bw, bh)
    pygame.draw.circle(s, col, (cx, body.top), int(bw * 0.36), max(2, d // 9))
    pygame.draw.rect(s, col, body, border_radius=max(1, d // 12))
    pygame.draw.circle(s, (30, 30, 38), (cx, body.centery), max(1, d // 14))


def _locked_token(points, d: int, colour=None) -> pygame.Surface:
    """The list's stand-in for a locked badge with no picture saved: a dark disc, a padlock in its points' colour."""
    def make():
        s = pygame.Surface((d, d), pygame.SRCALPHA)
        pygame.draw.circle(s, (44, 46, 56), (d // 2, d // 2), d // 2 - 1)
        _glow_lock(s, d // 2, d // 2, int(d * 0.62), col)
        mask = pygame.Surface((d, d), pygame.SRCALPHA)
        pygame.draw.circle(mask, (255, 255, 255, 255), (d // 2, d // 2), d // 2 - 1)
        s.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)          # the glow stays inside the disc
        pygame.draw.circle(s, (78, 80, 92), (d // 2, d // 2), d // 2 - 1, 1)
        return s
    col = colour or band_colour(points)
    return _keep(("ltoken", col, d, scale.S), make)


def _drawn_tile(a: dict, d: int) -> pygame.Surface:
    """The grid's stand-in when no badge picture is saved: earned = gold (hardcore) / blue (softcore) with its points,
    as the list's tokens, in its band's faint ring; locked = dark, its points in grey, a padlock in its points' colour."""
    pts, done, hard = int(a.get("points") or 0), bool(a.get("earned")), bool(a.get("hardcore"))
    val, ring = _value(a), _colour(a)

    def make():
        s = pygame.Surface((d, d), pygame.SRCALPHA)
        r = max(2, d // 5)
        if done:
            s = _framed(d, pts, True, ring)
            col = GOLD if hard else BLUE
            box = s.get_rect().inflate(-Px(10), -Px(10))
            pygame.draw.rect(s, col, box, border_radius=r)
            pygame.draw.rect(s, tuple(min(255, v + 40) for v in col), box, max(2, d // 20), border_radius=r)
            t = text(int(d * (0.36 if len(val) < 4 else 0.26)), val, INK if hard else CREAM)
            s.blit(t, ((d - t.get_width()) // 2, (d - t.get_height()) // 2))
        else:
            pygame.draw.rect(s, (44, 46, 56), s.get_rect(), border_radius=r)
            pygame.draw.rect(s, (70, 72, 84), s.get_rect(), max(1, d // 28), border_radius=r)
            t = text(int(d * (0.30 if len(val) < 4 else 0.24)), val, GREY)
            s.blit(t, ((d - t.get_width()) // 2, int(d * 0.06)))
            _glow_lock(s, d // 2, int(d * 0.64), int(d * 0.48), ring)
        return s
    return _keep(("tile", val, ring, done, hard and done, d, scale.S), make)


def _badge(a: dict, d: int, badge, chip: bool):
    """The real badge at d x d on a plate with its band's ring (earned: in colour, the fainter glow; locked: greyed, the
    soft glow), or None when no picture is saved. `badge(name, locked, size) -> Surface | None` (ra_badges.picture, via ra_menus: this module loads none)."""
    name = a.get("badge")
    if badge is None or not name:
        return None
    done = bool(a.get("earned"))
    inner = d - Px(10)
    pic = badge(name, not done, inner)
    if pic is None:
        return None
    pts = int(a.get("points") or 0)
    val, col = _value(a), _colour(a)

    def make():
        out = _framed(d, pts, done, col)
        out.blit(pic, ((d - inner) // 2, (d - inner) // 2))
        if chip and val:
            t = text(Px(12), val, CREAM)
            r = pygame.Rect(0, 0, t.get_width() + Px(8), t.get_height() + Px(2))
            r.bottomright = (d - Px(2), d - Px(2))
            pygame.draw.rect(out, (20, 20, 26), r, border_radius=r.h // 2)
            out.blit(t, (r.x + Px(4), r.y + Px(1)))
        return out
    return _keep(("badge", str(name), done, d, chip, val, col, id(pic), scale.S), make)


def _summary(c, rows: list, side: str | None = None) -> None:
    w = c.get_width()
    earned = sum(1 for a in rows if a.get("earned"))
    pts = sum(int(a.get("points") or 0) for a in rows)
    got = sum(int(a.get("points") or 0) for a in rows if a.get("earned"))
    y = Px(SUMMARY_Y)
    bar = progress_bar(earned, len(rows), "none", Px(150), Px(7))
    c.blit(bar, (Px(60), y - bar.get_height() // 2))
    t = text(Px(18), f"{earned} / {len(rows)} achievements", CREAM)
    c.blit(t, (Px(60) + bar.get_width() + Px(12), y - t.get_height() // 2))
    p = text(Px(17), side if side is not None else f"{got} / {pts} points", GREY)
    c.blit(p, (w - Px(60) - p.get_width(), y - p.get_height() // 2))


def _scroll(c, x: int, y: int, h: int, shown: int, n: int, top: int) -> None:
    if n <= shown:
        return
    track = pygame.Rect(x, y, Px(4), h)
    pygame.draw.rect(c, TRACK, track, border_radius=Px(2))
    th = max(Px(12), track.h * shown // n)
    pygame.draw.rect(c, CREAM, (track.x, track.y + (track.h - th) * top // (n - shown), track.w, th), border_radius=Px(2))


def _wrap(words: str, f, room: int, lines: int) -> list:
    from .art import ellipsize
    out, cur = [], ""
    for wd in words.split():
        t = (cur + " " + wd).strip()
        if f.size(t)[0] <= room or not cur:
            cur = t
        else:
            out.append(cur)
            cur = wd
    out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = ellipsize(out[-1] + "...", f, room)
    return out


def _list(c, rows: list, sel: int, top: int, badge) -> int:
    from .art import ellipsize
    w, n = c.get_width(), len(rows)
    top = max(0, min(top, n - PAGE_ROWS))
    if sel < top:
        top = sel
    elif sel >= top + PAGE_ROWS:
        top = sel - PAGE_ROWS + 1
    pitch, y0, x, rw = Px(PAGE_PITCH), Px(PAGE_TOP), Px(40), w - Px(80)
    f17, f21 = font(Px(17)), font(Px(21))
    for k in range(min(PAGE_ROWS, n - top)):
        i = top + k
        a = rows[i]
        r = pygame.Rect(x, y0 + k * pitch, rw, pitch - Px(6))
        chosen, done = i == sel, bool(a.get("earned"))
        if chosen:
            pygame.draw.rect(c, CREAM, r, border_radius=Px(10))
        icon = _badge(a, Px(48), badge, False)
        if icon is None:
            if done:
                icon = _framed(Px(48), a.get("points"), True, a.get("colour"))
                tk = token(True, Px(36), bool(a.get("hardcore")))
                icon.blit(tk, ((icon.get_width() - tk.get_width()) // 2, (icon.get_height() - tk.get_height()) // 2))
            else:
                icon = _locked_token(a.get("points"), Px(40), a.get("colour"))
        c.blit(icon, (r.x + Px(30) - icon.get_width() // 2, r.centery - icon.get_height() // 2))
        tcol = INK if chosen else (CREAM if done else GREY)
        dcol = (70, 70, 80) if chosen else (GREY if done else DIM)
        pt = text(Px(19), _value(a), tcol)
        room = r.w - Px(62) - Px(28) - pt.get_width()
        c.blit(text(Px(21), ellipsize(str(a.get("title") or ""), f21, room), tcol), (r.x + Px(62), r.y + Px(4)))
        words = str(a.get("description") or "")
        if chosen and done:
            words += f"  Earned {a['earned']}" + (" (hardcore)" if a.get("hardcore") else "")
        c.blit(text(Px(17), ellipsize(words, f17, room), dcol), (r.x + Px(62), r.y + Px(30)))
        c.blit(pt, (r.right - Px(16) - pt.get_width(), r.centery - pt.get_height() // 2))
    _scroll(c, w - Px(30), y0, PAGE_ROWS * pitch - Px(6), PAGE_ROWS, n, top)
    return top


def _grid(c, rows: list, sel: int, top: int, badge) -> int:
    from .art import ellipsize
    w, n = c.get_width(), len(rows)
    lines = (n + GRID_COLS - 1) // GRID_COLS
    row = sel // GRID_COLS
    top = max(0, min(top, lines - GRID_ROWS))
    if row < top:
        top = row
    elif row >= top + GRID_ROWS:
        top = row - GRID_ROWS + 1
    cell, bd = Px(GRID_CELL), Px(GRID_BADGE)
    x0, y0 = (w - GRID_COLS * cell) // 2, Px(GRID_TOP)
    for k in range(GRID_ROWS):
        for col in range(GRID_COLS):
            i = (top + k) * GRID_COLS + col
            if i >= n:
                break
            r = pygame.Rect(x0 + col * cell, y0 + k * cell, cell, cell)
            pic = _badge(rows[i], bd, badge, True) or _drawn_tile(rows[i], bd)
            c.blit(pic, (r.centerx - pic.get_width() // 2, r.centery - pic.get_height() // 2))
            if i == sel:
                pygame.draw.rect(c, CREAM, r.inflate(-Px(2), -Px(2)), Px(3), border_radius=Px(14))
    _scroll(c, w - Px(30), y0, GRID_ROWS * cell, GRID_ROWS, lines, top)
    a = rows[sel]
    done = bool(a.get("earned"))
    panel = pygame.Rect(Px(40), y0 + GRID_ROWS * cell + Px(8), w - Px(80), Px(106))
    pygame.draw.rect(c, PANEL, panel, border_radius=Px(12))
    if "detail" in a:                         # a port: "Super rare: 1.1% of Steam players (1 Dec 2026)" in its band
        pt = text(Px(17), str(a["detail"]), _colour(a) if a.get("pct") is not None else GREY)
    else:
        pt = text(Px(19), f"{int(a.get('points') or 0)} points", CREAM if done else GREY)
    c.blit(pt, (panel.right - Px(16) - pt.get_width(), panel.y + Px(10)))
    room = panel.w - Px(32)
    c.blit(text(Px(21), ellipsize(str(a.get("title") or ""), font(Px(21)), room - pt.get_width() - Px(16)),
                CREAM if done else GREY), (panel.x + Px(16), panel.y + Px(8)))
    for k, line in enumerate(_wrap(str(a.get("description") or ""), font(Px(17)), room, 2)):
        c.blit(text(Px(17), line, GREY if done else DIM), (panel.x + Px(16), panel.y + Px(38) + k * Px(22)))
    state = (f"Earned {a['earned']}" + (" (hardcore)" if a.get("hardcore") else "")) if done else "Locked"
    st = text(Px(15), state, (GOLD if a.get("hardcore") else BLUE) if done else DIM)
    c.blit(st, (panel.x + Px(16), panel.bottom - Px(8) - st.get_height()))
    return top


def token(earned: bool, d: int, hard: bool = False) -> pygame.Surface:
    """A round achievement token, `d` real px: earned = filled (gold hardcore / blue softcore) with a cream tick;
    locked = a dark disc, a thin ring and a small padlock. Drawn 3x, then smoothed; cached."""
    def make():
        k = 3
        D = d * k
        s = pygame.Surface((D, D), pygame.SRCALPHA)
        c = D // 2
        if earned:
            pygame.draw.circle(s, GOLD if hard else BLUE, (c, c), D // 2 - k)
            pts = [(c - D * 0.2, c + D * 0.01), (c - D * 0.05, c + D * 0.16), (c + D * 0.22, c - D * 0.15)]
            pygame.draw.lines(s, CREAM, False, pts, max(2, D // 9))
            for p in pts:
                pygame.draw.circle(s, CREAM, (int(p[0]), int(p[1])), max(1, D // 18))
        else:
            pygame.draw.circle(s, (44, 46, 56), (c, c), D // 2 - k)
            pygame.draw.circle(s, (78, 80, 92), (c, c), D // 2 - k, max(1, k))
            bw, bh = int(D * 0.32), int(D * 0.24)
            body = pygame.Rect(c - bw // 2, c - bh // 4, bw, bh)
            pygame.draw.rect(s, DIM, body, border_radius=max(1, k))
            pygame.draw.circle(s, DIM, (c, body.top), int(bw * 0.34), max(2, k + 1))
        return pygame.transform.smoothscale(s, (max(1, d), max(1, d)))
    return _keep(("token", bool(earned), bool(hard) and bool(earned), int(d), scale.S), make)


def achievement_page(c, rows: list, sel: int, top: int, note: str = "", view: str = "list", badge=None,
                     side: str | None = None) -> int:
    """Draws the page under its title (menu_look draws the title): a bar + "15 / 40 achievements" + points, then
    `view` "list": PAGE_ROWS rows (badge or token, title, one line of description, points; the chosen row cream, with
    its date), or "grid": GRID_COLS x GRID_ROWS badges and the chosen one's details under them. `rows`: dicts {title,
    description, points, earned, hardcore[, badge]} in the order to show. `badge(name, locked, size) -> Surface | None`
    gives a saved badge picture (None: the drawn tokens / tiles). Returns the top row used (keeps the chosen one on screen).
    `note` (no rows yet): one grey line instead. PORTS (port_menus): a row may carry "value" (shown where the points
    go, e.g. "1.2%"), "colour" (its ring: the rarity band, silver when unknown), "detail" (the grid panel's line) and
    "pct" (Y's "rare" order); `side` replaces the summary's points words ("5 from Steam · 2 on this SP")."""
    if not rows:
        if note:
            t = text(Px(16), note, GREY)
            c.blit(t, ((c.get_width() - t.get_width()) // 2, Px(200)))
        return 0
    _summary(c, rows, side)
    sel = max(0, min(sel, len(rows) - 1))
    return _grid(c, rows, sel, top, badge) if view == "grid" else _list(c, rows, sel, top, badge)
