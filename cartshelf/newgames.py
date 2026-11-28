"""New games (owner, 2026-11-22, item 9): which games the library had never seen before.

<data_dir>/known_games.json = every game key a scan has seen ({"version": 1, "keys": [...]}); it is written only when
the library changes, never per frame or per launch. The first time (no file yet) every game is recorded and NOTHING
counts as new, so an existing library never floods the New Games shelf. After that, a key the file doesn't hold is
new: App puts it on state.new_games (newest first) and it stays there until the game is played (owner: no expiry).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import safe_fs

log = logging.getLogger(__name__)

FILE = "known_games.json"


def path_for(data_dir) -> Path:
    return Path(data_dir) / FILE


def load(data_dir):
    """The known keys (a set), or None when there is no file yet (or it can't be read: then start over)."""
    try:
        data = safe_fs.read_json(path_for(data_dir))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("known_games.json unreadable, starting over (nothing counts as new): %s", exc)
        return None
    keys = data.get("keys") if isinstance(data, dict) else None
    return {str(k) for k in keys} if isinstance(keys, list) else None


def save(data_dir, keys) -> None:
    path = path_for(data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "keys": sorted(keys)}), encoding="utf-8")
        safe_fs.replace(tmp, path)
    except OSError as exc:
        log.warning("known_games.json not saved: %s", exc)


def update(data_dir, keys) -> list:
    """Record the library's `keys`; returns the ones never seen before (sorted), [] the first time. Games that
    left the library stay known (a card taken out and put back isn't "new")."""
    keys = set(keys)
    known = load(data_dir)
    if known is None:
        save(data_dir, keys)
        return []
    added = sorted(keys - known)
    if added:
        save(data_dir, known | keys)
    return added


def rename(data_dir, moves: dict) -> None:
    """key_migrate: a game whose key changed (.7z -> .chd) is known under its new key instead (so it isn't "new",
    and the old key isn't looked at again)."""
    known = load(data_dir)
    if known is None or not moves:
        return
    changed = False
    for old, new in moves.items():
        if old in known:
            known.discard(old)
            known.add(new)
            changed = True
    if changed:
        save(data_dir, known)
