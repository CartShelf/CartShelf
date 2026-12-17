"""The button mapper's settings (owner 2026-12-17, mock-up A5): which button acts as which, for one game or for every game of a
system. Plain data, no pygame (the watcher reads it).

<data>/controls.json (CartShelf's, written only by CartShelf):
    {"games": {game key: {"A": "B", ...}}, "systems": {system id: {...}}}
A game's own mapping wins over its system's; none = the buttons as they are. Only the buttons a user changed are kept.

In the game: CartShelf puts what the watcher needs in game.json ("controls", `for_game`); the watcher never writes controls.json:
its changes go to <data>/ingame/controls-changes.json and CartShelf saves them when it is back (`apply_changes`), as the other
in-game changes (extras.apply_changes).

Melee (our own port with its own Controls page) keeps its own controls: no layer, the tab says so (owner 2026-12-17). Galaxy has no
controls page of its own (Galaxy thread, 2026-12-17): its plain moves go through the layer like any game; its hold modes get their
own rows later, read by our port from a CartShelf file (owner: only when started from CartShelf; mock-up G2).
"""
from __future__ import annotations

import json
import os

FILE = "controls.json"
CHANGES = "controls-changes.json"
# the buttons on the drawing, in the order the cursor walks them (mock-up A5: left column, right column, the foot)
BUTTONS = ("L1", "L2", "D-pad", "R1", "R2", "X", "Y", "A", "B", "SELECT", "START")
# what a button can be set to: the buttons above (D-pad as its four ways) and the D-pad's ways
TARGETS = ("A", "B", "X", "Y", "L1", "R1", "L2", "R2", "SELECT", "START", "UP", "DOWN", "LEFT", "RIGHT")
WORDS = {"UP": "Up", "DOWN": "Down", "LEFT": "Left", "RIGHT": "Right"}
# ports with their own Controls page (the start of the port's script name, lower case)
OWN = ("melee",)
GALAXY = ("smg", "super mario galaxy", "galaxy")


def words(name: str) -> str:
    """What a chip shows."""
    return WORDS.get(name, name)


def own_controls(system_id: str, path: str) -> bool:
    if system_id != "ports":
        return False
    stem = os.path.splitext(os.path.basename(str(path or "")))[0].lower()
    return any(stem.startswith(o) for o in OWN)


def is_galaxy(system_id: str, path: str) -> bool:
    stem = os.path.splitext(os.path.basename(str(path or "")))[0].lower()
    return system_id == "ports" and any(stem.startswith(g) for g in GALAXY)


def clean(mapping) -> dict:
    """Only real changes of known buttons (a button set to itself is no change). (L2 = 314, R2 = 315 on the SP.)"""
    out = {}
    for src, dst in (mapping or {}).items() if isinstance(mapping, dict) else ():
        src, dst = str(src).upper(), str(dst).upper()
        if src in ("L1", "R1", "L2", "R2", "A", "B", "X", "Y", "SELECT", "START") and dst in TARGETS and src != dst:
            out[src] = dst
    return out


def load(data_dir) -> dict:
    try:
        with open(os.path.join(str(data_dir), FILE), encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        got = {}
    got = got if isinstance(got, dict) else {}
    return {"games": {str(k): clean(v) for k, v in (got.get("games") or {}).items() if clean(v)},
            "systems": {str(k): clean(v) for k, v in (got.get("systems") or {}).items() if clean(v)}}


def save(data_dir, store: dict) -> None:
    from .. import safe_fs
    path = os.path.join(str(data_dir), FILE)
    tmp = path + ".tmp"
    data = {"games": {k: v for k, v in store.get("games", {}).items() if v},
            "systems": {k: v for k, v in store.get("systems", {}).items() if v}}
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    safe_fs.replace(tmp, path)


def resolve(store: dict, key: str, system_id: str) -> tuple:
    """(mapping, scope): the game's own ("game"), else its system's ("system"); scope "game" when there is neither."""
    if key in store.get("games", {}):
        return dict(store["games"][key]), "game"
    if system_id in store.get("systems", {}):
        return dict(store["systems"][system_id]), "system"
    return {}, "game"


def for_game(data_dir, key: str, system_id: str, system_name: str, path: str) -> dict:
    """game.json's "controls": what the watcher and its tab need."""
    if own_controls(system_id, path):
        return {"own": True}
    mapping, scope = resolve(load(data_dir), key, system_id)
    return {"own": False, "map": mapping, "scope": scope, "key": key, "system": system_id, "system_name": system_name}


def write_changes(ingame_dir: str, ctl: dict) -> None:
    """The watcher: the tab's latest mapping and scope for this game (CartShelf saves it later; the last one wins)."""
    path = os.path.join(ingame_dir, CHANGES)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"key": ctl.get("key", ""), "system": ctl.get("system", ""), "scope": ctl.get("scope", "game"),
                   "map": clean(ctl.get("map"))}, f)
    os.replace(tmp, path)


def apply(store: dict, key: str, system_id: str, scope: str, mapping: dict) -> dict:
    """The tab's result into the store: "game" keeps it on the game; "system" puts it on the system and the game follows it."""
    store = {"games": dict(store.get("games", {})), "systems": dict(store.get("systems", {}))}
    mapping = clean(mapping)
    if scope == "system" and system_id:
        store["games"].pop(key, None)
        store["systems"][system_id] = mapping
    else:
        store["games"][key] = mapping
    for part in ("games", "systems"):
        store[part] = {k: v for k, v in store[part].items() if v}
    return store


def apply_changes(data_dir) -> bool:
    """CartShelf, back after a game: the tab's change saved into controls.json, once (the file goes). True when one was saved."""
    from . import kit
    path = os.path.join(str(kit.folder(data_dir)), CHANGES)
    try:
        with open(path, encoding="utf-8") as f:
            ch = json.load(f)
    except (OSError, ValueError):
        return False
    try:
        os.unlink(path)
    except OSError:
        pass
    if not isinstance(ch, dict) or not ch.get("key"):
        return False
    store = apply(load(data_dir), str(ch["key"]), str(ch.get("system", "")), str(ch.get("scope", "game")), ch.get("map") or {})
    save(data_dir, store)
    return True


def chip_state(view_ctl: dict, name: str) -> tuple:
    """(the words on `name`'s chip, its state: n / s chosen / r changed / rs both / q waiting for a press) from the tab's view."""
    m = view_ctl.get("map") or {}
    now = m.get(name, name) if name != "D-pad" else "D-pad"
    chosen = view_ctl.get("sel") == name
    if chosen and view_ctl.get("capture"):
        return words(now), "q"
    changed = now != name
    return words(now), ("rs" if changed and chosen else "r" if changed else "s" if chosen else "n")
