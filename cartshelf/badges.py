"""CartShelf's pixel-art icons, system colours and pixel letters (badges.py, 2026-11-20).

They were made for the Systems-page badges: one AI-made (Adobe Firefly) blank badge tinted per
system with one of these icons on top. 2026-11-21, owner: all AI art removed; the Systems page
shows the code-drawn console icons (assets/consoles_drawn) and the badges, their editor and
Interface > System icons are gone. What stays here is our own pixel art, still used by the desk
stickers (desk_look: ICONS, FIXED), the rescan screen (scan_look: COLOURS) and Shell Studio's
pixel font (PIXEL_FONT).
"""
from __future__ import annotations

import pygame


# system: (badge colour, icon colour)
COLOURS = {
    "nes":          ((192, 192, 194), (196, 44, 44)),
    "snes":         ((204, 204, 210), (132, 116, 196)),
    "megadrive":    ((40, 40, 42), (204, 48, 48)),
    "mastersystem": ((40, 40, 42), (204, 48, 48)),
    "gb":           ((198, 194, 184), (112, 124, 60)),
    "gbc":          ((120, 80, 160), None),               # None: the icon's own colours
    "gba":          ((48, 52, 108), (236, 226, 200)),
    "nds":          ((204, 208, 214), (84, 90, 104)),
    "n64":          ((66, 66, 70), (236, 226, 200)),
    "psx":          ((200, 200, 204), (84, 84, 92)),
    "pico8":        ((36, 42, 90), (255, 119, 168)),
    "ports":        ((74, 76, 80), (236, 226, 200)),
    "pcengine":     ((40, 40, 44), (236, 230, 214)),      # 2026-11-22 owner chose "C, black TurboGrafx": cream HuCard icon
    "pcenginecd":   ((40, 40, 44), (236, 230, 214)),      # 2026-11-22 owner chose "A, black + disc": cream disc icon
    "dreamcast":    ((236, 236, 232), (232, 120, 40)),    # 2026-11-22 owner chose "B, orange disc"
    "psp":          ((38, 38, 44), (236, 230, 214)),      # 2026-11-22 owner chose "A, black + UMD icon"
    "c64":          ((184, 166, 134), (92, 74, 54)),      # 2026-11-22 owner chose "A, beige + floppy"
    "gamegear":     ((44, 84, 170), (236, 230, 214)),     # 2026-11-22 owner chose "B": blue case on the rescan screen
    "segacd":       ((96, 100, 112), (236, 230, 214)),    # 2026-11-22 owner chose "B": grey case on the rescan screen
    "fbneo":        ((28, 96, 58), (236, 230, 214)),      # STAND-IN (2026-11-30): the arcade board's green, until the owner picks
    "mame":         ((38, 34, 60), (236, 230, 214)),      # STAND-IN (2026-11-30): the arcade cabinet's violet, until the owner picks
    "neogeo":       ((30, 30, 34), (214, 176, 70)),       # STAND-IN (2026-11-30): black and gold, until the owner picks
    "atari2600":    ((110, 72, 40), (236, 230, 214)),     # STAND-IN (2026-11-30): woodgrain brown, until the owner picks
    "atari7800":    ((36, 36, 40), (214, 60, 52)),        # STAND-IN (2026-11-30): black and red, until the owner picks
    "saturn":       ((52, 52, 58), (236, 230, 214)),      # STAND-IN (2026-11-30): dark grey, until the owner picks
    "sega32x":      ((40, 40, 44), (214, 176, 70)),       # STAND-IN (2026-11-30): black and yellow, until the owner picks
    "ngpc":         ((40, 40, 46), (236, 230, 214)),      # STAND-IN (2026-11-30): charcoal, until the owner picks
    "scummvm":      ((60, 120, 60), (236, 230, 214)),     # STAND-IN (2026-11-30): green, until the owner picks
    "dos":          ((70, 70, 80), (236, 230, 214)),      # STAND-IN (2026-11-30): slate, until the owner picks
    "lynx":         ((60, 60, 66), (230, 160, 50)),       # STAND-IN (2026-11-30): grey and orange, until the owner picks
    "wswanc":       ((70, 70, 120), (236, 230, 214)),     # STAND-IN (2026-11-30): blue-grey, until the owner picks
    "virtualboy":   ((150, 30, 36), (20, 20, 20)),        # STAND-IN (2026-11-30): red and black, until the owner picks
    "favorites":    ((206, 168, 70), (255, 246, 214)),
    "recents":      ((120, 128, 140), (240, 240, 244)),
    "all":          ((56, 56, 64), (240, 236, 226)),
    "new":          ((236, 190, 70), (52, 38, 14)),       # New Games (2026-11-22): a dark sparkle on gold      # All Games (2026-11-22): cream stack of carts
}
DEFAULT_ICONS = {
    "nes": "house", "snes": "castle", "megadrive": "bolt", "mastersystem": "star",
    "gb": "heart", "gbc": "rainbow", "gba": "plane", "nds": "book", "n64": "cube",
    "psx": "disc", "pico8": "cat", "ports": "anchor", "favorites": "crown", "recents": "clock", "all": "carts", "new": "sparkle",
    # the 2026-11-22 systems, each picked by the owner one at a time
    "pcengine": "hucard", "pcenginecd": "disc", "dreamcast": "disc", "psp": "umd", "c64": "floppy",
}

# 11 x 11 pixel art. '#' = the icon colour; letters = fixed colours (rainbow)
ICONS = {
    "house": [
        "        ## ",
        "    #   ## ",
        "   ###  ## ",
        "  ######## ",
        " ##########",
        "###########",
        " ######### ",
        " ###   ### ",
        " ###   ### ",
        " ###   ### ",
        " ###   ### ",
    ],
    "castle": [
        "# # # # # #",
        "###########",
        " ######### ",
        " ######### ",
        " ###   ### ",
        " ### # ### ",
        " ######### ",
        " ######### ",
        " ###   ### ",
        " ###   ### ",
        "###########",
    ],
    "bolt": [
        "      ###  ",
        "     ###   ",
        "    ###    ",
        "   ###     ",
        "  #######  ",
        "  ######   ",
        "    ###    ",
        "   ###     ",
        "  ###      ",
        "  ##       ",
        "  #        ",
    ],
    "star": [
        "     #     ",
        "     #     ",
        "    ###    ",
        "###########",
        " ######### ",
        "  #######  ",
        "  #######  ",
        " ####.#### ",
        " ###   ### ",
        " ##     ## ",
        " #       # ",
    ],
    "heart": [
        "           ",
        " ###   ### ",
        "##### #####",
        "###########",
        "###########",
        " ######### ",
        "  #######  ",
        "   #####   ",
        "    ###    ",
        "     #     ",
        "           ",
    ],
    "rainbow": [
        "           ",
        "   rrrrr   ",
        "  rooooor  ",
        " roooooooR ",
        " roYYYYYor ",
        "roY     Yor",
        "roY GGG Yor",
        "roYG   GYor",
        "roYG   GYor",
        "roYG   GYor",
        "           ",
    ],
    "plane": [
        "          #",
        "        ###",
        "      #### ",
        "    ###### ",
        "  ######## ",
        "######.### ",
        "  ####.##  ",
        "     #.##  ",
        "     ####  ",
        "      ##   ",
        "      #    ",
    ],
    "umd": [            # our own: a UMD (square top, round bottom, round window + hub; PSP, 2026-11-22)
        "###########",
        "#.........#",
        "#...###...#",
        "#..#...#..#",
        "#.#.....#.#",
        "#.#..#..#.#",
        "#.#.....#.#",
        "#..#...#..#",
        " #..###..# ",
        "  #.....#  ",
        "   #####   ",
    ],
    "floppy": [         # our own: a 5.25in floppy (label, hub, read slot; C64, 2026-11-22)
        "###########",
        "#.........#",
        "#.........#",
        "###########",
        "####...####",
        "###.....###",
        "####...####",
        "###########",
        "#####.#####",
        "#####.#####",
        "###########",
    ],
    "hucard": [         # our own: a HuCard, label window, pins at the bottom (PC Engine, 2026-11-22)
        "           ",
        " ######### ",
        " #.......# ",
        " #.......# ",
        " #.......# ",
        " #.......# ",
        " ######### ",
        " ######### ",
        " #.#.#.#.# ",
        " ######### ",
        "           ",
    ],
    "book": [
        "           ",
        " ###   ### ",
        "#####.#####",
        "#####.#####",
        "#####.#####",
        "#####.#####",
        "#####.#####",
        "#####.#####",
        "###########",
        " ##### ### ",
        "           ",
    ],
    "cube": [
        "     #     ",
        "   #####   ",
        " ######### ",
        "###########",
        "#.#######.#",
        "##..###..##",
        "####.#.####",
        "#####.#####",
        " ####.#### ",
        "   ##.##   ",
        "     #     ",
    ],
    "disc": [
        "   #####   ",
        "  #######  ",
        " ######### ",
        "####...####",
        "###.....###",
        "###.. ..###",
        "###.....###",
        "####...####",
        " ######### ",
        "  #######  ",
        "   #####   ",
    ],
    "cat": [
        "##       ##",
        "###     ###",
        "###########",
        "###########",
        "## ##### ##",
        "## ##### ##",
        "###########",
        "#### # ####",
        "###########",
        " ######### ",
        "  #######  ",
    ],
    "anchor": [
        "    ###    ",
        "    # #    ",
        "    ###    ",
        "  #######  ",
        "     #     ",
        "     #     ",
        "#    #    #",
        "##   #   ##",
        " ##  #  ## ",
        "  #######  ",
        "    ###    ",
    ],
    "sparkle": [
        "     #     ",
        "     #     ",
        "    ###    ",
        "  #######  ",
        "###########",
        "  #######  ",
        "    ###    ",
        "     #   # ",
        "     #  ###",
        "         # ",
        "           ",
    ],
    "carts": [
        "  ######   ",
        "  #    #   ",
        "######  #  ",
        "#    #  #  ",
        "# ## #  #  ",
        "# ## #  #  ",
        "# ## ####  ",
        "#    #     ",
        "#    #     ",
        "######     ",
        "           ",
    ],
    "crown": [
        "           ",
        "#    #    #",
        "##  ###  ##",
        "### ### ###",
        "###########",
        "###########",
        "###########",
        "###########",
        "           ",
        "###########",
        "           ",
    ],
    "clock": [
        "   #####   ",
        "  ##   ##  ",
        " #   #   # ",
        "#    #    #",
        "#    #    #",
        "#    ###  #",
        "#         #",
        "#         #",
        " #       # ",
        "  ##   ##  ",
        "   #####   ",
    ],
    "gamepad": [
        "           ",
        "           ",
        " ######### ",
        "###########",
        "## ###### #",
        "#   #### # ",
        "## ###### #",
        "###########",
        "####   ####",
        " ##     ## ",
        "           ",
    ],
    "rocket": [
        "     #     ",
        "    ###    ",
        "    ###    ",
        "   #####   ",
        "   ## ##   ",
        "   #####   ",
        "   #####   ",
        "  #######  ",
        " ## ### ## ",
        " #  # #  # ",
        "    # #    ",
    ],
    "note": [
        "     ######",
        "     ######",
        "     #    #",
        "     #    #",
        "     #    #",
        "     #    #",
        "  ####  ###",
        " ##### ####",
        " ##### ####",
        "  ###   ## ",
        "           ",
    ],
    "gem": [
        "           ",
        "  #######  ",
        " ##.###.## ",
        "###########",
        " ######### ",
        "  #######  ",
        "   #####   ",
        "    ###    ",
        "     #     ",
        "           ",
        "           ",
    ],
    "moon": [
        "    ####   ",
        "  ####     ",
        " ####      ",
        " ###       ",
        "####       ",
        "####       ",
        "####       ",
        " ###       ",
        " ####     #",
        "  ######## ",
        "    ####   ",
    ],
    "ghost": [
        "   #####   ",
        "  #######  ",
        " ######### ",
        " ## ### ## ",
        " ## ### ## ",
        " ######### ",
        " ######### ",
        " ######### ",
        " ######### ",
        " ## ### ## ",
        " #   #   # ",
    ],
    "sword": [
        "         ##",
        "        ###",
        "       ### ",
        "      ###  ",
        "     ###   ",
        " #  ###    ",
        " ## ##     ",
        "  ###      ",
        "  ###      ",
        " ## ##     ",
        "##         ",
    ],
    "leaf": [
        "        ###",
        "      #####",
        "    #######",
        "   ########",
        "  ###.#####",
        "  ##.######",
        " ##.###### ",
        " #.######  ",
        " .#####    ",
        ".          ",
        "           ",
    ],
}
ICON_NAMES = sorted(ICONS)
# 2026-11-20, owner: "a second option, like the N64 badge to say N64 or Genesis to say Genesis
# in the center". 2026-11-21, owner: no coloured sticker behind it any more ("I just want the
# name to float on top of the system badge like the icons"), and all three lettering styles
# offered: "name" = plain letters with the icons' soft shadow, "name moulded" = pressed into
# the plastic, "name pixels" = blocky 5x7 pixel letters like the icons. Offered first in the
# badge studio and the System icons menu (which shows them as "Name", "Name moulded", ...).
NAME_STYLES = ["name", "name moulded", "name pixels"]
CHOICES = NAME_STYLES + ICON_NAMES
LABELS = {"name": "Name", "name moulded": "Name, moulded", "name pixels": "Name, pixel letters"}
NAMES = {
    "nes": "NES", "snes": "SNES", "megadrive": "Genesis", "mastersystem": "Master System",
    "gb": "Game Boy", "gbc": "GBC", "gba": "GBA", "nds": "DS", "n64": "N64", "psx": "PS1",
    "pico8": "PICO-8", "ports": "Ports", "favorites": "Favorites", "recents": "Recent",
    # the 2026-11-22 systems
    "pcengine": "PCE", "pcenginecd": "PCE CD", "dreamcast": "Dreamcast", "psp": "PSP", "c64": "C64",
}
FIXED = {"r": (220, 70, 70), "o": (236, 150, 60), "Y": (236, 210, 80), "G": (110, 180, 100),
         "R": (220, 70, 70)}

def draw_icon(surf: pygame.Surface, name: str, colour, centre, size: int) -> None:
    """Pixel-art icon `name`, `size` pixels across, centred, with a soft printed relief."""
    rows = ICONS.get(name) or ICONS["star"]
    n = len(rows)
    px = max(1, size // n)
    x0 = centre[0] - px * n // 2
    y0 = centre[1] - px * n // 2
    cells = []
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch in " .":
                continue
            col = FIXED.get(ch) or colour or (236, 226, 200)
            cells.append((pygame.Rect(x0 + i * px, y0 + j * px, px, px), col))
    shadow = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    off = max(1, px // 5)
    for rect, _ in cells:
        pygame.draw.rect(shadow, (0, 0, 0, 70), rect.move(off, off))
    surf.blit(shadow, (0, 0))
    for rect, col in cells:
        pygame.draw.rect(surf, col, rect)


def label(choice: str) -> str:
    """How a choice is called on screen ("Plane", "Name, moulded")."""
    return LABELS.get(choice, choice.capitalize())


def _name_lines(text: str, size: int):
    from .art import fit_text   # (art loads the font)
    return fit_text(text, size * 0.92, size * 0.62, max_lines=2)


def draw_name(surf: pygame.Surface, text: str, colour, centre, size: int, style: str = "name") -> None:
    """The system's name straight on the badge (no sticker), in `colour`, within `size` px.
    style "name": plain + the icons' soft drop shadow; "name moulded": pressed into the
    plastic (dark edge above, light edge below); "name pixels": 5x7 pixel letters."""
    colour = colour or (236, 226, 200)
    if style == "name pixels":
        _draw_pixel_name(surf, text, colour, centre, size)
        return
    lines, f = _name_lines(text, size)
    lh = f.get_linesize()
    y = centre[1] - len(lines) * lh / 2
    for line in lines:
        img = f.render(line, True, colour)
        x = centre[0] - img.get_width() / 2
        if style == "name moulded":
            off = max(1, size // 70)
            dark = f.render(line, True, (0, 0, 0))
            dark.set_alpha(120)
            light = f.render(line, True, (255, 255, 255))
            light.set_alpha(90)
            surf.blit(dark, (x - off, y - off))
            surf.blit(light, (x + off, y + off))
        else:
            off = max(1, size // 45)
            sh = f.render(line, True, (0, 0, 0))
            sh.set_alpha(80)
            surf.blit(sh, (x + off, y + off))
        surf.blit(img, (x, y))
        y += lh


# 5 x 7 pixel letters for "name pixels" (CartShelf's own, drawn here)
PIXEL_FONT = {
    "A": "01110 10001 10001 11111 10001 10001 10001", "B": "11110 10001 10001 11110 10001 10001 11110",
    "C": "01111 10000 10000 10000 10000 10000 01111", "D": "11110 10001 10001 10001 10001 10001 11110",
    "E": "11111 10000 10000 11110 10000 10000 11111", "F": "11111 10000 10000 11110 10000 10000 10000",
    "G": "01111 10000 10000 10011 10001 10001 01111", "H": "10001 10001 10001 11111 10001 10001 10001",
    "I": "11111 00100 00100 00100 00100 00100 11111", "J": "00111 00010 00010 00010 00010 10010 01100",
    "K": "10001 10010 10100 11000 10100 10010 10001", "L": "10000 10000 10000 10000 10000 10000 11111",
    "M": "10001 11011 10101 10101 10001 10001 10001", "N": "10001 11001 10101 10011 10001 10001 10001",
    "O": "01110 10001 10001 10001 10001 10001 01110", "P": "11110 10001 10001 11110 10000 10000 10000",
    "Q": "01110 10001 10001 10001 10101 10010 01101", "R": "11110 10001 10001 11110 10100 10010 10001",
    "S": "01111 10000 10000 01110 00001 00001 11110", "T": "11111 00100 00100 00100 00100 00100 00100",
    "U": "10001 10001 10001 10001 10001 10001 01110", "V": "10001 10001 10001 10001 10001 01010 00100",
    "W": "10001 10001 10001 10101 10101 10101 01010", "X": "10001 10001 01010 00100 01010 10001 10001",
    "Y": "10001 10001 01010 00100 00100 00100 00100", "Z": "11111 00001 00010 00100 01000 10000 11111",
    "0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00010 00100 01000 11111", "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "01110 10000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00001 01110",
    "-": "00000 00000 00000 11111 00000 00000 00000", " ": "00000 00000 00000 00000 00000 00000 00000",
}


def _draw_pixel_name(surf, text, colour, centre, size) -> None:
    words = text.upper().split()
    lines = [" ".join(words)] if len(text) <= 7 else words[:2]
    longest = max(len(ln) for ln in lines)
    px = max(1, int(min(size * 0.95 / (longest * 6 - 1), size * 0.62 / (len(lines) * 8 - 1))))
    y0 = centre[1] - (len(lines) * 8 - 1) * px // 2
    cells = []
    for li, ln in enumerate(lines):
        x0 = centre[0] - (len(ln) * 6 - 1) * px // 2
        for ci, ch in enumerate(ln):
            for j, row in enumerate(PIXEL_FONT.get(ch, PIXEL_FONT[" "]).split()):
                for i, bit in enumerate(row):
                    if bit == "1":
                        cells.append(pygame.Rect(x0 + (ci * 6 + i) * px, y0 + (li * 8 + j) * px, px, px))
    shadow = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    off = max(1, px // 4)
    for r in cells:
        pygame.draw.rect(shadow, (0, 0, 0, 70), r.move(off, off))
    surf.blit(shadow, (0, 0))
    for r in cells:
        pygame.draw.rect(surf, colour, r)
