"""Turn your own console pictures into Systems-page images.

    python tools/import_consoles.py "C:\\path\\to\\Console Images" --skip GBA

For each picture it:
  1. picks the system from the file name (GB, GBC, GBA, GBASP, N64, NDS, PICO8,
     NES, SNES, Genesis, SMS, PS1/PSX, Ports, ...; or use --map NAME=system),
  2. removes a plain or checkerboard background if the picture has no real
     transparency, clearing only background connected to the picture's edges,
     so white screens and buttons inside the console stay. A large patch of
     background sealed inside (a see-through screen in the photo) is painted
     with --screen-colour; tiny ones (inside letters) become transparent, and
     stray specks of JPEG noise are removed,
  3. when a background was removed: cleans the light rim it leaves and smooths
     jagged outlines (--no-clean NAME to skip),
  4. trims empty space, shrinks it to at most 680 x 440 (twice the size shown),
     and with --screen NAME=x,y,w,h repaints a messy screen as clean glass,
  5. saves it as <dest>/<system>.png.

The default destination is the app's assets/consoles folder, so the pictures
travel with CartShelf when you copy it to the SD card. A picture in
<data_dir>/consoles/ on the device still wins over these.
"""
import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from imaging import (close_gaps, cut_light_base, defringe, fit, guess_name, load_clean,  # noqa: E402
                     paint_screen, soften_edges)
from cartshelf.config import PROJECT_ROOT  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402

ALIASES = {
    "gb": "gb", "gameboy": "gb", "dmg": "gb",
    "gbc": "gbc", "gameboycolor": "gbc",
    "gba": "gba", "gbasp": "gba", "gameboyadvance": "gba",
    "nds": "nds", "ds": "nds", "dslite": "nds",
    "n64": "n64", "nintendo64": "n64",
    "nes": "nes", "famicom": "nes", "snes": "snes", "superfamicom": "snes",
    "genesis": "megadrive", "megadrive": "megadrive", "md": "megadrive",
    "sms": "mastersystem", "mastersystem": "mastersystem",
    "ps1": "psx", "psx": "psx", "playstation": "psx",
    "pico8": "pico8", "ports": "ports", "favorites": "favorites", "recents": "recents",
}
MAX_W, MAX_H = 680, 440


def process(path: Path, hole_colour=(152, 164, 120), screen=None, clean=True, shadow_lum=195):
    img, note, _ = load_clean(path, hole_colour)
    if clean and note.startswith("background removed"):
        img, n = defringe(img)
        img, gaps = close_gaps(img)
        img, base = cut_light_base(img, lum_min=shadow_lum)
        img = soften_edges(img)
        note += f", {n} rim pixels cleaned, {gaps} gap pixels filled"
        note += f", floor shadow removed ({base} pixels)" if base else ""
        note += ", edges smoothed"
    img = fit(img, MAX_W, MAX_H)
    if screen:
        img = paint_screen(img, screen)
        note += ", screen repainted"
    return img, note


def main() -> int:
    p = argparse.ArgumentParser(description="Import console pictures for the Systems page")
    p.add_argument("src", help="folder with your console pictures")
    p.add_argument("--dest", default=str(PROJECT_ROOT / "assets" / "consoles"),
                   help="where to save them (default: the app's assets/consoles)")
    p.add_argument("--map", action="append", default=[], metavar="NAME=SYSTEM",
                   help="file name (without extension) to system id, e.g. Mine=gba")
    p.add_argument("--skip", action="append", default=[], metavar="NAME",
                   help="file name (without extension) to leave out")
    p.add_argument("--screen", action="append", default=[], metavar="NAME=x,y,w,h",
                   help="repaint a screen as clean glass, as fractions of the saved picture")
    p.add_argument("--no-clean", action="append", default=[], metavar="NAME",
                   help="skip the rim clean-up and edge smoothing for this picture")
    p.add_argument("--screen-colour", default="152,164,120", metavar="R,G,B",
                   help="colour for see-through screens sealed inside a console (default: LCD green-grey)")
    p.add_argument("--shadow-lum", type=int, default=195, metavar="N",
                   help="how light a floor shadow must be to go (232 keeps light plastic; AI art)")
    args = p.parse_args()
    hole = tuple(int(v) for v in args.screen_colour.split(","))

    pygame.display.init()
    pygame.display.set_mode((1, 1))
    mapping = dict(ALIASES)
    for item in args.map:
        name, _, sid = item.partition("=")
        mapping["".join(ch for ch in name.lower() if ch.isalnum())] = sid
    skip = {s.lower() for s in args.skip}
    valid = set(BY_ID) | {"favorites", "recents"}

    chosen = {}
    for path in sorted(Path(args.src).iterdir()):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            continue
        if path.stem.lower() in skip:
            print(f"skip   {path.name}")
            continue
        sid = guess_name(path.stem, mapping)
        if sid not in valid:
            print(f"??     {path.name}: unknown system; use --map {path.stem}=<system id>")
            continue
        if sid in chosen:
            print(f"clash  {path.name} and {chosen[sid].name} are both {sid}; use --skip on one")
            return 1
        chosen[sid] = path

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    for sid, path in chosen.items():
        screen = next((tuple(float(v) for v in item.partition("=")[2].split(","))
                       for item in args.screen if item.partition("=")[0].lower() == path.stem.lower()), None)
        img, note = process(path, hole, screen, path.stem.lower() not in {n.lower() for n in args.no_clean},
                            args.shadow_lum)
        out = dest / f"{sid}.png"
        pygame.image.save(img, str(out))
        print(f"saved  {path.name} -> {out.name} {img.get_size()}, {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
