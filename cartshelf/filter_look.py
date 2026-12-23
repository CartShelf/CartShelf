"""Drawing for shelf filters (items 5a + 10; owner-approved mock-up item5_10_filters_status_mock.png): the "Show on this
shelf" picker (hold R1) and the gold chip on a filtered shelf. Sizes through scale.px (identical on the handheld)."""
from __future__ import annotations

import pygame

from . import gpu_layers
from .art import text
from .scale import px as P

CREAM, INK, GREY, GOLD = (244, 238, 224), (24, 24, 30), (170, 172, 182), (236, 190, 70)
_cache: dict = {}


def draw_picker(c, options, sel: int) -> None:
    """The picker panel on the right: a title, then one row per filter, the chosen one in cream."""
    w, pitch = P(250), P(34)
    h = pitch * len(options) + P(52)
    key = ("panel", w, h)
    panel = _cache.get(key)
    if panel is None:
        panel = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(panel, (20, 20, 28, 236), panel.get_rect(), border_radius=P(14))
        panel.blit(text(P(15), "Show on this shelf", GREY), (P(18), P(14)))
        _cache[key] = panel
    x, y0 = c.get_width() - w - P(24), P(40)
    c.blit(panel, (x, y0))
    for i, (_, label) in enumerate(options):
        y = y0 + P(44) + i * pitch
        if i == sel:
            pygame.draw.rect(c, CREAM, (x + P(10), y - P(2), w - P(20), pitch - P(4)), border_radius=P(8))
        c.blit(text(P(16), label, INK if i == sel else CREAM), (x + P(22), y + P(4)))


def draw_chip(c, words: str) -> None:
    """The gold chip top left of a filtered shelf."""
    t = text(P(15), words, INK)
    r = pygame.Rect(P(20), P(18), t.get_width() + P(26), P(30))
    gpu_layers.sketch(c, r, lambda s, dx, dy: pygame.draw.rect(s, GOLD, r.move(dx, dy), border_radius=r.h // 2))
    c.blit(t, (r.x + P(13), r.centery - t.get_height() // 2))
