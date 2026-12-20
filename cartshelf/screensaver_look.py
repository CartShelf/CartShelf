"""Screensaver drawing, all in code (2026-11-22). Logic and timing: screensaver.py.

dim    a black veil over the frame the app already drew (the shelf stays faintly visible)
blank  plain black
show   (PC) the user's own art: a blurred, darkened copy fills the screen, the picture sits on it
       with a slow zoom + drift, crossfading to the next; a small title / system caption moves to
       another corner each picture. Pictures are opened one at a time and only the current and next
       are kept. A picture that won't open is dropped from the show.
Sizes are written in the handheld's units and go through scale.px (identity at scale 1).
"""
from __future__ import annotations

import pygame

from . import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
from . import scale

DIM_ALPHA = 190          # 0..255 black over the shelf (about 75%)
BACKDROP_DARK = 110      # veil over the blurred backdrop
ZOOM = 0.06              # total zoom over one picture
PAN = 0.035              # total drift, as a share of the canvas width
FILL = 0.80              # the picture fills this much of the canvas before zoom
BLUR_DIV = 24
CAPTION = (235, 235, 235)
CAPTION_DIM = (170, 170, 170)


class Prepared:
    """One opened picture: the art plus its blurred full-canvas backdrop."""

    def __init__(self, art, backdrop):
        self.art = art
        self.backdrop = backdrop


def _prepare(path, size) -> Prepared | None:
    try:
        img = pygame.image.load(str(path))
        if pygame.display.get_surface() is not None:
            img = img.convert()
        w, h = img.get_size()
        if w < 8 or h < 8:
            return None
        small = pygame.transform.smoothscale(img, (max(8, w // BLUR_DIV), max(8, h // BLUR_DIV)))
        s = max(size[0] / small.get_width(), size[1] / small.get_height())
        big = pygame.transform.smoothscale(small, (int(small.get_width() * s) + 1, int(small.get_height() * s) + 1))
        back = pygame.Surface(size)
        back.blit(big, ((size[0] - big.get_width()) // 2, (size[1] - big.get_height()) // 2))
        veil = pygame.Surface(size)
        veil.set_alpha(BACKDROP_DARK)
        back.blit(veil, (0, 0))
        return Prepared(img, back)
    except (pygame.error, OSError, ValueError, MemoryError):
        return None


class Cache:
    """Opened pictures (at most three), plus the veil and fonts. One per app."""

    def __init__(self):
        self.items: dict = {}
        self.veils: dict = {}
        self.fonts: dict = {}

    def font(self, size):
        from .art import TEXT_SCALE
        size = max(6, round(size * TEXT_SCALE[0]))      # the captions follow the Text size too (2026-12-18)
        f = self.fonts.get(size)
        if f is None:
            from . import art
            f = self.fonts[size] = art.default_font(size)   # (not Font(None): pkg_resources, art.default_font)
        return f

    def veil(self, size):
        v = self.veils.get(size)
        if v is None:
            v = self.veils[size] = pygame.Surface(size)
            v.fill((0, 0, 0))
        return v

    def get(self, path, size, load: bool = True):
        key = (path, size)
        if key in self.items:
            return self.items[key]
        if not load:
            return None
        from .art import later
        if later(path):                       # only in the cloud: fetched in the background, shown when it's here
            return None
        item = _prepare(path, size)
        while len(self.items) >= 3:
            self.items.pop(next(iter(self.items)))
        self.items[key] = item
        return item

    def clear(self):
        self.items.clear()


def _draw_slide(canvas, cache, slide, p, size):
    prep = cache.get(slide.art.path, size)
    if prep is None:
        return False
    canvas.blit(prep.backdrop, (0, 0))
    w, h = size
    aw, ah = prep.art.get_size()
    k = min(w * FILL / aw, h * FILL / ah)
    z = 1.0 + ZOOM * (p if slide.zoom_in else 1.0 - p)
    sw, sh = max(1, int(aw * k * z)), max(1, int(ah * k * z))
    art = pygame.transform.smoothscale(prep.art, (sw, sh))
    ox = (p - 0.5) * PAN * w * slide.dx
    oy = (p - 0.5) * PAN * w * slide.dy
    canvas.blit(art, (int((w - sw) / 2 + ox), int((h - sh) / 2 + oy)))
    _caption(canvas, cache, slide)
    return True


def _caption(canvas, cache, slide):
    w, h = canvas.get_size()
    m = scale.px(24)
    title = cache.font(scale.px(26)).render(slide.art.title, True, CAPTION) if slide.art.title else None
    sub = cache.font(scale.px(20)).render(slide.art.system, True, CAPTION_DIM) if slide.art.system else None
    parts = [s for s in (title, sub) if s is not None]
    if not parts:
        return
    bw = max(s.get_width() for s in parts)
    bh = sum(s.get_height() for s in parts)
    x = m if slide.corner in (0, 2) else w - m - bw
    y = m if slide.corner in (0, 1) else h - m - bh
    for s in parts:
        canvas.blit(s, (x if slide.corner in (0, 2) else x + bw - s.get_width(), y))
        y += s.get_height()


def draw(canvas, saver, cache: Cache | None = None) -> bool:
    """Draw the screensaver over `canvas` (already holding the app's frame). True = it drew
    something (the app can skip drawing the rest)."""
    from . import screensaver as ss
    state = saver.state
    size = canvas.get_size()
    if state == ss.OFF:
        return False
    cache = cache or saver.__dict__.setdefault("_look_cache", Cache())
    if state == ss.DIM:
        v = cache.veil(size)
        v.set_alpha(DIM_ALPHA)
        canvas.blit(v, (0, 0))
        return True
    if state == ss.BLANK:
        canvas.fill((0, 0, 0))
        return True
    fr = saver.frame()
    if fr is None:
        return _fallback_dim(canvas, cache, size)
    if not _draw_slide(canvas, cache, fr.cur, fr.p, size):
        saver.slideshow.drop(fr.cur.art.path)
        canvas.fill((0, 0, 0))
        if not saver.slideshow:
            saver.set_art(())
        return True
    if fr.nxt is not None:
        layer = pygame.Surface(size)
        if _draw_slide(layer, cache, fr.nxt, fr.np, size):
            layer.set_alpha(int(255 * fr.fade))
            canvas.blit(layer, (0, 0))
        else:
            saver.slideshow.drop(fr.nxt.art.path)
    else:
        nxt = saver.upcoming()
        if nxt is not None and fr.p > 0.3:
            if cache.get(nxt, size) is None:    # open it ahead of the fade (one per frame at most)
                saver.slideshow.drop(nxt)
    if fr.veil > 0:
        v = cache.veil(size)
        v.set_alpha(int(255 * fr.veil))
        canvas.blit(v, (0, 0))
    return True


def _fallback_dim(canvas, cache, size):
    v = cache.veil(size)
    v.set_alpha(DIM_ALPHA)
    canvas.blit(v, (0, 0))
    return True
