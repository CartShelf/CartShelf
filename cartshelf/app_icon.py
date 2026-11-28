"""The Windows icons, drawn in code from our own logo (owner's picks, 2026-11-23): CartShelf = "walnut B" (a bolder,
pixel-aligned drawing at 16-32 px, the logo from 40 px), the Scrape Helper = the same shelf with a gold down-arrow.

Used by the Windows entry point (tools/pc_main.py), the Scrape Helper's window and the build tools (the .ico files).
Nothing on the handheld or Android imports this. No photos, no AI art.
"""
from __future__ import annotations

import io
import struct
import sys

import pygame

from . import logo

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
APP_ID = "CartShelf.PC"
WALNUT = ((104, 66, 40), (54, 33, 20))          # top, bottom (the Android icon's walnut)
CREAM, GOLD, INK = logo.CREAM, (244, 190, 70), (48, 28, 16)
CASES = [c for c, _ in logo.TALL]
# small sizes: case width, gap, first x (CartShelf, helper), case heights, cases' foot, shelf top, thickness, margin
_BOLD = {16: (2, 1, 3, 2, (9, 8, 9, 7), 12, 12, 1, 1), 20: (3, 1, 2, 2, (11, 10, 11, 9), 15, 16, 2, 2),
         24: (3, 1, 2, 2, (13, 12, 13, 11), 18, 19, 2, 2), 32: (4, 1, 4, 4, (17, 16, 17, 15), 24, 25, 2, 2)}
# the Scrape Helper's disc at 16 px, pixel by pixel (g = gold, k = arrow)
_DISC16 = ("..ggggg..", ".gggkggg.", "ggggkgggg", "ggggkgggg", "ggkkkkkgg", "gggkkkggg", "ggggkgggg", ".ggggggg.",
           "..ggggg..")


def walnut(n: int) -> pygame.Surface:
    s = pygame.Surface((n, n), pygame.SRCALPHA)
    for y in range(n):
        s.fill([round(a + (b - a) * y / (n - 1)) for a, b in zip(*WALNUT)] + [255], (0, y, n, 1))
    return s


def _smaller(s: pygame.Surface, n: int) -> pygame.Surface:
    while s.get_width() > 2 * n:
        s = pygame.transform.smoothscale(s, (s.get_width() // 2,) * 2)
    return s if s.get_width() == n else pygame.transform.smoothscale(s, (n, n))


def tile(n: int) -> pygame.Surface:
    """The walnut square with rounded, see-through corners."""
    s, mask = walnut(n), pygame.Surface((n * 4, n * 4), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=int(n * 0.18 * 4))
    s.blit(pygame.transform.smoothscale(mask, (n, n)), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return s


def _arrow_disc(size: int, cx: float, cy: float, r: float) -> pygame.Surface:
    b = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.circle(b, GOLD, (cx, cy), r)
    w = r * 0.42
    pygame.draw.rect(b, INK, (cx - w / 2, cy - r * 0.65, w, r * 0.8))
    pygame.draw.polygon(b, INK, [(cx - r * 0.58, cy), (cx + r * 0.58, cy), (cx, cy + r * 0.68)])
    return b


def _disc16(s: pygame.Surface) -> None:
    plain = tile(16)
    cells = {(7 + i, 7 + j): c for j, row in enumerate(_DISC16) for i, c in enumerate(row) if c != "."}
    for x, y in cells:                              # a one-pixel walnut gap, so it doesn't melt into the cases
        for p in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if p not in cells and max(p) < 16:
                s.set_at(p, plain.get_at(p))
    for p, c in cells.items():
        s.set_at(p, (*(GOLD if c == "g" else INK), plain.get_at(p)[3]))


def _small(n: int, helper: bool) -> pygame.Surface:
    w, gap, x, hx, heights, foot, base, thick, margin = _BOLD[n]
    x = hx if helper else x
    s = tile(n)
    cases = (CASES[0], CASES[2]) if helper else CASES       # helper: no yellow case beside the gold disc (owner's T2)
    for colour, h in zip(cases, heights):
        pygame.draw.rect(s, colour, (x, foot - h, w, h), border_radius=1 if n > 16 else 0)
        x += w + gap
    if not helper and n >= 24:                      # the leaning case
        k, top, shift = 8, foot - heights[0], 1.4 if n == 24 else 2.6
        lean = pygame.Surface((n * k, n * k), pygame.SRCALPHA)
        points = [(x + 0.2, foot - 0.2), (x + w - 0.4, foot - 0.2), (x + w + shift, top + 0.8),
                  (x + shift + 0.4, top + 0.2)]
        pygame.draw.polygon(lean, CREAM, [(a * k, b * k) for a, b in points])
        s.blit(pygame.transform.smoothscale(lean, (n, n)), (0, 0))
    pygame.draw.rect(s, CREAM, (margin, base, n - 2 * margin, thick))
    if helper and n == 16:
        _disc16(s)
    elif helper:
        k = n * 8
        s.blit(pygame.transform.smoothscale(_arrow_disc(k, k * 0.69, k * 0.69, k * 0.29), (n, n)), (0, 0))
    return s


def _large(n: int, helper: bool) -> pygame.Surface:
    size = max(512, 2 * n)
    raw = logo.draw(4.0)
    box, f = raw.get_bounding_rect(), raw.get_width() / logo.SIZE[0]
    if helper:                                      # the four cases and the shelf; the disc stands where the rest was
        raw.fill((0, 0, 0, 0), (146 * f, 0, raw.get_width(), (logo.BASE + 2) * f))
        raw.blit(_arrow_disc(raw.get_width(), 242 * f, 92 * f, 54 * f), (0, 0))
    mark = raw.subsurface(box)
    k = size * 0.84 / mark.get_width()
    mark = pygame.transform.smoothscale(mark, (round(mark.get_width() * k), round(mark.get_height() * k)))
    s = tile(size)
    s.blit(mark, ((size - mark.get_width()) // 2, (size - mark.get_height()) // 2))
    return _smaller(s, n)


def draw(n: int, helper: bool = False) -> pygame.Surface:
    return _small(n, helper) if n in _BOLD else _large(n, helper)


def _dib(s: pygame.Surface) -> bytes:
    """A 32-bit bottom-up bitmap as .ico files hold it (the mask is empty: alpha is used)."""
    n, px = s.get_width(), pygame.image.tostring(s, "BGRA", True)
    mask = bytes(((n + 31) // 32 * 4) * n)
    return struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, len(px) + len(mask), 0, 0, 0, 0) + px + mask


def ico(helper: bool = False) -> bytes:
    """Every size in one .ico (256 as PNG, the rest as bitmaps)."""
    pics = []
    for n in SIZES:
        s = draw(n, helper)
        if n == 256:
            buf = io.BytesIO()
            pygame.image.save(s, buf, "icon.png")
            pics.append((n, buf.getvalue()))
        else:
            pics.append((n, _dib(s)))
    at, head, body = 6 + 16 * len(pics), struct.pack("<HHH", 0, 1, len(pics)), b""
    for n, data in pics:
        head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), at + len(body))
        body += data
    return head + body


def use_window_icon() -> None:
    """CartShelf's icon instead of pygame's snake on the window, Alt-Tab and the running taskbar button. Set just before
    each window opens: not sooner (--selftest and a second copy must not start the display), and every time
    (display.quit() forgets it). Never fails."""
    real, icon, made = pygame.display.set_mode, [], {}

    def set_mode(*a, **k):
        try:
            if not icon:
                icon.append(draw(32))
            pygame.display.set_icon(icon[0])
        except Exception:
            pass
        window = real(*a, **k)
        try:
            _sized_icons(made)
        except Exception:
            pass
        return window

    pygame.display.set_mode = set_mode


def best_size(n: int) -> int:
    """The drawn size for an n px icon: that one, else the next bigger (Windows shrinks it)."""
    return next((s for s in SIZES if s >= n), SIZES[-1])


def _sized_icons(made: dict) -> bool:
    """Title bar and taskbar / Alt-Tab icons in the sizes this screen's scaling asks for (set_icon gives Windows one
    32 px picture, enlarged and soft at 200 %). `made` keeps the icon handles: they live as long as the window."""
    if sys.platform != "win32" or pygame.display.get_driver() != "windows":
        return False
    import ctypes
    u, p = ctypes.WinDLL("user32"), ctypes.c_void_p
    hwnd = p(pygame.display.get_wm_info()["window"])
    u.CreateIconFromResourceEx.restype = p
    u.CreateIconFromResourceEx.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.c_int, ctypes.c_uint, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_uint]
    u.SendMessageW.argtypes, u.SendMessageW.restype = [p, ctypes.c_uint, p, p], p
    dpi = u.GetDpiForWindow(hwnd) or 96
    for kind, metric in ((0, 49), (1, 11)):                          # small, big: SM_CXSMICON, SM_CXICON
        n = u.GetSystemMetricsForDpi(metric, dpi)
        if n and n not in made:
            data = _dib(draw(best_size(n)))
            made[n] = u.CreateIconFromResourceEx(data, len(data), 1, 0x30000, n, n, 0)
        if made.get(n):
            u.SendMessageW(hwnd, 0x80, p(kind), p(made[n]))          # WM_SETICON
    return True


def use_app_id() -> bool:
    """Run from Python: its own taskbar button, not python.exe's. The .exe needs none (Windows goes by the exe), and one
    there would split the running button from existing pins and shortcuts, which have no such id."""
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return False
    try:
        import ctypes
        return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID) == 0
    except Exception:
        return False
