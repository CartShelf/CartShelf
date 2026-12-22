"""The 3D room (owner, 2026-12-21, mock-ups B6/B7; 0.9.18): the house wall with a deep, lit shelf in front of it.

What the owner picked: the house wall in its own paint, endless from left to right (no side walls, corners or ceiling); the carts face-on as
always; a deep varnished shelf whose top face is seen from a little above, with a lit front lip; soft shadows behind the carts
and a faint reflection of each one in the varnish; one soft square of window light that the user places on the wall (a wall
item, window_light.py: it moves like a sticker, never turns, and removing it turns the light off); the console bottom as a solid
block with its slot cut into the top (bars.py, TOP_H).

Everything is drawn once: the shelf band (the wall's band with the shelf in it, opaque, one blit a frame, like still_band), each
outline's shadow and the reflection of each picture (kept like wall_scene's shadows). Nothing is drawn per pixel per frame, so the
CPU path and the GPU path draw the same thing at the same cost as Stationary edgeless plus one small blit per game.

Stored as the house wall's Real shelf "room" (theme.wall_shelf); theme.real_shelf() reads it as "off" (no board, no brackets,
nothing slides), so every place that treats Stationary edgeless leaves the room alone; theme.room() says it is on.

Units: handheld units (scale.px), like wall_scene."""
from __future__ import annotations

import random
import weakref

import pygame

from . import scale
from .scale import px as P
from .scene import _shade, _vgrad
from .wall_scene import FLOOR, _a, _grain_wrap, blur

BACK = 322                  # the top face's back edge (where it meets the wall)
EDGE = 352                  # its front edge, the lit lip
FRONT = 382                 # the foot of the front face
LIP = 2                     # rows of the lit lip
UNDER = 26                  # the shelf's soft shadow on the wall below it
DX, DZ, SOFT = 14, 10, 7    # a game's shadow on the wall: right, down, blur (the light: upper left, in front)
DARK = 70                   # its darkness
FOOT = 5                    # the dark line where a game stands on the varnish
REFLECT = EDGE - FLOOR      # the reflection's rows (from the game's foot to the lip)
REFLECT_A = 70              # its strength at the foot (fades to nothing at the lip)
KEPT = 160

_bands: dict = {}
_shadows: dict = {}
_mirrors: dict = {}
_biggest: dict = {}


def _keep(store: dict, key, make):
    got = store.get(key)
    if got is None:
        got = store[key] = make()
        if len(store) > KEPT:
            for old in list(store)[:len(store) - KEPT]:
                del store[old]
    return got


def forget() -> None:
    """A theme change: everything is made again when needed."""
    _bands.clear()
    _shadows.clear()
    _mirrors.clear()
    _biggest.clear()
    _RESTS.clear()
    _plans.clear()
    _console_of.clear()


# -- the shelf band (static) ---------------------------------------------------------------------------------------------------

def band(back, wood, dy: int = 0) -> tuple:
    """(picture, y): the background's rows from just above the shelf's back edge to below its shadow, with the shelf drawn in. Made
    once per wall / wood / floor; opaque, so a frame costs one plain blit."""
    w, h = back.get_size()
    key = (id(back), w, h, tuple(wood), dy, scale.S)
    got = _bands.get(key)
    if got is None:
        y0 = max(0, P(BACK) + dy - P(4))
        y1 = min(h, P(FRONT) + dy + P(UNDER))
        pic = back.subsurface((0, y0, w, max(1, y1 - y0))).copy()
        _draw_shelf(pic, wood, P(BACK) + dy - y0)
        got = (pic.convert() if pygame.display.get_surface() else pic, y0)
        _bands.clear()                                                    # one at a time: a new wall, wood or floor replaces it
        _bands[key] = got
    return got


def _draw_shelf(pic, wood, top: int) -> None:
    w = pic.get_width()
    rng = random.Random(21)
    th, fh = P(EDGE) - P(BACK), P(FRONT) - P(EDGE)
    seam = _a(w, P(4))                                                    # the wall darkens just above the shelf (it meets the wall)
    for y in range(P(4)):
        pygame.draw.line(seam, (0, 0, 0, int(60 * (y + 1) / P(4))), (0, y), (w, y))
    pic.blit(seam, (0, top - P(4)))
    face = pygame.Surface((w, th))                                        # the top face: darker at the back, lit at the front
    face.blit(_vgrad(w, th, _shade(wood, .46), _shade(wood, .92)), (0, 0))
    lay = _a(w, th)
    _grain_wrap(lay, rng, wood, int(110 * w / P(720)), 80, 420)
    face.blit(lay, (0, 0))
    glow = _a(max(1, w // 8), max(1, th))                                 # the varnish catching the light, left of the middle
    pygame.draw.ellipse(glow, (255, 236, 200, 46), (glow.get_width() * .08, th * .35, glow.get_width() * .55, th * .9))
    face.blit(pygame.transform.smoothscale(pygame.transform.smoothscale(glow, (max(1, w // 40), max(1, th // 4))), (w, th)), (0, 0))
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
    under = _a(w, P(UNDER))                                               # the shelf's shadow on the wall below
    for y in range(P(UNDER)):
        pygame.draw.line(under, (0, 0, 0, int(120 * (1 - y / P(UNDER)) ** 2)), (0, y), (w, y))
    pic.blit(under, (0, top + th + fh))


# -- each game: its shadow and its reflection (made once per outline / picture) -------------------------------------------------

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
        # only what shows past the game itself is kept (it hides the rest): the soft rows above it, the columns left and right of it
        # (SP cost: about a fifth of the whole picture's blend)
        ww, wh = wall.get_size()
        gx, gy = pad - P(DX), pad - P(DZ)                                 # the game's own place on this picture
        pieces = []
        for r_ in (pygame.Rect(0, 0, ww, max(0, gy)), pygame.Rect(0, max(0, gy), max(0, gx), wh - max(0, gy)),
                   pygame.Rect(gx + w, max(0, gy), max(0, ww - gx - w), wh - max(0, gy))):
            r_ = r_.clip(wall.get_rect())
            if r_.w > 0 and r_.h > 0:
                piece = wall.subsurface(r_)
                used = piece.get_bounding_rect(1)                         # its see-through margins cost a blend for nothing
                if used.w > 0 and used.h > 0:
                    pieces.append((piece.subsurface(used).copy(), (r_.x + used.x, r_.y + used.y)))
        return wall, pad, foot, pieces
    return _keep(_shadows, (key, surf.get_size(), tint, scale.S), make)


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
    wall, pad, foot, pieces = got
    p16, p3, back, dx, floor, dz, foot_up, _, _ = _px()
    if x + w / 2 + pad + dx < 0 or x - w / 2 - pad - dx > c.get_width():   # off the screen (after the kept shadow above: the
        return                                                                # ones made at rest stay the same as before)
    k = max(0.0, min(1.0, 1 - lift / p16)) if lift > -p3 else 0.0
    fade = alpha if alpha < .999 else None
    wall_out, floor_out = out if out is not None else ([], [])
    more = wall.get_width() - 2 * pad - w                           # how much wider the shadow's own game is
    if size is None or abs(more) < 1:
        ox, oy = x - wall.get_width() / 2 + dx, floor + dy - lift + dz - wall.get_height() + pad
        for pic, (px_, py_) in pieces:
            wall_out.append((pic, (ox + px_, oy + py_), fade))
        more = 0
    else:
        _borrowed(pieces, wall.get_width(), more, x - w / 2 + dx - pad, floor + dy - lift + dz - pad - h, pad - dz, pad - dx, wall_out, fade)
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


def _borrowed(pieces, ww, more, left, top, rows, cols, wall_out, fade) -> None:
    """A shadow made for a bigger (`more` > 0) or smaller game, laid around this one: its right side against this game's right side,
    its left against the left, both from this game's top down (the shelf's back edge cuts what is too long), and as much of the soft
    rows above as this game is wide. Blits of parts only: nothing is stretched. (SP 6 t1: drawn as it was, it stood beside the game.)"""
    for pic, (px_, py_) in pieces:
        if py_ >= rows:                                             # a side
            wall_out.append((pic, (left + px_ - (more if px_ > cols else 0), top + py_), fade))
        elif more <= 0:
            wall_out.append((pic, (left + px_ - more / 2, top + py_), fade))
        else:                                                       # the rows above: their right end
            cut = min(pic.get_width() - 1, max(0, round(more)))
            wall_out.append((pic.subsurface((cut, 0, pic.get_width() - cut, pic.get_height())), (left + px_ + cut - more, top + py_), fade))


def _flush(c, wall_out, floor_out, top) -> None:
    """The wall shadows (clipped above the shelf's back edge `top`) in batches, then the foot lines and reflections below it (they
    never meet: FLOOR - FOOT is under BACK, so this order draws the same pixels as one game after another)."""
    clip = c.get_clip()
    c.set_clip(pygame.Rect(0, 0, c.get_width(), top).clip(clip))
    _blits(c, wall_out, False)
    c.set_clip(clip)
    _blits(c, floor_out, True)


def _blits(c, items, mult: bool) -> None:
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
            pic.set_alpha(None)
    if run:
        c.blits(run, doreturn=False)


def games(r, c, order, floor) -> None:
    """Each game's shadow, foot line and reflection (shelf_fx.draw_media, before the games). A game between its rest sizes (the
    shelf moving) is looked up at the nearest rest size, a picture art keeps, so nothing is resized here for it."""
    from . import shells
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
        want = h if resting else near
        q = max(8, int(round(want / 4)) * 4)
        surf = kept.get((g.key, q, st["dim"])) if kept is not None else None   # (art.get's own first look)
        if surf is None and not resting and kept is not None:      # moving: only its size and outline count here (no reflection),
            surf = kept.get((g.key, q, not st["dim"]))              # which the other dimming's kept picture has too (no resize a frame)
        if surf is None:
            surf = r.art.get(g, want, dim=st["dim"], real=real_)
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
        colour, finish = shells.resolve(r.theme, g)
        tint = shells.parse_hex(colour) if finish == "clear" and str(colour).startswith("#") else None
        key = (m, tint is not None, round(100 * w / max(1, h_)))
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
                for k in [k for k in store if isinstance(k[0], tuple) and k[0][:2] == key]:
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
