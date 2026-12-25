"""Draws the games as physical media: cartridges, a disc case, a card, a box.

Everything is drawn in code, so no artwork files are needed. A label image
(from scraping or <data_dir>/labels) is cropped into the label area;
without one a coloured label is generated from the title.
"""
from __future__ import annotations

import colorsys
import hashlib
import logging
import math
import os
import struct
import threading
import time
from collections import deque
from collections import OrderedDict
from pathlib import Path

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
from . import logo_label  # (Logo labels: shape_pick runs for every cart every frame)
from . import thread_names
from .background_work import Breather
from . import shapes  # (here, not in the function: it runs for every cart every frame; SP frame profile 2026-11-28)
from .config import PROJECT_ROOT
from .library import PICTURE_KINDS, SHAPE_CART, SHAPE_CART_PREFIX  # (here, not in the function: it runs for every cart every frame; SP frame profile 2026-11-28)

log = logging.getLogger(__name__)

BASE_H = 260  # every piece is drawn once at this height, then scaled (base_h: taller where scale.ART says so)


REST: list = [None]   # Renderer: how tall this shape rests as the chosen one (ui.box_height at the Games size), in pixels


def base_h(media: str = "port") -> int:
    """How tall this shape is drawn once. With scale.ART: exactly as tall as it is shown as the chosen one (so it is never made smaller after that:
    smoothscale loses 2 to 3 of 255 in brightness each time it makes something smaller), at most scale.ART.cart."""
    from . import scale
    if scale.ART == scale.OLD or REST[0] is None:
        return scale.ART.cart
    return max(8, min(scale.ART.cart, int(round(REST[0](media) / 4)) * 4))


def _thick(h: float) -> float:
    """Lines and specks of a set pixel size at 260: that many times thicker in a taller picture."""
    from . import scale
    return scale.finer(h, BASE_H)


# media: (width / height, label rect as fractions (x, y, w, h), body colour)
MEDIA = {
    "nes":   (0.86, (0.10, 0.07, 0.80, 0.55), (142, 142, 146)),
    "snes":  (1.04, (0.15, 0.10, 0.70, 0.56), (170, 170, 176)),
    "sfc":   (1.477, (0.1055, 0.0674, 0.789, 0.4163), (180, 180, 184)),   # Super Famicom / PAL SNES (Shell Studio spec sfc.json; 0.9.17)
    "md":    (0.74, (0.10, 0.16, 0.80, 0.64), (34, 34, 38)),
    "sms":   (0.72, (0.09, 0.08, 0.82, 0.60), (38, 38, 42)),
    "gb":    (0.90, (0.12, 0.22, 0.76, 0.52), (174, 174, 178)),
    "gbc":   (0.90, (0.12, 0.22, 0.76, 0.52), (70, 62, 86)),
    "gba":   (1.58, (0.09, 0.17, 0.82, 0.68), (152, 152, 162)),
    "nds":   (1.06, (0.10, 0.24, 0.80, 0.66), (68, 68, 74)),
    "n64":   (1.00, (0.15, 0.30, 0.70, 0.52), (76, 76, 82)),
    "pico8": (0.80, (0.14, 0.12, 0.72, 0.58), (232, 66, 96)),
    "disc":  (1.00, (0.10, 0.03, 0.87, 0.94), (40, 42, 48)),
    "port":  (0.70, (0.09, 0.03, 0.88, 0.94), (30, 40, 62)),
    # PC build: the newer consoles' game cases (Shell Studio specs assets/shells/<media>.json, exported by the
    # cart session 04dc13a; values from pc-cases-wiring-2026-11-22.md). The label = the whole front cover.
    # PC build, owner's pick (2026-11-22): the disc systems show DISCS (a disc scan printed on the face, like
    # PS1) and the Switch a GAME CARD (cart session e38bfe6; pc-discs-wiring-2026-11-22.md). The cases above
    # stay as optional shapes for the cart-shape picker.
    "dvd":        (1.000, (0.0000, 0.0000, 1.0000, 1.0000), (236, 236, 238)),
    "gcdisc":     (1.000, (0.0000, 0.0000, 1.0000, 1.0000), (244, 244, 242)),
    "switchcard": (0.662, (0.0681, 0.2445, 0.8624, 0.5770), (28, 28, 30)),
    "stream":     (0.620, (0.1400, 0.3400, 0.7200, 0.5200), (58, 62, 74)),   # Moonlight "stream stick" (Shell Studio spec)
    "n3dscard":   (0.911, (0.1048, 0.0944, 0.8061, 0.7864), (154, 157, 162)),   # 3DS game card (Shell Studio spec)
    "cd":    (1.00, (0.10, 0.03, 0.87, 0.94), (200, 202, 208)),   # silver CD (tools/draw_cd.py)
    "umd":   (0.96, (0.08, 0.14, 0.84, 0.81), (44, 44, 50)),      # PSP UMD (tools/draw_umd.py)
    "floppy": (1.00, (0.10, 0.07, 0.80, 0.34), (40, 40, 46)),   # C64 5.25in floppy (assets/shells/floppy.json, lit)
    "hucard": (0.79, (0.0943, 0.1493, 0.8114, 0.4844), (236, 234, 228)),   # PC Engine (assets/shells/hucard.json, lit)
    "pcb":    (1.412, (0.2583, 0.1412, 0.4833, 0.5647), (28, 96, 58)),   # arcade game board, owner's pick A (assets/shells/pcb.json, lit)
    "atari":  (0.769, (0.0750, 0.2981, 0.8500, 0.5385), (27, 27, 30)),   # Atari 2600 / 7800 cart, owner's pick A 2026-11-30 (Shell Studio spec)
    "s32x":   (1.3625, (0.2106, 0.0125, 0.6690, 0.8139), (30, 31, 35)),   # 32X cart, owner's pick A 2026-12-01 (Shell Studio spec)
    "ngpc":   (0.8148, (0.0955, 0.2167, 0.8091, 0.5741), (42, 42, 48)),   # Neo Geo Pocket Color cart, owner's pick A 2026-12-01 (Shell Studio spec)
    "lynx":   (1.4000, (0.0643, 0.2050, 0.8714, 0.6500), (43, 43, 49)),   # Lynx game card, owner's pick A 2026-12-01 (Shell Studio spec)
    "wsc":    (1.5833, (0.0391, 0.1155, 0.9218, 0.5881), (157, 160, 159)),   # WonderSwan cart, after photos of real ones 2026-12-22 (Shell Studio spec)
    "vb":     (1.0388, (0.1609, 0.0986, 0.6781, 0.5740), (119, 121, 130)),   # Virtual Boy cart, after photos of real ones 2026-12-22 (Shell Studio spec)
    "neogeo": (1.3059, (0.2638, 0.0110, 0.4724, 0.4555), (42, 42, 46)),   # Neo Geo home cart, after photos of real ones 2026-12-22 (Shell Studio spec)
}

MEDIA["plain"] = (1.0, (0.0, 0.0, 1.0, 1.0), (60, 62, 70))    # no cart: a program's own icon (shapes.PLAIN, the PC's own programs)

WHITE = (255, 255, 255, 255)
CLEAR = (0, 0, 0, 0)

_fonts: dict = {}
_font_open = threading.Lock()    # pygame lets other threads run while it opens a font (measuring and drawing with one don't): one opening at a time
_FONT_FILE = PROJECT_ROOT / "assets" / "font.ttf"



def cover(img: "pygame.Surface", size) -> "pygame.Surface":
    """`img` filling `size` without stretching (PC/Lite split, 2026-11-22): a backdrop made for the
    handheld's 3:2 screen is centre-cropped on the PC's 16:9 one. Same shape = plain smoothscale."""
    w, h = size
    iw, ih = img.get_size()
    if iw * h == ih * w:
        return pygame.transform.smoothscale(img, (w, h))
    k = max(w / iw, h / ih)
    big = pygame.transform.smoothscale(img, (max(w, round(iw * k)), max(h, round(ih * k))))
    x, y = (big.get_width() - w) // 2, (big.get_height() - h) // 2
    return big.subsurface((x, y, w, h)).copy()

def reset_fonts() -> None:
    """Before pygame.font.init(): a font of an earlier session may only go while the font module is off. pygame 2.5.2 closes it otherwise,
    though its library is gone: a crash about every other time (tests/test_one_at_a_time.py, a new App for each test)."""
    _fonts.clear()
    _texts.clear()


_tobytes = getattr(pygame.image, "tobytes", None) or pygame.image.tostring
_frombytes = getattr(pygame.image, "frombytes", None) or pygame.image.fromstring


# While things move, carts and consoles change size every frame, and a smooth resize
# costs ~7 ms on the RG SP (diagnostics profile, 2026-11-19). In "draft" frames
# (Renderer.draw sets this while anything moves) they are smooth-resized only at coarse
# steps, which are kept, and stretched the last few pixels with a fast plain resize. At
# rest everything is drawn at its exact size again.
DRAFT = [False]
DRAFT_STEP = 24
STATS = {"text": 0, "resize": 0}   # new texts / smooth resizes this frame (perf.log)
EXACT_LEFT = [2]   # exact resizes still allowed this frame (at rest they catch up, 2 a frame)
# smooth resizes still allowed this frame while things move (2026-11-21): a cart whose resting
# size isn't ready yet past this is drawn plain-resized from its full-size picture meanwhile
MOVING_SMOOTH = [1]
_template_scaled: dict = {}   # (media, w, h) -> the blank cart picture at that size


def use_draft() -> bool:
    if DRAFT[0] or EXACT_LEFT[0] <= 0:
        return True
    EXACT_LEFT[0] -= 1
    return False


def smoothscale(surf, size):
    STATS["resize"] += 1
    return pygame.transform.smoothscale(surf, size)


def draft(get_exact, q: int) -> pygame.Surface:
    """`q` px tall, from the cached coarse size just above it."""
    big = int(math.ceil(q / DRAFT_STEP) * DRAFT_STEP)
    src = get_exact(big)
    if src.get_height() == q:
        return src
    w = max(1, round(src.get_width() * q / src.get_height()))
    return pygame.transform.scale(src, (w, q))


def fast(surf: pygame.Surface) -> pygame.Surface:
    """The same picture in the screen's own pixel format, which copies to the
    screen several times faster (measured on the RG SP). Needs an open display."""
    if pygame.display.get_init() and pygame.display.get_surface() is not None:
        try:
            return surf.convert_alpha()
        except pygame.error:
            return surf
    return surf


_texts: OrderedDict = OrderedDict()
TEXT_MB = 6            # picture budgets when drawing above 1x (scale.trim; the handheld keeps its count rules only)
PLACEHOLDER_MB = 45


TEXT_SCALE = [1.0]   # Display & Sound > Text size (PC; owner's pick b, 2026-11-25): screens' letters only, never printed labels


def set_text_scale(percent) -> None:
    """Text size in percent (80 to 120); the remembered texts are dropped, so every screen draws at the new size."""
    TEXT_SCALE[0] = max(0.5, min(2.0, (percent or 100) / 100))
    _texts.clear()


def text(size: int, words: str, colour, printed: bool = False) -> pygame.Surface:
    """Rendered text, remembered: titles, hints and the clock are drawn every frame
    but rarely change. Callers that change its alpha must copy() it first. `printed`: part of a cart's or
    console's picture (cached with it), so the Text size never changes it."""
    key = (int(size), words, tuple(colour)) if printed or TEXT_SCALE[0] == 1.0 else (int(size), words, tuple(colour), TEXT_SCALE[0])
    surf = _texts.get(key)
    if surf is None:
        STATS["text"] += 1
        surf = _texts[key] = fast(font(size, printed).render(words, True, colour))
        while len(_texts) > 300:
            _texts.popitem(last=False)
        from . import scale
        if scale.S != 1:               # above 1x also at most TEXT_MB of pictures (pc-speed-2026-11-22)
            scale.trim(_texts, 300, TEXT_MB)
    else:
        _texts.move_to_end(key)
    return surf


def font(size: int, printed: bool = False) -> pygame.font.Font:
    """The font at `size` times the Text size (TEXT_SCALE); `printed` (labels, badges, a cart's or console's own
    letters): the size as given."""
    if not printed and TEXT_SCALE[0] != 1.0:
        size = round(size * TEXT_SCALE[0])
    size = max(6, int(size))
    f = _fonts.get(size)
    if f is None:
        own = _font_path(_FONT_FILE)
        with _font_open:                 # (the label threads print labels too: ArtCache._build_with)
            f = _fonts.get(size)
            if f is None:
                f = _fonts[size] = pygame.font.Font(own, size) if own is not None else default_font(size)
    return f


_FONT_PATHS: dict = {}   # path -> str(path) when the file is there, else None: looked at once (each new size used to ask is_file())


def _font_path(path):
    """By its path, never from memory: SP 4 2026-12-19 (failfix4), a font opened from bytes (BytesIO) read them back through Python
    as it went and made the first label 450-545 ms, worse than opening the file each time."""
    key = str(path)
    if key not in _FONT_PATHS:
        _FONT_PATHS[key] = key if os.path.isfile(key) else None
    return _FONT_PATHS[key]


_DEFAULT_FONT: list = []   # [path or None]: pygame's own font file, looked up once


def default_font(size: int) -> pygame.font.Font:
    """pygame's own font, the same as pygame.font.Font(None, size), but opened by its path (SP 4 2026-12-19: Font(None) goes through
    pygame.pkgdata, whose first use imports setuptools' pkg_resources (and typing with it), 290-480 ms frames making cart labels and
    asks it again for every new size). Font(None) draws the file at 0.6875 of the size asked; the same here, so text is unchanged."""
    if not _DEFAULT_FONT:
        try:
            p = os.path.join(os.path.dirname(pygame.__file__), pygame.font.get_default_font())
            _DEFAULT_FONT.append(p if os.path.isfile(p) else None)
        except Exception:  # noqa: BLE001 - the plain way below still works
            _DEFAULT_FONT.append(None)
    path = _DEFAULT_FONT[0]
    if path is None:
        return pygame.font.Font(None, size)
    return pygame.font.Font(path, max(1, int(size * 0.6875)))


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c[:3])


def vgrad(size, top, bottom) -> pygame.Surface:
    w, h = max(1, int(size[0])), max(1, int(size[1]))
    rows, last = bytearray(b"\xff" * (4 * h)), max(1, h - 1)
    for i in range(3):                   # (mix for every row, one colour at a time: a pixel at a time was half a printed label's cost)
        a, d = top[i], bottom[i] - top[i]
        rows[i::4] = bytes([int(a + d * (y / last)) for y in range(h)])
    strip = pygame.Surface((1, h), pygame.SRCALPHA)
    strip.blit(_frombytes(bytes(rows), (1, h), "RGBA"), (0, 0), special_flags=pygame.BLEND_RGBA_MAX)
    return pygame.transform.scale(strip, (w, h))


def hue_colour(h, s, v):
    return tuple(int(c * 255) for c in colorsys.hsv_to_rgb(h % 1.0, s, v))


def wrap(text: str, f: pygame.font.Font, max_w: float) -> list:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if f.size(trial)[0] <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _fits(text, f, max_w, max_h, max_lines):
    lines = wrap(text, f, max_w)
    return (len(lines) <= max_lines and len(lines) * f.get_linesize() <= max_h
            and all(f.size(l)[0] <= max_w for l in lines)), lines


class _Scaled:
    """One open font's measurements scaled to another size: fit_text's guess, so it opens few sizes (each new size opens the font
    file: SP 4 2026-12-19, the first label tried up to ~20 sizes, 200-540 ms)."""

    def __init__(self, f, k, seen=None):
        self.f, self.k = f, k
        self.seen = {} if seen is None else seen         # words -> the open font's size of them: each size guessed asks for the same ones

    def size(self, t):
        got = self.seen.get(t)
        if got is None:
            got = self.seen[t] = self.f.size(t)
        return got[0] * self.k, got[1] * self.k

    def get_linesize(self):
        return self.f.get_linesize() * self.k


def fit_text(text: str, max_w: float, max_h: float, max_lines: int = 3):
    """The largest of int(max_h / 1.6), -2, -4 ... (above 8) whose wrapped lines fit, else size 8 cut to max_lines. It guesses
    from one font's measurements, then checks the real sizes from the guess up and down (labels and badges only: printed)."""
    sizes = list(range(int(max_h / 1.6), 8, -2))
    if sizes:
        top = sizes[0]
        near = min((s for s in list(_fonts) if 8 < s <= top), key=lambda s: top - s, default=top)   # (one already open, if any)
        ref = font(near, True)
        seen: dict = {}
        i = next((n for n, s in enumerate(sizes) if _fits(text, _Scaled(ref, s / near, seen), max_w, max_h, max_lines)[0]),
                 len(sizes) - 1)
        ok, lines = _fits(text, font(sizes[i], True), max_w, max_h, max_lines)
        if ok:
            while i > 0:                             # a bigger one fits too?
                bigger, more = _fits(text, font(sizes[i - 1], True), max_w, max_h, max_lines)
                if not bigger:
                    break
                i, lines = i - 1, more
            return lines, font(sizes[i], True)
        for s in sizes[i + 1:]:                      # the guess was too big: smaller ones, as before
            ok, lines = _fits(text, font(s, True), max_w, max_h, max_lines)
            if ok:
                return lines, font(s, True)
    f = font(8, True)
    return wrap(text, f, max_w)[:max_lines], f


def ellipsize(text: str, f: pygame.font.Font, max_w: float) -> str:
    if f.size(text)[0] <= max_w:
        return text
    while text and f.size(text + "...")[0] > max_w:
        text = text[:-1]
    return text.rstrip() + "..."


# -- labels -----------------------------------------------------------------

def _print(n: int) -> int:
    """A fixed size in a printed label (the title's shadow) at the size the carts are drawn now (n itself on the handheld)."""
    from . import scale
    return n if scale.ART == scale.OLD else max(1, round(n * base_h() / BASE_H))


def generated_label(title: str, short: str, w: int, h: int, hue: float | None = None) -> pygame.Surface:
    """A printed label: the title on a colour. `hue` (0-1) picks the colour (the studio's
    Label colour); by default it comes from the title."""
    if hue is None:
        seed = int(hashlib.md5(title.encode("utf-8")).hexdigest()[:8], 16)
        hue = (seed % 360) / 360
    surf = vgrad((w, h), hue_colour(hue, 0.50, 0.88), hue_colour(hue + 0.07, 0.72, 0.42))
    band = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.polygon(band, (255, 255, 255, 34),
                        [(0, h * 0.70), (w, h * 0.40), (w, h * 0.54), (0, h * 0.84)])
    pygame.draw.circle(band, (255, 255, 255, 22), (int(w * 0.85), int(h * 0.15)), int(h * 0.32))
    surf.blit(band, (0, 0))

    lines, f = fit_text(title, w * 0.86, h * 0.60)
    line_h = f.get_linesize()
    y = h * 0.42 - len(lines) * line_h / 2
    for line in lines:
        img = f.render(line, True, (255, 255, 255))
        shadow = f.render(line, True, (0, 0, 0))
        shadow.set_alpha(110)
        x = (w - img.get_width()) / 2
        surf.blit(shadow, (x + _print(1), y + _print(2)))
        surf.blit(img, (x, y))
        y += line_h

    tf = font(max(8, h * 0.11), True)
    tag = tf.render(short, True, (255, 255, 255))
    pad = max(2, int(h * 0.025))
    box = pygame.Rect(int(w * 0.06), int(h - tag.get_height() - pad * 4),
                      tag.get_width() + pad * 4, tag.get_height() + pad * 2)
    pygame.draw.rect(surf, (0, 0, 0, 255), box, border_radius=pad * 2)
    surf.blit(tag, (box.x + pad * 2, box.y + pad))
    return surf


def disc_label(title: str, short: str, w: int, h: int, hue: float | None = None) -> pygame.Surface:
    """A printed label for a disc (owner, 2026-11-20: "can it be printed so the text is
    above the center?"): the title in the open space above the hub, the system tag below it.
    Sizes are in the label's own square; render_from_template shrinks the print to the face
    (RINGS / 0.497), so the visible ring here runs from 0.183 to 0.497 of the width."""
    if hue is None:
        seed = int(hashlib.md5(title.encode("utf-8")).hexdigest()[:8], 16)
        hue = (seed % 360) / 360
    surf = vgrad((w, h), hue_colour(hue, 0.50, 0.88), hue_colour(hue + 0.07, 0.72, 0.42))
    deco = pygame.Surface((w, h), pygame.SRCALPHA)
    cx, cy = w / 2, h / 2
    pygame.draw.circle(deco, (255, 255, 255, 40), (cx, cy), w * 0.47, max(1, int(w * 0.006)))
    pygame.draw.circle(deco, (255, 255, 255, 26), (cx, cy), w * 0.215, max(1, int(w * 0.004)))
    pygame.draw.polygon(deco, (255, 255, 255, 22),
                        [(0, h * 0.78), (w, h * 0.50), (w, h * 0.60), (0, h * 0.88)])
    surf.blit(deco, (0, 0))
    # title: above the hub, in the widest part of the space there
    lines, f = fit_text(title, w * 0.60, h * 0.19, max_lines=2)
    line_h = f.get_linesize()
    y = h * 0.205 - len(lines) * line_h / 2
    for line in lines:
        img = f.render(line, True, (255, 255, 255))
        shadow = f.render(line, True, (0, 0, 0))
        shadow.set_alpha(110)
        x = (w - img.get_width()) / 2
        surf.blit(shadow, (x + _print(1), y + _print(2)))
        surf.blit(img, (x, y))
        y += line_h
    # system tag: below the hub
    tf = font(max(8, h * 0.06), True)
    tag = tf.render(short, True, (255, 255, 255))
    pad = max(2, int(h * 0.014))
    box = pygame.Rect(0, 0, tag.get_width() + pad * 4, tag.get_height() + pad * 2)
    box.center = (int(cx), int(h * 0.80))
    pygame.draw.rect(surf, (0, 0, 0, 255), box, border_radius=pad * 2)
    surf.blit(tag, (box.x + pad * 2, box.y + pad))
    return surf


SLOW_LOAD_S = 1.0       # a picture that takes this long to load is named in cartshelf.log (image_label)


def image_label(path: Path, w: int, h: int, system_id: str = "",
                cart_label=None, small: bool = False, load=None) -> pygame.Surface | None:
    """Game art fitted into a w x h label (see label_fit.py). `cart_label` is given
    when the picture is a photo of the cart: where the label sits on it. `small`: above the handheld's size, no bigger than the picture has
    pixels for (the cart enlarges it when it is drawn): less disk and memory, the same look. `load`: instead of pygame.image.load (it is only read)."""
    from .label_fit import EXACT, Compose, Icon, Program, compose, fit, tall_on_disc
    load = load or pygame.image.load
    if isinstance(cart_label, Program):                  # the picture itself, not its Deck label
        try:
            raw = load(cart_label.raw)
            if not tall_on_disc(raw, w, h, cart_label):
                return fit(raw, w, h, system_id, cart_label)
            cart_label = EXACT
        except (pygame.error, OSError, ValueError) as exc:
            log.warning("program picture %s unreadable: %s", cart_label.raw, exc)
            cart_label = EXACT
    try:
        began = time.perf_counter()
        img = load(str(path))
        logo = load(cart_label.logo) if isinstance(cart_label, Compose) else None
    except (pygame.error, OSError, FileNotFoundError) as exc:
        log.warning("label %s unreadable: %s", path, exc)
        return None
    took = time.perf_counter() - began
    if took >= SLOW_LOAD_S:      # (SP 2026-12-03: one Cart Editor frame took 19 s in this load; which picture wasn't known)
        log.info("slow picture: %s, %dx%d, %.1f s to load", path, img.get_width(), img.get_height(), took)
    if img.get_width() == 0 or img.get_height() == 0:
        return None
    if logo is not None:   # "Logo on art": the logo over the hero (drawn once, then kept in the label cache)
        return compose(img, logo, w, h, cart_label.disc, cart_label.blur, system_id)
    if small and not isinstance(cart_label, Icon):       # (an icon fills only a part of its label)
        from . import scale
        k = min(w / img.get_width(), h / img.get_height())       # also one that is shown whole keeps every pixel it has
        if scale.ART != scale.OLD and k > 1:
            less = max(1 / k, .5)
            w, h = max(1, round(w * less)), max(1, round(h * less))
    return fit(img, w, h, system_id, cart_label)


# -- bodies -----------------------------------------------------------------

def _ridges(surf, rect, count, colour, vertical=False):
    x, y, w, h = rect
    dark, light = shade(colour, 0.72), shade(colour, 1.22)
    for i in range(count):
        if vertical:
            px = int(x + (i + 0.5) * w / count)
            pygame.draw.line(surf, dark, (px, y), (px, y + h), 2)
            pygame.draw.line(surf, light, (px + 2, y), (px + 2, y + h), 1)
        else:
            py = int(y + (i + 0.5) * h / count)
            pygame.draw.line(surf, dark, (x, py), (x + w, py), 2)
            pygame.draw.line(surf, light, (x, py + 2), (x + w, py + 2), 1)


def _mask(media: str, w: int, h: int) -> pygame.Surface:
    m = pygame.Surface((w, h), pygame.SRCALPHA)
    r = max(3, int(w * 0.045))
    if media == "n64":
        top_h, inset = int(h * 0.34), int(w * 0.05)
        pygame.draw.rect(m, WHITE, (0, 0, w, top_h), border_radius=r)
        pygame.draw.rect(m, WHITE, (inset, int(h * 0.2), w - 2 * inset, h - int(h * 0.2)),
                         border_radius=r)
    elif media == "snes":
        big = int(w * 0.16)
        pygame.draw.rect(m, WHITE, (0, 0, w, h), border_top_left_radius=big,
                         border_top_right_radius=big, border_bottom_left_radius=r,
                         border_bottom_right_radius=r)
    else:
        pygame.draw.rect(m, WHITE, (0, 0, w, h), border_radius=r)
    if media in ("gb", "gbc"):
        cut = int(w * 0.14)
        pygame.draw.polygon(m, CLEAR, [(w - cut, -1), (w + 1, -1), (w + 1, cut)])
    elif media == "nds":
        cut = int(w * 0.12)
        pygame.draw.polygon(m, CLEAR, [(-1, -1), (cut, -1), (-1, cut)])
    elif media == "gba":
        for fx in (0.2, 0.74):
            pygame.draw.rect(m, CLEAR, (int(w * fx), 0, int(w * 0.06), int(h * 0.05)))
    return m


def _details(media, surf, colour, w, h):
    if media == "nes":
        _ridges(surf, (int(w * .12), int(h * .74), int(w * .76), int(h * .2)), 6, colour)
        cx, y = w // 2, int(h * .66)
        pygame.draw.polygon(surf, shade(colour, .7),
                            [(cx - w * .05, y), (cx + w * .05, y), (cx, y + h * .04)])
    elif media == "snes":
        for x in (0.025, 0.905):
            pygame.draw.rect(surf, shade(colour, .8),
                             (int(w * x), int(h * .45), int(w * .07), int(h * .45)),
                             border_radius=int(w * .03))
    elif media == "md":
        _ridges(surf, (int(w * .08), int(h * .02), int(w * .84), int(h * .11)), 4, colour)
    elif media == "sms":
        _ridges(surf, (int(w * .1), int(h * .76), int(w * .8), int(h * .18)), 5, colour)
    elif media in ("gb", "gbc"):
        _ridges(surf, (int(w * .08), int(h * .05), int(w * .66), int(h * .1)), 4, colour)
        cx, y = w // 2, int(h * .82)
        pygame.draw.polygon(surf, shade(colour, .74),
                            [(cx - w * .06, y), (cx + w * .06, y), (cx, y + h * .06)])
    elif media == "n64":
        _ridges(surf, (int(w * .1), int(h * .05), int(w * .8), int(h * .14)), 5, colour)
    elif media == "nds":
        _ridges(surf, (int(w * .24), int(h * .05), int(w * .62), int(h * .12)), 4, colour)
    elif media == "pico8":
        for i in range(4):
            pygame.draw.rect(surf, shade(colour, .6),
                             (int(w * (.22 + i * .15)), int(h * .82), int(w * .09), int(h * .1)))
    elif media == "disc":
        pygame.draw.rect(surf, (18, 18, 22), (0, 0, int(w * .09), h))
        _ridges(surf, (int(w * .01), int(h * .1), int(w * .07), int(h * .8)), 3,
                (40, 40, 46), vertical=True)
    elif media == "port":
        pygame.draw.rect(surf, shade(colour, 1.4), (0, 0, int(w * .08), h))


# -- cart pictures ------------------------------------------------------------
# tools/import_carts.py saves <shape>.png plus carts.json ({shape: {"label": [x, y, w, h]
# as fractions, "mode": "rect" | "light" | "ring"}}) in assets/carts/ (or <data_dir>/carts/).

_cart_dirs = [PROJECT_ROOT / "assets" / "carts"]      # (BUILT_IN_CARTS, below)
_templates: dict = {}
_sizes: dict = {}      # media -> (w, h) of its cart picture read from the PNG's header, or None: no picture (picture_size)
# Each cart folder listed once, and each file's stat read once, until the folders change (owner 2026-12-03, SP perf.log after a game:
# a stat per shape per folder, cold, took 1.3 s of one frame on a shape-shuffled shelf)
_listed: dict = {}     # folder -> {lower-case name: name} of its files
_stats: dict = {}      # path -> (size, mtime_ns), or None: not there


def set_cart_dirs(dirs) -> None:
    """Folders to look for cart pictures in, first match wins."""
    global _cart_dirs
    _cart_dirs = [Path(d) for d in dirs]
    _templates.clear()
    _overs.clear()
    _sizes.clear()
    _template_scaled.clear()
    _standins.clear()
    _listed.clear()
    _stats.clear()
    _spec_files.clear()


def _in_folder(folder: Path, name: str) -> Path | None:
    """`folder / name` when that file is there (any case, as on the card's exFAT), from one listing of the folder."""
    names = _listed.get(folder)
    if names is None:
        try:
            with os.scandir(folder) as it:
                names = {e.name.lower(): e.name for e in it if e.is_file()}
        except OSError:
            names = {}
        _listed[folder] = names
    real = names.get(name.lower())
    return folder / real if real else None


def _stat(path: Path):
    if path not in _stats:
        try:
            st = path.stat()
            _stats[path] = (st.st_size, st.st_mtime_ns)
        except OSError:
            _stats[path] = None
    return _stats[path]


# -- stand-in carts (2026-11-22) ------------------------------------------------------------
# The plain cart shown until a game's own picture is ready. Drawing one is ~12 ms on the PC and
# ~100 ms on the RG SP (perf.log: 56-114 ms "still" frames on the Systems page), and
# ArtCache.clear() (before every game) used to throw them away. Now each is drawn once: kept here
# across clear() as a plain 32-bit copy (never converted for a screen, so nothing stale after a
# game; the black-background fix), and on disk (<data_dir>/cache/standins) so a fresh start loads
# it. The key covers everything the drawing depends on; bump STANDIN_VERSION when
# render_from_template / render_media change how a blank cart looks.
STANDIN_VERSION = 1
_standins: dict = {}


def _standin_key(media: str, short: str, height: int) -> str:
    parts = [str(STANDIN_VERSION), media, short, str(height), "|".join(str(d) for d in _cart_dirs)]
    for folder in _cart_dirs:
        for name in (f"{media}.png", "carts.json"):
            st = _stat(folder / name)
            parts.append(f"{folder / name}:{st[0]}:{st[1]}" if st else f"{folder / name}:-")
    return hashlib.md5("|".join(parts).encode("utf-8")).hexdigest()[:16]


_FETCH_LOCK = threading.Lock()
_FETCHING: dict = {}       # path -> when its background read started
_FETCHED: dict = {}        # path -> when its last background read ended (a cloud that didn't answer: not again for RETRY_S)
RETRY_S = 30.0


def later(path, done=None) -> bool:
    """A picture that is only in the cloud (library.cloud_only), wanted on the main thread: a background thread reads it now (Windows
    downloads it), and the caller draws without it this time (manager, 2026-11-25: the user's own art may be fetched, but a frame never
    waits for a download). True = not here yet (don't cache the miss: ask again later); False = read it now (it is on the disk, or this
    is a loading thread). `done`: called on that thread once the read ended."""
    if threading.current_thread() is not threading.main_thread():
        return False
    from .library import cloud_only
    if not cloud_only(path):
        return False
    key = os.path.normcase(str(path))
    now = time.monotonic()
    with _FETCH_LOCK:
        if key in _FETCHING or now - _FETCHED.get(key, -RETRY_S) < RETRY_S:
            return True
        _FETCHING[key] = now
    threading.Thread(target=_fetch, args=(key, path, done), name="art-fetch", daemon=True).start()
    return True


def _fetch(key, path, done) -> None:
    try:
        with open(path, "rb") as f:
            while f.read(1 << 20):
                pass
    except OSError:
        pass
    finally:
        with _FETCH_LOCK:
            _FETCHING.pop(key, None)
            _FETCHED[key] = time.monotonic()
        if done is not None:
            try:
                done()
            except Exception:  # noqa: BLE001 - a callback never ends the thread with an error
                pass


def standin_ready(media: str, short: str, height: int | None = None, cache_dir: Path | None = None) -> bool:
    """That stand-in comes from memory or disk (no drawing): a stat at most."""
    height = base_h(media) if height is None else height
    if (media, short, height) in _standins:
        return True
    if not cache_dir:
        return False
    path = Path(cache_dir) / f"{media}-{short}-{_standin_key(media, short, height)}.rsc"
    try:
        return path.is_file()
    except OSError:
        return False


SLOT_FITS = 8   # default carts fitted into new slot sizes per frame on a mixed shelf (a screen's worth; one resize each: 0.04-0.5 ms on the PC,
                # est. 1-10 ms on the SP); past that: empty, the cart a frame later


def fit_into(base: pygame.Surface, w: int, q: int, dim: bool) -> pygame.Surface:
    """`base` scaled to fit a w x q slot (its own proportions), centred, standing on the slot's bottom; the rest clear."""
    k = min(w / base.get_width(), q / base.get_height())
    size = (max(1, round(base.get_width() * k)), max(1, round(base.get_height() * k)))
    small = pygame.transform.smoothscale(base, size)
    if dim:
        small.fill((150, 150, 158), special_flags=pygame.BLEND_RGB_MULT)
    surf = pygame.Surface((w, q), pygame.SRCALPHA)
    surf.blit(small, ((w - size[0]) // 2, q - size[1]))
    return surf


def standin(media: str, short: str, height: int | None = None, cache_dir: Path | None = None) -> pygame.Surface:
    """The blank stand-in cart for a shape: from memory, else from disk, else drawn (and saved).
    A plain SRCALPHA surface: callers scale / convert copies of it, never draw on it."""
    height = base_h(media) if height is None else height
    mem = (media, short, height)
    surf = _standins.get(mem)
    if surf is not None:
        return surf
    key = _standin_key(media, short, height)
    # raw RGBA like the label cache (ArtCache._read_raw): a PNG took as long to decode as to draw
    path = Path(cache_dir) / f"{media}-{short}-{key}.rsc" if cache_dir else None
    if path is not None:
        try:
            if path.is_file():
                surf = ArtCache._read_raw(path)
        except (OSError, ValueError, struct.error, pygame.error):
            surf = None
    if surf is None:
        drawn = render_media(media, None, "", short, height)
        surf = pygame.Surface(drawn.get_size(), pygame.SRCALPHA)
        surf.blit(drawn, (0, 0))
        if path is not None:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                ArtCache._write_raw(surf, path)
            except (OSError, pygame.error) as exc:
                log.warning("stand-in cart not cached: %s", exc)
    _standins[mem] = surf
    return surf


BUILT_IN_CARTS = PROJECT_ROOT / "assets" / "carts"


_spec_files: dict = {}   # folder -> its carts.json, read once (until set_cart_dirs, like _listed / _stats)


def _specs(folder: Path) -> dict:
    """A folder's carts.json ({shape: {"label": [...], "mode": ...}}), or {} when it is missing or unreadable. Read once:
    SP 4 2026-12-19, every cart_spec read the file again, a 156 ms still frame (_prefetch_build) at start-up."""
    key = str(folder)
    got = _spec_files.get(key)
    if got is None:
        got = _spec_files[key] = _read_specs(folder)
    return got


def _read_specs(folder: Path) -> dict:
    import json
    try:
        specs = json.loads((Path(folder) / "carts.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return specs if isinstance(specs, dict) else {}


def warm_specs() -> threading.Thread:
    """Every cart folder's carts.json read on a thread (start-up), so the first carts drawn don't read it."""
    dirs = _cart_dirs
    folders = list(dirs) + [BUILT_IN_CARTS]

    def run():
        for folder in folders:
            if str(folder) not in _spec_files:
                got = _read_specs(folder)
                if _cart_dirs is dirs:         # (other folders since: set_cart_dirs cleared the cache, leave it)
                    _spec_files.setdefault(str(folder), got)
    t = threading.Thread(target=run, name="cart-specs", daemon=True)
    t.start()
    return t


def cart_spec(folder: Path, media: str):
    """The label area for `media` in `folder`: its own carts.json entry, else (a user's folder of photos, Interface > Cart
    pictures > Your own pictures, owner 2026-11-28: "a user only drops <media>.png in") the built-in template's for that
    shape. None when neither has one."""
    spec = _specs(folder).get(media)
    if not (isinstance(spec, dict) and spec.get("label")) and Path(folder) != BUILT_IN_CARTS:
        spec = _specs(BUILT_IN_CARTS).get(media)
    if not (isinstance(spec, dict) and spec.get("label")):
        return None
    return spec


def own_shapes(folder: Path) -> list:
    """The shapes a folder of the user's own cart pictures covers: <shape>.png with a label area (its carts.json or the
    built-in one), sorted. Bad names are left out; the pictures themselves are read only when drawn."""
    from . import safe_fs
    return sorted(p.stem for p in safe_fs.listdir(Path(folder))
                  if p.suffix.lower() == ".png" and p.is_file() and cart_spec(folder, p.stem))


def _candidates(media: str):
    """(path, spec) of each folder's picture for `media` that has a usable label area, in the order template() tries them."""
    for folder in _cart_dirs:
        path = _in_folder(folder, f"{media}.png")
        if path is None:
            continue
        spec = cart_spec(folder, media)
        if not spec:
            continue
        yield path, spec


PNG_HEAD = bytes((137, 80, 78, 71, 13, 10, 26, 10))


def png_size(path) -> tuple | None:
    """(width, height) from a PNG's header (its first 24 bytes), without decoding the picture; None when it isn't a PNG."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != PNG_HEAD or head[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return (w, h) if w and h else None


def picture_size(media: str) -> tuple | None:
    """The size of the cart picture template() would draw for `media`, or None to draw the cart. A loaded picture's own size;
    else read from the PNG's header of the same file: a shelf of mixed shapes reads every shape's aspect for its spacing, and
    loading every picture for that cost 44 ms of the first frame on the PC (24 shapes, SP Shuffle bench 2026-12-02)."""
    if media in _templates:
        t = _templates[media]
        return t[0].get_size() if t else None
    if media in _sizes:
        return _sizes[media]
    found = None
    for path, spec in _candidates(media):
        try:
            if len(tuple(float(v) for v in spec["label"])) != 4:
                continue
        except (ValueError, TypeError, KeyError):
            continue
        found = png_size(path)
        if found:
            break
    _sizes[media] = found
    return found


def label_box(fx: float, fy: float, fw: float, fh: float, w: int, h: int) -> pygame.Rect:
    """The label's rectangle on a w x h cart: every pixel the window touches, even in part (owner 2026-12-21: a light line
    showed along the right and bottom of dark art). Cutting x, y, width and height down each (int) put the label up to
    2 px short on the right and bottom, so the shell's plastic / light frame showed there and nowhere else; the shell's
    own edge pixel is half plastic, so the label covers it on all four sides alike."""
    x0, y0 = math.floor(fx * w + 1e-6), math.floor(fy * h + 1e-6)
    x1, y1 = math.ceil((fx + fw) * w - 1e-6), math.ceil((fy + fh) * h - 1e-6)
    return pygame.Rect(x0, y0, max(1, x1 - x0), max(1, y1 - y0))


def template(media: str):
    """(picture, label fractions, mode) for a cart picture, or None to draw the cart."""
    if media in _templates:
        return _templates[media]
    found = None
    for path, spec in _candidates(media):
        try:
            label = tuple(float(v) for v in spec["label"])
            if len(label) != 4:
                raise ValueError(f"label {label}")
            img = pygame.image.load(str(path))
            if pygame.display.get_surface():
                img = img.convert_alpha()
            found = (img, label, spec.get("mode", "rect"))
            break
        except (OSError, ValueError, TypeError, KeyError, pygame.error) as exc:   # a bad picture: the next folder's (quietly)
            log.warning("cart picture %s unusable: %s", path, exc)
    _templates[media] = found
    return found


def media_aspect(media: str) -> float:
    size = picture_size(media)            # (no picture loaded for it: SP Shuffle bench 2026-12-02)
    if size:
        return size[0] / size[1]
    return MEDIA.get(media, MEDIA["port"])[0]


def _light_mask(img: pygame.Surface, rect: pygame.Rect) -> pygame.Surface:
    """White where the picture is light (a disc's printable face), clear elsewhere."""
    mask = pygame.Surface(rect.size, pygame.SRCALPHA)
    for y in range(rect.h):
        for x in range(rect.w):
            c = img.get_at((rect.x + x, rect.y + y))
            if c.a > 200 and c.r + c.g + c.b > 600:
                mask.set_at((x, y), (255, 255, 255, 255))
    return mask


_masks: dict = {}


# A disc's centre hole, as a fraction of the picture's width, cut out so the desk shows
# through (owner's request, 2026-11-19). 2026-11-20: new AI-made disc (assets/carts/
# disc.png, 512 px square): hole radius 30 px; the printable face is the ring between
# the hub (86 px) and the silver rim (234 px), label mode "ring".
# 2026-12-19 (owner): PS1, Wii (dvd) and GameCube share one real-disc look, his blank printable disc cleaned up: a
# plain white hub with one stacking ring, the print almost to the edge, a thin silver rim (assets/shells/*.json).
REAL_DISC_HOLE, REAL_DISC_RING = 7.3 / 120, (16.5 / 120, 0.486)
HOLES = {"disc": REAL_DISC_HOLE, "cd": 30 / 512, "dvd": REAL_DISC_HOLE, "gcdisc": REAL_DISC_HOLE}
RINGS = {"disc": REAL_DISC_RING, "cd": (80 / 512, 248 / 512),          # cd: full-face print
         "dvd": REAL_DISC_RING, "gcdisc": REAL_DISC_RING}

# Shapes drawn smaller than the rest on the shelf, true to life (owner's pick, 2026-11-22): the GameCube's
# 8 cm mini-disc next to 12 cm discs. Every other shape (all of the handheld's) is 1.0. Used by ui.box_height.
SHELF_SCALE = {"gcdisc": 0.67, "plain": 0.72}        # plain: as on the owner's picture
# Real outer sizes in mm (width, height), for shelves that MIX shapes (owner's pick, 2026-11-23: "the compromise").
# Sources: Wikipedia's Compact disc, Nintendo optical discs, Nintendo Game Card, N64 / SNES / NES / Game Boy Game Pak
# pages, retrocmp.de (floppy); details in the cart session's mixed-shelf-scale-sizes note.
REAL_MM = {
    "disc": (120, 120), "cd": (120, 120), "dvd": (120, 120), "gcdisc": (80, 80),
    "nes": (120, 133), "snes": (136, 88), "sfc": (127, 86), "n64": (116, 76.6),
    "gb": (57, 65.5), "gbc": (57, 65.5), "gba": (57, 35),
    "nds": (33, 35), "n3dscard": (33, 35), "switchcard": (21, 31), "floppy": (133, 133),
    "md": (109, 72), "sms": (108, 69), "hucard": (53, 84), "umd": (65, 64),        # UNSURE_MM
    "pico8": (51, 65), "port": (80, 120), "stream": (75, 120), "plain": (80, 80),    # OWN_MM
    "pcb": (170, 120),       # OWN_MM: a real board is ~240 mm wide, far beyond every cart; this keeps it beside the big carts
    "atari": (80, 104),      # UNSURE_MM: as drawn (assets/shells/atari.json)
    "s32x": (109, 80),         # UNSURE_MM: as drawn (assets/shells/s32x.json)
    "ngpc": (44, 54),           # UNSURE_MM: as drawn (assets/shells/ngpc.json)
    "lynx": (56, 40),           # UNSURE_MM: as drawn (assets/shells/lynx.json)
    "wsc": (66.5, 42),          # UNSURE_MM: as drawn (assets/shells/wsc.json)
    "vb": (75.8, 73),           # UNSURE_MM: as drawn (assets/shells/vb.json)
    "neogeo": (164, 126),    # OWN_MM: the arcade board's area, as on the owner's sheet (2026-11-30); a real one is a little bigger
}
UNSURE_MM = frozenset({"md", "sms", "hucard", "umd", "atari", "s32x", "ngpc", "lynx", "wsc", "vb"})        # no page we could read states the outer size
OWN_MM = frozenset({"pico8", "port", "stream", "plain", "pcb", "neogeo"})       # our own shapes: a chosen size
DISC_MM = 120        # drawn at the full height; everything else follows from it
REAL_FROM_MM = 80    # true scale from this size up; below it a gentler curve keeps small cards readable


_real_scales: dict = {}      # (media, drawn aspect) -> real_scale: asked for every cart of every frame


def real_scale(media: str) -> float:
    """What a shape's usual box height (ui.MAX_H, or less for one wider than ui.MAX_W; before SHELF_SCALE) is
    multiplied by on a shelf mixing shapes, so it is in proportion to a disc. Size = the square root of the area (our
    drawing keeps its own shape). Replaces SHELF_SCALE there; at most 1.0; 1.0 for a shape without a size here."""
    mm = REAL_MM.get(media)
    if mm is None:
        return 1.0
    aspect = media_aspect(media)          # a user's own cart picture changes it
    got = _real_scales.get((media, aspect))
    if got is not None:
        return got
    from .ui import MAX_H, MAX_W
    size = math.sqrt(mm[0] * mm[1])
    if size < REAL_FROM_MM:
        size = REAL_FROM_MM * math.sqrt(size / REAL_FROM_MM)
    usual = min(MAX_H, MAX_W / aspect)
    got = _real_scales[(media, aspect)] = min(1.0, size * MAX_H / DISC_MM / math.sqrt(aspect) / usual)
    return got
# round print inside a cart's window (mode "window"): (hub, print edge) as fractions of the window's
# width. PSP UMD (2026-11-22): the round disc scan shows through the shell's window
WINDOWS = {"umd": (0.15, 0.485)}


def _ring_mask(size, inner: float, outer: float) -> pygame.Surface:
    """White on the ring between inner and outer (fractions of the width), clear elsewhere.
    Drawn 4x and scaled down so both edges are smooth circles (owner, 2026-11-20: "clean the
    edges on the center circle and the outer circle too")."""
    w, h = size
    k = 4
    big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
    pygame.draw.circle(big, (255, 255, 255, 255), (w * k / 2, h * k / 2), outer * w * k)
    pygame.draw.circle(big, (0, 0, 0, 0), (w * k / 2, h * k / 2), inner * w * k)
    return pygame.transform.smoothscale(big, size)


DISC_EDGE = 0.494   # the disc's outer edge, as a share of its width


def _disc_mask(size, hole_r: float) -> pygame.Surface:
    """The disc's own shape: a smooth outer circle with a smooth see-through hole."""
    w, h = size
    k = 4
    big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
    pygame.draw.circle(big, (255, 255, 255, 255), (w * k / 2, h * k / 2), DISC_EDGE * w * k)
    if hole_r:
        pygame.draw.circle(big, (255, 255, 255, 0), (w * k / 2, h * k / 2), hole_r * k)
    return pygame.transform.smoothscale(big, size)


def _disc_lines(size, radii) -> pygame.Surface:
    """Thin shaded circles (light from the top left) for crisp edges: [(r px, darkness)]."""
    w, h = size
    k = 4
    big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
    for r, a in radii:
        pygame.draw.circle(big, (0, 0, 0, a), (w * k / 2, h * k / 2), r * k, max(1, int(1.3 * k * _thick(h))))
    return pygame.transform.smoothscale(big, size)


def shell_at(img: pygame.Surface, size) -> pygame.Surface:
    """A shell's picture at `size`. With scale.ART in two steps: up to 2 or 4 times that size, then down by exactly 2 or 4, where smoothscale
    loses no brightness (by any other amount it does: 147 became 144, and 253 of 255 solid)."""
    from . import scale
    w, h = size
    if scale.ART != scale.OLD and img.get_height() > h:
        k = 2
        while k < 4 and img.get_height() > h * k:
            k *= 2
        if img.get_height() <= h * k:
            img = pygame.transform.smoothscale(img, (w * k, h * k))
    return pygame.transform.smoothscale(img, size)


def blank_cart(media: str, height: int) -> tuple:
    """(the blank cart at this height, shared: only ever copied, never worked on; its label's place)."""
    img, (fx, fy, fw, fh), _ = template(media)
    h = int(height)
    w = int(round(h * img.get_width() / img.get_height()))
    # the blank cart at this size is the same for every game: smooth-resized once (2026-11-21;
    # it was redone for every cart built, a slow smooth resize each on the RG SP)
    tkey = (media, w, h)
    cached = _template_scaled.get(tkey)
    if cached is None:
        cached = _template_scaled[tkey] = shell_at(img, (w, h))
        while len(_template_scaled) > 24:
            _template_scaled.pop(next(iter(_template_scaled)))
    return cached, label_box(fx, fy, fw, fh, w, h)


def tinted_cart(media: str, height: int, rgb, finish: str, blank=None) -> pygame.Surface:
    """The blank cart in that plastic, shared by every game (a copy is drawn on). `blank`: blank_cart's, when this is not the main thread."""
    from . import shell_store
    from .shells import SHELLS, seed_of, tint, to_hex
    h = int(height)
    key = (media, h, to_hex(rgb), finish)

    def make():
        kept = shell_store.load(key)             # made before, kept on disk (owner's pick B, 2026-12-02)
        if kept is not None:
            return kept
        plain, rect = blank or blank_cart(media, h)
        surf = tint(plain.copy(), rgb, finish, rect, seed=seed_of(media), media=media)
        shell_store.save(key, surf)
        return surf
    return SHELLS.get(key, make)


_overs: dict = {}


def _over(media: str, w: int, h: int):
    """<media>.over.png beside the cart picture, at w x h (or None): the light on a lit cart's sticker
    (2026-12-19, 3D-looking carts). Read once per shape, scaled once per size."""
    key = (media, w, h)
    if key in _overs:
        return _overs[key]
    base = _overs.get(media, False)
    if base is False:
        base = None
        for path, _spec in _candidates(media):
            o = path.with_name(f"{media}.over.png")
            if o.is_file():
                try:
                    base = pygame.image.load(str(o))
                    if pygame.display.get_surface():
                        base = base.convert_alpha()
                except (OSError, pygame.error) as exc:
                    log.warning("sticker light %s unusable: %s", o, exc)
            break
        _overs[media] = base
    out = None if base is None else shell_at(base, (w, h))
    _overs[key] = out
    if len(_overs) > 40:
        for k in [k for k in _overs if isinstance(k, tuple)][:20]:
            _overs.pop(k, None)
    return out


def render_from_template(media, label, title, short, height, shell=None, label_hue_=None):
    img, (fx, fy, fw, fh), mode = template(media)
    h = int(height)
    w = int(round(h * img.get_width() / img.get_height()))
    rect = label_box(fx, fy, fw, fh, w, h)
    if shell and shell[0]:
        surf = tinted_cart(media, h, *shell).copy()
    else:
        surf = blank_cart(media, h)[0].copy()
    if label is None:
        maker = disc_label if media in RINGS or media in WINDOWS else generated_label
        label = maker(title, short, rect.w, rect.h, label_hue_)
    elif label.get_size() != rect.size:
        label = pygame.transform.smoothscale(label, rect.size)
    label = label.convert_alpha() if pygame.display.get_surface() else label.copy()
    if mode == "ring" and media in RINGS:  # printed on the disc's face, hub and rim stay
        # a round disc scan's print reaches ~0.497 of its width from the centre; the face ends
        # at the rim (RINGS outer): shrink the print to end there, so nothing is clipped
        # (owner, 2026-11-20: the rim hid the scan's edge)
        k = RINGS[media][1] / 0.497
        small = pygame.transform.smoothscale(label, (max(1, round(rect.w * k)), max(1, round(rect.h * k))))
        label = pygame.Surface(rect.size, pygame.SRCALPHA)
        label.blit(small, ((rect.w - small.get_width()) // 2, (rect.h - small.get_height()) // 2))
        key = (media, h, "ring")
        if key not in _masks:
            _masks[key] = _ring_mask(rect.size, *RINGS[media])
        label.blit(_masks[key], (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    elif mode == "window" and media in WINDOWS:   # a round print inside the window (PSP UMD)
        inner, outer = WINDOWS[media]
        k = outer / 0.497
        small = pygame.transform.smoothscale(label, (max(1, round(rect.w * k)), max(1, round(rect.h * k))))
        label = pygame.Surface(rect.size, pygame.SRCALPHA)
        label.blit(small, ((rect.w - small.get_width()) // 2, (rect.h - small.get_height()) // 2))
        key = (media, h, "window")
        if key not in _masks:
            _masks[key] = _ring_mask(rect.size, inner, outer)
        label.blit(_masks[key], (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    elif mode == "light":  # print only on the light face (keeps a disc's ring and logo band)
        key = (media, h)
        if key not in _masks:
            _masks[key] = _light_mask(surf, rect)
        label.blit(_masks[key], (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surf.blit(label, rect)
    hole = HOLES.get(media)
    if mode == "ring" and media in RINGS:   # clean circles: hub, print edge, rim, outer edge
        key = (media, h, "lines")
        if key not in _masks:
            inner, outer = RINGS[media]
            _masks[key] = _disc_lines((w, h), [(inner * w, 70), (outer * w, 45),
                                                (DISC_EDGE * w - 0.7 * _thick(h), 90),
                                                ((hole or 0) * w + 0.7 * _thick(h), 80)])
        surf.blit(_masks[key], (0, 0))
    if hole or (mode == "ring" and media in RINGS):  # see-through centre + smooth outer edge,
        key = (media, h, "shape")                      # cut after the label so art can't cover it
        if key not in _masks:
            _masks[key] = _disc_mask((w, h), (hole or 0) * w)
        surf.blit(_masks[key], (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    over = _over(media, w, h)
    if over is not None:            # the lit sticker (Shell Studio lit.py): gloss, edge shade, paper corners
        surf.blit(over, (0, 0))
        return surf
    # a hairline so the label reads as printed onto the cart
    edge = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(edge, (0, 0, 0, 55), edge.get_rect(), max(1, round(_thick(h))))
    if mode == "rect":
        surf.blit(edge, rect)
    return surf


PHOTO = "photo"   # cart_label value meaning "the whole cart, from a photo" (ArtCache._label)
PLAIN = "plain"   # the picture alone, without a cart
PRINTED = "printed"   # no picture: the title printed on the cart (ArtCache._job_args; only the label threads' jobs carry it)


def plain_source(game, path):
    """The picture of a program's plain icon."""
    return next((p for k, p in game.choices if k == "raw"), game.label or path)


def plain_picture(path: Path, w: int, h: int) -> pygame.Surface | None:
    """A program's icon (or the user's own picture) as large as it fits w x h, at its own shape, standing on the bottom edge."""
    try:
        img = pygame.image.load(str(path))
    except (pygame.error, OSError):
        return None
    if img.get_flags() & pygame.SRCALPHA:
        img = img.convert_alpha() if pygame.display.get_surface() else img
        box = img.get_bounding_rect(min_alpha=8)
        if box.w < 1 or box.h < 1:
            return None
        img = img.subsurface(box)
    else:
        flat = pygame.Surface(img.get_size(), pygame.SRCALPHA)
        flat.blit(img, (0, 0))
        img = flat
    k = min(w / img.get_width(), h / img.get_height())
    pic = shell_at(img, (max(1, round(img.get_width() * k)), max(1, round(img.get_height() * k))))
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(pic, ((w - pic.get_width()) // 2, h - pic.get_height()))
    return out


def whole_photo(path: Path, w: int, h: int) -> pygame.Surface | None:
    """A photo of the whole cart / disc (Skraper's "Support"), trimmed and fitted into a
    w x h box, standing on its bottom edge; None when it can't stand in for the cart (no
    see-through background: it would show its backdrop on the desk). 2026-11-20, owner:
    use Skraper's cart pictures instead of our drawn carts when there is one."""
    try:
        img = pygame.image.load(str(path))
    except (pygame.error, OSError):
        return None
    if not img.get_flags() & pygame.SRCALPHA:
        return None
    img = img.convert_alpha() if pygame.display.get_surface() else img
    iw, ih = img.get_size()
    corners = [img.get_at((x, y))[3] for x, y in ((0, 0), (iw - 1, 0), (0, ih - 1), (iw - 1, ih - 1))]
    if max(corners) > 40:
        return None
    box = img.get_bounding_rect(min_alpha=20)
    if box.w < 8 or box.h < 8:
        return None
    img = img.subsurface(box).copy()
    k = min(w / box.w, h / box.h)
    if _thick(h) > 1 and k > 1:                 # a small scan: at its own size (never below the handheld's), enlarged only when it is shown
        less = max(1 / k, BASE_H / h)
        w, h, k = max(1, round(w * less)), max(1, round(h * less)), k * less
    pic = pygame.transform.smoothscale(img, (max(1, int(box.w * k)), max(1, int(box.h * k))))
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(pic, ((w - pic.get_width()) // 2, h - pic.get_height()))
    return out


# Interface > Cart pictures (2026-11-20, owner): Skraper's photos of the real carts by
# default; off = CartShelf's own cart pictures for every game, with the label printed on.
CART_PHOTOS = {"on": True}


def use_cart_photos(on: bool) -> None:
    CART_PHOTOS["on"] = bool(on)


# The logo label (owner's pick B, 2026-12-19; logo_label.py): a game's logo over its blurred box art on EVERY cart, not
# only where the box art doesn't fit. ROM games only (a PC link game's hero / logo keep the shape rule). Set by the app
# from config logo_labels; off here so tools and tests draw as before.
LOGO_LABELS = {"on": False}


def use_logo_labels(on: bool) -> None:
    LOGO_LABELS["on"] = bool(on)


def present(path):
    """`path`, or the same picture with its other extension when `path` is gone: a download that replaced a .jpg with a .png
    removes the .jpg before the library has been rescanned (SP 6 t5, 2026-12-22: the cart was drawn as a plain printed one
    until then). Only looked at when `path` itself is missing."""
    from . import safe_fs
    if path is None or safe_fs.is_file(path):
        return path
    path = Path(path)
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        if ext != path.suffix.lower() and safe_fs.is_file(path.with_suffix(ext)):
            return path.with_suffix(ext)
    return path


def label_choice(theme, game):
    """(kind, path) of the picture this game's label uses, or ("text", None) for a printed
    label. The studio's choice (theme.cart_games[key]["label"]: a path, or "text") wins
    while that picture still exists; else the best one found."""
    own = ((theme.cart_games or {}).get(game.key, {}) if theme is not None else {})
    want = own.get("label")
    if want == "text":
        return ("text", None)
    if want and pick_applies(own, game, game.system.media):
        for kind, path in game.choices:
            if str(path) == want:
                if kind == SHAPE_CART:
                    if path == shape_cart(game):   # its real cart / disc for this shape, picked in the Editor
                        return real_choice(game)
                    continue
                if kind == "cart" and other_shape(game):
                    return without_photo(game, path)
                return ("compose", path) if kind == "hero" else (kind, path)   # "Logo on art" picked by its hero
    real = real_choice(game) if CART_PHOTOS["on"] else None
    if real is not None:                # shown as the shape of its real cart / disc picture (shapes.real_shape): that picture
        return real
    if any(k == "alt" for k, _ in game.choices) and (game.label_kind not in ("label", "cart") or game.label_kind == "cart" and other_shape(game)):
        from . import label_fill
        best = label_fill.label(game)   # Download art's own find for this shape, where there is no real scan
        if best is not None:
            return ("alt", best)
    for kind, path in game.choices:     # a picture of the whole cart wins (owner's wish)
        if kind == "cart" and other_shape(game):
            # ... of its own shape only: in another shape it would still be that cart. No other art: the cover of the
            # one picked for its own shape, if any
            return without_photo(game, next((p for k, p in game.choices if k == "cart" and str(p) == want), None), want=False)
        if kind == "cart" and CART_PHOTOS["on"]:
            return (kind, path)
    if not CART_PHOTOS["on"] and game.label_kind == "cart":
        # the game's best picture is a cart photo: use the next best (a label scan, box art)
        rest = [(k, p) for k, p in game.choices if k in PICTURE_KINDS and k != "cart"]
        return shape_pick(game, rest[0]) if rest else ("text", None)
    if game.label:
        return shape_pick(game, (game.label_kind, game.label))
    return ("text", None)


def other_shape(game) -> bool:
    """The game was given another cart shape (shapes.py: Ports, Steam ...)."""
    base = getattr(getattr(game, "system", None), "_base", None)
    return base is not None and base.media != game.system.media


def shape_cart(game, media: str | None = None):
    """The photo of the real cart for `media` (default: the shape the game is shown as now), only when that is another
    shape than its own: cartphotos/<system>/<id>/shape-<media>.png (library.py, owner 2026-12-07); else None."""
    system = getattr(game, "system", None)
    base = getattr(system, "_base", system)
    media = media or getattr(system, "media", None)
    if base is None or media is None or media == base.media:
        return None
    name = SHAPE_CART_PREFIX + media
    return next((p for k, p in game.choices if k == SHAPE_CART and p is not None and Path(p).stem.casefold() == name), None)


def real_choice(game, media: str | None = None):
    """(kind, path) of shape_cart drawn exactly as that console's own shelf draws its Skraper picture, or None: on a cart
    shape ("cart") the photo IS the cart, as the N64 shelf shows media/cartphotos (whole when its corners are see-through,
    else its label cut onto our cart: ArtCache._base); on a disc shape the same: a round disc scan with see-through
    corners is the disc, whole (owner 2026-12-18), else it is printed on our drawn disc."""
    path = shape_cart(game, media)
    if path is None:
        return None
    # 2026-12-18, owner (SP photo of the Galaxy port): a real disc scan is shown WHOLE, its own silver hub and rim, as
    # the scan is; printed on our drawn disc it got a big drawn hub and a rim in the Ports cart colour (pink/purple).
    # "cart" = the photo is the disc (whole_photo: see-through corners), else it is still cut onto our disc.
    return ("cart", path)


def without_photo(game, photo=None, want=True):
    """(kind, path) of the label on another shape for a game with a whole-cart picture (owner's bug report 2026-11-23:
    "the cart shape picker doesn't seem to work on my SP's ports shelf": the Deck picture stayed): its other pictures
    as ever, else its logo over its hero art ("Logo on art", owner's pick 2026-11-23), else ("cover", the cart picture:
    only the cover in its window), else a printed label. `photo`: the cart picture picked in the Editor; `want`: picked
    for this very shape, so its cover comes before everything else."""
    if photo is None or not want:
        rest = [(k, p) for k, p in game.choices if k in PICTURE_KINDS and k not in ("cart", "square")]
        if rest:
            return shape_pick(game, rest[0])
        hero = next((p for k, p in game.choices if k == "hero"), None)
        if hero is not None and any(k == "logoart" for k, _ in game.choices):
            return ("compose", hero)
        rest = [(k, p) for k, p in game.choices if k == "square"]      # (as before: a square picture comes after it)
        if rest:
            return rest[0]
    for kind, path in game.choices:
        if kind == "cart" and (photo is None or path == photo):
            size = shapes.picture_size(path)
            if size and abs(size[0] / size[1] - 2 / 3) < 0.02:      # a Deck-style cart picture: its window is known
                return ("cover", path)
    return ("text", None)


def pick_applies(own: dict, game, media: str) -> bool:
    """Whether the Cart Editor's picked picture (own["label"]) is used on `media` (owner's bug report 2026-11-22: a
    cover picked for a Steam game's own cart still showed, narrow and blurred, after the game moved to a disc, so
    "Logo on art" never came). A picture pick belongs to the shape it was made on (own["label_shape"]; older picks:
    the game's own shelf shape); on any other shape the automatic choice is used. The printed label and "Logo on art"
    fit every shape, so those picks always apply."""
    want = own.get("label")
    if not want or want == "text":
        return True
    if any(k == "hero" and str(p) == want for k, p in game.choices):
        return True
    from . import shapes
    made_on = own.get("label_shape") or shapes.base_of(game.system).media
    return made_on == media


EXTRA_KINDS = ("shape", "square", "hero", "logoart")   # the Scrape Helper's / Steam's extra art (library.py)
DISC_MEDIA = ("disc", "cd", "dvd", "gcdisc", "umd")   # compose puts the logo in the band above the hole


def shape_pick(game, choice, media: str | None = None):
    """Art for every label shape (owner, 2026-11-22). For a default box-art label on `media` (default: the game's
    own cart), in this order:
      1. a picture within label_fit.SAFE_CROP_RATIO (1.1x) of the label: the default first, else the closest;
      2. a picture within MAX_CROP_RATIO (1.3x) whose logo box (logo.json) a crop keeps whole;
      3. ("compose", hero): the game's logo drawn over its hero art (both needed);
      4. a "square" picture within 1.1x (the helper checked it has the title);
      5. the closest picture, fitted as today (the rest whole on a blurred copy).
    Games without extra art (the handheld) return `choice` untouched, at no cost."""
    from . import label_fit, shapes
    kind, path = choice
    if kind not in ("art", "shape") or not any(k in EXTRA_KINDS for k, _ in game.choices):
        return choice
    if LOGO_LABELS["on"] and not getattr(game, "uri", ""):
        hero = next((p for k, p in game.choices if k == "hero"), None)
        if hero is not None and any(k == "logoart" for k, _ in game.choices):
            return ("compose", hero)
    lw, lh = label_size(media or game.system.media, BASE_H)      # (only its shape counts: the same picture at every Games size)
    want = lw / lh
    cands = [choice] + [(k, p) for k, p in game.choices if k in ("art", "shape") and (k, p) != choice]
    scored = []
    for i, c in enumerate(cands):
        size = shapes.picture_size(c[1])
        if size:
            scored.append((label_fit.mismatch(size, want), i, c))
    scored.sort()
    if scored and scored[0][0] <= label_fit.SAFE_CROP_RATIO:
        own = next((s for s in scored if s[2] == choice), None)
        return choice if own and own[0] <= label_fit.SAFE_CROP_RATIO else scored[0][2]
    for off, _, c in scored:
        if off <= label_fit.MAX_CROP_RATIO and logo_box(game, c[1], want):
            return c
    hero = next((p for k, p in game.choices if k == "hero"   # the logo label's box art only while Logo labels is on
                 and (LOGO_LABELS["on"] or Path(p).stem.casefold() != logo_label.HERO)), None)
    if hero is not None and any(k == "logoart" for k, _ in game.choices):
        return ("compose", hero)
    for k, p in game.choices:
        size = shapes.picture_size(p) if k == "square" else None
        if size and label_fit.mismatch(size, want) <= label_fit.SAFE_CROP_RATIO:
            return ("square", p)
    return scored[0][2] if scored else choice


def program_picture(game, path):
    """The picture itself of a program's own one (pc/custom.games), when `path` is its Deck label."""
    if not str(getattr(getattr(game, "system", None), "id", "")).startswith("user-"):
        return None
    choices = game.__dict__.get("_choices0", game.choices)
    return next((p for k, p in choices if k == "raw"), None) if any(k == "alt" and p == path for k, p in choices) else None


def fit_spec(game, kind: str, path, media: str):
    """label_fit's cart_label for this game's `kind` picture on `media` (not for "cart" photos: ArtCache._label_args
    and the Cart Editor handle those)."""
    from . import label_fit
    if kind == "label":   # a scan of the real label: whole, at its own shape
        return label_fit.WHOLE
    if kind == "alt":     # alt art, already cut to this label's shape on the PC; a program's own picture (PC): the Deck's label
        raw = program_picture(game, path) if media != "port" else None
        if raw is None:
            return label_fit.EXACT
        ring = WINDOWS.get(media) or RINGS.get(media)
        return label_fit.Program(raw, label_size(media, BASE_H)[0], [v * 0.497 / ring[1] for v in ring] if ring else None)
    if kind == "icon":    # a program's icon (PC, pc/custom.py): whole on any shape, on a disc above the hub
        ring = WINDOWS.get(media) or RINGS.get(media)
        return label_fit.Icon([v * 0.497 / ring[1] for v in ring] if ring else None)   # render_from_template shrinks it
    if kind == "cover":   # a whole-cart picture on another shape: the cover in its window
        return label_fit.PORT_COVER
    if kind == "compose":
        logo = next((p for k, p in game.choices if k == "logoart"), None)
        blur = Path(path).stem.casefold() == "herobox" if path else False      # the logo label (logo_label.py)
        return label_fit.Compose(logo, media in DISC_MEDIA, blur) if logo is not None else None
    if kind in ("art", "shape"):   # the Scrape Helper found the logo: crop around it (never cut it off)
        lw, lh = label_size(media, BASE_H)
        return logo_box(game, path, lw / lh)
    return None


_logos: dict = {}


def logo_box(game, path, want: float | None = None):
    """The Scrape Helper's logo box for `path` (label_fit.LogoBox), or None: only when this game has a logo.json, it was
    made for this very picture (same file name and size: a re-scrape or an Editor pick makes it stale) and, given the
    label shape `want`, a crop of at most label_fit.MAX_CROP_RATIO can keep it whole."""
    import json
    from . import label_fit, shapes
    logo = next((p for k, p in game.choices if k == "logo" and p), None)
    if logo is None or path is None:
        return None
    try:
        st = os.stat(logo)
        key = (str(logo), st.st_mtime_ns)
        data = _logos.get(key)
        if data is None:
            with open(logo, encoding="utf-8") as f:
                data = _logos[key] = json.load(f)
        src, size, box = data.get("src"), data.get("size"), data.get("box")
        if not (isinstance(src, str) and src.casefold() == Path(path).name.casefold()
                and list(size or ()) == list(shapes.picture_size(path) or ()) and len(box or ()) == 4):
            return None
        box = label_fit.LogoBox(box)
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if want is not None:
        if label_fit.mismatch(size, want) > label_fit.MAX_CROP_RATIO                 or label_fit.logo_window(size, want, box) is None:
            return None
    return box


def label_hue(theme, game):
    """The studio's colour for a printed label (0-1), or None for the default."""
    own = ((theme.cart_games or {}).get(game.key, {}) if theme is not None else {})
    value = own.get("label_hue")
    return None if value is None else float(value)


def render_media(media: str, label: pygame.Surface | None, title: str, short: str,
                 height: int | None = None, shell=None, label_hue_: float | None = None) -> pygame.Surface:
    """`shell`: (rgb, finish) to tint the cart with, or None for its own colours."""
    height = base_h(media) if height is None else height
    if template(media):
        return render_from_template(media, label, title, short, height, shell, label_hue_)
    aspect, lrect, colour = MEDIA.get(media, MEDIA["port"])
    h = int(height)
    w = int(round(h * aspect))
    mask = _mask(media, w, h)
    surf = vgrad((w, h), shade(colour, 1.16), shade(colour, 0.80))
    surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    _details(media, surf, colour, w, h)

    lx, ly, lw, lh = label_box(*lrect, w, h)
    if shell and shell[0]:
        from .shells import seed_of, tint
        surf = tint(surf, shell[0], shell[1], pygame.Rect(lx, ly, lw, lh), seed=seed_of(media), media=media)
    if label is None:
        label = generated_label(title, short, lw, lh)
    elif label.get_size() != (lw, lh):
        label = pygame.transform.smoothscale(label, (lw, lh))
    frame = max(2, h // 90)
    pygame.draw.rect(surf, shade(colour, 0.55),
                     (lx - frame, ly - frame, lw + 2 * frame, lh + 2 * frame),
                     border_radius=frame)
    surf.blit(label, (lx, ly))

    if media in ("disc", "cd", "port", "gbc", "pico8"):
        gloss = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.polygon(gloss, (255, 255, 255, 30),
                            [(0, 0), (w * .62, 0), (w * .22, h), (0, h)])
        gloss.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surf.blit(gloss, (0, 0))

    # top highlight and outline
    pygame.draw.line(surf, shade(colour, 1.45), (int(w * .06), 2), (int(w * .9), 2), 1)
    outline = pygame.mask.from_surface(mask).outline()
    if len(outline) > 2:
        pygame.draw.lines(surf, shade(colour, 0.5), True, outline, 2)
    return surf


def media_size(media: str, height: float) -> tuple:
    return int(round(height * media_aspect(media))), int(height)


def label_size(media: str, height: int | None = None) -> tuple:
    height = base_h(media) if height is None else height
    t = template(media)
    lrect = t[1] if t else MEDIA.get(media, MEDIA["port"])[1]
    w = round(height * media_aspect(media))
    return label_box(*lrect, w, int(height)).size


COLD = "art-cold"    # beside the label folder: the empty folders of a cold test (ArtCache.cold)
SCROLL_S = 0.15   # the shelf counts as scrolling this long after its last moving frame
TAKE_MAX = 3      # carts finished by the label threads taken over per frame (a texture upload each on the GPU path)
AHEAD_MAX = 24    # finished carts waiting to be taken, at most (~0.7 MB each on the handheld)
AHEAD = [os.environ.get("CARTSHELF_ART_AHEAD") != "0"]    # art made ahead while the shelf scrolls (2026-12-22). False = about as before it,
#                                                          for an A/B in one run (remote `art ahead 0|1`; the variable: from the start)
ASK_MAX = 4       # labels asked for at once while the shelf rests


def _at_rest(surf: pygame.Surface, q: int, dim: bool) -> pygame.Surface:
    """A cart at one of its resting sizes, `q` px tall, darkened as a neighbour. Also called on the label threads."""
    out = pygame.transform.smoothscale(surf, (max(1, round(surf.get_width() * q / surf.get_height())), q))
    if dim:
        out.fill((150, 150, 158), special_flags=pygame.BLEND_RGB_MULT)
    return fast(out)


class LabelLoader:
    """One background thread that reads and fits labels for carts that are about to
    come on screen (2026-11-19: on the RG SP doing this between frames could hold up a
    button press by ~100 ms). It only touches plain surfaces and files, never the
    screen; the main thread draws the cart around the finished label."""

    def __init__(self, work):
        self.work = work                 # args -> label surface (ArtCache._label)
        self.jobs: deque = deque()
        self.done: dict = {}
        self.busy: set = set()
        self.lock = threading.Lock()
        self.wake = threading.Condition(self.lock)
        self.thread = None
        self.after: dict = {}            # args -> what to do with the label before it is handed over (sticker_place.ahead)
        self.running = 0                 # jobs being done right now (stop waits for them)
        self.closed = False              # stopped: no new jobs
        self.most = 2                    # threads (workers)

    def request(self, args, urgent: bool = False) -> None:
        """Queue a label. `urgent` (the selected cart) goes to the front."""
        with self.lock:
            if self.closed or args in self.done:
                return
            if args in self.busy:
                if urgent and args in self.jobs:   # already waiting: move it up
                    self.jobs.remove(args)
                    self.jobs.appendleft(args)
                return
            self.busy.add(args)
            if urgent:
                self.jobs.appendleft(args)
            else:
                self.jobs.append(args)
            self.wake.notify()
        if self.thread is None:   # two workers: the RG SP has four cores (2026-11-20)
            self.thread = []
            self.workers(self.most)

    def workers(self, n: int) -> None:
        """How many threads: a third one behind the loading screen (preload.py), where nothing else needs the core. It ends afterwards."""
        with self.lock:
            self.most = n
            if self.thread is None or self.closed:
                return                       # (they start with the first label)
            del self.thread[n:]
            new = [threading.Thread(target=self._run, args=(i,), name=f"labels-{i}", daemon=True) for i in range(len(self.thread), n)]
            self.thread += new
            self.wake.notify_all()
        for t in new:
            t.start()

    def only(self, wanted: list) -> None:
        """While the shelf scrolls: the waiting labels in this order, and those not in `wanted` dropped (their carts have scrolled
        past; they are asked for again when they come back). Without it the carts now on the screen waited behind every one gone by."""
        rank = {args: n for n, args in enumerate(wanted)}
        with self.lock:
            for args in [a for a in self.jobs if a not in rank]:
                self.busy.discard(args)
                self.after.pop(args, None)
            self.jobs = deque(sorted((a for a in self.jobs if a in rank), key=rank.__getitem__))

    def pending(self) -> bool:
        return bool(self.busy)

    def has(self, args) -> bool:
        with self.lock:
            return args in self.done

    def take(self, args):
        """(True, label) if the thread finished this one, else (False, None)."""
        with self.lock:
            if args in self.done:
                return True, self.done.pop(args)
        return False, None

    def put_back(self, args, label) -> None:
        with self.lock:
            self.done[args] = label

    def stop(self, timeout: float = 5.0) -> bool:
        """No new jobs, the waiting ones dropped, and wait (at most `timeout` s) for the ones under way: their label, its shell and
        cart, and the cache file they write (App end, a test's end: test_demo_games / test_hide_system's folders went while a label
        file was still being written). True when nothing is left running."""
        end = time.monotonic() + timeout
        with self.lock:
            self.closed = True
            for args in self.jobs:
                self.busy.discard(args)
            self.jobs.clear()
            while self.running and end - time.monotonic() > 0:
                self.wake.wait(end - time.monotonic())
            return not self.running

    def _run(self, n: int = 0):
        thread_names.tag()
        while True:
            with self.lock:
                while not self.jobs and n < self.most:
                    self.wake.wait()
                if n >= self.most:
                    self.wake.notify_all()   # (this wake-up may have been meant for a job)
                    return
                args = self.jobs.popleft()
                self.running += 1
            try:
                label = self.work(*args)
            except Exception as exc:   # never let a bad picture kill the thread
                log.warning("label %s not loaded: %s", args[0], exc)
                label = None
            after = self.after.pop(args, None)
            if after is not None and label is not None:
                try:
                    after(label)
                except Exception:          # the cart's first frame does it then
                    if pygame.display.get_init():        # (closed in the middle of it: nobody misses this one)
                        log.exception("label %s: not prepared", args[0] or args[1])
            with self.lock:
                self.busy.discard(args)
                self.done[args] = label
                while len(self.done) > 40:   # never picked up (the user went elsewhere)
                    self.done.pop(next(iter(self.done)))
                self.running -= 1
                self.wake.notify_all()       # (stop may be waiting; the other worker goes back to waiting)


class ArtCache:
    """Draws each game once at BASE_H and keeps scaled copies."""

    def __init__(self, base_limit: int = 160, scaled_limit: int = 260, theme=None, cache_dir=None):
        self.theme = theme  # for cart shell colours
        self.cache_dir = Path(cache_dir) if cache_dir else None  # fitted labels kept on disk
        from . import shell_store            # tinted shells kept beside them (owner's pick B, 2026-12-02)
        shell_store.use(self.cache_dir.parent / "shells" if self.cache_dir else None)
        self.base: OrderedDict = OrderedDict()
        self.scaled: OrderedDict = OrderedDict()
        self.base_limit, self.scaled_limit = base_limit, scaled_limit
        self.lean = False
        # (media, dim, real) -> the height a cart rests at: selected, or a dimmed neighbour; `real`: on a shelf
        # drawn at real-life sizes (Shelf.real). Set by the Renderer. Moving carts are drawn from these (see get), 2026-11-21.
        self.rest_size = None
        self.loader = LabelLoader(self._label)
        self.finished = None             # handhelds: the carts kept finished on the card and loaded ahead (preload.Preloader)
        self.stickers = None             # game -> the stickers its cart wears (sticker_place.sides; the app sets it)
        self._paused = False      # True while a game runs: the background work waits (paused)
        self.keeper = None        # PC: how big the kept pictures may grow (pc/label_store.py)
        self.prepped = 0          # pictures prepared by start_prep (diagnostics)
        self._prep_games: list = []
        self._prep_near: list = []    # the games coming up on the shelf being scrolled: prepared first (look_ahead)
        self._prep_done: set = set()
        self._prep_short = False  # some were left out: no room (keeper)
        self._born = time.time()  # (_tidy_old_files: a .part file this run's label threads may be writing is newer)
        self._labels_tidied = False   # (_tidy_labels: once a start)
        self._prep_thread = None      # (both here from the start: a field first set on the prep thread appeared while redraw.py
        self._breathe = None          # walked this object, 2026-12-25)
        self.drawn_last = 0    # carts drawn / scaled during the current frame (perf.log)
        self.loaded_last = 0   # labels read on the main thread during the current frame
        self.tall = base_h()      # the Games size the kept pictures were drawn for
        self.built_last = 0    # carts built from their art during the current frame
        self.made_last = 0     # stand-ins drawn (not read) during the current frame
        self.taken_last = 0    # finished carts taken over from the label threads during the current frame (_built_ahead)
        self.real = False      # the shelf being drawn is at real-life sizes (get / prefetch): which resting sizes _build_with makes
        self.fits_last = 0     # default carts fitted into a slot size during the current frame (mixed shelves)
        self.mixed = False     # this frame's shelf has mixed shapes (shuffled / real-life sizes; shelf_fx sets it): one heavy job a frame
        self.stood = ()        # which shape the last stand-in handed out had (turn_key)
        self.standins = 0      # plain stand-in carts handed out, ever (handoff.Hold: a frame without one has all its art)
        self.focus = None      # the selected game's key: the one cart that may wait for its art
        self.placeholders: dict = {}
        self.scrolled = 0.0     # when the shelf last moved (Renderer.look_ahead)
        self._kept_dir = None   # the real label folder while a test runs with an empty one (cold)
        self._ahead: dict = {}  # game key -> (generation, label args, cart) built on the label's thread (_build_with)
        self._stop = threading.Event()  # stop(): the background work ends
        self._gen = 0           # +1 at every clear / forget: a cart built before that is not used

    @property
    def paused(self) -> bool:
        return self._paused

    @paused.setter
    def paused(self, value: bool) -> None:
        """A game runs: the background work waits, and nothing is written to the card (shell_store too)."""
        from . import shell_store
        self._paused = bool(value)
        shell_store.PAUSED[0] = bool(value)

    def begin_frame(self) -> None:
        self.drawn_last = self.loaded_last = self.built_last = self.made_last = self.fits_last = self.taken_last = 0
        self.mixed = False
        MOVING_SMOOTH[0] = 1
        tall = base_h()
        if tall != self.tall:            # another Games size: everything anew at that size
            self.tall = tall
            self.clear()
            keeper = self.keeper
            if keeper is not None:
                keeper.resized(tall)
            self._prep_done = set()      # prepared at the new size too
        STATS["text"] = STATS["resize"] = 0

    def _ready(self, game) -> bool:
        """Can this cart be drawn now without holding up the frame? (2026-11-19, perf.log on
        the RG SP: opening a shelf read ~7 labels in one frame, 260-570 ms; after that, the
        selected cart alone, which still waited, took up to 600 ms for a PS1 disc.) A cart
        needs its label read already (asked of the background thread otherwise, the
        selected one first), and only one cart is built per frame (the selected one may
        always be built); until then a plain cart of the same shape stands in and the art
        appears a moment later."""
        if game.key in self.base:
            return True
        focus = game.key == self.focus
        args = self._job_args(game)
        if args is not None and not self.loader.has(args):
            if args[4] == PRINTED and not self._scrolling():      # at rest it is drawn in the frame, as ever: never a stand-in first
                return focus or self.built_last + (self.made_last if self.mixed else 0) < 1
            self._ask(game, args, urgent=focus)
            return False
        if self._built_ahead(game, args):
            return focus or self.taken_last < (TAKE_MAX if AHEAD[0] else 1)
        return focus or self.built_last + (self.made_last if self.mixed else 0) < 1

    def _ask(self, game, args, urgent: bool = False, store: bool = True) -> None:
        """Ask the label threads for this game's label, with everything that can be made around it there. `store`: not when the
        finished cart is on the card (preload.py), that one is read instead."""
        if store and self.finished is not None and self.finished.ask(game, self.real, urgent):
            return
        if args[4] == PHOTO and self.stickers is not None and args not in self.loader.after:
            sides = self.stickers(game)
            if sides:
                from . import sticker_place
                media, path = game.system.media, str(args[0])
                self.loader.after[args] = lambda label: sticker_place.ahead(media, path, label, sides)
        self._shell_with(game, args)
        self._build_with(game, args)
        self.loader.request(args, urgent=urgent)

    def _shell_with(self, game, args) -> None:
        """The label's thread also makes the game's tinted shell, before it hands the label over (SP bench, 2026-11-24: 30 to 110 ms a colour, in
        the frame that drew the cart)."""
        media = game.system.media
        if args[4] in (PHOTO, PLAIN) or args in self.loader.after or args in self.loader.busy or self.loader.has(args) or not template(media) or self.theme is None:
            return
        from .shells import SHELLS, alpha_kept, resolve, to_hex
        alpha_kept()                             # tried here, once, before any thread tints
        h = int(base_h(media))
        shell = self._shell(game, None)
        if shell is None or (resolve(self.theme, game)[0] != "label" and (media, h, to_hex(shell[0]), shell[1]) in SHELLS.items):
            return
        blank = blank_cart(media, h)             # (resized here: a picture being resized on a thread can't be drawn meanwhile)
        printed = args[4] == PRINTED

        def ahead(label):
            if self.paused:                      # a game runs (or starts): the cart's frame does it then
                return
            shell = self._shell(game, None if printed else label)
            if shell is not None:
                tinted_cart(media, h, *shell, blank=blank)
        self.loader.after[args] = ahead

    def _built_ahead(self, game, args) -> bool:
        """The label's thread has this cart ready (_build_with): taking it over costs the frame next to nothing."""
        got = self._ahead.get(game.key)
        return got is not None and got[0] == self._gen and got[1] == args and self.loader.has(args)

    def _build_with(self, game, args) -> None:
        """The label's thread also builds the cart around the label, with the same render_media call _base makes, so the main
        thread only takes the finished picture (SP perf.log 2026-11-27: still frames' "prefetch in", median 50 ms, one cart
        build each). What the thread shares (the cart template, its blank at this size) is made here first, on the main thread.
        A printed label too, and a photo that turns out not to be a whole cart (2026-12-22, SP 6: the same carts were built in the frame
        on every first scroll after a start, 20 to 50 ms each; after a game that is every time).
        Its two resting sizes too (2026-12-22, owner: art slow to appear while scrolling): those smooth resizes were one a frame on
        the main thread, so a cart that was ready still waited its turn behind the others coming in. A whole-cart photo likewise."""
        media = game.system.media
        if args in self.loader.busy or self.loader.has(args) or game.key in self.base:
            return
        whole = args[4] in (PHOTO, PLAIN)        # the picture is the cart
        printed = args[4] == PRINTED
        if args[4] != PLAIN and template(media):
            blank_cart(media, int(base_h(media)))
        rests = [(q, dim) for dim in (False, True) if AHEAD[0] and (q := self._rest_q(game, dim, self.real)) is not None]
        from . import tilt3d
        turns = tilt3d.wanted(media)
        before, gen, key = self.loader.after.get(args), self._gen, game.key
        title, short, hue = game.title, game.system.short, label_hue(self.theme, game)

        def ahead(label):
            if before is not None:
                before(label)
            if self.paused or label is None or gen != self._gen:
                return                           # (the cart's frame builds it then, as before)
            cart = whole
            if printed:
                if not pygame.font.get_init():       # CartShelf is closing (for a game, too): nothing to print with
                    return
                label = None
            elif label.get_width() <= 1:         # not usable as a whole cart: its label cut out onto ours, as _base does
                if args[4] != PHOTO:
                    return
                label, cart = self._cut_label(game, args), False
            surf = fast(label) if cart else \
                render_media(media, label, title, short, shell=self._shell(game, label), label_hue_=hue)
            sizes = {(key, q, dim): _at_rest(surf, q, dim) for q, dim in rests}
            outline = None
            if turns and rests:                  # the turned cart's edge: its outline, else worked out in the frame it first turns
                outline = tilt3d.outline_of(sizes[(key, *rests[0])])
            with self.loader.lock:
                self._ahead[key] = (gen, args, surf, sizes, outline)
                while len(self._ahead) > AHEAD_MAX:     # never picked up (the user went elsewhere)
                    self._ahead.pop(next(iter(self._ahead)))
        self.loader.after[args] = ahead

    def _slot_standin(self, game, q: int, dim: bool) -> pygame.Surface:
        """On a mixed shelf, while this shape's own stand-in isn't made: the shelf's default cart (Ports: the Deck shell), fitted into
        the slot, if it is at hand (owner, 2026-12-02); else, or past SLOT_FITS new fits this frame, an empty slot of the same size
        (the spacing kept, nothing jumps; the cart appears once built). Never drawn anew here: at most a resize."""
        from . import shapes
        media = game.system.media
        w = max(1, round(q * media_aspect(media)))
        home = shapes.base_of(game.system)
        key = ("slot", home.media, w, q, dim)
        self.stood = ("slot", home.media, media)
        surf = self.placeholders.get(key)
        if surf is not None:
            return surf
        base = self.placeholders.get(home.media)
        if base is None and standin_ready(home.media, home.short, cache_dir=self._standin_dir()):
            base = self.placeholders[home.media] = standin(home.media, home.short, cache_dir=self._standin_dir())   # memory / disk
        if base is None or self.fits_last >= SLOT_FITS:
            empty = ("empty", w, q)
            self.stood = ("empty", media)
            surf = self.placeholders.get(empty)
            if surf is None:
                surf = self.placeholders[empty] = pygame.Surface((w, q), pygame.SRCALPHA)
            return surf
        self.fits_last += 1
        surf = self.placeholders[key] = fast(fit_into(base, w, q, dim))
        return surf

    def build_now(self, game) -> bool:
        """Build this cart now, its label read here if the label thread hasn't yet: the selected cart at a Shuffle's deal, so it shows
        its new shape with its art in the first frame, never a stand-in (2026-12-02: a new shape needs its label anew, and the first
        frame after the deal showed the selected cart blank). One cart: what the next frame would have built anyway."""
        if game is None or self.paused or game.key in self.base:
            return False
        try:
            self._base(game)
        except Exception as exc:  # noqa: BLE001 - the frame draws it as before
            log.debug("selected cart not built at the deal: %s", exc)
            return False
        return True

    def placeholder_base(self, media: str, short: str) -> bool:
        """Build the plain stand-in cart for this shape ahead of time (Systems page, while
        idle). Building it on a shelf's first frame cost 300-550 ms on the RG SP."""
        if media in self.placeholders:
            return False
        self.placeholders[media] = standin(media, short, cache_dir=self._standin_dir())
        return True

    def _standin_dir(self):
        return self.cache_dir.parent / "standins" if self.cache_dir else None

    def turn_key(self, game, standins: int):
        """The name a picture's turns and outline are kept under (tilt3d): the game's own; for a stand-in handed out since
        `standins` was read one of its shape's, so the game's real cart never gets a stand-in's outline."""
        return game.key if self.standins == standins else ("stand-in", *self.stood)

    def _placeholder(self, game, q: int, dim: bool):
        self.standins += 1
        self.stood = (game.system.media,)
        key = (game.system.media, q, dim)
        surf = self.placeholders.get(key)
        if surf is None:
            media = game.system.media
            base = self.placeholders.get(media)
            if base is None:
                if self.mixed and not standin_ready(media, game.system.short, cache_dir=self._standin_dir()):
                    if self.built_last + self.made_last >= 1 and game.key != self.focus:   # one heavy job a frame there; the selected never waits
                        return self._slot_standin(game, q, dim)
                    self.made_last += 1
                base = self.placeholders[media] = standin(media, game.system.short, cache_dir=self._standin_dir())
            w = max(1, round(base.get_width() * q / base.get_height()))
            surf = pygame.transform.smoothscale(base, (w, q))
            if dim:
                surf.fill((150, 150, 158), special_flags=pygame.BLEND_RGB_MULT)
            surf = self.placeholders[key] = fast(surf)
            from . import scale        # above 1x: at most PLACEHOLDER_MB of sized stand-ins (each shape's own kept)
            if scale.S != 1:
                scale.trim(self.placeholders, 10 ** 9, PLACEHOLDER_MB,
                           keep={k for k in self.placeholders if isinstance(k, str)})
        return surf

    def clear(self, same: bool = False):
        """Every drawn cart goes. `same`: only for the memory, the pictures will be the same ones again (their turns stay)."""
        if not same:
            from . import tilt3d
            tilt3d.forget()
        self._gen += 1
        with self.loader.lock:
            self._ahead.clear()
        self.base.clear()
        self.scaled.clear()
        self.placeholders = {}

    def cold(self, on: bool = True) -> bool:
        """For tests (remote `art cold` / `art warm`): from now on an empty label, shell and stand-in folder beside the real ones, so every
        cart is made as on a first visit; the real folders aren't touched. Off: back to them, the test's folder deleted."""
        import shutil
        from . import shell_store
        from .shells import SHELLS
        if self.cache_dir is None:
            return False
        home = self._kept_dir or self.cache_dir
        tests = home.parent / COLD
        shutil.rmtree(tests, ignore_errors=True)
        self._kept_dir = home if on else None
        self.cache_dir = tests / str(time.monotonic_ns()) / "labels" if on else home     # (a new name: a label still being written goes nowhere)
        shell_store.use(self.cache_dir.parent / "shells")
        SHELLS.clear()
        with self.loader.lock:
            for args in self.loader.jobs:
                self.loader.busy.discard(args)
                self.loader.after.pop(args, None)
            self.loader.jobs.clear()
            self.loader.done.clear()
        self._prep_done, self.prepped = set(), 0
        self.clear()
        return True

    def _base(self, game) -> pygame.Surface:
        surf = self.base.get(game.key)
        if surf is not None:
            self.base.move_to_end(game.key)
            return surf
        media = game.system.media
        label = None
        args = self._job_args(game)
        with self.loader.lock:
            ahead = self._ahead.pop(game.key, None)
        if ahead is not None and ahead[0] == self._gen and ahead[1] == args and self.loader.has(args):
            self.loader.take(args)                   # built on the label's thread around this label (_build_with)
            self.taken_last += 1
            surf = self.base[game.key] = ahead[2]
            self.scaled.update(ahead[3])
            if ahead[4] is not None:
                from . import tilt3d
                tilt3d.keep_outline((game.key, False), ahead[4])
            if self.finished is not None and ahead[3]:
                self.finished.built(game, ahead[3], ahead[4])
            self._fit_memory()
            return surf
        if args and args[4] == PRINTED:
            self.loader.take(args)
            args = None
        if args:
            ready, label = self.loader.take(args)
            if not ready:
                if later(args[0]):                       # (only in the cloud: the loading thread gets it; the stand-in meanwhile)
                    self.loader.request(args, urgent=game.key == self.focus)
                    self.standins += 1
                    self.stood = (media,)
                    return standin(media, game.system.short)
                label = self._label(*args)
                self.loaded_last += 1
        self.drawn_last += 1
        self.built_last += 1
        if args and args[4] in (PHOTO, PLAIN):
            if label is not None and label.get_width() > 1:
                surf = fast(label)       # the photo is the cart
                self.base[game.key] = surf
                self._fit_memory()
                return surf
            if args[4] == PLAIN:         # the file is gone or unreadable: its name on the Deck
                media = "port"
            # not usable as a whole cart: cut its label out onto our cart instead
            label = None if args[4] == PLAIN else self._cut_label(game, args)
        surf = render_media(media, label, game.title, game.system.short, shell=self._shell(game, label),
                            label_hue_=label_hue(self.theme, game))
        self.base[game.key] = surf
        self._fit_memory()
        return surf

    def _cut_label(self, game, args):
        """The label cut out of a photo that can't be the whole cart, for our own cart."""
        media = game.system.media
        t = template(media)
        return self._label(args[0], *label_size(media), game.system.id, t[1] if t else MEDIA.get(media, MEDIA["port"])[1])

    def set_lean(self, on: bool) -> None:
        """Keep half as many drawn carts, or all again. The oldest go at once."""
        self.lean = on
        self._fit_memory()

    def _fit_memory(self) -> None:
        """The oldest go: by number as ever, taller pictures (scale.ART) by size instead."""
        from . import scale
        part = 0.5 if self.lean else 1               # (little memory left: memory_keeper.py)
        mb = scale.ART.mb * part
        for cache, limit, budget in ((self.base, int(self.base_limit * part), mb), (self.scaled, int(self.scaled_limit * part), mb / 2)):
            if mb:
                scale.trim(cache, len(cache), budget, always=True)
            else:
                while len(cache) > limit:
                    cache.popitem(last=False)

    def _label_args(self, game):
        """What _label needs for this game's art, or None for a printed label."""
        kind, path = label_choice(self.theme, game)
        if path is None and not (game.system.media == PLAIN and game.label):
            return None
        media = game.system.media
        if media == PLAIN:   # no cart: the picture itself
            path = plain_source(game, path)
            return (path, *media_size(media, base_h(media)), game.system.id, PLAIN)
        if kind == "cart":   # try the photo as the whole cart first (see _base)
            cw, ch = media_size(media, base_h(media))
            return (path, cw, ch, game.system.id, PHOTO)
        lw, lh = label_size(media)
        cart_label = fit_spec(game, kind, path, media)
        if kind == "cart":  # a photo of the whole cart: use only its label
            t = template(media)
            cart_label = t[1] if t else MEDIA.get(media, MEDIA["port"])[1]
        return (path, lw, lh, game.system.id, cart_label)

    def _job_args(self, game):
        """_label_args, and for a printed label (no picture) a job of its own: the label threads draw that cart too (_build_with)."""
        args = self._label_args(game)
        return args if args is not None or not AHEAD[0] else (None, game.key, None, game.system.id, PRINTED)

    def forget(self, key: str) -> None:
        """Drop one game's drawn cart (the studio changed it)."""
        from . import tilt3d
        tilt3d.forget(key)
        self._gen += 1
        with self.loader.lock:
            self._ahead.pop(key, None)
        self.base.pop(key, None)
        for k in [k for k in self.scaled if k[0] == key]:
            self.scaled.pop(k, None)

    def _shell(self, game, label):
        """(rgb, finish) for this game's cart, or None to keep the picture's colours."""
        if self.theme is None:
            return None
        from .shells import label_colour, parse_hex, resolve
        colour, finish = resolve(self.theme, game)
        if colour == "original":
            return None
        rgb = label_colour(label, game.title) if colour == "label" else parse_hex(colour)
        return (rgb, finish) if rgb else None

    LABEL_CACHE_VERSION = 6  # bump when label fitting changes, so old copies are ignored (6: 1.1x safe crop;
    #                         compose labels are new keys: Compose(...) carries the logo file and its time)
    # 3: new AI-made cart pictures with new label areas (2026-11-20)
    # 2: raw RGBA files (.rsc) instead of PNG, for every picture (2026-11-20, owner: carts
    # loaded slowly after Skraper's 530 KB photos; PC: first load 40 ms, PNG cache 10 ms)

    def cache_path(self, path: Path, w: int, h: int, system_id: str, cart_label):
        """Where the fitted copy of this picture is kept, or None (no cache / no file)."""
        if self.cache_dir is None:
            return None
        try:
            st = path.stat()
        except OSError:
            return None
        from . import label_fit                      # (a module already loaded: a dict lookup)
        key = hashlib.md5(f"{path}|{st.st_mtime_ns}|{st.st_size}|{w}x{h}|{system_id}|{cart_label}|"
                          f"{self.LABEL_CACHE_VERSION}{label_fit.key_salt(system_id)}".encode("utf-8")).hexdigest()
        return self.cache_dir / f"{key}.rsc"

    @staticmethod
    def _read_raw(path: Path):
        """A cached picture: 8 bytes of size, then RGBA. No decoding at all, so it's the
        fastest way to get a picture off the SD card."""
        data = path.read_bytes()
        w, h = struct.unpack("<II", data[:8])
        if len(data) != 8 + w * h * 4:
            raise ValueError("short file")
        return _frombytes(data[8:], (w, h), "RGBA")

    @staticmethod
    def _write_raw(surf, path: Path) -> None:
        tmp = path.with_name(f"{path.stem}.{os.getpid()}-{threading.get_ident()}.part")
        tmp.write_bytes(struct.pack("<II", *surf.get_size()) + _tobytes(surf, "RGBA"))
        try:
            from . import safe_fs
            safe_fs.replace(tmp, path)   # retried: Windows may hold the file a moment
        except PermissionError:
            # Windows (the .exe demo, 2026-11-22): another loader thread has the same cache file
            # open, so it can't be replaced; it was written by that thread already, nothing lost
            tmp.unlink(missing_ok=True)
            if not path.exists():
                raise
        except OSError:
            tmp.unlink(missing_ok=True)   # never leave .part files behind
            raise

    def _label(self, path: Path, w: int, h: int, system_id: str, cart_label):
        """A fitted label (or whole-cart photo), from the on-disk cache when possible.
        Decoding the full-size art is the slowest part of drawing a cart on the RG SP; the
        cached copy is already the right size and needs no decoding."""
        if cart_label == PRINTED:
            return pygame.Surface((1, 1), pygame.SRCALPHA)       # no picture: the cart around it is the job (_build_with)
        from . import safe_fs
        path = present(path)
        cached = self.cache_path(path, w, h, system_id, cart_label)
        if cached is None:
            return self._fit(path, w, h, system_id, cart_label) if safe_fs.is_file(path) else None
        if safe_fs.is_file(cached):
            try:
                label = self._read_raw(cached)
                if self.keeper is not None:
                    self.keeper.read(cached)
                return label
            except (pygame.error, OSError, ValueError, struct.error):
                pass
        label = self._fit(path, w, h, system_id, cart_label)
        if label is not None:
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                self._write_raw(label, cached)
                if self.keeper is not None:
                    self.keeper.wrote(8 + label.get_width() * label.get_height() * 4)
            except (pygame.error, OSError) as exc:
                log.warning("label cache not written: %s", exc)
        return label

    def _scrolling(self) -> bool:
        """The shelf moves: the preparation thread waits (_prep_run). Full-size pictures being copied and resized keep Python's lock, and with
        three threads at it the frame being shown waited for one after the other (2026-12-22); the label threads' two look ahead anyway."""
        return AHEAD[0] and time.monotonic() - self.scrolled < SCROLL_S

    def used_files(self) -> set:
        """The kept files of the library's pictures as they are now (pc/label_store.py; on the prep thread)."""
        out = set()
        for game in list(self._prep_games):
            args = self._label_args(game)
            path = self.cache_path(*args) if args else None
            if path is not None:
                out.add(path.name)
        return out

    # -- getting every cart ready once, in the background ------------------------

    def start_prep(self, games: list) -> None:
        """Fit every game's picture once and keep it in the cache, on a quiet background
        thread, so later visits read a small ready-made file. Does nothing for pictures
        already cached. `paused` stops it while a game runs. Nothing here reads the card: the thread tidies first (_tidy_old_files)."""
        self._prep_games = list(games)
        if getattr(self, "_prep_thread", None) is None and self.cache_dir is not None:
            self._prep_thread = threading.Thread(target=self._prep_run, name="art-prep", daemon=True)
            self._prep_thread.start()

    PART_SLACK = 2.0     # s: FAT keeps a file's time in 2 s steps

    def _tidy_old_files(self) -> None:
        """The old PNG copies (cache version 1) and half-written files of an earlier run aren't used any more: removed, on the prep
        thread (P3 B, 2026-12-05). Here start_prep listed the label cache folder twice on the main thread, at once on a cold boot
        and 20 s after a game; on the SP's card that was most of the cold boot's 1.3 s "prep" start-up step. One listing now.
        A .part file that one of this run's label threads may be writing (_write_raw: this process's id in its name, and newer
        than this cache) is left alone."""
        if self._kept_dir is None:                       # (a test's folders, left by a restart in the middle of it)
            import shutil
            shutil.rmtree(self.cache_dir.parent / COLD, ignore_errors=True)
        mine = f".{os.getpid()}-"
        try:
            with os.scandir(self.cache_dir) as entries:
                for e in entries:
                    if self._stop.is_set():
                        return
                    name = e.name
                    if name.endswith(".part"):
                        try:
                            if mine in name and e.stat().st_mtime >= self._born - self.PART_SLACK:
                                continue
                        except OSError:
                            continue                     # (gone meanwhile: replaced by its thread)
                    elif not name.endswith(".png"):
                        continue
                    try:
                        os.unlink(e.path)
                    except OSError:
                        pass                             # gone meanwhile, or held (Windows): the next start tries again
        except OSError:
            pass

    # -- P4 (owner 2026-12-05: "unused + over 7 days unless it is used by another cart shape") ------------------------------
    # Fitted labels whose key no game uses any more (a cache-version bump, re-scraped art, another label style) were never
    # removed on the handheld: 2379 files, 465 MiB for 389 games on the SP. The PC's pc/label_store.Keeper tidies its own.
    TIDY_LABELS = "on"       # "dry": one log line of what would go; "on": removed. On since the owner saw the SP's dry line (2026-12-05: 1700 files, 343 MB; "yes")
    TIDY_DAYS = 7            # unused, and written more than this many days ago
    TIDY_MAX = 1000          # removed at most per start (the rest next start)
    TIDY_FAIL = 0.05         # more of the pictures than this unreadable: nothing is removed (a card hiccup, a folder not there)

    @staticmethod
    def _label_file(name: str) -> bool:
        """A fitted label's name, as cache_path makes it: 32 hex digits + .rsc."""
        return len(name) == 36 and name.endswith(".rsc") and all(ch in "0123456789abcdef" for ch in name[:32])

    def _shaped(self, game) -> list:
        """The game as every cart shape it can be shown in: its own, its shelf's and its Cart Editor's choices, every shape the
        Cart Editor offers a game of its system (Shape Shuffle deals from those). Copies: the game itself is never changed."""
        import copy
        from . import shapes
        base = shapes.base_of(game.system)
        out = [game]
        if not shapes.flexible(base.id):
            return out                      # a console's own games never change shape
        own, shelf = shapes.stored(self.theme, game.key, base.id) if self.theme is not None else (None, None)
        every = {m for m, _ in shapes.choices_for(base)} | {base.media, own, shelf}
        for media in sorted(m for m in every if m and m != game.system.media):
            other = copy.copy(game)
            other.system = shapes.system_in(base, media)
            shapes._pictures_for(self.theme, other, media, media != base.media)     # (its best-fitting picture, as apply does)
            out.append(other)
        return out

    def _today_files(self, games: list):
        """(the label files today's games may show in any of their shapes, how many games have a picture, how many of those
        pictures couldn't be read), or None when stopped."""
        keep, pictured, unreadable = set(), 0, 0
        breathe = getattr(self, "_breathe", None) or Breather()
        for game in games:
            if self._stop.is_set():
                return None
            for i, g in enumerate(self._shaped(game)):
                breathe()
                args = self._label_args(g)
                path = self.cache_path(*args) if args else None
                if i == 0 and args:
                    pictured += 1
                    unreadable += path is None
                if path is not None:
                    keep.add(path.name)
        return keep, pictured, unreadable

    def _tidy_labels(self, games: list) -> None:
        """P4: the label files no game uses in any shape, written over TIDY_DAYS days ago, out of CartShelf's own label cache
        folder (that folder only: no subfolder, no link, no other name). On the prep thread after a full pass, never while a
        game runs, at most TIDY_MAX a start. Not where a Keeper tidies (PC), nor where the labels' size follows the Games size
        (scale.ART: another size's files would look unused)."""
        from . import scale
        if self.cache_dir is None or self.keeper is not None or scale.ART != scale.OLD or self.TIDY_LABELS not in ("dry", "on"):
            return
        today = self._today_files(games)
        if today is None:
            return
        keep, pictured, unreadable = today
        if pictured and unreadable > self.TIDY_FAIL * pictured:
            log.info("label cache: not tidied (%d of %d games' pictures unreadable)", unreadable, pictured)
            return
        cutoff = time.time() - self.TIDY_DAYS * 86400
        old, kept = [], 0
        try:
            with os.scandir(self.cache_dir) as entries:
                for e in entries:
                    if self._stop.is_set():
                        return
                    if not self._label_file(e.name) or not e.is_file(follow_symlinks=False):
                        continue
                    if e.name in keep:
                        kept += 1
                        continue
                    st = e.stat(follow_symlinks=False)
                    if st.st_mtime >= cutoff:
                        kept += 1
                        continue
                    old.append((e.path, st.st_size))
        except OSError as exc:
            log.info("label cache: not tidied (%s)", exc)
            return
        mb = sum(size for _, size in old) / (1024 * 1024)
        if self.TIDY_LABELS == "dry":
            log.info("label cache: %d files (%.1f MB) would be removed; %d kept", len(old), mb, kept)
            return
        removed, freed = 0, 0
        for path, size in old[:self.TIDY_MAX]:
            while self.paused and not self._stop.is_set():      # a game started: the card is the game's
                time.sleep(0.5)
            if self._stop.is_set():
                break
            try:
                os.unlink(path)
                removed, freed = removed + 1, freed + size
            except OSError:
                pass
        log.info("label cache: removed %d files (%.1f MB); %d kept%s", removed, freed / (1024 * 1024), kept,
                 f"; {len(old) - removed} left for the next start" if len(old) > removed else "")

    def stop(self, timeout: float = 5.0) -> bool:
        """End the background picture work and wait (at most `timeout` s in all) for what is under way: the label threads' jobs,
        the start-up preparation's picture and the shape pictures' sizes, with the cache files they write. App end, and tests before their data folder goes.
        True when all of it has ended."""
        end = time.monotonic() + timeout
        self._stop.set()
        from . import shapes
        shapes.save_now()                        # (the shape pictures' sizes: their timer writes into the data folder too)
        from . import shell_store
        shell_store.flush(min(shell_store.FLUSH_S, max(0.0, end - time.monotonic())))   # the kept shells' last-used days (owner's pick B)
        if self.finished is not None:
            self.finished.stop()
            self.finished.store.stop(max(0.0, end - time.monotonic()))
        ok = self.loader.stop(max(0.0, end - time.monotonic()))   # (all within `timeout`: Power off waits 2 s in all, power_safe.py)
        prep = getattr(self, "_prep_thread", None)
        if prep is not None and prep is not threading.current_thread():
            prep.join(max(0.0, end - time.monotonic()))
            ok = ok and not prep.is_alive()
        if not ok:
            log.warning("pictures: background work still running after %.1f s", timeout)
        return ok

    def reopen(self) -> None:
        """After stop(), when CartShelf goes on after all (a Power off / Restart that didn't happen, power_safe.reopen): the labels
        load again and the start-up preparation goes on where it was."""
        self._stop.clear()
        if self.finished is not None:
            self.finished.store.reopen()
            self.finished.begin()
        with self.loader.lock:
            self.loader.closed = False
        prep = getattr(self, "_prep_thread", None)
        if prep is not None and not prep.is_alive():
            self._prep_thread = None
            self.start_prep(self._prep_games)

    def _prep_run(self) -> None:
        import time as _time
        thread_names.tag()
        while self.paused and not self._stop.is_set():   # (games first: a game that runs keeps the card)
            _time.sleep(0.5)
        breathe = self._breathe = Breather(self._scrolling, self._stop.is_set)     # (gives way to the screen between games)
        if self.cache_dir is not None and not self._stop.is_set():
            self._tidy_old_files()
        games, done, at = None, None, 0
        while not self._stop.is_set():
            if games is not self._prep_games or done is not self._prep_done:
                games, done, at = self._prep_games, self._prep_done, 0
            todo = next((g for g in self._prep_near if g.key not in done), None)
            while todo is None and at < len(games):      # (on from where it was: from the first each time was the square of the library)
                if games[at].key not in done:
                    todo = games[at]
                at += 1
            if todo is None:
                if not self._labels_tidied and games and not self.paused:     # P4: once a start, after a full pass
                    self._labels_tidied = True
                    try:
                        self._tidy_labels(list(games))
                    except Exception as exc:      # noqa: BLE001 - tidying is never worth the thread
                        log.warning("label cache: tidying ended by %s", type(exc).__name__)    # (its kind first, whatever its text does)
                        log.exception("label cache: not tidied")
                if self.keeper is not None and not self.paused:
                    try:
                        if not self.keeper.tidy() and self._prep_short and self.keeper.room():      # what was left out fits now
                            self._prep_short, self._prep_done = False, set()
                            continue
                    except Exception:      # noqa: BLE001 - tidying is never worth the thread
                        log.exception("label cache not tidied")
                        self.keeper = None
                _time.sleep(2.0)
                continue
            while self.paused and not self._stop.is_set():
                _time.sleep(0.5)
            if self._stop.is_set():
                return
            breathe()
            if self._stop.is_set():
                return
            done.add(todo.key)
            try:
                args = self._label_args(todo)
                if args:
                    cached = self.cache_path(*args)
                    if cached is None or cached.is_file():
                        continue
                    if self.keeper is not None and not self.keeper.room():
                        self._prep_short = True
                    else:
                        self._label(*args)
                        self.prepped += 1
                        _time.sleep(0.03)     # leave the CPU to the screen
            except Exception as exc:   # one bad picture must not stop the rest
                log.warning("art not prepared for %s: %s", todo.title, exc)

    @staticmethod
    def _fit(path, w, h, system_id, cart_label):
        if cart_label == PHOTO:
            # an unusable photo (backdrop) gives a transparent stand-in: _base then falls
            # back to the template with the photo's label cut out
            return whole_photo(path, w, h) or pygame.Surface((1, 1), pygame.SRCALPHA)
        if cart_label == PLAIN:
            return plain_picture(path, w, h) or pygame.Surface((1, 1), pygame.SRCALPHA)
        return image_label(path, w, h, system_id, cart_label, small=True)

    def prefetch(self, games: list, selectable: int = 0, real: bool = False) -> bool:
        """Get the first of `games` that isn't drawn yet ready: its label is read on the
        background thread, and once it's there the cart is drawn around it (a few ms).
        Then (2026-11-21) their resting sizes, so a press has no smooth resize left to do (the
        RG SP's slowest frames were single presses after a pause, CPU at 480-1008 MHz): each
        game's dimmed neighbour size, and for the first `selectable` (the carts one press away
        from being selected) the selected size too. One job per call. Returns True if there
        was something to do."""
        self.real = real
        if self._prefetch_build(games):
            return True
        for n, game in enumerate(games):
            for dim in ((True, False) if n < selectable else (True,)):
                rest = self._rest_q(game, dim, real)
                if rest is not None and (game.key, rest, dim) not in self.scaled:
                    self.get_exact(game, rest, dim)
                    return True
        return False

    def _rested(self, game) -> bool:
        """Both sizes this cart rests at are drawn: nothing is needed of its label or its full-size picture."""
        rests = [(game.key, self._rest_q(game, dim, self.real), dim) for dim in (False, True)]
        return all(k[1] is not None and k in self.scaled for k in rests)

    def picture(self, game):
        """This game's drawn cart, full size or as it rests picked, or None."""
        return self.base.get(game.key) or self.scaled.get((game.key, self._rest_q(game, False, self.real), False))

    def _prefetch_build(self, games: list) -> bool:
        missing = [g for g in games if g.key not in self.base and not self._rested(g)][:ASK_MAX if AHEAD[0] else 1]     # (both label threads kept busy, not one label at a time)
        for game in missing:
            args = self._job_args(game)
            if args is None or self.loader.has(args):
                self._base(game)                 # a drawn cart, no picture: cheap; or its label is there
                return True
            if args not in self.loader.busy:
                self._ask(game, args)
        return bool(missing)

    def look_ahead(self, coming: list, later: list = ()) -> None:
        """While the shelf scrolls (Renderer.look_ahead, once a step): the labels of `coming` (the carts on the screen and the next
        ones in the direction of travel, nearest first) are asked of the label threads now, before they come into view; nothing is
        drawn here. `later`: the games after those, which the preparation thread then does first."""
        self._prep_near = list(later)
        wanted = []
        for game in coming:
            if game.key in self.base or self._rested(game):
                continue
            args = self._job_args(game)
            if args is None:
                continue
            wanted.append(args)
            if not self.loader.has(args) and args not in self.loader.busy:
                self._ask(game, args)
        self.loader.only(wanted)

    def get(self, game, height: float, dim: bool = False, real: bool = False) -> pygame.Surface:
        q = max(8, int(round(height / 4)) * 4)
        self.real = real
        key = (game.key, q, dim)
        surf = self.scaled.get(key)
        if surf is not None:
            self.scaled.move_to_end(key)
            return surf
        if use_draft():
            # 2026-11-21 (pico8 shelf 95th 38 ms on the RG SP): a moving cart used to get a new smooth
            # resize at every 24 px step it grew or shrank through, dimmed and not: ~80-110 per 100
            # frames, ~5.6 ms each on the H700. Every cart rests at one of two sizes (selected, or a
            # dimmed neighbour), so it is drawn from that one with a fast plain resize: at most two
            # smooth resizes per cart, and they are the ones it needs at rest anyway.
            rest = self._rest_q(game, dim, real)
            if rest is not None:
                built = game.key in self.base
                if not built and game.key in self._ahead and self.taken_last < (TAKE_MAX if AHEAD[0] else 1) \
                        and self._built_ahead(game, self._job_args(game)):
                    self._base(game)                            # finished by the label's thread: just taken over
                    built = True
                if (game.key, rest, dim) in self.scaled or not self._ready(game):
                    src = self.get_exact(game, rest, dim)       # cached, or the plain stand-in
                elif built and MOVING_SMOOTH[0] > 0 and self.built_last == 0:
                    MOVING_SMOOTH[0] -= 1      # this frame's one smooth resize (not on top of a cart build)
                    src = self.get_exact(game, rest, dim)
                else:   # wait a frame or two for it: plain-resize the full-size picture meanwhile
                    if not built and (self.built_last > 0 or MOVING_SMOOTH[0] < 1):
                        return self._placeholder(game, q, dim)   # one heavy job a frame: build later
                    src = self._base(game)                       # (builds it if new: this frame's job)
                    if not built:
                        MOVING_SMOOTH[0] = 0
                    w = max(1, round(src.get_width() * q / src.get_height()))
                    out = pygame.transform.scale(src, (w, q))
                    if dim:
                        out.fill((150, 150, 158), special_flags=pygame.BLEND_RGB_MULT)
                    return out
                if src.get_height() == q:
                    return src
                w = max(1, round(src.get_width() * q / src.get_height()))
                return pygame.transform.scale(src, (w, q))
            return draft(lambda size: self.get_exact(game, size, dim), q)
        return self.get_exact(game, q, dim)

    def _rest_q(self, game, dim: bool, real: bool = False):
        """The cached size this cart rests at (same rounding as get), or None if unknown."""
        if self.rest_size is None:
            return None
        try:
            h = self.rest_size(game.system.media, dim, real)
        except Exception:   # never let sizing stop a frame
            return None
        return max(8, int(round(h / 4)) * 4)

    def get_exact(self, game, q: int, dim: bool) -> pygame.Surface:
        key = (game.key, q, dim)
        surf = self.scaled.get(key)
        if surf is not None:
            self.scaled.move_to_end(key)
            return surf
        if not self._ready(game):
            return self._placeholder(game, q, dim)
        base = self._base(game)
        surf = self.scaled.get(key)              # (came with the cart from the label's thread)
        if surf is not None:
            return surf
        self.drawn_last += 1
        STATS["resize"] += 1
        surf = self.scaled[key] = _at_rest(base, q, dim)
        self._fit_memory()
        return surf
