"""Carts that turn in 3D on the shelf (2026-12-19, GBA first; owner: "as close to a real cartridge as we can get",
and it must stay as snappy as the flat shelf).

The cart picture itself is the lit one Shell Studio made (tools/shellstudio/lit.py); here it is only turned:
  yaw   (degrees, + = the right edge comes towards you)   pitch (+ = the top goes back)
in perspective, with the cart's edge (its real thickness) showing as shaded side faces.

Cheap by design, so a scroll stays under the frame budget on the RG SP:
- at rest the shelf's own picture is drawn as always (yaw and pitch 0 = nothing here runs);
- angles are kept in steps of STEP degrees and each turned picture is cached (LRU), so a scroll through
  the same games only blits;
- the front is cut into at most STRIPS column strips (each scaled to its perspective height), the edge is
  ~40 filled polygons from the picture's outline.

Motion comes from the shelf's own camera (how far the camera still has to go), so it is exactly as fast as
the flat shelf and never holds up a press.
"""
from __future__ import annotations

import math
from collections import OrderedDict

import pygame

from . import one_pixel  # noqa: F401,E402 - the guard round pygame's smoothscale

# media -> thickness as a share of the cart's width (real mm, tools/shellstudio/lit.THICK / the spec's width).
# A media turns in 3D only when it is listed here (and its lit picture is exported: assets/carts/<media>.over.png).
MEDIA = {
    "gba": 7.6 / 57.5,
    "gb": 7.8 / 57.0, "gbc": 9.0 / 57.0,     # Game Boy / Color: same 57 mm shell (lit.py THICK)
    "n64": 18.5 / 116.0,
    "md": 17.0 / 109.0,
    "nds": 3.8 / 33.0,
    "snes": 19.7 / 134, "sfc": 20.0 / 127, "nes": 17.0 / 120,     # 0.9.17 (consolemods.org thicknesses, spec widths)
    "port": 8.0 / 60.0,          # our Deck-style Ports cart (assets/shells/port.json)
    "hucard": 2.4 / 45.6,        # PC Engine card (assets/shells/hucard.json)
    "floppy": 1.8 / 133.35,      # 5.25in floppy sleeve (assets/shells/floppy.json)
    "pcb": 3.0 / 240.0,          # arcade game board (assets/shells/pcb.json)
    "pico8": 8.0 / 40.0,         # PICO-8 cart (assets/shells/pico8.json)
    # The other carts and cards (2026-12-21): real thickness (lit.THICK / the spec's thick_mm) over the spec's width.
    "sms": 16.0 / 124.0, "atari": 20.0 / 80.0, "s32x": 16.0 / 109.0, "ngpc": 8.0 / 44.0, "lynx": 2.4 / 56.0,
    "wsc": 8.0 / 66.5, "vb": 6.6 / 75.8, "neogeo": 31.75 / 190.5,
    "n3dscard": 3.8 / 33.0, "switchcard": 3.3 / 21.0, "stream": 10.0 / 62.0,      # PC build
    "umd": 4.2 / 65.0,       # PSP UMD: 65 x 64 x 4.2 mm (2026-12-21, 0.9.17 3D discs)
}
# Where the edge colour is read (fractions of the picture) when the default spot (8 % in, half way down) is the
# sticker, a stripe, a groove or the rim: a flat patch of plastic, so a recoloured shell's edge follows it.
EDGE_AT = {"sms": (0.35, 0.325), "atari": (0.075, 0.9), "s32x": (0.05, 0.1), "ngpc": (0.05, 0.125),
           "lynx": (0.05, 0.12), "wsc": (0.1, 0.06), "vb": (0.05, 0.3), "neogeo": (0.12, 0.4),
           "n3dscard": (0.05, 0.15), "switchcard": (0.075, 0.93), "stream": (0.05, 0.16)}
# Discs (2026-12-21, 0.9.17): thickness as a share of the diameter. They turn (and roll) in gpu_discs.py, not here:
# a disc is 1.2 mm thick (CD / DVD), drawn 1.6 mm so the rim still shows as a line at the SP's size.
DISCS = {"disc": 1.6 / 120, "cd": 1.6 / 120, "dvd": 1.6 / 120, "gcdisc": 1.6 / 80}
STEP = 3                        # degrees between kept angles
STRIPS = 12                     # front-face column strips
LIMIT = 160                     # turned pictures kept
LAST = 12                       # ... while a game runs: the carts in view, for the way back
_lean = [False]                 # little memory left (memory_keeper.py): half as many
FOCAL = 3.2                     # camera distance in cart widths (bigger = flatter perspective)
LEAN = 22.0                     # degrees of lean per shelf step still to travel (while sliding)
SIDE = 9.0                      # neighbours turn this far towards the middle
NEIGHBOURS = [True]             # the neighbours turn too (remote `gpu side 0|1`: A/B for speed; False = the picked one only)
PICK = 26.0                     # the picked cart swings in from this angle as the camera arrives

_cache: OrderedDict = OrderedDict()
_scaled: dict = {}            # game -> (turned picture, width, that picture at that width): the last one drawn
_angles: dict = {}            # (game, bucket) -> its kept cache keys (the nearest angle, without a scan)
_outlines: OrderedDict = OrderedDict()
OUTLINES = 1500                 # ... a whole library's (preload.py), a few KB each
BUCKET = 0.04                   # turned pictures are made at sizes 4 % apart and drawn as they are (at most 2 % off)
OUTLINE_MISS = 0.85              # px (on a cart 190 px tall, the SP's) the side may stray from the picture's edge
OUTLINE_MOST = 40               # points at most (our own carts have 5 to 38). A photo's ragged edge had 300 to 400, each a side to draw in every
                                # frame it is on the screen (SP 5 2026-12-22, N64 shelf: 35 to 38 ms a frame beside such carts)
BUILDS_PER_FRAME = 1            # at most this many new turns a frame; others use the nearest kept angle, else stay flat
_budget = [BUILDS_PER_FRAME]
SP_NOTE = "SP 6 2026-12-19: per-frame builds at every size cost 80 ms draw; buckets + budget + screen-format pictures"


def new_frame() -> None:
    """shelf_fx.draw_media calls this once a frame: the build budget starts again."""
    _budget[0] = BUILDS_PER_FRAME


def wanted(media: str) -> bool:
    return media in MEDIA


def angles(d: float, travel: float) -> tuple:
    """(yaw, pitch) for a cart `d` shelf steps from the camera while the camera still has `travel` steps to go
    (sel - cam: + = moving right). The picked cart swings round to face you as the camera lands on it and rests
    exactly face-on (owner); the others turn a little towards the middle and lean with the motion."""
    near = min(abs(d), 1.0)
    yaw = -math.copysign(SIDE * near, d) if d else 0.0
    yaw -= max(-1.0, min(1.0, travel)) * LEAN * (1 - near)          # the picked one: swing in
    yaw -= max(-1.0, min(1.0, travel)) * LEAN * 0.45 * near         # the others: lean with the slide
    pitch = -abs(travel) * 6.0 * (1 - near)                          # tips towards you a little while it comes in
    return max(-35.0, min(35.0, yaw)), max(-20.0, min(20.0, pitch))


def _q(v: float) -> int:
    return int(round(v / STEP)) * STEP


def _bucket(w: int) -> int:
    """The size a turn is made at for a picture w wide (steps of BUCKET, never under 24 px)."""
    if w < 24:
        return w
    n = round(math.log(w) / math.log(1 + BUCKET))
    return max(24, int(round((1 + BUCKET) ** n)))


def _outline(surf: pygame.Surface, key) -> list:
    """The picture's outline as fractions of its size (-0.5..0.5), made once per game, dimmed or not: it is the same picture
    (each had its own until 0.9.19, and the dimmed one was never renewed)."""
    key = (key[0], False)
    pts = _outlines.get(key)
    if pts is None:
        pts = keep_outline(key, outline_of(surf))
    else:
        _outlines.move_to_end(key)
    return pts


def outline_of(surf: pygame.Surface) -> list:
    """_outline's points for a picture: only where it turns, and never more than OUTLINE_MISS px off the picture's own edge
    (a ragged one more: OUTLINE_MOST).
    (Until 0.9.18 every 36th of the way round was taken: the corners in between were cut, so the side came away from the
    front at each step, notch and corner; owner 2026-12-22.) Also called on the label threads (art.ArtCache._build_with)."""
    w, h = surf.get_size()
    mask = pygame.mask.from_surface(surf, 127)
    raw = mask.outline()
    if raw and max(x for x, _ in raw) - min(x for x, _ in raw) < w / 2:      # a speck beside the cart was found first
        raw = mask.connected_component().outline()
    miss = OUTLINE_MISS * max(1.0, h / 190) ** 0.5            # a bigger screen shows more, but not every pixel's step
    pts = _corners(raw, miss)
    while len(pts) > OUTLINE_MOST:                            # ragged: its larger turns only
        miss *= 1.4
        pts = _corners(pts, miss)
    return [((x + 0.5) / w - 0.5, (y + 0.5) / h - 0.5) for x, y in pts]


def _corners(raw: list, miss: float) -> list:
    """The points of a closed pixel outline that matter: with straight lines between them, no left out point is more than
    `miss` px off (Douglas-Peucker). Points inside a straight run go first, in one pass, so it stays cheap."""
    if raw and raw[0] == raw[-1]:
        raw = raw[:-1]
    n = len(raw)
    pts = [raw[i] for i in range(n)
           if (raw[i][0] - raw[i - 1][0], raw[i][1] - raw[i - 1][1])
           != (raw[(i + 1) % n][0] - raw[i][0], raw[(i + 1) % n][1] - raw[i][1])]
    if len(pts) < 5:
        return pts or raw
    far = max(range(len(pts)), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
    pts.append(pts[0])
    keep = {0, far}
    todo = [(0, far), (far, len(pts) - 1)]
    while todo:
        a, b = todo.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        long = math.hypot(dx, dy)
        worst, at = miss, 0
        for i in range(a + 1, b):
            x, y = pts[i]
            off = abs(dx * (y - ay) - dy * (x - ax)) / long if long else math.hypot(x - ax, y - ay)
            if off > worst:
                worst, at = off, i
        if at:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [pts[i] for i in sorted(keep)]


def keep_outline(key, pts: list) -> list:
    _outlines[key] = pts
    _outlines.move_to_end(key)
    while len(_outlines) > OUTLINES:
        _outlines.popitem(last=False)
    return pts


def _edge_colour(surf: pygame.Surface, media: str = "") -> tuple:
    w, h = surf.get_size()
    fx, fy = EDGE_AT.get(media, (0.08, 0.5))                   # the plastic beside the label (not the dark rim)
    c = surf.get_at((min(w - 1, max(0, int(w * fx))), min(h - 1, int(h * fy))))
    return c[0], c[1], c[2]


def turned(ref: pygame.Surface, key, media: str, yaw: float, pitch: float, width: float | None = None,
           dim: bool = False, still: bool = False) -> pygame.Surface:
    """`ref` (the cart picture at the picked cart's size, facing you) turned by yaw / pitch, cropped to what it
    covers (centred like `ref`), then scaled (nearest, cheap) by width / ref's width. Turns are made ONCE per game
    at that one size (SP 6 round 2: a turn per size bucket meant a new build on 1 frame in 5 while sliding) and
    kept; prebake() makes the ones a one-step move needs while the shelf stands still."""
    qy, qp = _q(yaw), _q(pitch)
    W = ref.get_width()
    if not qy and not qp:
        if dim:
            return None                                  # flat and dimmed: the caller's own picture
        out = ref
    else:
        out = _get(ref, key, media, qy, qp, dim=dim)
        if out is None:
            return None                                  # not made yet (frame budget): the caller draws it flat
    if width is None or abs(width - W) < 0.5:
        return out
    tw = int(round(width))
    last = _scaled.get(key)
    k = tw / W
    size = (max(1, round(out.get_width() * k)), max(1, round(out.get_height() * k)))
    if last is not None and last[0] is out and last[1] == tw and (last[3] or not still):   # same as last frame
        return last[2]
    if still:
        pic = pygame.transform.smoothscale(out, size)              # standing still: smoothed once (clean edges)
        _scaled[key] = (out, tw, pic, True)
        return pic
    pic = pygame.transform.scale(out, size)                        # moving: the plain, fast resize
    _scaled[key] = (out, tw, pic, False)
    if len(_scaled) > 24:
        _scaled.pop(next(iter(_scaled)))
    return pic


def _get(ref, key, media, qy, qp, build=True, dim=False):
    W = ref.get_width()
    ck = (key, W, qy, qp)
    out = _cache.get(ck)
    if out is not None:
        _cache.move_to_end(ck)
        return out
    if not build or _budget[0] <= 0:             # over budget: the nearest angle already made, else flat for now
        kept = _angles.get((key, W))
        if not kept or not build:
            return None
        return _cache.get(min(kept, key=lambda k: abs(k[2] - qy) + abs(k[3] - qp)))
    _budget[0] -= 1
    big = _turn(ref, key, media, qy, qp)
    if dim:                                          # a neighbour: dimmed like art.ArtCache's (no dim picture needed)
        big.fill((150, 150, 158), special_flags=pygame.BLEND_RGB_MULT)
    box = big.get_bounding_rect()
    cx, cy = big.get_width() / 2, big.get_height() / 2       # crop round the face's centre (keeps it centred)
    hw = max(cx - box.left, box.right - cx)
    hh = max(cy - box.top, box.bottom - cy)
    crop = pygame.Rect(int(cx - hw), int(cy - hh), int(2 * hw) + 1, int(2 * hh) + 1).clip(big.get_rect())
    from .art import fast
    out = fast(big.subsurface(crop).copy())
    _cache[ck] = out
    _angles.setdefault((key, W), []).append(ck)
    _fit()
    return out


def set_lean(on: bool) -> None:
    """Keep half as many turned pictures, or all again. The oldest go at once."""
    _lean[0] = on
    _fit()


def before_game() -> None:
    """All but the LAST newest go (35 MB on a 640x480 screen when full); the outlines stay, a few KB each."""
    _fit(LAST)
    _scaled.clear()
    _baked.clear()


def _fit(limit: int | None = None) -> None:
    while len(_cache) > (limit if limit is not None else LIMIT // 2 if _lean[0] else LIMIT):
        old, _ = _cache.popitem(last=False)
        _baked.clear()                                   # something was dropped: check the games again
        lst = _angles.get(old[:2])
        if lst and old in lst:
            lst.remove(old)
            if not lst:
                _angles.pop(old[:2], None)


def move_angles(d_rest: int) -> list:
    """(dim, yaw, pitch) a cart `d_rest` steps from the picked one goes through in a one-step move either way."""
    seen = []
    for step in (1, -1):
        for n in range(0, 21):
            travel = step * n / 20                     # still to go after the press (1 -> 0)
            d = d_rest - step + travel                 # its distance from the camera then
            if abs(d) >= 1.6:
                continue
            yaw, pitch = angles(d, travel)
            k = (abs(d) > 0.5, _q(yaw), _q(pitch))
            if (k[1] or k[2]) and k not in seen:
                seen.append(k)
    return seen


_baked: OrderedDict = OrderedDict()     # (game key, distance, size) whose one-step turns are all made


def make(ref, key, media: str, yaw: float, pitch: float, dim: bool = False) -> bool:
    """This turn, whatever the frame's budget; False = it was there already."""
    qy, qp = _q(yaw), _q(pitch)
    if (key, ref.get_width(), qy, qp) in _cache:
        return False
    new_frame()
    _get(ref, key, media, qy, qp, dim=dim)
    return True


def prebake(gkey, d_rest: int, ref_h: float, media: str, picture) -> bool:
    """While the shelf stands still: make the next turn a one-step move will need for this game (`picture(dim)`
    gives its picture at the picked size), at most the frame's budget. True = all of its turns are made (nothing
    was built: go on to the next game); a game done once costs one set lookup a frame after that."""
    done = (gkey, d_rest, round(ref_h))
    if done in _baked:
        return True
    for dim, yaw, pitch in move_angles(d_rest):
        if _budget[0] <= 0:
            return False
        ref = picture()
        if ref is None:                              # its art isn't there yet: no turns of a stand-in
            return True
        if (((gkey, dim), ref.get_width(), yaw, pitch)) not in _cache:
            _get(ref, (gkey, dim), media, yaw, pitch, dim=dim)
            if _budget[0] <= 0:
                return False
    _baked[done] = True
    while len(_baked) > 64:
        _baked.popitem(last=False)
    return True


def _turn(surf, key, media, yaw, pitch):
    W, H = surf.get_size()
    a, b = math.radians(yaw), math.radians(pitch)
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    f = FOCAL * W
    T = MEDIA.get(media, 0.12) * W
    pad = int(T + W * 0.08) + 2
    out = pygame.Surface((W + 2 * pad, H + 2 * pad), pygame.SRCALPHA)
    cx, cy = out.get_width() / 2, out.get_height() / 2

    def proj(x, y, z):
        x1 = x * ca + z * sa
        z1 = -x * sa + z * ca
        y2 = y * cb - z1 * sb
        k = f / (f + y * sb + z1 * cb)
        return cx + x1 * k, cy + y2 * k

    # the edge: each outline step joined front to back, shaded by which way it faces (light from top left)
    base = _edge_colour(surf, media)
    pts = [(x * W, y * H) for x, y in _outline(surf, key)]
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        nx, ny = (y1 - y0), -(x1 - x0)
        ln = math.hypot(nx, ny) or 1.0
        nx, ny = nx / ln, ny / ln
        if -nx * sa * cb + ny * sb >= -0.02:          # this side faces away from the camera
            continue
        lit = 0.55 + 0.35 * max(-1.0, min(1.0, -nx * 0.55 - ny * 0.8))
        col = (int(base[0] * lit), int(base[1] * lit), int(base[2] * lit))
        pygame.draw.polygon(out, col, (proj(x0, y0, 0), proj(x1, y1, 0), proj(x1, y1, T), proj(x0, y0, T)))
    # the front: column strips, each scaled (nearest) to its own perspective height
    strips = max(1, min(STRIPS, W // 4))
    edges = [round(W * i / strips) for i in range(strips + 1)]
    for i in range(strips):
        sx, ex = edges[i], edges[i + 1]
        if ex <= sx:
            continue
        xa, xb = sx - W / 2, ex - W / 2
        tl, bl, tr = proj(xa, -H / 2, 0), proj(xa, H / 2, 0), proj(xb, -H / 2, 0)
        lo = int(min(tl[0], tr[0]))
        cw = max(1, int(math.ceil(max(tl[0], tr[0]))) - lo)
        ch = max(1, int(round(bl[1] - tl[1])))
        out.blit(pygame.transform.scale(surf.subsurface((sx, 0, ex - sx, H)), (cw, ch)), (lo, int(round(tl[1]))))
    return out


def forget(gkey=None) -> None:
    """This game's picture (None = every one) is about to change: its turns and outline go. The outline of the old shape stood
    beside the new one as a thin dark line (an N64 cart, 2026-12-23)."""
    if gkey is None:
        clear()
        return
    for kept in (_cache, _baked):
        for k in [k for k in kept if (k[0][0] if kept is _cache else k[0]) == gkey]:
            del kept[k]
    for kept in (_angles, _scaled, _outlines):
        for k in [k for k in kept if (k[0][0] if kept is _angles else k[0]) == gkey]:
            del kept[k]


def clear() -> None:
    _cache.clear()
    _scaled.clear()
    _baked.clear()
    _angles.clear()
    _outlines.clear()
