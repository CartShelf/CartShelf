"""Ports cart (our own Deck-style shell): a dark bezel round the cover window with a thin light frame, the frame
a hair proud of the bezel (lit.shape_hook)."""
import pygame


def _rings(cart, mm, rect):
    s = rect(cart.spec["label"]["rect"])
    frame = s.inflate(mm(0.7), mm(0.7))                # the thin light frame round the cover
    bezel = s.inflate(mm(1.9), mm(1.9))                # the dark bezel between it and the well
    return frame, bezel


def height(cart, h, mm, rect):
    frame, bezel = _rings(cart, mm, rect)
    lip = pygame.Surface(h.get_size())
    lip.fill((0, 0, 0))
    pygame.draw.rect(lip, (14, 14, 14), bezel, border_radius=mm(2.0))
    pygame.draw.rect(lip, (10, 10, 10), frame, border_radius=mm(1.6))
    h.blit(lip, (0, 0), special_flags=pygame.BLEND_RGB_ADD)


def albedo(cart, alb, mm, rect):
    frame, bezel = _rings(cart, mm, rect)
    pygame.draw.rect(alb, (17, 17, 19, 255), bezel, mm(0.6), border_radius=mm(2.0))
    pygame.draw.rect(alb, (190, 190, 194, 255), frame, max(1, mm(0.3)), border_radius=mm(1.6))
