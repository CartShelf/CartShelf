"""The 3D look (owner, 2026-12-21, mock-ups B6/B7; a choice in 0.9.18, since 0.9.19 how CartShelf looks for everyone, owner
2026-12-22: "like a new look"): the wall with a deep, lit shelf in front of it.

What the owner picked: the house wall in its own paint, endless from left to right (no side walls, corners or ceiling); the carts face-on as
always; a deep varnished shelf whose top face is seen from a little above, with a lit front lip; soft shadows behind the carts
and a faint reflection of each one in the varnish; one soft square of window light that the user places on the wall (a wall
item, window_light.py: it moves like a sticker, never turns, and removing it turns the light off); the console bottom as a solid
block with its slot cut into the top (bars.py, TOP_H).

Everything is drawn once: the shelf band (the wall's band with the shelf in it, opaque, one blit a frame), each
outline's shadow and the reflection of each picture. Nothing is drawn per pixel per frame, so the CPU path and the GPU path draw the
same thing: one blit for the shelf and a few small ones per game.

Every background has this shelf, the same shadows and the 3D bottom bar: the house wall, the desks (behind it as a wall) and the plain wall
(plank(): that wall has a colour per system, so its shelf is kept apart from it). Real shelf's three choices are three shapes of it:
edgeless ("off"; 0.9.18's "room" too) = band(); stationary = band(ends=True), also one blit a frame; sliding = wall_scene.board, whose
pieces come from board_strip(). Only the house wall has the window light.

Units: handheld units (scale.px), like wall_scene."""
from __future__ import annotations

import random
import math
import threading
import time
import weakref

import pygame

from . import gpu_layers, scale
from .scale import px as P
from .scene import _shade, _vgrad
from .wall_scene import EDGE, FLOOR, FRONT, _a, _grain_wrap, blur
from .wall_scene import TOP as BACK   # the top face's back edge (where it meets the wall); EDGE: its front edge, the lit lip; FRONT: its foot

LIP = 2                     # rows of the lit lip
UNDER = 26                  # the shelf's soft shadow on the wall below it
DX, DZ, SOFT = 14, 10, 7    # a game's shadow on the wall: right, down, blur (the light: upper left, in front)
DARK = 70                   # its darkness
FOOT = 5                    # the dark line where a game stands on the varnish
TURNED = .065               # the part of its width a turned game's edge stands in from its box at most (_reach)
REFLECT = EDGE - FLOOR      # the reflection's rows (from the game's foot to the lip)
REFLECT_A = 70              # its strength at the foot (fades to nothing at the lip)
KEPT = 160
SHADOWS = 420               # kept shadows, about 55 KB each: a shelf of pictures of every shape (Ports) needs up to four a game
AHEAD = 80                  # made behind the loading screen; the rest of the shelf shown on a thread (make_ahead)

_bands: dict = {}
_shadows: dict = {}
_mirrors: dict = {}
_biggest: dict = {}
_lock = threading.Lock()    # _shadows and _biggest: also filled by the shadow thread
_ahead = [0]                # which make_ahead is on
STORE = [None]              # shadow_store.Store: finished shadows kept on the card (handhelds)


def _keep(store: dict, key, make):
    got = store.get(key)
    if got is None:
        got = store[key] = make()
        if len(store) > KEPT:
            for old in list(store)[:len(store) - KEPT]:
                del store[old]
    return got


def _keep_shadow(key, make):
    """_keep for a game's shadow: the one longest not asked for goes first, from its outline's heights (_biggest) too. Also called on
    the shadow thread (make_ahead)."""
    with _lock:
        got = _shadows.pop(key, None)
        if got is not None:
            _shadows[key] = got
            return got
    got = make()
    with _lock:
        while len(_shadows) >= SHADOWS:
            old = next(iter(_shadows))
            gone = _shadows.pop(old)
            at = (old[0], old[2])
            if at in _biggest:                                      # (a new dict: the shelf may be looking through this one)
                _biggest[at] = {h: one for h, one in _biggest[at].items() if one is not gone}
        _shadows[key] = got
    return got


def _at_rest(surf, key, tint) -> None:
    """This game's shadow at rest, made and entered under its height."""
    got = _shadow(surf, key, tint)
    with _lock:
        _biggest[key, tint] = {surf.get_height(): got, **_biggest.get((key, tint), {})}


def make_ahead(jobs: list) -> None:
    """These jobs on a thread of their own, one after another, while the shelf can be used already."""
    stop_ahead()
    if not jobs:
        return
    turn = _ahead[0]

    def run():
        from . import thread_names
        thread_names.tag()
        for job in jobs:
            if _ahead[0] != turn:
                return
            try:
                job()
            except pygame.error:                                    # (the screen was closed: a game starts)
                return
            time.sleep(.001)
    threading.Thread(target=run, name="shadows", daemon=True).start()


def stop_ahead() -> None:
    _ahead[0] += 1


def forget() -> None:
    """A theme change: everything is made again when needed."""
    stop_ahead()
    _bands.clear()
    _planks.clear()
    _shadows.clear()
    _mirrors.clear()
    _biggest.clear()
    _RESTS.clear()
    _plans.clear()
    _console_of.clear()


# -- the shelf band (static) ---------------------------------------------------------------------------------------------------

def band(back, wood, dy: int = 0, ends: bool = False) -> tuple:
    """(picture, y): the background's rows from just above the shelf's back edge to below its shadow, with the shelf drawn in. Made
    once per wall / wood / floor; opaque, so a frame costs one plain blit. `ends`: Stationary, both ends in view, on its brackets."""
    w, h = back.get_size()
    key = (id(back), w, h, tuple(wood), dy, scale.S, ends)
    got = _bands.get(key)
    if got is None:
        y0 = max(0, P(BACK) + dy - P(4))
        y1 = min(h, P(FRONT) + dy + P(UNDER))
        if ends:
            from . import wall_scene as ws
            whole = back.copy()
            ws.board(whole, back, wood, P(ws.END), w - P(ws.END), 0, dy=dy)
            y1 = min(h, P(FRONT) + dy + P(80))                            # (its brackets and its shadow on the wall reach lower)
            pic = whole.subsurface((0, y0, w, max(1, y1 - y0))).copy()
        else:
            pic = back.subsurface((0, y0, w, max(1, y1 - y0))).copy()
            _draw_shelf(pic, wood, P(BACK) + dy - y0)
        got = (pic.convert() if pygame.display.get_surface() else pic, y0)
        _bands.clear()                                                    # one at a time: a new wall, wood or floor replaces it
        _bands[key] = got
    return got


_planks: dict = {}


def plank(c, wood, dy: int = 0) -> None:
    """The edgeless shelf on its own, for the plain wall (a picture per system: a band for each would be made at every shelf change):
    the shelf opaque, the dark line above it and its shadow below see-through."""
    w = c.get_width()
    key = (w, tuple(wood), scale.S)
    got = _planks.get(key)
    if got is None:
        shelf = pygame.Surface((w, P(FRONT) - P(BACK)))
        _faces(shelf, wood, 0)
        shown = pygame.display.get_surface()
        _planks.clear()
        got = _planks[key] = [(s.convert_alpha() if alpha else s.convert()) if shown else s
                              for s, alpha in ((_seam(w), True), (shelf, False), (_under(w), True))]
    y = P(BACK) + dy
    c.blits(((got[0], (0, y - got[0].get_height())), (got[1], (0, y)), (got[2], (0, y + got[1].get_height()))), doreturn=False)


def _under(w: int):
    """The shelf's shadow on the wall below."""
    under = _a(w, P(UNDER))
    for y in range(P(UNDER)):
        pygame.draw.line(under, (0, 0, 0, int(120 * (1 - y / P(UNDER)) ** 2)), (0, y), (w, y))
    return under


def _seam(w: int):
    """The wall darkens just above the shelf (it meets the wall)."""
    seam = _a(w, P(4))
    for y in range(P(4)):
        pygame.draw.line(seam, (0, 0, 0, int(60 * (y + 1) / P(4))), (0, y), (w, y))
    return seam


def _glow(w: int, th: int):
    """The varnish catching the light, left of the middle."""
    glow = _a(max(1, w // 8), max(1, th))
    pygame.draw.ellipse(glow, (255, 236, 200, 46), (glow.get_width() * .08, th * .35, glow.get_width() * .55, th * .9))
    return pygame.transform.smoothscale(pygame.transform.smoothscale(glow, (max(1, w // 40), max(1, th // 4))), (w, th))


def board_strip(w: int, wood) -> tuple:
    """(strip, its top face's rows, the dark line above it, the light on it) for wall_scene._pieces: the same shelf as a strip whose grain repeats without
    a seam; the last two apart, as they stand still while the strip slides."""
    th = P(EDGE) - P(BACK)
    strip = pygame.Surface((w, P(FRONT) - P(BACK)))
    _faces(strip, wood, 0, glow=False)
    conv = (lambda s: s.convert_alpha()) if pygame.display.get_surface() else (lambda s: s)
    return strip.convert() if pygame.display.get_surface() else strip, th, conv(_seam(w)), conv(_glow(w, th))


def _draw_shelf(pic, wood, top: int) -> None:
    w = pic.get_width()
    pic.blit(_seam(w), (0, top - P(4)))
    _faces(pic, wood, top)
    pic.blit(_under(w), (0, top + P(FRONT) - P(BACK)))


def _faces(pic, wood, top: int, glow: bool = True) -> None:
    """The top face, the lit lip and the front face, from row `top`."""
    w = pic.get_width()
    rng = random.Random(21)
    th, fh = P(EDGE) - P(BACK), P(FRONT) - P(EDGE)
    face = pygame.Surface((w, th))                                        # the top face: darker at the back, lit at the front
    face.blit(_vgrad(w, th, _shade(wood, .46), _shade(wood, .92)), (0, 0))
    lay = _a(w, th)
    _grain_wrap(lay, rng, wood, int(110 * w / P(720)), 80, 420)
    face.blit(lay, (0, 0))
    if glow:
        face.blit(_glow(w, th), (0, 0))
    back_dark = _a(w, P(6))                                               # contact darkening where the top meets the wall
    for y in range(P(6)):
        pygame.draw.line(back_dark, (0, 0, 0, int(110 * (1 - y / P(6)) ** 2)), (0, y), (w, y))
    face.blit(back_dark, (0, 0))
    pic.blit(face, (0, top))
    front = pygame.Surface((w, fh))                                       # the front face, in its own shade
    front.blit(_vgrad(w, fh, _shade(wood, .56), _shade(wood, .36)), (0, 0))
    lay = _a(w, fh)
    _grain_wrap(lay, rng, _shade(wood, .72), int(140 * w / P(720)), 60, 380)
    front.blit(lay, (0, 0))
    pic.blit(front, (0, top + th))
    pic.fill(_shade(wood, 1.35), (0, top + th, w, max(1, P(1))))           # the rounded lip: lit, then turning away
    pic.fill(_shade(wood, 1.0), (0, top + th + max(1, P(1)), w, max(1, P(LIP) - P(1))))
    pic.fill(_shade(wood, .30), (0, top + th + fh - max(1, P(1)), w, max(1, P(1))))   # the underside's edge


# -- each game: its shadow and its reflection (made once per outline / picture) -------------------------------------------------

def _middle(h: int) -> int:
    """The row where the shadow of a game `h` tall is cut into an upper and a lower half: its own middle (it falls DZ lower than the
    game), where a disc's is widest, so the halves meet without a step (_borrowed)."""
    return min(h, round(h / 2) + P(DZ))


def _reach(w: int) -> int:
    """How far a shadow's sides go in under a game `w` wide: its soft edge, and the wall a turned one leaves free in its box. (A side
    game stands turned by tilt3d.SIDE, more while it slides: at most 22 degrees, its far edge then .062 of the width further in. 0.9.19
    thread, 2026-12-22: a light stripe stood between a side cart and its shadow.)"""
    return max(P(2), math.ceil(w * TURNED))


def _sides(flat, gx: int, gy: int, ww: int) -> list:
    """The parts of a shadow's picture (`ww` wide) left and right of the game, from the picture's edge to a little under its outline
    (_reach), as low bands of rows: so a disc's corners and the step in a GBA cart's sides have theirs too. (Without them the shadow
    ended in a straight line at the box: 0.9.18, phone build thread 2026-12-22.) As few as fit: an eighth of the height each, those
    alike in one. `flat`: the solid outline; `gx`, `gy`: the game's place on the picture."""
    w, h = flat.get_size()
    alike, under, mid = P(2), _reach(w), _middle(h)
    under_left = min(under, P(DX - SOFT))                           # (the shadow falls to the right: further in is for nothing)
    edges = sorted({*range(0, h, max(2, -(-h // 8))), mid, h})
    bands: list = []                                                # [y, rows, left, right], never across the middle (_borrowed)
    for y, end in zip(edges, edges[1:]):
        rows = [flat.subsurface((0, q, w, 1)).get_bounding_rect(128) for q in (*range(y, end - 1, 3), end - 1)]   # (every third: time)
        left = max(r_.left if r_.w else w for r_ in rows) + under_left
        right = min(r_.right if r_.w else 0 for r_ in rows) - under
        if left >= right:                                           # nothing solid between them: the whole band, in two halves
            left = right = w // 2
        last = bands[-1] if bands else None
        if last and y != mid and abs(last[2] - left) <= alike and abs(last[3] - right) <= alike:
            last[1:] = last[1] + end - y, max(last[2], left), min(last[3], right)
        else:
            bands.append([y, end - y, left, right])
    out = [pygame.Rect(x, gy + y, end - x, tall_) for y, tall_, left, right in bands for x, end in ((0, gx + left), (gx + right, ww))]
    return [r_ for r_ in out if r_.w > 0]


def _shadow(surf, key, tint):
    def make():
        colour = (14, 10, 8) if tint is None else tuple(int(v * .42) for v in tint)
        a = DARK if tint is None else int(DARK * .62)                     # a clear shell lets light through
        w, h = surf.get_size()
        pad = P(SOFT * 3)
        flat = _a(w, h)
        pygame.mask.from_surface(surf, 40).to_surface(flat, setcolor=(*colour, 255), unsetcolor=(*colour, 0))
        wall = pygame.Surface((w + 2 * pad, h + 2 * pad), pygame.SRCALPHA)
        wall.fill((*colour, 0))
        wall.blit(flat, (pad, pad))
        wall = blur(wall, P(SOFT))
        wall.fill((255, 255, 255, a), special_flags=pygame.BLEND_RGBA_MULT)
        foot = _a(w + 2 * P(6), P(FOOT) * 2 + P(4))                       # the dark line where it stands
        pygame.draw.ellipse(foot, (0, 0, 0, 255), (P(6), P(2), w, P(FOOT) * 2))
        foot = blur(foot, max(1, P(2)))
        foot.fill((255, 255, 255, 120), special_flags=pygame.BLEND_RGBA_MULT)
        if pygame.display.get_surface():
            wall, foot = wall.convert_alpha(), foot.convert_alpha()
        # only what shows past the game itself is kept (it hides the rest): the soft rows above it, and what is left and right of its
        # outline, a little under it too (SP cost: about a fifth of the whole picture's blend)
        ww, wh = wall.get_size()
        gx, gy = pad - P(DX), pad - P(DZ)                                 # the game's own place on this picture
        pieces = []
        up, foot_ = max(0, gy), gy + h                                    # (below its foot: the columns beside it, _emit adds the rest)
        low = [pygame.Rect(x, foot_, n, wh - foot_) for x, n in ((0, max(0, gx)), (gx + w, max(0, ww - gx - w)))]
        for r_ in (pygame.Rect(0, 0, ww, up), *_sides(flat, gx, gy, ww), *low):
            r_ = r_.clip(wall.get_rect())
            if r_.w > 0 and r_.h > 0:
                piece = wall.subsurface(r_)
                used = piece.get_bounding_rect(1)                         # its see-through margins cost a blend for nothing
                if used.w > 0 and used.h > 0:
                    pieces.append((piece.subsurface(used).copy(), (r_.x + used.x, r_.y + used.y)))
        gy, low = round(pad - P(DZ) + h), None                          # under its foot (_emit: a lifted game), the only other part used
        under = pygame.Rect(round(pad - P(DX)), gy, w, wh - gy).clip(wall.get_rect())
        if under.w > 0 and under.h > 0:
            low = wall.subsurface(under).copy()
        return (ww, wh, low), pad, foot, pieces                         # (the whole picture was four fifths of its memory)
    store = STORE[0]
    return _keep_shadow((key, surf.get_size(), tint, scale.S), make if store is None else lambda: store.get(surf, tint, make))


def _mirror(surf, key=None):
    """The picture's lowest rows upside down, fading from REFLECT_A to nothing: its reflection in the varnish."""
    def make():
        w, h = surf.get_size()
        n = min(h, P(REFLECT))
        rows = pygame.transform.flip(surf.subsurface((0, h - n, w, n)), False, True).convert_alpha() \
            if pygame.display.get_surface() else pygame.transform.flip(surf.subsurface((0, h - n, w, n)), False, True)
        fade = _a(w, n)
        for y in range(n):
            pygame.draw.line(fade, (255, 255, 255, int(REFLECT_A * (1 - y / n) ** 1.4)), (0, y), (w, y))
        out = _a(w, n)
        out.blit(rows, (0, 0))
        out.blit(fade, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return out
    return _keep(_mirrors, (key if key is not None else id(surf), surf.get_size(), scale.S), make)


_PX: dict = {}
_plans: dict = {}           # (game, art height, dim) -> (its picture, its shadows by height, the shadow, height): games()' fast path
#                             (the picture by a weak reference: art's memory limit and game_memory decide how long it lives, not this)
_RESTS: dict = {}           # (media, real, Games size, scale, rest_size) -> its two rest heights (box_height: Python a game a frame)


def _px() -> tuple:
    """This scale's real-pixel constants for shadow() (P() 8 times a game a frame was a fifth of its Python time)."""
    got = _PX.get(scale.S)
    if got is None:
        got = _PX[scale.S] = (P(16), P(3), P(BACK), P(DX), P(FLOOR), P(DZ), P(FOOT) + P(2), P(SOFT * 3), P(120))
    return got


def shadow(c, surf, key, x: float, lift: float, tint=None, alpha: float = 1.0, dy: int = 0, mirror=True, rest=(), out=None, size=None) -> None:
    """A game's shadow on the wall (clipped at the shelf's back edge), the dark line at its foot and its reflection. `lift`: how far
    its foot is above the shelf (real px): the shadow drops away and the foot line and reflection go while it is lifted. `rest`: the
    heights it rests at; between them (the shelf moving) it borrows the nearest shadow made at rest, as it is, and shows no
    reflection, so no picture is made or stretched while it moves. `out`: (wall, floor) lists that get the blits instead (games():
    every game's wall shadows in one batch under one clip, then their foot lines and reflections). `size`: the game's size on the
    screen where `surf` is its picture at another one."""
    if alpha <= .01:
        return
    w, h = surf.get_size()
    resting = not rest or any(abs(h - q) <= 4 for q in rest)
    made = _biggest.setdefault((key, tint), {})                     # the shadows made at rest for this outline, by height
    if resting or not made:
        got = _shadow(surf, key, tint)
        made[h] = got
        while len(made) > 6:
            made.pop(next(iter(made)))
    else:                                                           # moving between rest sizes: the nearest one made, as it is
        got = _nearest(made, size[1] if size else h)                                     # (no picture made or stretched per frame)
    _emit(c, surf, got, x, lift, alpha, dy, mirror, resting, out, size or (None if resting else (w, h)))


def _nearest(made: dict, h: float):
    """The kept shadow to borrow for a game `h` tall: the smallest one tall enough (it is cut at the shelf), else the tallest."""
    return made[min(made, key=lambda q: (q < h - 4, abs(q - h)))]


def _emit(c, surf, got, x, lift, alpha, dy, mirror, resting, out, size=None) -> None:
    """shadow()'s blits for the kept shadow `got`, onto c or into `out`. `size`: the game's size on the screen right now, where the
    shadow is one made for another size (the shelf moving)."""
    w, h = size or surf.get_size()
    (wall_w, wall_h, low), pad, foot, pieces = got
    p16, p3, back, dx, floor, dz, foot_up, _, _ = _px()
    if x + w / 2 + pad + dx < 0 or x - w / 2 - pad - dx > c.get_width():   # off the screen (after the kept shadow above: the
        return                                                                # ones made at rest stay the same as before)
    k = max(0.0, min(1.0, 1 - lift / p16)) if lift > -p3 else 0.0
    fade = alpha if alpha < .999 else None
    wall_out, floor_out = out if out is not None else ([], [])
    more = wall_w - 2 * pad - w                           # how much wider the shadow's own game is
    if size is None or abs(more) < 1:
        ox, oy = x - wall_w / 2 + dx, floor + dy - lift + dz - wall_h + pad
        for pic, (px_, py_) in pieces:
            wall_out.append((pic, (ox + px_, oy + py_), fade))
        if low is not None and lift > floor - back:                                     # lifted clear of the shelf (a jump, a launch): under its foot too
            wall_out.append((low, (ox + round(pad - dx), oy + wall_h - low.get_height()), fade))
        more = 0
    else:
        _borrowed(pieces, wall_h - 2 * pad, h, more, x - w / 2 + dx - pad, floor + dy - lift + dz - pad - h, pad - dz,
                  wall_out, fade)
    if k > .02:
        a = alpha * k
        if more:
            foot = pygame.transform.scale(foot, (max(1, round(foot.get_width() - more)), foot.get_height()))
        fw = foot.get_width()
        floor_out.append((foot, (x - fw / 2, floor + dy - foot_up), a if a < .999 else None))
        if mirror and resting:
            floor_out.append((_mirror(surf, mirror if mirror is not True else None), (x - w / 2, floor + dy), a if a < .999 else None))
    if out is None:
        _flush(c, wall_out, floor_out, back + dy)


def _borrowed(pieces, big, h, more, left, top, rows, wall_out, fade) -> None:
    """A shadow made for a bigger (`more` > 0) or smaller game (`big`: its height), laid around this one (`h`): its right side against
    this game's right side, its left against the left; the upper half from this game's top down, the lower half from its foot up, each to
    this game's middle; and as much of the soft rows above as this game is wide. Blits of parts only: nothing is stretched. (SP 6 t1:
    drawn as it was, it stood beside the game.)"""
    half, mid, down = _middle(h), _middle(big), round(big - h)
    middle = pieces[0][1][0] + pieces[0][0].get_width() / 2 if pieces else 0      # (the soft rows above: the whole shadow's width)
    for pic, (px_, py_) in pieces:
        pw, ph = pic.get_size()
        if py_ >= rows:                                             # a side
            y = py_ - rows
            if y >= mid:                                            # the lower half
                y -= down
                a, b = max(0, half - y), ph
            else:
                a, b = 0, min(ph, half - y)
            if b <= a:
                continue
            if b - a < ph:
                pic = pic.subsurface((0, a, pw, b - a))
            wall_out.append((pic, (left + px_ - (more if px_ + pw / 2 > middle else 0), top + rows + y + a), fade))
        elif more <= 0:
            wall_out.append((pic, (left + px_ - more / 2, top + py_), fade))
        else:                                                       # the rows above: their right end
            cut = min(pw - 1, max(0, round(more)))
            wall_out.append((pic.subsurface((cut, 0, pw - cut, ph)), (left + px_ + cut - more, top + py_), fade))


def _flush(c, wall_out, floor_out, top) -> None:
    """The wall shadows (clipped above the shelf's back edge `top`) in batches, then the foot lines and reflections below it (they
    never meet: FLOOR - FOOT is under BACK, so this order draws the same pixels as one game after another)."""
    clip = c.get_clip()
    c.set_clip(pygame.Rect(0, 0, c.get_width(), top).clip(clip))
    _blits(c, wall_out, False)
    c.set_clip(clip)
    _blits(c, floor_out, True)


def _blits(c, items, mult: bool) -> None:
    if isinstance(c, gpu_layers.Layers):                            # (each at its own alpha there: no faded copy)
        for pic, at, a in items:
            c.blit(pic, at, None, 0, None if a is None else int(255 * a))
        return
    run = []
    for pic, at, a in items:
        if a is None:
            run.append((pic, at))
            continue
        if run:
            c.blits(run, doreturn=False)
            run = []
        if mult:                                                    # a foot line / reflection fading: as before (a faded copy)
            pic = pic.copy()
            pic.fill((255, 255, 255, int(255 * a)), special_flags=pygame.BLEND_RGBA_MULT)
            c.blit(pic, at)
        else:                                                       # a wall piece: the kept piece's own alpha for this blit
            pic.set_alpha(int(255 * a))
            c.blit(pic, at)
            pic.set_alpha(255)                                      # (None would switch its blending off: a black block next time)
    if run:
        c.blits(run, doreturn=False)


def _outline_of(theme, g, surf) -> tuple:
    """(what games with the same shadow share, the colour a clear shell gives it or None)."""
    from . import shells
    colour, finish = shells.resolve(theme, g)
    tint = shells.parse_hex(colour) if finish == "clear" and str(colour).startswith("#") else None
    return (g.system.media, tint is not None, round(100 * surf.get_width() / max(1, surf.get_height()))), tint


def warm_steps(r, shown, first=frozenset()) -> tuple:
    """The games' shadows at rest, one job each, nearest first: (those made behind the loading screen, preload.py; those for the thread,
    make_ahead). `shown`: (game, its picture at rest). Each was ~8 ms on the PC in the first frame of a shelf (2026-12-22). `first`: the
    keys of the games on the shelf that will be shown: all of theirs are made. (SP 6 2026-12-23, 66 ports: those past the first 80 were
    made in the middle of a scroll, 20 to 35 ms each.)"""
    now, later, seen = [], [], set()
    for g, surf in shown:
        key, tint = _outline_of(r.theme, g, surf)
        at = (key, surf.get_size(), tint)
        if at in seen or len(seen) >= SHADOWS * 3 // 4 or len(now) >= AHEAD and g.key not in first:
            continue
        seen.add(at)
        (now if len(now) < AHEAD else later).append(lambda surf=surf, key=key, tint=tint: _at_rest(surf, key, tint))
    return now, later


def games(r, c, order, floor) -> None:
    """Each game's shadow, foot line and reflection (shelf_fx.draw_media, before the games). A game between its rest sizes (the
    shelf moving) is looked up at the nearest rest size, a picture art keeps, so nothing is resized here for it."""
    rests: dict = {}
    far = _px()[-1]
    kept = getattr(r.art, "scaled", None)
    wall_out, floor_out = [], []
    for _, g, kind, st in order:
        if st["alpha"] <= .01:
            continue
        h = st["h"] * st["zoom"]
        m, real_ = g.system.media, st.get("real", False)
        rest = rests.get((m, real_))
        if rest is None:
            rk = (m, real_, getattr(getattr(r, "cfg", None), "games_zoom", None), scale.S, id(r.art.rest_size))
            rest = rests[(m, real_)] = _RESTS.get(rk) or _RESTS.setdefault(rk, [r.art.rest_size(m, d, real_) for d in (False, True)])
        lift = st["lift"] if "cy" not in st else floor - (st["cy"] + h / 2)
        if lift < -far:
            continue
        near = min(rest, key=lambda q: abs(q - h)) if rest else h
        resting = abs(near - h) <= 4
        q = max(8, int(round(near / 4)) * 4)                        # (its rest size also when up to 4 px off: at its own height it got a
                                                                    # picture and a shadow of its own there, 20 to 50 ms on the SP)
        surf = kept.get((g.key, q, st["dim"])) if kept is not None else None   # (art.get's own first look)
        if surf is None and not resting and kept is not None:      # moving: only its size and outline count here (no reflection),
            surf = kept.get((g.key, q, not st["dim"]))              # which the other dimming's kept picture has too (no resize a frame)
        if surf is None:
            surf = r.art.get(g, near, dim=st["dim"], real=real_)
        x = st["x"]
        turning = abs(st.get("yaw") or 0.0) > .5 or abs(st.get("pitch") or 0.0) > .5 or abs(st.get("angle") or 0.0) > .5   # (a turned or rolling game: no flat reflection)
        mirror = False if turning or not resting else (g.key, st["dim"])
        plan = _plans.get((g.key, q, st["dim"])) if resting else None
        if plan is not None and plan[0]() is surf and st["alpha"] > .01:   # the same picture as last time: its shadow as found then
            _, made, got, h_ = plan                                 # (a new colour or finish makes a new picture: looked up anew)
            if made.get(h_) is not got:                             # (as shadow() keeps it among the ones made at rest)
                made[h_] = got
                while len(made) > 6:
                    made.pop(next(iter(made)))
            _emit(c, surf, got, x, lift, st["alpha"], 0, mirror, True, (wall_out, floor_out))
            continue
        w, h_ = surf.get_size()
        key, tint = _outline_of(r.theme, g, surf)
        shadow(c, surf, key, x, lift, tint, st["alpha"], mirror=mirror, rest=() if resting else (-999,), out=(wall_out, floor_out),
               size=None if resting else (w * h / max(1, h_), h))
        if resting and st["alpha"] > .01:
            made = _biggest.get((key, tint))
            if made is not None and h_ in made:
                _plans[(g.key, q, st["dim"])] = (weakref.ref(surf), made, made[h_], h_)
                if len(_plans) > KEPT:
                    del _plans[next(iter(_plans))]
    _flush(c, wall_out, floor_out, _px()[2])


# -- the Systems page's consoles ------------------------------------------------------------------------------------------------

_console_of: dict = {}      # shelf id -> its full-size picture (weakly): another one = a new icon or colour, its shadows are made anew


def console_rests(heights) -> tuple:
    """The heights ConsoleCache draws for these (its steps of 4)."""
    return tuple(max(8, int(round(h / 4)) * 4) for h in heights)


def _console_shadow(cache, sid, surf, settled: bool, full: int):
    """(its kept shadow, resting): one per rest height, made once (`full`: the chosen one's). Between those (the page moving) the nearest one made is borrowed:
    a new one for every height on the way was 2-4 ms a frame on the PC (SP 6 t1 2026-12-22: Systems page 95th 96 ms)."""
    base = cache.base.get(sid)
    known = _console_of.get(sid)
    key = ("console", sid)
    if base is not None and (known is None or known() is not base):
        if known is not None:
            _biggest.pop((key, None), None)
            for store in (_shadows, _mirrors):
                for k in [k for k in list(store) if isinstance(k[0], tuple) and k[0][:2] == key]:
                    del store[k]
        _console_of[sid] = weakref.ref(base)
    made = _biggest.setdefault((key, None), {})
    h = surf.get_height()
    got = made.get(h)
    if got is not None:
        return got, settled
    if not settled:
        if not made or max(made) < h - 4:                            # none big enough yet: the chosen one's, needed next anyway
            big = cache.get_exact(sid, full)
            made[big.get_height()] = _shadow(big, key, None)
        return _nearest(made, h), False
    got = made[h] = _shadow(surf, key, None)
    while len(made) > 6:
        made.pop(next(iter(made)))
    return got, settled


def consoles(c, cache, items, sid_of, rests_of, still: bool = True) -> None:
    """The shadows, foot lines and reflections of the Systems page's consoles (`items`: ui._carousel's). `rests_of`(i): the heights
    console i rests at; `still`: False while the whole page changes size (no height is a resting one then)."""
    wall_out, floor_out = [], []
    for ad, x, surf, lift, i in items:
        sid, h = sid_of(i), surf.get_height()
        rests = rests_of(i)
        got, resting = _console_shadow(cache, sid, surf, still and h in rests, max(rests))
        dim = ad > 0.5
        exact = cache.scaled.get((sid, h, dim)) is surf              # (a quick stand-in's reflection is kept apart from the real one's)
        _emit(c, surf, got, x, scale.pxf(lift), 1.0, 0, ("console", sid, dim, exact), resting, (wall_out, floor_out),
              None if resting else surf.get_size())
    _flush(c, wall_out, floor_out, _px()[2])


def warm_console(cache, sid, height: float, dim: bool) -> None:
    """One console's picture, shadow and reflection at one of its rest heights, before the Systems page first needs them."""
    q = console_rests((height,))[0]
    surf = cache.get_exact(sid, q, dim)
    _console_shadow(cache, sid, surf, True, q)
    _mirror(surf, ("console", sid, dim, True))
