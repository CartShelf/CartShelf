"""Hashes (CRC32, MD5, SHA-1) — ONLY when the owner asks, one file at a time, at the lowest CPU and
disk priority (lowprio.background), with a short rest between files and a Pause / Stop.

For a .zip the game file inside is hashed (unpacked as a stream, nothing written); a .7z isn't
unpacked: its CRC from 7-Zip's listing is used. Results are cached by path + size + date
(store.cache_dir() / hashes.json), so a file is only ever hashed once.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
import zipfile
import zlib
from pathlib import Path

from . import lowprio, store

CHUNK = 1 << 20
REST = 0.02          # seconds between chunks: keeps the disk free for a running game


class Hashes:
    def __init__(self, path: Path | None = None):
        self.path = path or store.cache_dir() / "hashes.json"
        self.items = store.load_json(self.path, {})
        self.dirty = False

    def get(self, e):
        hit = self.items.get(os.path.normcase(e.path))
        if hit and hit.get("size") == e.size and abs(hit.get("mtime", 0) - e.mtime) < 0.01:
            return hit
        return None

    def put(self, e, h: dict) -> None:
        self.items[os.path.normcase(e.path)] = dict(h, size=e.size, mtime=e.mtime)
        self.dirty = True

    def save(self) -> None:
        if self.dirty:
            store.save_json(self.path, self.items)
            self.dirty = False


def _stream(f, gate=None) -> dict:
    crc, md5, sha1, n = 0, hashlib.md5(), hashlib.sha1(), 0
    while True:
        if gate is not None:
            gate()
        b = f.read(CHUNK)
        if not b:
            break
        crc = zlib.crc32(b, crc)
        md5.update(b)
        sha1.update(b)
        n += len(b)
        if REST:
            time.sleep(REST)
    return {"crc": f"{crc & 0xFFFFFFFF:08X}", "md5": md5.hexdigest(), "sha1": sha1.hexdigest(), "bytes": n}


def hash_entry(e, gate=None) -> dict | None:
    """The hashes of e's game data, or None (a .7z, or unreadable)."""
    try:
        if e.archive == "zip" and e.inner:
            with zipfile.ZipFile(e.path) as z, z.open(e.inner) as f:
                return _stream(f, gate)
        if e.archive == "7z":
            return {"crc": e.crc} if e.crc else None
        if e.ext in (".cue", ".gdi", ".m3u"):
            return None            # their tracks / discs are hashed as files of their own
        with open(e.path, "rb") as f:
            return _stream(f, gate)
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None


class HashJob(threading.Thread):
    """Hashes entries in the background. progress = (done, total, current name)."""

    def __init__(self, entries, hashes: Hashes | None = None):
        super().__init__(daemon=True, name="romtools-hash")
        self.entries = list(entries)
        self.hashes = hashes or Hashes()
        self.done = 0
        self.current = ""
        self.cancelled = False
        self._go = threading.Event()
        self._go.set()
        self.results: dict = {}      # path -> hashes

    def pause(self, paused: bool) -> None:
        if paused:
            self._go.clear()
        else:
            self._go.set()

    @property
    def paused(self) -> bool:
        return not self._go.is_set()

    def cancel(self) -> None:
        self.cancelled = True
        self._go.set()

    def _gate(self):
        self._go.wait()
        if self.cancelled:
            raise _Stop()

    def run(self):
        with lowprio.background():
            try:
                for e in self.entries:
                    if self.cancelled:
                        break
                    self.current = os.path.basename(e.path)
                    h = self.hashes.get(e)
                    if h is None:
                        h = hash_entry(e, self._gate)
                        if h is not None:
                            self.hashes.put(e, h)
                            if len(self.hashes.items) % 20 == 0:
                                self.hashes.save()
                    if h is not None:
                        self.results[e.path] = h
                        if h.get("crc"):
                            e.crc = h["crc"]
                    self.done += 1
            except _Stop:
                pass
            finally:
                self.hashes.save()
                self.current = ""


class _Stop(Exception):
    pass
