"""Lit, 3D-looking discs and the PSP UMD (2026-12-21, release 0.9.17: every shape gets the 3D look the GBA cart got
in 0.9.16). The disc shapes' counterpart of lit.py (which builds carts from a front recess and a sticker; a disc
has neither), made the same way: a grey height map lit by comparing it with itself shifted towards the light,
so every rounded edge and raised ring catches light from the top left. Nothing copied from anyone.

  disc / dvd / gcdisc   Shell Studio specs (assets/shells/<media>.json, the owner's real-disc look, 2026-12-19)
  cd                    tools/draw_cd.py's silver CD (no spec)
  umd                   tools/draw_umd.py's smoky UMD shell (no spec): rounded shell, grip grooves, the disc
                        window sunk in behind clear plastic

Each gives <media>.png (the lit shell; the print is laid on by art.render_from_template as before) and
<media>.over.png (what the light does to the print: a soft gloss and the shade at its edges, laid over every
label by art._over, as for GBA). The disc shapes' real look while they move (thin rim, moving silver sheen,
rolling) is drawn at run time: cartshelf/gpu_discs.py.

    python -m tools.shellstudio.lit_disc [disc|cd|dvd|gcdisc|umd ...] [--dest DIR]
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

ROOT = Path(__file__).resolve().parents[2]
SS = 2                  # the height map and light are worked out at twice the size, then smoothed down
LIGHT = (-0.55, -0.8)   # where the light sits (screen direction), as lit.py
OVER_STRENGTH = 0.55    # as lit.py: how much of the light lies over a label
SPEC_DISCS = ("disc", "dvd", "gcdisc")
MEDIA = SPEC_DISCS + ("cd", "umd")


def _grey(v):
    v = max(0, min(255, int(v)))
    return (v, v, v, 255)


def _blur(surf, k):
    w, h = surf.get_size()
    small = pygame.transform.smoothscale(surf, (max(1, w // k), max(1, h // k)))
    return pygame.transform.smoothscale(small, (w, h))


def _alpha_only(surf):
    """White with `surf`'s alpha: blitted with BLEND_RGBA_MIN it cuts a picture to that shape, colours untouched."""
    a = surf.copy()
    a.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
    return a


def _shifted(surf, dx, dy):
    out = pygame.Surface(surf.get_size())
    out.fill((0, 0, 0))
    out.blit(surf, (dx, dy))
    return out


def _light(albedo, height, gloss=None, slope=4, strength=(2, 2)):
    """albedo (SRCALPHA) lit by `height` (grey, same size): climbs towards the light brighten, falls darken, a soft
    ambient gradient, then `gloss` (SRCALPHA, laid on last). Same steps as lit.Cart3D.face."""
    lx, ly = LIGHT
    n = math.hypot(lx, ly)
    ox, oy = round(-lx / n * slope), round(-ly / n * slope)
    sh = _shifted(height, ox, oy)
    up = height.copy()
    up.blit(sh, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    down = sh.copy()
    down.blit(height, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    out = albedo.copy()
    w, h = out.get_size()
    grad = pygame.Surface((2, 2))
    for gx in (0, 1):
        for gy in (0, 1):
            grad.set_at((gx, gy), _grey(240 + 24 * ((gx - 0.5) * lx + (gy - 0.5) * ly)))
    out.blit(pygame.transform.smoothscale(grad, (w, h)), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    for _ in range(strength[0]):
        out.blit(up, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    for _ in range(strength[1]):
        out.blit(down, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    if gloss is not None:
        out.blit(gloss, (0, 0))
    out.blit(_alpha_only(albedo), (0, 0), special_flags=pygame.BLEND_RGBA_MIN)   # the albedo's own alpha (shape, hole)
    return out


def _gloss_band(size, centre, radius, alpha, inner=0.0):
    """A soft diagonal light band (top left to bottom right of the light) inside a circle: the laminate's gloss."""
    w, h = size
    g = pygame.Surface(size, pygame.SRCALPHA)
    strip = pygame.Surface((64, 1), pygame.SRCALPHA)
    for i in range(64):
        t = (i - 32) / 32
        strip.set_at((i, 0), (255, 255, 252, int(alpha * max(0.0, 1 - t * t) ** 2)))
    strip = pygame.transform.smoothscale(strip, (max(2, int(radius * 0.7)), int(radius * 3)))
    strip = pygame.transform.rotate(strip, 38)
    g.blit(strip, (centre[0] - radius * 0.42 - strip.get_width() / 2, centre[1] - radius * 0.35 - strip.get_height() / 2))
    m = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.circle(m, (255, 255, 255, 255), centre, radius)
    if inner:
        pygame.draw.circle(m, (0, 0, 0, 0), centre, inner)
    g.blit(m, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return g


# -- the round discs ------------------------------------------------------------------------------------------

def _disc_geometry(media):
    """(albedo at SS, {radii as fractions of the width}) for a disc shape."""
    if media in SPEC_DISCS:
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        from shellstudio import render
        spec = render.load(ROOT / "assets" / "shells" / f"{media}.json")
        flat = render.render(spec)
        width_mm = spec["size_mm"][0]
        rings = [mk["r"] / width_mm for mk in spec["marks"] if mk.get("type") == "ring"]
        hole = next(mk["r"] for mk in spec["marks"] if mk.get("type") == "hole") / width_mm
        geo = {"edge": 0.5, "hole": hole, "stack": sorted(r for r in rings if 0.08 < r < 0.11),
               "ring": tuple(spec.get("ring") or (0.1375, 0.486)), "mm": width_mm}
    else:                                                            # cd: tools/draw_cd.py
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import draw_cd
        flat = draw_cd.draw()
        geo = {"edge": 0.5, "hole": draw_cd.HOLE / draw_cd.D, "stack": [(draw_cd.HOLE + 14) / draw_cd.D],
               "ring": (draw_cd.HUB / draw_cd.D, 248 / draw_cd.D), "mm": 120}
    w, h = flat.get_size()
    return pygame.transform.smoothscale(flat, (w * SS, h * SS)), geo


def _disc_height(size, geo):
    """The disc's height map: a flat plate with a rounded outer edge, a softened hole edge and the raised
    stacking ring(s) near the hub."""
    w, h = size
    c = (w / 2, h / 2)
    px_mm = w / geo["mm"]
    hm = pygame.Surface(size)
    hm.fill((0, 0, 0))
    R = geo["edge"] * w
    bevel = 0.9 * px_mm                         # the edge rounds over about 0.9 mm
    steps = max(4, int(bevel))
    for i in range(steps + 1):                  # outside in: a quarter circle up to the plate's height
        t = i / steps
        pygame.draw.circle(hm, _grey(80 + 70 * math.sqrt(max(0.0, 1 - (1 - t) ** 2))), c, R - bevel * t)
    for r in geo["stack"]:                      # the stacking ring: a low bead
        pygame.draw.circle(hm, _grey(176), c, r * w, max(2, int(0.55 * px_mm)))
    hole = geo["hole"] * w
    pygame.draw.circle(hm, _grey(118), c, hole + 0.5 * px_mm)        # the hole's edge rounds down
    pygame.draw.circle(hm, _grey(0), c, hole)
    return _blur(hm, 2)


def disc_face(media, label=None):
    """The lit disc at its asset size; `label` (a colour) fills the print ring (black / white for the over layer)."""
    alb, geo = _disc_geometry(media)
    size = alb.get_size()
    w = size[0]
    if label is not None:
        ring = pygame.Surface(size, pygame.SRCALPHA)
        inner, outer = geo["ring"]
        pygame.draw.circle(ring, (*label, 255), (w / 2, w / 2), outer * w)
        pygame.draw.circle(ring, (0, 0, 0, 0), (w / 2, w / 2), inner * w)
        alb = alb.copy()
        keep = _alpha_only(alb)                         # the disc's own alpha stays (hole, round edge)
        alb.blit(ring, (0, 0))
        alb.blit(keep, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    gloss = _gloss_band(size, (w / 2, w / 2), geo["edge"] * w, 34, inner=geo["ring"][0] * w)
    out = _light(alb, _disc_height(size, geo), gloss)
    return pygame.transform.smoothscale(out, (w // SS, size[1] // SS)), geo


# -- the UMD ----------------------------------------------------------------------------------------------------

def _umd_parts():
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import draw_umd as U
    return U


def _umd_height(size, U):
    w, h = size
    k = w / U.W                                                   # draw_umd px -> SS px
    px_mm = U.W / 65.0 * k                                        # a UMD is 65 mm wide
    hm = pygame.Surface(size)
    hm.fill((0, 0, 0))
    body = pygame.Rect(0, 0, w, h)
    steps = max(4, int(1.4 * px_mm))
    for i in range(steps + 1):                                    # the shell's rounded edge (~1.4 mm)
        t = i / steps
        inset = int(1.4 * px_mm * t)
        r_top, r_bot = max(2, int(21 * k) - inset), max(2, int(146 * k) - inset)
        pygame.draw.rect(hm, _grey(70 + 80 * math.sqrt(max(0.0, 1 - (1 - t) ** 2))), body.inflate(-2 * inset, -2 * inset),
                         border_top_left_radius=r_top, border_top_right_radius=r_top,
                         border_bottom_left_radius=r_bot, border_bottom_right_radius=r_bot)
    cut = pygame.Surface(size)
    cut.fill((0, 0, 0))
    for i in range(4):                                            # grip grooves
        y = (24 + i * 9) * k
        pygame.draw.line(cut, _grey(46), ((U.CX - 60) * k, y), ((U.CX + 60) * k, y), max(2, int(3 * k)))
    c = (U.CX * k, U.CY * k)
    pygame.draw.circle(cut, _grey(60), c, U.R * k)                # the window: the disc sits back behind it
    cut = _blur(cut, 3)
    hm.blit(cut, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    lip = pygame.Surface(size)
    lip.fill((0, 0, 0))
    pygame.draw.circle(lip, _grey(26), c, U.R * k + 2 * k, max(2, int(4 * k)))   # the window's raised frame
    hm.blit(_blur(lip, 2), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return hm


def _umd_window_gloss(size, U):
    """Clear plastic over the window: a curved highlight top left and a faint diagonal band (strong gloss: it is
    the one glossy part of a smoky matte shell)."""
    w, h = size
    k = w / U.W
    c, R = (U.CX * k, U.CY * k), U.R * k
    g = _gloss_band(size, c, R, 46)
    arc = pygame.Surface(size, pygame.SRCALPHA)
    rect = pygame.Rect(0, 0, 2 * R * 0.86, 2 * R * 0.86)
    rect.center = c
    pygame.draw.arc(arc, (255, 255, 255, 120), rect, math.radians(105), math.radians(165), max(2, int(5 * k)))
    g.blit(_blur(arc, 2), (0, 0))
    return g


def umd_face(label=None):
    U = _umd_parts()
    flat = U.draw()
    w, h = flat.get_size()
    size = (w * SS, h * SS)
    alb = pygame.transform.smoothscale(flat, size)
    if label is not None:                                         # the window's round print (art.WINDOWS["umd"])
        k = SS
        pygame.draw.circle(alb, (*label, 255), (U.CX * k, U.CY * k), U.R * k * 2 * 0.485)
    out = _light(alb, _umd_height(size, U), _umd_window_gloss(size, U), strength=(2, 2))
    return pygame.transform.smoothscale(out, (w, h))


# -- export ------------------------------------------------------------------------------------------------------

def face(media, label=None):
    if media == "umd":
        return umd_face(label)
    return disc_face(media, label)[0]


def over_layer(media):
    """What the light does to the print, as lit._over works it out: the face with a black print and with a white
    one; inside the print only (outside it the lit shell itself shows)."""
    fb, fw = face(media, (0, 0, 0)), face(media, (255, 255, 255))
    w, h = fb.get_size()
    over = pygame.Surface((w, h), pygame.SRCALPHA)
    over.fill((0, 0, 0, 0))
    raw = getattr(pygame.image, "tobytes", None) or pygame.image.tostring
    bb, ww = raw(fb, "RGBA"), raw(fw, "RGBA")
    for y in range(h):
        row = y * w * 4
        for x in range(w):
            i = row + x * 4
            if bb[i + 3] < 8:
                continue
            sb, sw = bb[i] + bb[i + 1] + bb[i + 2], ww[i] + ww[i + 1] + ww[i + 2]
            if sb == sw:                                          # not the print: the shell shows as it is
                continue
            a = max(0.0, min(1.0, 1 - (sw - sb) / (3 * 255.0)))
            if a < 0.004:
                continue
            col = tuple(max(0, min(255, int(round(bb[i + j] / a)))) for j in range(3))
            a *= OVER_STRENGTH * bb[i + 3] / 255
            if a >= 0.004:
                over.set_at((x, y), (*col, int(round(a * 255))))
    return over


def export(media, dest=None):
    dest = Path(dest or ROOT / "assets" / "carts")
    shell, over = face(media), over_layer(media)
    pygame.image.save(shell, str(dest / f"{media}.png"))
    pygame.image.save(over, str(dest / f"{media}.over.png"))
    return dest / f"{media}.png", dest / f"{media}.over.png"


if __name__ == "__main__":
    import sys
    pygame.init()
    pygame.display.set_mode((1, 1))
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dest = sys.argv[sys.argv.index("--dest") + 1] if "--dest" in sys.argv else None
    if dest in args:
        args.remove(dest)
    for m in args or MEDIA:
        print(*export(m, dest))
