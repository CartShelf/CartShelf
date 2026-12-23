"""The slot's door (owner's #26 c, 2026-11-23, "door2", 2A): on the console bars ("Match console") whose console has one. At rest the slot is
shut; a cart or disc going in or coming out finds it open. Nothing waits for it: the insert / eject times, the fade and the launch are as
they were. Flaps that fold inwards, and the NES's, stay open with the cart, whose top stays out of the bar (TOPS), and shut on the return. The lid
shutting replaces the disc bar's sudden "closed" picture and its flash. Full only; Calm and Off: today's open slot. Drawn in the bar's own
colours. Which builds have it: motion.MOVES, "door".
"""
from __future__ import annotations

import math

import pygame

from . import anim, bars, motion, scale
from .anim import ease_in_out, span
from .scale import px as P
from .scene import _shade, _vgrad

# bars.CONSOLE_BARS without one: gb, gbc, gba, nds, n3ds, pcengine, c64, wii, wiiu, ps3 (open slots, slot-loading drives), pico8, ports
KIND = {"nes": "raised", "switch": "flap", "snes": "inward", "megadrive": "double", "mastersystem": "double", "n64": "double",
        "psx": "lid", "pcenginecd": "lid", "dreamcast": "lid", "gc": "lid", "psp": "lid", "ps2": "tray", "xbox": "tray"}
# (opens, shuts) as parts of the insert's and the eject's time; None = it stays open / is open already
TIMES = {"flap": (((0.10, 0.30), (0.44, 0.56)), ((0.18, 0.38), (0.54, 0.70))),
         "raised": (((0.10, 0.30), None), (None, (0.54, 0.70))),          # a flap that stays up behind the cart
         "inward": (((0.22, 0.34), None), (None, (0.52, 0.64))), "double": (((0.22, 0.34), None), (None, (0.52, 0.64))),
         "lid": (((0.06, 0.32), (0.66, 0.76)), ((0.02, 0.18), (0.56, 0.74))),
         "tray": (((0.06, 0.30), (0.60, 0.76)), ((0.02, 0.22), (0.56, 0.76)))}
# how much of the cart's height stays above the bar while the game loads: the real carts that stick out, and the NES (a real one is all in,
# its flap shut: the owner wants its top out too, 2026-11-23). The others sit inside their console and go as deep as before
TOPS = {"nes": 0.50, "n64": 0.58, "snes": 0.60, "megadrive": 0.50, "mastersystem": 0.50, "pcengine": 0.35, "gba": 0.22}
ANGLE = {"flap": 143.0, "raised": 143.0, "lid": 150.0}          # how far it lifts
TRAY_UP, TRAY_SIDE = 16, 6                     # the tray: above the bar, narrower on each side (handheld units)
STEPS, LITE_STEPS = 14, 6
_cache: dict = {}


def wanted(app, theme) -> bool:
    return motion.on(app.cfg, "door") == "full" and theme.bar_style == "system"


def opened(kind: str, way: str, p: float) -> float:
    """How far open it is (0..1) at part `p` of an "insert" / "eject"."""
    opens, shuts = TIMES[kind][0 if way == "insert" else 1]
    return (ease_in_out(span(p, *opens)) if opens else 1.0) * (1 - ease_in_out(span(p, *shuts)) if shuts else 1.0)


def state(app, theme, sid):
    """(kind, how far open) of the bar's door now; None = there is none, as before."""
    kind = KIND.get(sid)
    if kind is None or not wanted(app, theme):
        return None
    game = app.game if app.mode == "shelf" else None
    if game is None or anim.kind_of(game.system.media) == "box":
        return kind, 0.0
    playing = getattr(app, "playing", None)            # PC: the game that runs is in the slot
    if playing is not None and playing.game.key == game.key and playing.ended is None and not app.fx.get("insert", app.t, game.key):
        return None
    for way in ("insert", "eject"):
        fx = app.fx.get(way, app.t, game.key)
        if fx:
            n = LITE_STEPS if motion.build(app.cfg) == "lite" else STEPS
            return kind, round(opened(kind, way, fx.progress(app.t)) * n) / n
    return kind, 0.0


def top(app, theme, sid, tall: float) -> float:
    """The part of a seated cart (`tall` px high in the slot) that stays above the bar; 0 = as deep as before."""
    part = TOPS.get(sid, 0.0)
    if not part or not wanted(app, theme):
        return 0.0
    depth = P(bars.CONSOLE_BARS[sid]["entry"][2])
    return max(0.0, min(part, 1 - depth / max(1.0, tall)))             # it still reaches the opening's bottom


# -- pictures -------------------------------------------------------------------------------------------------------------------

def clear() -> None:
    _cache.clear()


def _keep(key, make):
    key = (key, scale.S, (bars.spec_of(key[1]) or {}).get("own"))
    got = _cache.get(key)
    if got is None:
        if len(_cache) > 160:
            _cache.clear()
        got = _cache[key] = make()
    return got


def _spec(sid: str, notch: int):
    spec = bars.spec_of(sid)
    shape, _, depth = spec["entry"]
    return dict(spec, entry=(shape, notch if scale.S == 1 else notch / scale.S, depth)) if shape == "rect" else spec


def _grip(s, body, y: int) -> None:
    w = P(44)
    pygame.draw.rect(s, _shade(body, 0.55), (s.get_width() // 2 - w // 2, y, w, P(4)), border_radius=P(2))


def plate(sid: str, notch: int) -> pygame.Surface:
    """The door shut, from outside, in the opening's shape."""
    def make():
        spec = _spec(sid, notch)
        body, kind = spec["body"], KIND[sid]
        mask = bars._entry_mask(spec)
        w, h = mask.get_size()
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        s.blit(_vgrad(w, h, _shade(body, 1.04), _shade(body, 0.80)), (0, 0))
        pygame.draw.line(s, _shade(body, 1.35), (P(4), P(2)), (w - P(4), P(2)), P(1))
        if kind == "double":
            pygame.draw.line(s, _shade(body, 0.35), (0, h // 2), (w, h // 2), P(2))
            pygame.draw.line(s, _shade(body, 1.3), (0, h // 2 + P(2)), (w, h // 2 + P(2)), P(1))
        elif kind != "inward":
            _grip(s, body, round(h * (0.66 if spec["entry"][0] == "rect" else 0.80)))
        s.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return s
    return _keep(("plate", sid, notch), make)


def under(sid: str, notch: int) -> pygame.Surface:
    """A raised flap or lid, from inside: the opening's shape upside down, darker, with ribs."""
    def make():
        spec = _spec(sid, notch)
        body = spec["body"]
        mask = pygame.transform.flip(bars._entry_mask(spec), False, True)
        w, h = mask.get_size()
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        lift = 1.0 if sum(body) > 240 else 1.5                # a black console's shows too
        s.blit(_vgrad(w, h, _shade(body, 0.62 * lift), _shade(body, 0.48 * lift)), (0, 0))
        for f in (0.2, 0.5, 0.8):
            pygame.draw.line(s, _shade(body, 0.36), (round(w * f), P(4)), (round(w * f), h - P(5)), P(2))
        pygame.draw.line(s, _shade(body, 0.85 * lift), (0, h - P(2)), (w, h - P(2)), P(1))
        s.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return s
    return _keep(("under", sid, notch), make)


def tray(sid: str, notch: int) -> pygame.Surface:
    def make():
        spec = _spec(sid, notch)
        body = spec["body"]
        w, h = notch - 2 * P(TRAY_SIDE), P(spec["entry"][2]) + P(4)
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        c = tuple(min(255, v + 44) for v in body)
        pygame.draw.rect(s, c, s.get_rect(), border_radius=P(6))
        pygame.draw.rect(s, tuple(min(255, v + 40) for v in c), s.get_rect(), P(1), border_radius=P(6))
        pygame.draw.ellipse(s, tuple(max(0, v - 34) for v in c), (w * 0.08, P(5), w * 0.84, h * 0.84))
        return s
    return _keep(("tray", sid, notch), make)


def _clipped(s: pygame.Surface, sid: str, notch: int, above: int) -> pygame.Surface:
    """`s` (as wide as the opening, `above` px of it over the bar) cut to the opening's shape inside the bar."""
    mask = bars._entry_mask(_spec(sid, notch))
    whole = pygame.Surface((notch, above + mask.get_height()), pygame.SRCALPHA)
    whole.fill((255, 255, 255, 255), (0, 0, notch, above))
    whole.blit(mask, (0, above))
    s.blit(whole, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return s


def back(sid: str, notch: int, kind: str, o: float):
    """(picture, px above the bar's top) behind the cart, or None."""
    if o <= 0:
        return None
    if kind in ANGLE:
        c = math.cos(math.radians(ANGLE[kind] * o))
        if c >= 0:
            return None

        def make():
            u = under(sid, notch)
            return pygame.transform.smoothscale(u, (u.get_width(), max(2, round(u.get_height() * -c))))
        s = _keep(("up", sid, notch, round(o * 100)), make)
        return s, s.get_height()
    if kind == "tray":
        def make():
            t, above, h = tray(sid, notch), P(TRAY_UP), P(bars.CONSOLE_BARS[sid]["entry"][2])
            s = pygame.Surface((notch, above + h), pygame.SRCALPHA)
            s.blit(t, (P(TRAY_SIDE), round(above + P(8) - (P(8) + above) * o)))
            return _clipped(s, sid, notch, above)
        return _keep(("tray", sid, notch, round(o * 100)), make), P(TRAY_UP)
    return None


def _rimmed(s: pygame.Surface, sid: str, notch: int) -> pygame.Surface:
    """`s` with the opening's rim on it (a moving door lies over the bar's own)."""
    spec = _spec(sid, notch)
    r, (w, h) = bars._radius(spec), s.get_size()
    pygame.draw.rect(s, (*_shade(spec["body"], 0.4), 255), (0, -P(bars.RIM_UP), w, h + P(bars.RIM_UP)), P(2),
                     border_bottom_left_radius=r, border_bottom_right_radius=r)
    return s


def front(sid: str, notch: int, kind: str, o: float):
    """The picture in the opening, in front of the cart, or None."""
    if o >= 1:
        return None

    def make():
        p = plate(sid, notch)
        w, h = p.get_size()
        if kind in ANGLE:
            c = math.cos(math.radians(ANGLE[kind] * o))
            return None if c <= 0.02 else _rimmed(_clipped(_on(pygame.transform.smoothscale(p, (w, max(2, round(h * c)))), w, h, 0), sid, notch, 0), sid, notch)
        if kind == "tray":                                        # its front goes down
            return _rimmed(_clipped(_on(p, w, h, round(h * o)), sid, notch, 0), sid, notch)
        c = math.cos(math.radians(90 * o))
        dark = round(255 * (0.35 + 0.65 * c))
        if kind == "inward":                                      # hinged below
            part = pygame.transform.smoothscale(p, (w, max(2, round(h * c))))
            s = _on(part, w, h, h - part.get_height())
        else:
            s = pygame.Surface((w, h), pygame.SRCALPHA)
            half, hh = h // 2, max(1, round(h / 2 * c))
            s.blit(pygame.transform.smoothscale(p.subsurface((0, 0, w, half)), (w, hh)), (0, 0))
            low = pygame.transform.smoothscale(p.subsurface((0, half, w, h - half)), (w, hh))
            s.blit(low, (0, h - hh))
        s.fill((dark, dark, dark, 255), special_flags=pygame.BLEND_RGBA_MULT)
        return _rimmed(_clipped(s, sid, notch, 0), sid, notch)
    return _keep(("front", sid, notch, kind, round(o * 100)), make)


def _on(part, w: int, h: int, y: int) -> pygame.Surface:
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.blit(part, (0, y))
    return s


def shut_middle(bar) -> pygame.Surface:
    """The middle of the bar (bars.Bar) with its door shut."""
    if bar.sid not in KIND:
        return bar.middle("front")
    s = bar.middle("front").copy()
    s.blit(plate(bar.sid, bar["notch"]), bar.rect.topleft)
    bars._draw_rim(s, _spec(bar.sid, bar["notch"]), (*_shade(bar.spec["body"], 0.4), 255))
    return s


def shut(layers: dict, sid) -> pygame.Surface:
    """The bar with its door shut: one picture, as "plugged" (kept with the bar)."""
    return layers["shut" if sid in KIND else "front"]


def back_blits(c, layers: dict, sid, door, y_off: int) -> list:
    """The door's part behind the cart: [(picture, (x, y), None)] (bars.py draws them, through its memo)."""
    kind, o = door
    got = back(sid, layers["notch"], kind, o)
    if got is None:
        return []
    s, above = got
    y = c.get_height() - layers["h"] + y_off - above
    return [(s, (c.get_width() // 2 - layers["notch"] // 2, y), None)]


def front_blits(c, layers: dict, sid, door, y_off: int) -> list:
    """After the bar's open front (a shut door is `shut`): [(picture, (x, y), None)]."""
    kind, o = door
    s = front(sid, layers["notch"], kind, o)
    if s is None:
        return []
    return [(s, (c.get_width() // 2 - layers["notch"] // 2, c.get_height() - layers["h"] + y_off), None)]


def draw_back(c, layers: dict, sid, door, y_off: int) -> None:
    for s, at, _ in back_blits(c, layers, sid, door, y_off):
        c.blit(s, at)


def draw_front(c, layers: dict, sid, door, y_off: int) -> None:
    """After the bar's open front (a shut door is `shut`)."""
    for s, at, _ in front_blits(c, layers, sid, door, y_off):
        c.blit(s, at)
