"""The compact layout, "cover B" (owner's pick, 2026-11-22).

For canvases NARROWER than 3:2: the Galaxy Z Flip's cover screen (948x1048) and the square / 4:3 handhelds (RP Classic
and Mini, RG Cube, RG406H, RG477M). One big cart in the middle, its neighbours peeking in at the edges, the title
under the shelf, and three big buttons at the bottom; tap the cart to play, swipe to move (pointer.py), or use a pad.
The Systems page looks the same with consoles.

Drawn on the app's canvas, 720 units wide (P() = the canvas scale) and as tall as the screen allows. The SP (720x480)
and every 16:9 / wider canvas never come here: `is_compact` is false at exactly 3:2 and above. Only what
Renderer.draw would draw for the shelf / Systems page is replaced; the overlays App.render draws afterwards (pages,
resume prompt, kiosk, quick switcher, screensaver) still draw on top (functionality session's conditions).
"""
from __future__ import annotations

import math

import pygame

from . import bin_drop, jump_tab, pointer, rest, scale, seal_stamp, slot_door, sort_shuffle, star_sticker, time_chip
from .art import ellipsize, font, text
from .scale import px as P, pxf

CREAM, GREY, TILE, RECENT_EDGE = (240, 234, 222), (150, 152, 160), (30, 32, 42), (92, 94, 110)
BIG_H = 300            # the selected cart's height (handheld units), at most
MIN_BIG_H = 120        # ...and at least, on the shortest compact canvas
NEIGHBOUR = 0.62       # neighbours' size, as on the normal shelf
GAP = 26               # between the big cart and a neighbour; Systems: between any two
MOST = 6               # Systems: consoles drawn on each side of the chosen one, at most
WIDEST = 0.72          # of the canvas: the big one, so a slice of both neighbours always shows (owner's pick C, 2026-11-23)
BUTTONS_SHELF = (("Back", "b"), ("Search", "l"), ("Menu", "start"))
BUTTONS_HOME = (("Search", "l"), ("Sort", "r"), ("Menu", "start"))


def is_compact(w: int, h: int) -> bool:
    """Narrower than 3:2. Exactly 3:2 (the SP's 720x480) and anything wider keep the normal layout, and so does every
    d-pad handheld (profiles.NORMAL_LAYOUT: the RG35XX SP's 640x480, owner's pick A 2026-12-15)."""
    from .profiles import NORMAL_LAYOUT
    return w * 2 < h * 3 and not NORMAL_LAYOUT[0]


def _items(r, app):
    """(count, centre index as a float, selected index, get(i, height, dim) -> Surface, title, subtitle)."""
    if app.mode == "home":
        shelves = app.shelves
        sel = app.home_i
        shelf = shelves[sel] if shelves else None

        def get(i, h, dim):
            return r.consoles.get(shelves[i].id, h, dim="less" if dim else False)

        from . import add_system
        n_games = len(shelf.games) if shelf else 0
        return (len(shelves), app.home_cam, sel, get, shelf.title if shelf else "",
                add_system.subtitle(app, shelf) or f"{n_games} game{'s' if n_games != 1 else ''}")
    shelf = app.shelf
    games = shelf.games if shelf else []
    sel = app.index

    def get(i, h, dim):
        return r.art.get(games[i], h, dim=dim)

    game = games[sel] if games else None
    from . import file_names
    sub = (f"{file_names.name(game) if file_names.shown(app, game) else game.system.name}   {sel + 1} / {len(games)}" if game and game.system else
           f"{sel + 1} / {len(games)}" if games else "")
    return len(games), app.cam, sel, get, game.title if game else shelf.title if shelf else "", sub


ROW_DP, ROW_TOP_DP, ROW_SIDE_DP, ROW_GAP_DP, WORD_DP = 52, 8, 14, 8, 16
TITLE_H = 150          # under the shelf's top: plank, title and the line under it
HEAD = 44              # over the big cart


def metrics(app, w: int) -> tuple:
    """(canvas pixels per dp, insets (l, t, r, b) in canvas pixels, the system's font size)."""
    if getattr(app, "build", "") == "android":
        from .android import mobile_menu
        _, _, d, inset, ts = mobile_menu.metrics(app)
        return d, inset, ts
    return w / 393.0, (0, 0, 0, 0), 1.0


def bar_room(app) -> int:
    """The console bar's place at the bottom, kept on pages without it too (so the shelf doesn't jump); 0 with the bar off."""
    theme = getattr(app, "theme", None)
    if theme is None or getattr(theme, "bar_mode", "off") == "off":
        return 0
    from .bars import bar_height
    return bar_height(theme, None)


def layout(h: int, app=None) -> dict:
    """Where things go down a compact canvas of height h (real pixels); the owner's low shelf (2026-11-23, upright and the cover): one row of
    buttons at the top, the shelf, its title and the console bar at the bottom, by the thumb. "row" = (top, bottom) of the buttons, "floor" =
    the shelf, "big" = the chosen cart's height, "bottom" = where the bar ends (over the system's gesture strip), "bar_top"; "keys" = the height of the
    row by the thumb under the bar (Android, a finger: android/thumbs.py), 0 = none."""
    w = app.canvas.get_width() if app is not None else int(720 * scale.S)
    d, (_, top, _, low), ts = metrics(app, w)
    row_top = int(top + ROW_TOP_DP * d)
    row_bottom = int(row_top + max(ROW_DP * d, WORD_DP * d * ts * 1.3 + 12 * d))
    keys, under = _thumbs(app, h, d, ts)
    if under and h - low - under - bar_room(app) - P(TITLE_H) - row_bottom - P(HEAD) < MIN_BIG_H * scale.S * 0.6:
        keys = under = 0                       # too short a screen (a low window, huge words): Back stays in the top row
    bottom = int(h - low - under)
    bar_top = bottom - bar_room(app)
    floor = bar_top - P(TITLE_H)
    big = max(MIN_BIG_H * scale.S * 0.6, min(BIG_H * scale.S, floor - row_bottom - P(HEAD)))
    return {"row": (row_top, row_bottom), "floor": int(floor), "big": big, "bottom": bottom, "bar_top": int(bar_top), "keys": keys}


def _thumbs(app, h: int, d: float, ts: float) -> tuple:
    """Android: (height of the row by the thumb, its room in all); elsewhere none."""
    if getattr(app, "build", "") != "android":
        return 0, 0
    from .android import thumbs
    return thumbs.room(app, h, d, metrics(app, app.canvas.get_width())[1], ts)


def thumb_keys(app, w: int, h: int) -> list:
    lay = layout(h, app)
    if not lay["keys"]:
        return []
    from .android import thumbs
    d, inset, _ = metrics(app, w)
    return thumbs.keys(app, w, lay["bottom"], lay["keys"], d, inset)


def _sort_button(app) -> bool:
    """Android, a finger, a game shelf: its Sort button (a pad has R1)."""
    if getattr(app, "build", "") != "android" or app.mode != "shelf":
        return False
    from . import hold_menu
    from .android import thumbs
    return thumbs.wanted(app) and hold_menu.sortable(app)


def buttons(app, w: int, h: int) -> list:
    """[(rect, label, hit kind, hit arg)] of the row at the top: Back / Search / Menu (Systems: Search / Sort / Menu), and Recent at the right
    once a game has been played."""
    d, (left, _, right, _), _ = metrics(app, w)
    lay = layout(h, app)
    top, bottom = lay["row"]
    items = [(lab, "action", act) for lab, act in (BUTTONS_HOME if app.mode == "home" else BUTTONS_SHELF)
             if not (lay["keys"] and act == "b")]                # Back is by the thumb then
    if _sort_button(app):
        items.insert(len(items) - 1, ("Sort", "sort", None))
    if getattr(app, "build", "") == "android":
        from .android import recent_chip
        if recent_chip.played(app):
            items.append(("Recent", "switcher-chip", None))
    m, g, n = ROW_SIDE_DP * d, ROW_GAP_DP * d, len(items)
    bw = (w - left - right - 2 * m - (n - 1) * g) / n
    return [(pygame.Rect(int(left + m + k * (bw + g)), top, int(bw), bottom - top), *it) for k, it in enumerate(items)]


def _word(words: str, size: float, room: float):
    """One line, smaller only when it must be."""
    size = max(8, int(size))
    while size > 8 and font(size).size(words)[0] > room:
        size -= 1
    return text(size, words, CREAM)


def _draw_buttons(r, c, app, back) -> None:
    w, h = c.get_size()
    d, _, ts = metrics(app, w)
    for rect, label, kind, arg in buttons(app, w, h):
        pygame.draw.rect(c, TILE, rect, border_radius=int(16 * d))
        if kind == "switcher-chip":
            pygame.draw.rect(c, RECENT_EDGE, rect, max(1, int(d)), border_radius=int(16 * d))
        t = _word(label, WORD_DP * d * ts, rect.w - 8 * d)
        c.blit(t, t.get_rect(center=rect.center))
        pointer.squeeze_area(c, rect, kind, arg, 16 * d, back)
        pointer.hit(rect, kind, arg)
    for rect, label, kind, arg in thumb_keys(app, w, h):
        from .android import thumbs
        under = c.copy() if pointer.SQUEEZE[0] is not None and pointer.SQUEEZE[0]._part(kind, arg) > 0 else None      # the squeeze puts back what is behind it (the bar's colour)
        thumbs.draw_key(c, rect, d, TILE, arg)
        if label:
            t = _word(label, WORD_DP * d * ts, rect.w - 8 * d)
            c.blit(t, t.get_rect(center=rect.center))
        if under is not None:
            pointer.squeeze_area(c, rect, kind, arg, 16 * d, under)
        pointer.hit(rect, kind, arg)


def _shuffled(r, app, drawn, w) -> list:
    """The carts where they rest are noted; on their way to a new sort's places, drawn there (sort_shuffle.py)."""
    games = app.shelf.games
    sort_shuffle.rest(app, {games[i].key: (x - w / 2, lift, surf.get_height(), games[i]) for _, x, surf, lift, i in drawn})
    m = sort_shuffle.moving(app)
    if m is None:
        return drawn
    here = {games[i].key: (surf, i) for _, _, surf, _, i in drawn}
    targets = {games[i].key: (x - w / 2, lift, surf.get_height()) for _, x, surf, lift, i in drawn}
    out = []
    for key, to in sort_shuffle.plan(m, targets, w):
        surf, i = here.get(key, (None, app.index + m.after.get(key, 0)))
        if surf is None or surf.get_height() != round(to["h"]):
            surf = r.art.get(m.games[key] if key in m.games else games[i], to["h"], dim=key != m.sel)
        if to["alpha"] < 1:
            surf = surf.copy()
            surf.set_alpha(int(255 * to["alpha"]))
        out.append((0, w / 2 + to["x"], surf, to["lift"], i))
    return out


def _clip(r, c, app, rect, floor) -> None:
    """The chosen game's clip (on Android four stills of it) on its label, as on every shelf (shelf_fx.py)."""
    player, game = getattr(app, "video", None), app.game
    if player is None or game is None or player.key != game.key or getattr(player, "behind", False):
        return
    from . import anim, shelf_fx
    shelf_fx._label_video(r, c, game, {"h": rect.h, "zoom": 1.0, "lift": 0, "x": rect.centerx, "cy": rect.centery}, floor, player,
                          anim.kind_of(game.system.media))


def _row(app, r, big_h: float, n: int, cam: float, w: int) -> dict:
    """Systems: {i: centre}, each console beside the one before it by both their widths, the chosen one in the middle (the owner's narrow Wii,
    2026-11-23). On the way to the next one the places are blended, as on a shelf of mixed shapes (shelf_fx._WidthSpacing)."""
    gap, seen = pxf(GAP), {}

    def width(i, part):
        if (i, part) not in seen:
            aspect = r.consoles.aspect(app.shelves[i].id)
            h = min(big_h * part, w * WIDEST * part / aspect)
            seen[i, part] = max(8, round(h / 4) * 4) * aspect          # the size it is drawn in at rest (consoles.ConsoleCache.get)
        return seen[i, part]

    def rest(k):
        out = {k: 0.0}
        for way in (1, -1):
            i, edge = k, width(k, 1.0) / 2
            while 0 <= i + way < n and abs(i + way - k) <= MOST and edge + gap < w:      # (w, not w / 2: also where it is going)
                i += way
                wide = width(i, NEIGHBOUR)
                out[i] = way * (edge + gap + wide / 2)
                edge += gap + wide
        return out
    k = max(0, min(n - 1, int(cam)))
    here, f = rest(k), cam - k
    if f > 0 and k + 1 < n:
        there = rest(k + 1)
        here = {i: here[i] * (1 - f) + there[i] * f for i in here if i in there}
    return {i: w / 2 + x for i, x in sorted(here.items()) if abs(x) - width(i, 1.0) / 2 < w / 2}       # on the screen


def stickers(app) -> bool:
    return seal_stamp.wanted(app) or star_sticker.wanted(app)


def seal(c, app, game, cart) -> None:
    """The favourite's star (#5) and the game's RetroAchievements seal (new here with its stamp, #18)."""
    from . import ra_progress
    star_sticker.draw(c, app, game, cart, dim=game is not app.game)
    p = ra_progress.progress_for(game.key)
    if p and seal_stamp.wanted(app):
        seal_stamp.draw(c, app, game, p[2], cart)


def _effect(app):
    """The launch's insert / the return's eject on the shelf, or None."""
    game = app.game if app.mode == "shelf" else None
    return (app.fx.get("insert", app.t, game.key) or app.fx.get("eject", app.t, game.key)) if game is not None else None


def _going(r, app, fx, surf, x, lift, lay, bar_h, w) -> tuple:
    """(picture, (centre x, centre y), its frame info) of the cart going into / coming out of the bar (shelf_fx.py's own timelines)."""
    from . import anim, bars, shelf_fx
    game, p = app.game, fx.progress(app.t)
    kind = anim.kind_of(game.system.media)
    cy = lay["floor"] - surf.get_height() / 2 - lift
    st = {"x": x, "rest_cy": cy, "cy": cy, "h": surf.get_height(), "w": surf.get_width(), "zoom": 1.0, "angle": 0.0, "squash": 1.0,
          "lift": lift, "alpha": 1.0, "smooth": True, "shadow": True}
    if kind == "box":
        info = shelf_fx._box_focus(st, fx, p)
        st["cy"] -= st["lift"] - lift
    else:
        sid = r.bar_system(app)
        info = shelf_fx._slot_focus(st, fx, p, kind, w, lay["bottom"], bar_h, bars.bar_notch(r.theme, sid, r.bar_cart_w(app)),
                                    P(bars.slot_spare(sid)), sid=sid, top=lambda tall: slot_door.top(app, r.theme, sid, tall))
        if kind == "disc" and abs(st["angle"]) > 0.5:
            surf = shelf_fx.spun(game, surf, st["angle"], 1.0, False)
    if abs(st["zoom"] - 1) > 0.004:
        surf = pygame.transform.smoothscale(surf, (max(1, int(surf.get_width() * st["zoom"])), max(1, int(surf.get_height() * st["zoom"]))))
    if st["alpha"] < 0.999:
        surf = surf.copy()
        surf.set_alpha(int(255 * st["alpha"]))
    return surf, (st["x"], st["cy"]), info


def _real_shelf(r, c, app, drawn, n, cam, sel, big_h, w, back, dy, home) -> list:
    """The real shelf (owner 2026-11-26: "real sliding shelf isn't working vertical"): the board under the carts, then their soft
    shadows. Sliding: its ends sit past the first / last cart where those are on the screen, its grain moves with the carts.
    Stationary: both ends in view, only whole carts between them (the chosen one always). Returns the carts to draw."""
    from . import shells, wall_scene
    wood = r.theme.wood()
    if wall_scene.motion_of(r) == "stationary":
        lo, hi = P(wall_scene.END) + P(6), w - P(wall_scene.END) - P(6)
        drawn = [t for t in drawn if t[4] == sel or (t[1] - t[2].get_width() / 2 >= lo and t[1] + t[2].get_width() / 2 <= hi)]
        wall_scene.board(c, back, wood, P(wall_scene.END), w - P(wall_scene.END), 0, dy=dy)
    else:
        at = {t[4]: t for t in drawn}
        big = next((t for t in drawn if t[4] == sel), None)
        nb = min((t[2].get_width() for t in drawn if t[4] != sel), default=big[2].get_width() * NEIGHBOUR if big else 0)
        step = (big[2].get_width() / 2 if big else 0) + pxf(GAP) + nb / 2                # one cart further along
        left = right = None
        if 0 in at:
            x0, s0 = at[0][1], at[0][2].get_width()
            left = x0 - s0 / 2 - wall_scene.margin(w, s0)
        if n - 1 in at:
            x1, s1 = at[n - 1][1], at[n - 1][2].get_width()
            right = x1 + s1 / 2 + wall_scene.margin(w, s1)
        wall_scene.board(c, back, wood, left if left is not None and left > -P(300) else None,
                         right if right is not None and right < w + P(300) else None, w / 2 - cam * step, dy=dy)
    rest = (big_h, big_h * NEIGHBOUR)
    for _, x, surf, lift, i in drawn:
        if home:
            key, tint = ("console", app.shelves[i].id), None
        else:
            g = app.shelf.games[i]
            colour, finish = shells.resolve(r.theme, g)
            tint = shells.parse_hex(colour) if finish == "clear" and str(colour).startswith("#") else None
            key = (g.system.media, tint is not None, round(100 * surf.get_width() / max(1, surf.get_height())))
        wall_scene.shadow(c, surf, key, x, lift, tint, rest=rest, dy=dy)
    return drawn


def draw(r, c: pygame.Surface, app) -> None:
    w, h = c.get_size()
    home = app.mode == "home"
    lay = layout(h, app)
    from .wall_scene import FLOOR as WALL_FLOOR
    r.wall_dy = lay["floor"] - P(WALL_FLOOR)            # the house wall's lower part and the real shelf follow the low floor
    real = r.theme.real_shelf() != "off"
    back = r.background(None if home else app.shelf)
    c.blit(back, (0, 0))
    if getattr(app, "build", "") == "android":      # desk stickers, over the carts' part of the screen
        from .android import desk_touch
        desk_touch.draw_stickers(c, app)
    n, cam, sel, get, title, sub = _items(r, app)
    floor, big_h = lay["floor"], lay["big"]
    # the console bar (the same setting and rules as on every canvas: Renderer.bar_visible)
    bar = not home and app.shelf is not None and r.bar_visible(app)
    slide = r._bar_slide(app, bar) if not home and app.shelf is not None else None
    fx = _effect(app)
    bar_h = 0
    if bar or slide is not None:
        from . import bars
        sid, cart_w, slot_w, fade_from = r.bar_system(app), r.bar_cart_w(app), r.slot_width(app), r._fade_from(app)
        bar_h = bars.bar_height(r.theme, sid)
        stage = c.subsurface((0, 0, w, lay["bottom"]))
        bars.draw_bar_back(stage, r.theme, slide or 0, sid, cart_w, slot_w, fade_from=fade_from, door=slot_door.state(app, r.theme, sid))
    else:
        r.slot_moving = False
    if not real and r.theme.scene in ("wall", "desk"):  # Stationary edgeless (stored "off"): the still shelf past both edges (wall_scene.still_band)
        from . import wall_scene
        if r.theme.room():
            from . import room
            band, y = room.band(back, r.theme.wood(), r.wall_dy)
        else:
            band, y = wall_scene.still_band(back, r.theme.wood(), r.wall_dy)
        c.blit(band, (0, y))
    elif not real:
        c.blit(r.plank(), (0, floor))
    elif not n:                                          # an empty shelf: the board alone, both ends in view
        from . import wall_scene
        wall_scene.board(c, back, r.theme.wood(), P(wall_scene.END), w - P(wall_scene.END), 0, dy=r.wall_dy)
    info = {}
    if n:
        from .anim import ease_in_cubic, ease_out_cubic, span
        others = 1.0                                 # how far the other carts are from their places
        if fx is not None:
            q = fx.progress(app.t)
            others = 1 - ease_in_cubic(span(q, 0.0, 0.2)) if fx.kind == "insert" else ease_out_cubic(span(q, 0.5, 0.78))
        big = get(sel, big_h, False)
        half = min(big.get_width(), w * WIDEST) / 2
        drawn = []

        def sized(i, d):
            near = min(abs(d), 1.0)
            part = 1 - (1 - NEIGHBOUR) * near
            surf = get(i, big_h * part, abs(d) > 0.5)
            if surf.get_width() > w * WIDEST * part + 1:         # too wide: as wide as allowed, so lower too
                surf = get(i, surf.get_height() * w * WIDEST * part / surf.get_width(), abs(d) > 0.5)
            return surf, near
        row = _row(app, r, big_h, n, cam, w) if home else {}
        for i in row if home else range(max(0, int(cam) - 2), min(n, int(cam) + 3)):
            d = i - cam + (bin_drop.shift(app, i) if not home else 0.0)
            surf, near = sized(i, d)
            x = row[i] if home else w / 2 + d * (half + pxf(GAP) + surf.get_width() / 2)      # right beside the big one, by its own width
            if x + surf.get_width() / 2 < 0 or x - surf.get_width() / 2 > w:
                continue
            lift = pxf(16) * (1 - near) + (math.sin(rest.bob_t(app) * 2.4) * pxf(2) * (1 - near) if i == sel else 0)
            drawn.append((abs(d), x, surf, lift, i))
        drawn.sort(key=lambda t: -t[0])
        if not home and sort_shuffle.wanted(app):
            drawn = _shuffled(r, app, drawn, w)
        if fx is not None:                                       # the one that goes is in front
            drawn.sort(key=lambda t: t[4] == sel)
        if real:
            drawn = _real_shelf(r, c, app, drawn, n, cam, sel, big_h, w, back, r.wall_dy, home)
        for _, x, surf, lift, i in drawn:
            if fx is not None and i == sel:
                pic, at, info = _going(r, app, fx, surf, x, lift, lay, bar_h, w)
                old = c.get_clip()
                c.set_clip(pygame.Rect(0, 0, w, lay["bottom"]).clip(old))
                c.blit(pic, (at[0] - pic.get_width() / 2, at[1] - pic.get_height() / 2))
                if stickers(app) and 0 <= i < len(app.shelf.games):
                    seal(c, app, app.shelf.games[i], pic.get_rect(center=(round(at[0]), round(at[1]))))
                c.set_clip(old)
                continue
            if fx is not None:
                x += math.copysign(1, i - sel) * w * 0.75 * (1 - others)
            rect = pygame.Rect(int(x - surf.get_width() / 2), int(floor - surf.get_height() - lift),
                               surf.get_width(), surf.get_height())
            if app.jump_tab is not None and not home and i == sel:
                jump_tab.draw(c, app, app.game, x, rect.y)           # the tab after a jump, behind its cart
            pic = pointer.squeezed(surf, "item", i)                  # Android: under a finger
            c.blit(pic, rect if pic is surf else pic.get_rect(center=rect.center))
            if i == sel and not home and pic is surf and getattr(app, "build", "") == "android":
                _clip(r, c, app, rect, floor)
            if not home and stickers(app) and 0 <= i < len(app.shelf.games):
                seal(c, app, app.shelf.games[i], pic.get_rect(center=rect.center))
            pointer.hit(rect, "item", i)
    if not n and not home and app.shelf is not None:
        from . import empty_shelf
        if empty_shelf.shows(app, app.shelf):
            empty_shelf.draw_compact(c, app, app.shelf, floor, big_h)
            sub = empty_shelf.COMPACT
    if not n and not any((getattr(app, "library", None) or {}).values()):      # upright / cover: say why, not only "0 games"
        title, sub = "No games found", "Menu > Games & Library > ROM folder"
    # title and system / count under the shelf; they step aside while a game goes in or comes out
    alpha = r._title_alpha(app) if not home else 1.0
    y = floor + P(78)
    if not home and time_chip.shown(app):                         # the time just played takes the line's place (#17)
        time_chip.draw(c, app, w / 2, y + P(54))
        sub = ""
    for words, size, colour in ((title, 32, CREAM), (sub, 20, GREY)):
        if words:
            t = text(P(size), ellipsize(words, font(P(size)), w - P(60)), colour)
            if alpha < 1:
                t = t.copy()
                t.set_alpha(int(255 * alpha))
            c.blit(t, ((w - t.get_width()) // 2, y))
            y += t.get_height() + P(6)
    if bar_h:
        bars.draw_bar_front(stage, r, r.theme, r.battery(), r.charging(), slide or 0, closed=info.get("closed", False),
                            flash=info.get("flash", 0.0), system_id=sid, quiet=info.get("quiet", False), cart_w=cart_w, slot_w=slot_w,
                            fade_from=fade_from, door=slot_door.state(app, r.theme, sid), doors=slot_door.wanted(app, r.theme))
        if lay["bottom"] < h and (slide or 0) < bar_h:            # its colour goes on under the gesture strip
            c.fill(c.get_at((P(2), lay["bottom"] - 2))[:3], (0, lay["bottom"], w, h - lay["bottom"]))
    _draw_buttons(r, c, app, back)
    if info.get("fade", 0) > 0:                                   # launching: everything goes to black
        veil = pygame.Surface((w, h))
        veil.set_alpha(int(255 * min(1.0, info["fade"])))
        c.blit(veil, (0, 0))
