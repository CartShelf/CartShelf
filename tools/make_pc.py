"""Build CartShelf for Windows, the PC build (PC/Lite split step 8, 2026-11-22).

    python tools/make_pc.py          build dist/CartShelf-PC/ + dist/CartShelf-PC.zip, then scan it
    python tools/make_pc.py --scan   only re-check an existing zip
    (a release's last step, after the installer: python tools/release_files.py -> dist/release/, names without a version + .sha256)

Same recipe as tools/make_windows_demo.py (PyInstaller one-folder, its venv in dist/demo-build/venv-3.11.9),
but the real app: tools/pc_main.py = main.py with the "pc" profile (Steam / Epic / Minecraft shelves,
real launches, settings in %APPDATA%\\CartShelf).

What goes in: CartShelf's code, the art in assets/ the demo also ships (make_windows_demo.ASSET_DIRS: carts and
the code-drawn console icons in consoles_drawn; backdrops are drawn in code; see CREDITS.md), README.txt,
CREDITS.md. Never: games / ROMs / BIOS / firmware / keys (none bundled at all),
emulator programs, anything from the user's Steam / Epic / ES-DE folders (covers are read at runtime
from the user's own cache only), the owner's data, logs, accounts or API keys. --scan proves it with the
demo's checks plus: no roms folder, no .jpg (Steam covers are .jpg), no launcher-cache names.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_windows_demo as demo  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cartshelf.ffmpeg_get import SIZE as FFMPEG_SIZE  # noqa: E402  (the pinned download's size, for the README)

ROOT = demo.ROOT
DIST = ROOT / "dist"
BUILD = DIST / "pc-build"
STAGE = BUILD / "stage"
OUT = DIST / "CartShelf-PC"
ZIP = DIST / "CartShelf-PC.zip"
# built here first and swapped in only at the very end (2026-11-22: a build once removed files from
# dist/RetroShelf-PC while the owner had that RetroShelf.exe open; the names then)  # OLD-NAME: history
OUT_NEW = DIST / "CartShelf-PC.new"
ZIP_NEW = DIST / "CartShelf-PC.zip.new"
BUSY = 2   # exit code: dist/CartShelf-PC/CartShelf.exe is running


class Busy(Exception):
    """The current build's CartShelf.exe is running: it must not be replaced."""


def exe_running(exe: Path = OUT / "CartShelf.exe") -> bool:
    """True while that CartShelf.exe is running: Windows refuses write access to a running program."""
    if not exe.is_file():
        return False
    try:
        with open(exe, "r+b"):
            return False
    except OSError:
        return True
NAME = "CartShelf"   # CartShelf.exe, the zip's folder
LAUNCHER_NAMES = (b"librarycache", b"com.epicgames.eglv2", b"installations.jsonl", b"downloaded_media")

README = """CartShelf for Windows
======================

Your games as cartridges and cases on a shelf. This PC version also shows the games
installed through Steam, the Epic Games Launcher and Minecraft, and starts them in their
own launcher. CartShelf never asks for a log-in: it only reads which games are installed.

START IT
Unzip the whole folder, then double-click CartShelf.exe.

NOT SIGNED
CartShelf isn't signed (signing costs money), so Windows may warn "Windows protected your PC":
click "More info", then "Run anyway". If a virus scanner takes the program away, don't switch
your protection off: let us know at
https://github.com/CartShelf/CartShelf/issues

YOUR GAMES
The first time, CartShelf shows the games it found and where, and you can add folders; if it
finds none, you choose your ROM folder there (or skip). Later: START > Games & Library >
ROM folder. CartShelf comes with no games, BIOS, firmware or keys: you supply your own.

YOUR SETTINGS
Kept in %APPDATA%\\CartShelf (favourites, cart colours, buttons, the log).
If something doesn't work, send us CartShelf-report.zip from the CartShelf folder (where CartShelf.exe is).
CartShelf keeps it up to date by itself: what the last scans found (game names only) and its logs, without your
user name, folders or passwords; look it over before you send it. Installed with setup, or if that folder
can't be written to: it is in %APPDATA%\\CartShelf (Win+R, type that, Enter).

KEYS
  Arrows move, Enter = A (play), Esc = B (back), Tab = START menu, Space = favourite,
  Q = search, W = sort, F11 or Alt+Enter = full screen. A controller works too.

STEAM TRAILERS
Resting on a Steam game plays its trailer on the cart's label (shrunk, no sound), streamed
from Steam's public store pages: only the game's number is sent, nothing is saved, and it is
off while the PC runs on battery. START > Games & Library >
Art & trailers > Stream Steam trailers turns it off.
@FFMPEG@

LICENCE
CartShelf is free software under the GNU General Public License, version 3 or later: LICENSE.txt.
The parts it is built from keep their own licences: CREDITS.md lists each one and where its
text is (the licenses folder@FFMPEG_FOLDER@).

Game names, covers and logos belong to their owners. Steam, Epic Games, Minecraft and
Riot Games are trademarks of their owners; CartShelf is not made by or connected to them.
"""


def ffmpeg_build(dl: Path = demo.FFMPEG_DL) -> Path | None:
    """The LGPL shared ffmpeg already downloaded for the Windows demo (no new download). Never a GPL build."""
    found = sorted(dl.glob("*/bin/ffmpeg.exe"))
    if not found:
        return None
    ff = found[-1].parent
    name = ff.parent.name.lower()
    if "-lgpl-shared" not in name:
        raise SystemExit(f"refusing to bundle {ff.parent.name}: not an LGPL shared build")
    return ff


FFMPEG_BUNDLED = """This uses FFmpeg (https://ffmpeg.org), the LGPL build by BtbN
(https://github.com/BtbN/FFmpeg-Builds), unchanged, in the ffmpeg folder: its licence is
ffmpeg\\LICENSE.txt, its exact version and where its source code is are in ffmpeg\\SOURCE.txt."""
FFMPEG_FETCHED = """This uses FFmpeg (https://ffmpeg.org). CartShelf doesn't include it: the first time a video
needs it, CartShelf offers to get FFmpeg-Builds' own LGPL build from GitHub (about @MB@ MB, checked
before it is used) into its data folder, with its licence and where its source code is.""".replace(
    "@MB@", str(round(FFMPEG_SIZE / 1e6)))


def readme(with_ffmpeg: bool) -> str:
    """Public builds don't bundle FFmpeg (owner, 2026-11-28): fetched on first need (cartshelf/ffmpeg_get.py)."""
    return (README.replace("@FFMPEG@", FFMPEG_BUNDLED if with_ffmpeg else FFMPEG_FETCHED)
            .replace("@FFMPEG_FOLDER@", ", the ffmpeg folder" if with_ffmpeg else ""))


def add_ffmpeg(out: Path, ff: Path | None) -> None:
    """ffmpeg.exe + its DLLs (unchanged), the licence and where the source is, in <out>/ffmpeg (Steam trailers)."""
    if ff is None:
        print("no ffmpeg in", demo.FFMPEG_DL, "- Steam trailers will need ffmpeg on the PATH")
        return
    dest = out / "ffmpeg"
    dest.mkdir()
    for pattern in demo.FFMPEG_FILES:
        for f in ff.glob(pattern):
            shutil.copy2(f, dest / f.name)
    demo.ffmpeg_texts(dest, ff)


def stage() -> None:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    for sub in demo.ASSET_DIRS:
        dest = STAGE / "assets" / sub
        dest.mkdir(parents=True)
        skip = demo.ASSET_SKIP.get(sub, lambda f: False)
        for f in sorted((ROOT / "assets" / sub).iterdir()):
            if f.is_file() and f.suffix.lower() in demo.ASSET_EXTS and not skip(f):
                shutil.copy2(f, dest / f.name)
    demo.icon(STAGE / "cartshelf.ico")


def freeze(py: Path) -> Path:
    sep = os.pathsep
    cmd = [py, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--noupx",
           "--name", NAME,
           "--distpath", BUILD / "pyi", "--workpath", BUILD / "work", "--specpath", BUILD,
           "--paths", ROOT, "--hidden-import", "main",
           "--collect-submodules", "cartshelf",
           "--hidden-import", "pygame._sdl2.controller",
           "--add-data", f"{STAGE / 'assets'}{sep}assets",
           "--add-data", f"{ROOT / 'cartshelf' / 'whats_new.json'}{sep}cartshelf",     # (the only file in cartshelf/ that isn't code)
           "--exclude-module", "tkinter", "--exclude-module", "unittest", "--exclude-module", "pydoc",
           "--exclude-module", "numpy", "--exclude-module", "setuptools", "--exclude-module", "pip",
           "--exclude-module", "cartshelf.android"]   # the Android build's own package: never in the PC exe
    ico = STAGE / "cartshelf.ico"
    if ico.is_file():
        cmd += ["--icon", ico]
    BUILD.mkdir(parents=True, exist_ok=True)
    cmd += demo.version_info(BUILD / "version_info.txt", NAME, "CartShelf game shelf", demo.version_of(ROOT / "cartshelf" / "__init__.py"))
    demo.run(cmd + [ROOT / "tools" / "pc_main.py"], cwd=BUILD)
    return BUILD / "pyi" / NAME


def assemble(frozen: Path, out: Path = OUT_NEW, zip_path: Path = ZIP_NEW, with_ffmpeg: bool = False) -> None:
    """The finished folder + zip, built beside the current ones (OUT_NEW / ZIP_NEW): dist's current build
    is not touched until swap(). FFmpeg only with with_ffmpeg (the owner's own PC build): public downloads don't
    bundle it, CartShelf fetches it on first need (cartshelf/ffmpeg_get.py)."""
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(frozen, out)
    (out / "README.txt").write_text(readme(with_ffmpeg).replace("\n", "\r\n"), encoding="utf-8", newline="")
    shutil.copy2(ROOT / "CREDITS.md", out / "CREDITS.md")
    shutil.copy2(ROOT / "NOTICE.md", out / "NOTICE.md")
    import licence_texts                     # LICENSE.txt + licenses/ (Python's, PyInstaller's)
    licence_texts.add(out, demo.venv_python())
    if with_ffmpeg:
        add_ffmpeg(out, ffmpeg_build())
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f"{NAME}/{f.relative_to(out).as_posix()}")


def swap(new_dir: Path = OUT_NEW, new_zip: Path = ZIP_NEW, out: Path = OUT, zip_path: Path = ZIP) -> None:
    """Put the new build in place of the current one, whole or not at all. Renaming a folder with a
    running program in it fails on Windows, so a busy build stays exactly as it was (raises Busy)."""
    if exe_running(out / "CartShelf.exe"):
        raise Busy(out)
    old = out.with_name(out.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    if out.exists():
        try:
            out.rename(old)
        except OSError as exc:
            raise Busy(out) from exc
    try:
        new_dir.rename(out)
    except OSError:
        if old.exists():
            old.rename(out)    # put the current build back
        raise
    os.replace(new_zip, zip_path)
    shutil.rmtree(old, ignore_errors=True)


def scan(path: Path = ZIP) -> bool:
    bad = []
    needles = demo.secrets()
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for info in z.infolist():
            parts = [p.lower() for p in info.filename.split("/")]
            name, ext = parts[-1], os.path.splitext(parts[-1])[1]
            if name in demo.FORBIDDEN_NAMES or ext in demo.FORBIDDEN_EXTS or set(parts[:-1]) & (
                    demo.FORBIDDEN_DIRS | {"roms", "bios", "firmware", "keys"}):
                bad.append(f"forbidden file: {info.filename}")
            if ext in (".keys", ".nsp", ".xci", ".iso", ".chd", ".zip", ".7z", ".bin", ".nca") \
                    and name != "base_library.zip":   # PyInstaller's own Python standard library
                bad.append(f"game / key file: {info.filename}")
            data = z.read(info)
            if any(n in data for n in needles):
                bad.append(f"private text found in {info.filename} (not shown)")
            if not ext in (".pyd", ".dll", ".exe") and any(n in data for n in LAUNCHER_NAMES) \
                    and not info.filename.endswith((".pyc", "base_library.zip")):
                bad.append(f"launcher-cache name in {info.filename}")
    print(f"zip: {path} {path.stat().st_size / 1e6:.1f} MB, {len(names)} files")
    for line in bad:
        print("  PROBLEM:", line)
    print("scan:", "FAILED" if bad else "clean (no games, BIOS, keys, launcher art, private data, logs)")
    return not bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", action="store_true", help="only scan the existing zip")
    ap.add_argument("--with-ffmpeg", action="store_true",
                    help="bundle FFmpeg (the owner's own PC build only; public downloads fetch it on first need)")
    args = ap.parse_args()
    if not args.scan:
        if exe_running():
            print(f"NOT BUILT: {OUT / 'CartShelf.exe'} is running. Close CartShelf and build again "
                  "(the current build is untouched).")
            return BUSY
        BUILD.mkdir(parents=True, exist_ok=True)
        py = demo.venv_python()
        stage()
        assemble(freeze(py), with_ffmpeg=args.with_ffmpeg)
        if not scan(ZIP_NEW):
            print(f"NOT SWAPPED: the new build failed its scan; it stays in {OUT_NEW} for a look.")
            return 1
        try:
            swap()
        except Busy:
            print(f"NOT SWAPPED: CartShelf started meanwhile; the new build waits in {OUT_NEW}.")
            return BUSY
        print("sha256", hashlib.sha256(ZIP.read_bytes()).hexdigest())
    return 0 if scan() else 1


if __name__ == "__main__":
    sys.exit(main())
