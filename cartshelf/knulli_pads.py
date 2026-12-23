"""The buttons Knulli already knows (owner, 2026-12-15: "can't we pull the Anbernic controls from the OS below?").

Knulli / Batocera's EmulationStation keeps every controller's buttons in es_input.cfg: the user's own file
(/userdata/system/configs/emulationstation/es_input.cfg, written when someone sets up a pad in ES) and the
system's (/usr/share/emulationstation/es_input.cfg, which ships an entry for each built-in pad, e.g.
"Anbernic RG34XX-SP Controller"; launcher.py relies on the same entries). Each entry:

    <inputConfig type="joystick" deviceName="..." deviceGUID="...">
      <input name="a" type="button" id="1" value="1" />
      <input name="up" type="hat" id="0" value="1" />
      <input name="joystick1up" type="axis" id="1" value="-1" />

ES's names follow the labels printed on the pad (Batocera's SNES layout: "a" is the A button), so they map
straight onto CartShelf's actions. The ids are SDL joystick numbers, the same ones pygame reports, so
"button 3" becomes our signature "b3", hat 0 value 1 "h0:up", axis 1 value -1 "a1:-".

match(guid, name) finds the pad: GUID and name first, then the name, then the GUID only when every entry with it
has the same buttons (Anbernic's built-in pads all share GUID 19000000010000000100000000010000: checked on
"Anbernic RG34XX-SP Controller" and "Anbernic RG35XX-SP Controller", 2026-12-15); the user's file
before the system's. Sticks, L3 and R3 aren't needed (the RG35XX SP's entry has none). When nothing matches (an unknown
pad, a PC) it returns None and Button setup runs as before. Read-only: never writes either file.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from pathlib import Path

log = logging.getLogger("cartshelf")

USER_FILE = Path("/userdata/system/configs/emulationstation/es_input.cfg")
FILES = (USER_FILE,
         Path("/usr/share/emulationstation/es_input.cfg"))

# ES name -> CartShelf action
NAMES = {"up": "up", "down": "down", "left": "left", "right": "right",
         "a": "a", "b": "b", "x": "x", "y": "y",
         "pageup": "l", "pagedown": "r", "l2": "l2", "r2": "r2",
         "select": "select", "start": "start", "hotkey": "menu"}
# needed before a map is used without Button setup
REQUIRED = ("up", "down", "left", "right", "a", "b", "select", "start")
# Pads whose entry in the system's file has X and Y the wrong way round: name -> what it says
# (the pad's own key table: X = 306 = b5, Y = 307 = b6; read on an RG35XX SP, 2026-12-23)
XY_SWAPPED = {"Anbernic RG35XX-SP Controller": {"b6": "x", "b5": "y"}}
HAT = {1: "up", 2: "right", 4: "down", 8: "left"}


def _signature(kind: str, ident: str, value: str) -> str | None:
    try:
        i, v = int(ident), int(value)
    except (TypeError, ValueError):
        return None
    if kind == "button":
        return f"b{i}"
    if kind == "hat":
        return f"h{i}:{HAT[v]}" if v in HAT else None
    if kind == "axis":
        return f"a{i}:{'+' if v > 0 else '-'}" if v else None
    return None


def parse(text: str) -> list:
    """[(guid, name, {signature: action})] for each joystick entry in an es_input.cfg."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        log.warning("es_input.cfg not read: %s", exc)
        return []
    out = []
    for cfg in root.iter("inputConfig"):
        if cfg.get("type") != "joystick":
            continue
        joy_map = {}
        for inp in cfg.iter("input"):
            action = NAMES.get(inp.get("name", ""))
            sig = _signature(inp.get("type", ""), inp.get("id"), inp.get("value"))
            if action and sig and sig not in joy_map:
                joy_map[sig] = action
        out.append(((cfg.get("deviceGUID") or "").lower(), (cfg.get("deviceName") or "").strip(), joy_map))
    return out


def complete(joy_map: dict) -> bool:
    return all(a in joy_map.values() for a in REQUIRED)


def right_xy(name: str, joy_map: dict) -> dict:
    """The map with X and Y as they are printed on the pad, where the system's entry has them the wrong way round. A map that already
    differs from that entry (a corrected file, Button setup) is left as it is."""
    wrong = XY_SWAPPED.get((name or "").strip())
    if not wrong or any(joy_map.get(sig) != action for sig, action in wrong.items()):
        return dict(joy_map)
    a, b = wrong
    return {**joy_map, a: joy_map[b], b: joy_map[a]}


def listed(joysticks) -> bool:
    """The one pad there is one of XY_SWAPPED. (With two, which one the saved map is for isn't known.)"""
    try:
        return len(joysticks) == 1 and (joysticks[0].get_name() or "").strip() in XY_SWAPPED
    except Exception:   # (gone since it was opened)
        return False


def mend(joy_map: dict, joysticks) -> dict | None:
    """A map saved from such an entry by an earlier version, put right; None when there is nothing to do."""
    if not listed(joysticks):
        return None
    now = right_xy(joysticks[0].get_name(), joy_map)
    return now if now != joy_map else None


def match(guid: str, name: str, files=FILES) -> dict | None:
    """The map Knulli has for this pad, or None (then Button setup runs)."""
    guid, name = (guid or "").lower(), (name or "").strip()
    entries = []
    for path in files:
        try:
            found = parse(Path(path).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if Path(path) != USER_FILE:                    # (in the user's own file someone pressed the buttons)
            found = [(g, n, right_xy(n, m)) for g, n, m in found]
        entries += found
    entries = [e for e in entries if complete(e[2])]
    for g, n, joy_map in entries:                      # the very pad: GUID and name
        if guid and g == guid and n == name:
            return dict(joy_map)
    for g, n, joy_map in entries:                      # its name (Anbernic's pads all share one GUID)
        if name and n == name:
            return dict(joy_map)
    same = {tuple(sorted(m.items())) for g, _, m in entries if guid and g == guid}
    if len(same) == 1:                                 # its GUID, only when every entry with it has the same buttons
        return dict(same.pop())
    return None
    return None


def for_pads(joysticks, files=FILES) -> dict | None:
    """The first opened pad Knulli knows: its map, else None."""
    for joy in joysticks:
        try:
            guid, name = joy.get_guid(), joy.get_name()
        except Exception:   # (gone since it was opened)
            continue
        found = match(guid, name, files)
        if found:
            log.info("buttons from Knulli's es_input.cfg for %s", " ".join(str(name).split())[:60])
            return found
    return None
