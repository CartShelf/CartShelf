"""The lamp goes out (owner's #24, 2026-11-23; every build, simpler on the SP): when the idle dim starts over a shelf or the Systems page,
the light closes to a soft pool round the chosen cart or console, the rest 92% dark: 800 ms, then a still picture. The first press (which
only wakes, as always) brings the light back in 150 ms. PC (owner, 2026-11-25): it is the screensaver itself, softer: the rest as dim as the plain dim,
the pool 75 % (or it closes and the slideshow starts: Display & Sound > Screensaver). A START menu page (owner 2026-12-19:
idle on any page, after the same time): the pool is an oval round its chosen tile / row / button, and the press that wakes it
leaves the page as it was. Any other screen, Calm and Off: today's plain dim. "Never blank": today's plain dim again after five minutes. SP: six steps, made ahead one by one in
the last seconds before the dim (the first frame took 31-55 ms in the bench of e5f0056); at the press the light opens back up
through the same steps in WAKE_SP (owner 2026-12-19), with the backlight (idle_light.py).
Timing and state are screensaver.py's; this only draws instead of its veil. Which builds have it: motion.MOVES, "lamp".
"""
from __future__ import annotations

from .record import field, record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import motion
from .anim import clamp, ease_in_out
from .scale import pxf

SECONDS, WAKE, LEAVE = 0.80, 0.15, 300.0
WAKE_SP = 0.25                         # SP (owner 2026-12-19: "not abrupt", "doesn't need to be long"): the light opens back up through the steps
DARK = 0.92                            # the rest, at the end
DIVIDE = 8                             # the light is made this much smaller, and enlarged
INNER, OUTER = 0.50, 1.45              # full light / none, in half diagonals of the cart
PC_INNER, PC_OUTER, PC_POOL = 0.62, 1.55, 0.75     # the PC's: the pool's light, the rest = screensaver_look's plain dim (owner's pick of 75 / 60 / 45 %)
MENU_ROOM = 1.35                       # a menu's pool round its chosen tile / row (_pool)
STEPS = 6                              # SP
AHEAD = 4.0                            # s before the dim: SP, its steps are made, one a frame
COVERS = ("menu", "entry", "wizard", "page", "studio", "search", "scanning", "switcher", "desk_editor", "pending", "resume_prompt",
          "loading", "kiosk_screen", "combo_entry", "filter_pick", "job", "toast")


@record
class Lamp:
    start: float = 0.0
    woke: float | None = None          # when the light started coming back
    pool: tuple = ()                   # (x, y, half diagonal) in canvas pixels
    size: tuple = ()
    still: object = None               # the finished picture
    clock: str = ""                    # the bar clock's text in it (a new minute: drawn again once, then kept)
    made: tuple = ()                   # ((level's number), the light as a canvas-sized picture)
    shown: float = 0.0                 # how far it has closed
    ready: dict = field(default_factory=dict)      # SP: level's number -> its picture, made ahead
    soft: bool = False                 # the PC's values


def _menu_spot(app):
    """A START menu page that is the only thing up (owner 2026-12-19: idle on any page, the same time as the shelf's): the
    chosen tile / row / button, as menu_look last drew it; None = not a menu, or one without a chosen thing (plain dim)."""
    menu = getattr(app, "menu", None)
    if menu is None or getattr(menu, "preview", False) or any(getattr(app, k, None) for k in COVERS if k != "menu"):
        return None
    lit = getattr(menu, "lit", None)
    return lit if lit is not None and lit.w > 0 and lit.h > 0 else None


def _here(app) -> bool:
    if getattr(app, "menu", None) is not None:
        return _menu_spot(app) is not None
    if any(getattr(app, k, None) for k in COVERS):
        return False
    if app.mode == "home":
        return bool(app.shelves)
    return app.mode == "shelf" and app.game is not None


def lite(app) -> bool:
    return motion.build(app.cfg) == "lite"


def enabled(app) -> bool:
    """The lamp is the dim. Handheld (owner 2026-12-18, on by default on every SP): Display & Sound > Screensaver look = Spotlight,
    whatever the Motion setting (with Motion Off it closes at once), and it stays until the handheld sleeps: never black while awake.
    Elsewhere: the builds whose motions list it, at Full."""
    if lite(app):
        from . import screensaver as ss
        return ss.lite_spotlight(app.cfg)
    return motion.on(app.cfg, "lamp") == "full"


def tick(app) -> None:
    """Once a frame, after the saver's own update."""
    from . import screensaver as ss
    s, m, t = app.saver, app.lamp, motion.now()
    if s.state == ss.OFF:
        if m is None:
            ahead(app)
            return
        if m.woke is None:
            m.woke = t
        if t - m.woke >= (WAKE_SP if lite(app) else WAKE) or not _here(app) or app.fx.active(app.t) \
                or (lite(app) and motion.level(app.cfg) == "off"):
            app.lamp = None
        return
    if m is not None and m.woke is not None:
        app.lamp = m = None                            # idle again already
    wanted = s.state in (ss.DIM, ss.SHOW) and enabled(app) and _here(app)
    if m is None:
        if wanted and s.clock() - s.since < 0.5 and s.since == s.started:
            app.lamp = Lamp(t, pool=_pool(app), size=app.canvas.get_size(), soft=motion.build(app.cfg) == "pc")
            made, app.lamp_ahead = getattr(app, "lamp_ahead", None), None
            if made is not None and (made.pool, made.size) == (app.lamp.pool, app.lamp.size):
                app.lamp.ready = made.ready
            if s.state == ss.SHOW:
                s.started += SECONDS                   # the show's clock: it fades in once the lamp is out
        return
    over = t - m.start
    if not wanted or m.size != app.canvas.get_size() or (s.state == ss.SHOW and over >= SECONDS) \
            or (s.state == ss.DIM and not s.blank_s and over >= LEAVE and not lite(app)):
        app.lamp = None


def ahead(app) -> None:
    """SP: the dim comes in a few seconds and nothing moves: one of its pictures a frame."""
    s = app.saver
    left = s.minutes * 60 - (s.clock() - s.last_input) if s.minutes else AHEAD + 1
    if left > AHEAD or not lite(app) or not enabled(app) or not _here(app):
        app.lamp_ahead = None
        return
    pool, size = _pool(app), app.canvas.get_size()
    m = getattr(app, "lamp_ahead", None)
    if m is None or (m.pool, m.size) != (pool, size):
        app.lamp_ahead = Lamp(pool=pool, size=size)
        light()
        return
    for k in range(1, STEPS + 1):
        q = ease_in_out(k / STEPS)
        if round(q * 200) not in m.ready:
            m.ready[round(q * 200)] = picture(m, q)
            return


def moving(app) -> bool:
    """Draw at full speed (the SP's steps keep the dim's slow frames)."""
    m = app.lamp
    if m is None:
        return False
    if lite(app):
        return m.woke is not None                      # (the wake: full speed for its quarter second)
    return m.woke is not None or motion.now() - m.start < SECONDS


def _pool(app) -> tuple:
    from . import compact_look
    from .art import media_size
    from .config import zoom_factor
    from .ui import FLOOR, box_height, console_height
    lit = _menu_spot(app)
    if lit is not None:                    # an oval round the chosen tile / row, a little roomier than it: it reads, the rest goes dark
        half = lit.h / 2 * 2 ** 0.5 * MENU_ROOM
        return lit.centerx, lit.centery, half, lit.w / max(1, lit.h)
    r = app.renderer
    w, h = app.canvas.get_size()
    home = app.mode == "home"
    if home:
        aspect = r.consoles.aspect(app.shelves[app.home_i].id)
        tall, lift = console_height(aspect) * zoom_factor(app.cfg.systems_zoom), pxf(16)
    else:
        media = app.game.system.media
        tall, lift = box_height(media, zoom_factor(app.cfg.games_zoom), getattr(app.shelf, "real", False)), pxf(16)
        aspect = (lambda s: s[0] / max(1, s[1]))(media_size(media, 400))
    floor = pxf(FLOOR)
    if compact_look.is_compact(w, h):
        at = compact_look.layout(h, app)
        floor, lift = at["floor"], 0
        tall = min(at["big"], compact_look.WIDEST * w / aspect)
    return w / 2, floor - lift - tall / 2, ((tall * aspect) ** 2 + tall ** 2) ** 0.5 / 2


_light: dict = {}


def light(soft: bool = False) -> pygame.Surface:
    """The pool: white where it is lit, black outside, 128 x 128."""
    if soft not in _light:
        n = 256 if soft else 128
        inner, outer = (PC_INNER, PC_OUTER) if soft else (INNER, OUTER)
        s = pygame.Surface((n, n))
        for k in range(n, 0, -1):
            f = k / n                                  # 1 = the rim
            edge = clamp((1 - f) / (1 - inner / outer))
            v = round(255 * (edge * edge * (3 - 2 * edge) if soft else ease_in_out(edge)))
            pygame.draw.circle(s, (v, v, v), (n // 2, n // 2), max(1, round(f * n / 2)))
        _light[soft] = pygame.transform.smoothscale(s, (n, n))
    return _light[soft]


def plain() -> float:
    """What the plain dim leaves of a picture (screensaver_look)."""
    from .screensaver_look import DIM_ALPHA
    return (255 - DIM_ALPHA) / 255


def picture(m: Lamp, q: float) -> pygame.Surface:
    """What the screen is multiplied with: white = as it is. q 0..1 = how far the lamp has closed."""
    key = round(q * 200)
    if m.made and m.made[0] == key:
        return m.made[1]
    if key in m.ready:
        m.made = (key, m.ready[key])
        return m.made[1]
    w, h = m.size
    sw, sh = max(8, w // DIVIDE), max(8, h // DIVIDE)
    floor = round(255 * (1 - (1 - plain() if m.soft else DARK) * clamp(q * 1.5)))
    x, y, half, *rest = m.pool                       # (a menu's: a 4th, how many times wider than tall the oval is)
    wide = rest[0] if rest else 1.0
    far = (w * w + h * h) ** 0.5
    rim = half * (PC_OUTER if m.soft else OUTER)
    r = (rim + (far * 1.7 - rim) * (1 - q)) / DIVIDE
    rx = (rim * wide + (far * 1.7 - rim * wide) * (1 - q)) / DIVIDE if wide > 1 else r
    small = pygame.Surface((sw, sh))
    cx, cy = x / DIVIDE, y / DIVIDE
    # only the part of the pool that is on the screen is enlarged (it starts far larger than the screen)
    lit = light(m.soft)
    n = lit.get_width()
    k, kx = n / max(4, round(2 * r)), n / max(4, round(2 * rx))
    src = pygame.Rect(0, 0, max(1, round(sw * kx)), max(1, round(sh * k)))
    src.topleft = (round((rx - cx) * kx), round((r - cy) * k))
    part = pygame.Surface(src.size)
    part.blit(lit, (-src.x, -src.y))
    small.blit(pygame.transform.smoothscale(part, (sw, sh)), (0, 0))
    if m.soft:                             # from the dim round it up to the pool's light, without an edge where they meet
        small.fill((max(0, round(255 * (1 - (1 - PC_POOL) * q)) - floor),) * 3, special_flags=pygame.BLEND_RGB_MULT)
        small.fill((floor,) * 3, special_flags=pygame.BLEND_RGB_ADD)
    else:
        small.fill((floor,) * 3, special_flags=pygame.BLEND_RGB_MAX)
    big = pygame.transform.smoothscale(small, (w, h))
    m.made = (key, big)
    if not m.soft:
        m.ready[key] = big                             # (the SP's wake goes back through them)
    return big


def closed(app, m: Lamp) -> float:
    t = motion.now()
    if m.woke is not None:
        if lite(app):                                  # back through the steps made ahead: no picture made in the wake
            p = int((1 - clamp((t - m.woke) / WAKE_SP)) * STEPS + 1e-6) / STEPS
            q = min(m.shown, ease_in_out(p))
            return max((k / 200 for k in m.ready if k <= round(q * 200)), default=0.0)   # only steps already made
        return m.shown * (1 - clamp((t - m.woke) / WAKE))
    p = clamp((t - m.start) / SECONDS)
    if lite(app) and motion.level(app.cfg) == "off":
        p = 1.0                                        # Motion Off: nothing moves, the light is simply there
    if lite(app):
        p = int(p * STEPS + 1e-6) / STEPS
    m.shown = ease_in_out(p)
    return m.shown


def _clock(app) -> str:
    try:
        return app.renderer.clock_text()
    except Exception:  # noqa: BLE001 - only a refresh of the still picture
        return ""


def still(app) -> bool:
    """The finished picture is on the canvas again: nothing else to draw this frame."""
    m = app.lamp
    if m is None or m.still is None or m.woke is not None or not _here(app):
        return False
    if getattr(m, "clock", "") != _clock(app):   # a new minute (SP 6 2026-12-18: the clock stayed at the minute it went idle): one
        m.still = None                 # whole frame, which makes the picture again
        return False
    app.canvas.blit(m.still, (0, 0))
    return True


def draw(app) -> bool:
    """Over the finished frame, instead of the screensaver's veil; False = not running."""
    m = app.lamp
    if m is None or m.size != app.canvas.get_size():
        return False
    q = closed(app, m)
    if q > 0:
        app.canvas.blit(picture(m, q), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    if q >= 1 and m.woke is None and app.video is None:            # (a video snap plays on in the dark)
        m.still = app.canvas.copy()
        m.clock = _clock(app)
    return True
