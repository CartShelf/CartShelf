"""Our own logo-free Deck-style cartridge with a cover inside (Ports).

The shell drawing is the one in the older port cart maker (owner's design, 2026-11-20/22):
600x900, the cover shows through WINDOW (62,84,476,700). Nothing here comes from Valve.
"""
from __future__ import annotations

import io
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402
from cartshelf import one_pixel  # noqa: E402,F401 - the guard round pygame's smoothscale

W, H, S = 600, 900, 3          # output size, supersampling factor
WINDOW = pygame.Rect(62, 84, 476, 700)   # where the cover shows (output pixels)

_cache = {}


def _rr(surf, colour, rect, radius):
    pygame.draw.rect(surf, colour, [v * S for v in rect], border_radius=radius * S)


def shell():
    """Shell at W x H with a see-through hole where the cover goes."""
    if "shell" in _cache:
        return _cache["shell"]
    big = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    _rr(big, (52, 52, 56), (4, 4, 592, 892), 44)               # outer rim
    _rr(big, (30, 30, 33), (10, 10, 580, 880), 40)             # body
    _rr(big, (14, 14, 15), (196, 38, 208, 26), 8)              # top notch (recessed)
    _rr(big, (22, 22, 24), (200, 42, 200, 18), 6)
    _rr(big, (14, 14, 15), (36, 62, 528, 740), 30)             # label recess
    _rr(big, (34, 34, 37), (42, 68, 516, 728), 26)
    _rr(big, (16, 16, 18), (54, 78, 492, 712), 19)             # bezel around the cover
    _rr(big, (196, 196, 200), (59, 81, 482, 706), 17)          # thin light frame
    pygame.draw.polygon(big, (18, 18, 20), [(v[0] * S, v[1] * S) for v in
                        ((236, 820), (364, 820), (346, 838), (308, 874), (292, 874), (254, 838))])
    pygame.draw.polygon(big, (8, 8, 9), [(264 * S, 828 * S), (336 * S, 828 * S), (300 * S, 864 * S)])
    hl = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    _rr(hl, (255, 255, 255, 12), (14, 14, 572, 22), 38)
    big.blit(hl, (0, 0))
    hole = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    _rr(hole, (255, 255, 255, 255), tuple(WINDOW), 16)
    big.blit(hole, (0, 0), special_flags=pygame.BLEND_RGBA_SUB)
    _cache["shell"] = pygame.transform.smoothscale(big, (W, H))
    return _cache["shell"]


def window_mask():
    if "mask" not in _cache:
        big = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
        _rr(big, (255, 255, 255, 255), tuple(WINDOW), 16)
        _cache["mask"] = pygame.transform.smoothscale(big, (W, H))
    return _cache["mask"]


def cart(cover_bytes: bytes) -> pygame.Surface:
    """The cover (PNG / JPEG bytes) filling the window, cropped, inside the shell."""
    init()
    cover = pygame.image.load(io.BytesIO(cover_bytes)).convert_alpha()
    cw, ch = cover.get_size()
    k = max(WINDOW.w / cw, WINDOW.h / ch)
    cover = pygame.transform.smoothscale(cover, (max(1, round(cw * k)), max(1, round(ch * k))))
    pic = pygame.Surface((W, H), pygame.SRCALPHA)
    pic.fill((16, 16, 18, 255), WINDOW)                     # behind see-through covers
    pic.blit(cover, (WINDOW.centerx - cover.get_width() // 2, WINDOW.centery - cover.get_height() // 2))
    pic.blit(window_mask(), (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    pic.blit(shell(), (0, 0))
    return pic


def save_png(surface: pygame.Surface, path) -> None:
    path = str(path)
    tmp = path + ".part.png"
    pygame.image.save(surface, tmp)
    from cartshelf import safe_fs
    safe_fs.replace(tmp, path)   # retried: Windows may hold the file a moment


def init() -> None:
    """pygame without a window (the helper's own window is tkinter)."""
    if not pygame.get_init():
        pygame.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((1, 1), pygame.HIDDEN if hasattr(pygame, "HIDDEN") else 0)
