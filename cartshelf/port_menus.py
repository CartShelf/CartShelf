"""Achievements for ports on the This game menu (2026-12-01, owner: SP mock-up 2 v4 + glow C).

START > This game > "Achievements   9 / 16" > the same page as RetroAchievements (ra_look.achievement_page: list, X grid,
Y order), in port mode: no points; the rarity % stands where points go and colours the ring (port_achievements.rarity,
silver when unknown); the grid panel says e.g. "Super rare: 1.1% of Steam players (1 Dec 2026)" (a dated snapshot:
the SP never goes online for it); the summary says "5 from Steam · 2 on this SP". Badges: the pictures CartShelf
Helper put in the port's folder (greyed here when locked), else ra_look's drawn tiles.

The no-overhead rule (owner): nothing here runs during play. The game's own new unlocks are recorded right after it
ends (after_game) and when this page opens; a game's save is parsed only when it changed (port_readers' cache).
"""
from __future__ import annotations

import datetime
import json
import logging
from pathlib import Path

from . import port_achievements as pa
from . import ra_look
from .menus import Item, Menu

log = logging.getLogger(__name__)

SORT_KEY = "port_ach_sort"
HELP = "Earned on this SP or copied from Steam with CartShelf Helper. Nothing is sent to Steam."
HELP_SHOWN = ("These are your Steam achievements, copied with CartShelf Helper: this port can't record new ones on "
              "the SP. Nothing is sent to Steam.")


# -- which port, which folder -----------------------------------------------------------------------------------------

def is_port(game) -> bool:
    return getattr(getattr(game, "system", None), "id", "") == "ports" and str(getattr(game, "path", "")).endswith(".sh")


def where(game):
    """(roms_dir, script, port folder or None) for a port game."""
    path = Path(game.path)
    roms, script = path.parent.parent, path.name
    folder = pa.port_dir(roms, script)
    if folder is None:                               # a PortMaster port: the folder whose port.json names the script
        try:
            for pj in sorted((roms / "ports").glob("*/port.json")):
                items = json.loads(pj.read_text(encoding="utf-8-sig", errors="replace")).get("items")
                if isinstance(items, list) and script in items:
                    folder = pj.parent
                    break
        except (OSError, ValueError, AttributeError):
            folder = None
    return roms, script, folder


def records(script: str) -> bool:
    """True when the SP adds unlocks of its own for this port (its game's own list, or our recorder)."""
    return script in pa.PORTS


def load(game) -> dict | None:
    """The port's achievements: its file plus the game's own new unlocks (recorded first; writes only when new).
    None = nothing known for this port (no row)."""
    if not is_port(game):
        return None
    roms, script, folder = where(game)
    if folder is None:
        return None
    if records(script):
        try:
            pa.record_after_play(roms, script)
        except OSError as exc:
            log.info("port achievements not recorded: %s", type(exc).__name__)
    data = pa.load(folder / pa.FILE)
    if not data["list"] and not data["earned"] and not records(script):
        return None
    return data


def after_game(game) -> int:
    """App: a port's game has just ended: its own new unlocks into the port's file. Never raises."""
    if not is_port(game):
        return 0
    try:
        roms, script, _folder = where(game)
        return pa.record_after_play(roms, script)
    except Exception as exc:  # noqa: BLE001 - the way back to the shelf never stops here
        log.info("port achievements after play: %s", type(exc).__name__)
        return 0


# -- the This game row -------------------------------------------------------------------------------------------------

def game_row(app, game):
    """"Achievements   9 / 16" for a port CartShelf knows achievements for (also at 0: owner), else None."""
    data = load(game)
    if data is None:
        return None
    earned, total = pa.counts(data)
    script = Path(game.path).name
    if not total and records(script):
        words = "Achievements   none yet"
    else:
        words = f"Achievements   {earned} / {total}" + ("" if records(script) else " (from Steam)")
    return Item(words, "submenu", action=lambda: game_page(app, game),
                help=HELP if records(script) else HELP_SHOWN)


# -- the page ----------------------------------------------------------------------------------------------------------

def _day(t) -> str:
    try:
        d = datetime.datetime.fromtimestamp(int(t))
    except (TypeError, ValueError, OSError, OverflowError):
        return ""
    return f"{d.day} {d:%b %Y}"


def _date(iso: str) -> str:
    try:
        d = datetime.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    return f"{d.day} {d:%b %Y}"


def page_rows(data: dict) -> list:
    """port_achievements rows -> ra_look's row dicts (port mode)."""
    snap = _date(data.get("pct_date", ""))
    out = []
    for r in pa.rows(data):
        word, colour = pa.rarity(r["pct"])
        if r["t"] is not None:
            where_words = "on Steam" if r["where"] == "steam" else "on this SP"
            earned = (f"{_day(r['t'])} {where_words}" if r["t"] else where_words).strip()
        else:
            earned = ""
        if r["pct"] is not None:
            value = f"{r['pct']:.1f}%".replace(".0%", "%")
            detail = f"{word}: {r['pct']:.1f}% of Steam players" + (f" ({snap})" if snap else "")
        else:
            value, detail = "", "Rarity not known: copy it with CartShelf Helper"
        desc = r["description"]
        if r["hidden"] and r["t"] is None:
            desc = "Hidden until it's earned."
        out.append({"title": r["title"], "description": desc, "earned": earned, "hardcore": False,
                    "badge": r["icon"] or None, "value": value, "colour": colour, "detail": detail, "pct": r["pct"],
                    "api": r["api"]})
    return out


def _sort(app) -> str:
    s = getattr(app.cfg, SORT_KEY, "game")
    return s if s in ra_look.PORT_SORT_WORDS else "game"


def _items(menu) -> list:
    def next_sort():
        names = [k for k, _ in ra_look.PORT_SORTS]
        from . import ra_menus
        ra_menus._remember(menu.ra_app, SORT_KEY, names[(names.index(_sort(menu.ra_app)) + 1) % len(names)])
        _order(menu)
    words = f"Sort: {ra_look.PORT_SORT_WORDS[_sort(menu.ra_app)]}"
    return [Item(a["title"] or "Achievement", "info", value=a["value"], help=a["description"] or " ",
                 alt=next_sort, alt_words=words) for a in menu.ra_rows]


def _order(menu) -> None:
    chosen = menu.ra_rows[menu.sel] if 0 <= menu.sel < len(menu.ra_rows) else None
    menu.ra_rows = ra_look.sorted_rows(menu.ra_all, _sort(menu.ra_app))
    menu.items = _items(menu)
    menu.sel = next((i for i, a in enumerate(menu.ra_rows) if a is chosen), min(menu.sel, max(0, len(menu.ra_rows) - 1)))


_pics: dict = {}


def badge_loader(folder: Path):
    """badge(name, locked, size) for ra_look: the port's own pictures (64x64 JPEG from CartShelf Helper), greyed when
    locked; None when missing (the drawn tiles show)."""
    import pygame

    def get(name, locked, size):
        path = folder / pa.ICONS / Path(str(name)).name           # a file name only: never a path out of the folder
        try:
            st = path.stat()
        except OSError:
            return None
        key = (str(path), st.st_mtime_ns, bool(locked), int(size))
        pic = _pics.get(key)
        if pic is None:
            try:
                raw = pygame.image.load(str(path))
            except (pygame.error, OSError):
                return None
            flat = pygame.Surface(raw.get_size(), 0, 24)
            flat.blit(raw, (0, 0))
            if locked:
                arr = pygame.PixelArray(flat)
                for x in range(flat.get_width()):
                    for y in range(flat.get_height()):
                        r, g, b, _ = flat.unmap_rgb(arr[x, y])
                        v = int((0.3 * r + 0.59 * g + 0.11 * b) * 0.55)
                        arr[x, y] = (v, v, v)
                del arr
            pic = pygame.transform.smoothscale(flat, (int(size), int(size)))
            if len(_pics) > 200:
                _pics.clear()
            _pics[key] = pic
        return pic
    return get


def game_page(app, game) -> Menu:
    menu = Menu(f"{getattr(game, 'title', '')}: Achievements", [])
    menu.ra_game_page = True
    menu.custom_draw = draw_game_page
    menu.ra_app = app
    menu.ra_all, menu.ra_rows, menu.ra_top, menu.ra_note = [], [], 0, ""
    data = load(game) or pa.empty()
    _roms, script, folder = where(game)
    menu.port_folder = folder
    earned = data["earned"].values()
    menu.port_side = (f"{sum(1 for e in earned if e['where'] == 'steam')} from Steam  ·  "
                      f"{sum(1 for e in earned if e['where'] == 'sp')} on this SP")
    menu.ra_all = page_rows(data)
    if not menu.ra_all:
        menu.ra_note = ("Nothing earned yet." if records(script) else
                        "No achievements copied yet: copy them from your PC with CartShelf Helper.")
        menu.paragraph = (menu.ra_note,)
    _order(menu)
    from . import ra_menus
    menu.on_press = lambda a: ra_menus._press(menu, a)          # X list / grid (shared with RA's page), grid moves
    return menu


def draw_game_page(c, menu) -> None:
    from . import menu_look, ra_menus
    menu_look.header(c, menu.title)
    app = getattr(menu, "ra_app", None)
    view = ra_menus._view(app) if app is not None else "list"
    folder = getattr(menu, "port_folder", None)
    badge = badge_loader(folder) if folder is not None else None
    menu.ra_top = ra_look.achievement_page(c, getattr(menu, "ra_rows", []), menu.sel, getattr(menu, "ra_top", 0),
                                           getattr(menu, "ra_note", ""), view, badge, getattr(menu, "port_side", None))
    pairs = [("B", "Back")]
    if getattr(menu, "ra_rows", None):
        pairs.append(("X", "List" if view == "grid" else "Grid"))
        pairs.append(("Y", f"Sort: {ra_look.PORT_SORT_WORDS[_sort(app)]}" if app is not None else "Sort"))
    menu_look.hints(c, pairs)
