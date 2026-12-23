"""Draws the games on a shelf, with the animations timed in anim.py.

Carts ("cart" kind: every cartridge and the PICO-8 cart)
  idle    the selected cart bobs gently
  insert  lifts, shrinks to fit and lines up over the cartridge entry in the
          bottom bar, then drops into it behind the bar's lip; the entry closes,
          a click flash, the screen fades to black and the game starts
  eject   from black, the entry opens and the cart rises out of it, overshoots,
          grows back to size and settles on the shelf
  enter   opening a system: carts fall onto the shelf one after another and bounce

Discs ("disc" kind: PS1)
  idle    discs roll as they move along the shelf (angle = distance / radius)
          and stand still once it stops (the selected disc no longer spins: owner's
          request, 2026-11-19)
  insert  spins up and drops into the bottom bar's entry like a slot-loading drive
  eject   rises back out of it, spinning down to a stop
  enter   discs roll in from the right

Boxes ("box" kind: Ports)
  insert  lifts and zooms towards you while fading; eject zooms back in

The bottom bar is drawn by ui.py in two layers around the games (scene.py):
its inside before them and its front after, so a cart going down disappears
behind the lip. If the bar is normally hidden it slides up for the animation.

Everyone: favoriting hops with sparkles; pushing past the end of a shelf wobbles.

Project B (scale.py): distances are the handheld's units through P / pxf; heights (ui.box_height) and the
shelf line (P(ui.FLOOR)) are real pixels. At S == 1 every number is what it always was.
"""
from __future__ import annotations

import math
import time
import weakref
from collections import OrderedDict

import pygame

from . import anim, bin_drop, gpu_discs, tilt3d, jump_tab, pointer, rest, scale, slot_door, sort_shuffle, star_sticker, studio_move
from .scale import px as P, pxf
from .anim import (bounce, clamp, damped_shake, ease_in_cubic, ease_in_out, ease_out_back,
                   ease_out_cubic, span)
from .art import media_size
from . import ra_progress, seal_stamp  # (here, not in the function: it runs for every cart every frame; SP frame profile 2026-11-28)

_spun: OrderedDict = OrderedDict()


_shadows: OrderedDict = OrderedDict()


def shadow(width: int, alpha: int) -> pygame.Surface:
    """The soft shadow under a cart or console, made once per size and darkness."""
    key = (max(2, width // 4 * 4), max(0, min(255, alpha)) // 8 * 8)
    surf = _shadows.get(key)
    if surf is None:
        surf = pygame.Surface((key[0], P(16)), pygame.SRCALPHA)
        pygame.draw.ellipse(surf, (0, 0, 0, key[1]), surf.get_rect())
        from .art import fast
        surf = _shadows[key] = fast(surf)
        while len(_shadows) > 120:
            _shadows.popitem(last=False)
    return surf


def lerp(a, b, t):
    return a + (b - a) * t


SPIN_STEP = 4      # degrees between kept angles: a full turn is 90 pictures
SPUN_LIMIT = 160   # ~40 MB at most: one smooth turn of the selected disc plus quick angles
SPUN_MB = 40       # above 1x the same ~40 MB as a byte cap (scale.trim; at 1.5 the count alone allowed 86 MB)
DRAFT_SPIN_STEP = 8   # quick (moving) rotations are kept at coarser steps


def spun(game, surf, angle: float, squash: float, smooth: bool):
    """The disc picture turned by `angle` degrees and squashed (tipping back).

    2026-11-19 (perf.log on the RG SP, PS1 shelf 146-163 ms frames): a smooth rotation
    costs tens of ms there and only 48 angles were kept, so the selected disc, always
    spinning, was re-rotated nearly every frame. Now a whole turn is kept (SPIN_STEP
    apart), and while anything moves (art.DRAFT) the fast plain rotation is used and
    not kept."""
    from .art import DRAFT, fast
    a = int(round(angle / SPIN_STEP) * SPIN_STEP) % 360
    sq = round(squash, 2)
    key = (game.key, surf.get_height(), a, sq)
    out = _spun.get(key)
    if out is not None:
        _spun.move_to_end(key)
        return out
    if DRAFT[0]:   # quick version, kept too (discs rolling in turn through many angles)
        a = int(round(angle / DRAFT_SPIN_STEP) * DRAFT_SPIN_STEP) % 360
        dkey = (game.key, surf.get_height(), a, sq, "draft")
        out = _spun.get(dkey)
        if out is not None:
            _spun.move_to_end(dkey)
            return out
        out = pygame.transform.rotate(surf, a)
        if sq < 0.999:
            out = pygame.transform.scale(out, (out.get_width(), max(1, int(out.get_height() * sq))))
        out = _spun[dkey] = fast(out)
        while len(_spun) > SPUN_LIMIT:
            _spun.popitem(last=False)
        if scale.S != 1:                     # above 1x also at most SPUN_MB of pictures (pc-speed-2026-11-22)
            scale.trim(_spun, SPUN_LIMIT, SPUN_MB)
        return out
    out = pygame.transform.rotozoom(surf, a, 1.0) if smooth else pygame.transform.rotate(surf, a)
    if sq < 0.999:
        out = pygame.transform.smoothscale(out, (out.get_width(), max(1, int(out.get_height() * sq))))
    out = _spun[key] = fast(out)
    while len(_spun) > SPUN_LIMIT:
        _spun.popitem(last=False)
    if scale.S != 1:
        scale.trim(_spun, SPUN_LIMIT, SPUN_MB)
    return out


# -- the insert / eject timelines -------------------------------------------------

def _cart_focus(st, fx, p, screen_w, screen_h, bar_h, notch_w, spare=14, top=None):   # spare: real px (P(slot_spare))
    """A cartridge going into / coming out of the bottom bar's slot, the way slot does it
    (owner's insert.mp4 / eject.mp4, studied frame by frame 2026-11-20):

    insert  the cart shrinks to fit the slot while moving straight down until it hovers
            just above it (0-22%), waits a moment, then drops in quickly (32-44%); its top
            edge stays showing in the slot (no cover, no flash) until the game starts
            (fade to black 82-100%: Knulli's emulator takes over the screen)
    eject   from black, the cart's top edge is in the slot; it pops up out of it, small
            (40-52%), rises a little while the other carts slide back, then grows back
            to its place on the shelf (66-95%)
    The other carts slide off the sides and back (draw_media), and the bar hides the
    clock and battery meanwhile ("quiet")."""
    h = st["h"]
    width = st.get("w", h)
    fit = min(0.7, (notch_w - spare) / max(1.0, width))       # slot's cart ends ~2/3 size, `spare` px
                                                              # of opening left (bars.slot_spare: 14, Switch 4)
    rest_cx, rest_cy = st["x"], st["rest_cy"]
    bar_top = screen_h - bar_h
    hover_cy = bar_top - P(4) - h * fit / 2                   # bottom edge just above the slot
    seated_cy = bar_top + P(6) + h * fit / 2                  # top edge 6 px into the slot
    kept = fx.data.get("played") if isinstance(fx.data, dict) else None                               # PC: it has sat in the slot, in view (slot_show.py)
    if kept is not None:
        top, seated_cy = None, bar_top + kept + h * fit / 2
    part = top(h * fit) if top is not None else 0.0           # ... or part of it stays out (slot_door.py)
    if part > 0:
        seated_cy = bar_top + h * fit / 2 - part * h * fit
    centre_x = screen_w / 2
    if fx.kind == "insert":
        move = ease_out_cubic(span(p, 0.0, 0.22))
        st["x"] = lerp(rest_cx, centre_x, move)
        st["zoom"] = lerp(1.0, fit, move)
        st["cy"] = lerp(rest_cy, hover_cy, move)
        st["cy"] = lerp(st["cy"], seated_cy, ease_in_cubic(span(p, 0.32, 0.44)))
        fade = ease_in_cubic(span(p, 0.82, 1.0))
    else:
        fade = 1 - ease_out_cubic(span(p, 0.0, 0.18))
        pop = ease_out_cubic(span(p, 0.40, 0.52))
        st["cy"] = lerp(seated_cy, hover_cy - P(6), pop)
        grow = ease_in_out(span(p, 0.66, 0.95))
        st["cy"] = lerp(st["cy"], rest_cy, grow)
        st["zoom"] = lerp(fit, 1.0, grow)
        st["x"] = lerp(centre_x, rest_cx, grow)
    st["shadow"] = abs(st["cy"] - rest_cy) < P(6) and st["zoom"] > 0.97
    return {"fade": fade, "closed": False, "flash": 0.0, "bar": True, "quiet": True}


def _slot_focus(st, fx, p, kind, screen_w, screen_h, bar_h, notch_w, spare=14, sid=None, top=None):
    """A cart or disc going into (insert) or coming out of (eject) the bottom bar's entry. `sid`: the bar's console."""
    if kind == "cart":
        return _cart_focus(st, fx, p, screen_w, screen_h, bar_h, notch_w, spare, top)
    h = st["h"]
    width = st.get("w", h)
    fit = min(1.0, (notch_w - spare) / max(1.0, width))      # snug: `spare` px of the well left (owner 2026-11-22)
    rest_cx, rest_cy = st["x"], st["rest_cy"]
    lifted_cy = rest_cy - P(24)
    inside_cy = screen_h - bar_h + P(40) + h * fit / 2        # top edge below the bar's lip
    kept = fx.data.get("played") if isinstance(fx.data, dict) else None                               # PC: it has sat in the drive, in view (slot_show.py)
    if kept is not None:
        inside_cy = screen_h - bar_h + kept + h * fit / 2
    centre_x = screen_w / 2
    if fx.kind == "insert":
        line_up = ease_in_out(span(p, 0.08, 0.36))
        st["x"] = lerp(rest_cx, centre_x, line_up)
        st["zoom"] = lerp(1.0, fit, line_up)
        st["cy"] = lerp(rest_cy, lifted_cy, ease_out_back(span(p, 0.0, 0.26)))
        drop = ease_in_cubic(span(p, 0.36, 0.72))
        st["cy"] = lerp(st["cy"], inside_cy, drop)
        closed = p >= 0.74
        flash = 1 - abs(span(p, 0.72, 0.88) * 2 - 1) if 0.72 <= p <= 0.88 else 0.0
        fade = ease_in_cubic(span(p, 0.8, 1.0))
        if kind == "disc":
            st["angle"] += -1500 * ease_in_cubic(span(p, 0.04, 0.8))      # spins up
    else:
        rise = span(p, 0.14 if kept is None else 0.22, 0.62)
        st["cy"] = lerp(inside_cy, rest_cy, ease_out_back(rise, 1.7))
        settle = ease_in_out(span(p, 0.5, 0.9))
        st["zoom"] = lerp(fit, 1.0, settle)
        st["x"] = lerp(centre_x, rest_cx, settle)
        closed = p < 0.12
        from .bars import FLASH_IN_ONLY
        flash = 1 - abs(span(p, 0.06, 0.2) * 2 - 1) if 0.06 <= p <= 0.2 and sid not in FLASH_IN_ONLY else 0.0
        fade = 1 - ease_out_cubic(span(p, 0.0, 0.25))
        if kind == "disc":
            st["angle"] += 1080 * (1 - ease_out_cubic(span(p, 0.0, 0.85)))  # spins down, 3 turns
    st["shadow"] = abs(st["cy"] - rest_cy) < P(6) and st["zoom"] > 0.97
    return {"fade": fade, "closed": closed, "flash": flash, "bar": True, "quiet": True}


def _box_focus(st, fx, p):
    if fx.kind == "insert":
        st["lift"] += P(20) * ease_out_cubic(span(p, 0.0, 0.3))
        st["zoom"] = 1 + 0.9 * ease_in_cubic(span(p, 0.25, 0.9))
        st["alpha"] = 1 - span(p, 0.55, 0.9)
        fade = ease_in_cubic(span(p, 0.7, 1.0))
    else:
        st["zoom"] = lerp(1.5, 1.0, ease_out_cubic(span(p, 0.1, 0.8)))
        st["alpha"] = span(p, 0.1, 0.5)
        fade = 1 - ease_out_cubic(span(p, 0.0, 0.3))
    st["shadow"] = st["zoom"] < 1.1
    return {"fade": fade}


# -- drawing ----------------------------------------------------------------------

def _sparkles(c, x, y, p):
    from .ui import star
    for k in range(7):
        ang = k * 2 * math.pi / 7 + 0.4
        dist = pxf(14) + pxf(44) * ease_out_cubic(p)
        size = pxf(7) * (1 - p) + pxf(2)
        col = (255, 220, 90) if k % 2 else (255, 255, 255)
        star(c, (x + math.cos(ang) * dist, y + math.sin(ang) * dist * 0.7), size, col)


class _WidthSpacing:
    """Mixed shapes on one shelf (owner, 2026-11-22: "when using multiple shapes I want them more spread
    apart"): the step between two neighbours is half of each one's width plus the gap, the selected item
    at its full size and the others at NEIGHBOUR size (the same numbers the one-shape spacing uses with
    the widest shape). Between two selections the positions are blended, so scrolling stays smooth."""

    def __init__(self, games, cam, zoom, real=False):
        from .ui import NEIGHBOUR, box_height
        self.games, self.cam, self.n = games, cam, len(games)
        self.k = max(0, min(self.n - 1, int(math.floor(cam))))
        self.f = cam - self.k
        widths = {}

        def width(i):
            m = games[i].system.media
            if m not in widths:
                widths[m] = media_size(m, box_height(m, zoom, real))[0]
            return widths[m]
        self.width, self.neighbour = width, NEIGHBOUR
        self._rest: dict = {}

    FAR = 40        # games counted one by one: more than any shelf shows; past it (a disc's roll during a long jump) a like-sized step

    def rest(self, k: int, i: int) -> float:
        """Item i's offset from the middle while item k is selected."""
        got = self._rest.get((k, i))
        if got is not None or i == k:
            return got or 0.0
        step = 1 if i > k else -1
        w, nb = self.width, self.neighbour
        far = max(0, abs(i - k) - self.FAR)
        last = i - far * step
        at = k + step
        got = step * (w(k) * 0.5 + w(at) * nb * 0.5 + P(22))
        self._rest[k, at] = got
        while at != last:       # one step further than the game before it
            at += step
            got += step * (w(at - step) * nb * 0.5 + w(at) * nb * 0.5 + P(14))
            self._rest[k, at] = got
        if far:
            got += step * far * (w(i) * nb + P(14))
            self._rest[k, i] = got
        return got

    def gap(self, k: int, i: int) -> float:
        """The room game i takes beside the picked game k (a game thrown in the bin: the gap that closes)."""
        return self.width(k) * 0.5 + self.width(i) * self.neighbour * 0.5 + P(22)

    def __call__(self, i: int) -> float:
        if self.f <= 0 or self.k + 1 >= self.n:
            return self.rest(self.k, i)
        return self.rest(self.k, i) * (1 - self.f) + self.rest(self.k + 1, i) * self.f


def _width_spacing(shelf, games, cam, zoom):
    return _WidthSpacing(games, cam, zoom, getattr(shelf, "real", False))


SMALL_REACH = 24      # the most games either side a shelf of small carts draws


def _reach(spaced, cam, n, cx, w, widest):
    """(first, last + 1) of the games on screen on a shelf drawn at real-life sizes: small carts need more than the
    usual five either side to reach the screen's edges."""
    lo, hi = max(0, int(cam) - 5), min(n, int(cam) + 6)
    while lo > max(0, int(cam) - SMALL_REACH) and cx + spaced(lo) >= -widest:
        lo -= 1
    while hi < min(n, int(cam) + SMALL_REACH) and cx + spaced(hi - 1) <= w + widest:
        hi += 1
    return lo, hi


def _shuffled(r, m, items, cx, widest, sel) -> list:
    """The shelf's items on their way to a new sort's places (sort_shuffle.py), back to front."""
    here = {g.key: (g, kind, st) for _, g, kind, st in items}
    targets = {k: (st["x"] - cx, st["lift"], st["h"]) for k, (_, _, st) in here.items()}
    out = []
    for key, to in sort_shuffle.plan(m, targets, r.w / 2 + widest):
        if key in here:
            g, kind, st = here[key]
        else:                        # on its way out
            g = m.games[key]
            kind = anim.kind_of(g.system.media)
            st = {"angle": 0.0, "squash": 1.0, "zoom": 1.0, "clip": None, "shadow": True, "real": items[0][3]["real"] if items else False}
        st = {**st, "x": cx + to["x"], "lift": to["lift"], "h": to["h"], "alpha": to["alpha"], "dim": key != m.sel,
              "smooth": key == m.sel, "i": sel + m.after.get(key, 0)}
        out.append((0, g, kind, st))
    return out


def draw_media(r, c, app, shelf, off) -> dict:
    """Draw the shelf's games. Returns what ui.py needs for the frame: "fade" to black
    (0..1), and for an insert / eject "bar" (show it), "closed" (entry shut), "flash"."""
    from .ui import FLOOR as FLOOR_UNITS, NEIGHBOUR, box_height
    FLOOR = P(FLOOR_UNITS)                   # the shelf line on this canvas (real pixels)
    games = shelf.games
    n = len(games)
    if not n:
        return {}
    t, fx, animate = app.t, app.fx, app.cfg.animations
    from .config import zoom_factor
    zoom = zoom_factor(app.cfg.games_zoom)   # Games size (X on the shelf, 2026-11-21)
    zoom = r.look_zoom(app, zoom)            # smaller on the Look pages (Renderer.look_zoom)
    real = getattr(shelf, "real", False)     # mixed shapes at real-life sizes (owner, 2026-11-23)
    if real or getattr(shelf, "shaped", False):
        app.renderer.art.mixed = True        # one heavy cart job a frame there, outlines meanwhile (art._placeholder; 2026-12-02)
    widest = max(media_size(m, box_height(m, zoom, real))[0] for m in shelf.medias)
    s2 = widest * NEIGHBOUR + P(14)
    s1 = widest * 0.5 + widest * NEIGHBOUR * 0.5 + P(22)
    cx = r.w / 2 + off
    cam, sel = app.cam, app.index
    spaced = _width_spacing(shelf, games, cam, zoom) if real or getattr(shelf, "by_width", False) else None
    ins, ej, ent = fx.get("insert", t), fx.get("eject", t), fx.get("enter", t)
    focus = ins or ej
    others = 1.0     # how far the other games are from their places: 0 = slid off the sides
    if ins:
        others = 1 - ease_in_cubic(span(ins.progress(t), 0.0, 0.2))
    elif ej:
        others = ease_out_cubic(span(ej.progress(t), 0.5, 0.78))

    items, extras = [], {}
    tilt3d.new_frame()
    lo, hi = (_reach(spaced, cam, n, cx, r.w, widest) if real else
              (max(0, int(cam) - 5), min(n, int(cam) + 6)))
    for i in range(lo, hi):
        late = bin_drop.shift(app, i)        # the gap a game left for the bin closes
        d = i - cam + late
        ad = abs(d)
        near = min(ad, 1.0)
        if spaced is not None:       # more than one shape: each step from the two widths
            x = cx + spaced(i) + (late * spaced.gap(min(max(sel, 0), n - 1), i) if late else 0.0)
        else:                        # one shape (every handheld shelf): as always
            x = cx + math.copysign(s1 * near + s2 * max(ad - 1, 0), d)
        if x < -widest or x > r.w + widest:
            continue
        g = games[i]
        kind = anim.kind_of(g.system.media)
        st = {"x": x, "lift": pxf(16) * (1 - near), "h": box_height(g.system.media, zoom, real) * (1 - (1 - NEIGHBOUR) * (near if not late or not bin_drop.same_size(app) else 1.0)),
              "angle": 0.0, "squash": 1.0, "zoom": 1.0, "alpha": 1.0, "dim": ad > 0.5,
              "clip": None, "shadow": True, "smooth": ad < 0.5, "i": i, "real": real, "app": app}
        if animate:
            if kind == "disc":
                # roll by the distance still to travel, so discs turn while the shelf
                # moves and stand upright once it stops
                dt_ = i - sel
                if spaced is not None:
                    x_rest = cx + spaced.rest(sel, i)
                else:
                    x_rest = cx + math.copysign(s1 * min(abs(dt_), 1) + s2 * max(abs(dt_) - 1, 0), dt_)
                st["angle"] = -math.degrees((x - x_rest) / max(1.0, st["h"] / 2)) + app.spins.get(g.key, 0.0)
                if not (focus or ent) and gpu_discs.wanted(g.system.media):     # 3D discs (gpu_discs.py, 0.9.17)
                    st["disc3d"] = True
                    st["ref_h"] = box_height(g.system.media, zoom, real)      # the GPU's one picture per game
                    if ad < 1.6:
                        st["yaw"], st["pitch"] = tilt3d.angles(d, sel - cam)
            elif i == sel and not focus:
                st["lift"] += math.sin(rest.bob_t(app) * 2.4) * pxf(2.0) * (1 - near)    # (still while resting: rest.py)
            if kind == "cart" and ad < (1.6 if tilt3d.NEIGHBOURS[0] else 0.5) and not (focus or ent) and tilt3d.wanted(g.system.media):   # the picked one + neighbours
                st["yaw"], st["pitch"] = tilt3d.angles(d, sel - cam)    # 3D turn from the camera's own motion
                st["ref_h"] = box_height(g.system.media, zoom, real)
                st["still"] = abs(sel - cam) < 1e-3
            if ent:
                p = clamp((t - ent.start - anim.ENTER_STAGGER * min(abs(i - ent.data.get("sel", sel)), 8))
                          / anim.ENTER)
                if kind == "disc":
                    dx = r.w * 0.8 * (1 - ease_out_cubic(p))
                    st["x"] += dx
                    st["angle"] -= math.degrees(dx / max(1.0, st["h"] / 2))
                else:
                    st["lift"] += (FLOOR + st["h"]) * (1 - bounce(p))
            hop = fx.get("hop", t, g.key)
            if hop:
                p = hop.progress(t)
                st["lift"] += P(30) * 4 * span(p, 0, 0.55) * (1 - span(p, 0, 0.55)) + P(5) * damped_shake(span(p, 0.55, 1), 1)
                extras["sparkle"] = (st, p)
            bump = fx.get("bump", t, g.key)
            if bump:
                st["x"] += P(10) * bump.data.get("dir", 1) * damped_shake(bump.progress(t))
            if focus:
                if focus.key == g.key:
                    p = focus.progress(t)
                    if kind in ("cart", "disc"):
                        from .bars import bar_height, bar_notch, slot_spare
                        # the picture's real width (a Skraper cart photo is its own shape)
                        st["w"] = r.art.get(g, st["h"], real=real).get_width()
                        st["rest_cy"] = FLOOR - st["h"] / 2 - st["lift"]
                        sid = r.bar_system(app)      # the bottom on screen (its shape's console's)
                        cart_w = r.art.get(g, box_height(g.system.media, 1.0, real), real=real).get_width()
                        extras.update(_slot_focus(st, focus, p, kind, r.w, r.h, bar_height(r.theme, sid),
                                                  bar_notch(r.theme, sid, cart_w), P(slot_spare(sid)), sid=sid,
                                                  top=lambda tall, sid=sid: slot_door.top(app, r.theme, sid, tall)))
                    else:
                        extras.update(_box_focus(st, focus, p))
                    extras["focus"] = st
                else:   # slide away from the middle, off the screen (and back)
                    st["x"] += math.copysign(1, i - sel) * r.w * 0.75 * (1 - others)
        items.append((ad, g, kind, st))

    from .gpu_carts import GPU
    shuffled = None
    if sort_shuffle.wanted(app) and not (focus or ent):
        sort_shuffle.rest(app, {g.key: (st["x"] - cx, st["lift"], st["h"], g) for _, g, _, st in items})
        m = sort_shuffle.moving(app)
        if m is not None:
            items = shuffled = _shuffled(r, m, items, cx, widest, sel)
    focused = extras.get("focus")
    order = shuffled or sorted(items, key=lambda it: (it[3] is focused, -it[0]))
    if r.theme.real_shelf() != "off":            # the real shelf: the sliding board; which games show between its ends (wall_scene.py)
        from . import wall_scene
        wall_scene.games(r, c, app, shelf, order, cx, zoom, real, focused)
    from . import room                           # soft shadows, foot lines and reflections (room.py)
    room.games(r, c, order, FLOOR)
    for *_, st in order:                         # (not the flat oval too)
        st["shadow"] = False
    if GPU.active and order:                  # the rows above every cart (and a jump tab over it) don't change this frame
        GPU.band_top(min((st["cy"] if "cy" in st else FLOOR - st["h"] / 2 - st["lift"]) - st["h"] * st["zoom"] / 2
                         for _, _, _, st in order) - P(jump_tab.TALL + 24 if app.jump_tab is not None else 24))
    if real and focused is None:
        _finger_hits(r, c, app, items, FLOOR)
    move = studio_move.on_shelf(app)
    for _, g, kind, st in order:
        if move is not None and studio_move.item(move, c, g, st, FLOOR, sel):
            continue
        if app.playing is not None:                              # PC: the game that runs is in the slot
            from . import slot_show
            if slot_show.item(r, c, app, g, kind, st, FLOOR):
                continue
        if app.jump_tab is not None and g is app.game:           # the tab after a jump, behind its cart
            jump_tab.draw(c, app, g, st["x"], FLOOR - st["h"] - st["lift"])
        if GPU.active and GPU.takes(g.key) and _on_gpu(st):
            c = GPU.split(c)                                     # the first turned cart: the rest goes on the layer above
        _draw_item(r, c, g, kind, st, FLOOR)
    # Standing still: make the next move's turns (CPU turns only). AFTER the games are drawn, so the turns on screen
    # now (the neighbours' resting turn) get the frame's build budget first; before, a fresh shelf showed its
    # neighbours flat until every prebake was done, then they snapped to their turn (2026-12-21, test_slot_door).
    if animate and abs(sel - cam) < 1e-3 and not (focus or ent) and not GPU.active and not (GPU.ren and getattr(app, "lamp", None)):   # (under the spotlight for a moment only)
        for d_rest in (0, 1, -1, 2, -2):
            i = sel + d_rest
            if 0 <= i < n and tilt3d.wanted(games[i].system.media):
                g = games[i]
                ref_h = box_height(g.system.media, zoom, real)
                if not tilt3d.prebake(g.key, d_rest, ref_h, g.system.media,
                                      lambda g=g, ref_h=ref_h: _own_picture(r.art, g, ref_h, real)):
                    break                                               # one turn made this frame: the rest later
    player = getattr(app, "video", None)     # video snaps on the label (video.py, 2026-11-22)
    if player is not None and move is None and not getattr(player, "behind", False):
        for _, g, kind, st in order:
            if g.key == player.key and not st["dim"] and (
                    kind in ("cart", "box")
                    or (kind == "disc" and abs(st["angle"]) < 0.5 and st["squash"] > 0.999)):
                _label_video(r, c, g, st, FLOOR, player, kind)
    if move is None and focused is None and getattr(app, "port_store", None) is not None or shelf is getattr(app, "store_shelf", None):
        from . import port_store_ui          # UPDATE / INSTALL / DOWNLOADING marks (private port store, 2026-12-14)
        port_store_ui.badges(r, c, app, shelf, order, FLOOR)
    if "sparkle" in extras:
        st, p = extras["sparkle"]
        top = FLOOR - st["h"] - st["lift"]
        _sparkles(c, st["x"], top + st["h"] * 0.25, p)
    return extras


# Ports cartridges made by the older port cart maker: a 600x900 shell with the cover window at
# (62, 84, 476, 700). The video plays as a band across the window's middle (cover above and below).
PORT_WINDOW = (62 / 600, 84 / 900, 476 / 600, 700 / 900)


def _label_video(r, c, g, st, floor, player, kind="cart"):
    """The playing video snap exactly over the selected cart's label slot (the cart template's
    label rect, the same one the label art is printed into). A Skraper whole-cart photo is drawn
    at its own shape, so there the fractions are applied to the photo's visible area (its opaque
    bounding box): the slot shapes were fitted to real carts, so they land on its label."""
    from . import art, video
    frame, fit = player.frame(), getattr(player, "fit", None)
    t = art.template(g.system.media)
    if t is None or frame is None and fit is None:
        return
    surf = r.art.get(g, st["h"] * st["zoom"], real=st.get("real", False))
    w_, h_ = surf.get_size()
    cy = st.get("cy", floor - st["h"] / 2 - st["lift"])
    x, y = st["x"] - w_ / 2, cy - h_ / 2
    photo = art.label_choice(r.theme, g)[0] == "cart"
    if kind == "disc":                  # round face between the hub and the rim (2026-11-22)
        _disc_video(c, g, surf, x, y, frame, player, photo)
        return
    found = None
    if kind == "box":
        # a Ports cartridge (our Deck-style shell, a cart picture or the shell template since
        # 2026-11-22): the video FILLS the shell's window, its sides trimmed (owner chose "A fill
        # the window"; it used to be a wide strip over the middle of the cover)
        box = _visible(g, surf) if photo else pygame.Rect(0, 0, w_, h_)
        if box.h <= box.w:
            return                      # a landscape stand-in while its picture loads: wait for it
        fx, fy, fw, fh = PORT_WINDOW if photo else t[1]
        found = pygame.Rect(round(x + box.x + fx * box.w), round(y + box.y + fy * box.h),
                            round(fw * box.w), round(fh * box.h))
        if not photo:
            found = found.inflate(P(2), P(2))  # the printed label's edge peeked out by a pixel
    elif photo:
        found = _photo_label(g, surf)
    radius = None
    if found is not None and kind == "box":
        rect = found
        radius = max(P(3), round(rect.w * 16 / 476))    # the window's own rounded corners (make_carts)
    elif found is not None:
        rect = found.move(round(x), round(y))
        radius = P(2)  # a photo's printed label has near-square corners: round ones let it peek out
    else:
        box = _visible(g, surf) if art.label_choice(r.theme, g)[0] == "cart" else pygame.Rect(0, 0, w_, h_)
        fx, fy, fw, fh = t[1]
        # where the picture lands (a blit cuts its position to whole pixels) and the label inside it as render_from_template
        # prints it (art.label_box: every pixel the window touches): the video is the printed label to the pixel at every size (2026-11-30)
        rect = art.label_box(fx, fy, fw, fh, box.w, box.h).move(int(x) + box.x, int(y) + box.y)
        if g.system.media in art.WINDOWS:        # a round window (PSP UMD): a round video, as big as its print
            outer = art.WINDOWS[g.system.media][1]
            d = max(1, round(2 * outer * rect.w))
            rect = pygame.Rect(rect.x + (rect.w - d) // 2, rect.y + (rect.h - d) // 2, d, d)
            radius = rect.w // 2
    if rect.w < P(8) or rect.h < P(8):
        return
    if fit is not None:
        fit(rect.w, rect.h)                       # PC (pc/clips.py): decoded at exactly this size
        if frame is None:
            return
    # rounded corners like the label recess, so the cart's shell stays in front at the corners
    img = video.cover(frame, rect.w, rect.h).convert_alpha()
    mask = _corner_mask(rect.w, rect.h, radius)
    img.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    alpha = player.alpha(time.monotonic())
    if alpha < 255:
        img.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
    c.blit(img, rect)


def _disc_video(c, g, surf, x, y, frame, player, photo):
    """The video snap on a disc's printed face: a circle out to the rim with the hub cut out, so
    the disc's centre and outer edge stay in front. A Skraper disc scan is fitted by its opaque box."""
    from . import art, video
    box = _visible(g, surf) if photo else surf.get_rect()
    if box.w < P(16):
        return
    inner, outer = art.RINGS.get(g.system.media, art.RINGS["disc"])   # PS1 disc or silver CD
    d = round(box.w * outer * 2)
    hole = round(box.w * inner)
    if d < P(16):
        return
    if getattr(player, "fit", None) is not None:
        player.fit(d, d)
        if frame is None:
            return
    img = video.cover(frame, d, d).convert_alpha()
    key = ("disc", d, hole)
    mask = _masks.get(key)
    if mask is None:
        mask = pygame.Surface((d * 4, d * 4), pygame.SRCALPHA)
        pygame.draw.circle(mask, (255, 255, 255, 255), (d * 2, d * 2), d * 2)
        pygame.draw.circle(mask, (0, 0, 0, 0), (d * 2, d * 2), hole * 4)
        mask = _masks[key] = pygame.transform.smoothscale(mask, (d, d))
    img.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    alpha = player.alpha(time.monotonic())
    if alpha < 255:
        img.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
    cx, cy = x + box.centerx, y + box.centery
    c.blit(img, (round(cx - d / 2), round(cy - d / 2)))


# Keyed on the cart picture itself, held weakly: a stand-in and the real picture never share an
# entry, and a freed surface's entry goes with it (an id() key could be reused by a new surface).
_boxes = weakref.WeakKeyDictionary()
_labels = weakref.WeakKeyDictionary()


def _extend_label(surf, rect, box, shells, limit=0.12):
    """Grow the found label up / down while a row still looks like label, not plastic: a pale
    top strip of a printed label (NES Castlevania) is close to the grey shell and is left out
    by the mask; here a row counts as label when under half of its pixels match a shell colour
    (`shells`: the photo's sides and the plastic right beside the label, _beside) within 36.
    At most `limit` of the label's height each way."""
    def shell_like(c):
        return any(abs(c.r - s.r) + abs(c.g - s.g) + abs(c.b - s.b) <= 36 for s in shells)

    def is_label(y):
        xs = range(rect.x + 2, rect.right - 2, max(1, rect.w // 40))
        plastic = sum(1 for x in xs if surf.get_at((x, y)).a < 200 or shell_like(surf.get_at((x, y))))
        return plastic < len(xs) / 2

    most = max(1, round(rect.h * limit))
    top, bottom = rect.top, rect.bottom
    for _ in range(most):
        if top - 1 < box.top or not is_label(top - 1):
            break
        top -= 1
    for _ in range(most):
        if bottom >= box.bottom or not is_label(bottom):
            break
        bottom += 1
    return pygame.Rect(rect.x, top, rect.w, bottom - top)


def _photo_label(g, surf):
    """Where the printed label is on a Skraper whole-cart photo: the biggest patch that isn't the
    shell's plastic colour (sampled at the photo's sides), found with pygame masks (C code), once
    per game and size. None when it doesn't look like a label (then the template's fractions)."""
    key = surf
    if key in _labels:
        return _labels[key]
    found = None
    try:
        box = _visible(g, surf)
        if box.w > 20 and box.h > 20:
            samples = [surf.get_at((box.x + box.w * fx // 100, box.y + box.h * fy // 100))
                       for fx, fy in ((4, 30), (96, 30), (4, 50), (96, 50), (4, 90), (96, 90))]
            # sides only: the top middle can be the label itself (NES carts' pale label top)
            samples = [c for c in samples if c.a > 200]
            if samples:
                shell = pygame.mask.Mask(surf.get_size())
                for colour in samples:
                    shell.draw(pygame.mask.from_threshold(surf, colour, (36, 36, 36, 255)), (0, 0))
                solid = pygame.mask.from_surface(surf, 200)
                solid.erase(shell, (0, 0))
                part = solid.connected_component()
                rects = part.get_bounding_rects()
                if rects:
                    rect = rects[0].unionall(rects[1:]) if len(rects) > 1 else rects[0]
                    area = rect.w * rect.h
                    if area >= 0.2 * box.w * box.h and rect.w < box.w and rect.h < box.h:
                        # a little bigger, so a sliver of the printed label's own edge (anti-aliased
                        # into the shell colour) can't peek out (UI session, NES / SNES photos)
                        rect = _extend_label(surf, rect, box, samples + _beside(surf, rect, box))
                        grow = max(2, round(rect.h * 0.015))
                        found = _within_slot(g, rect.inflate(grow * 2, grow * 2).clip(box), box)
    except (ValueError, IndexError, pygame.error):
        found = None
    _labels[key] = found
    return found


def _beside(surf, rect, box):
    """The plastic right beside the found label, left and right of it (owner, 2026-11-30, the SP's GBA cart photos: the shell's
    outer sides are a light and a dark bevel, the flat face around the label a grey of its own; judged by the sides alone,
    the face under the label counted as label and the video ran down to the cart's bottom edge)."""
    d = max(2, round(box.w * 0.02))
    out = []
    for x in (rect.x - d, rect.right - 1 + d):
        if not box.left <= x < box.right:
            continue
        for k in (0.3, 0.5, 0.7):
            c = surf.get_at((x, round(rect.y + rect.h * k)))
            if c.a > 200:
                out.append(c)
    return out


SLOT_SLACK = 0.04     # how far past its shape's label area (of the cart's size) a label found on a photo may reach


def _within_slot(g, rect, box):
    """A label found on a photo never reaches more than SLOT_SLACK past the shape's own label area (art.template: fitted to the real
    carts): a safety net, so a photo the colour test misreads can't spread the video over the plastic."""
    from . import art
    t = art.template(getattr(getattr(g, "system", None), "media", None) or "")
    if t is None:
        return rect
    fx, fy, fw, fh = t[1]
    slot = pygame.Rect(round(box.x + fx * box.w), round(box.y + fy * box.h), round(fw * box.w), round(fh * box.h))
    slot = slot.inflate(2 * round(box.w * SLOT_SLACK), 2 * round(box.h * SLOT_SLACK))
    out = rect.clip(slot)
    return out if out.w > 0 and out.h > 0 else rect


def _visible(g, surf):
    """The opaque part of a cart picture (cached per game and size)."""
    key = surf
    box = _boxes.get(key)
    if box is None:
        box = _boxes[key] = surf.get_bounding_rect(min_alpha=40)
    return box


_masks: dict = {}


def _corner_mask(w: int, h: int, radius=None):
    radius = max(2, min(w, h) // 14) if radius is None else radius
    m = _masks.get((w, h, radius))
    if m is None:
        if len(_masks) > 24:
            _masks.clear()
        m = _masks[(w, h, radius)] = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(m, (255, 255, 255, 255), m.get_rect(), border_radius=radius)
    return m


FINGER_DP = 48        # the smallest thing a finger should have to hit (Android)


def _finger_px(app, c) -> float:
    """48 dp in canvas pixels on Android while a finger is used; 0 everywhere else."""
    if not (pointer.ACTIVE[0] and pointer.Pointer._touch(app)):
        return 0.0
    from .android import insets
    win = app.window.get_size() if getattr(app, "window", None) is not None else c.get_size()
    x, y, sw, sh = getattr(app, "_shown", None) or (0, 0, win[0], win[1])
    return FINGER_DP * insets.screen((sw + 2 * x, sh + 2 * y)).density * c.get_width() / max(1, sw)


def _finger_hits(r, c, app, items, floor):
    """Small carts (Shelf.real) get a touch area of at least 48 dp, never past the next cart's middle. Registered
    before the carts are drawn, so every cart's own picture still wins where it shows."""
    need = _finger_px(app, c)
    if need <= 0:
        return
    row = sorted(((st["x"], g, st) for _, g, _, st in items), key=lambda it: it[0])
    for k, (x, g, st) in enumerate(row):
        w, h = media_size(g.system.media, st["h"])
        left = right = max(w, need) / 2
        if k > 0:
            left = min(left, x - row[k - 1][0])
        if k + 1 < len(row):
            right = min(right, row[k + 1][0] - x)
        tall = max(h, need)
        top = floor - st["lift"] - h / 2 - tall / 2
        pointer.hit((x - left, top, left + right, tall), "item", st.get("i"))


def _named_picture(art, g, height: float, real: bool) -> tuple:
    """(this cart's picture now, the name its turns and outline are kept under): a stand-in's are never the game's."""
    before = art.standins
    ref = art.get(g, height, real=real)
    return ref, art.turn_key(g, before)


def _own_picture(art, g, height: float, real: bool):
    """This cart's own picture, or None while a stand-in is shown for it."""
    ref, name = _named_picture(art, g, height, real)
    return ref if name == g.key else None


def _draw_item(r, c, g, kind, st, floor):
    if st["alpha"] <= 0.01:
        return
    h = st["h"] * st["zoom"]
    surf = None
    from .gpu_carts import GPU
    if GPU.split_done and GPU.takes(g.key) and _on_gpu(st):
        if st.get("disc3d") and kind == "disc":
            _gpu_disc(r, c, g, st, floor, h, GPU)
        else:
            _gpu_item(r, c, g, st, floor, h, GPU)
        return
    if st.get("disc3d") and kind == "disc":
        surf, flat = _cpu_disc(r, g, st, h)
    elif (st.get("yaw") or st.get("pitch")) and pointer.SQUEEZE[0] is None:
        # turns are kept at one size (the picked cart's) and scaled once: no flat picture made at this size too
        # (always the picked, undimmed picture: it is the one art keeps exact; a neighbour's turn is dimmed once when made)
        ref, name = _named_picture(r.art, g, st["ref_h"], st.get("real", False))
        k = h / st["ref_h"]
        flat = (round(ref.get_width() * k), round(ref.get_height() * k))
        surf = tilt3d.turned(ref, (name, st["dim"]), g.system.media, st.get("yaw", 0.0), st.get("pitch", 0.0), flat[0],
                             dim=st["dim"], still=st.get("still", False))
    if surf is None:
        surf = r.art.get(g, h, dim=st["dim"], real=st.get("real", False))
        if kind == "disc" and (abs(st["angle"]) > 0.5 or st["squash"] < 0.999):
            surf = spun(g, surf, st["angle"], st["squash"], st["smooth"])
        flat = surf.get_size()
    w_, h_ = surf.get_size()
    if "cy" in st:
        cy = st["cy"]
    else:
        cy = floor - st["h"] / 2 - st["lift"]  # zoom grows around the centre
    if st["shadow"]:
        sw = media_size(g.system.media, st["h"])[0] * 1.1
        lift = max(0.0, st["lift"])
        if scale.S != 1:
            lift /= scale.S                   # the shadow's darkness follows the lift in handheld units
        sh = shadow(int(sw), int(max(20, 110 - lift * 2.5) * st["alpha"]))
        c.blit(sh, (st["x"] - sw / 2, floor - P(8)))
    if st["clip"] is not None:
        c.set_clip(pygame.Rect(0, 0, c.get_width(), int(st["clip"])))
    if pointer.SQUEEZE[0] is not None and st["alpha"] >= 0.999 and "i" in st:      # Android: under a finger
        pic = pointer.squeezed(surf, "item", st["i"])
        c.blit(pic, (st["x"] - pic.get_width() / 2, cy - pic.get_height() / 2))
    elif st["alpha"] < 0.999:
        surf.set_alpha(int(255 * st["alpha"]))
        c.blit(surf, (st["x"] - w_ / 2, cy - h_ / 2))
        surf.set_alpha(255)
    else:
        c.blit(surf, (st["x"] - w_ / 2, cy - h_ / 2))
    fw_, fh_ = flat                       # stickers / seals sit on the cart's front, not the turned picture's box
    if st.get("app") is not None:
        star_sticker.draw(c, st["app"], g, pygame.Rect(int(st["x"] - fw_ / 2), int(cy - fh_ / 2), fw_, fh_), st["alpha"], st["dim"])
    _award_seal(c, g, pygame.Rect(int(st["x"] - fw_ / 2), int(cy - fh_ / 2), fw_, fh_), st["alpha"], st.get("app"))
    if st["clip"] is not None:
        c.set_clip(None)
    if pointer.ACTIVE[0] and st["alpha"] > 0.5:       # mouse / touch (pointer.py; PC only): this cart is here
        pointer.hit((st["x"] - w_ / 2, cy - h_ / 2, w_, h_), "item", st.get("i"))


def rest_turns(app) -> None:
    """The turns the picked cart's neighbours rest at, for the CPU, made before they are needed: at most one a call, none
    once they are there."""
    from .config import zoom_factor
    from .ui import box_height
    games, sel = app.shelf.games, app.index
    zoom, real = zoom_factor(app.cfg.games_zoom), getattr(app.shelf, "real", False)
    if not app.cfg.animations or not tilt3d.NEIGHBOURS[0]:
        return
    for d in (1, -1):
        i = sel + d
        if 0 <= i < len(games) and tilt3d.wanted(games[i].system.media):
            g = games[i]
            ref = app.renderer.art.get(g, box_height(g.system.media, zoom, real), real=real)
            if tilt3d.make(ref, (g.key, True), g.system.media, *tilt3d.angles(float(d), 0.0), dim=True):
                return


def _on_gpu(st) -> bool:
    """A turned cart the GPU draws (gpu_carts.py): turned, not clipped, not under a finger. A 3D disc also while it
    rolls (gpu_discs.py: the roll costs nothing there)."""
    moved = st.get("yaw") or st.get("pitch") or (st.get("disc3d") and abs(st["angle"]) > 0.5
                                                    and gpu_discs.SET["gpu_far"])
    return bool(moved) and st["clip"] is None and pointer.SQUEEZE[0] is None


_disc_geos = weakref.WeakKeyDictionary()     # picture -> its round part (worked out once per picture, not per frame)


def _disc_geo(r, g, st, ref):
    """The round part of a disc picture (gpu_discs.geometry): a user's whole disc photo by its opaque box."""
    try:
        return _disc_geos[ref]
    except KeyError:
        pass
    from . import art
    photo = art.label_choice(r.theme, g)[0] == "cart"
    geo = _disc_geos[ref] = gpu_discs.geometry(ref, _visible(g, ref) if photo else None)
    return geo


def _cpu_disc(r, g, st, h):
    """A 3D disc without a GPU: rolled as always (spun), then turned by gpu_discs.cpu_turned while it turns."""
    surf = r.art.get(g, h, dim=st["dim"], real=st.get("real", False))
    flat = surf.get_size()
    geo = _disc_geo(r, g, st, surf)
    if abs(st["angle"]) > 0.5 or st["squash"] < 0.999:
        surf = spun(g, surf, st["angle"] if geo is not None else 0.0, st["squash"], st["smooth"])
    if geo is not None and (st.get("yaw") or st.get("pitch")) and pointer.SQUEEZE[0] is None:
        surf = gpu_discs.cpu_turned(surf, round(2 * geo[2]), g.system.media, st.get("yaw", 0.0), st.get("pitch", 0.0),
                                    st["dim"], gpu_discs.ring_of(g.system.media))
    return surf, flat


def _gpu_disc(r, c, g, st, floor, h, gpu) -> None:
    """_gpu_item for a 3D disc: shadow below, the disc queued for the GPU (gpu_discs.DiscJob)."""
    ref_h = st.get("ref_h", h)
    ref = r.art.get(g, ref_h, real=st.get("real", False))     # one picture (texture) per game: the GPU sizes it
    kept = getattr(r.art, "scaled", {}).get((g.key, max(8, int(round(ref_h / 4)) * 4), False))
    ref = gpu_discs.stable_ref(g.key, ref, kept)               # (not a new stand-in uploaded every moving frame)
    k = h / ref_h
    fw_, fh_ = round(ref.get_width() * k), round(ref.get_height() * k)
    cy = st["cy"] if "cy" in st else floor - st["h"] / 2 - st["lift"]
    if st["shadow"]:
        sw = media_size(g.system.media, st["h"])[0] * 1.1
        lift = max(0.0, st["lift"])
        if scale.S != 1:
            lift /= scale.S
        sh = shadow(int(sw), int(max(20, 110 - lift * 2.5) * st["alpha"]))
        gpu.below.blit(sh, (st["x"] - sw / 2, floor - P(8)))
    geo = _disc_geo(r, g, st, ref)
    roll, ring = st["angle"], gpu_discs.ring_of(g.system.media)
    if geo is None:                                    # not round (a photo of a case?): turns flat, no roll
        geo, roll = (ref.get_width() / 2, ref.get_height() / 2, max(ref.get_size()) / 2), 0.0
        ring = None
    gpu.jobs.append(gpu_discs.DiscJob(g.key, ref, g.system.media, st["x"], cy, fw_, st.get("yaw", 0.0),
                                      st.get("pitch", 0.0), roll, st["dim"], st["alpha"], tilt3d.FOCAL, geo,
                                      ring, _decal(g, st, fw_, fh_)))
    if pointer.ACTIVE[0] and st["alpha"] > 0.5:
        pointer.hit((st["x"] - fw_ / 2, cy - fh_ / 2, fw_, fh_), "item", st.get("i"))


def _gpu_item(r, c, g, st, floor, h, gpu) -> None:
    """_draw_item for a turned cart on the GPU: its shadow on the canvas below, the cart queued for the GPU, its stickers
    and seal on the layer above (`c`), on the cart's front as on the CPU path."""
    ref, name = _named_picture(r.art, g, st["ref_h"], st.get("real", False))
    k = h / st["ref_h"]
    flat = (round(ref.get_width() * k), round(ref.get_height() * k))
    cy = st["cy"] if "cy" in st else floor - st["h"] / 2 - st["lift"]
    if st["shadow"]:
        sw = media_size(g.system.media, st["h"])[0] * 1.1
        lift = max(0.0, st["lift"])
        if scale.S != 1:
            lift /= scale.S
        sh = shadow(int(sw), int(max(20, 110 - lift * 2.5) * st["alpha"]))
        gpu.below.blit(sh, (st["x"] - sw / 2, floor - P(8)))
    media = g.system.media
    fw_, fh_ = flat
    decal = _decal(g, st, fw_, fh_)        # stickers / seal on the cart's front: turned with it on the GPU
    gpu.cart(g.key, ref, tilt3d.MEDIA.get(media, 0.12), tilt3d._outline(ref, (name, False)), tilt3d._edge_colour(ref, media),
             st["x"], cy, fw_, st.get("yaw", 0.0), st.get("pitch", 0.0), st["dim"], st["alpha"], tilt3d.FOCAL, decal)
    if pointer.ACTIVE[0] and st["alpha"] > 0.5:
        pointer.hit((st["x"] - fw_ / 2, cy - fh_ / 2, fw_, fh_), "item", st.get("i"))


_DECALS: dict = {}       # (w, h) -> a clear surface the stickers of a GPU cart are drawn on (reused every frame)


def _decal(g, st, fw: int, fh: int):
    """(surface, margin) with this cart's sticker and seal drawn flat as on the CPU path (cart at (margin, margin)), or None
    when it has neither. Full alpha: the cart's own alpha is applied on the GPU."""
    app = st.get("app")
    star = app is not None and star_sticker.wanted(app) and (
        app.state.is_favorite(g.key) or star_sticker.peeling(app, g.key) is not None)
    if not star and not ra_progress.progress_for(g.key):
        return None                                # nothing on it (the usual case: no surface work at all)
    margin = max(4, fh // 4)                       # (a sticker may stand a little past the cart's edge)
    size = (fw + 2 * margin, fh + 2 * margin)
    surf = _DECALS.get(size)
    if surf is None:
        if len(_DECALS) > 12:
            _DECALS.clear()
        surf = _DECALS[size] = pygame.Surface(size, pygame.SRCALPHA)
    surf.fill((0, 0, 0, 0))
    rect = pygame.Rect(margin, margin, fw, fh)
    if st.get("app") is not None:
        star_sticker.draw(surf, st["app"], g, rect, 1.0, st["dim"])
    _award_seal(surf, g, rect, 1.0, st.get("app"))
    return surf, margin


def _award_seal(c, g, cart: pygame.Rect, alpha: float, app=None) -> None:
    """RetroAchievements (owner, 2026-11-22: the round seal): a mastered / completed / beaten game wears a
    seal on its plastic, top right, about 16 % of the cart's height (sticker_place.py)."""
    p = ra_progress.progress_for(g.key)
    if p:
        seal_stamp.draw(c, app, g, p[2], cart, alpha)
