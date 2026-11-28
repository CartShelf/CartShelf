"""A guard against a crash in pygame (found 2026-11-24: one test run in a hundred ended in an access violation, on every build). Its smoothscale and
rotozoom read past the end of a picture one pixel wide or high; mostly the memory behind it can be read and nothing is seen. Such a picture is made two
pixels with the plain scale first (a line of one pixel has nothing to smooth). Every other picture goes to pygame untouched.

Set up once, on import: everything that draws imports scale.py, art.py, label_fit.py or logo.py, and those import this first (tests/test_one_pixel.py)."""
from __future__ import annotations

import pygame

_t = pygame.transform


def _guarded(real, name: str):
    if name == "rotozoom":
        def call(surface, angle, scale):
            w, h = surface.get_size()
            if w != 1 and h != 1:
                return real(surface, angle, scale)
            size = max(1, round(w * abs(scale))), max(1, round(h * abs(scale)))
            return _t.rotate(_t.flip(_t.scale(surface, size), scale < 0, scale < 0), angle)
    else:
        def call(surface, size, *dest, **kw):
            w, h = surface.get_size()
            if w == 1 or h == 1:
                surface = _t.scale(surface, (max(2, w), max(2, h)))
            return real(surface, size, *dest, **kw)
    call.__name__, call.__doc__, call.one_pixel = name, real.__doc__, real
    return call


def set_up() -> None:
    for name in ("smoothscale", "rotozoom"):
        real = getattr(_t, name)
        if not hasattr(real, "one_pixel"):
            setattr(_t, name, _guarded(real, name))
    by = getattr(_t, "smoothscale_by", None)
    if by is not None and not hasattr(by, "one_pixel"):
        def call(surface, factor, *dest, **kw):
            w, h = surface.get_size()
            if w != 1 and h != 1:
                return by(surface, factor, *dest, **kw)
            fx, fy = factor if isinstance(factor, (tuple, list)) else (factor, factor)
            return _t.smoothscale(surface, (int(w * fx), int(h * fy)), *dest, **kw)
        call.__name__, call.__doc__, call.one_pixel = "smoothscale_by", by.__doc__, by
        _t.smoothscale_by = call


set_up()
