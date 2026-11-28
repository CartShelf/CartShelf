"""Pictures for people (the owner's approval shots), kept small: the shelf at RetroShelf's real size,
a contact sheet of several shells, and an overlay of a shell on a reference photo. Sessions should
prefer measure / compare's numbers and use these only when a person needs to see something."""
from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

from . import render

SHELF_H, NEIGHBOUR = 224, 0.72          # cartshelf/ui.py MAX_H; a dimmed neighbour's share of it
BG = (24, 24, 30)


def fill_crop(pic: pygame.Surface, size) -> pygame.Surface:
    """`pic` scaled to cover `size`, centred and cropped (how a label sits in the label rect)."""
    w, h = size
    k = max(w / pic.get_width(), h / pic.get_height())
    big = pygame.transform.smoothscale(pic, (max(1, round(pic.get_width() * k)), max(1, round(pic.get_height() * k))))
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(big, ((w - big.get_width()) // 2, (h - big.get_height()) // 2))
    return out


def with_label(spec, shell: pygame.Surface, label: pygame.Surface | None) -> pygame.Surface:
    """A copy of the shell with a sample label in its label rect (preview only)."""
    out = shell.copy()
    if label is not None and spec.get("mode") == "ring" and spec.get("ring"):
        # like RetroShelf's "ring" print (art.render_from_template): a round disc scan prints to ~0.497 of
        # its width; it is shrunk so that edge meets the face's rim, then shown only between hub and rim
        w, h = out.get_size()
        inner, outer = spec["ring"]
        size = max(1, round(w * outer / 0.497))
        rgba = pygame.Surface(label.get_size(), pygame.SRCALPHA)     # no display needed (headless)
        rgba.blit(label, (0, 0))
        pic = pygame.transform.smoothscale(rgba, (size, size))
        mask = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.circle(mask, (255, 255, 255, 255), (w / 2, h / 2), w * outer)
        pygame.draw.circle(mask, (0, 0, 0, 0), (w / 2, h / 2), w * inner)
        layer = pygame.Surface((w, h), pygame.SRCALPHA)
        layer.blit(pic, ((w - size) // 2, (h - size) // 2))
        layer.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        out.blit(layer, (0, 0))
        return out
    if label is not None:
        p = spec["px_per_mm"]
        lx, ly, lw, lh = (round(v * p) for v in spec["label"]["rect"])
        out.blit(fill_crop(label, (lw, lh)), (lx, ly))
    return out


def shelf(spec, label=None, width=720, height=280, shell=None) -> pygame.Surface:
    """The shell as RetroShelf shows it: selected (224 px high) between two dimmed neighbours."""
    spec = render.normalise(spec)
    cart = with_label(spec, shell or render.render(spec), label)
    view = pygame.Surface((width, height))
    view.fill((44, 36, 30))                                       # roughly the desk
    floor = height - 26
    pygame.draw.rect(view, (64, 52, 42), (0, floor, width, height - floor))

    def at(h, cx, dim):
        k = h / cart.get_height()
        img = pygame.transform.smoothscale(cart, (max(1, round(cart.get_width() * k)), round(h)))
        if dim:
            img.fill((150, 150, 150, 255), special_flags=pygame.BLEND_RGBA_MULT)
        view.blit(img, (cx - img.get_width() / 2, floor - img.get_height()))

    small = SHELF_H * NEIGHBOUR
    sw = cart.get_width() * small / cart.get_height()
    bw = cart.get_width() * SHELF_H / cart.get_height()
    for side in (-1, 1):
        at(small, width / 2 + side * (bw / 2 + 26 + sw / 2), True)
    at(SHELF_H, width / 2, False)
    return view


def sheet(pictures, height=200, gap=12) -> pygame.Surface:
    """Pictures side by side at one height on a dark background, in the order given (no text)."""
    scaled = []
    for pic in pictures:
        k = height / pic.get_height()
        scaled.append(pygame.transform.smoothscale(pic, (max(1, round(pic.get_width() * k)), height)))
    out = pygame.Surface((sum(p.get_width() for p in scaled) + gap * (len(scaled) + 1), height + 2 * gap))
    out.fill(BG)
    x = gap
    for p in scaled:
        out.blit(p, (x, gap))
        x += p.get_width() + gap
    return out


def overlay(shell: pygame.Surface, ref: pygame.Surface, alpha=110) -> pygame.Surface:
    """The shell with the reference photo (stretched to the shell's size) faded over it. A guide picture
    only: render / export never take a photo, so this can never reach assets/carts."""
    out = pygame.Surface(shell.get_size())
    out.fill(BG)
    out.blit(shell, (0, 0))
    pic = pygame.transform.smoothscale(ref, shell.get_size())
    pic.set_alpha(alpha)
    out.blit(pic, (0, 0))
    return out
