"""The in-game menu's own pictures, only for tests: with a folder "ingame-shots" in CartShelf's data folder, every picture the menu
puts on the hardware layer is also written there as a PNG (fb0 holds only the game then, so a screenshot never shows the menu). Made
by hand; without that folder nothing here is ever imported (watcher._shot). The colours over black, without the game behind.

  <nn>-<tab>.png      nn: 01, 02, ... in the order drawn; "controls-2" = the Controls page's second screen
"""
from __future__ import annotations

import os
import struct
import zlib
from pathlib import Path

from .. import safe_fs
from . import geom

FOLDER = "ingame-shots"
MOST = 60                            # pictures in the folder: a forgotten switch never fills the card


def png(page, width: int, height: int, stride: int) -> bytes:
    """A BGRA page as an RGB PNG."""
    raw = bytearray()
    for y in range(height):
        src = page[y * stride:y * stride + width * 4]
        rgb = bytearray(width * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = src[2::4], src[1::4], src[0::4]
        raw += b"\x00" + rgb

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 1)) + chunk(b"IEND", b""))


def save(folder: str, lay, view: dict) -> str | None:
    """The layer as it is now (layer.Layer), named after the tab `view` (Menu.view) shows. Its name; None: the folder is full."""
    n = sum(f.endswith(".png") for f in os.listdir(folder))
    if n >= MOST:
        return None
    tabs, i = geom.ALL_TABS, view["tab"]
    tab = tabs[i].lower() if i < len(tabs) else "tab-%d" % i
    if (view.get("ctl") or {}).get("page") == "extra" and view["tab"] == geom.TAB_CTL:
        tab += "-2"
    name = "%02d-%s.png" % (n + 1, tab)
    path = os.path.join(folder, name)
    with open(path + ".part", "wb") as f:
        f.write(png(bytes(lay.buf[0:lay.stride * lay.h]), lay.w, lay.h, lay.stride))
    safe_fs.replace(Path(path + ".part"), path)
    return name
