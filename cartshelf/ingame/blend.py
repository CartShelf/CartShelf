"""See-through pieces for the themed in-game menu (R1, owner's pick 2026-12-01), with bytes only: no pygame, no numpy (the watcher).

The themed panel shows the user's wall / desk through a frosted strip, so the menu's words can't be pre-drawn on one flat colour as
the plain panel's are. CartShelf (pygame) keeps each piece's alpha instead, in LEVELS steps, as two byte strings:
  pre: the piece's colour times its alpha, floored, per byte (BGRX);
  lvl: the alpha step 0..LEVELS of each pixel.
The watcher then mixes a piece into whatever is under it: out = under * (1 - a) + pre. Both parts are floored, so a byte never goes
past 255 and a whole piece can be added as one big integer (8-bit lanes, no carries): a few C-speed operations per alpha step, not a
Python loop per pixel (PC: ~0.6 ms for a 382 x 20 value line).

Only the pixels that show are kept (`encode`): per pixel row, the runs that aren't clear (gaps under GAP px are kept in the run),
so a row's label and its separator line cost their own pixels, not the whole 382 x 38 row.
"""
from __future__ import annotations

import re
import struct
from array import array

LEVELS = 16                                     # alpha steps: an edge pixel is at most 255 / 32 off pygame's own blend
GAP = 16                                        # clear gaps shorter than this stay inside a run
MAGIC = b"SEE1"
_SCALE = [bytes(b * (LEVELS - k) // LEVELS for b in range(256)) for k in range(LEVELS + 1)]
_MUL = [bytes(c * k // LEVELS for c in range(256)) for k in range(LEVELS + 1)]
_EQ = [bytes(255 if v == k else 0 for v in range(256)) for k in range(LEVELS + 1)]
_LEVEL = bytes((a * LEVELS + 127) // 255 for a in range(256))
_RUN = re.compile(rb"[^\x00]+(?:\x00{1,%d}[^\x00]+)*" % (GAP - 1))


def level(alpha: int) -> int:
    """pygame's 0..255 alpha as a step 0..LEVELS (nearest)."""
    return _LEVEL[alpha]


def _pick(parts: dict, steps: bytes, n: int) -> bytes:
    """Byte i from parts[steps[i]] (each part n bytes long): masks as big integers, so no loop per byte."""
    if len(parts) == 1:
        return next(iter(parts.values()))
    acc = 0
    for k, part in parts.items():
        acc |= int.from_bytes(part, "little") & int.from_bytes(steps.translate(_EQ[k]), "little")
    return acc.to_bytes(n, "little")


def wide(lv: bytes) -> bytes:
    """One level byte per pixel -> one per byte (B, G, R, X all the same step)."""
    out = bytearray(len(lv) * 4)
    for ch in range(4):
        out[ch::4] = lv
    return bytes(out)


def split(rgba: bytes) -> tuple:
    """BGRA bytes (straight alpha) -> (pre BGRX, lvl one byte per pixel)."""
    lv = rgba[3::4].translate(_LEVEL)
    lv4 = wide(lv)
    colour = bytearray(rgba)
    colour[3::4] = bytes(len(lv))                # X: nothing of its own
    colour = bytes(colour)
    pre = _pick({k: colour.translate(_MUL[k]) for k in set(lv)}, lv4, len(rgba))
    return pre, lv


def mix(under: bytes, pre: bytes, lvl4: bytes) -> bytes:
    """`pre` / `lvl4` (wide) over `under`, all the same length: under * (1 - a) + pre, byte for byte."""
    n = len(under)
    steps = set(lvl4)
    parts = {k: (under.translate(_SCALE[k]) if k else under) for k in steps if k != LEVELS}
    if not parts:
        return bytes(pre)                       # all opaque
    if LEVELS in steps:
        parts[LEVELS] = bytes(n)
    base = int.from_bytes(_pick(parts, lvl4, n), "little")
    return (base + int.from_bytes(pre, "little")).to_bytes(n, "little")


def encode(rgba: bytes, w: int, h: int) -> bytes:
    """A w x h BGRA picture -> a see-through piece: MAGIC, the run count, the runs (row, x, length), then pre and lvl of the runs'
    pixels only."""
    pre, lv = split(rgba)
    runs, keep_pre, keep_lv = array("H"), [], []
    for y in range(h):
        row = lv[y * w:(y + 1) * w]
        for m in _RUN.finditer(row):
            x0, x1 = m.span()
            runs.extend((y, x0, x1 - x0))
            at = y * w + x0
            keep_pre.append(pre[at * 4:(at + x1 - x0) * 4])
            keep_lv.append(lv[at:at + x1 - x0])
    if runs.itemsize != 2:
        raise RuntimeError("array('H') isn't 2 bytes here")
    return MAGIC + struct.pack("<I", len(runs) // 3) + runs.tobytes() + b"".join(keep_pre) + b"".join(keep_lv)


def is_see(data) -> bool:
    return bytes(data[:4]) == MAGIC


def runs_of(data) -> tuple:
    """(runs as a flat array (row, x, length, ...), pre, lvl4)."""
    n = struct.unpack_from("<I", data, 4)[0]
    runs = array("H")
    runs.frombytes(bytes(data[8:8 + n * 6]))
    px = sum(runs[2::3])
    at = 8 + n * 6
    return runs, bytes(data[at:at + px * 4]), wide(bytes(data[at + px * 4:at + px * 5]))


def paste(buf: bytearray, stride: int, x: int, y: int, data) -> None:
    """A see-through piece (encode) into `buf` at (x, y): its runs' pixels are gathered, mixed once, and put back."""
    runs, pre, lvl4 = runs_of(data)
    if not runs:
        return
    spots = [((y + runs[i]) * stride + (x + runs[i + 1]) * 4, runs[i + 2] * 4) for i in range(0, len(runs), 3)]
    out = mix(b"".join(bytes(buf[a:a + n]) for a, n in spots), pre, lvl4)
    i = 0
    for a, n in spots:
        buf[a:a + n] = out[i:i + n]
        i += n
