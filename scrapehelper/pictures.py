"""Reading, shrinking and writing pictures with pygame (2026-11-25).

The built ScrapeHelper.exe has pygame (pygame-ce: SDL_image reads PNG, JPEG, WebP, ...; writes PNG and JPEG) but no Pillow,
so new code uses this, never PIL. Nothing here needs a window or pygame.init().
"""
from __future__ import annotations

import io

import pygame

from cartshelf import one_pixel  # noqa: E402,F401 - the guard round pygame's smoothscale (tests/test_one_pixel.py)


MAX_DECODE = 100_000_000        # pixels: a bigger picture isn't opened at all (it would need gigabytes)


class NotAPicture(ValueError):
    pass


def header_size(data: bytes) -> tuple:
    """(w, h) read from a PNG's or JPEG's header without decoding it; () for anything else or a broken header."""
    import struct
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
            return struct.unpack(">II", data[16:24])
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    return ()
                marker, length = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return (w, h)
                i += 2 + length
    except (struct.error, IndexError):
        pass
    return ()


def load(data: bytes) -> "pygame.Surface":
    dims = header_size(data)
    if dims and dims[0] * dims[1] > MAX_DECODE:
        raise NotAPicture("too big to open")
    try:
        surf = pygame.image.load(io.BytesIO(data))
    except (pygame.error, ValueError, OSError, MemoryError) as exc:
        raise NotAPicture(str(exc)[:80]) from None
    if surf.get_width() < 1 or surf.get_height() < 1:
        raise NotAPicture("empty picture")
    return surf


def size(data: bytes) -> tuple:
    """(w, h), or () when the bytes aren't a picture pygame reads."""
    try:
        return load(data).get_size()
    except NotAPicture:
        return ()


def see_through(surf) -> bool:
    """Any pixel that isn't fully solid."""
    if surf.get_flags() & pygame.SRCALPHA:
        return surf.get_bounding_rect(min_alpha=255).size != surf.get_size() or _some_alpha(surf)
    return surf.get_colorkey() is not None


def _some_alpha(surf) -> bool:
    mask = pygame.mask.from_surface(surf, 254)          # set = alpha above 254
    return mask.count() < surf.get_width() * surf.get_height()


def scaled(surf, w: int, h: int):
    """A smooth copy at w x h (any source depth)."""
    w, h = max(1, int(w)), max(1, int(h))
    src = surf
    if src.get_bitsize() not in (24, 32):
        src = pygame.Surface(surf.get_size(), pygame.SRCALPHA, 32)
        src.blit(surf, (0, 0))
    return pygame.transform.smoothscale(src, (w, h))


def fit(surf, box_w: int, box_h: int):
    """Shrunk to fit inside the box (never enlarged)."""
    w, h = surf.get_size()
    k = min(1.0, box_w / w, box_h / h)
    return surf if k >= 1.0 else scaled(surf, w * k, h * k)


def encode(surf, kind: str) -> bytes:
    """PNG (keeps see-through pixels) or JPEG bytes."""
    buf = io.BytesIO()
    if kind == ".jpg":
        solid = pygame.Surface(surf.get_size(), 0, 24)
        solid.fill((0, 0, 0))
        solid.blit(surf, (0, 0))
        surf = solid
    pygame.image.save(surf, buf, "picture" + (".png" if kind == ".png" else ".jpg"))
    return buf.getvalue()


# -- small grey maps for finding a logo in a picture (shapeart.find_logo), in plain Python -----------------------------

def surface(x):
    """A pygame surface; a picture object with tobytes / mode / size (a test's) is turned into one."""
    if isinstance(x, pygame.Surface):
        return x
    rgba = x.convert("RGBA")
    return pygame.image.frombytes(rgba.tobytes(), rgba.size, "RGBA")


class Grey:
    """w x h values 0..255, row after row."""

    def __init__(self, w: int, h: int, data):
        self.w, self.h, self.data = w, h, bytearray(data)

    def at(self, x, y):
        return self.data[y * self.w + x]

    def threshold(self, t: int) -> "Grey":
        return Grey(self.w, self.h, (255 if v > t else 0 for v in self.data))

    def bbox(self, t: int = 0):
        """(x, y, w, h) around the values above t, or None (a pygame Rect's numbers)."""
        xs, ys = [], []
        for y in range(self.h):
            row = self.data[y * self.w:(y + 1) * self.w]
            hits = [x for x, v in enumerate(row) if v > t]
            if hits:
                xs += (hits[0], hits[-1])
                ys.append(y)
        if not ys:
            return None
        return (min(xs), ys[0], max(xs) - min(xs) + 1, ys[-1] - ys[0] + 1)

    def grow(self) -> "Grey":
        """Each value the biggest of its 3 x 3 neighbours (the border repeats)."""
        w, h, d = self.w, self.h, self.data
        out = bytearray(w * h)
        for y in range(h):
            rows = [d[max(0, min(h - 1, yy)) * w:(max(0, min(h - 1, yy)) + 1) * w] for yy in (y - 1, y, y + 1)]
            for x in range(w):
                a, b = max(0, x - 1), min(w - 1, x + 1)
                out[y * w + x] = max(max(r[a:b + 1]) for r in rows)
        return Grey(w, h, out)

    def runs(self) -> tuple:
        """([(dy, [(x0, x1), ...]), ...], how many set values): the set values, as stretches of each row."""
        out, n = [], 0
        for y in range(self.h):
            row, segs, x = self.data[y * self.w:(y + 1) * self.w], [], 0
            while x < self.w:
                if row[x]:
                    x0 = x
                    while x < self.w and row[x]:
                        x += 1
                    segs.append((x0, x))
                    n += x - x0
                else:
                    x += 1
            if segs:
                out.append((y, segs))
        return out, n

    def row_sums(self) -> list:
        """For each row, the running sum (len w + 1): any stretch's sum is two lookups."""
        out = []
        for y in range(self.h):
            acc, row = [0], self.data[y * self.w:(y + 1) * self.w]
            for v in row:
                acc.append(acc[-1] + v)
            out.append(acc)
        return out


def grey(surf, w: int, h: int) -> Grey:
    """The picture at w x h, as grey (ITU-R 601 weights, like most grey conversions)."""
    small = scaled(surf, w, h)
    raw = pygame.image.tobytes(small, "RGBA")
    return Grey(w, h, ((raw[i] * 299 + raw[i + 1] * 587 + raw[i + 2] * 114) // 1000 for i in range(0, len(raw), 4)))


def alpha(surf) -> Grey:
    """The see-through channel (255 = solid) as a map."""
    raw = pygame.image.tobytes(surf if surf.get_flags() & pygame.SRCALPHA else _with_alpha(surf), "RGBA")
    return Grey(surf.get_width(), surf.get_height(), raw[3::4])


def _with_alpha(surf):
    out = pygame.Surface(surf.get_size(), pygame.SRCALPHA, 32)
    out.blit(surf, (0, 0))
    return out


def over_black(surf):
    """The picture laid on black (see-through parts black)."""
    out = pygame.Surface(surf.get_size(), 0, 24)
    out.fill((0, 0, 0))
    out.blit(surf, (0, 0))
    return out


def edges(g: Grey) -> Grey:
    """The usual "find edges" filter (8 x the pixel minus its 8 neighbours, kept within 0..255); the outermost
    pixels keep their own value, as the common implementation leaves them."""
    w, h, d = g.w, g.h, g.data
    out = bytearray(d)
    for y in range(1, h - 1):
        up, mid, dn = (y - 1) * w, y * w, (y + 1) * w
        for x in range(1, w - 1):
            s = 9 * d[mid + x] - (d[up + x - 1] + d[up + x] + d[up + x + 1] + d[mid + x - 1] + d[mid + x]
                                  + d[mid + x + 1] + d[dn + x - 1] + d[dn + x] + d[dn + x + 1])
            out[mid + x] = 0 if s < 0 else 255 if s > 255 else s
    return Grey(w, h, out)


def lighter(a: Grey, b: Grey) -> Grey:
    return Grey(a.w, a.h, map(max, a.data, b.data))


def subtract(a: Grey, b: Grey) -> Grey:
    return Grey(a.w, a.h, (max(0, x - y) for x, y in zip(a.data, b.data)))


def masked_mean(sums: list, runs: tuple, x: int, y: int) -> float:
    """The mean of the values under a mask (Grey.runs) laid at (x, y) on a map (Grey.row_sums)."""
    rows, n = runs
    total = 0
    for dy, segs in rows:
        acc = sums[y + dy]
        for x0, x1 in segs:
            total += acc[x + x1] - acc[x + x0]
    return total / n if n else 0.0


def box_mean(sums: list, x: int, y: int, w: int, h: int) -> float:
    return sum(sums[y + dy][x + w] - sums[y + dy][x] for dy in range(h)) / float(w * h)
