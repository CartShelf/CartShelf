"""Turn your own cartridge pictures into the carts on the shelf.

    python tools/import_carts.py "C:\\path\\to\\Cartridge Images"

One picture per system: a straight-on cart (PS1: a disc or case, Ports: a game
box). Each game's label art is then printed into the cart's label area. For
each picture this:
  1. picks the shape from the file name (GB, GBC, GBA, NES, SNES, N64, NDS,
     Genesis, SMS, PSX/PS1 disc, Pico8, Ports; or --map NAME=shape),
  2. removes a plain or checkerboard background (see imaging.py),
  3. finds the label area: a sealed label window, the light face of a disc,
     a blank label at the centre, or a printed label bounded by the cart's
     body colour. Override with --label NAME=x,y,w,h (fractions 0-1),
  4. saves <dest>/<shape>.png plus <dest>/carts.json with every label area,
  5. writes <dest>/check.png with the label areas outlined, to look over.

If there's a Game Boy cart but no Game Boy Color one, a darkened copy of the
Game Boy cart is used for GBC (like the black GBC-only carts); --no-gbc turns
that off. Shapes without a picture keep the drawn cart.
"""
import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from imaging import cut_light_base, fit, guess_name, load_clean, regions, to_bytes  # noqa: E402
from cartshelf.config import PROJECT_ROOT  # noqa: E402

ALIASES = {
    "gb": "gb", "gameboy": "gb", "dmg": "gb", "gbc": "gbc", "gameboycolor": "gbc",
    "gba": "gba", "gameboyadvance": "gba", "nds": "nds", "ds": "nds",
    "n64": "n64", "nintendo64": "n64", "nes": "nes", "famicom": "nes",
    "snes": "snes", "superfamicom": "snes",
    "genesis": "md", "megadrive": "md", "md": "md", "sms": "sms", "mastersystem": "sms",
    "psx": "disc", "ps1": "disc", "playstation": "disc", "disc": "disc",
    "pico8": "pico8", "ports": "port", "port": "port",
}
SHAPES = sorted(set(ALIASES.values()))
SAVE_H = 520          # carts are saved at most this tall (twice the size drawn)
WORK = 400            # label detection runs on a copy this tall


def _colour(data, i):
    return data[i * 4], data[i * 4 + 1], data[i * 4 + 2], data[i * 4 + 3]


def _near(a, b, tol):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2])) <= tol


def _flood_box(data, w, h, seed, tol=20):
    """Bounding box and size of the evenly coloured area around seed."""
    sx, sy = seed
    target = _colour(data, sy * w + sx)
    if target[3] < 200:
        return None, 0
    best = None
    for region in regions(w, h, lambda i: data[i * 4 + 3] > 200 and _near(_colour(data, i), target, tol)):
        if sy * w + sx in set(region):
            best = region
            break
    if not best:
        return None, 0
    xs = [i % w for i in best]
    ys = [i // w for i in best]
    return pygame.Rect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1), len(best)


def _scan_to_body(data, w, h, body, tol=26, run=4):
    """From the centre, walk left/right/up/down until `run` body-coloured pixels in a row."""
    cx, cy = w // 2, h // 2

    def walk(dx, dy):
        x, y, streak = cx, cy, 0
        while 0 <= x + dx < w and 0 <= y + dy < h:
            x, y = x + dx, y + dy
            c = _colour(data, y * w + x)
            streak = streak + 1 if (c[3] < 100 or _near(c, body, tol)) else 0
            if streak >= run:
                return x - dx * (run - 1), y - dy * (run - 1)
        return x, y
    left, _ = walk(-1, 0)
    right, _ = walk(1, 0)
    _, top = walk(0, -1)
    _, bottom = walk(0, 1)
    return pygame.Rect(left, top, right - left, bottom - top)


def detect_label(img, holes, shape):
    """Label area as (fractions x, y, w, h), how it was found, and the paste mode."""
    W, H = img.get_size()
    if holes:
        hole = max(holes, key=lambda r: r.w * r.h)
        return (hole.x / W, hole.y / H, hole.w / W, hole.h / H), "label window", "rect"

    k = WORK / H
    small = pygame.transform.scale(img, (max(1, int(W * k)), WORK))
    w, h = small.get_size()
    data = to_bytes(small)

    if shape == "disc":  # the disc's light printable face
        light = [i for i in range(w * h) if data[i * 4 + 3] > 200
                 and sum(_colour(data, i)[:3]) > 600]
        xs = [i % w for i in light]
        ys = [i // w for i in light]
        box = pygame.Rect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)
        return (box.x / w, box.y / h, box.w / w, box.h / h), "light face of the disc", "light"

    for seed in ((w // 2, h // 2), (w // 2, int(h * 0.4))):
        box, size = _flood_box(data, w, h, seed)
        if box and size >= w * h * 0.10 and size >= box.w * box.h * 0.6:
            return (box.x / w, box.y / h, box.w / w, box.h / h), "blank label", "rect"

    body = _colour(data, int(h * 0.04) * w + w // 2)
    box = _scan_to_body(data, w, h, body)
    return (box.x / w, box.y / h, box.w / w, box.h / h), "printed label inside the body colour", "rect"


def darken(img, rgb=(96, 96, 110)):
    out = img.copy()
    out.fill(rgb, special_flags=pygame.BLEND_RGB_MULT)
    return out


def main() -> int:
    p = argparse.ArgumentParser(description="Import cartridge pictures for the shelf")
    p.add_argument("src", help="folder with your cartridge pictures")
    p.add_argument("--dest", default=str(PROJECT_ROOT / "assets" / "carts"))
    p.add_argument("--map", action="append", default=[], metavar="NAME=SHAPE",
                   help=f"file name to shape, shapes: {', '.join(SHAPES)}")
    p.add_argument("--skip", action="append", default=[], metavar="NAME")
    p.add_argument("--label", action="append", default=[], metavar="NAME=x,y,w,h",
                   help="set a label area by hand, as fractions of the trimmed picture")
    p.add_argument("--no-gbc", action="store_true", help="don't make a GBC cart from the GB one")
    p.add_argument("--floor-shadow", action="store_true",
                   help="remove a soft light shadow under each object (AI renders, 2026-11-20)")
    args = p.parse_args()

    pygame.display.init()
    pygame.display.set_mode((1, 1))
    mapping = dict(ALIASES)
    for item in args.map:
        name, _, shape = item.partition("=")
        mapping["".join(ch for ch in name.lower() if ch.isalnum())] = shape
    manual = {}
    for item in args.label:
        name, _, nums = item.partition("=")
        manual[name.lower()] = tuple(float(v) for v in nums.split(","))
    skip = {s.lower() for s in args.skip}

    chosen = {}
    for path in sorted(Path(args.src).iterdir()):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
            continue
        if path.stem.lower() in skip:
            print(f"skip   {path.name}")
            continue
        shape = guess_name(path.stem, mapping)
        if shape not in SHAPES:
            print(f"??     {path.name}: unknown; use --map {path.stem}=<shape>")
            continue
        if shape in chosen:
            print(f"clash  {path.name} and {chosen[shape].name} are both {shape}; use --skip on one")
            return 1
        chosen[shape] = path

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    spec_path = dest / "carts.json"
    spec = json.loads(spec_path.read_text()) if spec_path.is_file() else {}
    done = {}
    for shape, path in chosen.items():
        img, note, holes = load_clean(path, hole_colour=(255, 255, 255))
        if args.floor_shadow:
            img, cut = cut_light_base(img, 0.3, lum_min=232)  # light plastic stays
            if cut:  # the picture was trimmed: hole positions no longer fit; find the label again
                holes, note = [], note + ", floor shadow removed"
        if shape == "disc":  # the centre hole isn't a label window: use the light face
            holes = []
        pixel_art = max(img.get_size()) <= 256  # tiny pictures are pixel art: enlarge crisply
        if path.stem.lower() in manual:
            label, how, mode = manual[path.stem.lower()], "set by hand", "rect"
        else:
            label, how, mode = detect_label(img, holes, shape)
        img = fit(img, 10_000, SAVE_H, pixel_art=pixel_art)
        pygame.image.save(img, str(dest / f"{shape}.png"))
        spec[shape] = {"label": [round(v, 4) for v in label], "mode": mode, "source": path.name}
        done[shape] = img
        print(f"saved  {path.name} -> {shape}.png {img.get_size()}, {note}; label: {how} "
              f"{tuple(round(v, 3) for v in label)}")

    if "gb" in done and "gbc" not in chosen and not args.no_gbc:
        gbc = darken(done["gb"])
        pygame.image.save(gbc, str(dest / "gbc.png"))
        spec["gbc"] = dict(spec["gb"], source=spec["gb"]["source"] + " (darkened)")
        done["gbc"] = gbc
        print("saved  gbc.png from the Game Boy cart, darkened")

    spec_path.write_text(json.dumps(spec, indent=1), encoding="utf-8")

    # contact sheet with the label areas outlined
    cell = 260
    cols = 4
    rows = (len(done) + cols - 1) // cols
    sheet = pygame.Surface((cell * cols, cell * max(1, rows)))
    sheet.fill((40, 40, 48))
    for n, (shape, img) in enumerate(sorted(done.items())):
        k = min((cell - 20) / img.get_width(), (cell - 20) / img.get_height())
        thumb = pygame.transform.smoothscale(img, (int(img.get_width() * k), int(img.get_height() * k)))
        x = (n % cols) * cell + (cell - thumb.get_width()) // 2
        y = (n // cols) * cell + (cell - thumb.get_height()) // 2
        sheet.blit(thumb, (x, y))
        lx, ly, lw, lh = spec[shape]["label"]
        tw, th = thumb.get_size()
        pygame.draw.rect(sheet, (255, 40, 200), (x + lx * tw, y + ly * th, lw * tw, lh * th), 2)
    pygame.image.save(sheet, str(dest / "check.png"))
    print(f"wrote  {dest / 'check.png'} (label areas outlined in pink)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
