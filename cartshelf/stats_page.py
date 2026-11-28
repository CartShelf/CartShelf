"""START > Play stats page (owner-approved 2026-11-22): play-time totals, the most played games and time per system.
New module so app.py / menus.py only need a hook (see HOOKS below). Both builds; no network, nothing written.

Data: state.json "plays" = {game key: {"n": times started, "secs": seconds, "last": unix time}} (state.py).
`compute(plays, games)` -> a plain dict (testable without pygame); `draw(c, stats)` paints it on the canvas.
A game key starts with its system id ("nes:Mario.nes"), so time per system works even for a game whose file is gone;
`games` ({key: Game}) only supplies nicer titles. Steam / Epic / Minecraft count plays but never time (they run in
their own launcher), so they show 0 min and are listed by plays when no game has time.

Sizes are the handheld's units through scale.px(); fonts and rows come from the canvas, never a hard 720.

HOOKS (for the UI session): a menu item "Play stats" (kind "action") that opens a page:
    from . import stats_page
    page = stats_page.compute(self.state.plays, {g.key: g for g in self.games})   # on open, once
    stats_page.draw(canvas, page)                                                 # every frame while shown
B / START closes it. Nothing here scrolls.
"""
from __future__ import annotations

import pygame

from . import logo, scale
from .art import ellipsize, font, text
from .scale import px as Px
from .systems import BY_ID

CREAM = logo.CREAM
GREY = (150, 152, 160)
DIM = (110, 112, 120)
TRACK = (60, 62, 72)
PANEL = (30, 32, 42)
GOLD = logo.TALL[1][0]

TOP_N = 5          # games listed
SYSTEM_N = 5       # systems listed (the rest are rolled into "Other")


def fmt_time(secs) -> str:
    """"6 h 40 min", "25 min", "2 h", "< 1 min" for a played game, "-" for none."""
    secs = int(secs or 0)
    if secs <= 0:
        return "-"
    minutes = secs // 60
    if minutes < 1:
        return "< 1 min"
    if minutes < 60:
        return f"{minutes} min"
    h, m = divmod(minutes, 60)
    if h >= 100:
        return f"{h} h"
    return f"{h} h {m} min" if m else f"{h} h"


def _title(key: str, games) -> str:
    g = (games or {}).get(key)
    if g is not None and getattr(g, "title", ""):
        return g.title
    name = key.split(":", 1)[-1].replace("\\", "/").rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[0] if "." in name else name


def _system(key: str):
    sid = key.split(":", 1)[0] if ":" in key else ""
    return sid


def compute(plays, games=None) -> dict:
    """Totals, top games and per-system time. Robust to hand-edited / old state files (bad entries are skipped)."""
    rows = []
    for key, e in (plays or {}).items():
        if not isinstance(e, dict) or not isinstance(key, str):
            continue
        try:
            secs, n = max(0, int(e.get("secs", 0))), max(0, int(e.get("n", 0)))
        except (TypeError, ValueError):
            continue
        if secs == 0 and n == 0:
            continue
        rows.append({"key": key, "title": _title(key, games), "system": _system(key), "secs": secs, "n": n})
    rows.sort(key=lambda r: (-r["secs"], -r["n"], r["title"].casefold()))
    by_sys: dict = {}
    for r in rows:
        s = by_sys.setdefault(r["system"], {"id": r["system"], "secs": 0, "n": 0, "games": 0})
        s["secs"] += r["secs"]
        s["n"] += r["n"]
        s["games"] += 1
    systems = []
    for s in by_sys.values():
        sysobj = BY_ID.get(s["id"])
        s["name"] = (sysobj.short if sysobj else s["id"]) or "Other"
        s["colour"] = tuple(sysobj.color) if sysobj else (120, 124, 136)
        systems.append(s)
    systems.sort(key=lambda s: (-s["secs"], -s["n"], s["name"].casefold()))
    if len(systems) > SYSTEM_N:
        rest = systems[SYSTEM_N - 1:]
        systems = systems[:SYSTEM_N - 1] + [{"id": "", "name": "Other", "colour": (120, 124, 136),
                                             "secs": sum(s["secs"] for s in rest), "n": sum(s["n"] for s in rest),
                                             "games": sum(s["games"] for s in rest)}]
    return {"total_secs": sum(r["secs"] for r in rows), "total_plays": sum(r["n"] for r in rows),
            "games_played": len(rows), "top": rows[:TOP_N], "systems": systems}


# -- drawing -------------------------------------------------------------------------------------

def _card(c, rect, label, value) -> None:
    pygame.draw.rect(c, PANEL, rect, border_radius=Px(8))
    v = text(Px(24), value, CREAM)
    c.blit(v, (rect.x + Px(14), rect.y + Px(10)))
    t = text(Px(13), label, GREY)
    c.blit(t, (rect.x + Px(14), rect.bottom - Px(10) - t.get_height()))


def _bar_rows(c, x, y, w, items, top_secs, pitch) -> None:
    """items: (label, value words, fraction, colour)."""
    for i, (label, value, frac, col) in enumerate(items):
        ry = y + i * pitch
        f = font(Px(15))
        val = text(Px(15), value, CREAM)
        c.blit(val, (x + w - val.get_width(), ry))
        c.blit(text(Px(15), ellipsize(label, f, w - val.get_width() - Px(12)), CREAM), (x, ry))
        by, bh = ry + Px(23), Px(5)
        pygame.draw.rect(c, TRACK, (x, by, w, bh), border_radius=bh // 2)
        if frac > 0:
            pygame.draw.rect(c, col, (x, by, max(bh, int(w * frac)), bh), border_radius=bh // 2)


def draw(c, stats: dict) -> None:
    """The whole page on `c` (clear it first: the app draws its own dim backdrop)."""
    from . import menu_look
    W = c.get_width()
    menu_look.header(c, "Play stats")
    if not stats["games_played"]:
        t = text(Px(20), "Nothing played yet", CREAM)
        c.blit(t, ((W - t.get_width()) // 2, Px(200)))
        h = text(Px(14), "Play a game and its time shows up here.", GREY)
        c.blit(h, ((W - h.get_width()) // 2, Px(232)))
        menu_look.hints(c, [("B", "Back")])
        return
    margin, gap = Px(24), Px(12)
    cw = (W - 2 * margin - 2 * gap) // 3
    for i, (label, value) in enumerate((("Total play time", fmt_time(stats["total_secs"])),
                                        ("Times started", str(stats["total_plays"])),
                                        ("Games played", str(stats["games_played"])))):
        _card(c, pygame.Rect(margin + i * (cw + gap), Px(84), cw, Px(62)), label, value)
    colw = (W - 2 * margin - Px(28)) // 2
    top_y = Px(170)
    for x, title in ((margin, "Most played"), (margin + colw + Px(28), "By system")):
        c.blit(text(Px(13), title.upper(), GREY), (x, top_y))
        pygame.draw.line(c, TRACK, (x, top_y + Px(20)), (x + colw, top_y + Px(20)), max(1, Px(1)))
    games = stats["top"]
    gmax = max((g["secs"] for g in games), default=0) or 1
    _bar_rows(c, margin, top_y + Px(32), colw,
              [(g["title"], fmt_time(g["secs"]) if g["secs"] else f'{g["n"]} plays',
                g["secs"] / gmax, GOLD) for g in games], gmax, Px(46))
    syss = stats["systems"]
    smax = max((s["secs"] for s in syss), default=0) or 1
    _bar_rows(c, margin + colw + Px(28), top_y + Px(32), colw,
              [(s["name"], fmt_time(s["secs"]) if s["secs"] else f'{s["n"]} plays',
                s["secs"] / smax, s["colour"]) for s in syss], smax, Px(46))
    menu_look.hints(c, [("B", "Back")])
