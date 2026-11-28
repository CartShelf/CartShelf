"""Shared (2026-11-28: was cartshelf/android/clip_file.py; the Scrape Helper's Send to your phone needs it too, and a
public build leaves android/ out). What is in an .mp4 that came over Wi-Fi: its first video track's kind, read from its own boxes (nothing is decoded). Every size is checked: the
file is a stranger's. "" = not an MP4 with a video track."""
from __future__ import annotations

import struct

H264 = ("avc1", "avc3")
MOST = 16 * 2 ** 20                # bytes of "moov" looked at
BOXES, DEPTH = 4000, 8


def video_kind(path) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            at, seen, first = 0, 0, True
            while at + 8 <= end and seen < BOXES:
                f.seek(at)
                size, kind, head = _head(f.read(16), end - at)
                if size is None or (first and kind != b"ftyp"):
                    return ""
                first = False
                if kind == b"moov":
                    if size > MOST:
                        return ""
                    f.seek(at + head)
                    return _moov(f.read(size - head))
                at += size
                seen += 1
    except (OSError, struct.error, ValueError):
        pass
    return ""


def _head(b: bytes, room: int) -> tuple:
    """(size of the box, its kind, size of its head); size None = broken."""
    if len(b) < 8:
        return None, b"", 0
    size, kind = struct.unpack(">I4s", b[:8])
    head = 8
    if size == 1:
        if len(b) < 16:
            return None, kind, 0
        size, head = struct.unpack(">Q", b[8:16])[0], 16
    elif size == 0:
        size = room
    return (size if head <= size <= room else None), kind, head


def _boxes(b: bytes):
    at, n = 0, 0
    while at + 8 <= len(b) and n < BOXES:
        size, kind, head = _head(b[at:at + 16], len(b) - at)
        if size is None:
            return
        yield kind, b[at + head:at + size]
        at += size
        n += 1


def _inside(b: bytes, *way):
    for kind, body in _boxes(b):
        if kind == way[0]:
            return body if len(way) == 1 else _inside(body, *way[1:])
    return None


def _moov(b: bytes) -> str:
    for kind, trak in _boxes(b):
        if kind != b"trak":
            continue
        hdlr = _inside(trak, b"mdia", b"hdlr")
        if hdlr is None or hdlr[8:12] != b"vide":
            continue
        stsd = _inside(trak, b"mdia", b"minf", b"stbl", b"stsd")
        if stsd is None or len(stsd) < 16:
            return ""
        return stsd[12:16].decode("latin-1")
    return ""
