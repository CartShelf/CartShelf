"""Your own name for a game (owner, 2026-11-25: ROM hacks; menu-mocks/file-name 7-pages): This game > Info: Name on the card.

state.json "names": key -> the name. The file is never renamed and gamelist.xml never written. The name is put on the game when the shelves are
built (apply), like shapes.apply: its own title is kept in the game (_title0), and the library's cache and quiet rescans use that one."""
from __future__ import annotations

MAX = 120


def own(state) -> dict:
    got = getattr(state, "names", None)
    return got if isinstance(got, dict) else {}


def original(game) -> str:
    return game.__dict__.get("_title0", game.title)


def _clean(words) -> str:
    return " ".join("".join(ch if ch.isprintable() else " " for ch in str(words)).split())[:MAX]


def apply(state, library: dict) -> None:
    """Each game's name: yours, or its own again."""
    names = own(state)
    for games in library.values():
        for g in games:
            want = names.get(g.key)
            want = _clean(want) if isinstance(want, str) else ""
            if want:
                g.__dict__.setdefault("_title0", g.title)
                g.title = want
            elif "_title0" in g.__dict__:
                g.title = g.__dict__.pop("_title0")


def offered(game) -> bool:
    return game is not None and getattr(game, "system", None) is not None and not getattr(game, "demo", False)


def put(app, game, words) -> None:
    words = _clean(words or "")
    names = dict(own(app.state))
    if words and words != original(game):
        names[game.key] = words
    else:
        names.pop(game.key, None)
    app.state.names = names
    app.state.save()
    apply(app.state, app.library)
    app.renderer.art.clear()                       # (the printed labels: the name is on them)
    app.renderer._warmed.clear()
    app.build_shelves()


def row(app, game):
    from .menus import Item
    if not offered(game):
        return None
    return Item("Name", "text", get=lambda: game.title, set=lambda v: put(app, game, v),
                help="Your own name for it. Empty = its own again. The file isn't renamed.")
