"""Draw the arcade game board (the arcade "cart", owner's pick A, 2026-11-26) and the upright cabinet (its Systems-page console) in
code. From general knowledge, no photo: no logos, no maker's marks, no text; a real board's photo would replace the guesses.

The board stands on its gold edge connector: green board, traces, vias, chips with pins (some ROMs with blank stickers), capacitors,
mounting holes, and a white paper sticker where the game's own label is printed (mode "rect"). The cabinet: a blank lit marquee, a
dark screen, a control panel (stick and six buttons), a coin door. Seeded: the same pixels every run.

Writes assets/carts/pcb.png, its "pcb" entry in assets/carts/carts.json, and assets/consoles_drawn/arcade.png (for the arcade
shelves' consoles; systems.py / consoles' aliases wire them, PC session).

    python tools/draw_arcade.py
"""
import json
import os
import random
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

ROOT = Path(__file__).resolve().parent.parent
CARTS = ROOT / "assets" / "carts"
CONSOLES = ROOT / "assets" / "consoles_drawn"
BOARD_MM = (240, 170)                 # about a full game board standing on its fingers (our own size: OWN_MM in art.py)
LABEL_MM = (62, 24, 116, 96)          # the paper sticker's print area (x, y, w, h) on the board
OUT_W = 600                           # the saved board's width (px); 2.5 px per mm
S = 2                                 # drawn this many times bigger, then smoothed down
GREEN, GREEN_D, GREEN_L = (28, 96, 58), (18, 66, 40), (52, 132, 82)
GOLD, GOLD_D = (214, 176, 84), (150, 116, 44)
BLACK, PIN, PAPER = (24, 24, 28), (168, 170, 176), (240, 236, 226)


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def board() -> pygame.Surface:
    mm = OUT_W / BOARD_MM[0] * S                                          # px per mm while drawing
    w, h = round(BOARD_MM[0] * mm), round(BOARD_MM[1] * mm)
    rng = random.Random(3)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    fingers = round(9 * mm)
    body = pygame.Rect(0, 0, w, h - fingers)
    pygame.draw.rect(s, GREEN, body, border_radius=round(2 * mm))
    lay = pygame.Surface((w, h), pygame.SRCALPHA)
    thin = max(1, round(mm / 3))
    for _ in range(int(w * h / (900 * (mm / 4) ** 2))):                  # traces
        x, y = rng.randrange(body.w), rng.randrange(body.h)
        n = round(rng.randrange(8, 60) * mm / 2)
        if rng.random() < .5:
            pygame.draw.line(lay, (*GREEN_L, 70), (x, y), (x + n, y), thin)
            pygame.draw.line(lay, (*GREEN_L, 70), (x + n, y), (x + n + 2 * mm, y + 2 * mm), thin)
        else:
            pygame.draw.line(lay, (*GREEN_L, 70), (x, y), (x, y + n), thin)
    for _ in range(int(w * h / (2600 * (mm / 4) ** 2))):                 # vias
        pygame.draw.circle(lay, (*GOLD_D, 150), (rng.randrange(body.w), rng.randrange(body.h)), max(1, round(mm / 2)))
    s.blit(lay, (0, 0))
    pygame.draw.rect(s, GREEN_D, body, max(1, round(mm / 2)), border_radius=round(2 * mm))
    lx, ly, lw, lh = [round(v * mm) for v in LABEL_MM]
    keep = pygame.Rect(lx - 2 * mm, ly - 2 * mm, lw + 4 * mm, lh + 4 * mm)
    inner = body.inflate(-4 * mm, -4 * mm)
    placed = []
    for _ in range(400):                                                 # chips with pins
        if len(placed) >= 22:
            break
        cw, ch = rng.choice((12, 16, 20, 26, 34)) * mm, rng.choice((6, 8, 10)) * mm
        if rng.random() < .3:
            cw, ch = ch, cw
        r = pygame.Rect(rng.randrange(round(3 * mm), max(round(4 * mm), round(body.w - cw - 3 * mm))),
                        rng.randrange(round(3 * mm), max(round(4 * mm), round(body.h - ch - 3 * mm))), round(cw), round(ch))
        room = r.inflate(3 * mm, 3 * mm)
        if room.colliderect(keep) or not inner.contains(room) or any(room.colliderect(p) for p in placed):
            continue
        placed.append(r)
        across = r.w >= r.h
        pin = max(1, round(mm / 2))
        for k in range(round(mm), (r.w if across else r.h) - round(mm), max(2, round(mm * 1.27))):
            if across:
                s.fill(PIN, (r.x + k, r.y - pin - 1, pin, pin + 1))
                s.fill(PIN, (r.x + k, r.bottom, pin, pin + 1))
            else:
                s.fill(PIN, (r.x - pin - 1, r.y + k, pin + 1, pin))
                s.fill(PIN, (r.right, r.y + k, pin + 1, pin))
        pygame.draw.rect(s, BLACK, r, border_radius=max(1, round(mm / 3)))
        pygame.draw.circle(s, (60, 60, 66), (r.x + round(2 * mm), r.y + round(2 * mm)), max(1, round(mm / 2)))
        if rng.random() < .35 and r.w > 10 * mm and r.h >= 8 * mm:          # a ROM: a small blank sticker
            st = r.inflate(-r.w * .3, -r.h * .3)
            s.fill((236, 232, 220), st)
            for q in range(2):
                s.fill((180, 176, 166), (st.x + mm, st.y + mm + q * mm * 2, st.w * (.7 - q * .25), max(1, round(mm / 3))))
    for _ in range(10):                                                  # capacitors
        cx, cy = rng.randrange(round(5 * mm), round(body.w - 5 * mm)), rng.randrange(round(5 * mm), round(body.h - 5 * mm))
        rr = round(rng.choice((3, 4, 5)) * mm)
        if pygame.Rect(cx - rr, cy - rr, 2 * rr, 2 * rr).colliderect(keep):
            continue
        pygame.draw.circle(s, (34, 40, 110), (cx, cy), rr)
        pygame.draw.circle(s, (70, 80, 170), (cx - rr // 3, cy - rr // 3), rr // 2)
        pygame.draw.circle(s, (200, 200, 210), (cx, cy), rr // 4)
    for cx, cy in ((4 * mm, 4 * mm), (body.w - 4 * mm, 4 * mm), (4 * mm, body.h - 4 * mm), (body.w - 4 * mm, body.h - 4 * mm)):
        pygame.draw.circle(s, GOLD, (round(cx), round(cy)), round(2.2 * mm))                         # mounting holes
        pygame.draw.circle(s, (0, 0, 0, 0), (round(cx), round(cy)), round(1.3 * mm))
    paper = pygame.Rect(lx - mm, ly - mm, lw + 2 * mm, lh + 2 * mm)       # the sticker: blank paper, the label prints here
    sh = pygame.Surface(paper.size, pygame.SRCALPHA)
    sh.fill((0, 0, 0, 70))
    s.blit(sh, paper.move(round(mm / 2), round(mm)).topleft)
    s.fill(PAPER, paper)
    fy = body.bottom                                                     # the edge connector
    s.fill(GREEN_D, (round(6 * mm), fy - round(mm), w - round(12 * mm), round(10 * mm)))
    k = round(7 * mm)
    while k < w - 8 * mm:
        s.fill(GOLD, (k, fy, round(2.4 * mm), round(8 * mm)))
        s.fill(shade(GOLD, 1.2), (k, fy, round(2.4 * mm), round(mm)))
        k += round(3.96 * mm)
    s.fill((0, 0, 0, 0), (w // 2 + round(20 * mm), fy, round(3 * mm), round(10 * mm)))   # the key notch
    return pygame.transform.smoothscale(s, (w // S, h // S))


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


def label_fractions() -> list:
    x, y, w, h = LABEL_MM
    return [round(x / BOARD_MM[0], 4), round(y / BOARD_MM[1], 4), round(w / BOARD_MM[0], 4), round(h / BOARD_MM[1], 4)]


def main() -> None:
    pygame.init()
    pygame.image.save(board(), str(CARTS / "pcb.png"))
    pygame.image.save(cabinet(), str(CONSOLES / "arcade.png"))
    spec_path = CARTS / "carts.json"
    raw = spec_path.read_bytes()
    spec = json.loads(raw.decode("utf-8"))
    spec["pcb"] = {"label": label_fractions(), "mode": "rect",
                   "source": "arcade game board drawn in code (tools/draw_arcade.py), no logos; owner's pick A 2026-11-26",
                   "slot": "the paper sticker in the middle of the board"}
    out = json.dumps(spec, indent=1)
    spec_path.write_bytes((out.replace("\n", "\r\n") if b"\r\n" in raw else out).encode("utf-8"))
    print("saved", CARTS / "pcb.png", CONSOLES / "arcade.png", spec["pcb"]["label"])


if __name__ == "__main__":
    sys.exit(main())
