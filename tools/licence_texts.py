"""The licence texts every Windows build carries (licence pass, 2026-11-25; CREDITS.md says what each part is).

    <build>/LICENSE.txt                    CartShelf's own licence: the GNU GPL, version 3 or later (the repository's LICENSE)
    <build>/licenses/Python-LICENSE.txt    Python's licence, with the texts of what its Windows build carries
                                           (OpenSSL, bzip2, libffi, Tcl/Tk, zlib, expat, ...), from the build's Python
    <build>/licenses/PyInstaller-COPYING.txt   PyInstaller's licence, with its bootloader exception
    <build>/licenses/pygame-ce/            pygame-ce's LGPL-2.1 and the licences of SDL and the libraries in its wheel, word for word
                                           from pygame-ce's own source archive (PYGAME_SDIST, sha256-pinned; a download kept out of git)
FFmpeg's own texts lie in <build>/ffmpeg (make_windows_demo.ffmpeg_texts); Tcl/Tk's in _internal/_tk_data/license.terms.
What a build carries that has no text here yet is listed in CREDITS.md ("Texts not included yet").

Used by tools/make_pc.py and tools/make_scrape_helper.py; the handheld zip (tools/make_port.py) carries LICENSE itself.
Reads only: the repository, the build's Python and its PyInstaller. A missing text stops the build (no half-licensed build).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LICENSE = ROOT / "LICENSE"
# pygame-ce's source archive (https://pypi.org/project/pygame-ce/2.5.8/#files), the same version as the build's wheel
PYGAME_SDIST = ROOT / "dist" / "demo-build" / "pygame-ce-source" / "pygame_ce-2.5.8.tar.gz"
PYGAME_SDIST_SHA256 = "3c8e69088ead310037972c391306ea58e74d7296b35d1890067749235fd554ba"
# its file -> the name in <build>/licenses/pygame-ce: the parts the Windows wheel carries (SDL2*, freetype, libjpeg, libogg, opus,
# opusfile, libpng, libtiff, libwebp, zlib, portmidi). The archive has none for SDL2_ttf, WavPack, libxmp (CREDITS.md).
PYGAME_TEXTS = {"docs/LGPL.txt": "pygame-ce-LGPL-2.1.txt", **{f"docs/licenses/LICENSE.{n}.txt": f"LICENSE.{n}.txt" for n in (
    "sdl2", "sdl2_image", "sdl2_mixer", "freetype", "jpeg", "ogg-vorbis", "opus", "opusfile", "png", "tiff", "webp", "zlib", "portmidi")}}
# the texts that archive lacks, from each project at the version in the wheel: name -> (address, sha256). Downloaded into
# EXTRA_DIR (the workflow does that by hash); kept out of git (SDL_ttf's names an e-mail address the public gates refuse)
EXTRA_DIR = ROOT / "dist" / "demo-build" / "licence-texts"
EXTRA_TEXTS = {
    "LICENSE.sdl2_ttf.txt": ("https://raw.githubusercontent.com/libsdl-org/SDL_ttf/release-2.24.0/LICENSE.txt",
                             "7826eca0a0f7e591f38dd844e207a200aac81a59b20d8a30c3af8c6282af13e6"),
    "LICENSE.wavpack.txt": ("https://raw.githubusercontent.com/dbry/WavPack/5.6.0/COPYING",
                            "275d65ec11a78d552d078b9c26d950e3075892bca895a415ceaaec33bcfabff9"),
    "LICENSE.libxmp.txt": ("https://raw.githubusercontent.com/libxmp/libxmp/libxmp-4.6.3/README",       # its LICENSE part: MIT
                           "8c8788a928222f9e69377255bc97c00204658bca3f9958d813bd28ae2d5e1729"),
}


class Missing(SystemExit):
    pass


def python_base(py: Path) -> Path:
    """The build Python's install folder (a venv's base_prefix: where its LICENSE.txt lies)."""
    out = subprocess.run([str(py), "-c", "import sys; print(sys.base_prefix)"], capture_output=True, text=True,
                         timeout=60, check=True).stdout.strip()
    return Path(out)


def pyinstaller_copying(py: Path) -> Path | None:
    """PyInstaller's COPYING.txt in the build venv (its wheel keeps it in the dist-info folder)."""
    out = subprocess.run([str(py), "-c", "import importlib.metadata as m; d = m.distribution('pyinstaller'); "
                                         "print(next((str(d.locate_file(f)) for f in d.files or () "
                                         "if f.name.upper().startswith('COPYING')), ''))"],
                         capture_output=True, text=True, timeout=60, check=True).stdout.strip()
    return Path(out) if out else None


def pygame_texts(sdist: Path = None, sha256: str | None = PYGAME_SDIST_SHA256) -> dict:
    """{name: bytes} of PYGAME_TEXTS from pygame-ce's source archive, read only (nothing unpacked to disk, nothing run).
    A missing archive, another hash or a missing text stops the build."""
    import hashlib
    import tarfile
    sdist = Path(sdist) if sdist is not None else PYGAME_SDIST
    if not sdist.is_file():
        raise Missing(f"pygame-ce's source archive not found: {sdist} (its licence texts go into every Windows build)")
    if sha256 and hashlib.sha256(sdist.read_bytes()).hexdigest() != sha256:
        raise Missing(f"{sdist}: not the pinned pygame-ce source archive (sha256)")
    out = {}
    with tarfile.open(sdist) as t:
        for m in t.getmembers():
            rel = m.name.split("/", 1)[1] if "/" in m.name else m.name
            if m.isfile() and rel in PYGAME_TEXTS:
                out[PYGAME_TEXTS[rel]] = t.extractfile(m).read()
    gone = sorted(set(PYGAME_TEXTS.values()) - set(out))
    if gone:
        raise Missing(f"{sdist}: no {', '.join(gone)}")
    return out


def extra_texts(folder: Path = None, check: bool = True) -> dict:
    """{name: bytes} of EXTRA_TEXTS from `folder` (EXTRA_DIR), each with its pinned sha256. Missing or another one: the build stops."""
    import hashlib
    folder = Path(folder) if folder is not None else EXTRA_DIR
    out = {}
    for name, (url, sha) in EXTRA_TEXTS.items():
        p = folder / name
        if not p.is_file():
            raise Missing(f"licence text not found: {p} (from {url})")
        data = p.read_bytes()
        if check and hashlib.sha256(data).hexdigest() != sha:
            raise Missing(f"{p}: not the pinned text from {url} (sha256)")
        out[name] = data
    return out


def add(out: Path, py: Path, base=None, copying=None, pygame=None, extra=None) -> list:
    """Copy the texts into a finished build folder; returns the files written. `base` / `copying` replace the lookups
    (tests)."""
    base = Path(base) if base is not None else python_base(py)
    copying = Path(copying) if copying is not None else pyinstaller_copying(py)
    texts = [(LICENSE, out / "LICENSE.txt"),
             (base / "LICENSE.txt", out / "licenses" / "Python-LICENSE.txt"),
             (copying, out / "licenses" / "PyInstaller-COPYING.txt")]
    for src, _ in texts:
        if src is None or not Path(src).is_file():
            raise Missing(f"licence text not found: {src} (the build would ship without it)")
    pygame = pygame if pygame is not None else pygame_texts()          # before anything is written
    extra = extra if extra is not None else extra_texts()
    written = []
    for src, dst in texts:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        written.append(dst)
    for name, data in sorted(pygame.items()):
        dst = out / "licenses" / "pygame-ce" / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        written.append(dst)
    for name, data in sorted(extra.items()):
        dst = out / "licenses" / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        written.append(dst)
    return written
