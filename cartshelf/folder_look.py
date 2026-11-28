"""A custom folder's picture on the Systems page (folders.py, owner 2026-11-22): a file folder drawn in code, in the
folder's colour, with a few papers sticking out and its name printed on the front. No picture files."""
from __future__ import annotations

import pygame

from .art import ellipsize, font, text

ASPECT = 1.25          # width / height


def draw(name: str, colour, height: int) -> pygame.Surface:
    h = max(24, int(height))
    w = int(h * ASPECT)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    colour = tuple(int(c) for c in colour)[:3]
    dark = tuple(int(c * 0.78) for c in colour)
    k = h / 300
    r = max(3, int(16 * k))
    pygame.draw.rect(s, dark, (0, int(14 * k), int(w * 0.42), int(40 * k)), border_radius=max(3, int(12 * k)))   # tab
    pygame.draw.rect(s, dark, (0, int(34 * k), w, h - int(34 * k)), border_radius=r)                            # back
    for i in range(3):                                                                                        # papers
        pygame.draw.rect(s, (236, 232, 222), (int((24 + i * 14) * k), int((46 - i * 4) * k),
                                              w - int((60 + i * 28) * k), int(60 * k)), border_radius=max(2, int(6 * k)))
    front = int(70 * k)
    pygame.draw.rect(s, colour, (0, front, w, h - front), border_radius=r)                                      # front
    pygame.draw.line(s, tuple(min(255, int(c * 1.12)) for c in colour), (r, front + 2), (w - r, front + 2), max(1, int(3 * k)))
    ink = (40, 34, 26) if sum(colour) > 330 else (240, 236, 226)
    size = max(10, int(h * 0.12))
    label = text(size, ellipsize(name, font(size), int(w * 0.86)), ink)
    s.blit(label, ((w - label.get_width()) // 2, front + (h - front - label.get_height()) // 2))
    return s


def picture(data_dir, shelf_id: str, height: int):
    """The folder `shelf_id`'s picture, or None if there's no such folder."""
    from . import folders
    if not folders.is_folder(shelf_id):
        return None
    fid = shelf_id[len(folders.PREFIX):]
    for f in folders.load(data_dir)["folders"]:
        if f["id"] == fid:
            return draw(f["name"], f["colour"], height)
    return None
