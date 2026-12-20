"""The loading screen when a game starts (owner, 2026-11-21: picked "B", on the desk wood).

The game's cart on the left, CartShelf's logo on the right with three of its cases lit and the
rest faded (the lit ones move left to right while it animates), the title and "<system> · Loading..."
under it, all on the code-drawn desk (scene.backdrop, Interface > Backdrop). No picture files.

  Handheld (and PC emulators): drawn ONCE just before CartShelf hands the screen to the emulator, so
  it is a still picture while the emulator loads (it can't hold the display then; the launch is
  never delayed for it). App.launch.
  PC store games (Steam / Epic / Minecraft open in their own launcher): CartShelf keeps its window
  and animates it until the game's window takes over (focus) or LINGER s pass. App.update.
  A failed start: the same screen with the reason in red and "B Back" (App.launch_error).
"""
from __future__ import annotations

import pygame

from . import logo
from .art import ellipsize, font, text
from .scale import px as P

CREAM = (240, 236, 226)
GREY = (196, 188, 176)
RED = (240, 120, 100)
LOGO_K = 0.62         # the logo's size here
LIT = 3               # cases lit at once
SPEED = 6.0           # cases per second while animating
LINGER = 20.0         # PC store games: longest wait for the game's window (s)
MIN_SHOW = 1.0        # ... and shortest, so it never just flashes
ERROR_SHOW = 8.0      # a game's "ended" card (the reason it stopped) closes by itself after this (s); B closes it sooner

_cache: dict = {}


def _logo_pieces():
    got = _cache.get("logo")
    if got is None:
        from .boot_look import _case_columns
        full = logo.draw()
        k = LOGO_K
        mark = pygame.transform.smoothscale(full, (int(full.get_width() * k), int(full.get_height() * k)))
        faded = mark.copy()
        faded.fill((255, 255, 255, 60), special_flags=pygame.BLEND_RGBA_MULT)
        cols = [(int(x0 * k), max(1, int((x1 - x0) * k) + 1)) for x0, x1 in _case_columns()]
        got = _cache["logo"] = (mark, faded, cols, int((P(logo.BASE) + P(2)) * k))
    return got


def _backdrop(w, h, style):
    key = ("back", w, h)
    got = _cache.get(key)
    if got is None:
        from . import scene
        got = scene.backdrop(w, h).copy()
        got.fill((176, 168, 160), special_flags=pygame.BLEND_RGB_MULT)   # a little darker: text reads
        _cache[key] = got
    return got


def warm(app) -> None:
    """Make the desk and logo pieces ahead (Renderer.warm_up): drawing the screen at launch is then
    ~0.1 ms on the PC (cold it was ~20 ms: the desk wood), so a launch is never slower for it."""
    for step in steps(app):
        step()


def steps(app) -> list:
    """warm() as small steps, one per still frame (SP 4 2026-12-19: all in one was 140-179 ms): the backdrop, the logo, the type."""
    def guarded(fn):
        def run():
            try:
                fn()
            except Exception:  # noqa: BLE001 - warming must never stop start-up
                pass
        return run
    return [guarded(lambda: _backdrop(app.renderer.w, app.renderer.h, getattr(app.cfg, "backdrop", "walnut"))),
            guarded(_logo_pieces), guarded(lambda: (font(P(28)), font(P(18))))]   # (the title's and the line's type)


def draw(c, app, game, phase: float = 0.0, error: str | None = None) -> None:
    """The loading screen for `game`; `phase` = seconds since it started (the lit cases move)."""
    w, h = c.get_size()
    c.blit(_backdrop(w, h, getattr(app.cfg, "backdrop", "walnut")), (0, 0))
    if getattr(app, "build", "") == "android":     # one group in the middle of the phone's free area (owner, 2026-11-23)
        _draw_phone(c, app, game, phase, error)
        return
    cart = app.renderer.art.get(game, P(200))
    cx = P(56) + (w - P(720)) // 2
    c.blit(cart, (cx, (h - cart.get_height()) // 2 - P(20)))
    x = cx + cart.get_width() + P(40)
    _draw_logo(c, x, P(110), phase)
    room = max(P(80), w - x - P(30))
    c.blit(text(P(28), ellipsize(game.title, font(P(28)), room), CREAM), (x, P(260)))
    system = game.system.name if getattr(game, "system", None) else ""
    if error:
        c.blit(text(P(18), system, GREY), (x, P(300)))
        y = P(336)
        for line in _wrap(error, font(P(18)), room)[:3]:
            c.blit(text(P(18), line, RED), (x, y))
            y += P(26)
        from . import menu_look
        menu_look.hints(c, (("B", "Back"),))
    else:
        c.blit(text(P(18), ellipsize(f"{system}  ·  Loading...", font(P(18)), room), GREY), (x, P(300)))


def _draw_logo(c, x, my, phase: float) -> None:
    mark, faded, cols, base = _logo_pieces()
    c.blit(faded, (x, my))
    first = int(phase * SPEED) % len(cols)
    for i, (x0, cw) in enumerate(cols):
        if (i - first) % len(cols) < LIT:
            c.blit(mark, (x + x0, my), pygame.Rect(x0, 0, cw, base))
    c.blit(mark, (x, my + base), pygame.Rect(0, base, mark.get_width(), mark.get_height() - base))


def _draw_phone(c, app, game, phase: float, error: str | None) -> None:
    """The cart, the logo and the words as one group, centred inside the camera cut-out and the system's bars: one under another
    upright and on the Flip's cover, the cart beside the rest sideways."""
    from . import compact_look
    from .android import mobile_menu
    w, h = c.get_size()
    left, top, right, bottom = mobile_menu.metrics(app)[3]
    area = pygame.Rect(int(left), int(top), int(w - left - right), int(h - top - bottom))
    upright = compact_look.is_compact(w, h)
    mark = _logo_pieces()[0]
    cart = app.renderer.art.get(game, min(P(260), area.h * 0.3) if upright else min(P(200), area.h * 0.7))
    most = area.w - P(80) if upright else area.w * 0.45
    if cart.get_width() > most:
        cart = app.renderer.art.get(game, cart.get_height() * most / cart.get_width())
    gap = P(40)
    room = area.w - P(80) if upright else area.w - P(48) - cart.get_width() - gap
    big, small = (P(32), P(20)) if upright else (P(28), P(18))
    system = game.system.name if getattr(game, "system", None) else ""
    lines = [(text(big, ellipsize(game.title, font(big), room), CREAM), P(10)),
             (text(small, ellipsize(system if error else f"{system}  ·  Loading...", font(small), room), GREY), P(14))]
    for line in _wrap(error, font(small), room)[:4] if error else ():
        lines.append((text(small, line, RED), P(4)))
    words_h = mark.get_height() + P(24) + sum(t.get_height() + g for t, g in lines) - lines[-1][1]
    words_w = max([mark.get_width()] + [t.get_width() for t, _ in lines])
    back = None
    if error:                                      # a proper Back button, part of the group (owner, 2026-11-23)
        d, ts = mobile_menu.metrics(app)[2], mobile_menu.metrics(app)[4]
        word = mobile_menu.Text("Back", 18 * d * ts, room, d)
        back = pygame.Rect(0, 0, int(min(room, max(150 * d, word.width + 48 * d))), int(max(56 * d, word.h + 14 * d)))
        words_h += P(24) + back.h
        words_w = max(words_w, back.w)
    if upright:
        y = area.centery - (cart.get_height() + P(36) + words_h) // 2
        c.blit(cart, (area.centerx - cart.get_width() // 2, y))
        y += cart.get_height() + P(36)
        mid = area.centerx
    else:
        x = area.centerx - (cart.get_width() + gap + words_w) // 2
        c.blit(cart, (x, area.centery - cart.get_height() // 2))
        mid = x + cart.get_width() + gap + words_w // 2
        y = area.centery - words_h // 2
    _draw_logo(c, mid - mark.get_width() // 2, y, phase)
    y += mark.get_height() + P(24)
    for t, g in lines:
        c.blit(t, (mid - t.get_width() // 2, y))
        y += t.get_height() + g
    if back is not None:
        from . import menu_look, pointer
        back.midtop = (mid, y - lines[-1][1] + P(24))
        pygame.draw.rect(c, CREAM, back, border_radius=int(16 * d))
        word.draw(c, back.centerx - word.w / 2, back.centery - word.h / 2, menu_look.INK, "mid")
        pointer.hit(back, "action", "b")


def _wrap(words: str, f, width: int) -> list:
    lines, line = [], ""
    for word in str(words).split():
        trial = f"{line} {word}".strip()
        if f.size(trial)[0] <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])
