"""FFmpeg on first need, never bundled in public downloads (owner, 2026-11-28: "Don't bundle it").

The bundled LGPL build carries about fifty libraries whose source we would have to offer. Instead, the first time a video
feature needs ffmpeg (video previews, Steam trailers, the Scrape Helper's clips), CartShelf PC and the Scrape Helper ask in
one inline line, "Video previews need FFmpeg (about N MB, from FFmpeg-Builds on GitHub). Get it?" (N from SIZE) Yes / Not now, and on Yes
fetch FFmpeg-Builds' own release, unchanged:

  * one pinned file (the PIN block below: URL, SIZE, SHA256): an LGPL shared win64 build from a dated FFmpeg-Builds
    release, checked byte for byte; anything else is thrown away and nothing is installed. tools/ffmpeg_repin.py moves
    the pin to a newer release (it rewrites that block only; it asks the network only when run, never at start);
  * in <data>/ffmpeg/: bin/ (ffmpeg.exe and its DLLs only, nothing else out of the zip), its LICENSE.txt, SOURCE.txt
    (where it came from, the exact source); <data> is CartShelf PC's own data folder, so the app and the helper find
    the same copy (video.ffmpeg: today's search order first, then this). Since the rename (2026-11-29) that is
    %APPDATA%\\CartShelf; a copy fetched into the old %APPDATA%\\RetroShelf\\ffmpeg is still used (and its answer still
    counts), so nobody downloads it twice;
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

# -- PIN (tools/ffmpeg_repin.py rewrites these lines only) --
VERSION = "n9.1-7-gb19b76de55"
BUILT = "2026-11-29"
URL = ("https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-11-29-12-41/"
       "ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-shared-9.1.zip")
SIZE = 82_792_908
SHA256 = "5f152750d3d12fe64f80c370be7b20846f5fb1f623e5fd114f3529fd21b31361"   # FFmpeg-Builds' own checksums.sha256
SOURCE_CODE = "https://github.com/FFmpeg/FFmpeg/tree/b19b76de55"
# -- end of PIN --
BUILD_SCRIPTS = "https://github.com/FFmpeg-Builds/FFmpeg-Builds"
ASK = (f"Video previews need FFmpeg (about {round(SIZE / 1e6)} MB, from FFmpeg-Builds on GitHub). Get it?")
TIMEOUT = 30                    # seconds for each read; a stalled download ends instead of hanging
CHUNK = 1 << 16
FOLDER = "ffmpeg"
CHOICE = "choice.json"
NEW_HOME, OLD_HOME = "CartShelf", "RetroShelf"   # %APPDATA% folders after / before the rename  # RENAME-STEP2 (old name kept)
KEEP = ("ffmpeg.exe", ".dll")   # out of the zip's bin/: these only (no ffplay / ffprobe, nothing outside bin/)

_ROOT: list = []                # set by the app (cfg.data_dir) or the helper (cards.pc_data())


def use(data_dir) -> None:
    """Where CartShelf PC's data folder is (called once at start, by main.py for PC builds only)."""
    _ROOT[:] = [Path(data_dir)]


def in_use() -> bool:
    """True only in CartShelf PC (it called use()). The handheld and Android builds never do, so the app's video search
    (video.ffmpeg) never looks in %APPDATA% for them; the Scrape Helper, PC only, asks installed() itself."""
    return bool(_ROOT)


def _appdata() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")


def data_root() -> Path:
    """CartShelf PC's data folder: the app's own (use), else %APPDATA%\\CartShelf; the old %APPDATA%\\RetroShelf only while
    it is the only one (a CartShelf not started since the rename moves it there itself: pc/data_move.py; the same rule
    as the helper's cards.pc_data)."""
    if _ROOT:
        return _ROOT[0]
    env = os.environ.get("CARTSHELF_PC_DATA")                       # tests, and the helper's own override
    if env:
        return Path(env)
    new, old = _appdata() / NEW_HOME, _appdata() / OLD_HOME
    return new if new.is_dir() or not old.is_dir() else old


def folder() -> Path:
    """Where a new download goes (and its answer is saved)."""
    return data_root() / FOLDER


def _folders() -> list:
    """Where a fetched copy may be: the data folder's, then the old %APPDATA%\\RetroShelf one (fetched there before the
    rename, or by a helper from before it, after the move): used where it is, never fetched twice."""
    out = [folder()]
    old = _appdata() / OLD_HOME / FOLDER
    if os.path.normcase(os.path.abspath(old)) != os.path.normcase(os.path.abspath(out[0])):
        out.append(old)
    return out


def installed() -> str | None:
    """The fetched ffmpeg.exe, when it's there whole (a half-done one never is: bin/ appears last)."""
    for f in _folders():
        exe = f / "bin" / "ffmpeg.exe"
        if exe.is_file():
            return str(exe)
    return None


def choice() -> str:
    """"yes", "not now" or "" (never asked): the data folder's answer, else the one given before the rename."""
    for f in _folders():
        try:
            got = json.loads((f / CHOICE).read_text(encoding="utf-8")).get("choice", "")
        except (OSError, ValueError, AttributeError):
            continue
        if got in ("yes", "not now"):
            return got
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
            f"FFmpeg {VERSION}, unchanged: FFmpeg-Builds' win64 LGPL shared build of {BUILT}, downloaded on "
            f"{time.strftime('%Y-%m-%d')} from\n{self.url}\n(sha256 {self.sha256}). CartShelf doesn't distribute FFmpeg: "
            f"this copy came straight from FFmpeg-Builds. Its licence: LICENSE.txt here (LGPL).\n"
            f"Source code of exactly this version: {SOURCE_CODE}\nHow it was built: {BUILD_SCRIPTS}\n",
            encoding="utf-8")
