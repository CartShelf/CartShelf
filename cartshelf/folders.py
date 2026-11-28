"""Custom folders (owner, 2026-11-22): shelves of the user's own, named by them, holding any games from any system
(Steam, Epic, the consoles, the user's own programs). Both builds.

- <data_dir>/folders.json = {"version": 1, "folders": [{"id", "name", "colour": [r, g, b], "games": [game keys]}]},
  saved with safe_fs.replace. A folder only lists keys: a game stays on its own system, so it keeps its own cart or
  disc and starts exactly as from its own shelf. A key whose game is gone (uninstalled, card out) is kept but not
  shown.
- On the Systems page a folder is the shelf "folder-<id>", right after Favorites / Recently Played, in the order
  made, never moved by sorting (sorting.sort_shelves), shown even while empty. Up / Down on a shelf skips folders,
  like Favorites / Recents (owner: "if a user intended to go to one of their folders or recents they will have
  just went there first").
- Made and filled with START > This game > Add to folder (both builds) or "+" > New custom folder (PC: the PC/Lite
  session's pc/custom_menus calls new_folder_page). Renamed / coloured / deleted with START > This folder (on the
  Systems page). Deleting a folder never touches its games.
- The PC's old "program shelves" (pc/custom.py) become folders: `from_program_shelf` (called by the PC/Lite
  session's migration) makes one with the same name, colour and programs.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

PREFIX = "folder-"
FILE = "folders.json"
COLOURS = [((214, 168, 72), "Manila"), ((70, 90, 150), "Blue"), ((176, 64, 64), "Red"), ((64, 140, 84), "Green"),
           ((128, 80, 170), "Purple"), ((90, 96, 110), "Grey"), ((230, 120, 60), "Orange"), ((220, 110, 160), "Pink")]


def path_for(data_dir) -> Path:
    return Path(data_dir) / FILE


def load(data_dir) -> dict:
    from . import safe_fs
    try:
        data = safe_fs.read_json(path_for(data_dir))
    except FileNotFoundError:
        return {"version": 1, "folders": []}
    except (OSError, ValueError) as exc:
        log.warning("folders.json unreadable, no folders: %s", exc)
        return {"version": 1, "folders": []}
    folders = []
    for f in data.get("folders", []) if isinstance(data, dict) else []:
        try:
            colour = tuple(int(c) for c in f.get("colour", COLOURS[0][0]))[:3]
            folders.append({"id": str(f["id"]), "name": str(f.get("name") or "Folder"),
                            "colour": list(colour) if len(colour) == 3 else list(COLOURS[0][0]),
                            "games": [str(k) for k in f.get("games", []) if k]})
        except (KeyError, TypeError, ValueError):
            continue
    return {"version": 1, "folders": folders}


def save(data_dir, data: dict) -> None:
    from . import safe_fs
    path = path_for(data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        safe_fs.replace(tmp, path)
        safe_fs.save_worked(path)
    except OSError as exc:
        log.error("could not save folders: %s", exc)
        safe_fs.save_failed(path)


def shelf_id(folder_id: str) -> str:
    return PREFIX + folder_id


def is_folder(shelf_id_: str) -> bool:
    return str(shelf_id_).startswith(PREFIX)


def _find(data, folder_id):
    for f in data["folders"]:
        if f["id"] == folder_id:
            return f
    raise KeyError(folder_id)


def new(data_dir, name: str, colour=None, games=()) -> str:
    """A new folder, last in the list; its id."""
    data = load(data_dir)
    taken = {f["id"] for f in data["folders"]}
    n = len(taken) + 1
    while f"f{n}" in taken:
        n += 1
    colour = colour or COLOURS[len(data["folders"]) % len(COLOURS)][0]
    data["folders"].append({"id": f"f{n}", "name": name.strip() or "Folder", "colour": list(colour)[:3],
                            "games": list(dict.fromkeys(games))})
    save(data_dir, data)
    return f"f{n}"


def rename(data_dir, folder_id: str, name: str) -> None:
    data = load(data_dir)
    _find(data, folder_id)["name"] = name.strip() or "Folder"
    save(data_dir, data)


def set_colour(data_dir, folder_id: str, colour) -> None:
    data = load(data_dir)
    _find(data, folder_id)["colour"] = list(colour)[:3]
    save(data_dir, data)


def delete(data_dir, folder_id: str) -> None:
    data = load(data_dir)
    data["folders"] = [f for f in data["folders"] if f["id"] != folder_id]
    save(data_dir, data)


def add(data_dir, folder_id: str, key: str) -> None:
    data = load(data_dir)
    games = _find(data, folder_id)["games"]
    if key not in games:
        games.append(key)
        save(data_dir, data)


def remove(data_dir, folder_id: str, key: str) -> None:
    data = load(data_dir)
    f = _find(data, folder_id)
    if key in f["games"]:
        f["games"].remove(key)
        save(data_dir, data)


def holds(data_dir, folder_id: str, key: str) -> bool:
    try:
        return key in _find(load(data_dir), folder_id)["games"]
    except KeyError:
        return False


def from_program_shelf(data_dir, name: str, colour, keys) -> str:
    """The PC's old program shelf as a folder (same name, colour and programs); for the PC/Lite migration."""
    return new(data_dir, name, colour, keys)


def shelves(data_dir, by_key: dict) -> list:
    """[(shelf id, name, colour, [games present])] in the order made."""
    out = []
    for f in load(data_dir)["folders"]:
        games = [by_key[k] for k in f["games"] if k in by_key]
        out.append((shelf_id(f["id"]), f["name"], tuple(f["colour"]), games))
    return out
