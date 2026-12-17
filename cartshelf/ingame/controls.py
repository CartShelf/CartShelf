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


# -- the page under the drawing: hold modes and the pointer's speed (owner 2026-12-17, mock-ups G3 / G4) --------------------------
# Only HELD modes get rows (hold a button: the others do something else); plain moves are on the drawing. The port reads them from
# its cartshelf-controls.json (Galaxy thread's spec): {"version": 1, "map": {action: button the PORT sees}} -- the port sees the
# buttons after our layer, so a hold on the case's L1 with L1 acting as R1 is written "r1". Polled once a second by the port.
HOLD_ROWS = {"galaxy": (("aim_face", "Aim while running", "aim with", "Face buttons"),
                        ("aim_dpad", "Aim standing still", "aim with", "D-pad"),
                        ("camera_dpad", "Turn camera", "turn with", "D-pad"))}
HOLD_DEFAULTS = {"galaxy": {"aim_face": "R1", "aim_dpad": "R2", "camera_dpad": "L2"}}
HOLD_CHOICES = ("L1", "R1", "L2", "R2")
PORT_FILE = "cartshelf-controls.json"
GALAXY_DIR = "smgown"
# Galaxy 154+ reads the file; how CartShelf tells (a version file?) is asked of the Galaxy thread: until then no hold rows.
GALAXY_READS = None
# PortMaster ports whose pointer moves with the D-pad (gptokeyb's dpad_mouse_step in their .gptk; SP 1 scan 2026-12-17)
SPEED_RANGE = (1, 15)


def hold_game(system_id: str, path: str) -> str | None:
    """"galaxy" when this is our Galaxy port and it reads the file; else None (no hold rows)."""
    if not is_galaxy(system_id, path) or GALAXY_READS is None:
        return None
    return "galaxy" if os.path.exists(os.path.join(os.path.dirname(str(path)), GALAXY_DIR, GALAXY_READS)) else None


def clean_holds(game: str | None, holds) -> dict:
    if not game:
        return {}
    out = dict(HOLD_DEFAULTS[game])
    for k, v in (holds or {}).items() if isinstance(holds, dict) else ():
        if k in out and str(v).upper() in HOLD_CHOICES:
            out[k] = str(v).upper()
    return out


def port_file(game: str | None, path: str) -> str:
    return os.path.join(os.path.dirname(str(path)), GALAXY_DIR, PORT_FILE) if game == "galaxy" else ""


def write_port_file(ctl: dict) -> bool:
    """The hold buttons, as the port sees them (through the mapping), into the port's file (new file renamed over: the port never
    reads half of it). Only buttons that changed from the port's defaults are written; none changed: the file goes."""
    path, holds = ctl.get("port_file"), ctl.get("holds")
    if not path or not isinstance(holds, dict):
        return False
    mapping = clean(ctl.get("map"))
    seen = {k: mapping.get(v, v).lower() for k, v in holds.items()}
    try:
        if not os.path.isdir(os.path.dirname(path)):
            return False
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "map": seen}, f)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def gptk_of(script: str) -> str:
    """A port's .gptk (gptokeyb's controls), read from its launcher: "" when there is none or its pointer isn't on the D-pad."""
    import re
    try:
        with open(script, encoding="utf-8", errors="replace") as f:
            text = f.read(65536)
    except OSError:
        return ""
    gd = re.search(r'^\s*GAMEDIR="?([^"\n]+)"?', text, re.M)
    gp = re.search(r'([\w${}./-]*\.gptk)\b', text)
    if not gd or not gp:
        return ""
    sub = gd.group(1).split("ports/", 1)[-1].strip("/")
    path = os.path.join(os.path.dirname(script), sub, os.path.basename(gp.group(1)))
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return path if re.search(r"^\s*dpad_mouse_step\s*=", f.read(), re.M) else ""
    except OSError:
        return ""


def gptk_speed(path: str):
    import re
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.search(r"^\s*dpad_mouse_step\s*=\s*(\d+)", f.read(), re.M)
        return int(m.group(1)) if m else None
    except (OSError, ValueError):
        return None


ORIG = ".cartshelf-orig"


def set_gptk_speed(path: str, speed) -> bool:
    """CartShelf, after the game: the pointer speed into the port's .gptk (its first copy kept as <file>.cartshelf-orig; None =
    put the original back). Takes effect at the game's next start (gptokeyb reads it once)."""
    import re
    import shutil
    try:
        if speed is None:
            if os.path.exists(path + ORIG):
                shutil.copyfile(path + ORIG, path)
            return True
        lo, hi = SPEED_RANGE
        speed = max(lo, min(hi, int(speed)))
        if not os.path.exists(path + ORIG):
            shutil.copyfile(path, path + ORIG)
        with open(path, encoding="utf-8", errors="replace", newline="") as f:
            text = f.read()
        new = re.sub(r"^(\s*dpad_mouse_step\s*=\s*)\d+", lambda m: m.group(1) + str(speed), text, count=1, flags=re.M)
        if new != text:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8", newline="") as f:
                f.write(new)
            os.replace(tmp, path)
        return True
    except (OSError, ValueError):
        return False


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
    holds = got.get("holds") if isinstance(got.get("holds"), dict) else {}
    holds = {str(k): {a: str(b).upper() for a, b in v.items() if str(b).upper() in HOLD_CHOICES}
             for k, v in holds.items() if isinstance(v, dict)}
    return {**({"holds": {k: v for k, v in holds.items() if v}} if any(holds.values()) else {}), "games": {str(k): clean(v) for k, v in (got.get("games") or {}).items() if clean(v)},
            "systems": {str(k): clean(v) for k, v in (got.get("systems") or {}).items() if clean(v)}}


def save(data_dir, store: dict) -> None:
    from .. import safe_fs
    path = os.path.join(str(data_dir), FILE)
    tmp = path + ".tmp"
    data = {"games": {k: v for k, v in store.get("games", {}).items() if v},
            "systems": {k: v for k, v in store.get("systems", {}).items() if v}}
    holds = {k: v for k, v in store.get("holds", {}).items() if v}
    if holds:
        data["holds"] = holds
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
    store = load(data_dir)
    mapping, scope = resolve(store, key, system_id)
    out = {"own": False, "map": mapping, "scope": scope, "key": key, "system": system_id, "system_name": system_name}
    game = hold_game(system_id, path)
    if game:
        out.update(hold_game=game, holds=clean_holds(game, store.get("holds", {}).get(key)), port_file=port_file(game, path),
                   hold_rows=[list(r) for r in HOLD_ROWS[game]])
    gptk = gptk_of(path) if system_id == "ports" else ""
    if gptk:
        now = gptk_speed(gptk)
        orig = gptk_speed(gptk + ORIG) if os.path.exists(gptk + ORIG) else now
        if now is not None:
            out.update(speed=now, speed_default=orig, gptk=gptk)
    return out


def write_changes(ingame_dir: str, ctl: dict) -> None:
    """The watcher: the tab's latest mapping and scope for this game (CartShelf saves it later; the last one wins)."""
    path = os.path.join(ingame_dir, CHANGES)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"key": ctl.get("key", ""), "system": ctl.get("system", ""), "scope": ctl.get("scope", "game"),
                   "map": clean(ctl.get("map")),
                   **({"holds": ctl["holds"]} if isinstance(ctl.get("holds"), dict) else {}),
                   **({"speed": ctl.get("speed"), "speed_default": ctl.get("speed_default"), "gptk": ctl["gptk"]}
                      if ctl.get("gptk") else {})}, f)
    os.replace(tmp, path)


def apply(store: dict, key: str, system_id: str, scope: str, mapping: dict) -> dict:
    """The tab's result into the store: "game" keeps it on the game; "system" puts it on the system and the game follows it."""
    holds = {k: v for k, v in (store.get("holds") or {}).items() if v}
    store = {"games": dict(store.get("games", {})), "systems": dict(store.get("systems", {})), **({"holds": holds} if holds else {})}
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
    key = str(ch["key"])
    store = apply(load(data_dir), key, str(ch.get("system", "")), str(ch.get("scope", "game")), ch.get("map") or {})
    if isinstance(ch.get("holds"), dict):
        holds = {k: str(v).upper() for k, v in ch["holds"].items() if str(v).upper() in HOLD_CHOICES}
        store.setdefault("holds", {})[key] = holds
    save(data_dir, store)
    gptk = ch.get("gptk")
    if gptk and str(gptk).endswith(".gptk") and os.path.isfile(gptk):     # (only a port's own .gptk, as for_game found it)
        sp = ch.get("speed")
        set_gptk_speed(gptk, None if sp is None or sp == ch.get("speed_default") else sp)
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


def hold_state(view_ctl: dict, key: str) -> tuple:
    """A hold row's chip: (the button held, its state as chip_state's)."""
    holds = view_ctl.get("holds") or {}
    now = holds.get(key, "")
    chosen = view_ctl.get("sel") == "hold:" + key
    if chosen and view_ctl.get("capture"):
        return now, "q"
    default = next((d[key] for d in HOLD_DEFAULTS.values() if key in d), now)
    changed = now != default
    return now, ("rs" if changed and chosen else "r" if changed else "s" if chosen else "n")
