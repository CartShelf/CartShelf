"""5.25in floppy: the paper label the game prints on (flat paper, no sticker step), and the brown disk showing
through the sleeve's hub opening, read window and index hole (lit.shape_hook). Sizes in mm on the 133.35 mm
sleeve."""
import pygame

PAPER = [11.56, 7.11, 110.24, 48.9]
HUB = (66.68, 74.68)
MEDIA, MEDIA_D, RING = (92, 74, 50), (66, 52, 34), (150, 128, 92)


def _parts(mm, rect):
    c = (mm(HUB[0]), mm(HUB[1]))
    return {"paper": rect(PAPER), "hub": (c, mm(15.1)), "ring": (c, mm(13.2)), "hole": (c, mm(9.78)),
            "window": rect([60.45, 95.1, 12.45, 32.9]), "index": ((mm(46.2), mm(76.5)), mm(2.3))}


def height(cart, h, mm, rect):
    p = _parts(mm, rect)
    up = pygame.Surface(h.get_size())
    up.fill((0, 0, 0))
    pygame.draw.rect(up, (6, 6, 6), p["paper"], border_radius=mm(0.8))                # the paper sheet
    h.blit(up, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    down = pygame.Surface(h.get_size())
    down.fill((0, 0, 0))
    pygame.draw.rect(down, (8, 8, 8), rect(cart.spec["label"]["rect"]))                # print = paper (no step)
    pygame.draw.circle(down, (40, 40, 40), *p["hub"])                                  # the disk, under the sleeve
    pygame.draw.circle(down, (28, 28, 28), *p["ring"])                                 # its hub ring, a bit higher
    pygame.draw.rect(down, (44, 44, 44), p["window"], border_radius=p["window"].w // 2)
    pygame.draw.circle(down, (44, 44, 44), *p["index"])
    h.blit(down, (0, 0), special_flags=pygame.BLEND_RGB_SUB)


def albedo(cart, alb, mm, rect):
    p = _parts(mm, rect)
    lab = rect(cart.spec["label"]["rect"])
    paper = pygame.Surface(p["paper"].size, pygame.SRCALPHA)
    paper.fill((236, 233, 224, 255))
    paper.fill((0, 0, 0, 0), lab.move(-p["paper"].x, -p["paper"].y))
    alb.blit(paper, p["paper"])
    pygame.draw.circle(alb, (*MEDIA, 255), *p["hub"])
    pygame.draw.circle(alb, (*RING, 255), *p["ring"])
    pygame.draw.circle(alb, (*MEDIA_D, 255), p["ring"][0], p["ring"][1], max(1, mm(0.5)))
    pygame.draw.rect(alb, (*MEDIA, 255), p["window"], border_radius=p["window"].w // 2)
    pygame.draw.circle(alb, (*MEDIA, 255), *p["index"])
    pygame.draw.circle(alb, (12, 10, 8, 255), p["index"][0], max(1, p["index"][1] // 2))


def face(cart, out, lx, ly):
    """The disk's oxide has a soft sheen in the read window, nearer the light's end."""
    k = cart.k
    w = pygame.Rect(*[round(v * k) for v in (60.45, 95.1, 12.45, 32.9)])
    band = pygame.Surface(w.size)
    band.fill((0, 0, 0))
    y = int(w.h * (0.5 + 0.35 * ly))
    for i in range(w.h):
        v = int(26 * max(0.0, 1 - abs(i - y) / (w.h * 0.35)) ** 2)
        pygame.draw.line(band, (v, v, v), (0, i), (w.w, i))
    m = pygame.Surface(w.size, pygame.SRCALPHA)
    pygame.draw.rect(m, (255, 255, 255, 255), m.get_rect(), border_radius=w.w // 2)
    band.blit(m, (0, 0), special_flags=pygame.BLEND_RGB_MIN)
    out.blit(band, w, special_flags=pygame.BLEND_RGB_ADD)
