"""The console wakes up (owner's #12, 2026-11-23; every build, lighter on the SP): A on the Systems page. A console with a screen glows cream
with "CartShelf" on it, a power light lights up, one with neither (and own photos, folders, All Games ...) brightens a little. 160 ms,
then the shelf with its falling carts. PC / phone: screens also dive in (110-320 ms) and fade into the shelf (240-340 ms); a device whose
first zoomed frame takes over 25 ms gets the shelf at once. Any press or click: the shelf, at once. Calm: the glow alone. Off: as before.
Which builds have it: motion.MOVES, "wake".

The glow is one picture per console and size: the screen's own outline (the same colour round its middle, in CartShelf's drawn console) with
a soft edge, and a light round it that is gone before the shell's rim.
"""
from __future__ import annotations

import time
from .record import record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import motion, pointer
from .anim import clamp, ease_in_out, ease_out_cubic, span
from .scale import px as P, pxf

ON, GLOW = 0.09, 0.16                  # lit by; the shelf (no dive)
DIVE, MERGE, SECONDS = (0.11, 0.32), (0.24, 0.34), 0.34
SLOW = 0.025
CREAM, WORD = (236, 240, 216), (106, 95, 174)
BRIGHT = 44
GREEN, RED, BLUE = (80, 255, 120), (255, 84, 72), (120, 190, 255)
# CartShelf's drawn consoles (assets/console_shells): screens (x, y, width, height), lights (x, y of the middle, width), in parts of the picture
SCREENS = {
    "gb": ((0.2331, 0.1209, 0.5027, 0.2960),), "gbc": ((0.2179, 0.0827, 0.5641, 0.3008),), "gba": ((0.2907, 0.1940, 0.4274, 0.5063),),
    "gamegear": ((0.3333, 0.1947, 0.3333, 0.4690),), "psp": ((0.2235, 0.1216, 0.5529, 0.7432),),
    "nds": ((0.2669, 0.0933, 0.4662, 0.3067), (0.2669, 0.5867, 0.4662, 0.3067)),
    "n3ds": ((0.2090, 0.0933, 0.5821, 0.3067), (0.2649, 0.5867, 0.4627, 0.3067)),
    "switch": ((0.2092, 0.1078, 0.5816, 0.7843),), "wiiu": ((0.1961, 0.1654, 0.6078, 0.6767),),
    "ports": ((0.2483, 0.1026, 0.5034, 0.7949),), "pico8": ((0.2167, 0.1148, 0.5667, 0.3770),)}
LIGHTS = {
    "c64": ((0.9159, 0.1204, 0.0149, RED),), "gamegear": ((0.1333, 0.2389, 0.0190, RED),), "gb": ((0.1296, 0.2508, 0.0200, RED),),
    "gba": ((0.8213, 0.1775, 0.0125, GREEN),), "gbc": ((0.1411, 0.2255, 0.0205, RED),), "megadrive": ((0.2500, 0.8491, 0.0214, RED),),
    "n3ds": ((0.9254, 0.9400, 0.0149, BLUE),), "nds": ((0.1504, 0.9000, 0.0150, GREEN),), "nes": ((0.3906, 0.9163, 0.0172, RED),),
    "ps2": ((0.8272, 0.2436, 0.0093, BLUE), (0.9203, 0.2436, 0.0093, BLUE)), "ps3": ((0.9600, 0.4184, 0.0098, GREEN),),
    "segacd": ((0.0877, 0.9057, 0.0351, RED), (0.1491, 0.9057, 0.0351, GREEN)), "mastersystem": ((0.8219, 0.3530, 0.0164, RED),),
    "snes": ((0.7843, 0.0947, 0.0157, RED),), "wii": ((0.5000, 0.0637, 0.0545, BLUE),)}
DRAWN_ON = ("pico8",)                  # its screen has a drawing on it: not found by its colour
COVERS = ("menu", "entry", "wizard", "page", "studio", "search", "scanning", "switcher", "desk_editor", "pending", "resume_prompt", "loading")
_glows: dict = {}


@record
class Waking(motion.Timed):
    sid: str = ""                      # the shelf
    look: str = ""                     # the drawn console's id, "" = just brighter
    dive: bool = False
    shelf: object = None
    home: object = None                # the Systems page
    lit: object = None                 # ... with the glow fully on
    glow: object = None                # over the console
    at: tuple = ()                     # its place (top left)
    screen: tuple = ()                 # the screen's rectangle on the page
    hits: tuple = ()                   # what can be clicked on the shelf (a click while the console glows is the shelf's)


def drawn_look(app, sid: str) -> str:
    c = app.renderer.consoles
    c.aspect(sid)                      # makes its picture
    return c.look.get(sid, "")


def opening(app, sid: str):
    """A on the console `sid`, before its shelf opens."""
    app.waking = None
    level = motion.on(app.cfg, "wake")
    if not level or app.mode != "home":
        return None
    look = drawn_look(app, sid)
    dive = level == "full" and motion.build(app.cfg) != "lite" and look in SCREENS
    return Waking(SECONDS if dive else GLOW, motion.now(), sid=sid, look=look, dive=dive)


def opened(app, m) -> None:
    """Its shelf is open: the carts fall once the glow is over."""
    if m is None or app.mode != "shelf" or app.shelf is None or app.shelf.id != m.sid:
        return
    app.waking = m
    for f in app.fx.items:
        if f.kind == "enter":
            f.start += MERGE[0] if m.dive else GLOW


def drop(app) -> None:
    m, app.waking = app.waking, None
    if m is not None:
        for f in app.fx.items:
            if f.kind == "enter" and f.start > app.t:
                f.start = app.t


def now(app):
    m = app.waking
    if m is None:
        return None
    if app.mode != "shelf" or app.shelf is None or app.shelf.id != m.sid or any(getattr(app, k, None) for k in COVERS) \
            or not m.running(motion.now()):
        drop(app)
        return None
    return m


def running(app) -> bool:
    return now(app) is not None


# -- the glow ------------------------------------------------------------------------------------------------------------------

def _outline(base, rect, look: str) -> pygame.mask.Mask:
    """The screen on the console's full picture: the same colour round its middle, the words on it included."""
    w, h = base.get_size()
    box = pygame.Rect(round(rect[0] * w), round(rect[1] * h), round(rect[2] * w), round(rect[3] * h))
    plain = pygame.mask.Mask((w, h))
    plain.draw(pygame.mask.Mask(box.size, fill=True), box.topleft)
    if look in DRAWN_ON:
        return plain
    at = (box.x + box.w // 2, box.y + box.h // 5)                 # above the words some have in the middle
    got = pygame.mask.from_threshold(base, base.get_at(at)[:3], (9, 9, 9, 255)).connected_component(at)
    rest = got.copy()
    rest.invert()
    outside = rest.connected_component((0, 0))
    outside.invert()                                              # its holes filled
    n, room = outside.count(), box.w * box.h
    r = outside.get_bounding_rects()[0] if n else box
    if n > 0.985 * r.w * r.h:                                     # square corners: a straight edge, whatever the picture's edge pixels
        outside.draw(pygame.mask.Mask(r.size, fill=True), r.topleft)
    return outside if 0.8 * room < n < 1.15 * room and outside.overlap_area(plain, (0, 0)) > 0.8 * room else plain


def _soft(s, radius: float):
    w, h = s.get_size()
    k = max(1.0, radius)
    small = pygame.transform.smoothscale(s, (max(2, round(w / k)), max(2, round(h / k))))
    return pygame.transform.smoothscale(small, (w, h))


def _spread(shape, radius: float, colour, strength: float):
    """`shape` (white with its alpha), blurred, in `colour`."""
    s = _soft(_soft(shape, radius), radius * 0.6)
    s.fill((*colour, round(255 * strength)), special_flags=pygame.BLEND_RGBA_MULT)
    return s


def picture(base, console, look: str) -> tuple:
    """(the glow over the console's picture `console`, the first screen's rectangle on it or None)."""
    w, h = console.get_size()
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    shapes, rects = [], []
    for rect in SCREENS.get(look, ()):
        m = _outline(base, rect, look)
        shape = m.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(255, 255, 255, 0))
        big = pygame.Surface(shape.get_size(), pygame.SRCALPHA)
        big.blit(shape, (0, 0))
        r = m.get_bounding_rects()[0]
        k = w / big.get_width()
        shapes.append(pygame.transform.smoothscale(big, (w, h)))
        rects.append(pygame.Rect(round(r.x * k), round(r.y * k), round(r.w * k), round(r.h * k)))
    for shape in shapes:
        out.blit(_spread(shape, pxf(13), CREAM, 0.55), (0, 0))
        out.blit(_spread(shape, pxf(5), CREAM, 0.60), (0, 0))
    for fx, fy, size, colour in LIGHTS.get(look, ()):
        x, y, r = fx * w, fy * h, max(1.5, size * w * 0.6)
        n = 4 * round(pxf(15)) + 2
        spot = pygame.Surface((n, n), pygame.SRCALPHA)
        for q in range(n // 2, 0, -1):
            pygame.draw.circle(spot, (*colour, round(150 * (1 - q / (n / 2)) ** 2.2)), (n // 2, n // 2), q)
        pygame.draw.circle(spot, (*colour, 255), (n // 2, n // 2), round(r * 2))
        spot = pygame.transform.smoothscale(spot, (n // 2, n // 2))
        out.blit(spot, (round(x - n / 4), round(y - n / 4)))
    solid = pygame.Surface((w, h), pygame.SRCALPHA)               # nothing of it beside the console
    solid.fill((255, 255, 255, 0))
    solid.blit(console, (0, 0))
    solid.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
    out.blit(solid, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    for shape in shapes:
        lit = shape.copy()
        lit.fill((*CREAM, 255), special_flags=pygame.BLEND_RGBA_MULT)
        out.blit(lit, (0, 0))
    if rects:
        from .art import text
        r = rects[0]
        size = max(6, round(r.h * 0.16))
        t = text(size, "CartShelf", WORD)
        if t.get_width() > r.w * 0.6:
            t = text(max(6, int(size * r.w * 0.6 / t.get_width())), "CartShelf", WORD)
        out.blit(t, t.get_rect(center=r.center))
    return out, (rects[0] if rects else None)


def brighter(console):
    s = console.copy()
    s.fill((BRIGHT, BRIGHT, BRIGHT), special_flags=pygame.BLEND_RGB_ADD)
    return s


# -- drawing --------------------------------------------------------------------------------------------------------------------

def _console(app, r, sid: str) -> tuple:
    """(the chosen console's picture, its top left) on the Systems page."""
    from . import compact_look
    from .config import zoom_factor
    from .ui import FLOOR, console_height
    import math
    w, h = r.w, r.h
    if compact_look.is_compact(w, h):
        lay = compact_look.layout(h, app)
        pic = r.consoles.get(sid, lay["big"], dim=False)
        if pic.get_width() > w * compact_look.WIDEST + 1:
            pic = r.consoles.get(sid, pic.get_height() * w * compact_look.WIDEST / pic.get_width(), dim=False)
        lift = pxf(16) + math.sin(app.t * 2.4) * pxf(2)
        return pic, (int(w / 2 - pic.get_width() / 2), int(lay["floor"] - pic.get_height() - lift))
    pic = r.consoles.get(sid, console_height(r.consoles.aspect(sid)) * zoom_factor(r.cfg.systems_zoom), dim=False)
    pw, ph = pic.get_size()
    return pic, (w / 2 - pw / 2, P(FLOOR) - ph - pxf(16))


def _page(r, c, app) -> None:
    from . import art, compact_look
    n = len(pointer._hits)
    art.DRAFT[0], art.EXACT_LEFT[0] = False, 2
    if compact_look.is_compact(r.w, r.h):
        compact_look.draw(r, c, app)
    else:
        r._scene(c, app)
    if app.mode == "home":
        del pointer._hits[n:]                                     # the shelf is open already: nothing to tap here
    r._demo_note(c, app)


def _prepare(r, app, m, size) -> None:
    m.home = pygame.Surface(size)
    mode, cam, app.mode = app.mode, app.home_cam, "home"
    app.home_cam = float(app.home_i)
    try:
        _page(r, m.home, app)
        pic, m.at = _console(app, r, m.sid)
    finally:
        app.mode, app.home_cam = mode, cam
    if pointer.ACTIVE[0]:
        n = len(pointer._hits)
        _page(r, pygame.Surface(size), app)
        m.hits = tuple(pointer._hits[n:])
        del pointer._hits[n:]
    key = (m.sid, m.look, pic.get_size())
    got = _glows.get(key)
    if got is None or got[0] is not pic:
        if len(_glows) > 8:
            _glows.clear()
        glow, rect = picture(r.consoles._base(m.sid), pic, m.look) if m.look in SCREENS or m.look in LIGHTS else (brighter(pic), None)
        got = _glows[key] = (pic, glow, rect)
    m.glow = got[1]
    if m.dive and got[2] is not None:
        m.screen = tuple(got[2].move(round(m.at[0]), round(m.at[1])))
        m.lit = m.home.copy()
        m.lit.blit(m.glow, m.at)
    else:
        m.dive, m.seconds = False, GLOW


def draw(r, c, app) -> bool:
    """The whole screen (without the overlays) while it runs; False = draw as always."""
    m = now(app)
    if m is None:
        return False
    if m.home is None or m.home.get_size() != c.get_size():
        _prepare(r, app, m, c.get_size())
    t = m.part(motion.now()) * m.seconds
    if t >= m.seconds:
        app.waking = None
        return False
    n = len(pointer._hits)
    _show(r, c, app, m, t)
    if app.waking is None:
        return False
    pointer._hits[n:] = m.hits
    return True


def _show(r, c, app, m, t: float) -> None:
    if not m.dive or t < DIVE[0]:
        c.blit(m.home, (0, 0))
        m.glow.set_alpha(round(255 * ease_out_cubic(clamp(t / ON))))
        c.blit(m.glow, m.at)
        m.glow.set_alpha(255)
        return
    started = time.perf_counter()
    over = ease_in_out(span(t, *MERGE))
    if over > 0:
        _page(r, c, app)
    view = _zoom(m, span(t, *DIVE), c.get_size())
    view.set_alpha(round(255 * (1 - over)) if over > 0 else None)
    c.blit(view, (0, 0))
    if over <= 0 and m.shelf is None and time.perf_counter() - started > SLOW:
        drop(app)                                                 # too slow here: the shelf at once
        return
    m.shelf = True


def _zoom(m, p: float, size) -> pygame.Surface:
    w, h = size
    q = p * p
    x, y, sw, sh = m.screen
    tw = min(sw, sh * w / h)                                      # in the end the screen fills the canvas
    cw = w * (tw / w) ** q                                        # evenly faster, as a camera
    ch = cw * h / w
    k = (w - cw) / max(1e-6, w - tw)
    cx, cy = w / 2 + (x + sw / 2 - w / 2) * k, h / 2 + (y + sh / 2 - h / 2) * k
    cut = pygame.Rect(round(cx - cw / 2), round(cy - ch / 2), max(2, round(cw)), max(2, round(ch))).clamp(pygame.Rect(0, 0, w, h)).clip(
        pygame.Rect(0, 0, w, h))
    return pygame.transform.smoothscale(m.lit.subsurface(cut), size)
