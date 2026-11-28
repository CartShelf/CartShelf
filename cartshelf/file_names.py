"""The ROM's file name under the title (owner, 2026-11-25: ROM hacks; menu-mocks/file-name, A1 "second line on the shelf").

Per shelf: config.json "file_names", system id -> "on". Per game: state.json "file_names", key -> true / false, over its
shelf's. Set on the Info card (this game) and the shelf's own settings (menus.file_names_row). Only for games that are a file (not Steam, Epic, a program, a demo)."""
from __future__ import annotations

from pathlib import PurePath

SHELF, SAME = "on", "same"
GAME_OPTIONS = [("", "Like its shelf"), ("on", "Shown"), ("off", "Not shown")]
SHELF_OPTIONS = [("off", "Not shown"), (SAME, "Only same names"), (SHELF, "Shown")]   # SAME: C2, only where two files have one title


def offered(game) -> bool:
    return (game is not None and getattr(game, "system", None) is not None and getattr(game, "path", None) is not None
            and not getattr(game, "uri", "") and not getattr(game, "demo", False) and not getattr(game, "program", None))


def _own(state) -> dict:
    got = getattr(state, "file_names", None)
    return got if isinstance(got, dict) else {}


def shelf_mode(cfg, system_id: str) -> str:
    got = getattr(cfg, "file_names", None)
    got = got.get(system_id) if isinstance(got, dict) else None
    return got if got in (SHELF, SAME) else "off"


def shelf_on(cfg, system_id: str) -> bool:
    return shelf_mode(cfg, system_id) == SHELF


def twins(library: dict) -> set:
    """Keys of the games that share their title with another game of their system (several files seen as one game: owner, 2026-11-25)."""
    out = set()
    for games in library.values():
        by = {}
        for g in games:
            by.setdefault((getattr(g.system, "id", None), str(g.title).casefold()), []).append(g.key)
        for keys in by.values():
            if len(keys) > 1:
                out.update(keys)
    return out


def shown(app, game) -> bool:
    if not offered(game):
        return False
    own = _own(app.state).get(game.key)
    if isinstance(own, bool):
        return own
    mode = shelf_mode(app.cfg, game.system.id)
    return mode == SHELF or mode == SAME and game.key in getattr(app, "twins", ())


def name(game) -> str:
    """The file's name without its extension (a game kept as a folder: the folder's name)."""
    p = PurePath(str(game.path))
    words = p.stem if p.suffix and len(p.suffix) <= 6 and " " not in p.suffix else p.name
    return "".join(ch for ch in words if ch.isprintable()) or game.title


def game_choice(app, game) -> str:
    own = _own(app.state).get(game.key)
    return "" if not isinstance(own, bool) else "on" if own else "off"


def set_game(app, game, value: str) -> None:
    own = dict(_own(app.state))
    if value in ("on", "off"):
        own[game.key] = value == "on"
    else:
        own.pop(game.key, None)
    app.state.file_names = own
    app.state.save()


def shelf_choice(app, system_id: str) -> str:
    return shelf_mode(app.cfg, system_id)


def set_shelf(app, system_id: str, value: str) -> None:
    from .config import save_setting
    got = getattr(app.cfg, "file_names", None)
    on = {k: v for k, v in got.items() if isinstance(k, str) and k != system_id} if isinstance(got, dict) else {}
    if value in (SHELF, SAME):
        on[system_id] = value
    save_setting(app.cfg, "file_names", on)


def rows(app, game) -> list:
    """This game's, then its shelf's (owner's mock, 7-pages): the first is on the Info card (info_page.edit_items); the shelf's is menus.file_names_row."""
    from .menus import Item
    if not offered(game):
        return []
    system = game.system
    return [Item("File name", "choice", options=GAME_OPTIONS, get=lambda: game_choice(app, game), set=lambda v: set_game(app, game, v),
                 help=f"This game only: its file's name under the title, e.g. {name(game)}."),
            Item(f"File names on {system.name}", "choice", options=SHELF_OPTIONS, get=lambda: shelf_choice(app, system.id),
                 set=lambda v: set_shelf(app, system.id, v), help=f"Every {system.name} game, or only those with the same title as another. Games with a choice of their own keep it.")]
