"""Arcade game board (the arcade "cart", owner's pick A 2026-11-26), lit in 3D (lit.shape_hook). From general
knowledge, no photo: no logos, no maker's marks, no text. The board, traces, vias, chips with pins (some ROMs with
blank stickers), capacitors, mounting rings and the gold edge connector are drawn here (moved from
tools/draw_arcade.py, same seeded layout); the spec gives the outline, holes and key notch. Chips and capacitors
stand up from the board, the paper sticker lies flat on it, and the gold fingers catch the light."""
import random

import pygame

BOARD_MM = (240, 170)
GREEN, GREEN_D, GREEN_L = (28, 96, 58), (18, 66, 40), (52, 132, 82)
GOLD, GOLD_D = (214, 176, 84), (150, 116, 44)
BLACK, PIN, PAPER = (24, 24, 28), (168, 170, 176), (240, 236, 226)


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def _board(cart):
    """(colour layer, raised parts [(kind, rect or (centre, r))], finger rects), drawn once per Cart3D."""
    got = getattr(cart, "_pcb", None)
    if got:
        return got
    mm = cart.k                                                           # px per mm at lit's supersample
    w, h = round(BOARD_MM[0] * mm), round(BOARD_MM[1] * mm)
    rng = random.Random(3)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    fingers = round(9 * mm)
    body = pygame.Rect(0, 0, w, h - fingers)
    parts = []
    pygame.draw.rect(s, GREEN, body, border_radius=round(2 * mm))
    lay = pygame.Surface((w, h), pygame.SRCALPHA)
    thin = max(1, round(mm / 3))
    traces = []
    for _ in range(int(w * h / (900 * (mm / 4) ** 2))):                  # traces
        x, y = rng.randrange(body.w), rng.randrange(body.h)
        n = round(rng.randrange(8, 60) * mm / 2)
        if rng.random() < .5:
            traces += [((x, y), (x + n, y)), ((x + n, y), (x + n + 2 * mm, y + 2 * mm))]
        else:
            traces.append(((x, y), (x, y + n)))
    for a, b in traces:
        pygame.draw.line(lay, (*GREEN_L, 70), a, b, thin)
    for _ in range(int(w * h / (2600 * (mm / 4) ** 2))):                 # vias
        pygame.draw.circle(lay, (*GOLD_D, 150), (rng.randrange(body.w), rng.randrange(body.h)), max(1, round(mm / 2)))
    s.blit(lay, (0, 0))
    lx, ly, lw, lh = [round(v * mm) for v in cart.spec["label"]["rect"]]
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
        parts.append(("chip", r))
        across = r.w >= r.h
        pin = max(1, round(mm / 2))
        for k in range(round(mm), (r.w if across else r.h) - round(mm), max(2, round(mm * 1.27))):
            pins = ((r.x + k, r.y - pin - 1, pin, pin + 1), (r.x + k, r.bottom, pin, pin + 1)) if across else \
                   ((r.x - pin - 1, r.y + k, pin + 1, pin), (r.right, r.y + k, pin + 1, pin))
            for p in pins:
                s.fill(PIN, p)
                parts.append(("pin", pygame.Rect(p)))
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
        parts.append(("cap", ((cx, cy), rr)))
        pygame.draw.circle(s, (34, 40, 110), (cx, cy), rr)
        pygame.draw.circle(s, (70, 80, 170), (cx - rr // 3, cy - rr // 3), rr // 2)
        pygame.draw.circle(s, (200, 200, 210), (cx, cy), rr // 4)
    for mk in cart.spec["marks"]:                                        # gold rings round the mounting holes
        if mk.get("type") == "hole":
            pygame.draw.circle(s, GOLD, (round(mk["x"] * mm), round(mk["y"] * mm)), round(2.2 * mm))
    paper = pygame.Rect(lx - mm, ly - mm, lw + 2 * mm, lh + 2 * mm)       # the sticker's paper margin
    margin = pygame.Surface(paper.size, pygame.SRCALPHA)
    margin.fill((*PAPER, 255))
    margin.fill((0, 0, 0, 0), (round(mm), round(mm), lw, lh))
    s.blit(margin, paper)
    parts.append(("paper", paper))
    fy = body.bottom                                                     # the edge connector
    s.fill(GREEN_D, (round(6 * mm), fy - round(mm), w - round(12 * mm), round(10 * mm)))
    golds = []
    k = round(7 * mm)
    while k < w - 8 * mm:
        g = pygame.Rect(k, fy, round(2.4 * mm), round(8 * mm))
        s.fill(GOLD, g)
        s.fill(shade(GOLD, 1.2), (k, fy, round(2.4 * mm), round(mm)))
        golds.append(g)
        k += round(3.96 * mm)
    cart._pcb = (s, parts, golds, traces)
    return cart._pcb


def height(cart, h, mm, rect):
    _, parts, golds, traces = _board(cart)
    up = pygame.Surface(h.get_size())
    up.fill((0, 0, 0))
    for a, b in traces:                                                  # copper traces under the solder mask
        pygame.draw.line(up, (4, 4, 4), a, b, max(1, mm(0.3)))
    for kind, r in parts:
        if kind == "chip":
            pygame.draw.rect(up, (70, 70, 70), r, border_radius=mm(0.4))
        elif kind == "pin":
            up.fill((30, 30, 30), r)
        elif kind == "cap":
            for i in range(6, 0, -1):                                    # a dome: rings rising to the middle
                pygame.draw.circle(up, (40 + 12 * (6 - i),) * 3, r[0], max(1, r[1] * i // 6))
        elif kind == "paper":
            pygame.draw.rect(up, (6, 6, 6), r)
    for g in golds:
        up.fill((6, 6, 6), g)
    h.blit(up, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    down = pygame.Surface(h.get_size())
    down.fill((0, 0, 0))
    pygame.draw.rect(down, (8, 8, 8), rect(cart.spec["label"]["rect"]))  # the print is the paper (no step)
    h.blit(down, (0, 0), special_flags=pygame.BLEND_RGB_SUB)


def albedo(cart, alb, mm, rect):
    s = _board(cart)[0]
    lab = rect(cart.spec["label"]["rect"])
    keep = alb.subsurface(lab).copy()                                    # the game's label stays on top
    alb.blit(s, (0, 0))
    alb.blit(keep, lab)


def face(cart, out, lx, ly):
    """The gold fingers: a bright sweep on the side the light comes from."""
    golds = _board(cart)[2]
    W = out.get_width()
    for g in golds:
        t = (g.centerx / W - 0.5) * 2
        a = max(0.0, 1 - abs(t - lx * 0.9) * 1.2) ** 2
        if a > 0.02:
            v = int(80 * a)
            band = pygame.Surface((g.w, g.h // 2))
            band.fill((v, v, int(v * 0.7)))
            out.blit(band, (g.x, g.y), special_flags=pygame.BLEND_RGB_ADD)
