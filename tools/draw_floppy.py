"""Draw the 5.25" floppy disk template in code (2026-11-22, C64; owner chose "A, floppy disk"). No logos.

A black square sleeve with a paper label at the top, the hub ring and hole, the oval read window,
the index hole and the write-protect notch (all see-through). The game's label is printed onto
the paper label (mode "rect"). Writes assets/carts/floppy.png and the "floppy" entry in
assets/carts/carts.json.

    python tools/draw_floppy.py
"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

ROOT = Path(__file__).resolve().parent.parent
CARTS = ROOT / "assets" / "carts"
U = 1.52                      # the mock-up was 300 px square
W = H = round(300 * U)
S = 2
PRINT = (30, 20, 240, 102)    # where the label prints (mock-up px), inside the paper (26, 16, 248, 110)


def p(v):
    return round(v * U * S)


def draw() -> pygame.Surface:
    b = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    pygame.draw.rect(b, (28, 28, 32), (0, 0, W * S, H * S), border_radius=p(6))
    pygame.draw.rect(b, (40, 40, 46), (p(4), p(4), p(292), p(292)), border_radius=p(5))
    pygame.draw.rect(b, (240, 238, 232), (p(26), p(16), p(248), p(110)), border_radius=p(3))   # paper label
    pygame.draw.circle(b, (120, 100, 70), (p(150), p(168)), p(34))             # hub ring
    clear = (0, 0, 0, 0)
    pygame.draw.circle(b, clear, (p(150), p(168)), p(22))                       # hub hole
    pygame.draw.rect(b, clear, (p(136), p(214), p(28), p(74)), border_radius=p(14))   # read window
    pygame.draw.circle(b, clear, (p(104), p(172)), p(5))                        # index hole
    pygame.draw.rect(b, clear, (W * S - p(10), p(52), p(10), p(18)))            # write-protect notch
    return pygame.transform.smoothscale(b, (W, H))


def main() -> None:
    pygame.init()
    pygame.image.save(draw(), str(CARTS / "floppy.png"))
    spec_path = CARTS / "carts.json"
    raw = spec_path.read_bytes()
    spec = json.loads(raw.decode("utf-8"))
    x, y, w, h = PRINT
    spec["floppy"] = {"label": [round(x / 300, 4), round(y / 300, 4), round(w / 300, 4), round(h / 300, 4)],
                      "mode": "rect",
                      "source": "5.25in floppy disk drawn in code (tools/draw_floppy.py), no logos; C64, owner chose "
                                "\"A, floppy disk\" 2026-11-22",
                      "slot": "the paper label at the top of the sleeve"}
    out = json.dumps(spec, indent=1)
    spec_path.write_bytes((out.replace("\n", "\r\n") if b"\r\n" in raw else out).encode("utf-8"))
    print("saved", CARTS / "floppy.png", spec["floppy"]["label"])


if __name__ == "__main__":
    sys.exit(main())
