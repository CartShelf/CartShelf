"""The window light (owner, 2026-12-21): one soft square of daylight on the wall with a thin cross where the window's bars are.

It is a wall item like a sticker, named "window" in desk.json: placed and moved with the same buttons, removed to turn the light
off, resized in the same steps. It never turns (owner), it has no border and no
shadow, and stickers and posters may sit over it (it is drawn first, desk_look.draw_stickers). The house wall
has no light painted on it (it had until 0.9.18), so this is its one window light.

Made once per size; a frame costs one alpha blit."""
from __future__ import annotations

import pygame

from . import scale
from .scale import px as P

NAME = "window"
TITLE = "Window light"
SIDE = 180                  # the square of light (handheld units, size 1.0)
BAR = 6                     # the window's cross
SOFT = 7                    # its soft edge
LIGHT = (250, 249, 238)
ALPHA, BAR_ALPHA = 108, 34
SPOT = (540, 126)           # where the house wall gets it when it has none (handheld 720 space)

_kept: dict = {}


def is_window(name) -> bool:
    return name == NAME


def picture(size: float = 1.0) -> pygame.Surface:
    """The light at this size (a sticker's size steps); its centre is the picture's centre."""
    key = (round(size, 1), scale.S)
    got = _kept.get(key)
    if got is None:
        from .wall_scene import blur
        side = max(8, int(P(SIDE) * size))
        pad = P(SOFT * 3)
        s = pygame.Surface((side + 2 * pad, side + 2 * pad), pygame.SRCALPHA)
        s.fill((*LIGHT, 0))
        s.fill((*LIGHT, ALPHA), (pad, pad, side, side))
        bar = max(1, int(P(BAR) * size))
        s.fill((*LIGHT, BAR_ALPHA), (pad + side // 2 - bar // 2, pad, bar, side))
        s.fill((*LIGHT, BAR_ALPHA), (pad, pad + side // 2 - bar // 2, side, bar))
        got = blur(s, P(SOFT))
        if pygame.display.get_surface():
            got = got.convert_alpha()
        if len(_kept) > 8:
            _kept.clear()
        _kept[key] = got
    return got


def tile(side: int) -> pygame.Surface:
    """The editor sheet's tile: the light on a square of wall blue, so it shows on the sheet."""
    key = ("tile", side, scale.S)
    got = _kept.get(key)
    if got is None:
        got = pygame.Surface((side, side), pygame.SRCALPHA)
        pygame.draw.rect(got, (120, 148, 168), got.get_rect(), border_radius=max(2, side // 8))
        light = pygame.transform.smoothscale(picture(1.0), (side, side))
        got.blit(light, (0, 0))
        _kept[key] = got
    return got


ON = [False]                # the house wall is the look: the window light is drawn and on the sheet (App.update, follow)


def first_3d(theme) -> bool:
    """True once per theme.json: this wall is drawn in 3D for the first time (owner 2026-12-22, 0.9.19: the 3D look for everyone).
    Until now its window light was painted on the wall, so it gets one as a wall item. A wall that was 0.9.18's 3D room already has
    its own, or had it taken off: False. Marked done either way, so a light taken off later stays off."""
    from .theme import LOOK_3D
    done = getattr(theme, "done", None)
    if not isinstance(done, list) or LOOK_3D in done:
        return False
    done.append(LOOK_3D)
    return theme.wall_shelf != "room"


def follow(app, wall: bool, start: bool = False) -> None:
    """The look changed (or the app started): the window light belongs to the house wall only (SP 4 r1b, 2026-12-21: it stayed in
    desk.json after another look was picked). To the house wall: one is added if there is none. Not at start, so one the user removed
    stays off; but once at the first start in 3D (first_3d), on a wall with nothing on it: a wall somebody arranged is never changed
    by itself (it was in 0.9.19). Out of it, by any way (another scene,
    a preset, Reset to Classic): it's taken off and desk.json saved."""
    ON[0] = wall
    theme = getattr(app, "theme", None)
    marked = len(getattr(theme, "done", None) or ())
    first = first_3d(theme) if theme is not None else False
    try:
        _follow(app, wall, start, first)
    finally:
        if theme is not None and len(theme.done or ()) != marked:            # after desk.json: a start cut short in between only does it again
            theme.save()


def _follow(app, wall: bool, start: bool, first: bool = False) -> None:
    placements = getattr(app, "desk", None)
    if placements is None:
        return
    from . import desk
    if wall:
        changed = (first and not placements or not start) and ensure(placements, desk.Placement)
    else:
        before = len(placements)
        placements[:] = [p for p in placements if getattr(p, "sticker", None) != NAME]
        changed = len(placements) != before
    data = getattr(getattr(app, "cfg", None), "data_dir", None)
    if changed and data and wall and start:                                  # by itself: the file's other lines aren't touched
        desk.put_first(desk.path_for(data), placements[0])
    elif changed and data:
        desk.save(desk.path_for(data), placements)


def ensure(placements: list, kind) -> bool:
    """The house wall was just come to: a window light on the wall if there is none. True if one was added. `kind`: desk.Placement."""
    if any(getattr(p, "sticker", None) == NAME for p in placements):
        return False
    placements.insert(0, kind(NAME, *SPOT).clamp())
    return True
