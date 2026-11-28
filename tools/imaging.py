"""Shared picture clean-up for the import tools (pure pygame, no numpy).

Background removal clears only background that touches the picture's edges, so
white screens, buttons and labels inside an object stay. Background colour
sealed inside the object (a see-through screen or label window in the photo)
is reported back as a "hole" so callers can use it.
"""
import re
from collections import deque

import pygame

WORK_SIDE = 1000  # background removal runs at most at this size


def to_bytes(surf):
    fn = getattr(pygame.image, "tobytes", None) or pygame.image.tostring
    return bytearray(fn(surf, "RGBA"))


def from_bytes(data, size):
    fn = getattr(pygame.image, "frombytes", None) or pygame.image.fromstring
    return fn(bytes(data), size, "RGBA")


def has_real_transparency(surf) -> bool:
    if not surf.get_flags() & pygame.SRCALPHA:
        return False
    w, h = surf.get_size()
    corners = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    return any(surf.get_at(p).a < 250 for p in corners)


def guess_name(stem: str, aliases: dict):
    """Match a file name to an alias: whole name, then words, then word pairs,
    then the longest alias found inside the name."""
    words = [w for w in re.split(r"[^a-z0-9]+", stem.lower()) if w]
    joined = "".join(words)
    if joined in aliases:
        return aliases[joined]
    for word in words:
        if word in aliases:
            return aliases[word]
    for a, b in zip(words, words[1:]):
        if a + b in aliases:
            return aliases[a + b]
    hits = sorted((a for a in aliases if len(a) >= 4 and a in joined), key=len, reverse=True)
    return aliases[hits[0]] if hits else None


def background_palette(data, w, h):
    """Colours making up the picture's border (a flat colour or a checkerboard)."""
    idx = [x for x in range(w)] + [(h - 1) * w + x for x in range(w)]
    idx += [y * w for y in range(h)] + [y * w + w - 1 for y in range(h)]
    groups = {}
    for i in idx:
        r, g, b = data[i * 4], data[i * 4 + 1], data[i * 4 + 2]
        groups.setdefault((r >> 3, g >> 3, b >> 3), []).append((r, g, b))
    total = len(idx)
    palette = []
    for members in groups.values():
        if len(members) >= total * 0.03:
            n = len(members)
            palette.append(tuple(sum(c[k] for c in members) // n for k in range(3)))
    return palette


def regions(w, h, member):
    """Connected groups of pixel indexes for which member(i) is true."""
    seen = bytearray(w * h)
    for start in range(w * h):
        if seen[start] or not member(start):
            continue
        region, stack = [], [start]
        seen[start] = 1
        while stack:
            i = stack.pop()
            region.append(i)
            x = i % w
            for j in (i - 1 if x > 0 else -1, i + 1 if x < w - 1 else -1, i - w, i + w):
                if 0 <= j < w * h and not seen[j] and member(j):
                    seen[j] = 1
                    stack.append(j)
        yield region


def remove_background(surf, tol=14, hole_colour=(152, 164, 120)):
    """Returns (picture, share of pixels removed, [Rect of each sealed hole])."""
    w, h = surf.get_size()
    data = to_bytes(surf)
    palette = background_palette(data, w, h)
    if not palette:
        return surf, 0.0, []

    def dist(i):
        r, g, b = data[i * 4], data[i * 4 + 1], data[i * 4 + 2]
        return min(max(abs(r - pr), abs(g - pg), abs(b - pb)) for pr, pg, pb in palette)

    gone = bytearray(w * h)
    queue = deque()
    for x in range(w):
        queue.extend((x, (h - 1) * w + x))
    for y in range(h):
        queue.extend((y * w, y * w + w - 1))
    removed = 0
    while queue:
        i = queue.popleft()
        if gone[i] or dist(i) > tol:
            continue
        gone[i] = 1
        data[i * 4 + 3] = 0
        removed += 1
        x, y = i % w, i // w
        if x > 0:
            queue.append(i - 1)
        if x < w - 1:
            queue.append(i + 1)
        if y > 0:
            queue.append(i - w)
        if y < h - 1:
            queue.append(i + w)
    # soften the edge: pixels touching the background that are still close to it
    for i in range(w * h):
        if gone[i]:
            continue
        x, y = i % w, i // w
        near = ((x > 0 and gone[i - 1]) or (x < w - 1 and gone[i + 1])
                or (y > 0 and gone[i - w]) or (y < h - 1 and gone[i + w]))
        if near and dist(i) <= tol * 3:
            data[i * 4 + 3] = 90

    # background colour sealed inside: a big patch is a see-through screen or
    # label window, so paint it and report it. A small one is the inside of a letter
    # on a coloured backdrop (a hole), but on a white / light product photo it is
    # nearly always part of the object (white lettering, buttons), so it stays.
    holes = []
    big = w * h * 0.005
    light_backdrop = all(0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2] > 200 for c in palette)
    for region in regions(w, h, lambda i: not gone[i] and dist(i) <= tol):
        if len(region) >= big:
            xs = [i % w for i in region]
            ys = [i // w for i in region]
            box = pygame.Rect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)
            holes.append(box)
            # JPEG blur between checkerboard squares: a looser match, only inside the box
            for y in range(box.top, box.bottom):
                for x in range(box.left, box.right):
                    i = y * w + x
                    if not gone[i] and dist(i) <= tol * 3:
                        data[i * 4:i * 4 + 4] = bytes((*hole_colour, 255))
        elif not light_backdrop:
            for i in region:
                data[i * 4 + 3] = 0
                gone[i] = 1
    # stray specks of JPEG noise left floating in the cleared background
    for region in regions(w, h, lambda i: data[i * 4 + 3] > 0):
        if len(region) < 60:
            for i in region:
                data[i * 4 + 3] = 0
    return from_bytes(data, (w, h)), removed / (w * h), holes


def load_clean(path, hole_colour=(152, 164, 120)):
    """Load a picture, remove its background if needed, trim it.
    Returns (picture, note, holes) with holes in the trimmed picture's pixels."""
    img = pygame.image.load(str(path))
    img = img.convert_alpha() if pygame.display.get_surface() else img
    note, holes = "kept its transparency", []
    if not has_real_transparency(img):
        w, h = img.get_size()
        k = min(1.0, WORK_SIDE / max(w, h))
        if k < 1.0:  # nearest-neighbour keeps background colours pure for matching
            img = pygame.transform.scale(img, (int(w * k), int(h * k)))
        img = img.convert_alpha() if pygame.display.get_surface() else img
        img, share, holes = remove_background(img, hole_colour=hole_colour)
        note = f"background removed ({share:.0%} of the picture)" if share else "no plain background found"
    box = img.get_bounding_rect(min_alpha=20)
    if box.w and box.h:
        img = img.subsurface(box).copy()
        holes = [hole.move(-box.x, -box.y) for hole in holes]
    return img, note, holes


def fit(surf, max_w, max_h, pixel_art=False):
    w, h = surf.get_size()
    k = min(max_w / w, max_h / h)
    if not pixel_art and k >= 1.0:
        return surf
    if pixel_art:  # whole-number scale keeps pixel art crisp
        k = max(1, int(k)) if k >= 1 else k
        return pygame.transform.scale(surf, (max(1, int(w * k)), max(1, int(h * k))))
    return pygame.transform.smoothscale(surf, (max(1, int(w * k)), max(1, int(h * k))))


# -- edge clean-up for pictures whose background was removed -------------------

def _whitish(c, lum_min=200, sat_max=45):
    return (0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]) >= lum_min and max(c[:3]) - min(c[:3]) <= sat_max


def defringe(img, passes: int = 2):
    """Remove the light rim a white photo background leaves around an object: whitish
    pixels on the outline are cleared when the object just inside them isn't whitish
    (so white plastic or white letters are kept)."""
    w, h = img.get_size()
    data = to_bytes(img)

    def a(i):
        return data[i * 4 + 3]

    def col(i):
        return data[i * 4], data[i * 4 + 1], data[i * 4 + 2]

    removed = 0
    for _ in range(passes):
        drop = []
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                i = y * w + x
                if a(i) < 40 or not _whitish(col(i)):
                    continue
                around = (i - 1, i + 1, i - w, i + w)
                if not any(a(j) < 40 for j in around):
                    continue  # not on the outline
                # look 3 px inwards (away from the transparent side) for the real object
                inner = [j for j in around if a(j) >= 200]
                deeper = []
                for j in inner:
                    step = j - i
                    k = j + 2 * step
                    if 0 <= k < w * h and a(k) >= 200:
                        deeper.append(k)
                if deeper and not all(_whitish(col(k)) for k in deeper):
                    drop.append(i)
        for i in drop:
            data[i * 4 + 3] = 0
        removed += len(drop)
        if not drop:
            break
    return from_bytes(data, (w, h)), removed


def soften_edges(img):
    """Anti-alias a jagged outline: outline pixels take the average opacity around them."""
    w, h = img.get_size()
    data = to_bytes(img)
    alpha = [data[i * 4 + 3] for i in range(w * h)]
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            i = y * w + x
            near = (alpha[i - 1], alpha[i + 1], alpha[i - w], alpha[i + w])
            if alpha[i] > 0 and min(near) < 40:      # an outline pixel
                block = [alpha[j] for j in (i - w - 1, i - w, i - w + 1, i - 1, i, i + 1,
                                            i + w - 1, i + w, i + w + 1)]
                data[i * 4 + 3] = min(alpha[i], sum(block) // 9 + 40)
    return from_bytes(data, (w, h))


def paint_screen(img, rect_fractions, top=(78, 88, 84), bottom=(46, 52, 50)):
    """Repaint a console's screen as clean, switched-off glass."""
    w, h = img.get_size()
    fx, fy, fw, fh = rect_fractions
    rect = pygame.Rect(int(fx * w), int(fy * h), max(2, int(fw * w)), max(2, int(fh * h)))
    glass = pygame.Surface(rect.size, pygame.SRCALPHA)
    for y in range(rect.h):
        t = y / max(1, rect.h - 1)
        c = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
        pygame.draw.line(glass, (*c, 255), (0, y), (rect.w, y))
    sheen = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.polygon(sheen, (255, 255, 255, 26),
                        [(0, 0), (rect.w * 0.55, 0), (rect.w * 0.25, rect.h), (0, rect.h)])
    glass.blit(sheen, (0, 0))
    pygame.draw.rect(glass, (20, 22, 22, 255), glass.get_rect(), 1)
    out = img.copy()
    out.blit(glass, rect)
    return out


def close_gaps(img, passes: int = 2):
    """Fill hairline see-through cracks inside an object (left by background removal
    eating a light edge): a clear pixel with solid picture on both sides takes their colour."""
    w, h = img.get_size()
    data = to_bytes(img)
    filled = 0
    for _ in range(passes):
        todo = []
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                i = y * w + x
                if data[i * 4 + 3] >= 120:
                    continue
                for a, b in ((i - 1, i + 1), (i - w, i + w), (i - w - 1, i + w + 1), (i - w + 1, i + w - 1)):
                    if data[a * 4 + 3] >= 200 and data[b * 4 + 3] >= 200:
                        todo.append((i, a, b))
                        break
        for i, a, b in todo:
            for k in range(3):
                data[i * 4 + k] = (data[a * 4 + k] + data[b * 4 + k]) // 2
            data[i * 4 + 3] = 255
        filled += len(todo)
        if not todo:
            break
    return from_bytes(data, (w, h)), filled


def cut_light_base(img, band: float = 0.2, lum_min: int = 195):
    """Remove a light floor shadow or reflection photographed under an object: light,
    greyish pixels in the bottom `band` of the picture that touch the clear outside.
    Light parts enclosed by the object itself (button labels, white plastic away from
    the bottom edge) are kept."""
    w, h = img.get_size()
    data = to_bytes(img)
    top = int(h * (1 - band))

    def clear(i):
        return data[i * 4 + 3] < 120

    def light(i):
        r, g, b = data[i * 4], data[i * 4 + 1], data[i * 4 + 2]
        return 0.3 * r + 0.59 * g + 0.11 * b >= lum_min and max(r, g, b) - min(r, g, b) <= 45

    queue = deque(y * w + x for y in range(top, h) for x in range(w) if clear(y * w + x))
    seen = bytearray(w * h)
    removed = 0
    while queue:
        i = queue.popleft()
        x, y = i % w, i // w
        for j in (i - 1 if x > 0 else -1, i + 1 if x < w - 1 else -1, i - w, i + w):
            if j < 0 or j >= w * h or seen[j] or j // w < top:
                continue
            seen[j] = 1
            if not clear(j) and light(j):
                data[j * 4 + 3] = 0
                removed += 1
                queue.append(j)
    if not removed:
        return img, 0
    out = from_bytes(data, (w, h))
    box = out.get_bounding_rect(min_alpha=20)
    return out.subsurface(box).copy(), removed


def tidy_edges(img, erode: int = 2, bleed: int = 10):
    """No white fringe around a cut-out picture (2026-11-20, owner: white bits along the
    carts' bottoms). The outline is pulled in by `erode` pixels (drops the last line of
    floor shadow and the light fringe), then the colour of the picture's own edge is
    spread `bleed` pixels into the clear area around it, so resizing (here or in the app)
    blends edges with the cart's colour instead of the white behind it."""
    w, h = img.get_size()
    data = bytearray(to_bytes(img))
    alpha = bytearray(data[3::4])
    for _ in range(erode):
        out = bytearray(alpha)
        for y in range(h):
            row = y * w
            for x in range(w):
                i = row + x
                if alpha[i]:
                    m = alpha[i]
                    if x > 0 and alpha[i - 1] < m:
                        m = alpha[i - 1]
                    if x < w - 1 and alpha[i + 1] < m:
                        m = alpha[i + 1]
                    if y > 0 and alpha[i - w] < m:
                        m = alpha[i - w]
                    if y < h - 1 and alpha[i + w] < m:
                        m = alpha[i + w]
                    out[i] = m
        alpha = out
    data[3::4] = alpha
    # spread edge colours outwards (and into half-clear edge pixels)
    solid = bytearray(1 if a >= 250 else 0 for a in alpha)
    for _ in range(bleed):
        grow = []
        for y in range(h):
            row = y * w
            for x in range(w):
                i = row + x
                if solid[i]:
                    continue
                r = g = b = n = 0
                for j in ((i - 1) if x > 0 else -1, (i + 1) if x < w - 1 else -1,
                          (i - w) if y > 0 else -1, (i + w) if y < h - 1 else -1):
                    if j >= 0 and solid[j]:
                        r += data[j * 4]
                        g += data[j * 4 + 1]
                        b += data[j * 4 + 2]
                        n += 1
                if n:
                    grow.append((i, r // n, g // n, b // n))
        for i, r, g, b in grow:
            data[i * 4:i * 4 + 3] = bytes((r, g, b))
            solid[i] = 1
    # everything further out: the picture's average colour (never white)
    opaque = [i for i in range(w * h) if alpha[i] >= 250]
    if opaque:
        step = max(1, len(opaque) // 4000)
        pick = opaque[::step]
        avg = bytes(sum(data[i * 4 + k] for i in pick) // len(pick) for k in range(3))
        for i in range(w * h):
            if not solid[i]:
                data[i * 4:i * 4 + 3] = avg
    return from_bytes(bytes(data), (w, h))
