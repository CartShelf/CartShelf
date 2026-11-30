"""Build the CartShelf Scrape Helper for Windows (2026-11-21), ready to be an optional
component of a future Inno Setup installer.

    python tools/make_scrape_helper.py            dist/ScrapeHelper/ (one folder) + ScrapeHelper.zip
    python tools/make_scrape_helper.py --with-ffmpeg   with ffmpeg (the owner's own build only: public
        downloads don't bundle it, the helper fetches it on first need, cartshelf/ffmpeg_get.py, 2026-11-28)
    python tools/make_scrape_helper.py --scan        only re-check an existing build
    python tools/make_scrape_helper.py --with-screenscraper-dev
        PRIVATE build for the owner's own use, only after ScreenScraper's OK: builds in the developer
        access from %APPDATA%/RetroShelfHelper/screenscraper-dev.json (scrambled) and writes  [RENAME-STEP2]
        dist/ScrapeHelper-PRIVATE/ + ScrapeHelper-PRIVATE.zip. Never share or install that one.

Default (2026-11-22, owner's rule via the manager: never ship our dev login): NOTHING of
ScreenScraper's developer access goes in; the helper shows ScreenScraper as "coming soon". The
scan refuses any build that contains the scrapehelper_dev module unless it was asked for.

PyInstaller one-folder (starts faster than one-file), in the same venv as the Windows demo
(dist/demo-build/venv-3.11.9: pygame-ce + PyInstaller). Inno Setup would install the whole folder,
e.g. to {app}\\ScrapeHelper, with ScrapeHelper.exe as the shortcut.

What goes in: scrapehelper/ and the parts of cartshelf/ it imports (scraper, library,
systems, logo...), tkinter, https (OpenSSL: the helper downloads), README.txt, and (only with
--with-ffmpeg) ffmpeg's LGPL shared build from dist/demo-build/ffmpeg-dl with its licence.
What never goes in, and --scan proves it: API keys (../steamgrid/.sgdb_key), accounts.json,
the owner's library / pictures / videos, logs, settings.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import make_windows_demo as demo  # noqa: E402  (venv, run, secrets)
from cartshelf.ffmpeg_get import SIZE as FFMPEG_SIZE  # noqa: E402  (the pinned download's size, for the README)

BUILD = ROOT / "dist" / "helper-build"
OUT = ROOT / "dist" / "ScrapeHelper"
ZIP = ROOT / "dist" / "ScrapeHelper.zip"
NAME = "ScrapeHelper"

README = """CartShelf Scrape Helper
========================

Puts cart pictures (and video snaps where the source allows it) onto your CartShelf
SD card. Put the card in your PC, start ScrapeHelper.exe, pick the card, press Start.

- Ports: carts made from SteamGridDB covers inside CartShelf's own cartridge shell.
  Needs your own free SteamGridDB API key (https://www.steamgriddb.com/profile/preferences/api).
  SteamGridDB allows personal, non-commercial use: the art is for your own card only.
- Retro systems: label / box art from ScreenScraper (needs developer access + your
  account), TheGamesDB (needs a key) or libretro's free thumbnails (no account).
  Video snaps come from ScreenScraper only.
- Fit for CartShelf: shrinks very big pictures and turns videos into small silent clips
  the handheld plays smoothly. Your original files stay where they are (a clip you put in
  videos\\ yourself is kept in videos\\_originals).
- Choose covers (after a run): the games with no cover, or only a guess (a ROM hack), with every
  cover your sources have side by side: pick one, skip, or search with another name. Picks stay.
- Send to your phone: a RetroShelf folder with just your art for CartShelf on Android, to copy
  by cable, or onto a card or stick (read back and checked). Never games, log-ins or settings.
- It searches with your own game names from CartShelf (About this game > Name) when you gave one.
- Prefer a full scraping tool? Skraper (https://www.skraper.net/) works with CartShelf too.

Your key is kept on this PC only (%APPDATA%\\RetroShelfHelper). Downloads are cached in
%LOCALAPPDATA%\\RetroShelfHelper so a second run doesn't ask the servers again.

LICENCE
CartShelf is free software under the GNU General Public License, version 3 or later: LICENSE.txt.
The parts it is built from keep their own licences: CREDITS.md lists each one and where its
text is (the licenses folder@FFMPEG_FOLDER@).
@FFMPEG@"""  # RENAME-STEP2: names above (folders, files)

FFMPEG_FETCHED = """
FFmpeg (https://ffmpeg.org) fits videos. This program doesn't include it: the first time a video
needs it, the helper offers to get FFmpeg-Builds' own LGPL build from GitHub (about @MB@ MB, checked
before it is used) into CartShelf's data folder, with its licence and where its source code is.
""".replace("@MB@", str(round(FFMPEG_SIZE / 1e6)))

FFMPEG_NOTE = """
This program includes ffmpeg (https://ffmpeg.org), LGPL build by BtbN
(https://github.com/BtbN/FFmpeg-Builds), unchanged, in the ffmpeg folder. Its licence is
ffmpeg\\LICENSE.txt; its exact version and where its source code is: ffmpeg\\SOURCE.txt.
"""


def outputs(with_dev: bool) -> tuple:
    if with_dev:
        return ROOT / "dist" / (NAME + "-PRIVATE"), ROOT / "dist" / (NAME + "-PRIVATE.zip")
    return OUT, ZIP


def dev_module(with_dev: bool) -> Path | None:
    """ScreenScraper developer access, ONLY for --with-screenscraper-dev: from the owner's own file
    (%APPDATA%/RetroShelfHelper/screenscraper-dev.json, never in the repo), written as a scrambled  [RENAME-STEP2]
    module into the build folder only. Otherwise None and the build folder holds no such module."""
    sys.path.insert(0, str(ROOT))
    from scrapehelper import devkeys
    gen = BUILD / "gen"
    if gen.exists():
        shutil.rmtree(gen)
    if not with_dev:
        print("ScreenScraper developer access: NOT built in (public build)")
        return None
    did, dpw = devkeys.read_local()
    if not (did and dpw):
        raise SystemExit("--with-screenscraper-dev: no developer access in "
                         f"{devkeys.local_file()} (the owner fills it in by hand)")
    gen.mkdir(parents=True)
    (gen / "scrapehelper_dev.py").write_text(devkeys.module_source(did, dpw), encoding="utf-8")
    print("ScreenScraper developer access: built in (scrambled)")
    return gen


DEFAULT_REF = "origin/main"     # manager, 2026-11-22: builds come from PUSHED code only


def committed_source(ref: str = "HEAD") -> Path:
    """scrapehelper/ + cartshelf/ exactly as in `ref` (git archive, a clean export: nothing to clean
    up after) in BUILD/src: the build never picks up anyone's unfinished edits or unpushed commits
    from the shared working folder (2026-11-22: another session's uncommitted formatter.py would
    have gone into the owner's .exe). Prints the commit it exports."""
    import io
    import subprocess
    import tarfile
    src = BUILD / "src"
    if src.exists():
        shutil.rmtree(src)
    src.mkdir(parents=True)
    if ref.startswith("origin/"):
        subprocess.run(["git", "-C", str(ROOT), "fetch", "--quiet", "origin"], timeout=120, check=True)
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", ref + "^{commit}"],
                            capture_output=True, text=True, timeout=60, check=True).stdout.strip()
    print(f"building from {ref} = {commit}")
    tar = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", commit, "scrapehelper", "cartshelf"],
                         capture_output=True, timeout=120, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        members = t.getmembers()
        for m in members:      # our own repo's archive, but check anyway: plain files / folders inside src
            name = Path(m.name)
            if name.is_absolute() or ".." in name.parts or not (m.isfile() or m.isdir()):
                raise SystemExit(f"unexpected entry in git archive: {m.name}")
        t.extractall(src, members=members)
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "scrapehelper", "cartshelf"],
                           capture_output=True, text=True, timeout=60).stdout.strip()
    if dirty:
        print("not included (uncommitted in the working folder):")
        for line in dirty.splitlines():
            print("  " + line)
    unpushed = subprocess.run(["git", "-C", str(ROOT), "log", "--oneline", f"{commit}..HEAD", "--",
                               "scrapehelper", "cartshelf"], capture_output=True, text=True, timeout=60).stdout.strip()
    if unpushed:
        print(f"not included (committed after {ref}):")
        for line in unpushed.splitlines():
            print("  " + line)
    (src / "BUILT_FROM.txt").write_text(f"{ref} {commit}\n", encoding="utf-8")
    return src


def freeze(py: Path, with_dev: bool = False, ref: str = DEFAULT_REF) -> Path:
    BUILD.mkdir(parents=True, exist_ok=True)
    gen = dev_module(with_dev)
    src = committed_source(ref)
    entry = BUILD / "scrapehelper_main.py"
    entry.write_text("import sys\nfrom scrapehelper.__main__ import main\nsys.exit(main())\n",
                     encoding="utf-8")
    cmd = [py, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--noupx",
           "--name", NAME, "--distpath", BUILD / "pyi", "--workpath", BUILD / "work",
           "--specpath", BUILD, "--paths", src,
           "--collect-submodules", "scrapehelper",
           "--hidden-import", "cartshelf.logo",
           "--hidden-import", "cartshelf.app_icon",
           *(["--paths", gen, "--hidden-import", "scrapehelper_dev"] if gen else []),
           "--exclude-module", "unittest", "--exclude-module", "pydoc", "--exclude-module", "numpy",
           "--exclude-module", "setuptools", "--exclude-module", "pip"]
    ico = BUILD / "scrapehelper.ico"        # the helper's own (gold down-arrow), never CartShelf's
    demo.icon(ico, helper=True)
    cmd += ["--icon", ico]
    cmd += demo.version_info(BUILD / "version_info.txt", NAME, "CartShelf Scrape Helper", demo.version_of(Path(src) / "cartshelf" / "__init__.py"))
    demo.run(cmd + [entry], cwd=BUILD)
    return BUILD / "pyi" / NAME


def assemble(frozen: Path, with_ffmpeg: bool, with_dev: bool = False) -> None:
    OUT, ZIP = outputs(with_dev)
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(frozen, OUT)
    note = FFMPEG_FETCHED                  # public downloads don't bundle FFmpeg (owner, 2026-11-28)
    if with_ffmpeg:
        bindir = demo.ffmpeg_bin()          # the build's bin folder
        if bindir is None:
            raise SystemExit("no ffmpeg in dist/demo-build/ffmpeg-dl: build the demo first, or --no-ffmpeg")
        dest = OUT / "ffmpeg"
        dest.mkdir()
        for pattern in demo.FFMPEG_FILES:
            for f in bindir.glob(pattern):
                shutil.copy2(f, dest / f.name)
        if not (dest / "ffmpeg.exe").is_file():
            raise SystemExit("ffmpeg.exe was not copied")
        demo.ffmpeg_texts(dest, bindir)
        note = FFMPEG_NOTE
    if with_dev:
        note += ("\nPRIVATE BUILD with ScreenScraper developer access: for the owner's own use. "
                 "Don't share it.\n")
    (OUT / "README.txt").write_text(README.replace("@FFMPEG@", note).replace(
        "@FFMPEG_FOLDER@", ", the ffmpeg folder" if with_ffmpeg else ""), encoding="utf-8")
    shutil.copy2(ROOT / "CREDITS.md", OUT / "CREDITS.md")
    shutil.copy2(ROOT / "NOTICE.md", OUT / "NOTICE.md")
    import licence_texts                     # LICENSE.txt + licenses/ (Python's, PyInstaller's)
    licence_texts.add(OUT, demo.venv_python())
    if ZIP.exists():
        ZIP.unlink()
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(OUT.rglob("*")):
            if f.is_file():
                z.write(f, f"{NAME}/{f.relative_to(OUT).as_posix()}")


FORBIDDEN_NAMES = {"accounts.json", ".sgdb_key", "settings.json", "covers.json", "_credits.json",
                   "state.json", "config.json", "theme.json"}
FORBIDDEN_EXTS = {".log", ".mp4", ".jpg", ".jpeg", ".sh", ".gba", ".nes", ".sfc", ".zip", ".7z"}


VIEWER = demo.VENV / "Scripts" / "pyi-archive_viewer.exe"


def dev_in_listing(listing: str) -> bool:
    """True if PyInstaller's archive listing names the scrapehelper_dev module."""
    return "scrapehelper_dev" in listing


def embedded_dev(exe: Path) -> bool | None:
    """Whether the built .exe contains ScreenScraper developer access (None: couldn't look)."""
    import subprocess
    if not (VIEWER.is_file() and exe.is_file()):
        return None
    try:
        out = subprocess.run([str(VIEWER), "--list", "--recursive", str(exe)], capture_output=True,
                             text=True, timeout=120).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return dev_in_listing(out) if out else None


def scan(path: Path = ZIP, allow_dev: bool = False) -> bool:
    """Nothing private in the zip: no keys, no accounts, no owner paths, no media, and no
    ScreenScraper developer access unless this is the --with-screenscraper-dev build."""
    bad = []
    out_dir = path.with_suffix("")
    has_dev = embedded_dev(out_dir / (NAME + ".exe"))
    if has_dev is None:
        bad.append(f"{out_dir.name}: couldn't check the .exe for ScreenScraper developer access")
    elif has_dev and not allow_dev:
        bad.append(f"{out_dir.name}: contains ScreenScraper developer access (only for --with-screenscraper-dev)")
    from scrapehelper import devkeys
    dev = {s.encode() for s in devkeys.read_local() if s}     # meant to be in the build (scrambled)
    secrets = [s for s in demo.secrets() if s not in dev] + [s.encode() for s in dev_plain()]
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = info.filename.lower()
            base = name.rsplit("/", 1)[-1]
            if base in FORBIDDEN_NAMES or (os.path.splitext(base)[1] in FORBIDDEN_EXTS
                                           and base != "base_library.zip"):   # Python itself
                bad.append(f"{info.filename}: not allowed")
                continue
            data = z.read(info)
            if any(s in data for s in secrets):
                bad.append(f"{info.filename}: contains a private string")
    for b in bad:
        print("  BAD", b)
    print(f"scan {path.name}: {'OK' if not bad else f'{len(bad)} problems'}")
    return not bad


def dev_plain() -> list:
    """The developer password must never appear as plain text in the build."""
    from scrapehelper import devkeys
    return [s for s in devkeys.read_local()[1:] if len(s) >= 6]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-ffmpeg", action="store_true",
                    help="bundle FFmpeg (the owner's own build only; public downloads fetch it on first need)")
    ap.add_argument("--no-ffmpeg", action="store_true", help="(the default now; kept for older build commands)")
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--ref", default=DEFAULT_REF,
                    help=f"git commit / branch to build from (default {DEFAULT_REF}: pushed code only)")
    ap.add_argument("--with-screenscraper-dev", action="store_true",
                    help="PRIVATE build with the owner's ScreenScraper developer access (never share)")
    a = ap.parse_args()
    out, zpath = outputs(a.with_screenscraper_dev)
    if not a.scan:
        assemble(freeze(demo.venv_python(), a.with_screenscraper_dev, a.ref), a.with_ffmpeg and not a.no_ffmpeg,
                 a.with_screenscraper_dev)
        mb = zpath.stat().st_size / 1e6
        print(f"built {out} and {zpath.name} ({mb:.1f} MB)")
    return 0 if scan(zpath, allow_dev=a.with_screenscraper_dev) else 1


if __name__ == "__main__":
    sys.exit(main())
