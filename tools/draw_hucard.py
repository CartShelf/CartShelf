"""Draw the PC Engine HuCard template in code (2026-11-22, owner chose "pins at bottom B").

Our own drawing, no logos: a white card (real HuCard front ~0.79 wide/tall), moulded grip ridges at
the top, the label recess below them, and the dark chip window with gold contact pins at the
bottom, pointing into the console's slot. Writes assets/carts/hucard.png and the "hucard" entry in
assets/carts/carts.json (label rect as fractions).

    python tools/draw_hucard.py
"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

ROOT = Path(__file__).resolve().parent.parent
CARTS = ROOT / "assets" / "carts"
W, H = 456, 576                       # the mock-up's 380 x 480, x1.2 (other carts are ~520 high)
S = 2                                 # drawn at 2x, then smoothed
WHITE, EDGE, RIDGE, CHIP, GOLD = (236, 234, 228), (196, 192, 184), (204, 200, 192), (26, 26, 30), (196, 160, 78)
RECESS = (222, 219, 212)
LABEL = pygame.Rect(31, 84, W - 62, 283)          # the label area (mock-up's 26,70,328,236 x1.2)
CHIP_R = pygame.Rect(26, H - 22 - 168, W - 52, 168)


def draw() -> pygame.Surface:
    big = pygame.Surface((W * S, H * S), pygame.SRCALPHA)
    R = lambda r: pygame.Rect(r[0] * S, r[1] * S, r[2] * S, r[3] * S)    # noqa: E731
    pygame.draw.rect(big, EDGE, R((0, 0, W, H)), border_radius=26 * S)
    pygame.draw.rect(big, WHITE, R((5, 5, W - 10, H - 10)), border_radius=23 * S)
    for i in range(6):                                    # moulded grip ridges at the top
        y = (30 + i * 7) * S
        pygame.draw.line(big, RIDGE, ((W // 2 - 72) * S, y), ((W // 2 + 72) * S, y), 2 * S)
    pygame.draw.rect(big, RECESS, R(LABEL.inflate(4, 4)), border_radius=13 * S)    # label recess
    pygame.draw.rect(big, (150, 146, 140), R(LABEL.inflate(4, 4)), 1 * S, border_radius=13 * S)
    pygame.draw.rect(big, CHIP, R(CHIP_R), border_radius=17 * S)                   # chip window
    py = CHIP_R.bottom - 36
    for i in range(30):                                   # gold contact pins, pointing down
        x = CHIP_R.x + 17 + i * (CHIP_R.w - 34) / 30
        pygame.draw.rect(big, GOLD, (round(x * S), py * S, 6 * S, 24 * S), border_radius=2 * S)
    return pygame.transform.smoothscale(big, (W, H))


def main() -> None:
    pygame.init()
    pygame.image.save(draw(), str(CARTS / "hucard.png"))
    spec_path = CARTS / "carts.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec["hucard"] = {
        "label": [round(LABEL.x / W, 4), round(LABEL.y / H, 4), round(LABEL.w / W, 4), round(LABEL.h / H, 4)],
        "mode": "rect",
        "source": "PC Engine HuCard drawn in code (tools/draw_hucard.py), no logos; owner chose option B "
                  "(pins at the bottom) 2026-11-22",
        "slot": "label recess between the top ridges and the chip window",
    }
    crlf = b"\r\n" in spec_path.read_bytes()             # keep the file's line endings
    out = json.dumps(spec, indent=1)
    spec_path.write_bytes((out.replace("\n", "\r\n") if crlf else out).encode("utf-8"))
    print("saved", CARTS / "hucard.png", spec["hucard"]["label"])


if __name__ == "__main__":
    sys.exit(main())
