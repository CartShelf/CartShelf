"""WonderSwan lit cart (2026-12-22): the board's end below the label, with its 48 bare gold contacts
(lit.shape_hook). The light on the metal is the PC Engine card's."""
import pygame

from . import hucard

COUNT, PITCH, WIDE = 48, 1.25, 0.85          # the real connector: 48 pads, 1.25 mm apart


def _pins(cart, mm, rect):
    x, y, w, h = cart.spec["marks"][0]["rect"]
    x0 = x + (w - COUNT * PITCH) / 2 + (PITCH - WIDE) / 2
    return [rect([x0 + i * PITCH, y + 3.2, WIDE, h - 3.7]) for i in range(COUNT)]


def height(cart, h, mm, rect):
    lay = pygame.Surface(h.get_size())
    lay.fill((0, 0, 0))
    for p in _pins(cart, mm, rect):
        pygame.draw.rect(lay, (10, 10, 10), p)
    h.blit(lay, (0, 0), special_flags=pygame.BLEND_RGB_ADD)


def albedo(cart, alb, mm, rect):
    W, well, st = cart.spec["size_mm"][0], cart.spec["recess"]["rect"], cart.spec["label"]["rect"]
    tint = pygame.Surface(alb.get_size(), pygame.SRCALPHA)      # the green board shows a little through the clear plastic
    pygame.draw.rect(tint, (70, 118, 92, 70), rect([1.2, well[1] - 0.5, W - 2.4, well[3] + 1.0]), border_radius=mm(1.0))
    pygame.draw.rect(tint, (0, 0, 0, 0), rect(st), border_radius=mm(0.8))
    alb.blit(tint, (0, 0))
    x, y, w, _ = cart.spec["marks"][0]["rect"]
    for i in range(COUNT):                   # the row of plated holes above the contacts
        if i % 5 not in (1, 2):
            pygame.draw.circle(alb, (*hucard.GOLD_D, 255), (mm(x + 1.2 + i * PITCH), mm(y + (1.1 if i % 2 else 1.9))), max(1, mm(0.22)))
    for p in _pins(cart, mm, rect):
        pygame.draw.rect(alb, (*hucard.GOLD, 255), p)


def face(cart, out, lx, ly):
    k = cart.k
    hucard.glint(out, _pins(cart, None, lambda r: pygame.Rect(*[round(v * k) for v in r])), lx)
