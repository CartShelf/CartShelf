"""How a shelf's games are ordered (owner, 2026-11-21: R1 on a games shelf cycles the sort,
each shelf remembers its own; config `shelf_sorts` = {shelf id: sort name}).

Every sort ends in A-Z, so games without the information (never played, no year) keep a
sensible order at the back.
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_THE = "the "


def title_key(game) -> str:
    """What A-Z compares (ES-DE gap #5, 2026-11-28): gamelist.xml's <sortname> when it has one, else the title; a leading "The" left out
    ("The Legend of Zelda" sorts with L). L2 / R2's letters follow it (jump_tab.group)."""
    own = getattr(game, "sort_name", "")
    name = (own if isinstance(own, str) and own.strip() else game.title).strip().casefold()
    return name[len(_THE):].lstrip() if name.startswith(_THE) and len(name) > len(_THE) else name

SORTS = ("az", "played", "most", "favorites", "added", "year", "shape")
NAMES = {"az": "A-Z", "played": "Recently played", "most": "Most played", "favorites": "Favourites first",
         "added": "Newest added", "year": "Release year", "shape": "Cart shape"}
FIXED = ("search",)    # the Search shelf keeps its best-match order
MIXED_ONLY = ("shape",)   # only offered on a shelf whose games come in more than one cart shape (owner, 2026-11-22)


def next_sort(name: str, mixed: bool = False) -> str:
    """The sort after `name` in R1's cycle; "Cart shape" is in it only when the shelf is `mixed` (see mixed())."""
    cycle = SORTS if mixed else tuple(s for s in SORTS if s not in MIXED_ONLY)
    if name in MIXED_ONLY and name not in cycle:   # the shelf isn't mixed any more: back to the start
        return cycle[0]
    return cycle[(cycle.index(name) + 1) % len(cycle)] if name in cycle else cycle[1]


def mixed(games) -> bool:
    """More than one cart shape among these games (Steam, Epic, folders, All Games, Ports with picked shapes ...)."""
    return len({g.system.media for g in games}) > 1


def _shape_rank():
    from .shapes import choices    # the Cart Editor's shape order: the Deck, carts, cards, then discs
    return {media: i for i, (media, _) in enumerate(choices())}


def _added(game) -> float:
    try:
        return game.path.stat().st_mtime
    except OSError:          # damaged card / missing file: at the back
        return 0.0


def sort_games(games: list, name: str, recents=(), favorites=(), plays=None) -> list:
    """A new list in the chosen order. `plays` = State.plays (Most played: most time, then most starts)."""
    az = sorted(games, key=title_key)
    if name == "most":
        stats = plays or {}

        def most(g):
            e = stats.get(g.key) or {}
            return (-int(e.get("secs", 0)), -int(e.get("n", 0)))
        return sorted(az, key=most)
    if name == "played":
        rank = {k: i for i, k in enumerate(recents)}
        return sorted(az, key=lambda g: rank.get(g.key, len(rank)))
    if name == "favorites":
        favs = set(favorites)
        return sorted(az, key=lambda g: g.key not in favs)
    if name == "added":
        return sorted(az, key=lambda g: -_added(g))
    if name == "year":
        return sorted(az, key=lambda g: (getattr(g, "year", None) is None, getattr(g, "year", None) or 0))
    if name == "shape":            # grouped by cart shape (the Cart Editor's order), A-Z in each group
        rank = _shape_rank()
        return sorted(az, key=lambda g: rank.get(g.system.media, len(rank)))
    return az


# -- the Systems page (owner, 2026-11-22: "can we add the sort feature to the systems page next?
# Including recently used?"; chose all four, R1 like the shelf, recent = last game played) --------

SYSTEM_SORTS = ("default", "recent", "az", "games", "year")
SYSTEM_NAMES = {"default": "Standard", "recent": "Recently used", "az": "A-Z", "games": "Most games",
                "year": "Release year"}
# first release anywhere (Japan for most); Ports has none and goes last
RELEASE_YEARS = {"atari2600": 1977, "dos": 1981, "c64": 1982, "nes": 1983, "mastersystem": 1985, "atari7800": 1986, "pcengine": 1987, "megadrive": 1988,
                 "pcenginecd": 1988, "gb": 1989, "lynx": 1989, "snes": 1990, "gamegear": 1990, "neogeo": 1990, "segacd": 1991, "psx": 1994, "saturn": 1994, "sega32x": 1994, "virtualboy": 1995, "n64": 1996, "gbc": 1998, "ngpc": 1999, "wswanc": 1999,
                 "dreamcast": 1998, "gba": 2001, "nds": 2004, "psp": 2004, "pico8": 2015}
PINNED = ("search", "favorites", "recents", "new", "all")    # always first, in this order (all: All Games)


def next_system_sort(name: str) -> str:
    return SYSTEM_SORTS[(SYSTEM_SORTS.index(name) + 1) % len(SYSTEM_SORTS)] if name in SYSTEM_SORTS else SYSTEM_SORTS[1]


def sort_shelves(shelves: list, name: str, recents=()) -> list:
    """The Systems page's order: pinned shelves first as they are, then the systems in `name`
    order; ties (and systems with no information) keep the standard order."""
    pinned = [s for s in shelves if s.id in PINNED]
    folders = [s for s in shelves if s.id.startswith("folder-")]   # custom folders: next, in the order made
    folders += [s for s in shelves if getattr(s, "program", None) is not None]      # the user's own programs: the same
    systems = [s for s in shelves if s.id not in PINNED and not s.id.startswith("folder-") and getattr(s, "program", None) is None]
    standard = {s.id: i for i, s in enumerate(systems)}
    if name == "recent":
        last = {}
        for i, key in enumerate(recents):           # recents: newest first; key "<system>:<file>"
            last.setdefault(key.split(":", 1)[0], i)
        systems.sort(key=lambda s: (last.get(s.id, len(recents) + standard[s.id]), standard[s.id]))
    elif name == "az":
        systems.sort(key=lambda s: s.title.casefold())
    elif name == "games":
        systems.sort(key=lambda s: (0 if s.games and getattr(s.games[0], "demo", False) else -len(s.games), standard[s.id]))
    elif name == "year":
        systems.sort(key=lambda s: (RELEASE_YEARS.get(s.id, 9999), standard[s.id]))
    return pinned + folders + systems
