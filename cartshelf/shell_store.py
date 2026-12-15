"""Tinted cart shells kept on disk (owner's pick B, 2026-12-02: Shuffle on the handheld).

A shell is a blank cart picture tinted in a colour and finish (art.tinted_cart / shells.tint): 35-100 ms of CPU each on the RG SP
(bench 2026-11-24), 60 ms on average in the Shuffle smoke run of 2026-12-02. They were kept only in memory (shells.SHELLS), so a
shuffled shelf tinted ~20 of them again at every start (1158 ms). Here each one is kept as raw RGBA (no decoding, about 10-20 ms
to read back on the SP): 8 bytes of size, the pixels, then a CRC32 of both (VERSION 2, 2026-12-03). A file that is short, long or
fails its CRC (a power cut, a bad card) is never drawn: the shell is made again and the file written over. Each file is written
to a .part, flushed to the card (fsync) and only then renamed, so a power cut leaves no half file under the real name.

  * The key: the shape, height, colour and finish, the cart picture it was made from (its path and a hash of its bytes) and a hash of
    the tinting code (shells.py, shell_finish.py, this file's VERSION). A new colour, shape, picture or tint is a new file; nothing
    old is ever used for it.
  * Bounded: at most MB megabytes; past that the least recently used go first. Unused for STALE_DAYS days: removed.
  * Never written while a game runs (art.ArtCache.paused: the handheld's games come first) and only where a cache folder exists.
  * Written off the main thread (SP v5 bench, 2026-12-03: a save took 164 ms of a ports frame): save() copies the pixels (well
    under a millisecond) and the "shell-writer" thread writes them to the card. Until then load() finds them in memory; a game
    starting holds the writes until it ends; CartShelf stopping waits for them (flush, at most FLUSH_S). Only in the running app
    (App.run): tests and tools write in save() itself, so nothing is left writing into a folder they remove.
  * index.json beside them: name -> [bytes, last day used]; written when a shell is added and when CartShelf stops (flush). A damaged
    index is rebuilt from the files.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import struct
import threading
import time
import zlib
from pathlib import Path

log = logging.getLogger(__name__)

VERSION = 2                 # 2: the CRC32 at the end (a new file name for every shell: v1's are never read, they age out)
MB = 24
STALE_DAYS = 30
INDEX = "index.json"

_folder: list = [None]
_lock = threading.Lock()
_index: dict = {}
_loaded = [False]
_dirty = [False]
PAUSED = [False]            # art.ArtCache.paused mirrors into this: no writing while a game runs
_sigs: dict = {}
BACKGROUND = [False]        # the card writes on the shell-writer thread: App.run turns it on (tests and tools: in save() itself)
PENDING_MB = 16             # shells made but not on the card yet, at most (past it a shell stays in memory only)
FLUSH_S = 2.0               # CartShelf stopping waits this long, at most, for them
_wake = threading.Condition(_lock)
_pending: dict = {}         # name -> (folder, size, the file's bytes)
_writing = [None]           # the name the writer has under way
_writer: list = [None]


def use(folder) -> None:
    """Where shells are kept (None: memory only). art.ArtCache sets it from its cache folder."""
    with _lock:
        _folder[0] = Path(folder) if folder else None
        _index.clear()
        _loaded[0] = False
        _dirty[0] = False
        _pending.clear()                     # (for the old folder: not written there any more)


def _today() -> int:
    return int(time.time() // 86400)


def _code_sig() -> str:
    sig = _sigs.get("code")
    if sig is None:
        h = hashlib.sha1(str(VERSION).encode())
        here = Path(__file__).resolve().parent
        for name in ("shells.py", "shell_finish.py"):
            try:
                h.update((here / name).read_bytes())
            except OSError:
                h.update(name.encode())
        sig = _sigs["code"] = h.hexdigest()[:12]
    return sig


def _picture_sig(media: str) -> str:
    """The cart picture the shell is made from: path + a hash of its bytes (a new picture: new shells)."""
    from . import art
    found = next(iter(art._candidates(media)), None)
    if found is None:
        return "drawn"
    path = found[0]
    key = ("pic", str(path))
    sig = _sigs.get(key)
    if sig is None:
        try:
            sig = f"{path}:{hashlib.sha1(path.read_bytes()).hexdigest()[:12]}"
        except OSError:
            sig = f"{path}:?"
        _sigs[key] = sig
    return sig


def name_for(key) -> str:
    """The file for a shells.SHELLS key (media, height, colour hex, finish)."""
    media, h, hexcol, finish = key
    text = f"{VERSION}|{media}|{int(h)}|{hexcol}|{finish}|{_picture_sig(media)}|{_code_sig()}"
    return f"{media}-{int(h)}-{hashlib.sha1(text.encode()).hexdigest()[:20]}.rsc"


def _load_index(folder: Path) -> None:
    if _loaded[0]:
        return
    _loaded[0] = True
    try:
        got = json.loads((folder / INDEX).read_text(encoding="utf-8"))
        if isinstance(got, dict):
            _index.update({k: v for k, v in got.items() if isinstance(v, list) and len(v) == 2})
    except (OSError, ValueError):
        pass
    try:                                     # files the index doesn't know (it was damaged or not written): counted as used today
        for p in folder.glob("*.rsc"):
            if p.name not in _index:
                _index[p.name] = [p.stat().st_size, _today()]
                _dirty[0] = True
    except OSError:
        pass
    stale = [n for n, (_, day) in _index.items() if _today() - day > STALE_DAYS]
    for n in stale:
        _remove(folder, n)


def _remove(folder: Path, name: str) -> None:
    _index.pop(name, None)
    _dirty[0] = True
    try:
        (folder / name).unlink(missing_ok=True)
    except OSError:
        pass


def load(key):
    """The shell from disk, or None (no folder, not kept, unreadable)."""
    folder = _folder[0]
    if folder is None:
        return None
    name = name_for(key)
    path = folder / name
    with _lock:
        _load_index(folder)                  # (the first touch of a run also removes the stale ones)
        waiting = _pending.get(name)
    if waiting is not None:                  # made this run, not on the card yet
        return _from_bytes(waiting[2])
    try:
        if not path.is_file():
            return None
        surf = _read_file(path)
    except (OSError, ValueError):
        return None
    except Exception as exc:  # noqa: BLE001 - something else wrong with it: made again
        log.warning("shell %s unreadable: %s", name, exc)
        return None
    with _lock:
        _load_index(folder)
        entry = _index.get(name)
        if entry is None or entry[1] != _today():
            _index[name] = [path.stat().st_size if entry is None else entry[0], _today()]
            _dirty[0] = True
    return surf


def save(key, surf) -> bool:
    """Keep a shell just made. Not while a game runs; within MB (the least recently used go). True when kept or on its way to the
    card (the shell-writer thread; BACKGROUND False: written here)."""
    folder = _folder[0]
    if folder is None or PAUSED[0]:
        return False
    name = name_for(key)
    w, h = surf.get_size()
    size = 8 + w * h * 4
    if size > MB * 2**20:
        return False
    try:
        from .art import _tobytes
        data = struct.pack("<II", w, h) + _tobytes(surf, "RGBA")     # the pixels now: the shell may be drawn on later
        data += struct.pack("<I", zlib.crc32(data))
        size = len(data)
    except Exception as exc:  # noqa: BLE001 - not kept, still drawn
        log.warning("shell %s not kept: %s", name, exc)
        return False
    if not BACKGROUND[0]:
        return _keep(folder, name, size, data)
    with _wake:
        if name in _pending:
            return True
        if sum(v[1] for v in _pending.values()) + size > PENDING_MB * 2**20:
            return False
        _pending[name] = (folder, size, data)
        if _writer[0] is None or not _writer[0].is_alive():
            _writer[0] = threading.Thread(target=_write_loop, name="shell-writer", daemon=True)
            _writer[0].start()
        _wake.notify_all()
    return True


def _from_bytes(data: bytes):
    from .art import _frombytes
    w, h = struct.unpack("<II", data[:8])
    return _frombytes(data[8:8 + w * h * 4], (w, h), "RGBA")


def _read_file(path: Path):
    """A kept shell, only if whole: its length from its size, and its CRC (ValueError otherwise: made again)."""
    data = path.read_bytes()
    if len(data) < 12:
        raise ValueError("short file")
    w, h = struct.unpack("<II", data[:8])
    if len(data) != 12 + w * h * 4:
        raise ValueError(f"{len(data)} bytes, not {12 + w * h * 4}")
    if struct.unpack("<I", data[-4:])[0] != zlib.crc32(data[:-4]):
        raise ValueError("CRC mismatch")
    return _from_bytes(data)


def _write_bytes(data: bytes, path: Path) -> None:
    """The file from bytes taken earlier: a .part file, on the card (fsync), then renamed."""
    tmp = path.with_name(f"{path.stem}.{os.getpid()}-{threading.get_ident()}.part")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())                 # the bytes on the card before the name: a power cut leaves no half file
    try:
        from . import safe_fs
        safe_fs.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)          # never leave .part files behind
        if not path.exists():
            raise


def _keep(folder: Path, name: str, size: int, data: bytes, index: bool = True) -> bool:
    """On the card and in the index (the least recently used go past MB); the index written too unless `index` is False."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with _lock:
            _load_index(folder)
        _write_bytes(data, folder / name)
    except Exception as exc:  # noqa: BLE001 - a full card, a read-only one: the shell stays in memory only
        log.warning("shell %s not kept: %s", name, exc)
        return False
    with _lock:
        if _folder[0] != folder:                 # moved meanwhile (use): the index is the new folder's
            return True
        _index[name] = [size, _today()]
        _dirty[0] = True
        total = sum(b for b, _ in _index.values())
        if total > MB * 2**20:
            for n in sorted(_index, key=lambda k: _index[k][1]):
                if total <= MB * 2**20 * 0.85 or n == name:
                    continue
                total -= _index[n][0]
                _remove(folder, n)
        if index:
            _write_index(folder)
    return True


def _write_loop() -> None:
    """The shell-writer thread: one shell at a time, oldest first; none while a game runs (looked at again every second); the
    index once nothing more waits."""
    while True:
        with _wake:
            while not _pending or PAUSED[0]:
                _wake.wait(1.0 if _pending else None)
            name = next(iter(_pending))
            folder, size, data = _pending[name]
            _writing[0] = name
        try:
            if folder == _folder[0]:
                _keep(folder, name, size, data, index=False)
        except Exception as exc:  # noqa: BLE001 - the writer never ends: that shell stays in memory only
            log.warning("shell %s not kept: %s", name, exc)
        finally:
            with _wake:
                if _pending.get(name, (None,))[0] == folder:
                    _pending.pop(name, None)         # (after the write: load() finds it in one place or the other)
                _writing[0] = None
                if not _pending and folder == _folder[0] and _loaded[0]:
                    _write_index(folder)
                _wake.notify_all()


def _write_index(folder: Path) -> None:
    if not _dirty[0]:
        return
    tmp = folder / (INDEX + ".tmp")
    try:
        tmp.write_text(json.dumps(_index), encoding="utf-8")
        from . import safe_fs
        safe_fs.replace(tmp, folder / INDEX)
        _dirty[0] = False
    except OSError as exc:
        log.warning("shell index not written: %s", exc)


def flush(timeout: float | None = None) -> None:
    """The shells still on their way written (waiting at most `timeout`, FLUSH_S by default), then the last-used days
    (ArtCache.stop). Not while a game runs."""
    folder = _folder[0]
    if folder is None or PAUSED[0]:
        return
    end = time.monotonic() + (FLUSH_S if timeout is None else timeout)
    with _wake:
        while (_pending or _writing[0]) and _writer[0] is not None and _writer[0].is_alive() and not PAUSED[0]:
            left = end - time.monotonic()
            if left <= 0:
                break
            _wake.wait(left)
        if _loaded[0] and not PAUSED[0]:
            _write_index(folder)


def kept_mb() -> float:
    with _lock:
        return sum(b for b, _ in _index.values()) / 2**20


def _clear_for_tests() -> None:
    _sigs.clear()
    BACKGROUND[0] = False
    use(None)
