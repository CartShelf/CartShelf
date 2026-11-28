"""The user's own names for games (CartShelf's This game > About this game > Name; cartshelf/game_names.py), read from the
place's state.json and used for every search the helper makes (owner, 2026-11-25: ROM hacks and odd file names).

Read only, never written: state.json belongs to CartShelf. A missing or unreadable file means no names (the file name and
gamelist title are used, as before). Nothing here is sent anywhere by itself: a name goes to a source only as the search
it already makes, in place of the file's name.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace


def load(card) -> dict:
    """{game key: the user's name} for this place."""
    from cartshelf import safe_fs
    try:
        raw = safe_fs.read_json(Path(card.data) / "state.json")
    except (OSError, ValueError):
        return {}
    names = raw.get("names")
    return {k: v for k, v in names.items() if isinstance(k, str) and isinstance(v, str) and v.strip()} \
        if isinstance(names, dict) else {}


def apply(card, games: list, names: dict | None = None) -> list:
    """The games with the user's names as their titles (as CartShelf shows them); the same list, changed in place."""
    from cartshelf import game_names
    names = load(card) if names is None else names
    if names:
        game_names.apply(SimpleNamespace(names=names), {"all": games})
    return games


def own(game) -> str:
    """The user's name on this game, or "" (the game was named by apply)."""
    return game.title if "_title0" in getattr(game, "__dict__", {}) else ""
