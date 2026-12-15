"""Read files out of a Godot 4 game's .pck, read only (2026-12-05: Slay the Spire 2's own achievement list).

Pack format 2 and 3 (Godot 4.x), unencrypted only. The directory is read once; a file is read by its res:// path.
A texture is found through its .import note (path="res://.godot/imported/....ctex"); the .ctex keeps the picture
as a normal PNG or WebP when the game didn't GPU-compress it ("vram_texture": false), which is what texture()
returns; anything else (a GPU format) gives None, so the page draws its own tile instead.
Used by CartShelf Helper on the user's own PC copy of the game; nothing from it is shipped.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

MAGIC = b"GDPC"
ENCRYPTED_DIR = 1
CTEX = b"GST2"
DATA_PNG, DATA_WEBP = 1, 2


class PackError(ValueError):
    pass


class Pack:
    def __init__(self, path):
        self.path = Path(path)
        self.files: dict = {}
        with open(self.path, "rb") as f:
            if f.read(4) != MAGIC:
                raise PackError("not a Godot pack")
            ver, _major, _minor, _patch = struct.unpack("<4I", f.read(16))
            if ver < 2 or ver > 3:
                raise PackError(f"pack format {ver} isn't read here")
            flags, self.base = struct.unpack("<IQ", f.read(12))
            if flags & ENCRYPTED_DIR:
                raise PackError("an encrypted pack")
            if ver == 3:
                f.seek(struct.unpack("<Q", f.read(8))[0])
            else:
                f.read(16 * 4)
            n = struct.unpack("<I", f.read(4))[0]
            if n > 1_000_000:
                raise PackError("bad file count")
            for _ in range(n):
                ln = struct.unpack("<I", f.read(4))[0]
                name = f.read(ln).rstrip(b"\0").decode("utf-8", "replace")
                off, size = struct.unpack("<QQ", f.read(16))
                f.read(16)                                       # md5
                eflags = struct.unpack("<I", f.read(4))[0]
                self.files[name.removeprefix("res://")] = (off, size, eflags)

    def read(self, name: str) -> bytes | None:
        hit = self.files.get(name.removeprefix("res://"))
        if hit is None or hit[2] & 1:                            # missing, or an encrypted file
            return None
        off, size, _ = hit
        with open(self.path, "rb") as f:
            f.seek(self.base + off)
            return f.read(size)

    def texture(self, name: str) -> bytes | None:
        """The PNG / WebP bytes of res://<name> (e.g. images/x.png), or None."""
        note = self.read(name.removeprefix("res://") + ".import")
        if note is None:
            return None
        m = re.search(r'path="res://([^"]+\.ctex)"', note.decode("utf-8", "replace"))
        data = self.read(m.group(1)) if m else None
        return ctex_image(data) if data else None


def ctex_image(data: bytes) -> bytes | None:
    """The PNG / WebP inside a Godot 4 .ctex (header 36 bytes, then data format, size, mipmaps, format, length)."""
    if len(data) < 56 or data[:4] != CTEX:
        return None
    fmt = struct.unpack("<I", data[36:40])[0]
    if fmt not in (DATA_PNG, DATA_WEBP):
        return None
    ln = struct.unpack("<I", data[52:56])[0]
    img = data[56:56 + ln]
    return img if len(img) == ln else None
