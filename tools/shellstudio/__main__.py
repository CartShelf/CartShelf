"""Shell Studio's command line (headless; text output first). From retroshelf/:

  python tools/shellstudio render  SPEC OUT.png [--label PIC]     shell -> PNG (+ label rect printed)
  python tools/shellstudio export  SPEC [--dest DIR] [--check]    PNG + carts.json entry (default assets/carts)
  python tools/shellstudio measure PHOTO [--width-mm 57] [--media gb] [--draft OUT.json] [-v]
  python tools/shellstudio compare A B [--label-a x,y,w,h] [--label-b ...] [-v | --json]   one line by default
  python tools/shellstudio shelf   SPEC OUT.png [--label PIC]     RetroShelf-size shelf picture (for people)
  python tools/shellstudio sheet   OUT.png ITEM... [--height 200]  pictures / specs side by side
  python tools/shellstudio overlay SPEC PHOTO OUT.png [--alpha 110]  photo faded over the shell (guide)
  python tools/shellstudio consoles [--dest DIR] [--max-w 680 --max-h 440] [--only ID ...]
                                   console icons -> assets/consoles_drawn/<system id>.png

SPEC = a .json path or a bare name (gb -> assets/shells/gb.json).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

if __package__ in (None, ""):                       # run as a folder: python tools/shellstudio
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "shellstudio"

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")      # pygame's banner is output a session reads
import pygame  # noqa: E402

from shellstudio import compare, consoles, measure, preview, render  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SHELLS = ROOT / "assets" / "shells"
CARTS = ROOT / "assets" / "carts"


def spec_path(arg) -> Path:
    p = Path(arg)
    if p.exists():
        return p
    if (SHELLS / f"{arg}.json").exists():
        return SHELLS / f"{arg}.json"
    raise SystemExit(f"no spec {arg} (looked for it and {SHELLS / (str(arg) + '.json')})")


def picture(arg) -> pygame.Surface:
    """A picture, or a spec rendered."""
    p = Path(arg)
    if p.suffix.lower() == ".json" or (not p.exists() and (SHELLS / f"{arg}.json").exists()):
        return render.render(render.load(spec_path(arg)))
    return pygame.image.load(str(p))


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def frac(text):
    return [float(v) for v in text.split(",")] if text else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="shellstudio", description=__doc__.split("\n\n")[0])
    ap.add_argument("--public", action="store_true",
                    help="kept for old callers (e.g. tools/make_installer_art.py): changes nothing, because every "
                         "build shows RetroShelf only (owner, 2026-11-22)")
    ap.add_argument("--no-wording", action="store_true",
                    help="leave the wording layer out (also env RETROSHELF_NO_WORDING=1)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("render")
    s.add_argument("spec")
    s.add_argument("out")
    s.add_argument("--label", help="sample label picture printed in the label rect (preview only)")
    s = sub.add_parser("export")
    s.add_argument("spec")
    s.add_argument("--dest", default=str(CARTS))
    s.add_argument("--check", action="store_true", help="compare with the file there now; write nothing")
    s.add_argument("-v", "--verbose", action="store_true", help="with --check: every difference, not one line")
    s = sub.add_parser("measure")
    s.add_argument("photo")
    s.add_argument("--width-mm", type=float)
    s.add_argument("--media", default="new")
    s.add_argument("--draft", help="write a draft spec here")
    s.add_argument("-v", "--verbose", action="store_true", help="also every edge and colour")
    s = sub.add_parser("compare")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("--label-a")
    s.add_argument("--label-b")
    s.add_argument("--json", action="store_true")
    s.add_argument("-v", "--verbose", action="store_true", help="every difference, not one line")
    s = sub.add_parser("shelf")
    s.add_argument("spec")
    s.add_argument("out")
    s.add_argument("--label")
    s = sub.add_parser("sheet")
    s.add_argument("out")
    s.add_argument("items", nargs="+")
    s.add_argument("--height", type=int, default=200)
    s = sub.add_parser("consoles")
    s.add_argument("--dest")
    s.add_argument("--max-w", type=int, default=680)
    s.add_argument("--max-h", type=int, default=440)
    s.add_argument("--only", nargs="+", choices=sorted(consoles.CONSOLE_IDS))
    s = sub.add_parser("overlay")
    s.add_argument("spec")
    s.add_argument("photo")
    s.add_argument("out")
    s.add_argument("--alpha", type=int, default=110)
    a = ap.parse_args(argv)
    if a.no_wording:
        render.WORDING = "off"
    pygame.init()

    if a.cmd == "render":
        spec = render.load(spec_path(a.spec))
        img = render.render(spec)
        if a.label:
            img = preview.with_label(spec, img, pygame.image.load(a.label))
        pygame.image.save(img, a.out)
        print(f"{a.out}: {img.get_width()} x {img.get_height()}  label {render.label_fractions(spec)}  "
              f"mode {spec['mode']}")
    elif a.cmd == "export":
        path = spec_path(a.spec)
        spec = render.load(path)
        dest = Path(a.dest)
        if a.check:
            target = dest / f"{spec['media']}.png"
            label = None
            if (dest / "carts.json").is_file():
                label = json.loads((dest / "carts.json").read_bytes()).get(spec["media"], {}).get("label")
            r = compare.compare(pygame.image.load(str(target)), render.render(spec), label, render.label_fractions(spec))
            print(f"A = {target} (now), B = {path.name} rendered: "
                  + ("\n" + compare.report(r) if a.verbose else compare.summary(r)))
            return 0
        png, entry = render.export(spec, dest, spec_name=path.name)
        print(f"wrote {png}  sha256 {sha(png)}")
        print(f"wrote {dest / 'carts.json'}  sha256 {sha(dest / 'carts.json')}")
        print(f"carts.json[{spec['media']!r}] = {json.dumps(entry)}")
    elif a.cmd == "measure":
        m = measure.measure(pygame.image.load(a.photo), a.width_mm)
        print(measure.report(m, a.verbose))
        if a.draft:
            render.save(measure.draft_spec(m, a.media), a.draft)
            print(f"draft spec: {a.draft}")
    elif a.cmd == "compare":
        sa, la = compare.load(a.a if Path(a.a).exists() else spec_path(a.a))
        sb, lb = compare.load(a.b if Path(a.b).exists() else spec_path(a.b))
        r = compare.compare(sa, sb, frac(a.label_a) or la, frac(a.label_b) or lb)
        print(json.dumps(r, indent=1) if a.json else compare.report(r) if a.verbose else compare.summary(r))
    elif a.cmd == "shelf":
        spec = render.load(spec_path(a.spec))
        img = preview.shelf(spec, pygame.image.load(a.label) if a.label else None)
        pygame.image.save(img, a.out)
        print(f"{a.out}: {img.get_width()} x {img.get_height()} (selected cart {preview.SHELF_H} px high)")
    elif a.cmd == "sheet":
        img = preview.sheet([picture(i) for i in a.items], a.height)
        pygame.image.save(img, a.out)
        print(f"{a.out}: {img.get_width()} x {img.get_height()}, left to right: {', '.join(a.items)}")
    elif a.cmd == "consoles":
        for path, digest in consoles.export_consoles(a.dest, a.max_w, a.max_h, a.only):
            print(f"wrote {path}  sha256 {digest}")
    elif a.cmd == "overlay":
        shell = render.render(render.load(spec_path(a.spec)))
        img = preview.overlay(shell, pygame.image.load(a.photo), a.alpha)
        pygame.image.save(img, a.out)
        print(f"{a.out}: {img.get_width()} x {img.get_height()} (guide picture only)")
    return 0


def run(argv=None) -> int:
    """main() logged to tools/dev/usage_log.csv as "shellstudio.<command>" (the dev helpers' token log;
    RETROSHELF_DEV_NOLOG=1 turns it off). Without tools/dev/_usage.py it just runs."""
    argv = sys.argv[1:] if argv is None else argv
    cmd = next((a for a in argv if not a.startswith("-")), "help")
    try:
        sys.path.insert(0, str(ROOT / "tools" / "dev"))
        from _usage import logged
    except ImportError:
        return main(argv)
    return logged(f"shellstudio.{cmd}", main, argv)


if __name__ == "__main__":
    sys.exit(run())
