"""Three made-up 90s demo games, their labels drawn in code (no picture loaded, nothing traced; title lettering: Windows' Impact and Arial
Black drawn INTO the pictures, as the earlier demo labels): DUSKRIDGE (adventure), CUBELOOM (puzzle), VOLTFIST (fighting). Owner-approved
examples 2026-11-28. Every label shape the demo uses (sizes as assets/demo_labels):
    python tools/draw_demo_labels90.py OUTDIR  ->  <title>--<shape>.png
The app's own demo games use them (assets/demo_labels; owner 2026-11-28), as do the web demo and the videos."""
import math
import os
import random
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

pygame.init()
S = 2                                                     # drawn twice as big, smoothed down
SHAPES = {"tall": (440, 680), "square": (560, 610), "squat": (640, 550), "hucard": (640, 460), "board": (640, 498), "wide": (640, 328),
          "strip": (640, 272), "disc": (600, 600), "pico8": (640, 640), "switchcard": (631, 640)}
BASE = (536, 510)                                         # the square label's scene area: fixed sizes are drawn for it, scaled with k


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def grad(w, h, stops):
    s = pygame.Surface((w, h))
    for y in range(h):
        t = y / max(1, h - 1)
        for i in range(len(stops) - 1):
            a, ca = stops[i]
            b, cb = stops[i + 1]
            if a <= t <= b:
                q = (t - a) / max(1e-6, b - a)
                s.fill(tuple(int(ca[j] + (cb[j] - ca[j]) * q) for j in range(3)), (0, y, w, 1))
                break
    return s


def halftone(s, rect, colour, step, rmax, fade_down=True):
    x0, y0, w, h = rect
    step = max(2, int(step))
    for y in range(int(y0), int(y0 + h), step):
        q = 1 - (y - y0) / h if fade_down else (y - y0) / h
        r = rmax * q
        if r < .6:
            continue
        for x in range(int(x0) + (step // 2 if (y // step) % 2 else 0), int(x0 + w), step):
            pygame.draw.circle(s, colour, (x, y), r)


def chrome(words, size, top, mid, bottom, outline, extrude, font="impact"):
    """Impact lettering: a three-stop gradient face, a thick outline, a 3D extrude down-right, a thin white shine."""
    f = pygame.font.SysFont(font, size)
    mask = f.render(words, True, (255, 255, 255))
    w, h = mask.get_size()
    o, depth = max(2, size // 11), max(3, size // 9)
    out = pygame.Surface((w + 2 * o + depth + 4, h + 2 * o + depth + 4), pygame.SRCALPHA)
    shape = pygame.mask.from_surface(mask)
    edge = shape.to_surface(setcolor=(*outline, 255), unsetcolor=(0, 0, 0, 0))
    ext = shape.to_surface(setcolor=(*extrude, 255), unsetcolor=(0, 0, 0, 0))
    step = max(1, o // 2)
    for d in range(depth, 0, -1):
        for dx in range(-o, o + 1, step):
            for dy in range(-o, o + 1, step):
                if dx * dx + dy * dy <= o * o:
                    out.blit(edge, (o + d + dx, o + d + dy))
        out.blit(ext, (o + d, o + d))
    for dx in range(-o, o + 1):
        for dy in range(-o, o + 1):
            if dx * dx + dy * dy <= o * o:
                out.blit(edge, (o + dx, o + dy))
    face = grad(w, h, ((0, top), (.5, mid), (.52, shade(mid, .86)), (1, bottom)))
    fm = shape.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
    face_a = pygame.Surface((w, h), pygame.SRCALPHA)
    face_a.blit(face, (0, 0))
    face_a.blit(fm, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    out.blit(face_a, (o, o))
    shine = shape.to_surface(setcolor=(255, 255, 255, 150), unsetcolor=(0, 0, 0, 0))
    band = pygame.Surface((w, h), pygame.SRCALPHA)
    band.fill((255, 255, 255, 255), (0, int(h * .2), w, max(1, size // 22)))
    shine.blit(band, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    out.blit(shine, (o, o))
    return out


def star(s, x, y, r, col, width):
    for a in range(4):
        ang = a * math.pi / 4
        pygame.draw.line(s, col, (x - math.cos(ang) * r, y - math.sin(ang) * r), (x + math.cos(ang) * r, y + math.sin(ang) * r), max(1, int(width)))


# -- DUSKRIDGE ---------------------------------------------------------------------------------------------------------------

def dusk_scene(aw, ah, k):
    u = S * k
    s = pygame.Surface((aw, ah))
    s.blit(grad(aw, ah, ((0, (26, 14, 58)), (.42, (120, 30, 110)), (.66, (236, 84, 74)), (.8, (255, 170, 70)), (1, (255, 200, 110)))), (0, 0))
    dots = pygame.Surface((aw, ah), pygame.SRCALPHA)
    halftone(dots, (0, 0, aw, int(ah * .45)), (255, 120, 190, 70), 14 * u, 4.2 * u)
    s.blit(dots, (0, 0))
    rng = random.Random(7)
    for _ in range(38):
        pygame.draw.circle(s, (255, 240, 220), (rng.randrange(aw), rng.randrange(max(1, int(ah * .32)))), max(1, int(rng.choice((1, 1, 2)) * u)))
    r = int(min(aw * .26, ah * .30))
    cx, cy = int(aw * .50), int(ah * .60)
    sun = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
    sun.blit(grad(2 * r, 2 * r, ((0, (255, 246, 160)), (.6, (255, 170, 70)), (1, (240, 80, 90)))), (0, 0))
    m = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
    pygame.draw.circle(m, (255, 255, 255, 255), (r, r), r)
    for q in range(6):
        m.fill((0, 0, 0, 0), (0, int(r * (1.0 + q * .16)), 2 * r, max(1, int((3 + q * 1.6) * u))))
    sun.blit(m, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    s.blit(sun, (cx - r, cy - r))
    for col, peaks in (((150, 50, 120), ((0, .74), (.16, .64), (.33, .73), (.52, .66), (.76, .72), (1, .65))),
                       ((96, 30, 96), ((0, .82), (.24, .74), (.44, .83), (.66, .76), (.88, .82), (1, .78)))):
        pygame.draw.polygon(s, col, [(0, ah)] + [(aw * x, ah * y) for x, y in peaks] + [(aw, ah)])
    tw = 30 * u                                                                       # the spire, sized with the label, on its cliff
    tx = aw * .74
    tower = [(tx - tw * .6, ah * .78), (tx - tw * .3, ah * .40), (tx - tw * .4, ah * .36), (tx, ah * .30), (tx + tw * .4, ah * .36),
             (tx + tw * .3, ah * .40), (tx + tw * .6, ah * .78)]
    cliff = [(aw * .58, ah), (aw * .62, ah * .80), (aw * .70, ah * .76), (aw * .86, ah * .77), (aw * .93, ah * .84), (aw, ah * .82), (aw, ah)]
    pygame.draw.polygon(s, (44, 14, 52), cliff)
    pygame.draw.polygon(s, (44, 14, 52), tower)
    for wy in (.48, .60):
        pygame.draw.rect(s, (255, 200, 110), (tx - 3 * u, ah * wy, 6 * u, 10 * u))
    pygame.draw.line(s, (44, 14, 52), (tx, ah * .30), (tx, ah * .24), max(1, int(3 * u)))
    pygame.draw.polygon(s, (255, 90, 90), [(tx, ah * .24), (tx + 20 * u, ah * .255), (tx, ah * .27)])
    pygame.draw.polygon(s, (24, 8, 30), [(0, ah), (0, ah * .78), (aw * .10, ah * .74), (aw * .22, ah * .76), (aw * .30, ah * .84), (aw * .38, ah)])
    hx, hy, hero = aw * .18, ah * .745, (24, 8, 30)
    pygame.draw.polygon(s, hero, [(hx - 10 * u, hy), (hx - 6 * u, hy - 46 * u), (hx + 6 * u, hy - 46 * u), (hx + 11 * u, hy)])
    pygame.draw.circle(s, hero, (int(hx), int(hy - 54 * u)), max(1, int(8 * u)))
    pygame.draw.polygon(s, hero, [(hx - 6 * u, hy - 44 * u), (hx - 40 * u, hy - 20 * u), (hx - 30 * u, hy - 14 * u), (hx - 46 * u, hy - 4 * u), (hx - 8 * u, hy - 10 * u)])
    pygame.draw.line(s, hero, (hx + 4 * u, hy - 42 * u), (hx + 20 * u, hy - 70 * u), max(1, int(5 * u)))
    pygame.draw.line(s, (230, 236, 255), (hx + 20 * u, hy - 70 * u), (hx + 34 * u, hy - 118 * u), max(1, int(4 * u)))
    star(s, hx + 34 * u, hy - 118 * u, 16 * u, (255, 255, 230), 2 * u)
    for bx, by in ((.50, .20), (.56, .24), (.46, .26)):
        x, y = aw * bx, ah * by
        pygame.draw.lines(s, (40, 14, 50), False, [(x - 9 * u, y), (x, y + 4 * u), (x + 9 * u, y)], max(1, int(2 * u)))
    return s


def dusk_title():
    return pygame.transform.rotate(chrome("DUSKRIDGE", 118 * S, (255, 250, 200), (255, 196, 60), (230, 70, 40), (22, 10, 40), (120, 30, 60)), 3)


# -- CUBELOOM ----------------------------------------------------------------------------------------------------------------

def cube(s, cx, cy, size, top, left, right, edge=(10, 28, 44)):
    h = size * .5
    t = [(cx, cy - size), (cx + size, cy - h), (cx, cy), (cx - size, cy - h)]
    l = [(cx - size, cy - h), (cx, cy), (cx, cy + size), (cx - size, cy + h)]
    r = [(cx, cy), (cx + size, cy - h), (cx + size, cy + h), (cx, cy + size)]
    for face, col in ((l, left), (r, right), (t, top)):
        pygame.draw.polygon(s, col, face)
        pygame.draw.polygon(s, edge, face, max(2, int(size / 14)))
    pygame.draw.line(s, shade(top, 1.25), t[3], t[0], max(1, int(size / 18)))


ORANGE = ((255, 200, 120), (250, 130, 40), (190, 80, 20))
TEAL = ((140, 245, 230), (30, 190, 180), (10, 120, 120))
GOLD = ((255, 240, 140), (250, 190, 50), (200, 120, 30))
GREEN = ((170, 255, 170), (60, 210, 120), (30, 140, 90))


def cube_scene(aw, ah, k):
    u = S * k
    s = pygame.Surface((aw, ah))
    s.blit(grad(aw, ah, ((0, (8, 60, 72)), (.36, (20, 170, 170)), (.62, (190, 240, 90)), (.63, (10, 28, 44)), (1, (4, 14, 26)))), (0, 0))
    dots = pygame.Surface((aw, ah), pygame.SRCALPHA)
    halftone(dots, (0, 0, aw, int(ah * .5)), (255, 160, 60, 70), 14 * u, 4 * u)
    s.blit(dots, (0, 0))
    horizon = int(ah * .625)
    for q in range(14):
        y = horizon + (ah - horizon) * (q / 13) ** 1.8
        pygame.draw.line(s, (255, 150, 50), (0, y), (aw, y), max(1, int(u * (1 + q / 6))))
    for q in range(-14, 15):
        pygame.draw.line(s, (255, 150, 50), (aw / 2 + q * aw * .02, horizon), (aw / 2 + q * aw * .20, ah), max(1, int(u)))
    glow = pygame.Surface((aw, max(1, int(30 * u))), pygame.SRCALPHA)
    for y in range(glow.get_height()):
        pygame.draw.line(glow, (255, 220, 90, int(120 * (1 - y / glow.get_height()) ** 2)), (0, y), (aw, y))
    s.blit(glow, (0, horizon - 2 * u))
    rng = random.Random(11)
    mem = pygame.Surface((aw, ah), pygame.SRCALPHA)
    for (x, y, col) in ((.10, .40, (255, 140, 40)), (.84, .14, (255, 255, 255)), (.08, .10, (255, 230, 90))):
        pygame.draw.lines(mem, (*col, 230), False, [(aw * x + q * 12 * u, ah * y + (8 * u if q % 2 else 0)) for q in range(6)], max(1, int(4 * u)))
    for q in range(3):
        x0, y0 = aw * (.70 + q * .02), ah * (.42 + q * .05)
        pygame.draw.lines(mem, (255, 230, 90, 200), False, [(x0 + i * 4 * u, y0 + math.sin(i * .9) * 6 * u) for i in range(14)], max(1, int(3 * u)))
    for _ in range(30):
        pygame.draw.circle(mem, (255, 255, 255, rng.randint(90, 200)), (rng.randrange(aw), rng.randrange(max(1, int(ah * .55)))), max(1, int(rng.choice((2, 3)) * u)))
    s.blit(mem, (0, 0))
    c = min(34 * u, ah * .12)
    bx, by = aw * .50, ah * .86
    for level, row in enumerate((((-2, TEAL), (0, ORANGE), (2, GOLD)), ((-1, GREEN), (1, TEAL)), ((0, ORANGE),))):
        for dx, cols in row:
            cube(s, bx + dx * c, by - level * c * 1.5, c, *cols)
    for (x, y, cols, size) in ((.16, .52, ORANGE, 22), (.86, .56, TEAL, 26)):
        sz = min(size * u, ah * .09)
        cube(s, aw * x, ah * y, sz, *cols)
        for q in range(3):
            pygame.draw.line(s, (255, 255, 255), (aw * x - (8 - q * 8) * u, ah * y - sz - (10 + q * 8) * u),
                             (aw * x - (8 - q * 8) * u, ah * y - sz - (26 + q * 8) * u), max(1, int(2 * u)))
    for (x, y) in ((.58, .54), (.32, .66), (.90, .40)):
        star(s, aw * x, ah * y, 12 * u, (255, 255, 230), 2 * u)
    return s


def cube_title():
    f = pygame.font.SysFont("arialblack", 74 * S)
    tiles = (((255, 140, 40), (190, 80, 20)), ((30, 190, 180), (10, 120, 120)), ((190, 240, 90), (110, 160, 40)), ((255, 220, 90), (200, 150, 30)))
    size, gap, depth, line = 80 * S, 8 * S, 16 * S, 4 * S
    out = pygame.Surface((4 * size + 3 * gap + depth + 26 * S + 8 * S, 2 * size + 14 * S + depth + 8 * S + 4 * S), pygame.SRCALPHA)
    for row, word in enumerate(("CUBE", "LOOM")):
        for i, ch in enumerate(word):
            face, side = tiles[(i + row) % len(tiles)]
            x = 4 * S + row * 26 * S + i * (size + gap)
            y = depth + 4 * S + row * (size + 14 * S) + (8 * S if (i + row) % 2 else 0) - 4 * S
            pygame.draw.polygon(out, side, [(x + size, y), (x + size + depth, y - depth), (x + size + depth, y + size - depth), (x + size, y + size)])
            pygame.draw.polygon(out, tuple(min(255, v + 40) for v in face), [(x, y), (x + depth, y - depth), (x + size + depth, y - depth), (x + size, y)])
            pygame.draw.rect(out, face, (x, y, size, size))
            pygame.draw.rect(out, (10, 28, 44), (x, y, size, size), line)
            pygame.draw.lines(out, (10, 28, 44), False, [(x, y), (x + depth, y - depth), (x + size + depth, y - depth), (x + size + depth, y + size - depth),
                                                         (x + size, y + size)], line)
            g, sh = f.render(ch, True, (10, 28, 44)), f.render(ch, True, (255, 255, 255))
            gx, gy = x + (size - g.get_width()) // 2, y + (size - g.get_height()) // 2 - 2 * S
            out.blit(sh, (gx - 3 * S, gy - 3 * S))
            out.blit(g, (gx, gy))
    return out


# -- VOLTFIST ----------------------------------------------------------------------------------------------------------------

def fighter(s, x, y, k, col, kick):
    def L(a, b, w):
        pygame.draw.line(s, col, a, b, max(1, int(w)))
        for p in (a, b):
            pygame.draw.circle(s, col, (int(p[0]), int(p[1])), max(1, int(w / 2)))

    def torso(hip, neck, top, low):
        dx, dy = neck[0] - hip[0], neck[1] - hip[1]
        n = math.hypot(dx, dy) or 1
        px, py = -dy / n, dx / n
        pygame.draw.polygon(s, col, [(hip[0] + px * low, hip[1] + py * low), (neck[0] + px * top, neck[1] + py * top),
                                     (neck[0] - px * top, neck[1] - py * top), (hip[0] - px * low, hip[1] - py * low)])
    if kick:
        hip, neck = (x, y - 76 * k), (x - 30 * k, y - 132 * k)
        torso(hip, neck, 30 * k, 18 * k)
        pygame.draw.circle(s, col, (int(neck[0] - 12 * k), int(neck[1] - 22 * k)), max(1, int(18 * k)))
        L(hip, (x + 96 * k, y - 104 * k), 26 * k)
        pygame.draw.ellipse(s, col, (x + 88 * k, y - 118 * k, 34 * k, 22 * k))
        L(hip, (x - 30 * k, y - 38 * k), 26 * k)
        L((x - 30 * k, y - 38 * k), (x - 6 * k, y - 6 * k), 22 * k)
        L(neck, (x + 18 * k, y - 150 * k), 20 * k)
        pygame.draw.circle(s, col, (int(x + 22 * k), int(y - 154 * k)), max(1, int(14 * k)))
        L(neck, (x - 72 * k, y - 112 * k), 20 * k)
        pygame.draw.circle(s, col, (int(x - 76 * k), int(y - 110 * k)), max(1, int(14 * k)))
        pygame.draw.polygon(s, col, [(x - 40 * k, y - 160 * k), (x - 86 * k, y - 176 * k), (x - 46 * k, y - 148 * k)])
    else:
        hip, neck = (x, y - 80 * k), (x + 6 * k, y - 140 * k)
        torso(hip, neck, 34 * k, 20 * k)
        pygame.draw.circle(s, col, (int(neck[0] + 4 * k), int(neck[1] - 24 * k)), max(1, int(19 * k)))
        L(hip, (x - 38 * k, y - 38 * k), 27 * k)
        L((x - 38 * k, y - 38 * k), (x - 50 * k, y), 23 * k)
        L(hip, (x + 34 * k, y - 40 * k), 27 * k)
        L((x + 34 * k, y - 40 * k), (x + 46 * k, y), 23 * k)
        for fx, fy in ((-46, -150), (-24, -132)):
            L(neck, (x + (fx + 10) * k, y + (fy + 34) * k), 20 * k)
            L((x + (fx + 10) * k, y + (fy + 34) * k), (x + fx * k, y + fy * k), 19 * k)
            pygame.draw.circle(s, col, (int(x + fx * k), int(y + fy * k)), max(1, int(15 * k)))
        for fx in (-56, 52):
            pygame.draw.ellipse(s, col, (x + (fx - 14) * k, y - 10 * k, 36 * k, 14 * k))


def volt_scene(aw, ah, k):
    u = S * k
    s = pygame.Surface((aw, ah))
    s.blit(grad(aw, ah, ((0, (30, 6, 10)), (.45, (170, 20, 30)), (.75, (255, 120, 30)), (1, (255, 200, 60)))), (0, 0))
    cx, cy = aw * .5, ah * .62
    rays = pygame.Surface((aw, ah), pygame.SRCALPHA)
    reach = max(aw, ah) * 1.4
    for q in range(48):
        a, wdt = q * math.pi * 2 / 48, (.035 if q % 2 else .018)
        pygame.draw.polygon(rays, (255, 230, 120, 70 if q % 2 else 40), [(cx, cy), (cx + math.cos(a - wdt) * reach, cy + math.sin(a - wdt) * reach),
                                                                         (cx + math.cos(a + wdt) * reach, cy + math.sin(a + wdt) * reach)])
    s.blit(rays, (0, 0))
    dots = pygame.Surface((aw, ah), pygame.SRCALPHA)
    halftone(dots, (0, int(ah * .55), aw, int(ah * .45)), (40, 0, 10, 90), 12 * u, 4.5 * u, fade_down=False)
    s.blit(dots, (0, 0))
    floor = int(ah * .93)
    pygame.draw.rect(s, (40, 6, 14), (0, floor, aw, ah - floor))
    pygame.draw.line(s, (255, 200, 60), (0, floor), (aw, floor), max(1, int(3 * u)))
    rng = random.Random(5)
    fk = min(1.25 * u, ah * .78 / 176)                                               # the fighters fit the height
    a, b = (aw * .49, ah * .26), (aw * .53, ah * .86)                                  # the volt between them (no VS: owner 2026-11-28)
    pts = [a] + [(a[0] + (b[0] - a[0]) * t / 7 + rng.uniform(-18, 18) * u, a[1] + (b[1] - a[1]) * t / 7 + rng.uniform(-10, 10) * u) for t in range(1, 7)] + [b]
    pygame.draw.lines(s, (255, 255, 255), False, pts, max(2, int(11 * u)))
    pygame.draw.lines(s, (120, 220, 255), False, pts, max(1, int(6 * u)))
    gap = max(aw * .24, 120 * fk)                                                     # wide labels: the two further apart
    fighter(s, aw / 2 - gap, floor, fk, (18, 4, 8), True)
    fighter(s, aw / 2 + gap, floor, fk, (18, 4, 8), False)
    for _ in range(14):
        ang, d = rng.uniform(0, 6.28), rng.uniform(40, 120) * u
        x, y = cx + math.cos(ang) * d, ah * .5 + math.sin(ang) * d * .6
        pygame.draw.line(s, (255, 240, 150), (x, y), (x + math.cos(ang) * 12 * u, y + math.sin(ang) * 12 * u), max(1, int(3 * u)))
    return s


def volt_title():
    return pygame.transform.rotate(chrome("VOLTFIST", 120 * S, (255, 255, 230), (255, 200, 40), (220, 30, 30), (18, 4, 8), (100, 8, 16)), 5)


GAMES = {
    "duskridge": (dusk_scene, dusk_title, (40, 14, 56), (255, 196, 60), (236, 84, 74), (255, 214, 160)),
    "cubeloom": (cube_scene, cube_title, (8, 30, 44), (30, 190, 180), (255, 140, 40), (220, 250, 170)),
    "voltfist": (volt_scene, volt_title, (36, 6, 12), (255, 200, 40), (220, 30, 30), (255, 220, 160)),
}


def label(game: str, shape: str) -> pygame.Surface:
    """One label: the series frame, the scene, the title fitted on top, the bottom band. A disc: no frame or band (the app cuts the circle and
    its hole); the title narrower, in the chord above the hole."""
    scene_fn, title_fn, band_bg, line1, line2, pill = GAMES[game]
    W, H = SHAPES[shape]
    w, h = W * S, H * S
    disc = shape == "disc"
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    if disc:
        art = pygame.Rect(0, 0, w, h)
        band_h = 0
    else:
        r = max(6, int(min(w, h) * .03))
        pygame.draw.rect(out, (16, 10, 26), (0, 0, w, h), border_radius=r)
        pygame.draw.rect(out, (250, 246, 236), (int(r * .33), int(r * .33), w - int(r * .66), h - int(r * .66)), border_radius=int(r * .8))
        m = int(r * .66)
        band_h = int(min(76 * S, h * .14))
        art = pygame.Rect(m, m, w - 2 * m, h - 2 * m - band_h - m)
    k = min(art.w / (BASE[0] * S), art.h / (BASE[1] * S))
    out.blit(scene_fn(art.w, art.h, k), art.topleft)
    t = title_fn()
    wide = W / H
    room_w = w * (.70 if disc else .94)
    room_h = h * (.30 if disc else (.42 if wide > 1.8 else .30 if wide > 1.1 else .22))
    q = min(room_w / t.get_width(), room_h / t.get_height())
    t = pygame.transform.smoothscale(t, (max(1, int(t.get_width() * q)), max(1, int(t.get_height() * q))))
    ty = int(h * .12) if disc else art.y + int(art.h * .03)
    out.blit(t, ((w - t.get_width()) // 2, ty))
    if band_h:
        band = pygame.Rect(art.x, art.bottom + m // 2, art.w, band_h)
        pygame.draw.rect(out, band_bg, band, border_radius=max(2, band_h // 12))
        lh = max(2, band_h // 15)
        out.fill(line1, (band.x, band.y + lh, band.w, lh))
        out.fill(line2, (band.x, band.y + 3 * lh, band.w, lh))
        pw, ph = int(band.w * .2), max(4, band_h // 4)
        for x in (band.x + band.w * .06, band.right - band.w * .06 - pw):
            pygame.draw.rect(out, pill, (x, band.y + band_h * .55, pw, ph), border_radius=ph // 2)
    return pygame.transform.smoothscale(out, (W, H))


if __name__ == "__main__":
    pygame.display.set_mode((8, 8))
    if len(sys.argv) < 2:
        sys.exit("usage: python tools/draw_demo_labels90.py OUTDIR   (the app's: assets/demo_labels)")
    d = sys.argv[1]
    os.makedirs(d, exist_ok=True)
    for g in GAMES:
        for shape in SHAPES:
            pygame.image.save(label(g, shape), os.path.join(d, f"{g}--{shape}.png"))
    print("ok", len(GAMES) * len(SHAPES))
