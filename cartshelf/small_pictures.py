"""Limits on what one poster search may take on a handheld (2026-12-22: a stand-in site with very large pictures took CartShelf from 60 MB
to 1.4 GB; an SP has 1 GB for everything). A picture's size is read from its first bytes, so one that is too large is never opened;
one larger than a poster needs is made smaller once, by itself, and only the small one is kept, compared and shown."""
from __future__ import annotations

import io
import struct

import pygame

OPEN_PIXELS = 8_000_000         # more is never opened (4 bytes each in memory)
KEEP_PIXELS = 1_300_000         # more is made smaller: 1920 x 620 stays as it is
ALL_BYTES = 24 * 1024 * 1024    # one search downloads about this much at most (an SP's Wi-Fi has dropped under load before)
LOW_MB = 150.0                  # with less than this available, no more pictures (memory_keeper.LOW_MB)


def size_of(data: bytes) -> tuple | None:
    """(width, height) from a PNG's or JPEG's first bytes, None when they don't tell."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:2] != b"\xff\xd8":
        return None
    at = 2
    while at + 9 <= len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:                              # (padding)
            at += 1
        elif marker == 0x01 or 0xD0 <= marker <= 0xD8:  # (no length)
            at += 2
        elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[at + 5:at + 9])
            return w, h
        else:
            at += 2 + struct.unpack(">H", data[at + 2:at + 4])[0]
    return None


def small(data: bytes) -> bytes:
    """The picture's bytes as they are, or a smaller JPEG of it; b"" for one too large to open, or no picture."""
    size = size_of(data)
    if size is None or not size[0] or not size[1] or size[0] * size[1] > OPEN_PIXELS:
        return b""
    if size[0] * size[1] <= KEEP_PIXELS:
        return data
    try:
        k = (KEEP_PIXELS / (size[0] * size[1])) ** 0.5
        img = pygame.image.load(io.BytesIO(data))
        if img.get_bitsize() < 24:                      # (smoothscale wants 24 or 32 bits)
            img = img.convert(24)
        img = pygame.transform.smoothscale(img, (max(1, int(size[0] * k)), max(1, int(size[1] * k))))
        flat = pygame.Surface(img.get_size(), 0, 24)    # (see-through parts on black, as looks.py sees them)
        flat.blit(img, (0, 0))
        out = io.BytesIO()
        pygame.image.save(flat, out, "x.jpg")
        return out.getvalue()
    except (pygame.error, ValueError, MemoryError):
        return b""


def low() -> bool:
    from . import game_memory
    mb = game_memory.available_mb()
    return mb is not None and mb < LOW_MB
