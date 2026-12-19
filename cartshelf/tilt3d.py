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

MEDIA = {"gba": 7.6 / 57.5}     # media -> thickness as a share of the cart's width (GBA: 7.6 mm / 57.5 mm)
STEP = 2                        # degrees between kept angles
STRIPS = 20                     # front-face column strips
LIMIT = 48                      # turned pictures kept
FOCAL = 3.2                     # camera distance in cart widths (bigger = flatter perspective)
LEAN = 22.0                     # degrees of lean per shelf step still to travel (while sliding)
SIDE = 9.0                      # neighbours turn this far towards the middle
PICK = 26.0                     # the picked cart swings in from this angle as the camera arrives

_cache: OrderedDict = OrderedDict()
_outlines: OrderedDict = OrderedDict()


def wanted(media: str) -> bool:
    return media in MEDIA


def angles(d: float, travel: float) -> tuple:
    """(yaw, pitch) for a cart `d` shelf steps from the camera while the camera still has `travel` steps to go
    (sel - cam: + = moving right). The picked cart swings round to face you as the camera lands on it;
    the others turn a little towards the middle and lean with the motion."""
    near = min(abs(d), 1.0)
    yaw = -math.copysign(SIDE * near, d) if d else 0.0
    yaw -= max(-1.0, min(1.0, travel)) * LEAN * (1 - near)          # the picked one: swing in
    yaw -= max(-1.0, min(1.0, travel)) * LEAN * 0.45 * near         # the others: lean with the slide
    pitch = -abs(travel) * 6.0 * (1 - near)                          # tips towards you a little while it comes in
    return max(-35.0, min(35.0, yaw)), max(-20.0, min(20.0, pitch))


def _q(v: float) -> int:
    return int(round(v / STEP)) * STEP


def _outline(surf: pygame.Surface, key) -> list:
    pts = _outlines.get(key)
    if pts is None:
        w, h = surf.get_size()
        raw = pygame.mask.from_surface(surf, 127).outline(max(2, (w + h) // 60))
        pts = _outlines[key] = [(x - w / 2, y - h / 2) for x, y in raw]
        while len(_outlines) > 16:
            _outlines.popitem(last=False)
    return pts


def _edge_colour(surf: pygame.Surface) -> tuple:
    w, h = surf.get_size()
    c = surf.get_at((max(0, int(w * 0.035)), int(h * 0.6)))
    return c[0], c[1], c[2]


def turned(surf: pygame.Surface, key, media: str, yaw: float, pitch: float) -> pygame.Surface:
    """`surf` (the cart picture, facing you) turned by yaw / pitch, kept by (key, size, angles)."""
    qy, qp = _q(yaw), _q(pitch)
    if not qy and not qp:
        return surf
    W, H = surf.get_size()
    ck = (key, W, H, qy, qp)
    out = _cache.get(ck)
    if out is not None:
        _cache.move_to_end(ck)
        return out
    out = _turn(surf, (key, W, H), media, qy, qp)
    _cache[ck] = out
    while len(_cache) > LIMIT:
        _cache.popitem(last=False)
    return out


def _turn(surf, okey, media, yaw, pitch):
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
    base = _edge_colour(surf)
    pts = _outline(surf, okey)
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
    # the front: column strips, each scaled to its own perspective height
    strips = max(1, min(STRIPS, W // 3))
    edges = [round(W * i / strips) for i in range(strips + 1)]
    for i in range(strips):
        sx, ex = edges[i], edges[i + 1]
        if ex <= sx:
            continue
        xa, xb = sx - W / 2, ex - W / 2
        tl, bl, tr = proj(xa, -H / 2, 0), proj(xa, H / 2, 0), proj(xb, -H / 2, 0)
        lo, hi = min(tl[0], tr[0]), max(tl[0], tr[0])
        cw = max(1, int(math.ceil(hi)) - int(lo))
        ch = max(1, int(round(bl[1] - tl[1])))
        col = surf.subsurface((sx, 0, ex - sx, H))
        out.blit(pygame.transform.smoothscale(col, (cw, ch)) if cw > 1 else pygame.transform.scale(col, (cw, ch)),
                 (int(lo), int(round(tl[1]))))
    return out


def clear() -> None:
    _cache.clear()
    _outlines.clear()
