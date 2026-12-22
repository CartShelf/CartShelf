"""Discs in 3D (2026-12-21, release 0.9.17: every shape gets the GBA cart's 3D look). PS1 disc, CD (PC Engine CD,
Dreamcast, Sega CD, Saturn), DVD and GameCube discs (PC build).

A disc on the shelf rolls as it travels (shelf_fx, angle = distance / radius) and now also turns like the 3D carts
(tilt3d.angles: the picked one swings in and rests exactly face-on, the neighbours face the middle). On top of the
lit picture (tools/shellstudio/lit_disc.py) two things only a turning disc shows:

  rim     its edge (tilt3d.DISCS: the real thickness) as a thin silver band on the side away from you
  sheen   a silver light streak through the centre ("bow-tie", like light on a real disc's data side seen through
          the clear plastic) that sweeps round as the disc turns and grows with the angle; strongest on the rim and
          the clear hub, faint on the print. Nothing at rest face-on.

On the GPU (gpu_carts.GPU, the SP): the disc is a round mesh (rings x sectors, so perspective stays right at any
roll), the roll is just where its points go (no rotated pictures at all: the PS1 shelf's slowest part on the CPU),
the rim and the sheen are untextured triangles, the sheen added (SDL_BLENDMODE_ADD). Its picture is uploaded once
per game and size, as a cart's.
Without a GPU (PCs, other OSes): the rolled picture (shelf_fx.spun, as before) is narrowed by the turn, the rim is a
second ellipse behind it and the sheen a kept picture laid on with an add blend: a few blits.

A user's own disc scan / photo (art "whole photo") is drawn whole: its round part is found from its opaque box
(shelf_fx._visible) and only that turns; a picture that isn't round turns flat like a cart (no roll, no sheen).
"""
from __future__ import annotations

import ctypes
import math
from collections import OrderedDict

import pygame

from . import tilt3d

SECTORS = 40                 # round the disc (9 degrees each: the sheen's lobe still looks smooth)
RINGS = (0.0, 0.16, 0.34, 0.52, 0.70, 0.86, 1.0)   # radii of the mesh rings, as shares of the disc's radius
EDGE = 0.988                 # the drawn disc's outer edge, as a share of the picture's half width (art.DISC_EDGE 0.494)
RIM_RGB = (196, 199, 206)    # clear polycarbonate edge, lit like a cart's edge
SHEEN_MAX = 170              # brightest the sheen adds (0-255) at a full turn
ROUND = 0.08                 # a picture is "round" when its opaque box is this close to square


def wanted(media: str) -> bool:
    return media in tilt3d.DISCS


def sheen_amount(yaw: float, pitch: float) -> float:
    """0 face-on (the picked disc at rest), up to 1 at a 24-degree turn."""
    return min(1.0, math.hypot(yaw, pitch * 1.3) / 24.0)


def sheen_angle(yaw: float, pitch: float) -> float:
    """Where the streak points (radians, screen): it sweeps round as the disc turns."""
    return math.radians(52.0 + yaw * 3.2 - pitch * 2.0)


def _lobe(theta: float, axis: float) -> float:
    c = math.cos(theta - axis)
    return c ** 8                      # both ends of the streak (even power), ~25 degrees wide


def _weight(rf: float, ring) -> float:
    """How shiny the face is at rf (share of the radius): clear hub and silver rim shine, the print a little."""
    inner, outer = ring
    if rf >= outer:
        return 1.0
    if rf <= inner:
        return 0.7
    return 0.4


def _tint(rf: float):
    """A faint rainbow across the radius (light split by the data side's tracks): cool in, warm out."""
    return (0.86 + 0.14 * rf, 0.94, 1.0 - 0.12 * rf)


def geometry(ref: pygame.Surface, box: pygame.Rect | None):
    """(centre x, centre y, radius) of the round part of `ref`, in its pixels, or None when it isn't round."""
    W, H = ref.get_size()
    if box is None:
        if abs(W - H) > ROUND * max(W, H):
            return None
        return W / 2, H / 2, min(W, H) / 2
    if box.w < 8 or abs(box.w - box.h) > ROUND * max(box.w, box.h):
        return None
    return box.centerx, box.centery, max(box.w, box.h) / 2


# -- GPU ---------------------------------------------------------------------------------------------------------
#
# d2 (SP 6, 2026-12-21: d1's round mesh of 241 points + a 241-point sheen + 40 rim quads per disc cost 8 ms of draw a
# moving frame on the PS1 shelf, all of it Python packing points): the face is a small grid (CELLS x CELLS squares;
# one square when the disc only rolls: no perspective to keep right then), the roll just turns the grid's corners; the
# sheen is ONE textured square (a streak picture made once, added); the rim RIM_SECTORS quads, only while it turns.
# SET holds the knobs, changed live by the remote `disc` command for an A/B in one run (CARTSHELF_DISC_* at start).

import os as _os

SET = {
    "mode": _os.environ.get("CARTSHELF_DISC_MODE", "grid"),          # "grid" (d2) | "mesh" (d1's round mesh)
    "cells": int(_os.environ.get("CARTSHELF_DISC_CELLS", "3")),       # grid squares a side while turned (1 = one quad)
    "sectors": int(_os.environ.get("CARTSHELF_DISC_SECTORS", "40")),  # d1 mesh only
    "rim_sectors": int(_os.environ.get("CARTSHELF_DISC_RIM", "16")),  # 0 = no rim
    "sheen": _os.environ.get("CARTSHELF_DISC_SHEEN", "1") != "0",
    "gpu_far": _os.environ.get("CARTSHELF_DISC_FAR", "1") != "0",     # rolling discs away from the middle on the GPU too
}
STATS = {"jobs": 0, "ms": 0.0, "tex": 0, "verts": 0}

_INDEX: dict = {}
_UNIT: dict = {}
_SHEEN_PICS: dict = {}
_SET_DRAW_BLEND = []
_stable: dict = {}       # game key -> the picture its texture was made from (a moving shelf's stand-ins don't re-upload)


def stable_ref(key, surf: pygame.Surface, exact: pygame.Surface | None) -> pygame.Surface:
    """The picture to put on the GPU for a disc: the art cache's kept one (`exact`) when it has it, else the one
    already on the GPU for this game at that size, else this frame's (then kept). While the shelf moves the art cache
    hands out a fresh plain-resized stand-in every frame: uploaded each frame, that was a texture a frame per disc."""
    if exact is not None:
        _stable[key] = exact
        return exact
    old = _stable.get(key)
    if old is not None and old.get_size() == surf.get_size():
        return old
    _stable[key] = surf
    if len(_stable) > 64:
        _stable.pop(next(iter(_stable)))
    return surf


def _grid_index(n: int):
    """Triangles over an (n+1) x (n+1) grid of points, row by row."""
    got = _INDEX.get(("grid", n))
    if got is None:
        idx = []
        for r in range(n):
            for c in range(n):
                a = r * (n + 1) + c
                b = a + n + 1
                idx += [a, b, b + 1, a, b + 1, a + 1]
        got = _INDEX[("grid", n)] = (ctypes.c_int * len(idx))(*idx)
    return got


def _unit(n: int):
    """The grid's points from -1 to 1, made once per size: [(x, y)]."""
    got = _UNIT.get(n)
    if got is None:
        got = _UNIT[n] = [(-1 + 2 * c / n, -1 + 2 * r / n) for r in range(n + 1) for c in range(n + 1)]
    return got


def _circle(n: int):
    got = _UNIT.get(("circle", n))
    if got is None:
        got = _UNIT[("circle", n)] = [(math.cos(2 * math.pi * s / n), math.sin(2 * math.pi * s / n)) for s in range(n)]
    return got


def sheen_picture(ring, size: int = 128) -> pygame.Surface:
    """The streak along the x axis (both ends), ring-weighted and rainbow-tinted, black elsewhere (adds nothing):
    turned to sheen_angle on the GPU. Made once per ring."""
    got = _SHEEN_PICS.get((ring, size))
    if got is not None:
        return got
    big = size * 2
    s = pygame.Surface((big, big))
    s.fill((0, 0, 0))
    c = big / 2
    inner, outer, hole = ring
    for rf_i in range(32, 0, -1):
        rf = rf_i / 32
        if rf <= hole:
            break
        for sct in range(96):
            th0, th1 = 2 * math.pi * sct / 96, 2 * math.pi * (sct + 1) / 96
            v = SHEEN_MAX * _lobe((th0 + th1) / 2, 0.0) * _weight(rf, (inner, outer))
            if v < 2:
                continue
            t = _tint(rf)
            r = rf * c * EDGE
            pygame.draw.polygon(s, (int(v * t[0]), int(v * t[1]), int(v * t[2])),
                                [(c, c), (c + r * math.cos(th0), c + r * math.sin(th0)),
                                 (c + r * math.cos(th1), c + r * math.sin(th1))])
    pygame.draw.circle(s, (0, 0, 0), (c, c), hole * c * EDGE)
    got = pygame.transform.smoothscale(s, (size, size)).convert_alpha() if pygame.display.get_surface() else \
        pygame.transform.smoothscale(s, (size, size))
    _SHEEN_PICS[(ring, size)] = got
    return got


def _mesh_index(n_rings: int, sectors: int):
    """d1: triangle list over a centre point + `n_rings` rings of `sectors` points (vertex 0 = the centre)."""
    got = _INDEX.get((n_rings, sectors))
    if got is None:
        idx = []
        for s in range(sectors):
            idx += [0, 1 + s, 1 + (s + 1) % sectors]
        for r in range(n_rings - 1):
            a, b = 1 + r * sectors, 1 + (r + 1) * sectors
            for s in range(sectors):
                t = (s + 1) % sectors
                idx += [a + s, b + s, b + t, a + s, b + t, a + t]
        got = _INDEX[(n_rings, sectors)] = (ctypes.c_int * len(idx))(*idx)
    return got


def _draw_blend(gpu, mode: int) -> None:
    """SDL_SetRenderDrawBlendMode (untextured triangles use it); set up once on gpu_carts' SDL library."""
    if not _SET_DRAW_BLEND:
        fn = gpu.sdl.SDL_SetRenderDrawBlendMode
        fn.restype, fn.argtypes = ctypes.c_int, [ctypes.c_void_p, ctypes.c_int]
        _SET_DRAW_BLEND.append(fn)
    _SET_DRAW_BLEND[0](gpu.ren, mode)


class DiscJob:
    """One disc queued for the GPU frame (gpu_carts.GpuCarts.present calls it). `ring` None = not round (a photo of a
    case): only its picture, no rim and no shine."""
    __slots__ = ("key", "ref", "media", "x", "cy", "width", "yaw", "pitch", "roll", "dim", "alpha", "focal", "geo",
                 "ring", "decal")

    def __init__(self, key, ref, media, x, cy, width, yaw, pitch, roll, dim, alpha, focal, geo, ring, decal=None):
        self.key, self.ref, self.media, self.x, self.cy, self.width = key, ref, media, x, cy, width
        self.yaw, self.pitch, self.roll, self.dim, self.alpha, self.focal = yaw, pitch, roll, dim, alpha, focal
        self.geo, self.ring, self.decal = geo, ring, decal

    def __call__(self, gpu) -> None:
        import time
        t0 = time.perf_counter()
        up0 = gpu.stats["uploads"]
        try:
            if SET["mode"] == "mesh" and self.ring is not None:
                self._mesh(gpu)
            else:
                self._grid(gpu)
        finally:
            STATS["jobs"] += 1
            STATS["ms"] += (time.perf_counter() - t0) * 1000
            STATS["tex"] += gpu.stats["uploads"] - up0

    def _camera(self):
        W = self.ref.get_width()
        k = self.width / W
        a, b = math.radians(self.yaw), math.radians(self.pitch)
        ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
        f = self.focal * W
        x0, y0 = self.x, self.cy
        turned = bool(self.yaw or self.pitch)

        def proj(px, py, pz):                       # tilt3d's camera, centred on the picture's centre
            x1 = px * ca + pz * sa
            z1 = -px * sa + pz * ca
            s = f / (f + py * sb + z1 * cb) * k
            return x0 + x1 * s, y0 + (py * cb - z1 * sb) * s

        def flat(px, py, pz):                       # face-on: no perspective, just the size
            return x0 + px * k, y0 + py * k
        return (proj if turned else flat), k, sa, cb, sb, turned

    def _grid(self, gpu) -> None:
        from .gpu_carts import _VERTEX
        W, H = self.ref.get_size()
        proj, k, sa, cb, sb, turned = self._camera()
        gx, gy, rad = self.geo
        ox, oy = gx - W / 2, gy - H / 2
        ro = math.radians(self.roll)
        cr, sr = math.cos(ro), math.sin(ro)
        light = 1.0 - gpu.veil
        al = max(0, min(255, int(255 * self.alpha)))
        pack, vs = _VERTEX.pack_into, _VERTEX.size
        verts = 0

        # the rim, while it turns: RIM_SECTORS quads round the edge, those facing you
        rim_n = SET["rim_sectors"] if turned and self.ring is not None else 0
        if rim_n >= 3:
            T = tilt3d.DISCS.get(self.media, 0.012) * 2 * rad
            R = rad * EDGE
            dk = (0.6 if self.dim else 1.0) * light
            circ = _circle(rim_n)
            quads = []
            for s in range(rim_n):
                (c0, s0), (c1, s1) = circ[s], circ[(s + 1) % rim_n]
                nx, ny = (c0 + c1) / 2, (s0 + s1) / 2
                if -nx * sa * cb + ny * sb >= -0.02:
                    continue
                lit = (0.55 + 0.35 * max(-1.0, min(1.0, -nx * 0.55 - ny * 0.8))) * dk
                quads.append((ox + R * c0, oy + R * s0, ox + R * c1, oy + R * s1,
                              int(RIM_RGB[0] * lit), int(RIM_RGB[1] * lit), int(RIM_RGB[2] * lit)))
            if quads:
                buf = bytearray(vs * 4 * len(quads))
                o = 0
                for xa, ya, xb, yb, r_, g_, b_ in quads:
                    for p in (proj(xa, ya, 0.0), proj(xb, yb, 0.0), proj(xb, yb, T), proj(xa, ya, T)):
                        pack(buf, o, p[0], p[1], r_, g_, b_, al, 0.0, 0.0)
                        o += vs
                gpu._geometry(None, buf, 4 * len(quads), gpu._quad_index(len(quads)))
                verts += 4 * len(quads)

        # the face: a grid over the disc's square, its corners turned by the roll
        n = max(1, SET["cells"]) if turned else 1
        unit = _unit(n)
        m = int((150 if self.dim else 255) * light)
        mb = int((158 if self.dim else 255) * light)
        buf = bytearray(vs * len(unit))
        o = 0
        for ux, uy in unit:                      # cut at the picture's edge: the square round a photo that is a little wider than tall, or off centre, reaches past it
            px, py = max(-gx, min(W - gx, ux * rad)), max(-gy, min(H - gy, uy * rad))
            p = proj(ox + px * cr + py * sr, oy - px * sr + py * cr, 0.0)     # turned (pygame.transform.rotate's way)
            pack(buf, o, p[0], p[1], m, m, mb, al, (gx + px) / W, (gy + py) / H)
            o += vs
        gpu._geometry(gpu._texture(self.key, self.ref), buf, len(unit), _grid_index(n))
        verts += len(unit)

        # the sheen: one square with the streak picture, turned to where the light catches it, added
        amount = sheen_amount(self.yaw, self.pitch) * light * self.alpha * (0.6 if self.dim else 1.0)
        if SET["sheen"] and amount > 0.02 and self.ring is not None:
            ax = sheen_angle(self.yaw, self.pitch)
            ca_, sa_ = math.cos(ax), math.sin(ax)
            v = int(255 * min(1.0, amount))
            buf = bytearray(vs * len(unit))
            o = 0
            for ux, uy in unit:
                px, py = ux * rad, uy * rad
                p = proj(ox + px * ca_ - py * sa_, oy + px * sa_ + py * ca_, 0.0)
                pack(buf, o, p[0], p[1], v, v, v, 255, (ux + 1) / 2, (uy + 1) / 2)
                o += vs
            tex = gpu._texture(("sheen", self.ring), sheen_picture(self.ring))
            gpu.sdl.SDL_SetTextureBlendMode(tex, 2)                       # SDL_BLENDMODE_ADD
            gpu._geometry(tex, buf, len(unit), _grid_index(n))
            verts += len(unit)
        if self.decal is not None:
            verts += self._decal(gpu, proj, k, H)
        STATS["verts"] += verts

    def _decal(self, gpu, proj, k, H) -> int:
        """Favourite sticker / seal: on the face, not rolled (as a cart's); a small grid, one square when face-on."""
        from .gpu_carts import _VERTEX
        surf, margin = self.decal
        dw, dh = surf.get_size()
        dx0, dy0 = (-margin - self.width / 2) / k, (-margin - (H * k) / 2) / k
        sx, sy = dw / k, dh / k
        ml = int(255 * (1.0 - gpu.veil))
        al = max(0, min(255, int(255 * self.alpha)))
        pack, vs = _VERTEX.pack_into, _VERTEX.size
        n = max(1, min(2, SET["cells"])) if (self.yaw or self.pitch) else 1
        unit = _unit(n)
        buf = bytearray(vs * len(unit))
        o = 0
        for ux, uy in unit:
            u, v = (ux + 1) / 2, (uy + 1) / 2
            p = proj(dx0 + u * sx, dy0 + v * sy, 0.0)
            pack(buf, o, p[0], p[1], ml, ml, ml, al, u, v)
            o += vs
        gpu._geometry(gpu._decal_texture(surf), buf, len(unit), _grid_index(n))
        return len(unit)

    def _mesh(self, gpu) -> None:
        """d1's round mesh (kept for the remote A/B: `disc mode mesh`)."""
        from .gpu_carts import _VERTEX
        W, H = self.ref.get_size()
        proj, k, sa, cb, sb, turned = self._camera()
        gx, gy, rad = self.geo
        ox, oy = gx - W / 2, gy - H / 2
        ro = math.radians(self.roll)
        cr, sr = math.cos(ro), math.sin(ro)
        light = 1.0 - gpu.veil
        al = max(0, min(255, int(255 * self.alpha)))
        pack, vs = _VERTEX.pack_into, _VERTEX.size
        sectors = max(6, SET["sectors"])
        steps = _circle(sectors)
        T = tilt3d.DISCS.get(self.media, 0.012) * 2 * rad
        R = rad * EDGE
        quads = []
        dk = (0.6 if self.dim else 1.0) * light
        for s in range(sectors):
            (c0, s0), (c1, s1) = steps[s], steps[(s + 1) % sectors]
            nx, ny = (c0 + c1) / 2, (s0 + s1) / 2
            if -nx * sa * cb + ny * sb >= -0.02:
                continue
            lit = (0.55 + 0.35 * max(-1.0, min(1.0, -nx * 0.55 - ny * 0.8))) * dk
            col = tuple(int(c * lit) for c in RIM_RGB)
            pa, pb = (ox + R * c0, oy + R * s0), (ox + R * c1, oy + R * s1)
            quads.append((proj(pa[0], pa[1], 0.0), proj(pb[0], pb[1], 0.0), proj(pb[0], pb[1], T),
                          proj(pa[0], pa[1], T), col))
        if quads:
            buf = bytearray(vs * 4 * len(quads))
            o = 0
            for q in quads:
                for p in q[:4]:
                    pack(buf, o, p[0], p[1], *q[4], al, 0.0, 0.0)
                    o += vs
            gpu._geometry(None, buf, 4 * len(quads), gpu._quad_index(len(quads)))
        m = int((150 if self.dim else 255) * light)
        mb = int((158 if self.dim else 255) * light)
        n = 1 + (len(RINGS) - 1) * sectors
        pts = []
        buf = bytearray(vs * n)
        o = 0
        p = proj(ox, oy, 0.0)
        pack(buf, o, p[0], p[1], m, m, mb, al, gx / W, gy / H)
        o += vs
        pts.append((p[0], p[1], 0.0, 0.0))
        for rf in RINGS[1:]:
            r = rf * rad
            for cs, sn in steps:
                dx, dy = r * (cs * cr + sn * sr), r * (-cs * sr + sn * cr)
                p = proj(ox + dx, oy + dy, 0.0)
                pack(buf, o, p[0], p[1], m, m, mb, al, (gx + r * cs) / W, (gy + r * sn) / H)
                o += vs
                pts.append((p[0], p[1], rf, math.atan2(dy, dx)))
        gpu._geometry(gpu._texture(self.key, self.ref), buf, n, _mesh_index(len(RINGS) - 1, sectors))
        amount = sheen_amount(self.yaw, self.pitch) * light * self.alpha * (0.6 if self.dim else 1.0)
        if SET["sheen"] and amount > 0.02:
            axis = sheen_angle(self.yaw, self.pitch)
            buf = bytearray(vs * n)
            o = 0
            for px, py, rf, th in pts:
                v = SHEEN_MAX * amount * _lobe(th, axis) * _weight(rf, self.ring[:2]) if rf > self.ring[2] else 0.0
                t = _tint(rf)
                pack(buf, o, px, py, int(v * t[0]), int(v * t[1]), int(v * t[2]), 255, 0.0, 0.0)
                o += vs
            _draw_blend(gpu, 2)
            try:
                gpu._geometry(None, buf, n, _mesh_index(len(RINGS) - 1, sectors))
            finally:
                _draw_blend(gpu, 0)
        if self.decal is not None:
            self._decal(gpu, proj, k, H)


def _remote():
    """The remote `disc` command (cartshelf/remote_cmd.py's registry): status / knobs for an A/B in one SP run."""
    try:
        from .remote_cmd import command
    except Exception:          # (no remote commands in this build)
        return

    @command("disc", "3D discs on the GPU (gpu_discs.py): status | reset | mode grid|mesh | cells N | sectors N | "
                     "rim N (0 = off) | sheen on|off | far on|off")
    def _disc(app, args, reply):
        if args == ["reset"]:
            STATS.update(jobs=0, ms=0.0, tex=0, verts=0)
            return reply("ok disc counters zeroed")
        if len(args) == 2:
            name, val = args
            if name == "mode" and val in ("grid", "mesh"):
                SET["mode"] = val
            elif name in ("cells", "sectors", "rim") and val.isdigit():
                SET[{"rim": "rim_sectors"}.get(name, name)] = int(val)
            elif name in ("sheen", "far") and val in ("on", "off"):
                SET[{"far": "gpu_far"}.get(name, name)] = val == "on"
            else:
                return reply(f"error disc: bad {name} {val}")
            return reply(f"ok disc {name} {val}")
        if args not in ([], ["status"]):
            return reply("error disc takes status, reset, mode grid|mesh, cells N, sectors N, rim N, sheen on|off, "
                         "far on|off")
        n = STATS["jobs"] or 1
        reply(f"ok disc mode={SET['mode']} cells={SET['cells']} sectors={SET['sectors']} rim={SET['rim_sectors']} "
              f"sheen={'on' if SET['sheen'] else 'off'} far={'on' if SET['gpu_far'] else 'off'} jobs={STATS['jobs']} "
              f"job_avg_ms={STATS['ms'] / n:.3f} verts_avg={STATS['verts'] / n:.0f} texture_uploads={STATS['tex']}")


_remote()


# -- CPU (no GPU) ------------------------------------------------------------------------------------------------

_sheens: OrderedDict = OrderedDict()
_backs: OrderedDict = OrderedDict()


def _keep(cache, key, make, limit=48):
    got = cache.get(key)
    if got is None:
        got = cache[key] = make()
        while len(cache) > limit:
            cache.popitem(last=False)
    else:
        cache.move_to_end(key)
    return got


SHEEN_PX = 160               # the CPU's sheen pictures are made at this size once per angle step, then resized


def _sheen_picture(axis_step: int, ring, hole: float, level: int = 4) -> pygame.Surface:
    """The streak for a SHEEN_PX disc at level/4 strength, its axis in 6-degree steps; made once, kept."""
    d = SHEEN_PX
    k = level / 4

    def make():
        big = 2
        n = d * big
        s = pygame.Surface((n, n))
        s.fill((0, 0, 0))
        axis = math.radians(axis_step * 6)
        c = n / 2
        for rf_i in range(24, 0, -1):                       # outside in: rings of wedges, colours from the lobe
            rf = rf_i / 24
            if rf <= hole:
                break
            for sct in range(72):
                th0, th1 = 2 * math.pi * sct / 72, 2 * math.pi * (sct + 1) / 72
                v = SHEEN_MAX * k * _lobe((th0 + th1) / 2, axis) * _weight(rf, ring)
                if v < 2:
                    continue
                t = _tint(rf)
                r = rf * c * EDGE
                pygame.draw.polygon(s, (int(v * t[0]), int(v * t[1]), int(v * t[2])),
                                    [(c, c), (c + r * math.cos(th0), c + r * math.sin(th0)),
                                     (c + r * math.cos(th1), c + r * math.sin(th1))])
        pygame.draw.circle(s, (0, 0, 0), (c, c), hole * c * EDGE)
        s = pygame.transform.smoothscale(s, (n // 2, n // 2))
        return pygame.transform.smoothscale(s, (d, d))
    return _keep(_sheens, (axis_step, ring, round(hole, 3), level), make, 64)


def cpu_turned(surf: pygame.Surface, d: int, media: str, yaw: float, pitch: float, dim: bool, ring) -> pygame.Surface:
    """`surf` (the rolled disc picture, its disc `d` px wide, centred) turned by yaw / pitch on the CPU: narrowed by
    the turn, its rim showing behind, the sheen added. A new picture each frame (moving frames only), a few blits."""
    a, b = math.radians(yaw), math.radians(pitch)
    kx, ky = max(0.2, math.cos(a)), max(0.2, math.cos(b))
    w, h = surf.get_size()
    nw, nh = max(1, round(w * kx)), max(1, round(h * ky))
    face = pygame.transform.scale(surf, (nw, nh))
    T = tilt3d.DISCS.get(media, 0.012) * d
    sx, sy = T * math.sin(a), -T * math.cos(a) * math.sin(b)
    pad = int(abs(sx) + abs(sy)) + 2
    out = pygame.Surface((nw + 2 * pad, nh + 2 * pad), pygame.SRCALPHA)        # (new surfaces start clear)
    ew, eh = max(1, round(d * EDGE * kx)), max(1, round(d * EDGE * ky))
    lit = 0.6 if dim else 0.9
    col = tuple(int(c * lit) for c in RIM_RGB)
    back = pygame.Rect(0, 0, ew, eh)
    back.center = (out.get_width() / 2 + sx, out.get_height() / 2 + sy)
    pygame.draw.ellipse(out, (*col, 255), back)
    if ring[2]:                                     # the hole goes through: no rim inside it
        hole = pygame.Rect(0, 0, max(1, round(d * ring[2] * kx)), max(1, round(d * ring[2] * ky)))
        hole.center = (out.get_width() / 2, out.get_height() / 2)
        pygame.draw.ellipse(out, (0, 0, 0, 0), hole)
    out.blit(face, (pad, pad))
    amount = sheen_amount(yaw, pitch) * (0.6 if dim else 1.0)
    if amount > 0.02:
        axis = sheen_angle(yaw, pitch)
        level = max(1, min(4, round(amount * 4)))
        sh = _sheen_picture(int(round(math.degrees(axis) / 6)) % 60, ring[:2], ring[2], level)
        sh = pygame.transform.scale(sh, (max(1, round(d * kx)), max(1, round(d * ky))))
        out.blit(sh, ((out.get_width() - sh.get_width()) / 2, (out.get_height() - sh.get_height()) / 2),
                 special_flags=pygame.BLEND_RGB_ADD)
    return out


def ring_of(media: str):
    """(print inner, print outer, hole) as shares of the disc's radius, for the sheen's weights."""
    from . import art
    inner, outer = art.RINGS.get(media, art.RINGS["disc"])
    hole = art.HOLES.get(media) or 0.0
    return inner * 2, outer * 2, hole * 2


def clear() -> None:
    _sheens.clear()
    _backs.clear()
    _stable.clear()
