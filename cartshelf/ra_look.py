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


# -- the per-game Achievements page (owner's pick A, 2026-11-28: a list) ---------------------------

PAGE_ROWS = 6            # rows on screen
PAGE_TOP = 116           # handheld px: the first row's top
PAGE_PITCH = 50
SUMMARY_Y = 92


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


def achievement_page(c, rows: list, sel: int, top: int, note: str = "") -> int:
    """Draws the list under the page title (menu_look draws the title): a bar + "15 / 40 achievements" + points,
    PAGE_ROWS rows (token, title, one line of description, points; the chosen row cream, with its date), a
    scroll mark. `rows`: dicts {title, description, points, earned, hardcore}. Returns the top row used (keeps
    the chosen row on screen). `note` (no rows yet): one grey line instead of the list."""
    from .art import ellipsize
    w = c.get_width()
    earned = sum(1 for a in rows if a.get("earned"))
    pts = sum(int(a.get("points") or 0) for a in rows)
    got = sum(int(a.get("points") or 0) for a in rows if a.get("earned"))
    y = Px(SUMMARY_Y)
    if rows:
        bar = progress_bar(earned, len(rows), "none", Px(150), Px(7))
        c.blit(bar, (Px(60), y - bar.get_height() // 2))
        t = text(Px(16), f"{earned} / {len(rows)} achievements", CREAM)
        c.blit(t, (Px(60) + bar.get_width() + Px(12), y - t.get_height() // 2))
        p = text(Px(15), f"{got} / {pts} points", GREY)
        c.blit(p, (w - Px(60) - p.get_width(), y - p.get_height() // 2))
    elif note:
        t = text(Px(16), note, GREY)
        c.blit(t, ((w - t.get_width()) // 2, Px(200)))
        return 0
    n = len(rows)
    sel = max(0, min(sel, n - 1))
    top = max(0, min(top, n - PAGE_ROWS))
    if sel < top:
        top = sel
    elif sel >= top + PAGE_ROWS:
        top = sel - PAGE_ROWS + 1
    pitch, y0, x, rw = Px(PAGE_PITCH), Px(PAGE_TOP), Px(40), w - Px(80)
    f13 = font(Px(13))
    for k in range(min(PAGE_ROWS, n - top)):
        i = top + k
        a = rows[i]
        r = pygame.Rect(x, y0 + k * pitch, rw, pitch - Px(6))
        chosen = i == sel
        done = bool(a.get("earned"))
        if chosen:
            pygame.draw.rect(c, CREAM, r, border_radius=Px(10))
        tk = token(done, Px(32), bool(a.get("hardcore")))
        c.blit(tk, (r.x + Px(10), r.centery - tk.get_height() // 2))
        tcol = INK if chosen else (CREAM if done else GREY)
        dcol = (70, 70, 80) if chosen else (GREY if done else DIM)
        pt = text(Px(15), str(int(a.get("points") or 0)), tcol)
        room = r.w - Px(54) - Px(28) - pt.get_width()
        c.blit(text(Px(17), ellipsize(str(a.get("title") or ""), font(Px(17)), room), tcol), (r.x + Px(54), r.y + Px(5)))
        words = str(a.get("description") or "")
        if chosen and done:
            words += f"  Earned {a['earned']}" + (" (hardcore)" if a.get("hardcore") else "")
        c.blit(text(Px(13), ellipsize(words, f13, room), dcol), (r.x + Px(54), r.y + Px(25)))
        c.blit(pt, (r.right - Px(16) - pt.get_width(), r.centery - pt.get_height() // 2))
    if n > PAGE_ROWS:
        track = pygame.Rect(w - Px(30), y0, Px(4), PAGE_ROWS * pitch - Px(6))
        pygame.draw.rect(c, TRACK, track, border_radius=Px(2))
        th = max(Px(12), track.h * PAGE_ROWS // n)
        pygame.draw.rect(c, CREAM, (track.x, track.y + (track.h - th) * top // (n - PAGE_ROWS), track.w, th),
                         border_radius=Px(2))
    return top
