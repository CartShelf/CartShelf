"""Build CartShelf as a PortMaster-style port: dist/cartshelf.zip (2026-11-20; named retroshelf.zip before 2026-11-28),
and its release copy dist/release/cartshelf.zip + cartshelf.zip.sha256.

    python tools/make_port.py [--test NAME] [SCREENSHOT_DATA_DIR]    a test build: cartshelf/test_build.txt in the app says NAME ("rc2";
                                                                     default "test"), so the final release of the same version is
                                                                     offered to it. No release copy is made
    python tools/make_port.py --release [SCREENSHOT_DATA_DIR]        the final zip, and the release copy

Install on a Knulli handheld: put cartshelf.zip in roms/ports/autoinstall/ and open
PortMaster (or unzip it into roms/ports/). Updating = the same with a newer zip. It
installs as:
    roms/ports/CartShelf.sh                  the launcher (Ports menu)
    roms/ports/CartShelf Diagnostics.sh      the device check (also in START > System Information)
    roms/ports/cartshelf/                    port.json, README.md, gameinfo.xml, screenshot.png
    roms/ports/cartshelf/app/                CartShelf itself
Settings, cart colours and the art cache stay in system/cartshelf/, so updating or
reinstalling the port never touches them. Start at power-on is switched on from
CartShelf's own menu (System > Advanced > Start-up > Start at power-on), which sets the boot script up.

CartShelf's own art is all drawn in code (CREDITS.md); licence: the GNU GPL, version 3 or later (LICENSE).
Knulli / Batocera only: games start through Knulli's emulatorlauncher.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cartshelf import __version__  # noqa: E402

DIST = ROOT / "dist"
APP_ITEMS = ["main.py", "cartshelf", "assets", "device", "LICENSE", "CREDITS.md", "NOTICE.md", "Nicer pictures.txt"]
SKIP_DIRS = {"__pycache__", "backup-own-carts-2026-11-19"}
# PC build only (Steam / Epic / Minecraft scanners): never on the handheld (PC/Lite split, 2026-11-22)
SKIP_PATHS = ("cartshelf/pc/", "cartshelf/android/", "cartshelf/app_icon.py", "assets/demo_labels/")   # PC-only and Android-only packages, the PC's demo games' labels


TEST_BUILD = "cartshelf/app/cartshelf/test_build.txt"     # cartshelf/self_update.py, TEST_BUILD: only in a test build's zip


def skipped(rel: Path) -> bool:
    """True for files the handheld zip leaves out."""
    return (rel.as_posix() == "cartshelf/test_build.txt" or any(part in SKIP_DIRS for part in rel.parts) or rel.suffix == ".pyc"
            or rel.as_posix().startswith(SKIP_PATHS))

DESC = ("A cartridge-shelf front-end for Knulli, inspired by slot: your games as carts and "
        "discs on a desk, drawn consoles, insert and eject animations, a cart editor, night "
        "light and interface sounds. NES, SNES, Genesis, Master System, GB, GBC, GBA, DS, N64, "
        "PS1, PICO-8 and ports.")


def port_json() -> dict:
    return {
        "version": 4,
        "name": "cartshelf.zip",
        "items": ["CartShelf.sh", "CartShelf Diagnostics.sh", "cartshelf/"],
        "items_opt": None,
        "attr": {
            "title": "CartShelf",
            "porter": ["CartShelf"],
            "desc": DESC,
            "desc_md": None,
            "inst": "Ready to run on Knulli. START > System > Advanced > Start-up > Start at power-on makes it the "
                    "main menu.",
            "inst_md": None,
            "genres": ["other"],
            "image": {"screenshot": "screenshot.png", "covers": [], "thumbnail": None, "video": None},
            "rtr": True,
            "exp": True,
            "runtime": [],
            "store": [],
            "availability": "full",
            "reqs": [],
            "arch": ["aarch64"],
            "min_glibc": "",
        },
        "cartshelf_version": __version__,
    }


GAMEINFO = f"""<?xml version="1.0"?>
<gameList>
  <game>
    <path>./CartShelf.sh</path>
    <name>CartShelf</name>
    <desc>{DESC}</desc>
    <image>./cartshelf/screenshot.png</image>
    <developer>CartShelf</developer>
    <genre>Other</genre>
  </game>
</gameList>
"""

README = f"""# CartShelf {__version__}

{DESC}

## Install
Copy `cartshelf.zip` to `roms/ports/autoinstall/` on the games card and open PortMaster,
or unzip it into `roms/ports/`. CartShelf then appears under **Ports**.

To start the handheld straight into CartShelf: open CartShelf, **START > System > Advanced > Start-up >
Start at power-on**, then restart. Turning it off there brings Knulli's menu back.

## Nicer pictures
See `Nicer pictures.txt`: label scans and cart photos from Skraper, and your own console
pictures. Both are switched in START > Look (Cart pictures, Console pictures).

## Update
The same with a newer zip. Settings, cart colours and cached art are kept
(they live in `system/cartshelf/`).

## Requirements
Knulli (or Batocera) with Python 3 and pygame, which Knulli includes. Games are started
through Knulli's own emulator launcher, so Knulli's emulators and settings are used.

## Credits
See `app/CREDITS.md`. All of CartShelf's art is drawn in code; there is no AI art.
The insert / eject animation was inspired by slot (slot-cfw.fyi); none of slot's art is used.
"""  # RENAME-STEP2: names above (folders, files)


def screenshot(data_dir: Path, out: Path) -> bool:
    """A picture of CartShelf on a shelf, rendered headless from a data folder."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import time
    import pygame
    from cartshelf.app import App
    from cartshelf.config import load_config
    try:
        app = App(load_config(None, str(data_dir), True, True, 1, False), headless=True)
    except Exception as exc:   # no data folder: the zip is fine without one
        print("no screenshot:", exc)
        return False
    app.renderer.battery = lambda: 88
    ids = [s.id for s in app.shelves]
    target = "snes" if "snes" in ids else (ids[0] if ids else None)
    if target is None:
        return False
    app.mode = "home"
    app.home_i = ids.index(target)
    app.home_cam = float(app.home_i)
    app.enter_shelf(app.home_i)
    end = time.monotonic() + 4
    while time.monotonic() < end:
        app.step()
    pygame.image.save(app.canvas, str(out))
    return True


def add(z: zipfile.ZipFile, src: Path, arc: str) -> None:
    info = zipfile.ZipInfo.from_file(src, arc)
    mode = 0o755 if src.suffix == ".sh" or src.name == "main.py" else 0o644
    info.create_system = 3                       # unix, also when built on Windows: unzip on the handheld keeps the modes
    info.external_attr = (0o100000 | mode) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    with open(src, "rb") as f:
        data = f.read()
    if src.suffix in (".sh", ".conf"):
        assert b"\r" not in data, f"{src} has Windows line endings"
    z.writestr(info, data)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the handheld zip.")
    kind = ap.add_mutually_exclusive_group()
    kind.add_argument("--release", action="store_true", help="the final zip of this version (else a test build)")
    kind.add_argument("--test", default="test", metavar="NAME", help="the test build's name, such as rc2")
    ap.add_argument("screenshots", nargs="?", help="a data folder to draw the screenshot from")
    args = ap.parse_args(argv)
    DIST.mkdir(exist_ok=True)
    build = DIST / "build"
    build.mkdir(exist_ok=True)
    shot = build / "screenshot.png"
    if args.screenshots:
        screenshot(Path(args.screenshots), shot)
    out = DIST / "cartshelf.zip"
    count = 0
    with zipfile.ZipFile(out, "w") as z:
        k = ROOT / "device" / "knulli"
        add(z, k / "CartShelf.sh", "CartShelf.sh")
        add(z, k / "CartShelf Diagnostics.sh", "CartShelf Diagnostics.sh")
        z.writestr("cartshelf/port.json", json.dumps(port_json(), indent=4) + "\n")
        z.writestr("cartshelf/gameinfo.xml", GAMEINFO)
        z.writestr("cartshelf/README.md", README)
        add(z, ROOT / "Nicer pictures.txt", "cartshelf/Nicer pictures.txt")
        if shot.is_file():
            add(z, shot, "cartshelf/screenshot.png")
        add(z, ROOT / "docs" / "HANDHELD.md", "cartshelf/app/README.md")
        count += 1
        for item in APP_ITEMS:
            src = ROOT / item
            files = [src] if src.is_file() else sorted(p for p in src.rglob("*") if p.is_file())
            for f in files:
                rel = f.relative_to(ROOT)
                if skipped(rel):
                    continue
                add(z, f, "cartshelf/app/" + rel.as_posix())
                count += 1
        if not args.release:
            z.writestr(TEST_BUILD, args.test + "\n")
    print(f"wrote {out}: CartShelf {__version__}{'' if args.release else ' ' + args.test + ' (a test build)'}, {count} app files, {out.stat().st_size / 1e6:.1f} MB")
    if args.release:
        print(f"release: {release(out)}")
    else:
        print("no release copy: --release makes the final zip")
    return 0


def release(zip_path: Path, folder: Path | None = None) -> Path:
    """dist/release/cartshelf.zip and cartshelf.zip.sha256 ("<sha256>  cartshelf.zip", as sha256sum -c reads it)."""
    import hashlib
    import shutil
    folder = folder or DIST / "release"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / zip_path.name
    shutil.copyfile(zip_path, out)
    h = hashlib.sha256(out.read_bytes()).hexdigest()
    (folder / (out.name + ".sha256")).write_bytes(f"{h}  {out.name}\n".encode("ascii"))
    return out


if __name__ == "__main__":
    sys.exit(main())
