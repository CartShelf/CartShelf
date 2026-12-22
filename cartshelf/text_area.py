"""Where a picture's text and logos probably are (owner 12-22; smart_crop.py keeps them whole). Nothing is read: titles and logos are found by how they look on
a small grey copy (about 72 px across) - many short, sharp, upright edges packed into a band - with plain Python on the
picture's bytes (no numpy, no text recognition: it runs on the handheld, once per picture, on the poster thread, and is kept).

find(img) -> (x0, y0, x1, y1) as shares of the picture (0..1): the box round every title / logo found; None: nothing like text
(crop freely); UNSURE: the whole picture is busy with edges (key art full of detail) - treated as text everywhere.
"""
from __future__ import annotations

import pygame

UNSURE = "unsure"
SIDE = 72                # the grey copy's width (its height follows, at most 2.2x)
STRONG = 34              # a step of this much brightness (0..255) between neighbours is a sharp edge
WINDOW = (5, 3)          # the edge-density window (across, down), in small pixels
DENSE = 0.42             # a window this full of sharp edges looks like lettering
BUSY = 0.30              # past this share of sharp edges over the whole picture, nothing stands out: UNSURE
MIN_AREA = 0.012         # a found patch smaller than this share of the picture is a detail, not a title
MIN_WIDE = 0.14          # ...and narrower than this share across, a stroke or an eye
PAD = 0.03               # the box is grown by this much all round (outlines and drop shadows)
STRONGER = 72            # a busy picture is looked at again with only its strongest edges (bold lettering stands out)
COLOUR = 3.2            # a colour-only step counts when red + green + blue differ by this many times the brightness step
MAIN = 0.3               # patches under this share of the biggest one (ratings, publisher marks, small print) need not stay whole


def _grey(img: pygame.Surface):
    w, h = img.get_size()
    sw = SIDE
    sh = max(8, min(round(SIDE * 2.2), round(h * SIDE / w)))
    if img.get_bitsize() < 24:                     # (no display needed: a plain 32-bit copy)
        full = pygame.Surface((w, h), 0, 32)
        full.blit(img, (0, 0))
        img = full
    small = pygame.transform.smoothscale(img, (sw, sh))
    raw = pygame.image.tobytes(small, "RGB")
    lum = [(raw[i] * 77 + raw[i + 1] * 150 + raw[i + 2] * 29) >> 8 for i in range(0, len(raw), 3)]
    return sw, sh, (lum, raw)


def _edges(sw, sh, pix, strong=STRONG):
    """Sharp steps to the right or below: in brightness, or in colour alone (yellow lettering on orange has little brightness
    step: COLOUR x `strong` summed over red, green and blue)."""
    lum, raw = pix
    hue = strong * COLOUR
    e = bytearray(sw * sh)
    for y in range(sh - 1):
        row, nxt = y * sw, (y + 1) * sw
        for x in range(sw - 1):
            i = row + x
            v = lum[i]
            if abs(v - lum[i + 1]) > strong or abs(v - lum[nxt + x]) > strong:
                e[i] = 1
                continue
            a, b, c = 3 * i, 3 * (i + 1), 3 * (nxt + x)
            if (abs(raw[a] - raw[b]) + abs(raw[a + 1] - raw[b + 1]) + abs(raw[a + 2] - raw[b + 2]) > hue
                    or abs(raw[a] - raw[c]) + abs(raw[a + 1] - raw[c + 1]) + abs(raw[a + 2] - raw[c + 2]) > hue):
                e[i] = 1
    return e


def _dense(sw, sh, e, dense=DENSE):
    """Which small pixels sit in a window packed with sharp edges (a summed-area table: one pass)."""
    sat = [0] * ((sw + 1) * (sh + 1))
    W = sw + 1
    for y in range(sh):
        run = 0
        for x in range(sw):
            run += e[y * sw + x]
            sat[(y + 1) * W + x + 1] = sat[y * W + x + 1] + run
    ax, ay = WINDOW[0] // 2, WINDOW[1] // 2
    d = bytearray(sw * sh)
    for y in range(sh):
        y0, y1 = max(0, y - ay), min(sh, y + ay + 1)
        for x in range(sw):
            x0, x1 = max(0, x - ax), min(sw, x + ax + 1)
            n = sat[y1 * W + x1] - sat[y0 * W + x1] - sat[y1 * W + x0] + sat[y0 * W + x0]
            if n >= dense * (x1 - x0) * (y1 - y0):
                d[y * sw + x] = 1
    return d


def _patches(sw, sh, d):
    """Connected dense patches: (count, x0, y0, x1, y1) each."""
    seen = bytearray(sw * sh)
    out = []
    for start in range(sw * sh):
        if not d[start] or seen[start]:
            continue
        seen[start] = 1
        stack, n = [start], 0
        x0 = y0 = 10 ** 6
        x1 = y1 = -1
        while stack:
            i = stack.pop()
            n += 1
            x, y = i % sw, i // sw
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for j in (i - 1 if x else -1, i + 1 if x < sw - 1 else -1, i - sw, i + sw):
                if 0 <= j < sw * sh and d[j] and not seen[j]:
                    seen[j] = 1
                    stack.append(j)
        out.append((n, x0, y0, x1 + 1, y1 + 1))
    return out


LOOKS = ((STRONG, DENSE), (STRONGER, DENSE), (STRONGER, 0.6))   # first look, then only the strongest edges, then their densest core
NEARLY_ALL = 0.7         # a box this big tells nothing: look again more strictly for the title inside it


def _box(sw, sh, d):
    keep = [p for p in _patches(sw, sh, d) if p[0] >= MIN_AREA * sw * sh and (p[3] - p[1]) >= MIN_WIDE * sw]
    if not keep:
        return None
    big = max(p[0] for p in keep)
    keep = [p for p in keep if p[0] >= MAIN * big]   # the title / logo, not every rating box and copyright line
    x0 = min(p[1] for p in keep) / sw - PAD
    y0 = min(p[2] for p in keep) / sh - PAD
    x1 = max(p[3] for p in keep) / sw + PAD
    y1 = max(p[4] for p in keep) / sh + PAD
    return (max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1))


def find(img: pygame.Surface):
    """See the module docstring. Looks up to three times, each stricter: when the picture is busy with edges everywhere, or the
    box found covers nearly all of it. A stricter look that finds nothing after a busy one is UNSURE (bold art can hide a
    title from it), after a big box keeps that box."""
    sw, sh, pix = _grey(img)
    found = UNSURE
    for strong, dense in LOOKS:
        e = _edges(sw, sh, pix, strong)
        if sum(e) > BUSY * sw * sh:                # detail everywhere
            continue
        box = _box(sw, sh, _dense(sw, sh, e, dense))
        if box is None:
            return None if strong == STRONG else found
        found = box
        if (box[2] - box[0]) * (box[3] - box[1]) <= NEARLY_ALL:
            return box
    return found
