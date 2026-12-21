"""Export lit (3D-look) carts whose spec has a shapes/<media>.py hook: <media>.png + <media>.over.png and only
that shape's carts.json entry (other entries byte-identical). Run from the repo root:

    python -m tools.shellstudio.shapes.export port hucard floppy pcb pico8
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

from .. import lit, render

ROOT = Path(__file__).resolve().parents[3]
SHELLS = ROOT / "assets" / "shells"
CARTS = ROOT / "assets" / "carts"


def export(media: str, dest: Path = CARTS) -> tuple:
    spec = render.load(SHELLS / f"{media}.json")
    png, over, rect = lit.export_lit(spec, dest)
    cj = dest / "carts.json"
    entry = dict(render.json.loads(cj.read_bytes()).get(media, {})) if cj.is_file() else {}
    entry.update(render.carts_entry(spec))
    entry["source"] = entry["source"].replace("; no logos", "; lit in 3D by lit.py; no logos")
    cj.write_bytes(render.merge_carts_json(cj, media, entry))
    return png, over, entry["label"]


def main(argv) -> int:
    pygame.init()
    pygame.display.set_mode((1, 1))
    for media in argv or ["port", "hucard", "floppy", "pcb", "pico8"]:
        png, over, label = export(media)
        print(media, png.name, over.name, label)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
