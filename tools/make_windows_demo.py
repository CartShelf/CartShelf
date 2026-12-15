"""What the Windows builds share (make_pc.py, make_scrape_helper.py): the build venv, ffmpeg, the icon, version info, the
scan's lists."""
from __future__ import annotations
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
DIST = ROOT / "dist"
BUILD = DIST / "demo-build"
VENV = BUILD / "venv-3.11.9"      # the release builds' Python 3.11.9 (OpenSSL 3), made with it on the build PC
STAGE = BUILD / "stage"
PYGAME = "pygame-ce==2.5.8"
PYINSTALLER = "pyinstaller==6.22.3"


# top-level files only: no backup sub-folders. 2026-11-21 (all Firefly art removed): the carts and the
# drawn console icons; the start-up screen and Cart Editor backdrops are drawn in code (scene.backdrop).
# assets/consoles_drawn is the one "CartShelf" set for every build (owner, 2026-11-22: no real names).
ASSET_DIRS = ("carts", "consoles_drawn", "demo_labels", "stickers")     # (stickers: a new install's Gumbo, first_run.PICTURES)
ASSET_EXTS = {".png", ".json"}
ASSET_SKIP: dict = {}


# names that must never be in the zip (lower case, matched against every path part / file name)
FORBIDDEN_NAMES = {"accounts.json", "state.json", "theme.json", "config.json", "desk.json",
                   ".sgdb_key", "library.json", "perf.log", "cartshelf.log", "boot.log",
                   "retroshelf.log",                 # OLD-NAME: the log before the rename (an old data copy)
                   "console.log", "error.log", "batocera.conf", "knulli.conf", "diagnostics.txt",
                   "gamelist.xml", "altart.json"}
FORBIDDEN_DIRS = {"dev_data", "dev_roms", "labels", "cartphotos", "boxart", "altart", "videos",
                  "media", "saves", "music", "steamgrid", "skraper", "backup-own-carts-2026-11-19",
                  "cache", "wallpapers", "screenshots"}
FORBIDDEN_EXTS = {".log", ".wav", ".ogg", ".mp3", ".flac", ".srm", ".sav", ".state", ".mp4",
                  ".mkv", ".webm", ".avi", ".jpg", ".jpeg"}


def run(cmd, **kw):
    print(">", " ".join(str(c) for c in cmd))
    subprocess.run([str(c) for c in cmd], check=True, **kw)



def venv_python() -> Path:
    py = VENV / "Scripts" / "python.exe"
    if not py.is_file():
        run([sys.executable, "-m", "venv", VENV])
    try:
        subprocess.run([str(py), "-c", "import PyInstaller, pygame"], check=True,
                       capture_output=True)
    except subprocess.CalledProcessError:
        run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", PYGAME, PYINSTALLER])
    return py

FFMPEG_DL = BUILD / "ffmpeg-dl" / "x"
FFMPEG_FILES = ("ffmpeg.exe", "avcodec-*.dll", "avdevice-*.dll", "avfilter-*.dll", "avformat-*.dll",
                "avutil-*.dll", "swresample-*.dll", "swscale-*.dll")


def ffmpeg_bin() -> Path | None:
    found = sorted(FFMPEG_DL.glob("*/bin/ffmpeg.exe"))
    return found[-1].parent if found else None

FFMPEG_SOURCE = """FFmpeg {version}, unchanged: BtbN's win64 LGPL shared build of {date} (https://github.com/BtbN/FFmpeg-Builds).
It is used as a separate program: ffmpeg.exe shows video on cart labels. Other builds of it can be put in its place.

Licence: GNU LGPL, version 3 or later (LICENSE.txt). The LGPL adds to the GNU GPL, version 3: GPL-3.0.txt.
Source code of exactly this version: https://github.com/FFmpeg/FFmpeg/tree/{commit}
How it was built, and which other libraries are in it, from where:
https://github.com/BtbN/FFmpeg-Builds (scripts.d, as it was on {date}).
"""
GPL3 = Path(__file__).resolve().parent / "licences" / "GPL-3.0.txt"


def ffmpeg_version(bindir: Path) -> tuple:
    """(version, commit or tag, date) as the program says itself: "n9.0.2-61-gd59078794d-20261121", on a release's tag "n9.0.2-20261121"."""
    m = re.search(rb"\b(n\d+(?:\.\d+)+(?:-\d+-g([0-9a-f]{10}))?)-(\d{4})(\d\d)(\d\d)\b", (bindir / "ffmpeg.exe").read_bytes())
    if m is None:
        raise SystemExit(f"{bindir}: this ffmpeg.exe doesn't say which version it is")
    return m[1].decode(), (m[2] or m[1]).decode(), b"-".join(m.groups()[2:]).decode()



def ffmpeg_texts(dest: Path, bindir: Path, licence: str = "LICENSE.txt") -> None:
    """What has to lie beside ffmpeg: its licence (LGPL-3, and the GPL-3 it refers to) and where exactly this source is."""
    version, commit, date = ffmpeg_version(bindir)
    shutil.copy2(bindir.parent / "LICENSE.txt", dest / licence)
    (dest / GPL3.name).write_bytes(GPL3.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    text = FFMPEG_SOURCE.format(version=version, commit=commit, date=date).replace("LICENSE.txt", licence)
    (dest / "SOURCE.txt").write_text(text.replace("\n", "\r\n"), encoding="utf-8", newline="")



def icon(path: Path, helper: bool = False) -> None:
    """The Windows icon, every size (cartshelf/app_icon.py); helper = the Scrape Helper's (gold down-arrow)."""
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    import pygame
    from cartshelf import app_icon
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    path.write_bytes(app_icon.ico(helper))
    pygame.display.quit()

VERSION = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'CartShelf'), StringStruct('FileDescription', {what!r}), StringStruct('FileVersion', {version!r}),
      StringStruct('InternalName', {name!r}), StringStruct('OriginalFilename', {exe!r}), StringStruct('ProductName', 'CartShelf'),
      StringStruct('ProductVersion', {version!r}), StringStruct('Comments', 'Includes open-source parts: see CREDITS.md')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"""


def version_of(init: Path) -> str:
    return re.search(r'__version__ = "([^"]+)"', Path(init).read_text(encoding="utf-8")).group(1)



def version_info(path: Path, name: str, what: str, version: str) -> list:
    """PyInstaller's arguments for the .exe's Properties > Details (2026-11-24: they were empty)."""
    nums = tuple(int(x) for x in (re.findall(r"\d+", version) + ["0"] * 4)[:4])
    Path(path).write_text(VERSION.format(nums=nums, what=what, version=version, name=name, exe=name + ".exe"), encoding="utf-8")
    return ["--version-file", path]



def secrets() -> list:
    """Byte strings that must not appear anywhere in the zip (never printed)."""
    out = []
    user = os.environ.get("USERNAME") or os.environ.get("USER")          # this PC's own user folder
    if user:
        out += [f"Users\\{user}\\".encode(), f"Users/{user}/".encode()]
    try:                                                                  # your own words (push_check's list)
        lines = (ROOT / "tools" / "dev" / "private_words.txt").read_text(encoding="utf-8").splitlines()
        out += [w.strip().encode() for w in lines if w.strip() and not w.lstrip().startswith("#")]
    except OSError:
        pass
    for p in (ROOT.parent / "steamgrid" / ".sgdb_key", ROOT / "dev_data" / "accounts.json"):
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if p.name == ".sgdb_key":
            out += [t.encode() for t in text.split() if len(t) >= 16]
        else:
            import json
            try:
                data = json.loads(text)
            except ValueError:
                continue
            def walk(v):
                if isinstance(v, dict):
                    for x in v.values():
                        walk(x)
                elif isinstance(v, str) and len(v) >= 6:
                    out.append(v.encode())
            walk(data)
    return out



# (make_scrape_helper.py lays them beside its ffmpeg the same way: ffmpeg_texts(dest, bindir))
