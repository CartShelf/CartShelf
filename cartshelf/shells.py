"""Coloured cart shells, like slot's: any cart picture can be tinted any colour.

The picture is turned grey, its brightness evened out, and the chosen colour
multiplied in, so its shading, embossing and ridges stay. Finishes:
  solid    the tinted plastic ("Matte" in the menus since #28, 2026-11-23; the saved word stays)
  glossy   polished: a curved reflection, a bright rim (shell_finish.py); opaque
  clear    see-through plastic with a board inside (shell_finish.py; until #28 the plain see-through shell discs and floppies still get)
  glitter  sparkle specks pressed into the plastic; opaque, nothing behind shows through (owner, 2026-11-23)

Colour values, as stored in theme.json:
  "default"   (per game) use the system's setting
  "original"  the cart picture as it is, untinted
  "label"     a colour taken from the game's label art
  "console"   the colour and finish of its console (Match my console, cart_console.py)
  "#rrggbb"   that colour (palette entries and the custom sliders store these)
"""
from __future__ import annotations

import colorsys
import logging
import random
import threading
import zlib
from collections import OrderedDict

import pygame

log = logging.getLogger(__name__)

PALETTE = [
    ("default", "Default"), ("original", "Original"), ("label", "Match label"),        # (was "From label art": owner 2026-12-02, as the Whole shelf row's "Match labels")
    ("#8e8e94", "Grey"), ("#2a2a30", "Black"), ("#e9e6df", "White"),
    ("#6a48b8", "Atomic purple"), ("#c8352e", "Red"), ("#e0782c", "Orange"),
    ("#e8c21c", "Yellow"), ("#3c9a4c", "Green"), ("#1fa0a6", "Teal"),
    ("#2f6fd8", "Blue"), ("#e86fa8", "Pink"),
    ("#c4922e", "Gold"), ("#a9aeb6", "Silver"),
]
FINISHES = [("default", "Default"), ("solid", "Matte"), ("glossy", "Glossy"), ("clear", "Clear"), ("glitter", "Glitter"),
            ("metal", "Metallic")]          # (2026-12-19: gold / silver carts like the real gold Zelda carts)


def parse_hex(value: str):
    try:
        v = value.lstrip("#")
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except (ValueError, IndexError, AttributeError):
        return None


def to_hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb[:3])


def hex_to_hsv(value: str) -> tuple:
    rgb = parse_hex(value) or (142, 142, 148)
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return int(round(h * 360)) % 360, int(round(s * 100)), int(round(v * 100))


def hsv_to_hex(h, s, v) -> str:
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360, max(0, min(100, s)) / 100, max(0, min(100, v)) / 100)
    return to_hex((r * 255, g * 255, b * 255))


def label_colour(label: pygame.Surface | None, title: str = "") -> tuple:
    """A shell colour that suits the label: its average colour, made richer."""
    if label is not None:
        r, g, b = pygame.transform.average_color(label)[:3]
    else:  # generated labels: the same hue the label generator picks from the title
        import hashlib
        hue = (int(hashlib.md5(title.encode("utf-8")).hexdigest()[:8], 16) % 360) / 360
        r, g, b = (c * 255 for c in colorsys.hsv_to_rgb(hue, 0.5, 0.7))
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    s = min(1.0, s * 1.4 + 0.1) if s > 0.08 else s
    v = max(0.35, min(0.85, v))
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return int(r * 255), int(g * 255), int(b * 255)


# -- tinting ------------------------------------------------------------------

def _grey(img: pygame.Surface) -> pygame.Surface:
    fn = getattr(pygame.transform, "grayscale", None)
    if fn:
        return fn(img)
    out = img.copy()  # older pygame: by hand
    w, h = out.get_size()
    for y in range(h):
        for x in range(w):
            r, g, b, a = out.get_at((x, y))
            l = int(0.3 * r + 0.59 * g + 0.11 * b)
            out.set_at((x, y), (l, l, l, a))
    return out


def _scale(img: pygame.Surface, factor: float) -> pygame.Surface:
    """Multiply the colour channels by any factor (blend modes alone stop at 1).
    Scale down first, then double: doubling first would hit 255 part way and clip."""
    out = img.copy()
    doublings = 0
    while factor > 1.0:
        factor /= 2
        doublings += 1
    k = max(0, min(255, int(round(255 * factor))))
    out.fill((k, k, k), special_flags=pygame.BLEND_RGB_MULT)
    for _ in range(doublings):
        out.blit(out.copy(), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return out


def _mean_lum(img: pygame.Surface, skip: pygame.Rect | None) -> float:
    w, h = img.get_size()
    total = n = 0
    step = max(1, min(w, h) // 40)
    for y in range(0, h, step):
        for x in range(0, w, step):
            if skip and skip.collidepoint(x, y):
                continue
            r, g, b, a = img.get_at((x, y))
            if a > 200:
                total += 0.3 * r + 0.59 * g + 0.11 * b
                n += 1
    return total / n if n else 128.0


OPAQUE = bytes(255 if a >= 250 else a for a in range(256))     # (a smooth resize leaves 253 of 255)
SEE_THROUGH = bytes((a * 185 + 255) >> 8 for a in range(256))
_alpha_kept: list = [None]
_probe_lock = threading.Lock()


def with_alpha(out: pygame.Surface, img: pygame.Surface, table: bytes | None = None) -> pygame.Surface:
    """`out` with the alpha of `img` (through `table`), byte by byte."""
    data = bytearray(pygame.image.tobytes(out, "RGBA"))
    alpha = pygame.image.tobytes(img, "RGBA")[3::4]
    data[3::4] = alpha.translate(table) if table else alpha
    return pygame.image.frombuffer(bytes(data), out.get_size(), "RGBA").convert(out)


def _coloured(img: pygame.Surface, colour, label_rect=None, repair: bool = True) -> pygame.Surface:
    grey = _grey(img)
    if repair and not alpha_kept():
        grey = with_alpha(grey, img)
    mean = max(1.0, _mean_lum(grey, label_rect))
    out = grey.copy()
    out.fill(tuple(colour[:3]), special_flags=pygame.BLEND_RGB_MULT)   # grey * colour / 255
    return _scale(out, 255.0 / mean)                                      # mean grey -> colour


def alpha_kept() -> bool:
    """Whether this machine's pygame leaves the alpha alone while it colours. On a Google TV (pygame-ce 2.4.1: its SIMD grayscale's mask misses one pixel of each pair) every second
    pixel came out see-through: a desk sticker showed through a gold cart (2026-11-23). Tried once, on a small picture; by one thread (the label threads tint
    too), and never on a repaired picture: the answer stays for the whole run."""
    if _alpha_kept[0] is None:
        with _probe_lock:
            if _alpha_kept[0] is None:
                _alpha_kept[0] = _probe()
    return _alpha_kept[0]


def _probe() -> bool:
    probe = pygame.Surface((16, 4), pygame.SRCALPHA)
    for x in range(16):
        for y in range(4):
            probe.set_at((x, y), (20 + 12 * x, 40 + 9 * x, 30 + 50 * y, (255, 255, 130, 253)[y]))
    want = [probe.get_at((x, y)).a for y in range(4) for x in range(16)]
    got = _coloured(probe, (212, 160, 23), repair=False)
    kept = [got.get_at((x, y)).a for y in range(4) for x in range(16)] == want
    if not kept:
        log.warning("pygame here changes the alpha of coloured pictures: put back by hand")
    return kept


def seed_of(media: str) -> int:
    """A shape's glitter: the same specks at every start and on every device (Python's own hash() is another one at each start)."""
    return zlib.crc32(media.encode("utf-8")) & 0xFFFF


def tint(img: pygame.Surface, colour, finish: str = "solid",
         label_rect: pygame.Rect | None = None, seed: int = 0, media: str = "") -> pygame.Surface:
    """`img` recoloured to `colour`, keeping its shading. `label_rect` (pixels) is left out when judging the plastic's brightness, since a label
    will cover it. `media` (its shape): the parts of it that aren't shell stay as drawn (shell_finish.py)."""
    from . import shell_finish as sf
    shell, parts = sf.shell_only(media, img, label_rect)
    out = _finished(shell, colour, finish, label_rect, seed, media not in sf.NO_BOARD, media)
    if parts is not None:
        out.blit(parts, (0, 0))
    return out


def _big_specks(out, rng, light, k: float) -> None:
    w, h = out.get_size()
    w0, h0 = max(1, round(w / k)), max(1, round(h / k))

    def speck(x, y):
        r = pygame.Rect(round(x * k), round(y * k), 1, 1)
        r.w, r.h = max(1, round((x + 1) * k) - r.x), max(1, round((y + 1) * k) - r.y)
        out.fill((*light, 255), r)

    def solid(x, y):
        return out.get_at((min(w - 1, int((x + .5) * k)), min(h - 1, int((y + .5) * k)))).a > 200
    for _ in range(int(w0 * h0 * 0.012)):
        x, y = rng.randrange(w0), rng.randrange(h0)
        if solid(x, y):
            speck(x, y)
            if rng.random() < 0.3 and x + 1 < w0 and solid(x + 1, y):
                speck(x + 1, y)


def _finished(img, colour, finish, label_rect, seed, board: bool, media: str = ""):
    from . import scale, shell_finish as sf
    out = _coloured(img, colour, label_rect)
    kept = alpha_kept()
    if finish in ("glitter", "glossy", "metal"):
        out = with_alpha(out, img, OPAQUE)
    elif not kept:
        out = with_alpha(out, img, SEE_THROUGH if finish == "clear" and not board else None)
    if finish == "glossy":
        return with_alpha(sf.glossy(out, img), img, OPAQUE)
    if finish == "metal":
        return with_alpha(sf.metal(out, img, colour, media), img, OPAQUE)
    if finish == "clear" and board:
        grey = _grey(img)
        if not kept:
            grey = with_alpha(grey, img)
        return sf.clear(out, img, colour, _scale(grey, 200.0 / max(1.0, _mean_lum(grey, label_rect))))
    if finish == "clear":                                # a disc, a floppy, a Deck shell: see-through, no board
        if kept:
            out.fill((255, 255, 255, 185), special_flags=pygame.BLEND_RGBA_MULT)
        sheen = pygame.Surface(out.get_size(), pygame.SRCALPHA)
        w, h = out.get_size()
        pygame.draw.polygon(sheen, (255, 255, 255, 34), [(0, 0), (w * .55, 0), (w * .2, h), (0, h)])
        alpha_only = out.copy()
        alpha_only.fill((255, 255, 255), special_flags=pygame.BLEND_RGB_MAX)
        sheen.blit(alpha_only, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        out.blit(sheen, (0, 0))
    elif finish == "glitter":
        rng = random.Random(seed)
        w, h = out.get_size()
        light = tuple(min(255, int(c + (255 - c) * 0.7)) for c in colour[:3])
        k = scale.finer(h, 260)                         # the same specks at the same places, as big as on the handheld's cart
        if k > 1:
            _big_specks(out, rng, light, k)
            return out
        for _ in range(int(w * h * 0.012)):
            x, y = rng.randrange(w), rng.randrange(h)
            if out.get_at((x, y)).a > 200:
                out.set_at((x, y), (*light, 255))
                if rng.random() < 0.3 and x + 1 < w and out.get_at((x + 1, y)).a > 200:
                    out.set_at((x + 1, y), (*light, 255))
    return out


class ShellCache:
    """Tinted shells per (picture, size, colour, finish), shared by every game."""

    def __init__(self, limit: int = 64):
        self.items: OrderedDict = OrderedDict()
        self.limit = limit
        self.making: dict = {}              # key -> set once it is made
        self.lock = threading.Lock()        # the label threads make shells ahead (art.ArtCache._shell_with); never held while one is made

    def get(self, key, make):
        with self.lock:
            surf = self.items.get(key)
            if surf is not None:
                self.items.move_to_end(key)
                return surf
            other = self.making.get(key)
            if other is None:
                done = self.making[key] = threading.Event()
        if other is not None:                             # a thread is at it: not made twice (a moment at most)
            other.wait(2)
            with self.lock:
                surf = self.items.get(key)
            return make() if surf is None else surf
        try:
            surf = make()
            from . import scale
            with self.lock:
                self.items[key] = surf
                if scale.ART.mb:
                    scale.trim(self.items, len(self.items), scale.ART.mb / 4, always=True)
                while not scale.ART.mb and len(self.items) > self.limit:
                    self.items.popitem(last=False)
        finally:                                          # whatever went wrong: nobody waits for it again
            with self.lock:
                self.making.pop(key, None)
            done.set()
        return surf

    def clear(self):
        with self.lock:
            self.items.clear()


SHELLS = ShellCache()


# -- which colour a game gets -------------------------------------------------

TRIED: dict = {}      # game key -> its cart_games entry with the colour the Cart Editor only shows so far (Studio.try_colour); never saved


def resolve(theme, game, saved: bool = False) -> tuple:
    """(colour value, finish) for a game: its own setting, else its system's, else the shuffle's (cart_shuffle.py).
    `saved`: never one the Cart Editor only tries."""
    from . import cart_shuffle
    tried = None if saved else TRIED.get(game.key)
    own = (theme.cart_games or {}).get(game.key, {}) if tried is None else tried
    sys = (theme.cart_systems or {}).get(game.system.id, {})
    shuffled = cart_shuffle.of(theme, game)
    if shuffled is not None:
        hidden = cart_shuffle.over(theme)                # picked colours the shuffle goes over: their finish with them
        own = {k: v for k, v in own.items() if k not in ("colour", "finish")} if game.key in hidden and tried is None else own
        sys = {k: v for k, v in sys.items() if k not in ("colour", "finish")} if cart_shuffle.SYSTEM + game.system.id in hidden else sys
    colour = own.get("colour", "default")
    if colour == "default" and "dealt" in own:            # Shuffle's "Colours too" (cart_console.py)
        from .cart_console import dealt
        got = dealt(own)
        if got is not None:
            return got[0], got[1] if own.get("finish", "default") == "default" else own["finish"]
    finish = finish_of(own, sys)
    if colour == "default":
        colour = sys.get("colour", "original")
        if colour == "original" and shuffled is not None:
            return shuffled[0], shuffled[1] if finish == "default" else finish
    if colour == "console":                              # Match my console (cart_console.py): its finish too, unless one was picked
        from .cart_console import matched
        got = matched(theme, game.system)
        if got is None:
            return "original", "solid"
        own_finish = own.get("finish", "default") if own.get("colour", "default") == "console" else finish_of(own, sys)
        return to_hex(got[0]), got[1] if own_finish == "default" else own_finish
    if finish == "default":
        finish = "solid"
    return colour, finish


def finish_of(own: dict, sys: dict) -> str:
    got = own.get("finish", "default")
    return sys.get("finish", "default") if got == "default" else got
