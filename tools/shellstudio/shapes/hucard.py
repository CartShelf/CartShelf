"""PC Engine card: the gold contact pins inside the dark chip window, a hair proud and catching the light
(lit.shape_hook)."""
import pygame

GOLD, GOLD_D = (200, 164, 82), (150, 116, 50)


def _pins(cart, mm, rect):
    win = rect(cart.spec["marks"][0]["rect"])
    y0, ph = win.bottom - mm(3.6), mm(2.4)
    n = 30
    x0, span = win.x + mm(1.7), win.w - mm(3.4)
    return [pygame.Rect(round(x0 + i * span / n), y0, mm(0.6), ph) for i in range(n)]


def height(cart, h, mm, rect):
    lay = pygame.Surface(h.get_size())
    lay.fill((0, 0, 0))
    for p in _pins(cart, mm, rect):
        pygame.draw.rect(lay, (12, 12, 12), p, border_radius=mm(0.2))
    h.blit(lay, (0, 0), special_flags=pygame.BLEND_RGB_ADD)


def albedo(cart, alb, mm, rect):
    for p in _pins(cart, mm, rect):
        pygame.draw.rect(alb, (*GOLD, 255), p, border_radius=mm(0.2))
        pygame.draw.rect(alb, (*GOLD_D, 255), p.inflate(0, -p.h // 2).move(0, p.h // 4), 1)


def face(cart, out, lx, ly):
    """Metal: a soft bright band across the pins on the side the light comes from."""
    pins = _pins(cart, lambda v: round(v * cart.k), lambda r: pygame.Rect(*[round(v * cart.k) for v in r]))
    glint(out, pins, lx)


def glint(out, pins, lx):
    for p in pins:
        t = (p.centerx / out.get_width() - 0.5) * 2
        a = max(0.0, 1 - abs(t - lx * 0.8)) ** 2
        if a > 0.02:
            glow = pygame.Surface(p.size)
            v = int(70 * a)
            glow.fill((v, v, int(v * 0.8)))
            out.blit(glow, p, special_flags=pygame.BLEND_RGB_ADD)
