"""The MENU (Function) button held, on the handheld (owner, 2026-11-24; UI's mock-ups menu-mocks/menu-held).

- Only the MENU button (not START). Nothing at first; held SYMBOL_AFTER s: a small "MENU" symbol top right.
- Held OVERLAY_AFTER s: the controls overlay: a translucent dark veil over the page, OUR OWN outline of the SP in the
  middle (drawn here in code; no picture, page or glyph of anyone else's) and what its buttons do on this page beside it,
  MENU's own combos along the bottom.
- Any combo hides both until MENU is pressed again: another button with it (MENU + Left / Right = night light), or a
  volume key (MENU + volume = brightness: Knulli's, seen as a new level card). Let go: gone with the next frame.
The button places on the outline are to be checked against the device by the owner (they are drawn, not measured)."""
from __future__ import annotations

import pygame

from .scale import px as P

SYMBOL_AFTER = 0.2           # s held before the symbol
OVERLAY_AFTER = 0.4          # s held before the overlay (owner 2026-11-28: "pop up sooner"; was 0.25 / 0.8)
TEXT = 17                    # the overlay's words and chips, the "With MENU held" heading (owner: "bigger font", then "larger"; was 11 / 12)
TITLE = 19                   # the page's name at the top (was 15)
CHIP_PAD = 12                # a chip is this much taller than its words (owner: "button icons a little bigger"; was 9)
SYMBOL_TEXT = 14             # the small MENU symbol (was 12)
VEIL = 0.64                  # the dark veil's strength (the mock-ups showed 47, 64 and 80 %: the middle one until the owner picks)
VEIL_BUSY = 0.80             # over the START menu and the Cart Editor, whose tiles read through 64 % (manager, 2026-11-25)
BUSY_PAGES = ("menu", "studio")
PLATE = (12, 13, 18, 235)    # behind each button's chip and words: they stay readable over a cart or a tile
INK = (232, 230, 222)
DIM = (150, 152, 160)
LINE = (96, 100, 116)
BODY = (34, 37, 52)
EDGE = (150, 156, 178)
GLASS = (14, 15, 20)
ACCENT = (92, 132, 232)
CHIP = (238, 236, 228)
CHIP_INK = (24, 24, 30)

# the outline's own units: 160 wide, 230 high (lid 0-108, hinge, base 116-230); every place is drawn from these
W, H = 160, 230
PLACES = {
    "L1": (10, 112), "L2": (24, 108), "R1": (150, 112), "R2": (136, 108),
    "UPDOWN": (38, 146), "LEFTRIGHT": (24, 159), "DPAD": (38, 159),
    "X": (121, 145), "Y": (106, 159), "A": (136, 159), "B": (121, 173),
    "MENU": (80, 131), "SELECT": (72, 214), "START": (88, 214),
    "VOL": (162, 132), "POWER": (162, 168),       # side keys on the base's right edge: places NOT checked on the device
}
# The base as the RG SP has it (owner 2026-12-17: "it looks like it has control sticks, but we do not"; checked against the product
# photo on anbernic.com, drawn in our own simple shapes): MENU small and round at the top middle, the D-pad and the four face buttons
# each in a round dip, the speaker's dots in the middle below, SELECT and START two small round buttons side by side at the bottom.

# per page: (left column, right column); a row = (key on the chip, words, place on the outline)
PAGES = {
    "shelf": ("On a shelf", (
        ("L1", "Search", "L1"), ("L2", "Letter before", "L2"), ("^ v", "Other systems", "UPDOWN"),
        ("< >", "Games", "LEFTRIGHT"), ("SELECT", "Favorite, held: Random", "SELECT")), (
        ("R1", "Sort, held: Show", "R1"), ("R2", "Next letter", "R2"), ("X", "Size", "X"), ("A", "Play", "A"),
        ("Y", "Cart Editor", "Y"), ("B", "Systems page", "B"), ("START", "Menu, held: recent", "START"))),
    "home": ("Systems page", (
        ("L1", "Search", "L1"), ("< >", "Systems", "LEFTRIGHT"), ("SELECT", "held: Random", "SELECT")), (
        ("R1", "Sort", "R1"), ("X", "Size", "X"), ("A", "Open", "A"), ("Y", "Console colours", "Y"),
        ("START", "Menu, held: recent", "START"))),
    "menu": ("In the menu", (
        ("L1", "Page up", "L1"), ("^ v", "Rows", "UPDOWN"), ("< >", "Change", "LEFTRIGHT")), (
        ("R1", "Page down", "R1"), ("A", "Open, change", "A"), ("B", "Back", "B"), ("START", "Close", "START"))),
    "studio": ("Cart Editor", (
        ("^ v", "Choose", "UPDOWN"), ("< >", "Choose", "LEFTRIGHT")), (
        ("A", "Open, use", "A"), ("B", "Back", "B"), ("START", "Close", "START"))),
}
# "With MENU held": only combos that really work on the SP, each with where it is handled. BTN_TL2 = MENU / Function.
COMBOS = (
    (("MENU", "Vol +"), "Brightness up"),     # multimedia_keys.conf KEY_VOLUMEUP+BTN_TL2 -> volume-key.sh briup
    (("MENU", "Vol -"), "Brightness down"),   # multimedia_keys.conf KEY_VOLUMEDOWN+BTN_TL2 -> volume-key.sh bridown
    (("MENU", "< >"), "Night light"),         # app.py on_action: MENU + Left / Right -> adjust_warmth
    (("MENU", "Power"), "Power light"),       # multimedia_keys.conf KEY_POWER+BTN_TL2 -> knulli-power-led cycle
)
# (the volume keys alone, "Volume, without MENU", were a last row until the owner, 2026-11-28: "can the combos card not have the volume hint
# anymore. This way the controller can be more vertically centered")
# Left out on purpose: Knulli's MENU + L1 (dpad-toggle) also opens CartShelf's Search, and Knulli's knulli-softreset is a MENU +
# START DOUBLE press ("BTN_TR+BTN_TL2+" in its file: on this pad START is BTN_TR, SP operator 2026-11-30; not MENU + R1), which ends a
# running game (CartShelf then comes back as after a normal quit: game-exit-key.sh). Games' own hotkeys are RetroArch's, not here.


def offered(app) -> bool:
    """The handheld only: its MENU button is Knulli's modifier (a PC's Shift and a phone have none of this)."""
    return getattr(app, "build", "lite") == "lite"


def _capturing(app) -> bool:
    """A Shortcuts row waits for MENU + its new button (game_pages.py): MENU held is that, not the overlay."""
    from . import game_pages
    return not game_pages.night_light_free(app)


class Held:
    """When MENU went down, and whether a combo has been used since."""

    def __init__(self):
        self.since = None
        self.spoiled = False
        self._level_at = None

    def update(self, app, now: float) -> None:
        down = app.input.is_down("menu") and offered(app)
        if not down:
            self.since, self.spoiled = None, False
            return
        level = _level_time(app)
        if self.since is None:
            self.since, self.spoiled, self._level_at = now, False, level
        elif level != self._level_at:            # a volume key with it: brightness (Knulli's combo)
            self.spoiled = True
        if _capturing(app):                      # a Shortcuts row waits for MENU + its new button: no symbol / overlay
            self.spoiled = True

    def combo(self) -> None:
        """Another button pressed while MENU is down."""
        if self.since is not None:
            self.spoiled = True

    def stage(self, now: float) -> str:
        """"", "symbol" or "overlay"."""
        if self.since is None or self.spoiled:
            return ""
        held = now - self.since
        return "overlay" if held >= OVERLAY_AFTER else "symbol" if held >= SYMBOL_AFTER else ""

    def busy(self, now: float) -> bool:
        """Frames are needed: the symbol or the overlay is about to come."""
        return self.since is not None and not self.spoiled and now - self.since < OVERLAY_AFTER + 0.1


def _level_time(app):
    latest = getattr(getattr(app, "levels", None), "latest", None)
    return latest[2] if latest else None


def page_of(app) -> str:
    """Which page's controls the overlay shows; "" = the symbol only (typing, the Desk Editor, a question ...)."""
    if getattr(app, "entry", None) or getattr(app, "search", None) or getattr(app, "desk_editor", None) \
            or getattr(app, "wizard", None) or getattr(app, "loading", None):
        return ""
    if getattr(app, "studio", None) is not None:
        return "studio"
    if getattr(app, "menu", None) is not None:
        return "menu"
    return {"shelf": "shelf", "home": "home"}.get(getattr(app, "mode", ""), "")


def draw(c: pygame.Surface, app, now: float) -> None:
    held = getattr(app, "menu_held", None)
    stage = held.stage(now) if held is not None else ""
    if stage == "overlay" and page_of(app):
        c.blit(overlay(page_of(app), c.get_size()), (0, 0))
    elif stage:
        s = symbol()
        c.blit(s, (c.get_width() - s.get_width() - P(14), P(14)))


_kept: dict = {}


def symbol() -> pygame.Surface:
    """A small dark pill, an accent dot and MENU (as the mock-up's)."""
    key = ("symbol", P(100))
    if key not in _kept:
        from .art import text
        words = text(P(SYMBOL_TEXT), "MENU", INK)
        s = pygame.Surface((words.get_width() + P(34), P(26)), pygame.SRCALPHA)
        pygame.draw.rect(s, (18, 19, 26, 225), s.get_rect(), border_radius=P(13))
        pygame.draw.rect(s, (*LINE, 255), s.get_rect(), 1, border_radius=P(13))
        pygame.draw.circle(s, ACCENT, (P(14), s.get_height() // 2), P(5))
        s.blit(words, (P(24), (s.get_height() - words.get_height()) // 2))
        _kept[key] = s
    return _kept[key]


def _chip(label: str, size: int) -> pygame.Surface:
    from .art import text
    words = text(size, label, CHIP_INK)
    h = size + P(CHIP_PAD)
    s = pygame.Surface((max(h, words.get_width() + P(CHIP_PAD) + P(4)), h), pygame.SRCALPHA)
    pygame.draw.rect(s, CHIP, s.get_rect(), border_radius=h // 2)
    s.blit(words, ((s.get_width() - words.get_width()) // 2, (h - words.get_height()) // 2))
    return s


def outline(k: float) -> pygame.Surface:
    """Our own drawing of the RG SP, open: a lid with its screen, the hinge with the shoulder buttons, the base with the
    D-pad, four face buttons, MENU, SELECT and START. `k` = pixels per outline unit."""
    def r(x, y, w, h):
        return pygame.Rect(round(x * k), round(y * k), max(1, round(w * k)), max(1, round(h * k)))

    def pt(x, y):
        return round(x * k), round(y * k)
    s = pygame.Surface((round((W + 4) * k) + 1, round(H * k) + 1), pygame.SRCALPHA)
    thin = max(1, round(k))
    for box in (r(0, 0, W, 106), r(0, 118, W, 112)):                   # lid, base
        pygame.draw.rect(s, BODY, box, border_radius=round(10 * k))
        pygame.draw.rect(s, EDGE, box, thin, border_radius=round(10 * k))
    pygame.draw.rect(s, GLASS, r(12, 10, 136, 86), border_radius=round(4 * k))      # the screen
    pygame.draw.rect(s, LINE, r(12, 10, 136, 86), thin, border_radius=round(4 * k))
    pygame.draw.rect(s, BODY, r(4, 104, 152, 16), border_radius=round(5 * k))      # the hinge
    pygame.draw.rect(s, EDGE, r(4, 104, 152, 16), thin, border_radius=round(5 * k))
    for x in (6, 128):                                                   # L / R shoulders on the hinge's ends
        pygame.draw.rect(s, LINE, r(x, 108, 26, 8), border_radius=round(3 * k))
    for dip in ("DPAD", "FACE"):                                        # the round dips the D-pad and the face buttons sit in
        x, y = PLACES["DPAD"] if dip == "DPAD" else (PLACES["X"][0], PLACES["Y"][1])
        pygame.draw.circle(s, GLASS, pt(x, y), round(23 * k))
        pygame.draw.circle(s, LINE, pt(x, y), round(23 * k), thin)
    cx, cy = PLACES["DPAD"]
    pygame.draw.rect(s, LINE, r(cx - 14, cy - 5, 28, 10), border_radius=round(2 * k))
    pygame.draw.rect(s, LINE, r(cx - 5, cy - 14, 10, 28), border_radius=round(2 * k))
    for name in ("X", "Y", "A", "B"):
        pygame.draw.circle(s, LINE, pt(*PLACES[name]), round(6 * k))
        pygame.draw.circle(s, EDGE, pt(*PLACES[name]), round(6 * k), thin)
    pygame.draw.circle(s, ACCENT, pt(*PLACES["MENU"]), round(4.5 * k))
    for name in ("SELECT", "START"):                                    # two small round buttons, side by side
        pygame.draw.circle(s, LINE, pt(*PLACES[name]), round(5 * k))
        pygame.draw.circle(s, EDGE, pt(*PLACES[name]), round(5 * k), thin)
    for row in range(4):                                                # the speaker's dots
        for col in range(4):
            pygame.draw.circle(s, EDGE, pt(74 + col * 4, 182 + row * 4), max(1, round(0.8 * k)))
    for top, tall in ((124, 7), (134, 7), (163, 11)):                   # volume up / down and power, on the right edge
        pygame.draw.rect(s, EDGE, r(159, top, 4, tall), border_radius=round(1.5 * k))
    return s


def _combo_row(keys, words: str, size: int) -> list:
    from .art import text
    parts = []
    for i, k in enumerate(keys):
        if i:
            parts.append(text(size, "+", DIM))
        parts.append(_chip(k, size))
    return parts + [None, text(size, words, INK)]


def combos(s, w: int, h: int, size: int) -> pygame.Rect:
    """The "With MENU held" card along the bottom: two columns of button + button rows. Returns the card's place."""
    from .art import text
    rows = [_combo_row(keys, words, size) for keys, words in COMBOS]

    def width(parts):
        return sum(P(6) if p is None else p.get_width() for p in parts) + P(6) * (len(parts) - 1)
    half = (len(rows) + 1) // 2
    cols = [rows[:half], rows[half:]]
    col_w = [max(width(r) for r in col) for col in cols]
    head = text(P(TEXT), "With MENU held", ACCENT)
    row_h, gap = size + P(CHIP_PAD) + P(4), P(30)
    card = pygame.Rect(0, 0, sum(col_w) + gap + P(32), head.get_height() + P(12) + row_h * half + P(4))
    card.midbottom = (w // 2, h - P(8))
    pygame.draw.rect(s, (18, 19, 26, 255), card, border_radius=P(8))
    pygame.draw.rect(s, (*ACCENT, 255), card, 1, border_radius=P(8))
    s.blit(head, (card.x + P(16), card.y + P(7)))

    def put(parts, x, cy):
        for p in parts:
            if p is None:
                x += P(6)
            else:
                s.blit(p, (x, cy - p.get_height() // 2))
                x += p.get_width()
            x += P(6)
    top = card.y + P(9) + head.get_height() + row_h // 2
    x = card.x + P(16)
    for col, cw in zip(cols, col_w):
        for i, parts in enumerate(col):
            put(parts, x, top + i * row_h)
        x += cw + gap
    return card


LAYOUT: dict = {}        # (page, size, P(100)) -> where overlay() put its parts: "title", "outline", "plates", "card" (tests)


def overlay(page: str, size) -> pygame.Surface:
    """The whole overlay for this page at this canvas size, made once (it is drawn every frame while MENU is held).
    720x480 (owner 2026-11-28, bigger words): the page's name at the top, the combos card along the bottom, the outline
    as big as fits between them (at most 1 px per unit) and centred in that space, its buttons' rows beside it."""
    key = (page, tuple(size), P(100))
    got = _kept.get(key)
    if got is not None:
        return got
    from .art import text
    w, h = size
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((8, 9, 12, round(255 * (VEIL_BUSY if page in BUSY_PAGES else VEIL))))
    title, left, right = PAGES[page]
    t = text(P(TITLE), title, INK)
    ty0 = P(12)
    s.blit(t, ((w - t.get_width()) // 2, ty0))
    bar_y = ty0 + t.get_height() + P(3)
    pygame.draw.rect(s, ACCENT, ((w - P(44)) // 2, bar_y, P(44), P(3)))
    card = combos(s, w, h, P(TEXT))
    free_top = bar_y + P(3) + P(12)
    k = min(P(100) / 100, (card.top - P(10) - free_top) / H)
    dev = outline(k)
    ox = (w - dev.get_width()) // 2
    oy = free_top + max(0, (card.top - P(10) - free_top - dev.get_height()) // 2)     # centred in the space between (owner, 2026-11-28)
    s.blit(dev, (ox, oy))
    size_ = P(TEXT)
    plates = []

    def column(rows, right_side: bool):
        if not rows:
            return
        gap = size_ + P(CHIP_PAD) + P(8)              # a chip and its plate, with a little air
        top = oy + (dev.get_height() - gap * (len(rows) - 1)) // 2
        for i, (keyname, words, place) in enumerate(rows):
            chip = _chip(keyname, size_)
            y = top + i * gap
            tx, ty = PLACES[place]
            target = (ox + round(tx * k), oy + round(ty * k))
            label = text(size_, words, INK)
            if right_side:
                cx = ox + dev.get_width() + P(16)
                lx = cx + chip.get_width() + P(8)
                plate = pygame.Rect(cx - P(4), 0, lx + label.get_width() + P(8) - (cx - P(4)), chip.get_height() + P(6))
                start = (cx, y)
            else:
                cx = ox - P(16) - chip.get_width()
                lx = cx - P(8) - label.get_width()
                plate = pygame.Rect(lx - P(8), 0, cx + chip.get_width() + P(4) - (lx - P(8)), chip.get_height() + P(6))
                start = (cx + chip.get_width(), y)
            pygame.draw.line(s, (*LINE, 255), start, target, 1)
            pygame.draw.circle(s, (*EDGE, 255), target, P(2))
            plate.centery = y
            pygame.draw.rect(s, PLATE, plate, border_radius=plate.height // 2)
            s.blit(chip, (cx, y - chip.get_height() // 2))
            s.blit(label, (lx, y - label.get_height() // 2))
            plates.append(plate)
    column(left, False)
    column(right, True)
    if len(_kept) > 12:
        _kept.clear()
        LAYOUT.clear()
    _kept[key] = s
    LAYOUT[key] = {"title": t.get_rect(midtop=(w // 2, ty0)), "outline": pygame.Rect(ox, oy, *dev.get_size()),
                   "plates": plates, "card": card}
    return s
