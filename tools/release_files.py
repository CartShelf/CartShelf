"""The files a release uploads under names that never change, each with its SHA-256 (2026-11-28; the site links to
.../releases/latest/download/<name>). The last step of the PC build, after make_pc and the installer:

    python tools/make_pc.py
    ISCC installer\\CartShelf-PC.iss /DAppVersion=<version>
    python tools/make_port.py --release    (the handheld's dist/cartshelf.zip)
    python tools/release_files.py          -> dist/release/CartShelf-PC.zip         + .sha256
                                              dist/release/CartShelf-PC-Setup.exe   + .sha256
                                              dist/release/cartshelf.zip            + .sha256   (the handheld)

The handheld's cartshelf.zip is what CartShelf's own update on the handheld downloads (cartshelf/self_update.py: the latest
release's cartshelf.zip, used only when its SHA-256 matches cartshelf.zip.sha256; owner, 2026-12-01), so it goes out with every release
and must be this version. The versioned installer in dist/installer stays. All the files or none: the ones from before are removed first, and
nothing is written when the zip fails make_pc's scan, when it carries an ffmpeg folder (a public build never does: the
owner's own build with ffmpeg must not go out), when this version's installer isn't there, or when the installer is
older than the zip (made from an earlier build). A .sha256 is the line `sha256sum -c` reads.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_pc  # noqa: E402

ZIP_NAME = "CartShelf-PC.zip"
SETUP_NAME = "CartShelf-PC-Setup.exe"
HANDHELD_NAME = "cartshelf.zip"          # make_port.py; self_update.ASSET
NAMES = (ZIP_NAME, ZIP_NAME + ".sha256", SETUP_NAME, SETUP_NAME + ".sha256", HANDHELD_NAME, HANDHELD_NAME + ".sha256")


class Refused(Exception):
    pass


def version() -> str:
    return make_pc.demo.version_of(make_pc.ROOT / "cartshelf" / "__init__.py")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def handheld_version(path: Path) -> str | None:
    """The CartShelf version inside the handheld's zip (cartshelf/app/cartshelf/__init__.py)."""
    import re
    try:
        with zipfile.ZipFile(path) as z:
            text = z.read("cartshelf/app/cartshelf/__init__.py").decode("utf-8")
    except (OSError, KeyError, zipfile.BadZipFile):
        return None
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else None


def is_test_build(path: Path) -> bool:
    """make_port.py without --release: it carries cartshelf/test_build.txt."""
    with zipfile.ZipFile(path) as z:
        return "cartshelf/app/cartshelf/test_build.txt" in z.namelist()


def check(zip_path: Path, setup: Path, handheld: Path | None = None) -> None:
    if handheld is not None:
        if not handheld.is_file():
            raise Refused(f"no handheld zip: {handheld} (python tools/make_port.py --release)")
        if handheld_version(handheld) != version():
            raise Refused(f"{handheld.name} holds CartShelf {handheld_version(handheld)}, not {version()}: run tools/make_port.py --release again")
        if is_test_build(handheld):
            raise Refused(f"{handheld.name} is a test build: run tools/make_port.py --release")
        import make_port
        if make_port.key_problems(handheld):
            raise Refused(f"{handheld.name} carries a key or account file: python tools/make_port.py --release says which")
    if not zip_path.is_file():
        raise Refused(f"no zip: {zip_path} (python tools/make_pc.py)")
    if not setup.is_file():
        raise Refused(f"no installer of this version: {setup} (compile installer/CartShelf-PC.iss with /DAppVersion={version()})")
    if setup.stat().st_mtime < zip_path.stat().st_mtime:
        raise Refused(f"{setup.name} is older than {zip_path.name}: compile the installer again from this build")
    with zipfile.ZipFile(zip_path) as z:
        if any("ffmpeg" in n.lower().split("/")[:-1] for n in z.namelist()):
            raise Refused(f"{zip_path.name} carries an ffmpeg folder: not a public build")
    if not make_pc.scan(zip_path):
        raise Refused(f"{zip_path.name} failed its scan")


def write(zip_path: Path, setup: Path, out: Path, handheld: Path | None = None) -> dict:
    """The files in `out` (four, six with the handheld's zip); {name: sha256}. Raises Refused, with none of them left in `out`."""
    for name in NAMES:                                  # never a stale file beside a new one, nor after a refusal
        (out / name).unlink(missing_ok=True)
    check(zip_path, setup, handheld)
    out.mkdir(parents=True, exist_ok=True)
    sums = {}
    try:
        for source, name in ((zip_path, ZIP_NAME), (setup, SETUP_NAME)) + (((handheld, HANDHELD_NAME),) if handheld else ()):
            part = out / (name + ".part")
            shutil.copyfile(source, part)
            os.replace(part, out / name)
            sums[name] = sha256(out / name)             # (of the copy: what is uploaded)
            if sums[name] != sha256(source):
                raise Refused(f"the copy of {source.name} isn't the same as its source")
            (out / (name + ".sha256")).write_bytes(f"{sums[name]}  {name}\n".encode("ascii"))
    except BaseException:
        for name in NAMES:
            (out / name).unlink(missing_ok=True)
        raise
    return sums


def main() -> int:
    dist = make_pc.DIST
    try:
        sums = write(make_pc.ZIP, dist / "installer" / f"CartShelf-PC-Setup-{version()}.exe", dist / "release",
                     dist / HANDHELD_NAME)
    except Refused as why:
        print("NO RELEASE FILES:", why)
        return 1
    for name, digest in sums.items():
        print(f"{digest}  {dist / 'release' / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
