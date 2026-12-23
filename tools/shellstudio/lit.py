"""Realistic, 3D-looking carts drawn in code (prototype, 2026-12-19; GBA first).

Nothing here is copied from anyone: the shape comes from our own Shell Studio spec (measured from the
owner's own cart), the look from how moulded plastic and a paper sticker catch light.

Pure pygame (classic 2.x and pygame-ce), no numpy: every step is a blit, a blend or a scale, so the C
code does the pixel work and Python only loops over columns / layers.

  build(spec, label)        -> Cart3D: the flat pieces made once per game (height map, colour, label)
  Cart3D.face(light)        -> the front, lit from `light` (x, y: where the light sits, -1..1)
  Cart3D.view(yaw, pitch)   -> the cart turned in 3D (perspective + visible edge thickness)

How the lighting works (a "normal map" done with blends): a grey height map of the front (plastic body
with soft rounded edges, the recessed label well, the sticker a hair above the well floor, embossed
wording and arrow) is compared with itself shifted towards the light. Where the surface climbs towards
the light it brightens, where it falls away it darkens. Moving the light moves every highlight, which is
what makes a still picture read as a solid object.
"""
from __future__ import annotations

import math
import random

import pygame

SS = 2                     # supersample for the height map; the face is made at SS x, then smoothed down
EDGE_MM = 1.2              # how wide the front's rounded edge is (the GBA's)
THICK_MM = 7.6             # a GBA cart's thickness (front to back)
# Real thicknesses (mm, front to back) from consolemods.org "Dimensions for Game Cartridges" (2026-12-19);
# a spec's own "thick_mm" wins. Shared by every system's 3D cart (export + tilt3d.MEDIA).
THICK = {"gba": 7.6, "gb": 7.8, "gbc": 9.0, "snes": 19.7, "sfc": 20.0, "n64": 18.5, "nes": 17.0, "md": 17.0,
         "sms": 16.0, "s32x": 16.0, "nds": 3.8, "vb": 6.6, "lynx": 2.4, "atari": 20.0, "neogeo": 31.75}


def logo_wording(spec):
    """The words the real shape has on its plastic (assets/shells/<media>.logo.json), in our own type, or None:
    a shape whose plastic is blank has no such file (owner, 2026-12-22). One file per shape, so a name can be
    pulled at once: delete it and re-export, and the plastic is blank."""
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "assets" / "shells" / (spec.get("media", "") + ".logo.json")
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("wording") or None
    except (OSError, ValueError):
        return None


def shape_hook(media):
    """tools/shellstudio/shapes/<media>.py, or None: one shape's extra relief / colour / light, for what a spec's
    fields can't say (a circuit board's chips, a floppy's hub). Optional functions, each called with the Cart3D:
    height(cart, h, mm, rect) adds to / takes from the grey height map (before the sticker),
    albedo(cart, alb, mm, rect) paints colour (after the label), face(cart, out, lx, ly) adds light."""
    import importlib
    try:
        return importlib.import_module(f"{__package__ or 'shellstudio'}.shapes.{media}") if media.isidentifier() else None
    except ImportError:
        return None


def _solid_alpha(surf, lo=245):
    """Nearly opaque edge pixels (smoothscale leaves 250-254) made fully opaque, so tinting treats them as
    plastic whatever pygame does to alpha (shells.OPAQUE)."""
    w, h = surf.get_size()
    for y in range(h):
        for x in range(w):
            c = surf.get_at((x, y))
            if lo <= c.a < 255:
                surf.set_at((x, y), (c.r, c.g, c.b, 255))


def _grey(v):
    return (v, v, v, 255)


def _shiftm(mask, dx, dy):
    out = pygame.mask.Mask(mask.get_size())
    out.draw(mask, (dx, dy))
    return out


def _blur(surf, k):
    """A cheap soft blur that works on classic pygame too: shrink, then smooth back up."""
    w, h = surf.get_size()
    small = pygame.transform.smoothscale(surf, (max(1, w // k), max(1, h // k)))
    return pygame.transform.smoothscale(small, (w, h))


class Cart3D:
    def __init__(self, spec, label: pygame.Surface | None, label_mode: str = "fill"):
        from . import render as R  # the spec helpers
        self.R = R
        spec = R.normalise(spec)
        self.spec = spec
        pen = R._Pen(spec)
        old = R.SS
        R.SS = SS
        try:
            pen = R._Pen(spec)
            fw, fh = R.size_px(spec)
            size = (fw * SS, fh * SS)
            self.size = (fw, fh)
            mask_surf = R._body_mask(spec, pen, size)
        finally:
            R.SS = old
        self.k = spec["px_per_mm"] * SS
        mm = lambda v: round(v * self.k)
        rect = lambda r, g=0.0: pygame.Rect(mm(r[0] - g), mm(r[1] - g), mm(r[2] + 2 * g), mm(r[3] + 2 * g))

        # -- height map (grey, 0 = air) ------------------------------------------------------------
        # rounded edges: rings eroded in from the outline, raised along a quarter circle EDGE_MM wide, or the spec's own
        # "edge_mm" (owner 2026-12-22: every bigger cart as round as the GBA looks). Label wells close to the outline keep EDGE_MM,
        # or the curve would run on under the label.
        mask = pygame.mask.from_surface(mask_surf, 127)
        edge = float(spec.get("edge_mm") or EDGE_MM)
        h = self._rounded(mask, size, max(2, mm(edge)))
        if edge > EDGE_MM:
            h = _blur(h, 3)                      # a wide curve would show the outline's pixel steps as streaks (the N64's top)
            near = rect(spec["recess"]["rect"])
            h.blit(self._rounded(mask, size, max(2, mm(EDGE_MM))), near, near)
        # plastic grain: fine random bumps (real GBA shells are matte, lightly textured)
        rnd = random.Random(7)
        grain = pygame.Surface(size)
        grain.fill((0, 0, 0))
        for _ in range(size[0] * size[1] // 9):
            grain.set_at((rnd.randrange(size[0]), rnd.randrange(size[1])), _grey(rnd.randrange(3, 7)))
        grain = _blur(grain, 2)
        rc = spec["recess"]
        self.well = rect(rc["rect"])
        well_r = mm(rc.get("r", 1))
        # the label well: pushed in by its depth, with a slanted wall (blurred step)
        well = pygame.Surface(size)
        well.fill((0, 0, 0))
        pygame.draw.rect(well, _grey(60), self.well, border_radius=well_r)
        well = _blur(well, 3)
        h.blit(well, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
        # embossed wording and arrow on the plastic (raised, same colour as the shell)
        relief = pygame.Surface(size, pygame.SRCALPHA)
        logo = logo_wording(spec)
        words = logo or R.wording_lines(spec)
        printed = [wd for wd in words if wd.get("print")]     # ink (a logo file's, or a spec line's own "print")
        for wd in [wd for wd in words if not wd.get("print")]:
            R._wording(relief, pen, dict(wd, colour="#ffffff"))
        for mk in spec["marks"]:
            if mk.get("type") == "arrow":
                R._arrow(relief, pen, mk, (255, 255, 255), None)
        rel = pygame.Surface(size)
        rel.fill((0, 0, 0))
        relief.fill((40, 40, 40, 255), special_flags=pygame.BLEND_RGBA_MIN)
        rel.blit(relief, (0, 0))
        rel = _blur(rel, 2)
        h.blit(rel, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        cuts = self._features(spec, pen, size, mm, rect)
        h.blit(cuts, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
        self.hook = shape_hook(spec.get("media", ""))
        if hasattr(self.hook, "height"):            # a shape's own relief (chips, hub ring...): shapes/<media>.py
            self.hook.height(self, h, mm, rect)
        h.blit(grain, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        # the sticker: a flat sheet just above the well floor, sharp paper edge
        lab = spec["label"]["rect"]
        self.sticker = rect(lab)
        self.sticker_r = mm(0.8)
        st = pygame.Surface(size)
        st.fill((0, 0, 0))
        pygame.draw.rect(st, _grey(8), self.sticker, border_radius=self.sticker_r)
        h.blit(st, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        self.height = h
        self.alpha = mask_surf

        # -- colour (albedo) -------------------------------------------------------------------------
        colour = R.hex_rgb(spec["colour"])
        alb = pygame.Surface(size, pygame.SRCALPHA)
        alb.fill((*colour, 255))
        # the well floor is a touch darker (it is in shadow and less worn)
        pygame.draw.rect(alb, (*[max(0, c - 8) for c in colour], 255), self.well, border_radius=well_r)
        self._paint_marks(alb, spec, pen, rect, mm)   # under the sticker (the NES's dark label well is a window mark)
        if label is not None:
            alb.blit(self._fit_label(label, label_mode), self.sticker)
        else:
            pygame.draw.rect(alb, (200, 200, 196, 255), self.sticker, border_radius=self.sticker_r)
        for wd in printed:                          # printed (ink) logos, e.g. the Genesis stripe wording
            R._wording(alb, pen, wd)
        if hasattr(self.hook, "albedo"):            # a shape's own colours (board, chips, pins...)
            self.hook.albedo(self, alb, mm, rect)
        alb.blit(mask_surf, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        self.albedo = alb
        self.colour = colour
        self.thick_mm = spec.get("thick_mm") or THICK.get(spec.get("media"), THICK_MM)
        self._faces = {}
        self._views = {}

    @staticmethod
    def _rounded(mask, size, n):
        """The body as a height map (0 = air, 150 = the flat front) whose edge rises along a quarter circle `n` px wide."""
        h = pygame.Surface(size)
        h.fill((0, 0, 0))
        prev = 0
        cur = mask
        for i in range(n + 1):
            lvl = int(150 * math.sqrt(max(0.0, 1 - (1 - i / n) ** 2)))
            if i:
                er = cur.copy()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    er = er.overlap_mask(_shiftm(cur, dx, dy), (0, 0))
                cur = er
            if lvl > prev and cur.count():
                h.blit(cur.to_surface(setcolor=_grey(lvl - prev), unsetcolor=(0, 0, 0, 255)), (0, 0),
                       special_flags=pygame.BLEND_RGB_ADD)
                prev = lvl
        return h

    def _features(self, spec, pen, size, mm, rect):
        """Everything moulded INTO the front, as a grey 'how deep' map (subtracted from the height): grip
        grooves, seam lines, recessed panels and windows, screw holes. Softened so the walls slope."""
        cut = pygame.Surface(size)
        cut.fill((0, 0, 0))
        sharp = pygame.Surface(size)
        sharp.fill((0, 0, 0))
        for g in spec["grips"]:
            gw = max(2, mm(g.get("width", 0.375)))
            ys = g.get("ys") or [g["y"] + i * g.get("spacing", 2) for i in range(int(g.get("count", 1)))]
            for gy in ys:
                pygame.draw.line(sharp, _grey(46), (mm(g["x0"]), mm(gy)), (mm(g["x1"]), mm(gy)), gw)
        for pnl in spec["panels"]:
            d = pnl.get("depth", 0.375)
            pygame.draw.rect(cut, _grey(int(min(70, 110 * d))), rect(pnl["rect"]), border_radius=mm(pnl.get("r", 0)))
        for mk in spec["marks"]:
            t = mk.get("type")
            if t == "line":
                w = max(2, mm(mk.get("width", 0.5)))
                pygame.draw.line(sharp, _grey(40), (mm(mk["x0"]), mm(mk["y0"])), (mm(mk["x1"]), mm(mk["y1"])), w)
            elif t == "window" and mk.get("depth", 0.25):
                d = mk.get("depth", 0.25)
                pygame.draw.rect(cut, _grey(int(min(70, 110 * d))), rect(mk["rect"]), border_radius=mm(mk.get("r", 0)))
            elif t == "hole" and not mk.get("through"):
                pygame.draw.circle(sharp, _grey(70), (mm(mk["x"]), mm(mk["y"])), mm(mk["r"]))
            elif t == "slot":                      # a long rounded finger slot with ribs inside (Super Famicom)
                r = rect(mk["rect"])
                pygame.draw.rect(cut, _grey(int(110 * mk.get("depth", 0.6))), r, border_radius=r.h // 2)
                for i in range(1, int(mk.get("ribs", 0)) + 1):
                    y = r.y + r.h * i // (int(mk["ribs"]) + 1)
                    pygame.draw.line(sharp, _grey(18), (r.x + r.h // 2, y), (r.right - r.h // 2, y), max(1, mm(0.25)))
        cut = _blur(cut, 3)
        cut.blit(_blur(sharp, 2), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        return cut

    def _paint_marks(self, alb, spec, pen, rect, mm):
        """Colour on the front that is not the shell colour: coloured windows / stripes, metal screws."""
        for mk in spec["marks"]:
            t = mk.get("type")
            if t == "window" and mk.get("colour"):
                pygame.draw.rect(alb, (*self.R.hex_rgb(mk["colour"]), 255), rect(mk["rect"]),
                                 border_radius=mm(mk.get("r", 0)))
            elif t == "hole" and mk.get("screw"):
                c = (mm(mk["x"]), mm(mk["y"]))
                pygame.draw.circle(alb, (150, 140, 112, 255), c, mm(mk["r"]))
                pygame.draw.circle(alb, (196, 186, 150, 255), c, mm(mk["r"] * 0.62))
                k = mm(mk["r"] * 0.45)
                for a in (0, 60, 120):
                    dx, dy = k * math.cos(math.radians(a)), k * math.sin(math.radians(a))
                    pygame.draw.line(alb, (90, 82, 64, 255), (c[0] - dx, c[1] - dy), (c[0] + dx, c[1] + dy),
                                     max(1, mm(0.25)))

    def _fit_label(self, art, mode):
        """Label art cropped to fill the sticker (centre-ish, top-biased) with rounded paper corners."""
        tw, th = self.sticker.size
        aw, ah = art.get_size()
        s = max(tw / aw, th / ah)
        img = pygame.transform.smoothscale(art, (max(tw, round(aw * s)), max(th, round(ah * s))))
        x = (img.get_width() - tw) // 2
        y = int((img.get_height() - th) * 0.08)
        out = pygame.Surface((tw, th), pygame.SRCALPHA)
        out.blit(img, (-x, -y))
        rm = pygame.Surface((tw, th), pygame.SRCALPHA)
        pygame.draw.rect(rm, (255, 255, 255, 255), rm.get_rect(), border_radius=self.sticker_r)
        out.blit(rm, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        # printed paper is never pure black / white, and slightly warm
        out.fill((246, 243, 236, 255), special_flags=pygame.BLEND_RGBA_MULT)
        out.fill((10, 9, 8, 0), special_flags=pygame.BLEND_RGB_ADD)
        return out

    # -- lighting ------------------------------------------------------------------------------------
    def face(self, light=(-0.55, -0.8), size=None):
        """The front face lit by a light at `light` (screen direction, x right, y down)."""
        key = (round(light[0], 2), round(light[1], 2), size)
        f = self._faces.get(key)
        if f is not None:
            return f
        lx, ly = light
        n = math.hypot(lx, ly) or 1
        d = 4                                       # how far (px at SS) the slope is measured
        ox, oy = round(-lx / n * d), round(-ly / n * d)
        H = self.height
        sh = pygame.Surface(H.get_size())
        sh.fill((0, 0, 0))
        sh.blit(H, (ox, oy))
        lit = H.copy()
        lit.blit(sh, (0, 0), special_flags=pygame.BLEND_RGB_SUB)      # climbs towards the light
        dark = sh.copy()
        dark.blit(H, (0, 0), special_flags=pygame.BLEND_RGB_SUB)      # falls away from it
        out = self.albedo.copy()
        # ambient: a soft gradient across the face, brighter towards the light (big soft source)
        w, h = out.get_size()
        grad = pygame.Surface((2, 2))
        g = lambda gx, gy: _grey(int(max(0, min(255, 238 + 26 * ((gx - 0.5) * lx + (gy - 0.5) * ly)))))
        for gx in (0, 1):
            for gy in (0, 1):
                grad.set_at((gx, gy), g(gx, gy))
        grad = pygame.transform.smoothscale(grad, (w, h))
        out.blit(grad, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        # directional shading: lit slopes add, falling slopes subtract (x4 / x3 for strength)
        lit2 = lit.copy()
        lit2.blit(lit, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        dk = dark.copy()
        dk.blit(dark, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        out.blit(lit2, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        out.blit(dk, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
        # ambient occlusion: the well's inside edge and the sticker border sit in a little shadow
        ao = pygame.Surface((w, h))
        ao.fill((0, 0, 0))
        pygame.draw.rect(ao, _grey(40), self.well, border_radius=12)
        pygame.draw.rect(ao, _grey(0), self.well.inflate(-10, -10), border_radius=10)
        ao = _blur(ao, 4)
        out.blit(ao, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
        # gloss: the sticker's laminate catches a soft sheen band that moves with the light
        self._sheen(out, lx, ly)
        if hasattr(self.hook, "face"):              # a shape's own light (metal glints...)
            self.hook.face(self, out, lx, ly)
        # plastic specular: a faint broad highlight on the shell itself
        out.blit(self.alpha, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        fw, fh = size or self.size
        f = pygame.transform.smoothscale(out, (fw, fh))
        _solid_alpha(f)
        self._faces[key] = f
        return f

    def _sheen(self, out, lx, ly):
        r = self.sticker
        band = pygame.Surface(r.size, pygame.SRCALPHA)
        bw, bh = r.size
        # a diagonal soft stripe; its position follows the light
        pos = 0.5 - 0.55 * lx                          # light on the left -> sheen towards the left
        cx = pos * bw
        strip = pygame.Surface((64, 1), pygame.SRCALPHA)
        for i in range(64):
            t = (i - 32) / 32
            a = max(0.0, 1 - t * t) ** 2
            strip.set_at((i, 0), (255, 255, 250, int(30 * a)))
        strip = pygame.transform.smoothscale(strip, (int(bw * 0.55), bh * 2))
        strip = pygame.transform.rotate(strip, 24)
        band.blit(strip, (cx - strip.get_width() / 2, -strip.get_height() / 4))
        # a faint overall gloss, brighter at the top edge (laminate)
        top = pygame.Surface((1, 2), pygame.SRCALPHA)
        top.set_at((0, 0), (255, 255, 255, 26))
        top.set_at((0, 1), (255, 255, 255, 0))
        band.blit(pygame.transform.smoothscale(top, (bw, bh)), (0, 0))
        rm = pygame.Surface(r.size, pygame.SRCALPHA)
        pygame.draw.rect(rm, (255, 255, 255, 255), rm.get_rect(), border_radius=self.sticker_r)
        band.blit(rm, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        out.blit(band, r)

    # -- 3D view -------------------------------------------------------------------------------------
    def outline(self, W, H):
        """The silhouette's outline as points, centred, for a W x H face (made once per size)."""
        key = ("ol", W, H)
        pts = self._views.get(key)
        if pts is None:
            m = pygame.mask.from_surface(pygame.transform.smoothscale(self.alpha, (W, H)), 127)
            raw = m.outline(2)
            pts = [(x - W / 2, y - H / 2) for x, y in raw]
            self._views[key] = pts
        return pts

    def view(self, yaw=0.0, pitch=0.0, width=None, glint=None, focal=3.2):
        """The cart turned by yaw (degrees; + = the right edge comes towards you) and pitch (+ = the top goes
        back), in perspective, with its 7.6 mm edge showing. `glint` (-1..1) puts the moving light sweep on the
        sticker. Cost: one lit face per size (cached), then ~W/2 column blits + one polygon per outline step."""
        fw, fh = self.size
        width = int(width or fw)
        s = width / fw
        W, H = width, round(fh * s)
        face = self.face(size=(W, H))
        if glint is not None:
            face = face.copy()
            self._glint(face, glint, s * self.size[0] / (self.size[0] * SS))
        a, b = math.radians(yaw), math.radians(pitch)
        ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
        f = focal * W
        T = self.thick_mm * self.spec["px_per_mm"] * s
        pad = int(T + W * 0.12)
        out = pygame.Surface((W + 2 * pad, H + 2 * pad), pygame.SRCALPHA)
        cx, cy = out.get_width() / 2, out.get_height() / 2

        def proj(x, y, z):
            x1 = x * ca + z * sa
            z1 = -x * sa + z * ca
            y2 = y * cb - z1 * sb
            z2 = y * sb + z1 * cb
            k = f / (f + z2)
            return (cx + x1 * k, cy + y2 * k)

        # the edge: each outline step joined front to back as a quad, shaded by which way it faces
        pts = self.outline(W, H)
        n = len(pts)
        base = self.colour
        quads = []
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            nx, ny = (y1 - y0), -(x1 - x0)            # outward normal (outline runs clockwise on screen)
            ln = math.hypot(nx, ny) or 1
            nx, ny = nx / ln, ny / ln
            # facing the camera? the side's normal turned by yaw/pitch must point towards -z
            vz = -nx * sa + 0 * ca                    # z of (nx, 0, 0) after yaw
            vz = vz * cb + ny * sb                    # plus the pitch part of (0, ny, 0)
            if vz >= -0.02:
                continue
            lit = 0.55 + 0.35 * max(-1.0, min(1.0, (-nx * 0.55 - ny * 0.8)))
            col = (int(base[0] * lit), int(base[1] * lit), int(base[2] * lit))
            q = [proj(x0, y0, 0), proj(x1, y1, 0), proj(x1, y1, T), proj(x0, y0, T)]
            quads.append((q, col))
        for q, col in quads:
            pygame.draw.polygon(out, col, q)
        # the front face, column by column (each column keeps its own perspective height)
        step = 2 if W > 160 else 1
        for sx in range(0, W, step):
            xa = sx - W / 2
            t0 = proj(xa, -H / 2, 0)
            b0 = proj(xa, H / 2, 0)
            t1 = proj(xa + step, -H / 2, 0)
            lo, hi = min(t0[0], t1[0]), max(t0[0], t1[0])
            cw = max(1, int(math.ceil(hi)) - int(lo))
            ch = max(1, int(round(b0[1] - t0[1])))
            col = face.subsurface((sx, 0, min(step, W - sx), H))
            out.blit(pygame.transform.scale(col, (cw, ch)), (int(lo), int(round(t0[1]))))
        return out

    def _glint(self, face, pos, k):
        """A soft diagonal light band across the sticker at pos (-1 = left edge, 1 = right edge)."""
        W, H = face.get_size()
        r = self.sticker
        sx = W / self.alpha.get_width()
        rect = pygame.Rect(round(r.x * sx), round(r.y * sx), round(r.w * sx), round(r.h * sx))
        band = pygame.Surface(rect.size, pygame.SRCALPHA)
        band.fill((0, 0, 0, 255))
        strip = self._views.get(("glint", rect.size))
        if strip is None:
            g = pygame.Surface((32, 1), pygame.SRCALPHA)
            for i in range(32):
                t = (i - 16) / 16
                v = int(115 * max(0.0, 1 - t * t) ** 2)
                g.set_at((i, 0), (v, v, v, 255))
            strip = pygame.transform.rotate(pygame.transform.smoothscale(g, (max(2, rect.w // 3), rect.h * 2)), 22)
            strip.set_colorkey(None)
            self._views[("glint", rect.size)] = strip
        band.blit(strip, (rect.w * (0.5 + 0.6 * pos) - strip.get_width() / 2, -strip.get_height() / 4))
        rm = self._views.get(("rm", rect.size))
        if rm is None:
            rm = pygame.Surface(rect.size, pygame.SRCALPHA)
            pygame.draw.rect(rm, (255, 255, 255, 255), rm.get_rect(), border_radius=max(1, round(self.sticker_r * sx)))
            self._views[("rm", rect.size)] = rm
        band.blit(rm, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        face.blit(band, rect, special_flags=pygame.BLEND_RGB_ADD)


# -- export: the lit shell + the sticker's light layer, for the shelf's template path ---------------------

OVER_STRENGTH = 0.55     # how much of the sticker's light (shade, gloss) lies over the label


def over_layer(spec):
    """The sticker light layer alone (see export_lit), in memory."""
    return _over(spec)[0]


def _over(spec):
    blackl = pygame.Surface((64, 32))
    blackl.fill((0, 0, 0))
    whitel = pygame.Surface((64, 32))
    whitel.fill((255, 255, 255))
    cb, cw = Cart3D(spec, blackl), Cart3D(spec, whitel)
    fb, fw_ = cb.face(), cw.face()
    w, h = fb.get_size()
    k = w / cb.alpha.get_width()
    r = cb.sticker
    rect = pygame.Rect(round(r.x * k), round(r.y * k), round(r.w * k), round(r.h * k))
    over = pygame.Surface((w, h), pygame.SRCALPHA)
    over.fill((0, 0, 0, 0))
    for y in range(rect.top, rect.bottom):
        for x in range(rect.left, rect.right):
            b, wt = fb.get_at((x, y)), fw_.get_at((x, y))
            a = 1 - (sum(wt[:3]) - sum(b[:3])) / (3 * 255.0)
            a = max(0.0, min(1.0, a))
            corner = sum(b[:3]) == sum(wt[:3])          # the paper's rounded corners: plastic, kept whole
            if not corner:
                col = tuple(max(0, min(255, int(round(b[i] / a)))) if a > 0.004 else 0 for i in range(3))
                a *= OVER_STRENGTH                       # SP 6: the lit label read darker than its flat neighbours
                if a < 0.004:
                    continue
                over.set_at((x, y), (*col, int(round(a * 255))))
                continue
            if a < 0.004:
                continue
            col = tuple(max(0, min(255, int(round(b[i] / a)))) for i in range(3))
            over.set_at((x, y), (*col, int(round(a * 255))))
    return over, rect


def export_lit(spec, dest_dir):
    """Writes <media>.png (the lit shell; its label area is drawn over by each game's label) and
    <media>.over.png (what the light does to the sticker: gloss, edge shade, paper tone, rounded
    corners), at the spec's size. art.render_from_template lays the .over.png over every label."""
    from pathlib import Path
    media = spec["media"]
    over, rect = _over(spec)
    shell = Cart3D(spec, None).face()
    dest = Path(dest_dir)
    pygame.image.save(shell, str(dest / f"{media}.png"))
    pygame.image.save(over, str(dest / f"{media}.over.png"))
    return dest / f"{media}.png", dest / f"{media}.over.png", rect


if __name__ == "__main__":       # python -m tools.shellstudio.lit gba [DEST]
    import json
    import os
    import sys
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((1, 1))
    name = sys.argv[1] if len(sys.argv) > 1 else "gba"
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(os.path.dirname(here))
    spec = json.load(open(os.path.join(root, "assets", "shells", name + ".json"), encoding="utf-8"))
    out = export_lit(spec, sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, "assets", "carts"))
    print(out[0], out[1], "sticker", tuple(out[2]))
