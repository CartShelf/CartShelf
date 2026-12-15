"""Which Steam game is this port? (2026-12-01, owner: "I want it to work with ports from portmaster".)

Tried in order; the first sure answer wins and the Helper row says how it was found:
  1. "saved"  the user's own pick, kept in the port's achievements.json ("steam_appid")
  2. "known"  CartShelf's own ports (port_achievements.PORTS)
  3. "store"  PortMaster's port.json store link (v4: attr.store[].gameurl ".../app/250900/...")
  4. "name"   the port's title equals exactly one of the user's Steam games (installed ones and every game Steam keeps
              an achievement list for on this PC: steamstats.game_names)
  5. "likely" close names (no subtitle / no "The" / roman numbers): shown for a click, never used on its own
Ports whose game isn't among the user's Steam games aren't listed: there is nothing to import.
Ports are only READ (owner: "never change other people's ports").
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from cartshelf import port_achievements as pa

from .sgdb import plain

APP = re.compile(r"store\.steampowered\.com/app/(\d+)")


def _port_json(folder: Path) -> dict:
    try:
        data = json.loads((folder / "port.json").read_text(encoding="utf-8-sig", errors="replace"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def store_appid(folder) -> int | None:
    attr = _port_json(Path(folder)).get("attr")
    stores = attr.get("store") if isinstance(attr, dict) else None
    for s in stores if isinstance(stores, list) else ():
        m = APP.search(str(s.get("gameurl", ""))) if isinstance(s, dict) else None
        if m:
            return int(m.group(1))
    return None


def title(folder, script: str = "") -> str:
    """port.json attr.title, else gameinfo.xml's <name> for the script, else the script's name."""
    folder = Path(folder)
    attr = _port_json(folder).get("attr")
    if isinstance(attr, dict) and isinstance(attr.get("title"), str) and attr["title"].strip():
        return attr["title"].strip()
    try:
        root = ET.parse(folder / "gameinfo.xml").getroot()
        for g in root.iter("game"):
            path, name = g.findtext("path") or "", g.findtext("name") or ""
            if name.strip() and (not script or path.endswith(script)):
                return name.strip()
    except (OSError, ET.ParseError):
        pass
    return Path(script).stem if script else folder.name


def scripts(folder) -> list:
    """The launcher scripts port.json names (items ending in .sh)."""
    items = _port_json(Path(folder)).get("items")
    return [i for i in items if isinstance(i, str) and i.endswith(".sh")] if isinstance(items, list) else []


def loose(name: str) -> str:
    """For "likely": no "(PC)" style tags, no subtitle after ":" or " - ", no leading "The"."""
    s = re.sub(r"\([^)]*\)", " ", name)
    s = re.split(r":| - ", s)[0]
    s = re.sub(r"^\s*the\s+", "", s, flags=re.I)
    return plain(s)


def match(folder, script: str, names: dict) -> tuple:
    """(appid or None, how, candidates). `names` = {appid (str or int): Steam name} of the user's games."""
    folder = Path(folder)
    saved = pa.load(folder / pa.FILE).get("steam_appid")
    if isinstance(saved, int) and saved > 0:
        return saved, "saved", []
    known = pa.PORTS.get(script)
    if known:
        return known["steam_appid"], "known", []
    sid = store_appid(folder)
    if sid:
        return sid, "store", []
    want = title(folder, script)
    exact = [int(a) for a, n in names.items() if plain(n) == plain(want)]
    if len(exact) == 1:
        return exact[0], "name", []
    close = exact or [int(a) for a, n in names.items() if loose(n) and loose(n) == loose(want)]
    return None, ("likely" if close else ""), sorted(close)


def list_ports(card_root) -> list:
    """Every port on the card: [{"script", "folder" (Path), "title"}]. Our own ports by PORTS (they may have no
    port.json), PortMaster's by the port.json in each port folder."""
    ports_dir = Path(card_root, "roms", "ports")
    out, seen = [], set()
    for script, p in pa.PORTS.items():
        folder = ports_dir / p["folder"]
        if folder.is_dir():
            out.append({"script": script, "folder": folder, "title": Path(script).stem})
            seen.add(p["folder"])
    try:
        folders = sorted(d for d in ports_dir.iterdir() if d.is_dir())
    except OSError:
        folders = []
    for d in folders:
        if d.name in seen or not (d / "port.json").is_file():
            continue
        sh = scripts(d)
        out.append({"script": sh[0] if sh else "", "folder": d, "title": title(d, sh[0] if sh else "")})
    return out
