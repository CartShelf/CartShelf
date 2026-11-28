"""Posters' look (owner, 2026-11-25; workings in poster.py, placing in desk.py like the stickers): the user's own art on a
cream paper edge, flat on the wall or desk (no shadow behind it, owner), taped at the corners on the house wall, a red pin on a
desk. A rotating poster fades out, then in again with its next picture (each at its own shape). Pictures are opened once and kept (a few posters at most).
`STATE` is set by the app each frame: the pictures (`poster.Source`) and the scene (the mount follows it).
"""
from __future__ import annotations

import pygame

from . import motion, poster, scale
from .scale import px as P

BASE = 120               # a poster's height at size 1.0, in the desk's 720 x 480 units
PAPER = (240, 236, 226)
TAPE = (236, 226, 190, 170)
PIN, PIN_DARK, PIN_SHINE = (200, 50, 50), (120, 20, 20), (255, 170, 170)
EMPTY = (70, 66, 60)     # a poster whose picture is gone (the game was removed): a plain card until it's changed
KEPT = 24

STATE = {"source": poster.Source(), "scene": "desk", "on": True}     # "on": False on the handheld (app)
_made: dict = {}
_opened: dict = {}
PENDING = object()       # a picture only in the cloud, being fetched (art.later): a plain card for now, never kept


def set_state(source=None, scene=None, on=None) -> None:
    if source is not None:
        STATE["source"] = source
    if scene is not None:
        STATE["scene"] = scene
    if on is not None:
        STATE["on"] = on


def mount() -> str:
    return "pin" if STATE["scene"] == "desk" else "tape"


def clear() -> None:
    _made.clear()
    _opened.clear()


def _open(path):
    """The picture, None when it won't open, PENDING while it is fetched from the cloud (then asked again next time)."""
    if path not in _opened:
        from .art import later
        if later(path):                       # only in the cloud: read in the background; a frame never waits for it
            return PENDING
        if len(_opened) >= KEPT:
            _opened.pop(next(iter(_opened)))
        try:
            img = pygame.image.load(str(path))
            if min(img.get_size()) < 8:
                img = None
            elif img.get_bitsize() < 24:                 # a palette / grey picture: smoothscale wants 24 or 32 bits
                full = pygame.Surface(img.get_size(), pygame.SRCALPHA, 32)
                full.blit(img, (0, 0))
                img = full
            _opened[path] = img
        except (pygame.error, OSError, ValueError, MemoryError):
            _opened[path] = None
    return _opened[path]


def _paper(img, h: int, mount_: str) -> pygame.Surface:
    edge = max(2, P(3))
    if img is None:
        w = round(h * 0.7)
        paper = pygame.Surface((w, h), pygame.SRCALPHA)
        paper.fill(PAPER)
        paper.fill(EMPTY, paper.get_rect().inflate(-2 * edge, -2 * edge))
    else:
        aw, ah = img.get_size()
        ih = max(4, h - 2 * edge)
        iw = max(4, round(aw * ih / ah))
        pic = pygame.transform.smoothscale(img, (iw, ih))
        paper = pygame.Surface((iw + 2 * edge, ih + 2 * edge), pygame.SRCALPHA)
        paper.fill(PAPER)
        paper.blit(pic, (edge, edge))
    pw, ph = paper.get_size()
    if mount_ == "pin":
        r = max(3, P(4))
        x, y = pw // 2, edge + r + 1
        pygame.draw.circle(paper, PIN_DARK, (x, y), r + 1)
        pygame.draw.circle(paper, PIN, (x, y), r)
        pygame.draw.circle(paper, PIN_SHINE, (x - r // 3, y - r // 3), max(1, r // 3))
    else:                                              # tape over the four corners
        tw, th = max(6, round(min(pw, ph) / 6)), max(3, round(min(pw, ph) / 16))
        for cx, cy in ((0, 0), (pw, 0), (0, ph), (pw, ph)):
            strip = pygame.Surface((tw, th), pygame.SRCALPHA)
            strip.fill(TAPE)
            strip = pygame.transform.rotate(strip, 45 if (cx == 0) == (cy == 0) else -45)
            paper.blit(strip, (min(pw - strip.get_width(), max(0, cx - strip.get_width() // 2)),
                               min(ph - strip.get_height(), max(0, cy - strip.get_height() // 2))))
    return paper


def picture(path, angle: float, size: float, mount_: str | None = None) -> pygame.Surface:
    """One poster as drawn: its picture (or a plain card) on paper, turned to `angle` (degrees, + = clockwise like the stickers)."""
    mount_ = mount_ or mount()
    h = max(8, P(BASE * size))
    key = (path, h, mount_, round(angle), scale.S)
    if key not in _made:
        img = _open(path) if path is not None else None
        paper = _paper(None if img is PENDING else img, h, mount_)
        made = pygame.transform.rotozoom(paper, -angle, 1.0) if angle else paper
        if img is PENDING:
            return made                       # (not kept: the real picture comes once it's here)
        if len(_made) >= KEPT:
            _made.pop(next(iter(_made)))
        _made[key] = made
    return _made[key]


def now_and_before(name: str):
    """What a poster shows now: ((path now, path before or None, fade 0..1)); a missing picture = (None, None, 1)."""
    got = STATE["source"].path(name, motion.now())
    return got if got is not None else (None, None, 1.0)


def placed(name: str, angle: float, size: float = 1.0) -> pygame.Surface:
    """The poster as it is now (for hit-testing and the editor's ring)."""
    return picture(now_and_before(name)[0], angle, size)


def draw_one(c, name: str, x: float, y: float, angle: float = 0.0, size: float = 1.0) -> pygame.Surface:
    """A poster centred at (x, y) on the canvas. Flat: nothing drawn round it."""
    now, before, f = now_and_before(name)
    if before is not None and f < 0.5:                # first the whole old poster fades out (paper, tape / pin, picture)...
        s = picture(before, angle, size)
        alpha = round(255 * (1 - 2 * f))
    else:                                             # ...then the new one fades in at its own shape: never the two mixed
        s = picture(now, angle, size)
        alpha = 255 if before is None else round(255 * (2 * f - 1))
    if alpha < 255:
        s.set_alpha(alpha)
    c.blit(s, (int(x) - s.get_width() // 2, int(y) - s.get_height() // 2))
    if alpha < 255:
        s.set_alpha(255)                              # (None would drop its see-through corners: black boxes after)
    return s


def fading(placements) -> bool:
    """A rotating poster is crossfading: the app draws at full speed until it's done."""
    names = [getattr(p, "sticker", "") for p in placements or ()]
    return STATE["source"].fading(names, motion.now())


def tile(name: str, side: int) -> pygame.Surface:
    """The picker's tile picture for a poster: its picture fitted in a side x side square (rotating: the first picture)."""
    path = now_and_before(name)[0] if not poster.is_rotating(name) else \
        (STATE["source"].art[STATE["source"].shuffled[0]] if STATE["source"].shuffled else None)
    key = ("tile", path, side, poster.is_rotating(name), scale.S)
    if key not in _made:
        img = _open(path) if path is not None else None
        pending = img is PENDING
        img = None if pending else img
        out = pygame.Surface((side, side), pygame.SRCALPHA)
        if img is not None:
            k = min(side / img.get_width(), side / img.get_height())
            pic = pygame.transform.smoothscale(img, (max(1, round(img.get_width() * k)), max(1, round(img.get_height() * k))))
            out.blit(pic, ((side - pic.get_width()) // 2, (side - pic.get_height()) // 2))
        else:
            pygame.draw.rect(out, EMPTY, out.get_rect(), border_radius=max(2, side // 10))
        if poster.is_rotating(name):          # two little arrows round: "changes on its own"
            r = side // 5
            cx, cy = side - r - 2, side - r - 2
            pygame.draw.circle(out, (18, 19, 26), (cx, cy), r + 2)
            pygame.draw.arc(out, (240, 236, 226), (cx - r + 2, cy - r + 2, 2 * r - 4, 2 * r - 4), 0.3, 2.8, max(2, r // 4))
            pygame.draw.arc(out, (240, 236, 226), (cx - r + 2, cy - r + 2, 2 * r - 4, 2 * r - 4), 3.4, 5.9, max(2, r // 4))
        if pending:
            return out
        _made[key] = out
    return _made[key]
