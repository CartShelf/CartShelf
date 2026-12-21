"""Moonlight stream stick lit cart (2026-12-21): the printed signal arcs (spec marks "arc" with a colour)."""
from __future__ import annotations

import pygame


def albedo(cart, alb, mm, rect):
    for mk in cart.spec["marks"]:
        if mk.get("type") == "arc" and mk.get("colour"):
            r = mm(mk["r"])
            pygame.draw.arc(alb, (*cart.R.hex_rgb(mk["colour"]), 255),
                            pygame.Rect(mm(mk["x"]) - r, mm(mk["y"]) - r, 2 * r, 2 * r),
                            mk.get("start", 0.0), mk.get("stop", 3.1416), max(1, mm(mk.get("width", 0.5))))
