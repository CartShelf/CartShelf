"""Draw the silver CD template in code (2026-11-22, PC Engine CD; owner chose "A, full label":
silver, the label printed over the whole face, clear hub). No logos.

Writes assets/carts/cd.png (lit in 3D since 0.9.17, + cd.over.png) (512 x 512) and the "cd" entry in assets/carts/carts.json. The printed
face runs between art.RINGS["cd"] (hub radius 80 px, print edge 248 px of 512) and the hole is
art.HOLES["cd"] (30 px), so the label is printed in "ring" mode like the PS1 disc.

    python tools/draw_cd.py
"""
import json
import math
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

ROOT = Path(__file__).resolve().parent.parent
CARTS = ROOT / "assets" / "carts"
D, S = 512, 2
HUB, HOLE = 80, 30


def draw() -> pygame.Surface:
    R = D * S // 2
    c = (R, R)
    big = pygame.Surface((D * S, D * S), pygame.SRCALPHA)
    for r in range(R, 0, -1):                                     # brushed silver
        v = int(196 + 26 * math.sin(r / R * 9))
        pygame.draw.circle(big, (v, v, min(255, v + 6), 255), c, r)
    for k, col in enumerate([(255, 180, 200), (180, 220, 255), (200, 255, 200)]):   # faint rainbow sheen
        sheen = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        o = R // 3 - k * 20
        pygame.draw.arc(sheen, (*col, 60), (o, o, R * 4 // 3 + k * 40, R * 4 // 3 + k * 40), 0.6, 1.4, 18 * S)
        big.blit(sheen, (0, 0))
    pygame.draw.circle(big, (214, 216, 222, 235), c, HUB * S)        # clear plastic hub
    pygame.draw.circle(big, (176, 178, 186, 255), c, HUB * S, 2 * S)
    pygame.draw.circle(big, (190, 192, 200, 255), c, (HOLE + 14) * S, 1 * S)
    pygame.draw.circle(big, (0, 0, 0, 0), c, HOLE * S)              # the hole
    pygame.draw.circle(big, (150, 150, 158, 255), c, R - S, 2 * S)  # outer edge
    return pygame.transform.smoothscale(big, (D, D))


def lit() -> pygame.Surface:
    """draw() lit in 3D (2026-12-21, 0.9.17: tools/shellstudio/lit_disc.py): what assets/carts/cd.png holds."""
    sys.path.insert(0, str(ROOT / "tools"))
    from shellstudio import lit_disc
    return lit_disc.face("cd")


def lit_over() -> pygame.Surface:
    """The light over the print (assets/carts/cd.over.png, laid over every label by art._over)."""
    sys.path.insert(0, str(ROOT / "tools"))
    from shellstudio import lit_disc
    return lit_disc.over_layer("cd")


def main() -> None:
    pygame.init()
    pygame.image.save(lit(), str(CARTS / "cd.png"))
    pygame.image.save(lit_over(), str(CARTS / "cd.over.png"))
    spec_path = CARTS / "carts.json"
    raw = spec_path.read_bytes()
    spec = json.loads(raw.decode("utf-8"))
    spec["cd"] = {"label": [0, 0, 1, 1], "mode": "ring",
                  "source": "silver CD drawn in code (tools/draw_cd.py), no logos; PC Engine CD, owner chose "
                            "\"A, full label\" 2026-11-22"}
    out = json.dumps(spec, indent=1)
    spec_path.write_bytes((out.replace("\n", "\r\n") if b"\r\n" in raw else out).encode("utf-8"))
    print("saved", CARTS / "cd.png")


if __name__ == "__main__":
    sys.exit(main())
