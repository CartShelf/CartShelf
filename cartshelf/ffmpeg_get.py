"""FFmpeg on first need, never bundled in public downloads (owner, 2026-11-28: "Don't bundle it").

The bundled LGPL build carries about fifty libraries whose source we would have to offer. Instead, the first time a video
feature needs ffmpeg (video previews, Steam trailers, the Scrape Helper's clips), CartShelf PC and the Scrape Helper ask in
one inline line, "Video previews need FFmpeg (about 78 MB, from FFmpeg-Builds on GitHub). Get it?" Yes / Not now, and on Yes
fetch FFmpeg-Builds' own release, unchanged:

  * one pinned file (URL, SIZE, SHA256 below): the same LGPL shared build the bundled one was (n9.0.2-61-gd59078794d,
    2026-11-21), checked byte for byte; anything else is thrown away and nothing is installed;
  * in <data>/ffmpeg/: bin/ (ffmpeg.exe and its DLLs only, nothing else out of the zip), its LICENSE.txt, SOURCE.txt
    (where it came from, the exact source); <data> is CartShelf PC's own data folder, so the app and the helper find
    the same copy (video.ffmpeg: today's search order first, then this);
  * the user's answer is remembered in <data>/ffmpeg/choice.json; "Not now" means no videos, nothing else changes;
  * the download runs off the window's thread with progress, every read has a timeout, and offline / a wrong file /
    a full disk end with a sentence and no half-installed folder.

This module never starts by itself: Fetch only runs when a window calls start() after the user's Yes.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile

from . import safe_fs
from pathlib import Path

VERSION = "n9.0.2-61-gd59078794d"
URL = ("https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-11-21-12-37/"
       "ffmpeg-n9.0.2-61-gd59078794d-win64-lgpl-shared-9.0.zip")
SIZE = 77_746_690
SHA256 = "499fa5e468f9ea6a4d38647f81f9ca4a9ac33655f30faf54b7a800ca9f4d6e5f"   # FFmpeg-Builds' own checksums.sha256
SOURCE_CODE = "https://github.com/FFmpeg/FFmpeg/tree/d59078794d"
BUILD_SCRIPTS = "https://github.com/FFmpeg-Builds/FFmpeg-Builds"
ASK = (f"Video previews need FFmpeg (about {round(SIZE / 1e6)} MB, from FFmpeg-Builds on GitHub). Get it?")
TIMEOUT = 30                    # seconds for each read; a stalled download ends instead of hanging
CHUNK = 1 << 16
FOLDER = "ffmpeg"
CHOICE = "choice.json"
KEEP = ("ffmpeg.exe", ".dll")   # out of the zip's bin/: these only (no ffplay / ffprobe, nothing outside bin/)

_ROOT: list = []                # set by the app (cfg.data_dir) or the helper (cards.pc_data())


def use(data_dir) -> None:
    """Where CartShelf PC's data folder is (called once at start)."""
    _ROOT[:] = [Path(data_dir)]


def data_root() -> Path:
    if _ROOT:
        return _ROOT[0]
    env = os.environ.get("CARTSHELF_PC_DATA")                       # tests, and the helper's own override
    if env:
        return Path(env)
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "RetroShelf"  # RENAME-STEP2


def folder() -> Path:
    return data_root() / FOLDER


def installed() -> str | None:
    """The fetched ffmpeg.exe, when it's there whole (a half-done one never is: bin/ appears last)."""
    exe = folder() / "bin" / "ffmpeg.exe"
    return str(exe) if exe.is_file() else None


def choice() -> str:
    """"yes", "not now" or "" (never asked)."""
    try:
        got = json.loads((folder() / CHOICE).read_text(encoding="utf-8")).get("choice", "")
        return got if got in ("yes", "not now") else ""
    except (OSError, ValueError, AttributeError):
        return ""


def set_choice(value: str) -> None:
    folder().mkdir(parents=True, exist_ok=True)
    tmp = folder() / (CHOICE + ".part")
    tmp.write_text(json.dumps({"choice": value, "date": time.strftime("%Y-%m-%d")}), encoding="utf-8")
    safe_fs.replace(tmp, folder() / CHOICE)


def should_ask() -> bool:
    """The inline line shows when ffmpeg is needed, none is found and the user hasn't said "Not now"."""
    return installed() is None and choice() != "not now"


class Fetch(threading.Thread):
    """The download, off the window's thread. Read .done / .total / .state / .message; cancel() stops it.
    state: "downloading", "checking", "unpacking", then "done" or "failed"."""

    def __init__(self, url: str = URL, size: int = SIZE, sha256: str = SHA256, opener=None):
        super().__init__(daemon=True)
        self.url, self.size, self.sha256 = url, size, sha256
        self.opener = opener or (lambda u: urllib.request.urlopen(
            urllib.request.Request(u, headers={"User-Agent": "CartShelf"}), timeout=TIMEOUT))
        self.done, self.total = 0, size
        self.state, self.message = "downloading", ""
        self._cancel = threading.Event()     # (not _stop: threading.Thread has its own)

    def cancel(self):
        self._cancel.set()

    def run(self):
        base = folder()
        part = base / "download.part"
        unpack = base / "bin.part"
        try:
            base.mkdir(parents=True, exist_ok=True)
            self._download(part)
            self.state = "checking"
            if self._digest(part) != self.sha256:
                raise ValueError("the downloaded file isn't the one FFmpeg-Builds published (its check failed)")
            self.state = "unpacking"
            self._unpack(part, unpack)
            if (base / "bin").exists():
                shutil.rmtree(base / "bin")
            safe_fs.replace(unpack, base / "bin")                 # bin/ appears only now, whole
            self._texts(base)
            self.state, self.message = "done", "FFmpeg is ready: video previews work now."
        except InterruptedError:
            self.state, self.message = "failed", "Stopped. Nothing was installed."
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            self.state, self.message = "failed", ("Couldn't reach GitHub (offline?). Nothing was installed; try "
                                                  f"again later. ({getattr(exc, 'reason', exc)})")
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            self.state, self.message = "failed", f"FFmpeg couldn't be installed: {exc}. Nothing was changed."
        finally:
            part.unlink(missing_ok=True)
            if unpack.exists():
                shutil.rmtree(unpack, ignore_errors=True)

    def _download(self, part: Path):
        with self.opener(self.url) as r, part.open("wb") as out:
            while True:
                if self._cancel.is_set():
                    raise InterruptedError
                piece = r.read(CHUNK)
                if not piece:
                    break
                self.done += len(piece)
                if self.done > self.size:
                    raise ValueError("the download is bigger than FFmpeg-Builds' file")
                out.write(piece)
        if self.done != self.size:
            raise ValueError("the download stopped part way")

    @staticmethod
    def _digest(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for piece in iter(lambda: f.read(1 << 20), b""):
                h.update(piece)
        return h.hexdigest()

    @staticmethod
    def _unpack(zpath: Path, dest: Path):
        """Only <top>/bin/ffmpeg.exe and <top>/bin/*.dll, plus <top>/LICENSE.txt; flat names only (no paths out)."""
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        with zipfile.ZipFile(zpath) as z:
            tops = {n.split("/")[0] for n in z.namelist() if n.count("/") == 2 and n.endswith("/bin/ffmpeg.exe")}
            if len(tops) != 1:
                raise ValueError("there was no single ffmpeg.exe in it")
            top = tops.pop()
            for info in z.infolist():
                parts = info.filename.replace("\\", "/").split("/")
                if info.is_dir() or len(parts) != 3 or parts[0] != top or parts[1] != "bin":
                    continue
                name = parts[2]
                if name != os.path.basename(name) or name in ("", ".", "..") or not name.lower().endswith(KEEP):
                    continue
                with z.open(info) as src, (dest / name).open("wb") as out:
                    shutil.copyfileobj(src, out)
            lic = next((i for i in z.infolist() if i.filename == f"{top}/LICENSE.txt"), None)
            if lic is not None:
                (dest.parent / "LICENSE.txt").write_bytes(z.read(lic))
        if not (dest / "ffmpeg.exe").is_file():
            raise ValueError("there was no ffmpeg.exe in it")

    def _texts(self, base: Path):
        (base / "SOURCE.txt").write_text(
            f"FFmpeg {VERSION}, unchanged: FFmpeg-Builds' win64 LGPL shared build of 2026-11-21, downloaded on "
            f"{time.strftime('%Y-%m-%d')} from\n{self.url}\n(sha256 {self.sha256}). CartShelf doesn't distribute FFmpeg: "
            f"this copy came straight from FFmpeg-Builds. Its licence: LICENSE.txt here (LGPL).\n"
            f"Source code of exactly this version: {SOURCE_CODE}\nHow it was built: {BUILD_SCRIPTS}\n",
            encoding="utf-8")
