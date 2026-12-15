"""fb0 for the in-game menu: the SP has no DRM, only /dev/fb0 (720x960 virtual: two 720x480 pages the game flips between, 32 bits
BGRX, stride 2880), and any root process can write it (SP operator, 2026-12-01). With the game frozen, the menu is written straight
into the page on screen; the game's own picture is kept and put back byte for byte before it runs again.

No pygame here: the first frame (the frozen game dimmed as the full menu's backdrop, the panel, the pre-drawn pieces) is made with
bytes.translate and row slices, ~1 ms for the whole page on a PC.
"""
from __future__ import annotations

import mmap
import os
import struct

FBIOGET_VSCREENINFO = 0x4600
PANEL_W = 430            # the menu's panel (mock-ups 2a / 3)
PANEL = (18, 19, 26)     # its colour (R, G, B), as menu_look's dark panel
DIM = 0.53               # the game side: the full menu's veil (black at alpha 120)
LINE = (60, 62, 72)      # menu_look.LINE: the panel's right edge


def dim_table(k: float = DIM) -> bytes:
    return bytes(int(v * k) for v in range(256))


def bgrx(rgb) -> bytes:
    r, g, b = rgb
    return bytes((b, g, r, 255))


class Screen:
    """The framebuffer, or any file shaped like it (tests). `info` = xres, yres, xv, yv, xoffset, yoffset, bpp, stride."""

    def __init__(self, path: str = "/dev/fb0", info=None, ioctl=None):
        self.path = path
        self.fd = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
        self._info, self._ioctl = info, ioctl
        self.info = self.read_info()
        size = self.info["stride"] * self.info["yv"]
        self.mm = mmap.mmap(self.fd, size, access=mmap.ACCESS_WRITE)

    def read_info(self) -> dict:
        if self._info is not None:
            return dict(self._info() if callable(self._info) else self._info)
        import fcntl
        v = (self._ioctl or fcntl.ioctl)(self.fd, FBIOGET_VSCREENINFO, bytes(160))
        xres, yres, xv, yv, xo, yo, bpp = struct.unpack_from("7I", v)
        try:
            with open("/sys/class/graphics/fb0/stride") as f:
                stride = int(f.read().split()[0])
        except (OSError, ValueError, IndexError):
            stride = xv * bpp // 8
        return dict(xres=xres, yres=yres, xv=xv, yv=yv, xo=xo, yo=yo, bpp=bpp, stride=stride)

    @property
    def size(self):
        return self.info["xres"], self.info["yres"]

    def page_offset(self) -> int:
        """Where the page on screen starts: read again each time (the game flips pages)."""
        self.info = self.read_info()
        return self.info["yo"] * self.info["stride"] + self.info["xo"] * self.info["bpp"] // 8

    def page(self, off: int) -> bytes:
        return self.mm[off:off + self.info["stride"] * self.info["yres"]]

    def write(self, off: int, data) -> None:
        self.mm[off:off + len(data)] = data

    def close(self) -> None:
        try:
            self.mm.close()
        finally:
            os.close(self.fd)


def backdrop(page: bytes, stride: int, width: int, height: int, panel_w: int = PANEL_W, table: bytes | None = None) -> bytearray:
    """The frozen game dimmed as the full menu's backdrop, the panel on its left and its edge line: never a blank screen."""
    table = table or dim_table()
    out = bytearray(len(page))
    pw = min(panel_w, width) * 4
    fill = bgrx(PANEL) * min(panel_w, width)
    edge = bgrx(LINE) * 2 if panel_w + 2 <= width else b""
    game = pw + len(edge)                    # only the game's side is dimmed: the panel covers the rest (SP: ~290 ms -> less)
    for y in range(height):
        row = y * stride
        out[row:row + pw] = fill
        if edge:
            out[row + pw:row + game] = edge
        out[row + game:row + stride] = page[row + game:row + stride].translate(table)
    return out


def fill(buf: bytearray, stride: int, x: int, y: int, w: int, h: int, rgb) -> None:
    row = bgrx(rgb) * w
    for j in range(h):
        at = (y + j) * stride + x * 4
        buf[at:at + len(row)] = row


def paste(buf: bytearray, stride: int, x: int, y: int, w: int, h: int, pixels: bytes) -> None:
    """A w x h BGRX picture into `buf` at (x, y), clipped by nothing: callers place pieces inside the page."""
    row = w * 4
    for j in range(h):
        at = (y + j) * stride + x * 4
        buf[at:at + row] = pixels[j * row:(j + 1) * row]
