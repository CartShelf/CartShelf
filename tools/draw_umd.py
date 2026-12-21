"""Draw the PSP UMD template in code (2026-11-22, owner chose "A, smoky black UMD"). No logos.

A smoky black shell (square top, big rounded bottom corners), grip lines at the top and a round
window low in the middle showing a silver disc with a dark hub. The game's disc scan (Skraper's
PSP "labels" are round UMD scans) is printed into the window in art's "window" mode (WINDOWS["umd"]
= hub and print edge as fractions of the window's width). Writes assets/carts/umd.png (lit in 3D since 0.9.17, + umd.over.png) and the
"umd" entry in assets/carts/carts.json.

    python tools/draw_umd.py
"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

ROOT = Path(__file__).resolve().parent.parent
CARTS = ROOT / "assets" / "carts"
W, H, S = 456, 474, 2
SHELL, EDGE, HUB = (44, 44, 50), (24, 24, 28), (30, 30, 34)
CX, CY, R = W // 2, int(H * 0.56), int(W * 0.42)      # the window (centre, radius)


def draw() -> pygame.Surface:
    big = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    body = pygame.Rect(0, 0, W * S, H * S)
    corners = dict(border_top_left_radius=21 * S, border_top_right_radius=21 * S,
                   border_bottom_left_radius=146 * S, border_bottom_right_radius=146 * S)
    pygame.draw.rect(big, EDGE, body, **corners)
    inner = {k: v - 4 * S for k, v in corners.items()}
    pygame.draw.rect(big, SHELL, body.inflate(-9 * S, -9 * S), **inner)
    for i in range(4):                                              # grip lines at the top
        y = (24 + i * 9) * S
        pygame.draw.line(big, EDGE, ((CX - 60) * S, y), ((CX + 60) * S, y), 3 * S)
    pygame.draw.circle(big, (206, 208, 214), (CX * S, CY * S), R * S)      # silver disc
    pygame.draw.circle(big, HUB, (CX * S, CY * S), int(R * 0.36) * S)        # hub
    pygame.draw.circle(big, (70, 70, 76), (CX * S, CY * S), int(R * 0.36) * S, 2 * S)
    pygame.draw.circle(big, EDGE, (CX * S, CY * S), R * S, 6 * S)            # window rim
    return pygame.transform.smoothscale(big, (W, H))


def lit() -> pygame.Surface:
    """draw() lit in 3D (2026-12-21, 0.9.17: tools/shellstudio/lit_disc.py): what assets/carts/umd.png holds."""
    sys.path.insert(0, str(ROOT / "tools"))
    from shellstudio import lit_disc
    return lit_disc.face("umd")


def lit_over() -> pygame.Surface:
    """The light over the print (assets/carts/umd.over.png, laid over every label by art._over)."""
    sys.path.insert(0, str(ROOT / "tools"))
    from shellstudio import lit_disc
    return lit_disc.over_layer("umd")


def main() -> None:
    pygame.init()
    pygame.image.save(lit(), str(CARTS / "umd.png"))
    pygame.image.save(lit_over(), str(CARTS / "umd.over.png"))
    spec_path = CARTS / "carts.json"
    raw = spec_path.read_bytes()
    spec = json.loads(raw.decode("utf-8"))
    spec["umd"] = {"label": [round((CX - R) / W, 4), round((CY - R) / H, 4), round(2 * R / W, 4), round(2 * R / H, 4)],
                   "mode": "window",
                   "source": "PSP UMD drawn in code (tools/draw_umd.py), no logos; owner chose \"A, smoky black "
                             "UMD\" 2026-11-22",
                   "slot": "the round window; the disc scan is printed inside it"}
    out = json.dumps(spec, indent=1)
    spec_path.write_bytes((out.replace("\n", "\r\n") if b"\r\n" in raw else out).encode("utf-8"))
    print("saved", CARTS / "umd.png", spec["umd"]["label"])


if __name__ == "__main__":
    sys.exit(main())
