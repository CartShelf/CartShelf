"""Pictures that look the same count as one in the poster picker: in its fetch (scraper.ArtFetch) and among a game's own, kept and
fetched pictures (poster_pick.candidates), owner 2026-12-22."""
from __future__ import annotations

import array
import hashlib
import io
import math
import os
from operator import mul

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale

FILES = 200
_files: dict = {}             # (path, size, modified) -> its small copy, for new_file


class Looks:
    """Tells pictures that look the same apart from different ones: other regions' boxes often differ by a rating mark only, and
    another scan of one cover is faded or more colourful, or trimmed differently at one edge.

    Compared by where a small copy gets lighter and darker, and how strongly, not by its colours: two scans of one cover on SP 5
    (2026-12-22) had quite different colours. The whole picture is compared and its middle alone: another region's box is often
    the same drawing in another frame. Measured that day on 120 real boxes and those scans: the same drawing scored 0.86 to 1 whole or
    0.67 to 0.95 in the middle; sister games and other games at most 0.76 whole and 0.44 in the middle."""
    SIDE = 16
    FIRST = 128                             # the full-size picture is made this small once
    CUT = 0.03                              # cut off some sides before comparing: scans are trimmed differently
    TRIMS = ((0, 0, 0, 0), (1, 1, 1, 1), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1), (1, 0, 1, 0), (0, 1, 0, 1))
    SAME, MAYBE = 0.82, 0.15                # how alike (1 = exactly) for one cover; under MAYBE untrimmed, trimming can't help
    MIDDLE = 0.2                            # the middle: this much off each side
    SAME_MIDDLE, LEAST_MIDDLE = 0.6, 0.45   # how alike for one drawing; at least this, however alike the whole is (one maker's
                                            # boxes share their frame)
    SHIFTS = ((0, 0, 0, 0), (1, 1, -1, -1), (-1, -1, 1, 1), (1, 0, 1, 0), (-1, 0, -1, 0), (0, 1, 0, 1), (0, -1, 0, -1))
                                            # ...looked at a little (CUT) smaller, larger and moved each way: frames differ in width
    ASPECT = 1.07                           # a wider or taller picture than this is another one
    PLAIN = 2.0                             # mean step between neighbours (0-255) under which there's nothing to compare but
    COLOUR = 20                             # the colour: this far apart at most in red, green and blue

    def __init__(self):
        self._bytes, self._thumbs = set(), []
        self._gives_way = {}                # number in _thumbs -> the name of a picture that gives way to one without
        self.gone = set()                   # the names of those that did

    def new(self, data: bytes, gives_way: str = "") -> bool:
        """True (and remembered) when no picture so far looks like this one; False too for one that can't be opened. `gives_way`: this
        picture's name when a later one that looks like it, given without a name, is to be shown instead: its name is in `gone` then."""
        mark = hashlib.sha1(data).digest()
        if mark in self._bytes and (gives_way or not self._gives_way):
            return False
        self._bytes.add(mark)
        thumb = self._thumb(data)
        if thumb is None:
            return False
        alike = [i for i, t in enumerate(self._thumbs) if self._same(thumb, t)]
        if alike and (gives_way or any(i not in self._gives_way for i in alike)):
            return False
        self.gone.update(self._gives_way.pop(i) for i in alike)      # (their small copies now stand for this one)
        if gives_way:
            self._gives_way[len(self._thumbs)] = gives_way
        self._thumbs.append(thumb)
        return True

    def new_file(self, path) -> bool:
        """As new(), for a picture on the card; one that can't be told is new. Its small copy is kept, so asking again opens nothing."""
        try:
            st = os.stat(path)
            key = (str(path), st.st_size, st.st_mtime_ns)
            if key not in _files:
                if len(_files) >= FILES:
                    _files.clear()
                with open(path, "rb") as f:
                    _files[key] = self._thumb(f.read())
            thumb = _files[key]
        except (OSError, KeyError):           # (KeyError: the fetch folder's pictures cleared by another thread)
            return True
        if thumb is None:
            return True
        if any(self._same(thumb, t) for t in self._thumbs):
            return False
        self._thumbs.append(thumb)
        return True

    def _thumb(self, data: bytes):
        """(aspect, mean colour, [the steps between neighbours, for each of TRIMS], [the middle's, for each of SHIFTS]), or None."""
        try:
            img = pygame.image.load(io.BytesIO(data))
            w, h = img.get_size()
            flat = pygame.Surface((w, h), 0, 24)            # (see-through parts on black; one pixel format for smoothscale)
            flat.blit(img, (0, 0))
            if min(w, h) > self.FIRST:                      # (once from the full size; the trims from this)
                flat = pygame.transform.smoothscale(flat, (self.FIRST, self.FIRST))
            cut, mid = self.CUT, self.MIDDLE
            small = [self._small(flat, cut * a, cut * b, 1 - cut * c, 1 - cut * d) for a, b, c, d in self.TRIMS]
            middle = [self._small(flat, mid + cut * a, mid + cut * b, 1 - mid + cut * c, 1 - mid + cut * d) for a, b, c, d in self.SHIFTS]
            mean = [sum(small[0][i::3]) / self.SIDE ** 2 for i in range(3)]
            return w / h, mean, [self._steps(_grey(rgb)) for rgb in small], [self._steps(_grey(rgb)) for rgb in middle]
        except (pygame.error, ValueError, MemoryError):
            return None

    def _small(self, flat, left: float, top: float, right: float, bottom: float) -> bytes:
        """The part between these shares of the picture, SIDE x SIDE."""
        w, h = flat.get_size()
        x, y = round(w * left), round(h * top)
        part = flat.subsurface((x, y, round(w * right) - x, round(h * bottom) - y))
        return pygame.image.tobytes(pygame.transform.smoothscale(part, (self.SIDE, self.SIDE)), "RGB")

    def _steps(self, grey: list) -> list:
        """From each point to the next one across and down, less their mean, as one direction (length 1); all 0 for a plain picture."""
        n = self.SIDE
        steps = [b - a for i, (a, b) in enumerate(zip(grey, grey[1:]), 1) if i % n] + [b - a for a, b in zip(grey, grey[n:])]
        if sum(map(abs, steps)) < self.PLAIN * len(steps):
            return array.array("f", [0.0] * len(steps))
        mean = sum(steps) / len(steps)
        steps = [v - mean for v in steps]
        size = math.sqrt(sum(v * v for v in steps)) or 1.0
        return array.array("f", [v / size for v in steps])           # (an eighth of a list: 15 of these a picture)

    def _same(self, a, b) -> bool:
        if max(a[0] / b[0], b[0] / a[0]) > self.ASPECT:
            return False
        x, y = a[2], b[2]
        if not any(x[0]) or not any(y[0]):                  # (a plain picture is only like another plain one of its colour)
            return not any(x[0]) and not any(y[0]) and max(abs(p - q) for p, q in zip(a[1], b[1])) <= self.COLOUR
        middle = self._most(a[3], b[3], self.SAME_MIDDLE)
        return middle >= self.SAME_MIDDLE or middle >= self.LEAST_MIDDLE and self._most(x, y, self.SAME) >= self.SAME

    def _most(self, x: list, y: list, enough: float) -> float:
        """How alike at best: one of them as it is against the other's every cut. Settled by the first look for nearly every pair."""
        first = _alike(x[0], y[0])
        if first >= enough or first < self.MAYBE:
            return first
        return max(max(_alike(x[0], t) for t in y), max(_alike(t, y[0]) for t in x))


def forget() -> None:
    """The pictures' small copies, when the poster picker is done with a game."""
    _files.clear()


def _grey(rgb: bytes) -> list:
    return [0.3 * r + 0.59 * g + 0.11 * b for r, g, b in zip(rgb[::3], rgb[1::3], rgb[2::3])]


def _alike(a: list, b: list) -> float:
    return sum(map(mul, a, b))
