"""RetroAchievements badge pictures for the per-game Achievements page (owner's pick B, 2026-12-01: "use the real RA badges").

Each achievement's BadgeName (saved by ra_progress.fetch_game_detail as "badge") names two small PNGs on RA's media site:
  https://media.retroachievements.org/Badge/<name>.png        the badge in colour (earned)
  https://media.retroachievements.org/Badge/<name>_lock.png   RA's own greyed badge (locked)
They are kept in <data folder>/achievements/badges/ (never in the program's folder), fetched once each by one background
thread when a game's page opens with some missing, a short pause between requests: every colour picture first (a locked
tile can grey its colour picture meanwhile), then RA's locked ones. A page's pictures go ahead of the background
prefetch's (ra_menus.prefetch: recently played games, after a progress update), which waits longer between files. No key
is sent (the media site needs none) and no address is logged, only counts. Offline, or a picture not there yet: ra_look draws its own tile instead.
A name is only ever used when it is plain letters, digits, _ or - (it becomes a file name). A download is kept only when
it is a PNG under MAX_BYTES. Before a game starts, `cancel` stops the thread (no network while an emulator runs).
"""
from __future__ import annotations

import logging
import os
import re
import threading         # (urllib: inside http_get, only when a badge is fetched; not at every start, ra_progress.py)
from pathlib import Path

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
from . import safe_fs

log = logging.getLogger(__name__)

MEDIA = "https://media.retroachievements.org/Badge/"
NAME_OK = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
MAX_BYTES = 256 * 1024       # a badge is 64 x 64 (a few KB); anything far bigger is not one
PAUSE = 0.25                 # seconds between two downloads (our choice: polite to the media site)
BG_PAUSE = 1.0               # ... between two of the background prefetch's
GIVE_UP = 3                  # this many failures in a row (offline, Wi-Fi off): stop until the page opens again
TIMEOUT = 10


def ok_name(name) -> bool:
    return isinstance(name, str) and bool(NAME_OK.match(name))


def folder(data_dir) -> Path:
    return Path(data_dir) / "achievements" / "badges"


def file_name(name: str, locked: bool) -> str:
    return f"{name}_lock.png" if locked else f"{name}.png"


def url(name: str, locked: bool) -> str:
    return MEDIA + file_name(name, locked)


def http_get(address: str, timeout: float = TIMEOUT) -> tuple:
    """(status, body). Network errors -> (0, b""): the caller counts a failure (no address in any text)."""
    import urllib.error
    import urllib.request
    from .ra_progress import USER_AGENT
    req = urllib.request.Request(address, headers={"User-Agent": USER_AGENT, "Accept": "image/png"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, b""


GET = http_get               # tests put a fake here


_have: dict = {}             # folder -> set of file names there (read once, then kept up to date by the downloader)
_lock = threading.Lock()


def have(data_dir) -> set:
    """The badge files saved so far (one directory read per folder; the downloader adds to it)."""
    key = str(folder(data_dir))
    with _lock:
        got = _have.get(key)
        if got is None:
            try:
                got = {n for n in os.listdir(key) if n.endswith(".png")}
            except OSError:
                got = set()
            _have[key] = got
        return got


def path_if_saved(data_dir, name, locked: bool) -> Path | None:
    if not ok_name(name):
        return None
    fn = file_name(name, locked)
    return folder(data_dir) / fn if fn in have(data_dir) else None


def missing(data_dir, names) -> list:
    """(name, locked) pairs not saved yet, each once: every colour picture in the order given, then the locked ones
    (owner 2026-12-01, "load kinda slow": a tile shows its real badge after one download, not two)."""
    there, seen, wanted = have(data_dir), set(), []
    for name in names:
        if ok_name(name) and name not in seen:
            seen.add(name)
            wanted.append(name)
    return [(name, locked) for locked in (False, True) for name in wanted if file_name(name, locked) not in there]


def _save(data_dir, name: str, locked: bool, body: bytes) -> bool:
    if not body.startswith(b"\x89PNG\r\n\x1a\n") or len(body) > MAX_BYTES:
        return False
    d = folder(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    fn = file_name(name, locked)
    tmp = d / (fn + ".part")
    tmp.write_bytes(body)
    safe_fs.replace(tmp, d / fn)           # (retried: Windows may hold it open)
    with _lock:
        _have.setdefault(str(d), set()).add(fn)
    return True


_pics: dict = {}


def picture(data_dir, name, locked: bool, d: int):
    """A saved badge at d x d with rounded corners, or None: locked = RA's own greyed one (_lock), else the colour one
    greyed here; cached. (ra_look draws, this loads: ra_look itself never reads a picture file.)"""
    path, grey = path_if_saved(data_dir, name, locked), False
    if path is None and locked:
        path, grey = path_if_saved(data_dir, name, False), True
    if path is None:
        return None
    key = (str(path), int(d), grey)
    if key in _pics:
        return _pics[key]
    if len(_pics) > 400:
        _pics.clear()
    try:
        img = pygame.image.load(str(path))
        img = img.convert_alpha() if pygame.display.get_surface() is not None else img
        img = pygame.transform.smoothscale(img, (d, d))
        if grey:
            img = pygame.transform.grayscale(img)
            img.fill((120, 120, 120), special_flags=pygame.BLEND_MULT)
        out = pygame.Surface((d, d), pygame.SRCALPHA)
        out.blit(img, (0, 0))
        mask = pygame.Surface((d, d), pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=max(2, d // 10))
        out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    except (pygame.error, OSError, ValueError):
        log.info("a badge picture could not be read: %s", Path(path).name)
        out = None
    _pics[key] = out
    return out


class Downloader:
    """One background thread per data folder; `want(names)` adds what is missing to its queue: a page's ahead of the
    background prefetch's (`background=True`, at most `cap` files, BG_PAUSE between them)."""

    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self._queue: list = []
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._mu = threading.Lock()
        self.saved = self.failed = 0

    def want(self, names, background: bool = False, cap: int | None = None) -> int:
        """Queue the missing pictures of `names`; starts the thread when needed. Returns how many were queued (a page's
        pictures already waiting as background ones count too: they move to the front)."""
        todo = missing(self.data_dir, names)
        if cap is not None:
            todo = todo[:max(0, cap)]
        with self._mu:
            if background:
                queued = {(n, lk) for n, lk, _ in self._queue}
                new = [(n, lk, True) for n, lk in todo if (n, lk) not in queued]
                self._queue.extend(new)
            else:
                mine = set(todo)
                new = [(n, lk, False) for n, lk in todo]
                self._queue[:] = new + [q for q in self._queue if (q[0], q[1]) not in mine]
            if new and (self._thread is None or not self._thread.is_alive()):
                self._stop.clear()
                self._thread = threading.Thread(target=self._run, name="ra-badges", daemon=True)
                self._thread.start()
        return len(new)

    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def cancel(self) -> None:
        self._stop.set()
        with self._mu:
            self._queue.clear()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self) -> None:
        saved = failed = in_a_row = 0
        while not self._stop.is_set():
            with self._mu:
                if not self._queue:
                    break
                name, locked, background = self._queue.pop(0)
            status, body = GET(url(name, locked))
            try:
                good = status == 200 and _save(self.data_dir, name, locked, body)
            except OSError as exc:
                log.warning("badge not saved: %s", type(exc).__name__)
                good = False
            if good:
                saved, in_a_row = saved + 1, 0
            else:
                failed, in_a_row = failed + 1, in_a_row + 1
                if in_a_row >= GIVE_UP:
                    with self._mu:
                        self._queue.clear()
                    break
            pause = BG_PAUSE if background else PAUSE
            if pause:
                self._stop.wait(pause)
        self.saved += saved
        self.failed += failed
        log.info("achievement badges: %d saved, %d not", saved, failed)     # counts only, never an address


_downloaders: dict = {}


def downloader(data_dir) -> Downloader:
    """The data folder's one downloader (the UI and the prefetch, on a job's thread, share it)."""
    key = str(Path(data_dir).resolve())
    with _lock:
        if key not in _downloaders:
            _downloaders[key] = Downloader(data_dir)
        return _downloaders[key]


def cancel_all() -> None:
    for d in _downloaders.values():
        d.cancel()


def forget() -> None:
    """Tests: no saved folder lists, no downloaders."""
    cancel_all()
    for d in _downloaders.values():
        d.wait(5)
    _downloaders.clear()
    _pics.clear()
    with _lock:
        _have.clear()
