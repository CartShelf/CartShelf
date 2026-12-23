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
WORDS = {"UP": "Up", "DOWN": "Down", "LEFT": "Left", "RIGHT": "Right", "NONE": "None"}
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
                        ("camera_dpad", "Turn camera", "turn with", "D-pad"),
                        ("collect_star_bits", "Collect star bits", "", ""))}
HOLD_DEFAULTS = {"galaxy": {"aim_face": "R1", "aim_dpad": "R2", "camera_dpad": "L2", "collect_star_bits": "NONE"}}
HOLD_CHOICES = ("L1", "R1", "L2", "R2")
ROW_CHOICES = {"collect_star_bits": ("NONE", "R1", "R2")}       # (None: pressing its button again)
ALL_CHOICES = HOLD_CHOICES + ("SELECT", "NONE")
# Any other port brings its own hold rows: hold_game "port". CartShelf knows no port by name. Its support file says
#   "hold_rows": [{"key": "a_name", "label": "The row's words", "verb": "aim with", "pointer": "Face buttons",
#                  "choices": ["L1", "R1", "L2", "R2", "SELECT", "NONE"], "default": "L2", "help": "One sentence."}, ...]
# (choices, verb, pointer and help may be left out). It may name the keys under "holds" too, for CartShelf 0.9.18 and older.
# A support file from before "hold_rows" names keys only: these two get plain words, so that build keeps its rows.
PORT = "port"
HOLDS_MAX = 4
OLD_HOLDS = {"cstick_face": {"label": "C-stick", "verb": "steer with", "pointer": "Face buttons", "default": "L2"},
             "dpad_dpad": {"label": "GameCube D-pad", "verb": "on the", "pointer": "D-pad", "default": "SELECT"}}
HOLD_HELP = "Press A, then the button to hold. That button may stop doing its own job in this game."
# On / off rows on the same page that a port brings itself: CartShelf knows no port and no row by name. The port's support file says
#   "toggles": [{"key": "a_name", "label": "The row's words", "help": "One sentence for the line under it."}, ...]
# and gets them back in PORT_FILE as "toggles": {"a_name": true / false}. All off = the port's own controls.
TOGGLES_MAX = 4
ROWS_MAX = 5         # both kinds together (the page's height; the pointer's speed comes under them)
PORT_FILE = "cartshelf-controls.json"
GALAXY_DIR = "smgown"
# galaxy156+: this file next to the program lists the holds that version knows and the slider's range; none = no special rows
SUPPORT_FILE = "cartshelf-controls-support.json"
# the Pointer speed slider: (lowest, highest, step, unit, default). "gptk": PortMaster ports whose pointer moves with the D-pad
# (gptokeyb's dpad_mouse_step, SP 1 scan 2026-12-17; read at the game's next start); "galaxy": pointer_speed in % (read live)
SPEEDS = {"gptk": (1, 15, 1, "", 5), "galaxy": (50, 200, 10, "%", 100)}


def own_folder(system_id: str, path: str) -> str | None:
    """The folder next to a port's launcher that holds its support file, for any port: the launcher names it in a line of its own
    that sets a ..DIR variable (GAMEDIR="/$directory/ports/name", PORT_DIR=name). None when there is none."""
    import re
    if system_id != "ports":
        return None
    try:
        with open(str(path), encoding="utf-8", errors="replace") as f:
            text = f.read(65536)
    except OSError:
        return None
    here = os.path.dirname(str(path))
    for m in re.finditer(r"""^\s*(?:export\s+)?\w*DIR=["']?(?:[^"'\s]*/)?([\w.-]+)/?["']?\s*(?:#.*)?$""", text, re.M | re.I):
        if m.group(1) not in (".", "..") and os.path.isfile(os.path.join(here, m.group(1), SUPPORT_FILE)):
            return m.group(1)
    return None


def toggle_rows(support: dict) -> list:
    """[[key, label, help]] from a support file's "toggles"; anything not in that form is left out."""
    import re
    out = []
    got = support.get("toggles")
    for t in got if isinstance(got, list) else ():
        if not isinstance(t, dict):
            continue
        key, label, words = (t.get(k) if isinstance(t.get(k), str) else "" for k in ("key", "label", "help"))
        label = " ".join(label.split())[:32]
        if re.fullmatch(r"[a-z0-9_]{1,32}", key) and label and key not in [r[0] for r in out]:
            out.append([key, label, " ".join(words.split())[:160]])
    return out[:TOGGLES_MAX]


def _line(t: dict, key: str, most: int) -> str:
    v = t.get(key)
    return " ".join(v.split())[:most] if isinstance(v, str) else ""


def port_holds(support: dict) -> tuple:
    """([[key, label, verb, pointer]], {key: {"choices", "default", "help"}}) from a port's support file."""
    import re
    got = support.get("hold_rows")
    if not isinstance(got, list):
        old = _known(support) or ()
        got = [{"key": k, **v} for k, v in OLD_HOLDS.items() if k in old]
    rows, info = [], {}
    for t in got:
        key = t.get("key") if isinstance(t, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9_]{1,32}", key) or key in info or not _line(t, "label", 24):
            continue
        asked = t.get("choices")
        can = [c for c in ALL_CHOICES if not isinstance(asked, list) or c in asked]
        if len(can) < 2 or len(rows) == HOLDS_MAX:
            continue
        rows.append([key, _line(t, "label", 24), _line(t, "verb", 16), _line(t, "pointer", 16)])
        info[key] = {"choices": can, "default": t.get("default") if t.get("default") in can else can[-1],
                     "help": _line(t, "help", 160) or HOLD_HELP}
    return rows, info


def press_words(info: dict) -> str:
    """The line while a port's hold row waits for its button."""
    can = [words(c) if c not in ("L1", "R1", "L2", "R2", "SELECT") else c for c in info["choices"] if c != "NONE"]
    return ("Press " + (", ".join(can[:-1]) + " or " if can[:-1] else "") + can[-1] + "."
            + (" Its button again: none." if "NONE" in info["choices"] else "") + " Another row's button: the two swap. MENU cancels.")


def choices(key: str, ctl: dict | None = None) -> tuple:
    """The buttons a hold row takes; `ctl` = the tab's data, for a port's own rows."""
    mine = ((ctl or {}).get("hold_info") or {}).get(key)
    return tuple(mine["choices"]) if mine else ROW_CHOICES.get(key, HOLD_CHOICES)


def default_holds(ctl: dict) -> dict:
    """"Reset to default": the hold rows as they come."""
    if isinstance(ctl.get("hold_info"), dict):
        return {k: v["default"] for k, v in ctl["hold_info"].items()}
    return clean_holds(ctl.get("hold_game"), {})


def hold_port(system_id: str, path: str):
    """(rows' game, the port's folder) for our ports that may read cartshelf-controls.json; None for every other game."""
    if system_id != "ports":
        return None
    if is_galaxy(system_id, path):
        return "galaxy", GALAXY_DIR
    return None


def _support(path: str, folder: str = GALAXY_DIR) -> dict | None:
    try:
        with open(os.path.join(os.path.dirname(str(path)), folder, SUPPORT_FILE), encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return None


def _known(support: dict) -> set | None:
    """The holds a support file names (a list, or a dict's keys, under "holds" / "map" / "actions"); None when it names none."""
    for k in ("holds", "map", "actions"):
        v = support.get(k)
        if isinstance(v, (list, dict)):
            return {str(x) for x in v}
    return None


def _speed_range(support: dict) -> tuple | None:
    """The slider (lo, hi, step, unit, default) from a support file: its "pointer_speed" (a dict with min / max / step / default,
    or a list [min, max, step(, default)]); our defaults where it only says it has one; None when it has none."""
    lo, hi, step, unit, default = SPEEDS["galaxy"]
    v = support.get("pointer_speed")
    if v is None:
        return None
    try:
        if isinstance(v, dict):
            lo, hi = int(v.get("min", lo)), int(v.get("max", hi))
            step, default = int(v.get("step", step)), int(v.get("default", default))
        elif isinstance(v, list) and len(v) >= 2:
            lo, hi = int(v[0]), int(v[1])
            step = int(v[2]) if len(v) > 2 else step
            default = int(v[3]) if len(v) > 3 else default
    except (TypeError, ValueError):
        lo, hi, step, unit, default = SPEEDS["galaxy"]
    return (lo, hi, max(1, step), unit, default) if lo < hi else None


def hold_game(system_id: str, path: str) -> str | None:
    """"galaxy" when this is that port and it reads the file (its support file is there); else None (no special
    rows: an older port, or any other game)."""
    got = hold_port(system_id, path)
    if got is None:
        return None
    return got[0] if _support(path, got[1]) is not None else None


def clean_holds(game: str | None, holds, known=None) -> dict:
    if not game:
        return {}
    out = {k: v for k, v in HOLD_DEFAULTS[game].items() if known is None or k in known}
    for k, v in (holds or {}).items() if isinstance(holds, dict) else ():
        if k in out and str(v).upper() in choices(k):
            out[k] = str(v).upper()
    return out


def clean_toggles(rows, toggles) -> dict:
    """{key: on} for the port's on / off rows; off unless it is really True."""
    got = toggles if isinstance(toggles, dict) else {}
    return {r[0]: got.get(r[0]) is True for r in rows}


def port_file(game: str | None, path: str) -> str:
    got = hold_port("ports", path)
    return os.path.join(os.path.dirname(str(path)), got[1], PORT_FILE) if game and got and got[0] == game else ""


def write_port_file(ctl: dict) -> bool:
    """The hold buttons as the port sees them (through the mapping) and the pointer's speed, into the port's file (a new file
    renamed over it: the port never reads half of it). "map" is always written, even empty (the port ignores a file without it)."""
    path, holds = ctl.get("port_file"), ctl.get("holds")
    if not path or not isinstance(holds, dict):
        return False
    mapping = clean(ctl.get("map"))
    data = {"version": 1, "map": {k: ("none" if v == "NONE" else mapping.get(v, v).lower()) for k, v in holds.items()}}
    if ctl.get("speed_kind") == "galaxy" and ctl.get("speed") is not None:
        data["pointer_speed"] = int(ctl["speed"])
    if ctl.get("toggles"):
        data["toggles"] = {k: v is True for k, v in ctl["toggles"].items()}
    try:
        if not os.path.isdir(os.path.dirname(path)):
            return False
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        from .. import safe_fs
        safe_fs.replace(tmp, path)
        return True
    except OSError:
        return False


_STEP = r"^\s*dpad_mouse_step\s*=\s*(\d+)"


def _pointer_on_dpad(text: str) -> bool:
    """gptokeyb: dpad_mouse_step set, the D-pad's ways mapped to mouse_movement_*, or gptokeyb2's one line "dpad = mouse_movement"."""
    import re
    return bool(re.search(_STEP, text, re.M) or re.search(r"^\s*dpad\s*=\s*mouse_movement\s*$", text, re.M)
                or len(re.findall(r"^\s*(up|down|left|right)\s*=\s*mouse_movement_(up|down|left|right)\s*$", text, re.M)) == 4)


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
            return path if _pointer_on_dpad(f.read()) else ""
    except OSError:
        return ""


def gptk_speed(path: str):
    """The D-pad pointer's step (gptokeyb's default 5 when the file doesn't set it); None: not a D-pad pointer file."""
    import re
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return None
    m = re.search(_STEP, text, re.M)
    if m:
        return int(m.group(1))
    return SPEEDS["gptk"][4] if _pointer_on_dpad(text) else None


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
        lo, hi = SPEEDS["gptk"][:2]
        speed = max(lo, min(hi, int(speed)))
        if not os.path.exists(path + ORIG):
            shutil.copyfile(path, path + ORIG)
        with open(path, encoding="utf-8", errors="replace", newline="") as f:
            text = f.read()
        nl = "\r\n" if "\r\n" in text else "\n"
        new = re.sub(r"^(\s*dpad_mouse_step\s*=\s*)\d+", lambda m: m.group(1) + str(speed), text, count=1, flags=re.M)
        if new == text and not re.search(_STEP, text, re.M):
            line = f"dpad_mouse_step = {speed}"
            cfg = re.search(r"^\s*\[config\]\s*$", text, re.M)          # gptokeyb2: under [config]
            if cfg:
                new = text[:cfg.end()] + nl + line + text[cfg.end():]
            elif re.search(r"^\s*\[\w+\]\s*$", text, re.M):              # sections but no [config]: one at the top
                new = "[config]" + nl + line + nl + nl + text
            else:
                new = text + ("" if text.endswith(("\n", "\r")) or not text else nl) + line + nl
        if new != text:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8", newline="") as f:
                f.write(new)
            from .. import safe_fs
        safe_fs.replace(tmp, path)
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
    holds = {str(k): {a: str(b).upper() for a, b in v.items() if str(b).upper() in ALL_CHOICES}
             for k, v in holds.items() if isinstance(v, dict)}
    speeds = {}
    for k, v in (got.get("speeds") or {}).items() if isinstance(got.get("speeds"), dict) else ():
        if isinstance(v, int) and not isinstance(v, bool):
            speeds[str(k)] = v
    toggles = {str(k): {a: True for a, on in v.items() if on is True} for k, v in
               (got.get("toggles") or {}).items() if isinstance(v, dict)} if isinstance(got.get("toggles"), dict) else {}
    toggles = {k: v for k, v in toggles.items() if v}
    return {**({"holds": {k: v for k, v in holds.items() if v}} if any(holds.values()) else {}),
            **({"speeds": speeds} if speeds else {}), **({"toggles": toggles} if toggles else {}), "games": {str(k): clean(v) for k, v in (got.get("games") or {}).items() if clean(v)},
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
    if store.get("speeds"):
        data["speeds"] = dict(store["speeds"])
    toggles = {k: v for k, v in (store.get("toggles") or {}).items() if v}
    if toggles:
        data["toggles"] = toggles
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
        support = _support(path, hold_port(system_id, path)[1]) or {}
        known = _known(support)
        rows = [list(r) for r in HOLD_ROWS[game] if known is None or r[0] in known]
        out.update(hold_game=game, holds=clean_holds(game, store.get("holds", {}).get(key), {r[0] for r in rows}),
                   port_file=port_file(game, path), hold_rows=rows)
        rng = _speed_range(support)
        if rng:
            lo, hi, step, unit, default = rng
            now = store.get("speeds", {}).get(key, default)
            now = max(lo, min(hi, lo + round((now - lo) / step) * step))
            out.update(speed=now, speed_default=default, speed_kind="galaxy", speed_range=[lo, hi, step, unit])
        return out
    folder = own_folder(system_id, path) if hold_port(system_id, path) is None else None
    support = (_support(path, folder) or {}) if folder else {}
    rows, info = port_holds(support)
    toggles = toggle_rows(support)[:ROWS_MAX - len(rows)]
    if rows:
        saved = store.get("holds", {}).get(key) or {}
        out.update(hold_game=PORT, hold_rows=rows, hold_info=info,
                   holds={k: saved[k] if saved.get(k) in v["choices"] else v["default"] for k, v in info.items()})
    if toggles:
        out.update(toggle_rows=toggles, toggles=clean_toggles(toggles, store.get("toggles", {}).get(key)))
    if rows or toggles:
        out.setdefault("holds", {})
        out["port_file"] = os.path.join(os.path.dirname(str(path)), folder, PORT_FILE)
    gptk = gptk_of(path) if system_id == "ports" else ""
    if gptk:
        now = gptk_speed(gptk)
        orig = gptk_speed(gptk + ORIG) if os.path.exists(gptk + ORIG) else now
        if now is not None:
            lo, hi, step, unit, _ = SPEEDS["gptk"]
            out.update(speed=max(lo, min(hi, now)), speed_default=orig, gptk=gptk, speed_kind="gptk",
                       speed_range=[lo, hi, step, unit])
    return out


def write_changes(ingame_dir: str, ctl: dict) -> None:
    """The watcher: the tab's latest mapping and scope for this game (CartShelf saves it later; the last one wins)."""
    path = os.path.join(ingame_dir, CHANGES)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"key": ctl.get("key", ""), "system": ctl.get("system", ""), "scope": ctl.get("scope", "game"),
                   "map": clean(ctl.get("map")),
                   **({"holds": ctl["holds"]} if isinstance(ctl.get("holds"), dict) else {}),
                   **({"toggles": ctl["toggles"]} if isinstance(ctl.get("toggles"), dict) else {}),
                   **({"speed": ctl.get("speed"), "speed_default": ctl.get("speed_default"),
                       "speed_kind": ctl.get("speed_kind"), "gptk": ctl.get("gptk", "")}
                      if ctl.get("speed") is not None else {})}, f)
    from .. import safe_fs
    safe_fs.replace(tmp, path)


def apply(store: dict, key: str, system_id: str, scope: str, mapping: dict) -> dict:
    """The tab's result into the store: "game" keeps it on the game; "system" puts it on the system and the game follows it."""
    holds = {k: v for k, v in (store.get("holds") or {}).items() if v}
    store = {"games": dict(store.get("games", {})), "systems": dict(store.get("systems", {})), **({"holds": holds} if holds else {}),
             **({"speeds": dict(store["speeds"])} if store.get("speeds") else {}),
             **({"toggles": dict(store["toggles"])} if store.get("toggles") else {})}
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
        holds = {k: str(v).upper() for k, v in ch["holds"].items() if str(v).upper() in ALL_CHOICES}
        store.setdefault("holds", {})[key] = holds
    if isinstance(ch.get("toggles"), dict):
        store.setdefault("toggles", {})[key] = {str(k): True for k, on in ch["toggles"].items() if on is True}   # (off = not kept)
    if ch.get("speed_kind") == "galaxy" and isinstance(ch.get("speed"), int):
        speeds = store.setdefault("speeds", {})
        if ch["speed"] == ch.get("speed_default"):
            speeds.pop(key, None)
        else:
            speeds[key] = ch["speed"]
    save(data_dir, store)
    gptk = ch.get("gptk") if ch.get("speed_kind") == "gptk" else ""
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
    """A hold row's chip: (the words on it, its state as chip_state's)."""
    holds = view_ctl.get("holds") or {}
    now = holds.get(key, "")
    chosen = view_ctl.get("sel") == "hold:" + key
    if chosen and view_ctl.get("capture"):
        return words(now), "q"
    mine = (view_ctl.get("hold_info") or {}).get(key)
    default = mine["default"] if mine else next((d[key] for d in HOLD_DEFAULTS.values() if key in d), now)
    changed = now != default
    return words(now), ("rs" if changed and chosen else "r" if changed else "s" if chosen else "n")
