"""Where the round stickers sit on a cart or disc (owner, 2026-11-23: on the plastic; the RetroAchievements seal top right, the
favourite's star top left): the spot nearest that corner where the whole sticker and a small margin is inside the cart's own outline.
NES, right: no plastic beside its label, so smaller and below the label. Discs: on the rim, a little above the middle, clear of the
printed title and the hub.

Worked out once per shape (a Skraper photo of the whole cart: once per photo) from its picture, kept as parts of the cart's size, so
it costs nothing while carts move and change size. Photos' places are worked out in the label thread (ahead).
"""
from __future__ import annotations

import math

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
from . import anim

PART, WIDE, MARGIN = 0.08, 1.2, 0.02         # radius: part of the height (or of the width x WIDE, if less); margin: part of the shorter side
LOWER = {("nes", True): 0.06}                # (shape, right side) -> its radius: below the label
LOWER_GAP = 0.03                             # how far below the label, part of the height
DISC_AT = 24                                 # degrees above the middle
FINE = 120                                   # the outline is looked at this large
_kept: dict = {}
# every drawn shape's places, (star, seal): _place's answers (tests/test_sticker_place.py works them out again), so nothing is searched for on the
# device. A shape that isn't here is worked out when first seen.
PLACES = {
    "plain": ((0.1, 0.1, 0.08), (0.9, 0.1, 0.08)),
    "nes": ((0.11214953271028037, 0.1, 0.08), (0.8785046728971962, 0.7583333333333333, 0.06)),
    "snes": ((0.06666666666666667, 0.12987012987012986, 0.08), (0.9333333333333333, 0.12987012987012986, 0.08)),
    "sfc": ((0.075, 0.1111111111111111, 0.08), (0.925, 0.1111111111111111, 0.08)),
    "md": ((0.06666666666666667, 0.1, 0.08), (0.9333333333333333, 0.1, 0.08)),
    "sms": ((0.06666666666666667, 0.10526315789473684, 0.08), (0.9333333333333333, 0.10526315789473684, 0.08)),
    "gb": ((0.11428571428571428, 0.1, 0.08), (0.8857142857142857, 0.14166666666666666, 0.08)),
    "gbc": ((0.11428571428571428, 0.1, 0.08), (0.8857142857142857, 0.14166666666666666, 0.08)),
    "gba": ((0.058333333333333334, 0.10144927536231885, 0.08), (0.9416666666666667, 0.10144927536231885, 0.08)),
    "nds": ((0.10619469026548672, 0.1, 0.08), (0.8938053097345133, 0.1, 0.08)),
    "n64": ((0.08333333333333333, 0.20987654320987653, 0.08), (0.9166666666666666, 0.20987654320987653, 0.08)),
    "pico8": ((0.11702127659574468, 0.09166666666666666, 0.07495384615384615), (0.8829787234042553, 0.09166666666666666, 0.07495384615384615)),
    "disc": ((0.13458181694295968, 0.33730534276967994, 0.08), (0.8654181830570403, 0.33730534276967994, 0.08)),
    "port": ((0.125, 0.08333333333333333, 0.06387692307692308), (0.875, 0.08333333333333333, 0.06387692307692308)),
    "dvd": ((0.13458181694295968, 0.33730534276967994, 0.08), (0.8654181830570403, 0.33730534276967994, 0.08)),
    "gcdisc": ((0.13458181694295968, 0.33730534276967994, 0.08), (0.8654181830570403, 0.33730534276967994, 0.08)),
    "switchcard": ((0.12658227848101267, 0.08333333333333333, 0.0635076923076923), (0.8734177215189873, 0.08333333333333333, 0.0635076923076923)),
    "stream": ((0.14864864864864866, 0.08333333333333333, 0.05944615384615384), (0.8513513513513513, 0.08333333333333333, 0.05944615384615384)),
    "n3dscard": ((0.11009174311926606, 0.13333333333333333, 0.08), (0.8899082568807339, 0.1, 0.08)),
    "cd": ((0.13458181694295968, 0.33730534276967994, 0.08), (0.8654181830570403, 0.33730534276967994, 0.08)),
    "umd": ((0.10434782608695652, 0.1, 0.08), (0.8956521739130435, 0.1, 0.08)),
    "floppy": ((0.1, 0.1, 0.08), (0.9, 0.1, 0.08)),
    "hucard": ((0.12631578947368421, 0.1, 0.07606153846153846), (0.8736842105263158, 0.1, 0.07606153846153846)),
    "pcb": ((0.075, 0.10588235294117647, 0.08), (0.925, 0.10588235294117647, 0.08)),
    "neogeo": ((0.08333333333333333, 0.15217391304347827, 0.08), (0.9166666666666666, 0.15217391304347827, 0.08)),
    "s32x": ((0.075, 0.10227272727272728, 0.08), (0.925, 0.10227272727272728, 0.08)),
    "wsc": ((0.06666666666666667, 0.10526315789473684, 0.08), (0.9333333333333333, 0.10526315789473684, 0.08)),
    "vb": ((0.1, 0.10344827586206896, 0.08), (0.9, 0.10344827586206896, 0.08)),
    "lynx": ((0.08333333333333333, 0.11627906976744186, 0.08), (0.9166666666666666, 0.11627906976744186, 0.08)),
    "ngpc": ((0.14285714285714285, 0.11666666666666667, 0.07827692307692308), (0.8571428571428572, 0.11666666666666667, 0.07827692307692308)),
    "atari": ((0.11956521739130435, 0.09166666666666666, 0.07384615384615384), (0.8804347826086957, 0.09166666666666666, 0.07384615384615384)),
}


def radius(w: float, h: float, part: float = PART) -> float:
    return part * min(h, w * WIDE)


def on_cart(app, game, right: bool) -> tuple:
    """(x, y, radius) of the sticker's middle, as parts of the cart's width, height and height."""
    media = game.system.media
    photo = _photo(app, game)
    key = (media, right, photo)
    got = _kept.get(key)
    if got is None:
        got = _find(app, game, media, right, photo)
        if got is None:                      # the photo isn't loaded yet: its shape's place, not kept
            return on_shape(media, right)
        if len(_kept) > 400:
            _kept.clear()
        _kept[key] = got
    return got


def on_shape(media: str, right: bool) -> tuple:
    key = (media, right, None)
    got = _kept.get(key)
    if got is None:
        got = _kept[key] = PLACES[media][right] if media in PLACES else _place(_shape(media), media, right)
    return got


def ahead(media: str, photo: str, picture: pygame.Surface, sides) -> None:
    """In the label thread, as a whole-cart photo has been read: its places (sides = False star, True seal), so the cart's first frame needn't.
    Only plain surfaces and masks; the photo is this thread's until it is handed over."""
    for right in sides:
        key = (media, right, photo)
        if key not in _kept and picture.get_width() > 1 and anim.kind_of(media) != "disc":
            _kept[key] = _place(picture, media, right)


def sides(app, game) -> tuple:
    """Which stickers this game's cart wears: (False,) star, (True,) seal, both, none."""
    from . import ra_progress, star_sticker
    got = ()
    if star_sticker.wanted(app) and app.state.is_favorite(game.key):
        got += (False,)
    if ra_progress.progress_for(game.key):
        got += (True,)
    return got


def _photo(app, game):
    """The whole-cart photo this game's cart is, or None."""
    if app is None:
        return None
    from . import art
    if game.system.media == art.PLAIN and game.label:         # a program's plain icon: on its picture, whatever its outline
        return f"plain:{art.plain_source(game, game.label)}"
    kind, path = art.label_choice(app.renderer.theme, game)
    return str(path) if kind == "cart" else None


def _find(app, game, media, right, photo):
    if photo is None or anim.kind_of(media) == "disc":
        return on_shape(media, right)
    base = app.renderer.art.picture(game)
    return None if base is None else _place(base, media, right)


def _shape(media: str) -> pygame.Surface:
    from .art import render_media
    return render_media(media, None, "", "")


def _place(surf, media: str, right: bool) -> tuple:
    w, h = surf.get_size()
    lower = LOWER.get((media, right))
    r = radius(w, h, lower or PART)
    m = max(2.0, MARGIN * min(w, h))
    if anim.kind_of(media) == "disc":
        d = min(w, h) / 2 - r - m
        a = math.radians(DISC_AT)
        x = d * math.cos(a)
        return 0.5 + (x if right else -x) / w, 0.5 - d * math.sin(a) / h, r / h
    k = min(1.0, FINE / max(w, h))
    small = surf if k == 1 else pygame.transform.smoothscale(surf, (max(1, round(w * k)), max(1, round(h * k))))
    if right:
        small = pygame.transform.flip(small, True, False)
    mask = pygame.mask.from_surface(small, 200)
    R = max(1, math.ceil((r + m) * k))
    boxes = mask.get_bounding_rects()
    box = boxes[0].unionall(boxes[1:]) if boxes else small.get_rect()
    below = box.y
    if lower:
        below += _label_end(media, h) * k + LOWER_GAP * h * k + R - m * k
    free = _room(mask, R)
    lo, hi, half = int(math.ceil(below)) - box.y, box.h, box.w // 2
    for dx, dy in _order():                              # the nearest to the corner first
        if dx < half and lo <= dy < hi and free.get_at((box.x + dx, box.y + dy)):
            fx = (box.x + dx) / small.get_width()
            return 1 - fx if right else fx, (box.y + dy) / small.get_height(), r / h
    return (1 - (r + m) / w if right else (r + m) / w), (r + m) / h, r / h


_dots: dict = {}
_near: list = []


def _dot(R: int) -> pygame.mask.Mask:
    dot = _dots.get(R)
    if dot is None:
        dot = _dots[R] = pygame.mask.Mask((2 * R + 1, 2 * R + 1))
        for y in range(2 * R + 1):
            for x in range(2 * R + 1):
                if (x - R) ** 2 + (y - R) ** 2 <= R * R:
                    dot.set_at((x, y))
    return dot


def _room(mask: pygame.mask.Mask, R: int) -> pygame.mask.Mask:
    """Where the middle of a dot can be so that all of it is on the mask. (One pass in C instead of a try per place: the first seal on each
    photo took 10-30 ms on the SP, the first star up to 130; bench 2, 2026-11-23.)"""
    w, h = mask.get_size()
    out = pygame.mask.Mask((w + 2 * R, h + 2 * R), fill=True)          # everything that isn't cart, beside the picture too
    out.erase(mask, (R, R))
    hit = out.convolve(_dot(R))                                         # set at (x + 2R, y + 2R): a dot around the picture's (x, y) touches it
    free = pygame.mask.Mask((w, h), fill=True)
    free.erase(hit, (-2 * R, -2 * R))
    return free


def _order() -> list:
    """Every place in the searched size, by its distance from the corner (the same order as rows, then columns, on a tie)."""
    if not _near:
        n = FINE + 1
        _near.extend(sorted(((x, y) for y in range(n) for x in range(n // 2 + 1)), key=lambda p: p[0] ** 2 + p[1] ** 2))
    return _near


def warm() -> None:
    """The order once, before the first frame."""
    _order()


def _label_end(media: str, h: float) -> float:
    """Where the label ends, in the picture's pixels."""
    from .art import MEDIA, template
    t = template(media)
    _, fy, _, fh = t[1] if t else MEDIA.get(media, MEDIA["port"])[1]
    return (fy + fh) * h


def clear() -> None:
    _kept.clear()
