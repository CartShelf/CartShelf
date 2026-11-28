"""Other desks beside the wood one (owner, 2026-11-25): brushed metal, a drafting table, a cutting mat, a slate board.

Drawn in code like scene.desk_surface: one static picture per size, made once (ui.Renderer.background keeps it as "_desk").
Sizes are in the handheld's units (scale.px), so the PC's 1.5x is the same desk, only finer. Nothing copied, no text."""
import math
import random

import pygame

from . import scale
from .scale import px as P
from .scene import _shade, _vgrad


def _a(w, h):
    return pygame.Surface((w, h), pygame.SRCALPHA)


def finish(surf, w, h, lamp, glow=(255, 226, 190), edge=140):
    """The lamp pool and the darker edges every desk has (scene.desk_surface's own numbers)."""
    if lamp:
        light = _a(w, h)
        for i in range(18, 0, -1):
            r = pygame.Rect(0, 0, P(44 * i + 80), P(26 * i + 50))
            r.center = (w // 2, int(h * .48))
            pygame.draw.ellipse(light, (*glow, 5), r)
        surf.blit(light, (0, 0))
    v = _a(w, h)
    for k in range(40):
        pygame.draw.rect(v, (0, 0, 0, int(edge * (1 - k / 40) ** 2)), (P(k * 4), P(k * 3), w - P(k * 8), h - P(k * 6)), P(4))
    surf.blit(v, (0, 0))
    return surf


def _speckle(surf, rng, n, amount, size=1):
    w, h = surf.get_size()
    lay = _a(w, h)
    for _ in range(n):
        g = rng.random() < .5
        s = P(size)
        lay.fill((255, 255, 255, rng.randint(3, amount)) if g else (0, 0, 0, rng.randint(3, amount)),
                 (rng.randrange(w), rng.randrange(h), s, s))
    surf.blit(lay, (0, 0))


def _clouds(w, h, rng, colour, n, alpha, lo, hi, flat=1.0):
    """Soft blotches: drawn small, enlarged smoothly."""
    f = 8
    small = _a(max(1, w // f), max(1, h // f))
    for _ in range(n):
        r = P(rng.randint(lo, hi)) // f
        x, y = rng.randrange(small.get_width()), rng.randrange(small.get_height())
        one = _a(2 * r + 2, 2 * r + 2)
        for k in range(6, 0, -1):
            rr = pygame.Rect(0, 0, max(1, int(2 * r * k / 6)), max(1, int(2 * r * flat * k / 6)))
            rr.center = (r, r)
            pygame.draw.ellipse(one, (*colour, alpha), rr)
        small.blit(one, (x - r, y - r))
    return pygame.transform.smoothscale(small, (w, h))


def metal(w, h, colour=(88, 94, 102), lamp=True, seed=3):
    """Brushed steel: fine streaks along the desk, two soft reflections, a seam and four screws."""
    rng = random.Random(seed)
    s = pygame.Surface((w, h))
    s.blit(_vgrad(w, h, _shade(colour, 1.12), _shade(colour, .86)), (0, 0))
    for y in range(0, h, max(1, P(1))):
        f = rng.uniform(-9, 9)
        row = pygame.Surface((w, max(1, P(1))), pygame.SRCALPHA)
        row.fill((255, 255, 255, int(f)) if f > 0 else (0, 0, 0, int(-f)))
        s.blit(row, (0, y))
    lay = _a(w, h)
    for _ in range(int(w * h / 420 / (scale.S ** 2))):
        x, y, n = rng.randrange(-P(120), w), rng.randrange(h), P(rng.randint(20, 220))
        c = (255, 255, 255) if rng.random() < .55 else (0, 0, 0)
        pygame.draw.line(lay, (*c, rng.randint(5, 22)), (x, y), (x + n, y), 1)
    s.blit(lay, (0, 0))
    sheen = _a(w, h)
    for centre, width, power in ((.3, .22, 30), (.72, .16, 20)):
        for x in range(0, w, 2):
            d = abs(x / w - centre) / width
            if d < 1:
                pygame.draw.line(sheen, (255, 255, 255, int(power * (1 - d) ** 2)), (x - h // 6, h), (x + h // 6, 0), 3)
    s.blit(sheen, (0, 0))
    y = P(24)                                                       # the seam of the sheet
    for yy, a in ((0, 90), (1, 60)):
        pygame.draw.line(s, _shade(colour, .5), (0, y + yy), (w, y + yy))
    pygame.draw.line(s, _shade(colour, 1.35), (0, y + P(2)), (w, y + P(2)))
    for sx in (P(16), w - P(16)):
        for sy in (P(12), P(400)):
            pygame.draw.circle(s, _shade(colour, .55), (sx, sy + 1), P(7))
            pygame.draw.circle(s, _shade(colour, 1.25), (sx, sy), P(6))
            pygame.draw.circle(s, _shade(colour, .95), (sx, sy), P(5))
            an = rng.uniform(0, 3.1)
            d = (math.cos(an) * P(4), math.sin(an) * P(4))
            pygame.draw.line(s, _shade(colour, .4), (sx - d[0], sy - d[1]), (sx + d[0], sy + d[1]), max(1, P(1)))
    return finish(s, w, h, lamp, (235, 240, 255))


def blueprint(w, h, colour=(26, 66, 118), lamp=True, seed=5):
    """A drafting table: blue sheet, faint grid, a frame, an empty title block, pencilled shapes and guide lines."""
    rng = random.Random(seed)
    s = pygame.Surface((w, h))
    s.blit(_vgrad(w, h, _shade(colour, 1.1), _shade(colour, .88)), (0, 0))
    s.blit(_clouds(w, h, rng, (255, 255, 255), 60, 3, 60, 160), (0, 0))
    _speckle(s, rng, w * h // 220, 9)
    g = _a(w, h)
    step = 12
    for k in range(int(w / P(step)) + 2):
        x = P(k * step)
        pygame.draw.line(g, (255, 255, 255, 30 if k % 5 == 0 else 12), (x, 0), (x, h), 1)
    for k in range(int(h / P(step)) + 2):
        y = P(k * step)
        pygame.draw.line(g, (255, 255, 255, 30 if k % 5 == 0 else 12), (0, y), (w, y), 1)
    s.blit(g, (0, 0))
    d = _a(w, h)
    ink = (215, 232, 255)
    L = lambda p, q, a=80, t=1: pygame.draw.line(d, (*ink, a), (P(p[0]), P(p[1])), (P(q[0]), P(q[1])), max(1, P(t)))   # noqa: E731
    ws = int(w / scale.S)
    pygame.draw.rect(d, (*ink, 75), (P(14), P(12), w - P(28), P(398)), max(1, P(1)))
    pygame.draw.rect(d, (*ink, 45), (P(18), P(16), w - P(36), P(390)), max(1, P(1)))
    bx, by = ws - 206, 330                                           # the title block, its boxes empty
    for i, (x0, y0, x1, y1) in enumerate(((0, 0, 180, 68), (0, 0, 110, 68), (110, 0, 180, 34), (0, 22, 110, 45))):
        pygame.draw.rect(d, (*ink, 70 if i == 0 else 55), (P(bx + x0), P(by + y0), P(x1 - x0), P(y1 - y0)), max(1, P(1)))
    pygame.draw.rect(d, (*ink, 60), (P(40), P(40), P(150), P(84)), max(1, P(1)), border_radius=P(10))   # a made-up body, measured
    pygame.draw.circle(d, (*ink, 60), (P(70), P(82)), P(16), max(1, P(1)))
    pygame.draw.circle(d, (*ink, 45), (P(70), P(82)), P(6), max(1, P(1)))
    L((40, 138), (190, 138), 60)
    for x in (40, 190):
        L((x, 132), (x, 144), 60)
    L((40, 138), (46, 135), 60)
    L((40, 138), (46, 141), 60)
    L((190, 138), (184, 135), 60)
    L((190, 138), (184, 141), 60)
    for k in range(6):
        L((110 + k * 12, 50), (110 + k * 12, 114), 35)
    c = (ws - 130, 92)                                               # a compass drawing, top right
    for r, a in ((58, 70), (40, 50), (14, 60)):
        pygame.draw.circle(d, (*ink, a), (P(c[0]), P(c[1])), P(r), max(1, P(1)))
    for an in range(0, 360, 30):
        q = math.radians(an)
        L((c[0] + 14 * math.cos(q), c[1] + 14 * math.sin(q)), (c[0] + 58 * math.cos(q), c[1] + 58 * math.sin(q)), 40)
    for k in range(0, 14, 2):
        L((c[0] - 80 + k * 11, c[1]), (c[0] - 74 + k * 11, c[1]), 60)
    for k in range(9):                                                # loose guide lines, unfinished
        y = rng.randint(190, 400)
        x = rng.randint(20, max(20, ws - 120))
        L((x, y), (x + rng.randint(40, 110), y + rng.randint(-14, 14)), rng.randint(14, 34))
    s.blit(d, (0, 0))
    return finish(s, w, h, lamp, (225, 235, 255), 150)


def mat(w, h, colour=(28, 84, 66), lamp=True, seed=7):
    """A cutting mat: cm grid, ticked border, angle lines, a hanging hole, old knife cuts."""
    rng = random.Random(seed)
    s = pygame.Surface((w, h))
    s.blit(_vgrad(w, h, _shade(colour, 1.08), _shade(colour, .9)), (0, 0))
    _speckle(s, rng, w * h // 160, 10)
    g = _a(w, h)
    ws, hs = int(w / scale.S), int(h / scale.S)
    cm, x0, y0 = 24, 30, 26
    line = (190, 222, 196)
    for k in range(0, (ws - 2 * x0) // cm + 1):
        pygame.draw.line(g, (*line, 62 if k % 5 == 0 else 30), (P(x0 + k * cm), P(y0)), (P(x0 + k * cm), h - P(6)), 1)
    for k in range(0, (hs - y0) // cm + 1):
        pygame.draw.line(g, (*line, 62 if k % 5 == 0 else 30), (P(x0), P(y0 + k * cm)), (w - P(x0), P(y0 + k * cm)), 1)
    pygame.draw.rect(g, (*line, 110), (P(x0), P(y0), w - P(2 * x0), h), max(1, P(1)))
    for k in range(0, (ws - 2 * x0) // 5):                           # mm ticks outside the frame
        n = 9 if k % 5 == 0 else 5
        pygame.draw.line(g, (*line, 95), (P(x0 + k * cm / 5), P(y0 - n)), (P(x0 + k * cm / 5), P(y0 - 1)), 1)
    for k in range(0, (hs - y0) * 5 // cm):
        n = 9 if k % 5 == 0 else 5
        for left in (True, False):
            x = P(x0 - n) if left else w - P(x0 - 1)
            x2 = P(x0 - 1) if left else w - P(x0 - n)
            y = P(y0 + k * cm / 5)
            pygame.draw.line(g, (*line, 95), (x, y), (x2, y), 1)
    for deg in (45, 60):                                              # two angle guides
        q = math.radians(deg)
        pygame.draw.line(g, (*line, 46), (P(x0), P(y0 + 360)), (P(x0 + 520 * math.cos(q)), P(y0 + 360 - 520 * math.sin(q))), 1)
    pygame.draw.line(g, (*line, 46), (w - P(x0), P(y0 + 360)), (w - P(x0 + 360), P(y0)), 1)
    s.blit(g, (0, 0))
    cut = _a(w, h)
    for _ in range(26):                                               # old cuts
        x, y = rng.randrange(w), rng.randrange(h)
        an, n = rng.choice((0, 0, math.pi / 2, .7)) + rng.uniform(-.06, .06), P(rng.randint(18, 150))
        e = (x + n * math.cos(an), y + n * math.sin(an))
        pygame.draw.line(cut, (0, 0, 0, 46), (x, y), e, 1)
        pygame.draw.line(cut, (255, 255, 255, 18), (x, y + 1), (e[0], e[1] + 1), 1)
    s.blit(cut, (0, 0))
    return finish(s, w, h, lamp, (235, 255, 235))


def slate(w, h, colour=(52, 58, 60), lamp=True, seed=11):
    """A slate board: wiped chalk clouds, faint chalk strokes, dust along the top, a thin wooden rim."""
    rng = random.Random(seed)
    s = pygame.Surface((w, h))
    s.blit(_vgrad(w, h, _shade(colour, 1.08), _shade(colour, .9)), (0, 0))
    s.blit(_clouds(w, h, rng, (214, 220, 222), 50, 4, 60, 190, .45), (0, 0))
    _speckle(s, rng, w * h // 130, 9)
    d = _a(w, h)
    for _ in range(70):                                               # wiping strokes of the sponge
        x, y = rng.randrange(-P(60), w), rng.randrange(h)
        n, an = P(rng.randint(60, 260)), rng.uniform(-.16, .16)
        pygame.draw.line(d, (225, 230, 232, rng.randint(2, 7)), (x, y), (x + n * math.cos(an), y + n * math.sin(an)), P(rng.randint(3, 9)))
    s.blit(d, (0, 0))
    chalk = _a(w, h)

    def stroke(pts, a, t=2):
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            n = max(2, int(math.hypot(bx - ax, by - ay) / 1.4))
            for k in range(n):                                        # grainy: chalk skips on slate
                if rng.random() < .72:
                    x, y = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
                    chalk.fill((232, 236, 236, rng.randint(a // 2, a)), (P(x) + rng.randint(-1, 1), P(y) + rng.randint(-1, 1), P(t), P(t)))
    ws = int(w / scale.S)
    stroke([(40, 60), (96, 60), (96, 112), (40, 112), (40, 60)], 52)   # a few half-rubbed doodles: a box, a star, a spiral, steps
    star = [(ws - 96 + 30 * math.cos(math.radians(-90 + 144 * k)), 84 + 30 * math.sin(math.radians(-90 + 144 * k))) for k in range(6)]
    stroke(star, 52)
    stroke([(150 + (4 + k * .9) * math.cos(k / 3), 80 + (4 + k * .9) * math.sin(k / 3)) for k in range(34)], 40)
    stroke([(ws - 250 + k * 22, 120 - (k % 2) * 16) for k in range(6)], 40)
    for _ in range(12):
        x, y = rng.randint(20, max(20, ws - 120)), rng.randint(180, 390)
        stroke([(x, y), (x + rng.randint(30, 90), y + rng.randint(-8, 8))], 22, 1)
    s.blit(chalk, (0, 0))
    s.blit(_vgrad(w, P(9), (126, 86, 54), (84, 54, 32)), (0, 0))      # the wooden rim along the top
    s.fill((36, 24, 16), (0, P(9), w, max(1, P(2))))
    return finish(s, w, h, lamp, (240, 244, 255))


# id: (menu name, drawing); "wood" (scene.desk_surface, the desk's own wood) is not in here
STYLES = {"metal": ("Brushed metal", metal), "blueprint": ("Drafting table", blueprint), "mat": ("Cutting mat", mat), "slate": ("Slate board", slate)}
