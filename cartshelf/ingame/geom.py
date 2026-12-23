"""Where things sit on the in-game menu's panel (stage 3, owner's pick C: tabs). Plain numbers, no pygame: the watcher paints from
them, look.py draws with them. 720x480 (the SP), the panel 430 px wide on the left (screen.PANEL_W).
"""
from __future__ import annotations

TABS = ("Menu", "Achievements", "Controls")   # (owner 2026-12-01: "I just want the first 2 tabs"; 2026-12-17: Controls, the
TAB_MENU, TAB_ACH, TAB_CTL = 0, 1, 2           # button mapper, mock-up A5)
# 2026-12-18 (owner: the panel's tabs in the game too): Settings for every game but ports, Shortcuts for RetroArch games. Their
# pieces (and the 4- / 5-tab bars) are in the game's own set kit (kit.SET_KIT), not in base.kit.
MORE_TABS = ("Settings", "Shortcuts")
TAB_SET, TAB_SC = 3, 4
ALL_TABS = TABS + MORE_TABS
SET_ROW_X, SET_ROW_W = 24, 382     # their rows (as the Menu tab's)
SET_ROWS = 9                       # Settings / Shortcuts rows on the page at once (31 px apart, as the Menu tab); more scroll
# The header (owner 2026-12-02, pick A: "i dont like how big the cartshelf logo is ... it is like falling on top of the menu
# options"): a smaller logo with clear space under it (its foot at y ~45, the tabs at 70), the game's name beside it.
LOGO_SCALE, LOGO_XY = 0.20, (24, 12)
TITLE_X, TITLE_W, TITLE_SIZE, TITLE_CY = 102, 304, 24, 31
HINT_WORDS = 17                    # the hints' words (owner: "a tiny bit bigger ... not the buttons"; was 15); the keys stay 13
TABBAR = (40, 70)                  # the tab bar's top left (where stage 1 / 2 had the info line)
TABBAR_SIZE = (370, 26)

# Achievements
PARA_XY = (40, 106)                # a paragraph instead of the grid (none yet / loading / why not)
ROW_W = 382
SUMMARY_Y = 118                    # the bar, "9 / 16", where from / how fresh
BAR = (40, 115, 120, 6)            # x, y, w, h
COLS, CELL, GRID_X, GRID_Y, VISIBLE_ROWS = 6, 62, 30, 136, 3
BADGE = 44                         # the picture; with its plate and glow the piece is BADGE + 14
CARD = (24, 330, 382, 86)          # the chosen badge's card
NOTE_RIGHT = 406                   # where the summary's note ends

HINT_Y = 452

# The clock and battery top right (owner's pick A, 2026-12-03): the shelves' bottom-line style (the clock 22 px, the battery icon
# and its % 18 px), with a 1 px dark outline so they read over a bright game; "Game paused" moves just below them.
STATUS_MID, STATUS_RIGHT = 32, 24          # their middle line; how far the % ends from the screen's right edge
CLOCK_SIZE, PCT_SIZE = 22, 18
CLOCK_GAP, ICON_GAP = 16, 8                # clock .. icon, icon .. %
STATUS_PAD, ICON_PAD = 3, 2                # the outline's room round each piece
TAG_TOP = 56
CLOCK_TOKENS = tuple("0123456789:") + (" AM", " PM")
PCT_TOKENS = tuple("0123456789%")

# The themed look (R1, owner's pick 2026-12-01): its sweep. The rest of the themed panel's numbers: themed.py (CartShelf, pygame).
# Owner 2026-12-02: "a tiny tiny bit slower? may slow at start and then speed up?": 0.20 s (was 0.15), eased in (kit.sweep).
REVEAL_S = 0.20
CLOSE_S = 0.15                     # the close (owner 2026-12-18: "make sure it is quick"): the open run backwards, a bit faster
SWEEP_LEAD = 0.2                   # the ease-in's straight part: the first frame already shows a sliver (never a blank first frame)

# Controls (the button mapper, owner's pick A5 2026-12-17): the RG SP's base drawn (menu_held.outline), each button's chip beside it
CTL_SCOPE_Y = 100                  # the "Applies to" row's top
CTL_K = 1.2                        # the drawing's px per outline unit
CTL_DEV = (112, 140)                # its top left (the base only: from the hinge down)
CTL_LEFT = ("L1", "L2", "D-pad")   # chips left of it, top down, CTL_LEFT_PITCH apart
CTL_RIGHT = ("R1", "R2", "X", "Y", "A", "B")
CTL_FOOT = ("SELECT", "START")     # under it, beside their buttons
CTL_LEFT_PITCH, CTL_PITCH = 50, 34 # a chip with its ring is 30 px high: 4 px clear between two rings (owner)
CTL_HELP_Y = 352
CTL_RESET_Y = 386                  # (its line stays inside the panel, which ends at 421)
CTL_MORE_AT = (406, 343)           # "More" with an arrow down when there are rows under the drawing: its right end, its middle
CTL_EXTRA_HEAD_Y = 104             # the page under the drawing (G3 / G4): "Hold buttons", then its rows
CTL_EXTRA_TOP, CTL_EXTRA_PITCH = 128, 42
CTL_HOLD_CHIP_X = 236              # a hold row's chip: its left, in the row (the words "hold" before it, "aim with ..." after)
CTL_HOLD_AT = {"port": (186, 68)}  # (chip x, words start this far after it); a port's own rows' chips go up to SELECT (62 px)
CTL_HOLD_WORDS_GAP = 46            # the words' start after the chip (R1/R2/L1/L2 chips are 36 px)


def ctl_hold_at(game) -> tuple[int, int]:
    """(chip x, words x) of a hold row, in the row, at Medium (the table). Pygame-free: the watcher runs without pygame, so the
    Text size's place (look.hold_layout) reaches it in ctl.kit's meta ("hold_x"), never by importing look here."""
    x, gap = CTL_HOLD_AT.get(game, (CTL_HOLD_CHIP_X, CTL_HOLD_WORDS_GAP))
    return x, x + gap
CTL_RING = (255, 166, 38)          # a changed button's ring (owner: orange, "just a ring around the button")
