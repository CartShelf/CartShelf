"""What the poster picker fetches for a game (owner 2026-12-22: front box art and official background art only; no screenshots,
title screens, logos, backs, 3D boxes, carts or made-up banners) and what each picture is called on screen.

A fetched picture's file is <type>[~@<system>][~<region>][~<number>].png: the type is ScreenScraper's own media code, the system is
there for a port (its console or PC version), the region ScreenScraper's short code, the number (2, 3 ...) one more like it."""
from __future__ import annotations

NAMES = {"box-2D": "Box art", "fanart": "Background",      # type -> its name on screen, in the order shown
         "sgdb-grid": "Fan-made poster", "sgdb-square": "Fan-made square poster", "sgdb-wide": "Fan-made wide poster",
         "sgdb-hero": "Fan-made background"}
FETCHED = ("box-2D", "fanart")                             # ScreenScraper's; the fan-made ones come from sgdb_art.py
FAN_MADE = ("sgdb-grid", "sgdb-square", "sgdb-wide", "sgdb-hero")
PC = "pc"                                                  # ScreenScraper's PC (Windows) games: no shelf of ours, only a label here
SYSTEM_NAMES = {PC: "PC", "switch": "Switch", "gc": "GameCube", "psx": "PS1"}   # (others: their short name, systems.py)
REGIONS = {"us": "USA", "eu": "Europe", "uk": "UK", "jp": "Japan", "fr": "France", "de": "Germany", "sp": "Spain", "it": "Italy",
           "br": "Brazil", "au": "Australia", "kr": "Korea", "cn": "China", "tw": "Taiwan", "asi": "Asia", "ame": "Americas",
           "ca": "Canada", "nl": "Netherlands"}            # ("wor" world and "ss" ScreenScraper's own say nothing: no word)


def stem(kind: str, region: str = "", number: int = 1, system: str = "") -> str:
    """The file name (no extension) of a fetched picture."""
    return (kind + (f"~@{system}" if system else "") + (f"~{region}" if region in REGIONS else "")
            + (f"~{number}" if number > 1 else ""))


def base(name: str) -> str:
    """The type in a fetched picture's file name."""
    return name.split("~", 1)[0]


def _system_name(system: str) -> str:
    if system in SYSTEM_NAMES:
        return SYSTEM_NAMES[system]
    from .systems import PC_EMU_SYSTEMS, SYSTEMS
    return next((s.short for s in SYSTEMS + PC_EMU_SYSTEMS if s.id == system), system)


def label(name: str, names: dict = NAMES) -> str:
    """"box-2D~jp" -> "Box art, Japan"; "fanart~@pc~2" -> "Background, PC 2"."""
    kind, *rest = name.split("~")
    out = names.get(kind, "Art")
    for part in rest:
        if part.startswith("@"):
            out += f", {_system_name(part[1:])}"
        elif part in REGIONS:
            out += f", {REGIONS[part]}"
        elif part.isdigit():
            out += f" {part}"
    return out


def order(name: str) -> tuple:
    """Box art first, then backgrounds; within a type the regions in REGIONS' order."""
    kind, *rest = name.split("~")
    regions = tuple(REGIONS)
    region = next((regions.index(p) for p in rest if p in REGIONS), -1)
    number = next((int(p) for p in rest if p.isdigit()), 1)
    return (tuple(NAMES).index(kind) if kind in NAMES else len(NAMES), region, number, name)
