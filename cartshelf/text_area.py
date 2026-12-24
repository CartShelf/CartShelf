"""Where a picture's text and logos probably are (owner 12-22; smart_crop.py keeps them whole). Nothing is read: titles and logos are found by how they look on
a small grey copy (about 72 px across) - many short, sharp, upright edges packed into a band - with plain Python on the
picture's bytes (no numpy, no text recognition: it runs on the handheld, once per picture, on the poster thread, and is kept).

find(img) -> (x0, y0, x1, y1) as shares of the picture (0..1): the box round every title / logo found; None: nothing like text
(crop freely); UNSURE: the whole picture is busy with edges (key art full of detail) - treated as text everywhere.
"""
from __future__ import annotations

import pygame

UNSURE = "unsure"
VERSION = 2              # what fit.json keeps was found by this finder (2: a logo's flourishes count as the logo)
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


def _box(sw, sh, d, pix=None):
    keep = [p for p in _patches(sw, sh, d) if p[0] >= MIN_AREA * sw * sh and (p[3] - p[1]) >= MIN_WIDE * sw]
    if not keep:
        return None
    big = max(p[0] for p in keep)
    keep = [p for p in keep if p[0] >= MAIN * big]   # the title / logo, not every rating box and copyright line
    box = (min(p[1] for p in keep), min(p[2] for p in keep), max(p[3] for p in keep), max(p[4] for p in keep))
    if pix is not None and (box[2] - box[0]) * (box[3] - box[1]) <= GROW_BAND * sw * sh:
        box = _grow(sw, sh, pix, box)
    x0, y0, x1, y1 = box[0] / sw - PAD, box[1] / sh - PAD, box[2] / sw + PAD, box[3] / sh + PAD
    return (max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1))


INK_FAR = 48             # a small pixel this much brighter / darker than the title box's middle brightness is ink
INK_NEAR = 60            # ...and the logo's when its tint (red, green, blue less brightness) is within this of the lettering's
INK_GAP = 1              # small pixels a flourish may skip (thin swirls come and go at 72 px)
GROW_MOST = 0.5          # a logo grows by at most this share of the title box's height (up / down) or width (each side)
GROW_BAND = 0.3          # only a title-sized box grows (a bigger one is already most of the art)
INK_THIN = 5             # a flourish is thin: an ink pixel with more than this many ink neighbours (of 9) is a solid shape
INK_MOST = 0.45          # grown ink filling more than this share of the area it adds is the background or art: no growth


def _grow(sw, sh, pix, box):
    """The title box grown over the logo's flourishes: swirls, rules and crests touching or just beside the lettering, in the
    lettering's own colour (they have too few sharp edges to look like text themselves). The lettering's colour is that of the
    box's pixels furthest from its middle brightness; from those, ink of that colour is followed outward (skipping at most
    INK_GAP pixels), never past GROW_MOST. If it floods too much of what it adds, it is the background, not a flourish."""
    lum, raw = pix
    x0, y0, x1, y1 = box
    cells = [y * sw + x for y in range(y0, y1) for x in range(x0, x1)]
    if len(cells) < 8:
        return box
    mid = sorted(lum[i] for i in cells)[len(cells) // 2]
    far = sorted(((abs(lum[i] - mid), i) for i in cells), reverse=True)
    far = [i for d, i in far[:max(4, len(far) // 7)] if d >= INK_FAR]
    if len(far) < 4:
        return box
    bright = sum(lum[i] for i in far) / len(far) > mid
    ink = [sum(raw[3 * i + c] - lum[i] for i in far) / len(far) for c in range(3)]   # its tint (colour less brightness):
                                                                                       # a thin stroke blurs paler, not other

    def is_ink(i):
        v = lum[i]
        if (v - mid if bright else mid - v) < INK_FAR:
            return False
        return (abs(raw[3 * i] - v - ink[0]) + abs(raw[3 * i + 1] - v - ink[1]) + abs(raw[3 * i + 2] - v - ink[2])
                <= INK_NEAR)

    def solid(x, y):
        n = 0
        for yy in range(max(0, y - 1), min(sh, y + 2)):
            for xx in range(max(0, x - 1), min(sw, x + 2)):
                n += is_ink(yy * sw + xx)
        return n > INK_THIN

    gy = max(1, round((y1 - y0) * GROW_MOST))
    gx = max(1, round((x1 - x0) * GROW_MOST * 0.5))
    lx, ly, hx, hy = max(0, x0 - gx), max(0, y0 - gy), min(sw, x1 + gx), min(sh, y1 + gy)
    seen = set(i for i in cells if is_ink(i))
    stack = list(seen)
    out = []                                       # ink reached outside the title box
    r = INK_GAP + 1
    while stack:
        i = stack.pop()
        x, y = i % sw, i // sw
        for ny in range(max(ly, y - r), min(hy, y + r + 1)):
            for nx in range(max(lx, x - r), min(hx, x + r + 1)):
                j = ny * sw + nx
                if j in seen or not is_ink(j):
                    continue
                outside = not (x0 <= nx < x1 and y0 <= ny < y1)
                if outside and solid(nx, ny):           # a solid shape of that colour (a white mask, a moon): art, not a flourish
                    seen.add(j)
                    continue
                seen.add(j)
                stack.append(j)
                if outside:
                    out.append(j)
    if not out:
        return box
    nx0 = min(x0, min(j % sw for j in out))
    ny0 = min(y0, min(j // sw for j in out))
    nx1 = max(x1, max(j % sw for j in out) + 1)
    ny1 = max(y1, max(j // sw for j in out) + 1)
    added = (nx1 - nx0) * (ny1 - ny0) - (x1 - x0) * (y1 - y0)
    if added > 0 and len(out) > INK_MOST * added:
        return box
    return (nx0, ny0, nx1, ny1)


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
        box = _box(sw, sh, _dense(sw, sh, e, dense), pix)
        if box is None:
            return None if strong == STRONG else found
        found = box
        if (box[2] - box[0]) * (box[3] - box[1]) <= NEARLY_ALL:
            return box
    return found
