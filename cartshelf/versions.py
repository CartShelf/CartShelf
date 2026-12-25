"""Versions of one painting among fetched posters: the title moved, other colours, cut a little differently (SP 4, 2026-12-22: six of a
game's eight posters were one painting). looks.py finds the same picture twice; this finds the same art in another picture, so the picker
can show each painting once first and its other versions at the end.

How: a small grey copy is cut into patches of PATCH x PATCH; each is looked for in the other picture, up to REACH small pixels away and at a
few sizes. The same art has many patches that all moved the same way; a moved title spoils only the patches under it.

Measured that day on 109 real covers without their consoles' frames: 87 of 109 pairs made from one cover (each cut, coloured and titled at
random) were found; 5 of 900 pairs of different covers were taken for one (two of those are one cover of two regions), and 2 of 300 with
the same title pasted at the same place. The game's eight posters came out right. A wrong one is only moved to the end."""
from __future__ import annotations

import math
import os
from operator import mul

import pygame

from . import give_way
from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale

WIDE, HIGH, PATCH, REACH = 24, 36, 6, 4
SIZES = (1, 0.92, 1.09, 0.85, 1.18)
ALIKE = 0.79                 # how alike (1 = exactly) one patch must be
SHARE = 0.40                 # of the patches with something on them, this many found with one move
ROWS = 3                     # and in this many of the six rows: a title alone mostly fills two
FLAT = 5.0                   # a patch that varies less than this (0-255) shows nothing
FEWEST = 8                   # patches with something on them, else there is nothing to go by
KEPT = 64                    # pictures remembered

if hasattr(math, "sumprod"):    # (Python 3.12: a third of the time)
    _dot = math.sumprod
else:
    def _dot(a, b):
        return sum(map(mul, a, b))

_grids: dict = {}            # (path, size, time) -> (every patch by its place, [the patches to look for, for each of SIZES])
_pairs: dict = {}


def _patch(grey: list, w: int, x: int, y: int):
    """A patch as one direction (length 1), None when it's nearly plain."""
    v = [g for row in range(y, y + PATCH) for g in grey[row * w + x:row * w + x + PATCH]]
    mean = sum(v) / len(v)
    v = [g - mean for g in v]
    size = math.sqrt(sum(map(mul, v, v)))
    return [g / size for g in v] if size > PATCH * FLAT else None


def _grey(img, w: int, h: int) -> list:
    rgb = pygame.image.tobytes(pygame.transform.smoothscale(img, (w, h)), "RGB")
    return [0.3 * r + 0.59 * g + 0.11 * b for r, g, b in zip(rgb[::3], rgb[1::3], rgb[2::3])]


def _grid(img):
    flat = pygame.Surface(img.get_size(), 0, 24)
    flat.blit(img, (0, 0))
    flat = pygame.transform.smoothscale(flat, (WIDE * 4, HIGH * 4))
    grey = _grey(flat, WIDE, HIGH)
    places = {(x, y): _patch(grey, WIDE, x, y) for y in range(HIGH - PATCH + 1) for x in range(WIDE - PATCH + 1)}
    wanted = []
    for k in SIZES:
        w, h = round(WIDE * k), round(HIGH * k)
        grey = _grey(flat, w, h)
        left, top = (w - WIDE) / 2, (h - HIGH) / 2
        found = [(round(x - left), round(y - top), _patch(grey, w, x, y))
                 for y in range(0, h - PATCH + 1, PATCH) for x in range(0, w - PATCH + 1, PATCH)]
        wanted.append([f for f in found if f[2] is not None])
    return places, wanted


def same_art(a, b, rest=lambda: None) -> bool:
    """`a`, `b`: _grid's. `rest()`: called often, it may wait (groups)."""
    places = b[0]
    moves = [(x, y) for x in range(-REACH, REACH + 1) for y in range(-REACH, REACH + 1)]
    for patches in a[1]:
        if len(patches) < FEWEST:
            continue
        moved = {}                              # a move -> the rows of the patches found with it
        most, need = 0, SHARE * len(patches)
        for n, (x, y, patch) in enumerate(patches):
            rest()
            if 2 * most + len(patches) - n < need:                      # (two moves count together: can't be reached any more)
                break
            for dx, dy in moves:
                other = places.get((x + dx, y + dy))
                if other is not None and _dot(patch, other) >= ALIKE:
                    rows = moved.setdefault((dx, dy), [])
                    rows.append(y)
                    most = max(most, len(rows))
        for (dx, dy), rows in moved.items():
            for beside in ((dx + 1, dy), (dx, dy + 1)):                 # (the true move may lie between two)
                found = rows + moved.get(beside, [])
                if len(found) >= need and len(set(found)) >= ROWS:
                    return True
    return False


def _key(path) -> tuple:
    st = os.stat(path)
    return str(path), st.st_size, st.st_mtime_ns


def _of(key: tuple):
    if key not in _grids:
        if len(_grids) >= KEPT:
            forget()
        _grids[key] = _grid(pygame.image.load(key[0]))
    return _grids[key]


def same_files(a, b, look: bool = True, rest=lambda: None) -> bool:
    """The two pictures show one painting; False when it can't be told. Remembered: asking again costs nothing. Not `look`: only what is
    remembered."""
    try:
        ka, kb = _key(a), _key(b)
        if (ka, kb) not in _pairs:
            if not look:
                return False
            with give_way.working():
                ga = _of(ka)
                rest()
                gb = _of(kb)
                _pairs[ka, kb] = _pairs[kb, ka] = same_art(ga, gb, rest) or same_art(gb, ga, rest)
                # (both ways: a title may hide the art from one side only)
        return _pairs[ka, kb]
    except (OSError, pygame.error, ValueError, KeyError, MemoryError):
        return False


def groups(paths, look: bool = True, stop=lambda: False, rest=lambda: None) -> list:
    """For each picture the place in the list of the first one that shows its painting. Links count: a blue copy may only be told by way of a
    third one that is like both. `stop()` true: no more pairs are looked at (some ms each on a PC, several times that on a handheld).
    `rest()`: called often while pairs are looked at, it may wait: until nobody presses anything (background_work.Breather)."""
    at = list(range(len(paths)))
    for i in range(len(paths)):
        for j in range(i):
            if stop():
                return at
            if at[i] != at[j] and same_files(paths[j], paths[i], look, rest):
                low, high = sorted((at[i], at[j]))
                at = [low if g == high else g for g in at]
    return at


def forget() -> None:
    _grids.clear()
    _pairs.clear()
