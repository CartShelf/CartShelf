"""The in-game menu's stage-3 pieces, drawn with pygame and CartShelf's own looks (menu_look rows, ra_look tokens, the port
achievements' rarity glow): the tab bar, This game's rows and values, the hints, an achievement's badge and card. Used twice, so the
two always match: by CartShelf / the drawing child to pre-draw the pieces the watcher pastes (kit.py), and by draw.compose (the
cold-start fallback and the tests' reference picture). Sizes and places: geom.py.
"""
from __future__ import annotations

import os

import pygame

from .. import one_pixel  # noqa: F401 - the guard round pygame's smoothscale (tests/test_one_pixel.py)
from . import geom

PLATE = (26, 26, 32)


def _ml():
    from .. import menu_look as ml
    return ml


def tab_bar(active: int, names=None) -> pygame.Surface:
    """The tabs with the active one as a cream pill, and "L1 / R1" at the right end where it fits. `names`: other tabs than the
    in-game menu's first three (the 4- / 5-tab bars, CartShelf's This game / system panel); `active` = the index in them. Five
    names are a little smaller so they fit the bar."""
    from ..art import text
    ml = _ml()
    w, h = geom.TABBAR_SIZE
    names = list(geom.TABS if names is None else names)
    size, pad = 16, 10
    for size, pad in ((16, 10), (15, 8), (14, 7), (13, 6)):
        if sum(text(size, n, ml.GREY).get_width() + 2 * pad + 6 for n in names) - 6 <= w:
            break
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    x = 0
    for i, name in enumerate(names):
        on = i == active
        t = text(size, name, ml.INK if on else ml.GREY)
        r = pygame.Rect(x, 1, t.get_width() + 2 * pad, 24)
        if on:
            pygame.draw.rect(s, ml.CREAM, r, border_radius=12)
        s.blit(t, (r.x + pad, r.centery - t.get_height() // 2))
        x = r.right + 6
    lk = text(13, "L1 / R1", ml.DIM)
    if x + 6 <= w - lk.get_width():          # only where it fits (four tabs fill the bar; the hints say L1 R1 Tabs too)
        s.blit(lk, (w - lk.get_width(), h // 2 - lk.get_height() // 2))
    return s


def paragraph(words: str, lines: int = 2) -> pygame.Surface:
    from ..art import font, text
    ml = _ml()
    lines = ml.wrap(words, font(16), geom.ROW_W - 16, lines)
    s = pygame.Surface((geom.ROW_W, 22 * len(lines) + 2), pygame.SRCALPHA)
    for k, ln in enumerate(lines):
        s.blit(text(16, ln, ml.WORDS), (0, k * 22))
    return s


OUTLINE = (12, 12, 16)
_AROUND = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1))


def outlined(size: int, words: str, colour) -> pygame.Surface:
    """Words as the shelves' bottom line draws them (a soft drop shadow) plus a 1 px dark outline, with geom.STATUS_PAD of room
    on every side (owner's pick A, 2026-12-03: readable over a white or yellow sky)."""
    from ..art import text
    pad = geom.STATUS_PAD
    t = text(size, words, colour)
    s = pygame.Surface((t.get_width() + 2 * pad, t.get_height() + 2 * pad), pygame.SRCALPHA)
    sh = text(size, words, (0, 0, 0)).copy()
    sh.set_alpha(150)
    s.blit(sh, (pad + 1, pad + 2))
    dark = text(size, words, OUTLINE)
    for dx, dy in _AROUND:
        s.blit(dark, (pad + dx, pad + dy))
    s.blit(t, (pad, pad))
    return s


def battery(level: int, charging: bool) -> pygame.Surface:
    """The shelves' battery icon (battery_icon.py) with the same 1 px dark outline, geom.ICON_PAD of room round it."""
    from ..battery_icon import icon
    pad = geom.ICON_PAD
    ic = icon(level, charging)
    s = pygame.Surface((ic.get_width() + 2 * pad, ic.get_height() + 2 * pad), pygame.SRCALPHA)
    dark = pygame.mask.from_surface(ic).to_surface(setcolor=OUTLINE + (230,), unsetcolor=(0, 0, 0, 0))
    for dx, dy in _AROUND:
        s.blit(dark, (pad + dx, pad + dy))
    s.blit(ic, (pad, pad))
    return s


STATUS_INK, PCT_INK = (240, 240, 244), (230, 230, 234)     # as the shelves' clock and %


def _spelled(c, size, words, colour, tokens, right: int) -> int:
    """`words` glyph by glyph (as kit.compose pastes them), ending at `right`; returns where they start."""
    from .kit import _tokens
    pad, mid = geom.STATUS_PAD, geom.STATUS_MID
    pics = [outlined(size, t, colour) for t in _tokens(words, tokens)]
    x = right - sum(p.get_width() - 2 * pad for p in pics)
    at = x
    for p in pics:
        c.blit(p, (at - pad, mid - p.get_height() // 2))
        at += p.get_width() - 2 * pad
    return x


def status(c, st: dict) -> None:
    """The clock, the battery icon and its % at the top right of `c` (draw.compose; kit.compose pastes the same from pieces)."""
    if not st or not st.get("clock"):
        return
    ipad, mid = geom.ICON_PAD, geom.STATUS_MID
    x = c.get_width() - geom.STATUS_RIGHT
    if st.get("level") is not None:
        x = _spelled(c, geom.PCT_SIZE, f"{st['level']}%", PCT_INK, geom.PCT_TOKENS, x)
        b = battery(st["level"], bool(st.get("charging")))
        x -= geom.ICON_GAP + b.get_width() - 2 * ipad
        c.blit(b, (x - ipad, mid - b.get_height() // 2))
        x -= geom.CLOCK_GAP
    _spelled(c, geom.CLOCK_SIZE, st["clock"], STATUS_INK, geom.CLOCK_TOKENS, x)


def hints(pairs) -> pygame.Surface:
    from .. import hint_keys
    from ..art import text
    ml = _ml()
    s = pygame.Surface((406, 26), pygame.SRCALPHA)
    x = 0

    def wide(k):
        return sum(max(round(20 * k), text(round(13 * k), hint_keys.name(key), ml.INK, True).get_width() + round(12 * k))
                   + 6 + text(round(geom.HINT_WORDS * k), word, ml.CREAM, True).get_width() + 18 for key, word in pairs) - 18
    k = hint_keys.fit_k(wide, s.get_width())                     # (Large / Largest: as big as the row holds; 26 px high holds 120 %)
    for key, word in pairs:
        w = hint_keys.key(s, x, 13, key, 13, ml.INK, ml.CREAM, 20, 12, 20, k=k)
        lab = text(round(geom.HINT_WORDS * k), word, ml.CREAM, True)
        s.blit(lab, (x + w + 6, 13 - lab.get_height() // 2))
        x += w + 6 + lab.get_width() + 18
    return s


HINTS = {geom.TAB_MENU: (("A", "Select"), ("B", "Resume"), ("< >", "Change")),
         geom.TAB_ACH: (("B", "Resume"), ("R1", "Menu")),
         geom.TAB_CTL: (("A", "Change"), ("B", "Resume")),
         geom.TAB_SET: (("< >", "Change"), ("B", "Resume")),
         geom.TAB_SC: (("A", "Change"), ("B", "Resume"))}


# -- achievements ----------------------------------------------------------------------------------------------------------------

def _grey(pic: pygame.Surface) -> pygame.Surface:
    g = pic.copy()
    pa = pygame.PixelArray(g)
    for x in range(g.get_width()):
        for y in range(g.get_height()):
            r, gg, b, a = g.unmap_rgb(pa[x, y])
            v = int((0.3 * r + 0.59 * gg + 0.11 * b) * 0.55)
            pa[x, y] = (v, v, v, a)
    del pa
    return g


def ring_colour(item: dict, source: str):
    """The locked badge's glow: the rarity band for ports (Steam's %), none for RA's drawn tokens."""
    if source != "port":
        return None
    from .. import port_achievements as pa
    return pa.rarity(item.get("pct"))[1]


def _chip(item: dict, source: str) -> str:
    if source == "port":
        p = item.get("pct")
        if isinstance(p, (int, float)):
            return f"{p:.1f}%" if p < 10 else f"{p:.0f}%"
        return ""
    pts = item.get("points")
    return f"{pts}" if pts else ""


def badge(item: dict, source: str, earned: bool) -> pygame.Surface:
    """One achievement's badge, BADGE + 14 px square: the picture on a small dark plate (a port's own icon, greyed while locked;
    RA: ra_look's token), the soft glow on locked ones (ports' rarity band) and the number chip (%, or RA points)."""
    from .. import ra_look
    from ..art import text
    ml = _ml()
    d, pad = geom.BADGE, 7
    s = pygame.Surface((d + pad * 2, d + pad * 2), pygame.SRCALPHA)
    plate = pygame.Rect(pad - 3, pad - 3, d + 6, d + 6)
    ring = ring_colour(item, source)
    if not earned and ring:
        for i, a in enumerate((18, 34, 50)):
            pygame.draw.rect(s, (*ring, a), plate.inflate(6 - i * 2, 6 - i * 2), border_radius=9)
    pygame.draw.rect(s, PLATE, plate, border_radius=8)
    icon = item.get("icon") or ""
    pic = None
    if source == "port" and icon and os.path.isfile(icon):
        try:
            pic = pygame.transform.smoothscale(pygame.image.load(icon), (d, d))
            if not earned:
                pic = _grey(pic)
        except pygame.error:
            pic = None
    if pic is None:
        pic = ra_look.token(earned, d, bool(item.get("hard")))
    else:
        pic = pic.convert_alpha() if pygame.display.get_init() and pygame.display.get_surface() else pic
        mask = pygame.Surface((d, d), pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, d, d), border_radius=6)
        p2 = pygame.Surface((d, d), pygame.SRCALPHA)
        p2.blit(pic, (0, 0))
        p2.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        pic = p2
    s.blit(pic, (pad, pad))
    if not earned and ring:
        pygame.draw.rect(s, (*ring, 230), plate.inflate(-1, -1), 2, border_radius=8)
    words = _chip(item, source)
    if words:
        t = text(10, words, ml.CREAM)
        chip = pygame.Rect(0, 0, t.get_width() + 6, t.get_height() + 1)
        chip.bottomright = (plate.right + 1, plate.bottom + 1)
        pygame.draw.rect(s, (14, 14, 18), chip, border_radius=5)
        s.blit(t, (chip.x + 3, chip.y))
    return s


def card(item: dict, source: str) -> pygame.Surface:
    """The chosen badge's card without its last line (Locked / Earned <date>: the watcher writes that, it can change):
    the name, how rare / how many points, the description."""
    from ..art import ellipsize, font, text
    ml = _ml()
    x, y, w, h = geom.CARD
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, (30, 32, 42), s.get_rect(), border_radius=10)
    right = ""
    colour = ml.GREY
    if source == "port":
        from .. import port_achievements as pa
        p = item.get("pct")
        word, colour = pa.rarity(p)
        if isinstance(p, (int, float)) and word:
            right = f"{word}: {p:.1f}% of Steam players"
    elif item.get("points"):
        right = f"{item['points']} points"
    rt = text(14, right, colour) if right else None
    title_w = w - 28 - (rt.get_width() + 12 if rt else 0)
    s.blit(text(18, ellipsize(item.get("title") or "", font(18), title_w), ml.CREAM), (14, 10))
    if rt:
        s.blit(rt, (w - 14 - rt.get_width(), 13))
    s.blit(text(15, ellipsize(item.get("desc") or "", font(15), w - 28), ml.GREY), (14, 38))
    return s


def note(words: str) -> pygame.Surface:
    from ..art import text
    return text(14, words, _ml().GREY)


# -- Controls (the button mapper, owner's pick A5 2026-12-17) ----------------------------------------------------------------------
CHIP_SIZE = 14


def chip_size() -> int:
    """The chips' letters at the Text size (owner 2026-12-18: the pad picture's buttons follow it too); the chip, its ring and the
    gaps between chips grow with them (ctl_device), so nothing overlaps at Largest."""
    from ..art import TEXT_SCALE
    return round(CHIP_SIZE * TEXT_SCALE[0])
CHIP_STATES = ("n", "s", "r", "rs", "q")      # normal, chosen (cream ring), changed (orange ring), both, waiting for a press


def ctl_device() -> tuple:
    """The RG SP's base (menu_held.outline from the hinge down) with each chip's leader line, as one piece: (surface, its top
    left, the chips' anchors {button: (x, y, "l" | "r")}: y = the chip's middle, x = its left ("l") or right ("r") edge)."""
    from .. import menu_held as mh
    from . import screen
    k = geom.CTL_K
    o = mh.outline(k)
    cut = round(102 * k)
    dev = o.subsurface((0, cut, o.get_width(), o.get_height() - cut))
    ox, oy = geom.CTL_DEV
    top = oy - 10
    s = pygame.Surface((screen.PANEL_W, geom.CTL_HELP_Y - 4 - top), pygame.SRCALPHA)
    s.blit(dev, (ox, oy - top))
    size = chip_size()
    chip_h = size + 10 + 8
    grow = max(0, size - CHIP_SIZE)              # Text size Large / Largest: the chips a little further apart
    left_pitch, pitch = geom.CTL_LEFT_PITCH + grow, geom.CTL_PITCH + grow   # (rings 2 px apart at every size, as at Medium)

    def target(name):
        x, y = mh.PLACES["DPAD" if name == "D-pad" else name]
        return ox + round(x * k), oy + round(y * k) - cut

    anchors = {}
    for i, n in enumerate(geom.CTL_LEFT):
        anchors[n] = (ox - 6, oy + 2 + i * left_pitch + chip_h // 2, "r")
    for i, n in enumerate(geom.CTL_RIGHT):
        anchors[n] = (ox + dev.get_width() + 6, oy - 6 - grow + i * pitch + chip_h // 2, "l")
    foot = oy + dev.get_height() + 4 + chip_h // 2
    for n in geom.CTL_FOOT:
        tx, _ = target(n)
        anchors[n] = (tx - 14, foot, "r") if n == "SELECT" else (tx + 14, foot, "l")
    for n, (x, y, side) in anchors.items():
        tx, ty = target(n)
        pygame.draw.line(s, mh.LINE, (x, y - top), (tx, ty - top), 1)
        pygame.draw.circle(s, mh.EDGE, (tx, ty - top), 2)
    s.blit(dev, (ox, oy - top))                  # (over the lines' ends)
    for n in anchors:
        tx, ty = target(n)
        pygame.draw.circle(s, mh.EDGE, (tx, ty - top), 2)
    return s, (0, top), anchors


def ctl_chip(label: str, state: str = "n") -> pygame.Surface:
    """One button's chip on its dark plate: the button it acts as; a ring when changed (orange) or chosen (cream)."""
    from .. import menu_held as mh
    from ..art import text
    ml = _ml()
    size = chip_size()
    words = text(size, "?" if state == "q" else label, mh.CHIP_INK, True)    # (size is the Text size's already)
    h = size + 10
    chip = pygame.Surface((max(h, words.get_width() + 16), h), pygame.SRCALPHA)
    pygame.draw.rect(chip, mh.CHIP, chip.get_rect(), border_radius=h // 2)
    chip.blit(words, ((chip.get_width() - words.get_width()) // 2, (h - words.get_height()) // 2))
    s = pygame.Surface((chip.get_width() + 8, h + 8), pygame.SRCALPHA)
    r = s.get_rect()
    pygame.draw.rect(s, mh.PLATE, r, border_radius=r.height // 2)
    if state in ("s", "rs", "q"):
        pygame.draw.rect(s, ml.CREAM, r, 2, border_radius=r.height // 2)
    if state in ("r", "rs"):                      # orange outside, the cream ring (chosen) just inside it
        pygame.draw.rect(s, geom.CTL_RING, r, 3, border_radius=r.height // 2)
    s.blit(chip, (4, 4))
    return s


def ctl_row(label: str, words: str, i: int, chosen: bool, kind: str = "choice") -> pygame.Surface:
    from ..menus import Item
    from . import screen
    ml = _ml()
    if kind == "choice":
        item = Item(label, "choice", options=[(0, words)], value=0)
    else:
        item = Item(label, "action", right=words)
    return ml._row(item, i, chosen, screen.PANEL_W - 48)


SCOPE_WORDS = {"game": "This game", "system": "Every game on this system"}   # "Change for" row (owner 12-18: one name everywhere)


def ctl_help_words(key: str) -> str:
    from . import menu
    if key in menu.CTL_HELP:                      # (first: "press_hold" & co. are their own sentences)
        return menu.CTL_HELP[key]
    if key.startswith("press_"):
        return f"Press the button {key[6:]} should act as ({key[6:]} again: back to normal). MENU cancels."
    if key.startswith("none_"):
        return f"Nothing does {key[5:]} in this game now. {menu.CTL_HELP['pick']}"
    return menu.CTL_HELP.get(key, "")


def ctl_help(key: str, words: str | None = None) -> pygame.Surface:
    """The line under the tab: a key of ctl_help_words, or a port's own words."""
    from ..art import font, text
    from . import screen
    ml = _ml()
    lines = ml.wrap(ctl_help_words(key) if words is None else words, font(15), screen.PANEL_W - 70)
    s = pygame.Surface((screen.PANEL_W - 48, 18 * len(lines) + 4), pygame.SRCALPHA)
    for j, ln in enumerate(lines):
        s.blit(text(15, ln, ml.GREY), (0, j * 18))
    return s


def ctl_help_keys() -> list:
    from . import menu
    names = ("A", "B", "X", "Y", "L1", "R1", "L2", "R2", "SELECT", "START")
    return list(menu.CTL_HELP) + [f"press_{n}" for n in names] + [f"none_{n}" for n in names]


def ctl_extra_head(words: str = "Hold buttons") -> pygame.Surface:
    """ "Hold buttons" (a port with on / off rows only: "This game") with a small arrow up (the drawing is above)."""
    from .. import menu_held as mh
    from ..art import text
    from . import screen
    ml = _ml()
    t = text(16, words, ml.CREAM)
    s = pygame.Surface((screen.PANEL_W - 48, t.get_height() + 4), pygame.SRCALPHA)
    s.blit(t, (20, 0))
    m = t.get_height() // 2
    pygame.draw.polygon(s, mh.DIM, ((s.get_width() - 10, m + 3), (s.get_width() - 2, m + 3), (s.get_width() - 6, m - 3)))
    return s


def ctl_more() -> pygame.Surface:
    """ "More" with a small arrow down, on the drawing's page: rows below it (ctl_extra_head's arrow leads back up)."""
    from .. import menu_held as mh
    from ..art import text
    t = text(12, "More", _ml().CREAM)
    s = pygame.Surface((t.get_width() + 14, t.get_height()), pygame.SRCALPHA)
    s.blit(t, (0, 0))
    m, w = t.get_height() // 2, s.get_width()
    pygame.draw.polygon(s, mh.DIM, ((w - 10, m - 3), (w - 2, m - 3), (w - 6, m + 3)))
    return s


def ctl_hold_base(label: str, i: int, chosen: bool) -> pygame.Surface:
    from ..menus import Item
    from . import screen
    return _ml()._row(Item(label, "action", right=" "), i, chosen, screen.PANEL_W - 48)


_HOLD_LAYOUT: dict = {}


def hold_layout(game: str | None = None, rows=None) -> tuple:
    """(chip x, words x, words' size, "hold" shown, two lines) of a game's hold rows at Large / Largest (owner 2026-12-18:
    buttons and words grow, never collide, never leave the row). The chip clears the widest row name and its "hold", and the
    words start after the widest chip a remap can make. The biggest words that fit (the shelf's hint row rule, at worst Medium's
    size), at each size the first that fits of: one line > two lines ("aim with" over "Face buttons") > two lines without the
    word "hold" (the section is "Hold buttons" already); past Medium's size only as a last resort (12, 11 px).
    At Small / Medium: geom's table, as before, unless the widest chip would cover the words (Galaxy with SELECT / START,
    owner 2026-12-18: buttons never collide): then fitted the same way at that size."""
    from ..art import TEXT_SCALE, font, text
    from . import controls, kit, screen
    k = TEXT_SCALE[0]
    x0, gap0 = geom.CTL_HOLD_AT.get(game, (geom.CTL_HOLD_CHIP_X, geom.CTL_HOLD_WORDS_GAP))
    rows = [tuple(r) for r in (controls.HOLD_ROWS.get(game, ()) if rows is None else rows)]
    key = (game, k, tuple(rows))
    if key not in _HOLD_LAYOUT:
        ml = _ml()
        chip = max(ctl_chip(label).get_width() for label in kit.ctl_labels())    # (the widest a remap can make it)
        clear = game != controls.PORT or (                                # (a port's words can be any length)
            max((font(ml.Px(20)).size(r[1])[0] for r in rows), default=0) + 14 + text(round(13 * k), "hold", ml.DIM, True).get_width() <= x0
            and max((x0 + gap0 + _words_w(r[2], r[3], round(13 * k)) for r in rows), default=0) <= screen.PANEL_W - 48 - 6)
        if k <= 1.0 and clear and gap0 >= chip + 6:                                # Small / Medium: the table, when even SELECT clears
            _HOLD_LAYOUT[key] = (x0, x0 + gap0, round(13 * k), True, False)  # its words (46 doesn't: fitted)
            return _HOLD_LAYOUT[key]
        end = screen.PANEL_W - 48 - 6                                    # the row's right edge, a little clear
        name = max((font(ml.Px(20)).size(label)[0] for _, label, _, _ in rows), default=0) + ml.Px(20)

        def place(size, with_hold, two):
            hold = text(size, "hold", ml.DIM, True).get_width() + 6 if with_hold else 0
            x = max(x0, name + 10 + hold) if with_hold else name + 10
            wx = x + chip + 10
            right = max((wx + _words_w(verb, pointer, size, two) for _, _, verb, pointer in rows), default=wx)
            return (x, wx, size, with_hold, two), right <= end

        sizes = list(dict.fromkeys(round(13 * s / 100) for s in range(round(k * 100), 99, -5))) or [round(13 * k)]
        tries = [(n, h, two) for n in sizes for h, two in ((True, False), (True, True), (False, True))] + \
            [(n, False, True) for n in (12, 11) if n < sizes[-1]]        # (the biggest words first: the setting's point)
        for size, with_hold, two in tries:
            got, fits = place(size, with_hold, two)
            if fits:
                break
        _HOLD_LAYOUT[key] = got
    return _HOLD_LAYOUT[key]


def _words_w(verb: str, pointer: str, size: int, two: bool = False) -> int:
    from ..art import text

    def w(part):
        return sum(text(size, word, (0, 0, 0), True).get_width() + 4 for word in part.split())
    return max(w(verb), w(pointer)) if two else w(verb) + w(pointer) + 2


def ctl_hold_words(verb: str, pointer: str, game: str | None = None, rows=None) -> pygame.Surface:
    """A hold row's words around its chip: "hold [chip] aim with Face buttons" (Large / Largest: hold_layout)."""
    from ..art import TEXT_SCALE, text
    from . import screen
    ml = _ml()
    w = screen.PANEL_W - 48
    chip_x, x, size, with_hold, two = hold_layout(game, rows)
    printed = True                                    # (hold_layout's size is final: the Text size is in it)
    h = 24 if not two else 2 * text(size, "Ag", ml.DIM, True).get_height() + 2
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    mid = h // 2
    if with_hold:
        hold = text(size, "hold", ml.DIM, printed)
        s.blit(hold, (chip_x - 6 - hold.get_width(), mid - hold.get_height() // 2))
    left = x
    lines = ((verb, ml.DIM, mid // 2 + 1), (pointer, ml.GREY, mid + mid // 2 - 1)) if two else \
        ((verb, ml.DIM, mid), (pointer, ml.GREY, mid))
    for words, col, y in lines:
        if two:
            x = left
        for word in words.split():            # (one word at a time: the small font's spaces are narrow)
            t = text(size, word, col, printed)
            s.blit(t, (x, y - t.get_height() // 2))
            x += t.get_width() + 4
        x += 2
    return s


def ctl_toggle_row(label: str, on: bool, chosen: bool) -> pygame.Surface:
    """A port's on / off row (controls.toggle_rows), as a menu's own."""
    from ..menus import Item
    from . import screen
    return _ml()._row(Item(label, "toggle", value=bool(on)), 1, chosen, screen.PANEL_W - 48)


def ctl_speed_row(value: int, chosen: bool, kind: str = "gptk") -> pygame.Surface:
    from ..menus import Item
    from . import controls, screen
    lo, hi, step, unit, _ = controls.SPEEDS.get(kind, controls.SPEEDS["gptk"])
    item = Item("Pointer speed", "slider", lo=lo, hi=hi, step=step, unit=unit, value=value)
    return _ml()._row(item, 0, chosen, screen.PANEL_W - 48)


def hold_lines(info) -> dict:
    """A port's own hold rows: the lines under the tab, by the menu's help key."""
    from . import controls
    return {k + key: w for key, i in (info or {}).items() for k, w in (("row_", i["help"]), ("ask_", controls.press_words(i)))}


def ctl_extra(c, v: dict) -> None:
    """The page under the drawing: the hold rows (their chips), a port's on / off rows and the pointer's speed."""
    from . import controls
    sel, rows = v.get("sel"), v.get("hold_rows") or []
    toggles = v.get("toggle_rows") or []
    if rows or toggles:
        c.blit(ctl_extra_head("Hold buttons" if rows else "This game"), (24, geom.CTL_EXTRA_HEAD_Y))
    y = geom.CTL_EXTRA_TOP
    own = rows if v.get("hold_info") else None
    chip_x = hold_layout(v.get("hold_game"), own)[0]
    for i, (key, label, verb, pointer) in enumerate(rows):
        c.blit(ctl_hold_base(label, 1, sel == "hold:" + key), (24, y))
        mid = y + _ml().ROW_PITCH // 2 - 2
        words = ctl_hold_words(verb, pointer, v.get("hold_game"), own)
        c.blit(words, (24, mid - words.get_height() // 2))
        label_now, state = controls.hold_state(v, key)
        p = ctl_chip(label_now, state)
        c.blit(p, (24 + chip_x, mid - p.get_height() // 2))
        y += geom.CTL_EXTRA_PITCH
    for key, label, _ in toggles:
        c.blit(ctl_toggle_row(label, bool((v.get("toggles") or {}).get(key)), sel == "tog:" + key), (24, y))
        y += geom.CTL_EXTRA_PITCH
    if v.get("speed") is not None:
        c.blit(ctl_speed_row(int(v["speed"]), sel == "speed", v.get("speed_kind", "gptk")), (24, y))


def ctl_page(c, view: dict) -> None:
    """The whole tab drawn on `c` (draw.compose: the cold start and the tests' reference for kit.compose)."""
    v = view.get("ctl") or {}
    if v.get("own"):
        c.blit(paragraph(ctl_help_words("own")), (geom.PARA_XY[0], geom.PARA_XY[1] + 20))
        return
    sel = v.get("sel")
    if v.get("page") == "extra":
        ctl_extra(c, v)
        own = {**{"tog_" + r[0]: r[2] for r in v.get("toggle_rows") or []}, **hold_lines(v.get("hold_info"))}
        c.blit(ctl_help(v.get("help") or "pick", own.get(v.get("help"))), (44, geom.CTL_HELP_Y))
        c.blit(ctl_row("Reset to default", "All buttons", 2, sel == "reset", kind="action"), (24, geom.CTL_RESET_Y))
        return
    c.blit(ctl_row("Change for", SCOPE_WORDS.get(v.get("scope", "game"), ""), 0, sel == "scope"), (24, geom.CTL_SCOPE_Y))
    dev, at, anchors = ctl_device()
    c.blit(dev, at)
    for n, (x, y, side) in anchors.items():
        from . import controls
        label, state = controls.chip_state(v, n)
        p = ctl_chip(label, state)
        c.blit(p, (x if side == "l" else x - p.get_width(), y - p.get_height() // 2))
    if v.get("extras"):
        p = ctl_more()
        c.blit(p, (geom.CTL_MORE_AT[0] - p.get_width(), geom.CTL_MORE_AT[1] - p.get_height() // 2))
    c.blit(ctl_help(v.get("help") or "pick"), (44, geom.CTL_HELP_Y))
    c.blit(ctl_row("Reset to default", "All buttons", 2, sel == "reset", kind="action"), (24, geom.CTL_RESET_Y))


# -- Settings and Shortcuts (owner 2026-12-18: the This game panel's tabs in the game too) ------------------------------------------
# Every part is one surface (the pieces kit.draw_set_pieces keeps); set_page / sc_page put them where kit._set_tab / _sc_tab do.

SET_ROW_X, SET_ROW_W = geom.SET_ROW_X, geom.SET_ROW_W


def set_row(label: str, i: int, chosen: bool) -> pygame.Surface:
    """A row without its value (label, the chosen row's bar or the line under it), at the in-game menu's pitch."""
    from ..menus import Item
    from . import kit
    item = Item(label, "choice", options=[(0, "")], value=0)
    return _ml()._row(item, i, chosen, SET_ROW_W, words="", h=kit.ROW_PITCH)


def set_words(words: str, state: str) -> pygame.Surface:
    """A row's value: "off" grey words; "ink" the chosen row's words for its pill (see set_pill)."""
    from ..art import font
    ml = _ml()
    return font(18).render(words, True, ml.INK if state == "ink" else ml.DIM)


def set_cap(i: int, side: str) -> pygame.Surface:
    """A pill's round end (14 x 28) in row i's colour."""
    ml = _ml()
    s = pygame.Surface((28, 28), pygame.SRCALPHA)
    pygame.draw.rect(s, ml.colour(i), s.get_rect(), border_radius=14)
    return s.subsurface((0 if side == "l" else 14, 0, 14, 28)).copy()


def set_dot() -> pygame.Surface:
    """Set at this level (not taken from the level above): an orange dot before the label."""
    s = pygame.Surface((8, 8), pygame.SRCALPHA)
    pygame.draw.circle(s, geom.CTL_RING, (4, 4), 4)
    return s


def sc_chip(words: str, state: str = "n") -> pygame.Surface:
    """A shortcut's button on its plate: "n" plain, "r" changed (orange ring), "w" waiting for the new button (cream ring, "?")."""
    from .. import menu_held as mh
    from ..art import text
    ml = _ml()
    t = text(13, "?" if state == "w" else words, mh.CHIP_INK)
    h = 24
    s = pygame.Surface((max(h, t.get_width() + 16), h), pygame.SRCALPHA)
    r = s.get_rect()
    pygame.draw.rect(s, mh.CHIP, r, border_radius=h // 2)
    if state == "r":
        pygame.draw.rect(s, geom.CTL_RING, r, 2, border_radius=h // 2)
    elif state == "w":
        pygame.draw.rect(s, ml.CREAM, r, 2, border_radius=h // 2)
    s.blit(t, ((s.get_width() - t.get_width()) // 2, (h - t.get_height()) // 2))
    return s


def sc_plus() -> pygame.Surface:
    from ..art import text
    return text(14, "+", _ml().DIM)


def set_help(words: str) -> pygame.Surface:
    from ..art import font, text
    from . import screen
    ml = _ml()
    lines = ml.wrap(words, font(15), screen.PANEL_W - 70)
    s = pygame.Surface((screen.PANEL_W - 48, 18 * len(lines) + 4), pygame.SRCALPHA)
    for j, ln in enumerate(lines):
        s.blit(text(15, ln, ml.GREY), (0, j * 18))
    return s


def sc_button_words(btns) -> str:
    from .menu import sc_button_words as w
    return w(btns)


def _row_y(pos: int) -> int:
    from . import kit
    return kit.ROW_TOP + pos * kit.ROW_PITCH - kit.ROW_PITCH // 2 + 2


NO_ARROWS = ("All shortcuts",)      # Reset to default: A acts, Left / Right do nothing (SP 4 check 2026-12-18)


def ink_words(words: str) -> str:
    """A chosen value's words: "< x >" where Left / Right change it, plain where they don't."""
    return words if words in NO_ARROWS else f"< {words} >"


def _value(c, words: str, i: int, chosen: bool, y: int) -> None:
    """The value at the row's right: grey words, or (chosen) "< words >" on a pill of the row's colour."""
    from . import kit
    cy = y + kit.ROW_PITCH // 2 - 2
    right = SET_ROW_X + SET_ROW_W
    if not chosen:
        t = set_words(words, "off")
        c.blit(t, (right - t.get_width(), cy - t.get_height() // 2))
        return
    t = set_words(ink_words(words), "ink")
    w = t.get_width() + 28
    c.blit(set_cap(i, "l"), (right - w, cy - 14))
    pygame.draw.rect(c, _ml().colour(i), (right - w + 14, cy - 14, w - 28, 28))
    c.blit(set_cap(i, "r"), (right - 14, cy - 14))
    c.blit(t, (right - w + 14, cy - t.get_height() // 2))


def set_page(c, view: dict) -> None:
    """The Settings tab: Change for, then this emulator's rows (emu_rows.model), scrolled; the chosen row's help under them."""
    from . import kit
    v = view.get("set") or {}
    rows, sel, top = v.get("rows", []), v.get("sel", 0), v.get("top", 0)
    for pos, i in enumerate(range(top, min(len(rows), top + geom.SET_ROWS))):
        r, y = rows[i], _row_y(pos)
        c.blit(set_row(r["label"], i, i == sel), (SET_ROW_X, y))
        if r.get("dot"):
            c.blit(set_dot(), (SET_ROW_X + 6, y + kit.ROW_PITCH // 2 - 6))
        _value(c, r["words"], i, i == sel, y)
    shown = min(len(rows) - top, geom.SET_ROWS)
    if v.get("help_words"):
        h = set_help(v["help_words"])
        c.blit(h, (44, kit.help_y(kit.ROW_TOP + shown * kit.ROW_PITCH - 4, max(1, (h.get_height() - 4) // 18))))


def sc_page(c, view: dict) -> None:
    """The Shortcuts tab: Change for, a row per shortcut (MENU + its button, orange ring = changed here), Reset to default."""
    from . import kit
    v = view.get("sc") or {}
    rows, sel, top = v.get("rows", []), v.get("sel", 0), v.get("top", 0)
    right = SET_ROW_X + SET_ROW_W
    for pos, i in enumerate(range(top, min(len(rows), top + geom.SET_ROWS))):
        r, y = rows[i], _row_y(pos)
        c.blit(set_row(r["label"], i, i == sel), (SET_ROW_X, y))
        cy = y + kit.ROW_PITCH // 2 - 2
        if "btns" in r:
            b = sc_chip(sc_button_words(r["btns"]), "w" if r.get("wait") else "r" if r.get("changed") else "n")
            plus, menu = sc_plus(), sc_chip("MENU")
            x = right - b.get_width()
            c.blit(b, (x, cy - b.get_height() // 2))
            x -= plus.get_width() + 6
            c.blit(plus, (x, cy - plus.get_height() // 2))
            x -= menu.get_width() + 6
            c.blit(menu, (x, cy - menu.get_height() // 2))
        else:
            _value(c, r["words"], i, i == sel, y)
    shown = min(len(rows) - top, geom.SET_ROWS)
    if v.get("help_words"):
        h = set_help(v["help_words"])
        c.blit(h, (44, kit.help_y(kit.ROW_TOP + shown * kit.ROW_PITCH - 4, max(1, (h.get_height() - 4) // 18))))
