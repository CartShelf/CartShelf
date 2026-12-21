"""Draw the upright arcade cabinet (the arcade shelves' Systems-page console) in code. The arcade game board (the arcade
"cart", owner's pick A, 2026-11-26) first drawn here is now a lit 3D cart (2026-12-21): assets/shells/pcb.json +
tools/shellstudio/shapes/pcb.py, exported by `python -m tools.shellstudio.shapes.export pcb`.

The cabinet: from general knowledge, no photo, no logos, no text: a blank lit marquee, a dark screen, a control panel
(stick and six buttons), a coin door. Writes assets/consoles_drawn/arcade.png (systems.py / consoles' aliases wire it).

    python tools/draw_arcade.py
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

ROOT = Path(__file__).resolve().parent.parent
CONSOLES = ROOT / "assets" / "consoles_drawn"
S = 2                                 # drawn this many times bigger, then smoothed down


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def cabinet(height=440) -> pygame.Surface:
    h = height * S
    w = int(h * .48)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    side = (38, 34, 60)
    body = [(w * .10, 0), (w * .90, 0), (w * .90, h * .44), (w * .98, h * .56), (w * .90, h * .60), (w * .90, h), (w * .10, h),
            (w * .10, h * .60), (w * .02, h * .56), (w * .10, h * .44)]
    pygame.draw.polygon(s, side, body)
    pygame.draw.polygon(s, shade(side, 1.5), body, max(1, h // 160))
    mq = pygame.Rect(w * .14, h * .03, w * .72, h * .10)                # the marquee: lit, blank
    pygame.draw.rect(s, (250, 214, 120), mq, border_radius=h // 80)
    pygame.draw.rect(s, (255, 244, 200), mq.inflate(-mq.w * .1, -mq.h * .5), border_radius=h // 80)
    bez = pygame.Rect(w * .14, h * .15, w * .72, h * .28)
    pygame.draw.rect(s, (16, 16, 20), bez, border_radius=h // 60)
    scr = bez.inflate(-bez.w * .12, -bez.h * .14)
    for y in range(scr.h):                                              # a dark screen, a little light at the top
        t = y / max(1, scr.h - 1)
        pygame.draw.line(s, (int(34 - 14 * t), int(40 - 16 * t), int(62 - 22 * t)), (scr.x, scr.y + y), (scr.right - 1, scr.y + y))
    glare = pygame.Surface(scr.size, pygame.SRCALPHA)
    pygame.draw.polygon(glare, (255, 255, 255, 26), [(0, 0), (scr.w * .4, 0), (0, scr.h * .6)])
    s.blit(glare, scr.topleft)
    cp = [(w * .06, h * .52), (w * .94, h * .52), (w * .98, h * .58), (w * .02, h * .58)]     # control panel
    pygame.draw.polygon(s, (60, 56, 92), cp)
    pygame.draw.polygon(s, shade((60, 56, 92), 1.6), cp, max(1, h // 200))
    stick = (int(w * .24), int(h * .545))
    pygame.draw.line(s, (30, 30, 34), stick, (stick[0], stick[1] - h * .04), max(2, h // 120))
    pygame.draw.circle(s, (220, 50, 50), (stick[0], int(stick[1] - h * .045)), max(3, h // 70))
    for i in range(6):
        bx, by = w * (.48 + (i % 3) * .13), h * (.535 + (i // 3) * .025)
        pygame.draw.circle(s, ((240, 200, 60), (80, 170, 230), (230, 90, 120))[i % 3], (int(bx), int(by)), max(2, h // 110))
    door = pygame.Rect(w * .34, h * .70, w * .32, h * .16)              # the coin door
    pygame.draw.rect(s, (28, 28, 32), door, border_radius=h // 120)
    for k in range(2):
        sl = pygame.Rect(door.x + door.w * (.18 + k * .42), door.y + door.h * .25, door.w * .22, door.h * .5)
        pygame.draw.rect(s, (60, 60, 66), sl, border_radius=h // 200)
        pygame.draw.rect(s, (220, 60, 50), sl.inflate(-sl.w * .55, -sl.h * .3), border_radius=h // 300)
    return pygame.transform.smoothscale(s, (w // S, h // S))


def main() -> None:
    pygame.init()
    pygame.image.save(cabinet(), str(CONSOLES / "arcade.png"))
    print("saved", CONSOLES / "arcade.png")


if __name__ == "__main__":
    sys.exit(main())
