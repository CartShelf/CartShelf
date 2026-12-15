"""Console icons for the Systems page, drawn in code from assets/console_shells/<name>.json.

`export_consoles` renders every spec straight at its final size (no photo, no upscaling): the longer side
fits max_w and the height fits max_h, transparent outside the console. Files are named by RetroShelf's
system ids (cartshelf/systems.py), so a spec's own name never leaks into the app.
  Every build shows "RetroShelf" only (owner, 2026-11-22); brand words are refused by render.wording_lines.
"""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path

import pygame

from . import render

ROOT = Path(__file__).resolve().parents[2]
SPECS = ROOT / "assets" / "console_shells"
PRIVATE_DEST = ROOT / "assets" / "consoles_drawn"

# RetroShelf system id -> console spec name (assets/console_shells/<name>.json)
CONSOLE_IDS = {
    "nes": "nes", "snes": "snes", "megadrive": "md", "mastersystem": "sms", "gb": "gb", "gbc": "gbc",
    "gba": "gba", "nds": "nds", "n64": "n64", "psx": "psx", "pcengine": "pcengine", "pcenginecd": "pcenginecd",
    "dreamcast": "dreamcast", "psp": "psp", "c64": "c64", "pico8": "pico8", "ports": "ports",
    # PC build's emulator systems (systems.PC_EMU_SYSTEMS)
    "ps2": "ps2", "gc": "gc", "xbox": "xbox", "wii": "wii", "wiiu": "wiiu", "switch": "switch",
    "ps3": "ps3", "n3ds": "n3ds",
    # stand-ins (owner OK 2026-11-22) until the photos arrive
    "gamegear": "gamegear", "segacd": "segacd",
    # drawn in code (owner's pick, 2026-11-30)
    "atari2600": "atari2600", "atari7800": "atari7800", "neogeo": "neogeo",
    "sega32x": "sega32x", "ngpc": "ngpc", "lynx": "lynx", "wswanc": "wswanc", "virtualboy": "virtualboy", "saturn": "saturn",
    "dos": "dos", "scummvm": "scummvm",       # owner OK 2026-12-01
}


def fitted(spec: dict, max_w: int, max_h: int) -> dict:
    """A copy of the spec whose px_per_mm makes it fit max_w x max_h (the longer side touching)."""
    spec = copy.deepcopy(spec)
    w, h = spec["size_mm"]
    spec["px_per_mm"] = min(max_w / w, max_h / h)
    return spec


def render_console(system_id: str, max_w: int = 680, max_h: int = 440, mode: str = "on") -> pygame.Surface:
    spec = fitted(render.load(SPECS / f"{CONSOLE_IDS[system_id]}.json"), max_w, max_h)
    old = render.WORDING
    try:
        render.WORDING = mode
        return render.render(spec)
    finally:
        render.WORDING = old


def export_consoles(dest: Path | None = None, max_w: int = 680, max_h: int = 440,
                    only=None) -> list[tuple[Path, str]]:
    """Write <dest>/<system id>.png for every console (or `only`); returns (path, sha256) pairs."""
    dest = Path(dest or PRIVATE_DEST)
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for sid in (only or CONSOLE_IDS):
        img = render_console(sid, max_w, max_h)
        path = dest / f"{sid}.png"
        pygame.image.save(img, str(path))
        out.append((path, hashlib.sha256(path.read_bytes()).hexdigest()))
    return out
