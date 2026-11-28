"""Shelf filters + play status (owner, 2026-11-22, items 5a + 10).

Status (None / Playing / Plan to play / Beaten / Dropped) and stars (1-5) are the user's own notes on a game, in
state.json ("status", "stars"), set and shown on the game's Info card (START > This game > Info).

Filters: hold R1 on a shelf -> "Show on this shelf" (FILTERS); each shelf remembers its choice in config
"shelf_filters". A filter that matches nothing leaves the shelf whole and says so (never an empty shelf, never a
filter applied silently). Search, Random and the switcher ignore filters; the Systems page has none.
"""
from __future__ import annotations

STATUSES = [("", "None"), ("playing", "Playing"), ("plan", "Plan to play"), ("beaten", "Beaten"), ("dropped", "Dropped")]
STATUS_NAMES = dict(STATUSES)

FILTERS = [("all", "All games"), ("fav", "Favourites"), ("unplayed", "Unplayed"), ("playing", "Playing"),
           ("plan", "Plan to play"), ("beaten", "Beaten"), ("dropped", "Dropped"), ("stars4", "4+ stars")]
NAMES = dict(FILTERS)
HOLD_S = 0.5            # R1 held this long = the filter picker (a tap still sorts)


def keep(name: str, game, state) -> bool:
    key = game.key
    if name == "fav":
        return state.is_favorite(key)
    if name == "unplayed":
        return not int((state.plays.get(key) or {}).get("n", 0) or 0)
    if name in ("playing", "plan", "beaten", "dropped"):
        return state.status.get(key) == name
    if name == "stars4":
        return int(state.stars.get(key, 0) or 0) >= 4
    return True


def apply(name: str, games: list, state) -> tuple:
    """(games to show, matched anything). An unknown name or "all" = every game; nothing matched = every game too."""
    if name not in NAMES or name == "all":
        return games, True
    kept = [g for g in games if keep(name, g, state)]
    return (kept, True) if kept else (games, False)


def chip_text(shelf) -> str | None:
    """The gold chip on a filtered shelf, or None."""
    name = getattr(shelf, "filter", "all")
    if name in (None, "all") or name not in NAMES:
        return None
    if not getattr(shelf, "filter_matched", True):
        return f"No {NAMES[name]} games: showing all"
    return f"Showing: {NAMES[name]}  ·  {len(shelf.games)} of {getattr(shelf, 'unfiltered', len(shelf.games))}"
