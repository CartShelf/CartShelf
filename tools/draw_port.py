"""Draw RetroShelf's own Deck-style Ports cartridge shell in code. No logos.

A dark rounded cartridge with a top notch, a recessed label area with a thin light frame and a
bottom notch with an arrow. The window in the middle is see-through: the game's picture shows
through it. Writes assets/carts/port.png (600x900, transparent).

    python tools/draw_port.py
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

ROOT = Path(__file__).resolve().parent.parent
CARTS = ROOT / "assets" / "carts"
W, H, S = 600, 900, 3                      # output size, supersampling factor
WINDOW = pygame.Rect(62, 84, 476, 700)     # where the game's picture shows (output pixels)


def rr(surf, colour, rect, radius):
    pygame.draw.rect(surf, colour, [v * S for v in rect], border_radius=radius * S)


def shell() -> pygame.Surface:
    """The shell at W x H with a see-through hole where the picture goes."""
    big = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    rr(big, (52, 52, 56), (4, 4, 592, 892), 44)               # outer rim
    rr(big, (30, 30, 33), (10, 10, 580, 880), 40)             # body
    rr(big, (14, 14, 15), (196, 38, 208, 26), 8)              # top notch (recessed)
    rr(big, (22, 22, 24), (200, 42, 200, 18), 6)
    rr(big, (14, 14, 15), (36, 62, 528, 740), 30)             # label recess
    rr(big, (34, 34, 37), (42, 68, 516, 728), 26)
    rr(big, (16, 16, 18), (54, 78, 492, 712), 19)             # bezel around the picture
    rr(big, (196, 196, 200), (59, 81, 482, 706), 17)          # thin light frame
    # bottom notch with an arrow
    pygame.draw.polygon(big, (18, 18, 20), [(v[0] * S, v[1] * S) for v in
                        ((236, 820), (364, 820), (346, 838), (308, 874), (292, 874), (254, 838))])
    pygame.draw.polygon(big, (8, 8, 9), [(264 * S, 828 * S), (336 * S, 828 * S), (300 * S, 864 * S)])
    # subtle top highlight on the body
    hl = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    rr(hl, (255, 255, 255, 12), (14, 14, 572, 22), 38)
    big.blit(hl, (0, 0))
    # cut the window
    hole = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    rr(hole, (255, 255, 255, 255), tuple(WINDOW), 16)
    big.blit(hole, (0, 0), special_flags=pygame.BLEND_RGBA_SUB)
    return pygame.transform.smoothscale(big, (W, H))


def main():
    pygame.init()
    pygame.display.set_mode((1, 1))
    pygame.image.save(shell(), str(CARTS / "port.png"))
    print(f"wrote {CARTS / 'port.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
