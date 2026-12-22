"""Saved game keys follow a game whose file changed extension (manager / owner, 2026-11-22: the SP's PS1
games go from .7z to .chd, e.g. "psx:Crash Bandicoot (USA).7z" -> "psx:Crash Bandicoot (USA).chd").

After a scan, a saved key whose game is gone moves to the new game's key ONLY when:
  - the key has an extension (Steam / Epic / user program keys never move),
  - its old file is really gone from the disk,
  - exactly ONE game on the same shelf (same system id, same folder) has the same name with another extension.
Two or more candidates = ambiguous: nothing moves. A missing card = no candidates: nothing moves.

Moved: favorites + recents (state.json), cart colours / labels / shapes (theme.json cart_games), custom folders
(folders.json), the PC build's per-game emulator (emulators.json "games"), and Knulli's per-game lines
(sys["file.7z"].emulator / .core / ...) in knulli.conf. Where the new key already has its own data, that data
wins and the old entry is left alone (never merged, never lost). Each file is saved with a temp file +
safe_fs.replace, and every move is logged.
"""
from __future__ import annotations

import json
import logging
import os
import posixpath
import re
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)


def split(key: str):
    """'psx:dir/Name.7z' -> ('psx:dir/Name', '.7z'); None for keys without a file extension."""
    sid, sep, rest = str(key).partition(":")
    if not sep or not rest:
        return None
    stem, ext = posixpath.splitext(rest)
    if not ext or not stem or " " in ext or len(ext) > 6:
        return None
    return f"{sid}:{stem}", ext


def plan(saved_keys, library) -> dict:
    """{old key: new key} for the saved keys whose game is gone and has exactly one same-name successor."""
    from .library import LinkGame
    games = {}
    for shelf in (library or {}).values():
        for g in shelf:
            games.setdefault(g.key, g)
    orphans = [k for k in dict.fromkeys(saved_keys) if k and k not in games and split(k)]
    if not orphans:
        return {}
    by_stem = {}
    for key, g in games.items():
        parts = split(key)
        if parts and not isinstance(g, LinkGame):
            by_stem.setdefault(parts[0], []).append(g)
    moves = {}
    for old in orphans:
        stem, ext = split(old)
        found = [g for g in by_stem.get(stem, []) if split(g.key)[1].lower() != ext.lower()]
        if len(found) != 1:
            if len(found) > 1:
                log.info("key migration: %s left alone (%d games share its name)", old, len(found))
            continue
        new = found[0]
        old_file = Path(new.path).with_name(posixpath.basename(old.partition(":")[2]))
        if safe_fs.is_file(old_file) or safe_fs.is_dir(old_file):
            continue                     # the old file is still there: not a renamed game
        moves[old] = new.key
    return moves


def _swap_list(items: list, moves: dict) -> bool:
    out = []
    for k in items:
        k = moves.get(k, k)
        if k not in out:
            out.append(k)
    changed = out != list(items)
    items[:] = out
    return changed


def _swap_dict(d: dict, moves: dict, where: str) -> bool:
    changed = False
    for old, new in moves.items():
        if old in d:
            if new in d:
                log.info("key migration: %s already has its own %s; %s kept as it was", new, where, old)
                continue
            d[new] = d.pop(old)
            changed = True
    return changed


def _write_json(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    safe_fs.replace(tmp, path)


def _saved_keys(app) -> list:
    from . import folders
    keys = list(app.state.favorites) + list(app.state.recents) + list((app.theme.cart_games or {}).keys())
    keys += list((getattr(app.state, "plays", None) or {}).keys())
    keys += list(getattr(app.state, "hidden", None) or [])
    keys += list((getattr(app.state, "status", None) or {}).keys()) + list((getattr(app.state, "stars", None) or {}).keys())
    from . import newgames
    keys += list(newgames.load(app.cfg.data_dir) or ())     # known games too: a converted one stays known, not new
    for f in folders.load(app.cfg.data_dir)["folders"]:
        keys += f["games"]
    keys += list(_emulator_games(app).keys())
    lines = _conf_lines(app)
    names = _names(app) if lines else ()
    keys += [f"{sid}:{name}" for sid, name, _ in lines if (sid, name) not in names]
    return keys


def _names(app) -> set:
    """(system id, file name) of every game: Knulli's lines name the file only, so a name a game still has
    (e.g. in a system's extra folder) is never moved."""
    return {(g.key.partition(":")[0], os.path.basename(str(g.path))) for shelf in (app.library or {}).values()
            for g in shelf}


def _emulator_games(app) -> dict:
    try:
        data = json.loads((Path(app.cfg.data_dir) / "emulators.json").read_text(encoding="utf-8-sig"))
        games = data.get("games") if isinstance(data, dict) else None
        return games if isinstance(games, dict) else {}
    except (OSError, ValueError):
        return {}


_GAME_LINE = re.compile(r'^\s*([A-Za-z0-9_\-]+)\["([^"]+)"\]\.([A-Za-z0-9_.\-]+)\s*=(.*)$')


def _conf(app):
    """Knulli's settings file (BatoceraConf) on the handheld build; None on the PC build."""
    from .launcher import _launcher_kind
    if _launcher_kind(app.cfg) == "pc":
        return None
    return getattr(getattr(app, "device", None), "conf", None)


def _conf_lines(app) -> list:
    """(system id, file name, setting) for each active per-game line in knulli.conf."""
    conf = _conf(app)
    if conf is None:
        return []
    out = []
    for line in conf._lines():
        m = _GAME_LINE.match(line)
        if m:
            out.append((m.group(1), m.group(2), m.group(3)))
    return out


def migrate(app) -> dict:
    """Move saved data from gone keys to their successors; {old: new} moved. Never raises."""
    try:
        moves = plan(_saved_keys(app), app.library)
        if not moves:
            return {}
        for old, new in moves.items():
            log.info("key migration: %s -> %s", old, new)
        plays = getattr(app.state, "plays", None) or {}
        hidden = getattr(app.state, "hidden", None)
        new_games = getattr(app.state, "new_games", None)
        from . import newgames
        newgames.rename(app.cfg.data_dir, moves)       # a converted game stays known: never "new"
        if (_swap_list(app.state.favorites, moves) | _swap_list(app.state.recents, moves)
                | _swap_dict(plays, moves, "play time") | (hidden is not None and _swap_list(hidden, moves))
                | (new_games is not None and _swap_list(new_games, moves))
                | _swap_dict(getattr(app.state, "status", {}), moves, "status")
                | _swap_dict(getattr(app.state, "stars", {}), moves, "stars")):
            app.state.save()
        if app.theme.cart_games and _swap_dict(app.theme.cart_games, moves, "cart look"):
            app.theme.save()
        from . import folders
        data = folders.load(app.cfg.data_dir)
        if any([_swap_list(f["games"], moves) for f in data["folders"]]):   # a list: every folder swaps
            folders.save(app.cfg.data_dir, data)
        emu = Path(app.cfg.data_dir) / "emulators.json"
        games = _emulator_games(app)
        if games and _swap_dict(games, moves, "emulator"):
            data = json.loads(emu.read_text(encoding="utf-8-sig"))
            data["games"] = games
            _write_json(emu, data)
        _move_conf(app, moves)
        return moves
    except Exception:  # noqa: BLE001 - a start-up must never fail on this
        log.exception("key migration failed; saved data left as it was")
        return {}


def _move_conf(app, moves: dict) -> None:
    conf = _conf(app)
    if conf is None:
        return
    names = _names(app)
    for sid, name, setting in _conf_lines(app):
        new = moves.get(f"{sid}:{name}")
        if not new or (sid, name) in names:
            continue
        new_name = new.partition(":")[2]
        if "/" in new_name:              # Knulli's per-game keys use the file name only
            new_name = posixpath.basename(new_name)
        old_key, new_key = f'{sid}["{name}"].{setting}', f'{sid}["{new_name}"].{setting}'
        if conf.get(new_key):
            log.info("key migration: %s already set in Knulli's settings; %s kept", new_key, old_key)
            continue
        if conf.set(new_key, conf.get(old_key)) is not False:
            conf.set(old_key, "")
