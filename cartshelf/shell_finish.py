"""Cart finishes beyond the plain tint (owner's #28, 2026-11-23): Glossy, Clear with a board inside, and the parts of a cart that aren't shell.
shells.tint calls these; "solid" is called Matte in the menus and looks as it always did. All but Clear are opaque.

The board is our own, made up (chips, tracks, gold contacts), not a copy of any real one. Discs, floppies and the Deck shells have no board: there
Clear stays see-through plastic.
"""
from __future__ import annotations

import random
from collections import OrderedDict

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale

NO_BOARD = ("cd", "disc", "dvd", "gcdisc", "floppy", "port", "stream")
# parts that aren't shell, as fractions of the blank cart (x, y, w, h, corner radius as a part of the width): they keep the picture's own pixels
KEEP_PARTS = {"md": ((.1150, .004, .0950, .922, 0),),              # Genesis: the red side strip with the word
              "sms": ((.0220, .010, .9600, .213, 0),),             # Master System / Game Gear cart: the red grid with the word
              "switchcard": ((.0660, .0440, .8690, .2010, .02),),  # Switch: the red top with the word
              "hucard": ((.0540, .6660, .8900, .2940, .033),)}     # HuCard: the dark panel with the contacts
EDGE_ALPHA = 175                        # Clear: how opaque the plastic is where no board lies under it
MULT, RGBA_MULT = pygame.BLEND_RGB_MULT, pygame.BLEND_RGBA_MULT

_boards: OrderedDict = OrderedDict()
_plain: dict = {}                       # (media, size) -> the blank cart with its kept parts painted over, and those parts


def shape_of(img: pygame.Surface) -> pygame.Surface:
    """White, with the picture's alpha."""
    m = img.copy()
    m.fill((255, 255, 255), special_flags=pygame.BLEND_RGB_MAX)
    return m


def _clip(layer: pygame.Surface, shape: pygame.Surface) -> pygame.Surface:
    layer.blit(shape, (0, 0), special_flags=RGBA_MULT)
    return layer


def _fade(w: int, h: int, top, bottom) -> pygame.Surface:
    h = max(1, h)
    s = pygame.Surface((1, h), pygame.SRCALPHA)
    for y in range(h):
        t = y / max(1, h - 1)
        s.set_at((0, y), tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(4)))
    return pygame.transform.scale(s, (max(1, w), h))


# -- glossy ------------------------------------------------------------------------------------------------------------------

def shine(w: int, h: int, shape: pygame.Surface, top: float = .46, cut=(-.3, .30, 1.6, .8), strength: int = 120) -> pygame.Surface:
    """The curved reflection over the upper part, its edge smooth."""
    k = 2
    part = int(h * top)
    hi = pygame.Surface((w * k, part * k), pygame.SRCALPHA)
    hi.blit(_fade(w * k, part * k, (255, 255, 255, strength), (255, 255, 255, 34)), (0, 0))
    hole = pygame.Surface(hi.get_size(), pygame.SRCALPHA)
    hole.fill((255, 255, 255, 255))
    x, y, cw, ch = cut
    pygame.draw.ellipse(hole, (255, 255, 255, 0), (x * w * k, y * h * k, cw * w * k, ch * h * k))
    _clip(hi, hole)
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(pygame.transform.smoothscale(hi, (w, max(1, part))), (0, 0))
    return _clip(out, shape)


def glossy(solid: pygame.Surface, img: pygame.Surface) -> pygame.Surface:
    """The tinted cart `solid`, polished: a little deeper, a curved reflection, a soft light along the bottom, a bright rim."""
    w, h = img.get_size()
    shape = shape_of(img)
    out = solid.copy()
    out.fill((225, 225, 225), special_flags=MULT)
    out.blit(shine(w, h, shape), (0, 0))
    low = int(h * .2)
    glow = pygame.Surface((w, h), pygame.SRCALPHA)
    glow.blit(_fade(w, low, (255, 255, 255, 0), (255, 255, 255, 46)), (0, h - low))
    out.blit(_clip(glow, shape), (0, 0))
    edge = pygame.mask.from_surface(img, 120).outline()
    if len(edge) > 2:
        rim = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.lines(rim, (255, 255, 255, 120), True, edge, max(1, round(h / 130)))
        out.blit(_clip(rim, shape), (0, 0))
    return out


def metal(solid: pygame.Surface, img: pygame.Surface, colour) -> pygame.Surface:
    """Metallic plastic (a gold or silver cart): the shading pushed apart (dark folds, bright faces), a tinted
    mirror-like reflection band across the upper part and bright rims. The moving highlight while a cart turns
    is tilt3d's (glint). Matte and other finishes keep their soft sheen; only this one is shiny (owner, 2026-12-19)."""
    w, h = img.get_size()
    shape = shape_of(img)
    out = solid.copy()
    # metal: the colour squared (per channel) deepens it towards amber / steel and pushes shadows down,
    # then a brighter copy of the lit faces comes back: dark folds, bright faces
    sq = solid.copy()
    sq.blit(solid, (0, 0), special_flags=MULT)                         # colour^2: shadows and folds fall away
    out = solid.copy()
    out.fill((150, 150, 150), special_flags=MULT)                      # a deeper base (real gold carts read amber)
    sq.fill((110, 110, 110), special_flags=MULT)
    out.blit(sq, (0, 0), special_flags=pygame.BLEND_RGB_ADD)          # the lit faces come back brighter
    tint_hi = tuple(min(255, int(c * 0.35 + 255 * 0.65)) for c in colour[:3])
    band = shine(w, h, shape, top=.5, cut=(-.25, .34, 1.5, .8), strength=150)
    band.fill((*tint_hi, 255), special_flags=RGBA_MULT)
    out.blit(band, (0, 0))
    low = int(h * .25)
    glow = pygame.Surface((w, h), pygame.SRCALPHA)
    glow.blit(_fade(w, low, (*tint_hi, 0), (*tint_hi, 70)), (0, h - low))
    out.blit(_clip(glow, shape), (0, 0))
    edge = pygame.mask.from_surface(img, 120).outline()
    if len(edge) > 2:
        rim = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.lines(rim, (*tint_hi, 150), True, edge, max(1, round(h / 130)))
        out.blit(_clip(rim, shape), (0, 0))
    return out


# -- clear -------------------------------------------------------------------------------------------------------------------

CHIPS = ((.04, .08, .2, .16), (.78, .1, .18, .2), (.06, .68, .26, .15), (.62, .66, .3, .18), (.4, .02, .2, .1))
DOTS = ((.3, .2), (.7, .4), (.48, .9), (.02, .5), (.97, .5))
BOARD_H = 208                           # the board of a 260 px cart (clear(): 0.80 of it), as the owner saw it


def _tall_board(w: int, h: int) -> pygame.Surface:
    """cart_board's drawing in the 208 px board's pixels, each one h / 208 wide."""
    k = h / BOARD_H
    w0, h0 = max(1, round(w / k)), BOARD_H
    rg = random.Random(8)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((44, 80, 62))

    def box(colour, x, y, bw, bh):
        x0, y0 = round(x * k), round(y * k)
        s.fill(colour, (x0, y0, max(1, round((x + bw) * k) - x0), max(1, round((y + bh) * k) - y0)))

    def line(p, q):
        pygame.draw.line(s, (96, 132, 100), (round(p[0] * k), round(p[1] * k)), (round(q[0] * k), round(q[1] * k)), max(1, round(k)))
    for _ in range(26):
        x, y, n = rg.randrange(0, w0), rg.randrange(2, h0), rg.randrange(w0 // 8, max(w0 // 8 + 1, w0 // 3))
        line((x, y), (x + n, y))
        line((x + n, y), (x + n + 5, y + 5))
    for fx, fy, fw, fh in CHIPS:
        x, y, cw, ch = int(fx * w0), int(fy * h0), int(fw * w0), int(fh * h0)
        for i in range(x, x + cw, 4):
            box((200, 200, 204), i, y - 2, 2, ch + 4)
        box((22, 22, 26), x, y, cw, ch)
    for fx, fy in DOTS:
        pygame.draw.circle(s, (164, 164, 170), (round(int(fx * w0) * k), round(int(fy * h0) * k)), round(3 * k))
    for i in range(int(w0 * .08), int(w0 * .92), 6):
        box((206, 172, 74), i, h0 - 9, 3, 9)
    return s


def cart_board(w: int, h: int) -> pygame.Surface:
    """A small board: tracks, a few chips, gold contacts along the bottom edge. Made once a size."""
    s = _boards.get((w, h))
    if s is not None:
        return s
    from . import scale
    if scale.finer(h, BOARD_H) > 1:          # a taller cart (scale.ART): the same board as on the handheld's, the same tracks, drawn finer
        return _keep_board(w, h, _tall_board(w, h))
    rg, u = random.Random(8), max(1, round(h / 170))
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((44, 80, 62))
    for _ in range(26):
        x, y, n = rg.randrange(0, max(1, w)), rg.randrange(min(2 * u, max(0, h - 1)), max(2 * u + 1, h)), rg.randrange(w // 8, max(w // 8 + 1, w // 3))
        pygame.draw.line(s, (96, 132, 100), (x, y), (x + n, y), u)
        pygame.draw.line(s, (96, 132, 100), (x + n, y), (x + n + 5 * u, y + 5 * u), u)
    for fx, fy, fw, fh in CHIPS:
        x, y, cw, ch = int(fx * w), int(fy * h), int(fw * w), int(fh * h)
        for k in range(x, x + cw, 4 * u):
            s.fill((200, 200, 204), (k, y - 2 * u, 2 * u, ch + 4 * u))
        s.fill((22, 22, 26), (x, y, cw, ch))
    for fx, fy in DOTS:
        pygame.draw.circle(s, (164, 164, 170), (int(fx * w), int(fy * h)), 3 * u)
    for k in range(int(w * .08), int(w * .92), 6 * u):
        s.fill((206, 172, 74), (k, h - 9 * u, 3 * u, 9 * u))
    return _keep_board(w, h, s)


def _keep_board(w: int, h: int, s: pygame.Surface) -> pygame.Surface:
    _boards[(w, h)] = s
    while len(_boards) > 6:
        _boards.popitem(last=False)
    return s


def _seen_through(colour, under: pygame.Surface, k: float = .5) -> pygame.Surface:
    out = under.copy()
    tint = pygame.Surface(under.get_size(), pygame.SRCALPHA)
    tint.fill((*colour, int(255 * k)))
    out.blit(tint, (0, 0))
    deep = under.copy()
    deep.fill(colour, special_flags=MULT)
    deep.set_alpha(120)
    out.blit(deep, (0, 0))
    return out


def clear(solid: pygame.Surface, img: pygame.Surface, colour, shade: pygame.Surface) -> pygame.Surface:
    """See-through plastic over a board. `solid` = the tinted cart, `shade` = its own shading in grey."""
    w, h = img.get_size()
    colour = tuple(colour[:3])
    shape = shape_of(img)
    out = solid.copy()
    out.fill((255, 255, 255, EDGE_ALPHA), special_flags=RGBA_MULT)       # the wall shows through a little at the edge
    r = pygame.Rect(int(w * .09), int(h * .12), max(1, int(w * .82)), max(1, int(h * .80)))
    lay = pygame.Surface((w, h), pygame.SRCALPHA)
    lay.blit(_seen_through(colour, cart_board(r.w, r.h)), r)
    _clip(lay, shape)
    lines = shade.copy()
    lines.fill((45, 45, 45), special_flags=pygame.BLEND_RGB_ADD)
    lay.blit(lines, (0, 0), special_flags=MULT)
    out.blit(lay, (0, 0))
    again = solid.copy()                                                  # the moulding's edges, faint
    again.fill((255, 255, 255, 70), special_flags=RGBA_MULT)
    out.blit(again, (0, 0))
    gloss = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.polygon(gloss, (255, 255, 255, 30), [(0, 0), (w * .5, 0), (w * .18, h), (0, h)])
    out.blit(_clip(gloss, shape), (0, 0))
    return out


# -- only the shell ----------------------------------------------------------------------------------------------------------

def shell_only(media: str, img: pygame.Surface, label_rect=None):
    """(the blank cart with its kept parts painted in the shell's mean colour, those parts as drawn), or (img, None)."""
    parts = KEEP_PARTS.get(media)
    if not parts:
        return img, None
    w, h = img.get_size()
    got = _plain.get((media, w, h))
    if got is not None:
        return got[0].copy(), got[1]             # (the label threads tint too: no picture is worked on by two of them)
    m = pygame.Surface((w, h), pygame.SRCALPHA)
    for x, y, pw, ph, rad in parts:
        pygame.draw.rect(m, (255, 255, 255, 255), (round(x * w), round(y * h), round(pw * w), round(ph * h)), border_radius=round(rad * w))
    keep = _clip(img.copy(), m)
    body = pygame.mask.from_surface(img, 200)
    body.erase(pygame.mask.from_surface(m, 120), (0, 0))
    if label_rect:
        body.erase(pygame.mask.Mask(label_rect.size, fill=True), label_rect.topleft)
    total, n = [0, 0, 0], 0
    for y in range(0, h, 4):
        for x in range(0, w, 4):
            if body.get_at((x, y)):
                c = img.get_at((x, y))
                n += 1
                for k in range(3):
                    total[k] += c[k]
    mean = tuple(v // max(1, n) for v in total)
    over = m.copy()
    over.fill((*mean, 255), special_flags=RGBA_MULT)
    shell = img.copy()
    shell.blit(_clip(over, shape_of(img)), (0, 0))
    if len(_plain) > 8:
        _plain.clear()
    _plain[(media, w, h)] = (shell, keep)
    return shell.copy(), keep
