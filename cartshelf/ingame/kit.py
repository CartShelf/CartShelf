"""The in-game menu's pre-drawn pieces (owner 2026-12-01: "close to instant ... even if we need to put a place holder with a loading
symbol"; the placeholder "should still show the running game behind it of course"; mock-up 3 "Looks right").

CartShelf, which has pygame and its fonts loaded anyway, draws them before a game starts (`prepare`, from the hand-over and the
Stay-open launch) into <data>/ingame/: base.kit (CartShelf's logo, the spinner's frames, "B Resume", "Game paused": the same for
every game, made again only when missing or from an older KIT_VERSION) and game.json (this game's name and its info line). The watcher
reads them with `load` without pygame and pastes them over the frozen game's dimmed picture (screen.backdrop) at once; the full menu
follows (draw.py). A missing or damaged kit only means a plainer first frame (the dimmed game and the panel), never no menu.

base.kit: b"CSK1", a 4-byte little-endian length, JSON {name: [width, height, offset], "_version": N, "_meta": {...}}, then each
piece's BGRX bytes, pre-blended on what it sits on (the panel, or the dimmed game for the tag), so the watcher only copies rows.

Stage 2 (owner's pick D, "pre-drawn kit"): base.kit also holds the full menu in pieces (every row as menu_look draws it, chosen and
not, its help line, the hints, the glyphs of the numbers and "min ago" words), and game.kit this game's header (logo, name, info
line). The watcher puts the WHOLE menu together from them in a few ms (`compose`), so the first frame is the full menu, not a
placeholder; the placeholder + draw.py's cold start stay as the fallback for a kit without them. The sliders' bars and numbers
are painted by the watcher (their values change while the menu is open).
"""
from __future__ import annotations

import json
import math
import os
import struct

# The watcher imports this module at a tap's first opening, inside the 0.1 s tap wait (2026-12-04: the first opening's "decided"
# was 376 / 663 ms, mostly first imports). So logging and pathlib aren't imported here: logging comes with the first warning,
# pathlib with the drawing side (CartShelf) and folder(); the watcher's reading side uses file() (plain os.path).


class _Log:
    def warning(self, msg, *a):
        import logging
        logging.getLogger(__name__).warning(msg, *a)


log = _Log()

KIT_VERSION = 16                    # 11: the Controls tab (button mapper, 2026-12-17); 14: Rewind / RetroArch menu rows,
#                                     31 px rows, see-through help, "Change for" (2026-12-18; above other branches' 12 / 13) 15: rows 116 / 30 (SP 4)
MAGIC = b"CSK1"
FOLDER = "ingame"
BASE = "base.kit"
GAME = "game.json"
GAME_KIT = "game.kit"
CTL_KIT = "ctl.kit"                 # the Controls tab's pieces: their own file, read only when the tab first opens (base.kit's size)
SET_KIT = "set-%s.kit"              # Settings / Shortcuts pieces for one system's rows and look (set_name): read when a tab opens
ROW_X, ROW_W = 24, 382              # the rows: x and width (screen.PANEL_W - 48), as draw.compose
HELP_X = 44
HEADER_H = 100
from . import menu as _menu                                       # (light: geom + pad; no pygame)

# The rows per game kind, as menu.rows makes them: each row's colour comes from its place, so the kit must match the menu.
KINDS = {"retroarch": tuple(r.key for r in _menu.rows("retroarch")), "other": tuple(r.key for r in _menu.rows("port"))}


def menu_words() -> dict:
    """The menu's rows and words the kit was drawn for (meta "words"). When they change (a row shown or hidden, a help line
    reworded), CartShelf draws base.kit again before the next game, and the watcher won't use an older kit."""
    return {"rows": {k: list(v) for k, v in KINDS.items()}, "help": dict(_menu.HELP), "again": _menu.AGAIN,
            "closing": _menu.CLOSING}
TOKENS = tuple("0123456789%-") + (" seconds", "Off", "Just now", " min ago", " h ago", " day ago", " days ago", "Slot ", "New slot", "< ", " >",
                                   "  ·  ", " / ", "Earned ", "Locked", "Updated", "Updated ")
SPIN_FRAMES = 8
SPIN = 60                           # the spinner's square, px
CTL_ROW_PITCH = 38                 # the Controls tab's rows (menu_look.ROW_PITCH; no pygame here)
ROW_TOP, ROW_PITCH = 116, 30        # mock-ups 2a / 3 had 120, 38 (menu_look.ROW_PITCH); 30 since Rewind and RetroArch menu (owner's pick A,
                                    # 2026-12-18: "every row kept, rows sit a little closer"); 116 / 30 (SP 4, 12-18: a 2-line help
                                    # under 9 rows ran past the themed strip's foot): 9 rows and a 2-line help inside it
HELP_FOOT = 420                     # a help line's last line ends by here (themed.STRIP's foot 422); longer ones move up
RIGHT = {"quit": "Back to CartShelf", "ra_menu": "Settings"}   # rows whose words on the right are part of the row's picture
SEE = [False]                       # drawing the themed look's see-through pieces (prepare / the achievements' child)
ACH_WORDS = {                       # the Achievements tab without its grid: ach["status"] (watcher.AchState), one line each
    "none": "No achievements for this game.",
    "not_copied": "Not copied yet: use CartShelf Helper on your PC.",       # a port CartShelf knows, no list yet (owner)
    "loading": "Loading the list from RetroAchievements...",
    "no_wifi": "No Wi-Fi: the list loads when you open this with Wi-Fi on.",
    "no_key": "No RetroAchievements log-in in CartShelf yet: add it on CartShelf's Achievements page.",
    "memory": "Not enough free memory to load the list now: try again in a moment.",
    "failed": "RetroAchievements didn't answer: the list loads next time you open this.",
}
ACH_LINES = 4                       # a paragraph's lines at most (look.paragraph)
WHY_WORDS = {                       # no RA game for this file (extras._why_none, owner 2026-12-18): why, instead of a flat "No
    # achievements". Drawn per game into game.kit as "ach_words" (ach["words"]), not into base.kit (its size, test_ingame_watcher)
    "wrong_version": "Your copy of this game isn't a version RetroAchievements supports, so it has no achievements.",
    "cant_check": "CartShelf can't read this kind of file to look up its achievements.",
    "not_checked": "CartShelf hasn't checked this game for achievements yet. It does that on the shelf.",
    "no_list": "CartShelf hasn't loaded RetroAchievements' game list yet. It does that on the shelf with Wi-Fi.",
}


def wrong_version_words(versions) -> str:
    """The line when RA names the files it supports: "...Achievements work with: Mario vs. Donkey Kong (Europe) (En,Fr,De,Es,It)"."""
    names = [str(v) for v in versions if str(v).strip()][:2]
    if not names:
        return WHY_WORDS["wrong_version"]
    more = len([v for v in versions if str(v).strip()]) - len(names)
    tail = " or ".join(names) + (f" (and {more} more)" if more > 0 else "")
    return "Your copy of this game isn't a version RetroAchievements supports. Achievements work with: " + tail


def folder(data_dir) -> Path:
    from pathlib import Path
    return Path(data_dir) / FOLDER


def file(data_dir, name: str) -> str:
    """<data>/ingame/<name> as a plain str (the watcher's reading side: no pathlib)."""
    return os.path.join(str(data_dir), FOLDER, name)


# -- reading (the watcher: no pygame) -----------------------------------------------------------------------------------------------

def load(path) -> dict:
    """{name: (w, h, BGRX bytes)}; {} for a missing or damaged file."""
    return load_kit(path)[0]


def load_kit(path) -> tuple:
    """({name: (w, h, BGRX bytes)}, meta); ({}, {}) for a missing, damaged or older file."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
        if raw[:4] != MAGIC:
            return {}, {}
        n = struct.unpack_from("<I", raw, 4)[0]
        index = json.loads(raw[8:8 + n].decode("utf-8"))
        if index.pop("_version", None) != KIT_VERSION:
            return {}, {}
        meta = index.pop("_meta", {})
        body, out = raw[8 + n:], {}
        for name, (w, h, off, *size) in index.items():
            n = size[0] if size else w * h * 4
            data = body[off:off + n]
            if len(data) == n:
                out[name] = (w, h, data)
        return out, (meta if isinstance(meta, dict) else {})
    except (OSError, ValueError, struct.error, TypeError, AttributeError):
        return {}, {}


def game_info(data_dir) -> dict:
    try:
        with open(file(data_dir, GAME), encoding="utf-8") as f:
            got = json.loads(f.read())
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def placements(pieces: dict, width: int = 720, height: int = 480, panel_w: int = 430) -> list:
    """Where each piece goes on the first frame: [(name, x, y)]."""
    out = []
    if "logo" in pieces:
        from . import geom
        out.append(("logo", *geom.LOGO_XY))
    if "tag" in pieces:
        out.append(("tag", width - pieces["tag"][0] - 18, 18))
    if "resume" in pieces:
        out.append(("resume", 24, 452 - pieces["resume"][1] // 2))
    return out


def spinner_at(panel_w: int = 430, rows: int = 7) -> tuple:
    return panel_w // 2 - SPIN // 2, ROW_TOP + (rows // 2) * ROW_PITCH - SPIN // 2


# -- writing (CartShelf: pygame) ----------------------------------------------------------------------------------------------------

def _bytes(surface, bg, see: bool = True) -> tuple:
    """A piece flattened on `bg`; in the themed look (SEE) a piece drawn for the panel keeps its alpha instead (blend.py), unless
    `see` is False (the spinner: the watcher writes its frames straight to the screen)."""
    import pygame
    from . import screen
    if see and SEE[0] and tuple(bg)[:3] == tuple(screen.PANEL):
        return _see(surface)
    flat = pygame.Surface(surface.get_size())
    flat.fill(bg)
    flat.blit(surface, (0, 0))
    try:
        data = pygame.image.tostring(flat, "BGRA")
    except ValueError:                                  # an older pygame: swap R and B by hand
        rgba = bytearray(pygame.image.tostring(flat, "RGBA"))
        rgba[0::4], rgba[2::4] = rgba[2::4], rgba[0::4]
        data = bytes(rgba)
    return flat.get_width(), flat.get_height(), data


def _rgba(surface) -> bytes:
    import pygame
    try:
        return pygame.image.tostring(surface, "BGRA")
    except ValueError:                                  # an older pygame: swap R and B by hand
        rgba = bytearray(pygame.image.tostring(surface, "RGBA"))
        rgba[0::4], rgba[2::4] = rgba[2::4], rgba[0::4]
        return bytes(rgba)


def _see(surface) -> tuple:
    import pygame
    from . import blend
    if not surface.get_flags() & pygame.SRCALPHA:
        surface = surface.convert_alpha() if pygame.display.get_init() and pygame.display.get_surface() else _alpha_copy(surface)
    w, h = surface.get_size()
    return w, h, blend.encode(_rgba(surface), w, h)


def _alpha_copy(surface):
    import pygame
    s = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    s.blit(surface, (0, 0))
    return s


def draw_theme_pieces(panel) -> dict:
    """The themed look's own pieces: the still panel (opaque), the shadow its edge throws on the game and R1's moving lip."""
    import pygame
    from . import themed
    w, h = panel.get_size()
    out = {"theme_panel": (w, h, _rgba(panel))}
    s = pygame.Surface((themed.SHADOW_W, h), pygame.SRCALPHA)
    for i in range(themed.SHADOW_W):
        pygame.draw.line(s, (0, 0, 0, themed.shadow_alpha(i)), (i, 0), (i, h))
    out["theme_shadow"] = _see(s)
    lip = pygame.Surface((3, h), pygame.SRCALPHA)
    lip.fill((255, 245, 225, themed.LIP_ALPHA))
    out["theme_lip"] = _see(lip)
    return out


def text_percent() -> int:
    """The Text size CartShelf draws with now (art.TEXT_SCALE), in percent."""
    from .. import art
    return int(round(art.TEXT_SCALE[0] * 100))


def text_look() -> str:
    """The Text size's part of a kit's look (2026-12-18): "" at 100 % (kits drawn before it stay good), else "-t110"."""
    size = text_percent()
    return "" if size == 100 else f"-t{size}"


def use_text(percent) -> None:
    """A drawing child (draw.py): letters at CartShelf's Text size (game.json / the view's "text"; 100 when missing)."""
    from .. import art
    try:
        percent = int(percent or 100)
    except (TypeError, ValueError):
        percent = 100
    if text_percent() != percent:
        from .. import menu_look
        art.set_text_scale(percent)
        menu_look.clear()


def look_of(panel) -> str:
    """Which look a base kit was drawn for: "plain", or a short hash of the themed panel's pixels."""
    if panel is None:
        return "plain"
    import hashlib
    return "themed-" + hashlib.sha1(_rgba(panel)).hexdigest()[:16]


def draw_pieces() -> dict:
    """The pieces as {name: (w, h, BGRX bytes)} (pygame and CartShelf's fonts)."""
    import pygame
    from .. import art, logo, hint_keys, menu_look as ml
    if not pygame.font.get_init():
        art.reset_fonts()                               # fonts made before a font.quit are dead
        pygame.font.init()
    from ..art import text
    from . import screen
    panel = screen.PANEL
    from . import geom
    out = {"logo": _bytes(logo.draw(geom.LOGO_SCALE), panel)}
    for j in range(SPIN_FRAMES):
        s = pygame.Surface((SPIN, SPIN), pygame.SRCALPHA)
        c, r = SPIN // 2, 22
        for i in range(10):
            a = -math.pi / 2 + (i + j * 10 / SPIN_FRAMES) * 2 * math.pi / 10
            shade = 60 + int(195 * i / 9)
            col = tuple(int(v * shade / 255) for v in ml.CREAM)
            pygame.draw.circle(s, col, (round(c + r * math.cos(a)), round(c + r * math.sin(a))), 4)
        out[f"spin{j}"] = _bytes(s, panel, see=False)
    words = text(geom.HINT_WORDS, "Resume", ml.CREAM)
    s = pygame.Surface((140, 26), pygame.SRCALPHA)
    w = hint_keys.key(s, 0, 13, "B", 13, ml.INK, ml.CREAM, 20, 12, 20)
    s.blit(words, (w + 6, 13 - words.get_height() // 2))
    out["resume"] = _bytes(s, panel)
    out["loading"] = _bytes(text(18, "Loading...", ml.CREAM), panel, see=False)   # the spinner's place, Animations Off: still words
    tag = text(15, "Game paused", ml.CREAM)
    s = pygame.Surface((tag.get_width() + 20, 28), pygame.SRCALPHA)
    pygame.draw.rect(s, panel, s.get_rect(), border_radius=14)
    s.blit(tag, (10, 14 - tag.get_height() // 2))
    out["tag"] = _see(s)        # its round ends over the game itself (they were flattened on black; manager 2026-12-03)
    return out


def _row_item(key: str, right: str = "", off: bool = False):
    from ..menus import Item
    from . import menu
    label = {r.key: r.label for r in menu.rows("retroarch")}[key]
    slider = key in ("brightness", "volume")
    return Item(label, "slider" if slider else "action", value=0, right=right, off=(lambda: True) if off else None)


def draw_menu_pieces() -> tuple:
    """The full menu's pieces (rows chosen and not, help lines, hints, glyphs) and where things go (meta)."""
    import pygame
    from .. import menu_look as ml
    from ..art import font, text
    from . import menu, screen
    panel = screen.PANEL
    out, fill = {}, {}
    h = ROW_PITCH
    for key in KINDS["retroarch"]:
        item = _row_item(key, right=RIGHT.get(key, ""))
        out[f"row_off_{key}"] = _bytes(ml._row(item, 0, False, ROW_W, words=None if key in RIGHT else "", h=h), panel)
    out["row_off_load_none"] = _bytes(ml._row(_row_item("load", right="None yet", off=True), 0, False, ROW_W, h=h), panel)
    for kind, keys in KINDS.items():
        fill[kind] = {}
        for i, key in enumerate(keys):
            item = _row_item(key, right=RIGHT.get(key, ""))
            out[f"row_on_{kind}_{key}"] = _bytes(ml._row(item, i, True, ROW_W, words=None if key in RIGHT else "", h=h), panel)
            fill[kind][key] = list(ml.colour(i))
            if key == "quit":
                out[f"row_on_{kind}_quit_again"] = _bytes(ml._row(_row_item(key, right=menu.AGAIN), i, True, ROW_W, h=h), panel)
                out[f"row_on_{kind}_quit_closing"] = _bytes(ml._row(_row_item(key, right=menu.CLOSING), i, True, ROW_W, h=h), panel)
    for key, words in menu.HELP.items():
        lines = ml.wrap(words, font(15), screen.PANEL_W - 70)
        s = pygame.Surface((screen.PANEL_W - HELP_X - 4, 18 * len(lines) + 4), pygame.SRCALPHA)
        for j, ln in enumerate(lines):
            s.blit(text(15, ln, ml.GREY), (0, j * 18))
        # only the words' pixels (see-through, over the panel): ~55 KB less each, so base.kit stays under its size with the Rewind
        # and RetroArch menu rows (2026-12-18)
        out[f"help_{key}"] = _see(s)
    from . import geom, look
    out["hints"] = _bytes(look.hints(look.HINTS[geom.TAB_MENU]), panel)     # (one drawing of the hints: look.hints)
    for t in range(len(geom.TABS)):
        out[f"tabbar_{t}"] = _bytes(look.tab_bar(t), panel)
    for n in (4, 5):                                       # with Settings (and Shortcuts): only the tabs' pixels (base.kit's size)
        for t in range(n):
            out[f"tabbar{n}_{t}"] = _see(look.tab_bar(t, geom.ALL_TABS[:n]))
    for t in (geom.TAB_SET, geom.TAB_SC):
        out[f"hints_{t}"] = _bytes(look.hints(look.HINTS[t]), panel)
    out[f"hints_{geom.TAB_ACH}"] = _bytes(look.hints(look.HINTS[geom.TAB_ACH]), panel)
    out[f"hints_{geom.TAB_CTL}"] = _bytes(look.hints(look.HINTS[geom.TAB_CTL]), panel)
    for status, words in ACH_WORDS.items():                # (only their words' pixels: ~6 x 70 KB less in the plain kit)
        out[f"ach_{status}"] = _see(look.paragraph(words))
    f18 = font(18)
    for state, col in (("on", ml.CREAM), ("off", ml.DIM)):
        for i, tok in enumerate(TOKENS):
            out[f"t_{state}_{i}"] = _bytes(f18.render(tok, True, col), panel)
    # the slot rows' pill (menu_look's: 28 high, round ends of radius 14, INK words on the row's colour): its two ends, and the
    # glyphs on its colour, for the rows Save state (1), Load state (2) and Rewind (3) of a RetroArch game
    pill = {}
    for i in (1, 2, 3):
        colour = ml.colour(i)
        pill[str(i)] = list(colour)
        s = pygame.Surface((28, 28), pygame.SRCALPHA)
        pygame.draw.rect(s, colour, s.get_rect(), border_radius=14)
        left, right = pygame.Surface((14, 28), pygame.SRCALPHA), pygame.Surface((14, 28), pygame.SRCALPHA)
        left.blit(s, (0, 0))
        right.blit(s, (-14, 0))
        out[f"cap_l_{i}"], out[f"cap_r_{i}"] = _bytes(left, panel), _bytes(right, panel)
        for j, tok in enumerate(TOKENS):
            out[f"t_ink{i}_{j}"] = _bytes(f18.render(tok, True, ml.INK), colour)
    cy = h // 2 - 2
    from .. import ra_look
    out.update(draw_status_pieces())
    meta = {"fill": fill, "dim": list(ml.DIM), "tokens": list(TOKENS), "bar": [ROW_W - 64 - 140, cy - 2, 140, 4],
            "text_cy": cy, "pitch": h, "top": ROW_TOP, "x": ROW_X, "pill": pill, "track": list(ra_look.TRACK),
            "blue": list(ra_look.BLUE), "cream": list(ml.CREAM), "plate": list(look.PLATE), "words": menu_words()}
    return out, meta


def draw_port_pieces(ctl: dict) -> dict:
    """A port's own rows (controls.port_holds, toggle_rows) with their help lines: for this game only, so in game.kit."""
    from . import look
    out = {}
    if ctl.get("hold_info"):
        rows = ctl.get("hold_rows") or []
        for key, label, verb, pointer in rows:
            for on in (0, 1):
                out[f"ctl_hb_{key}_{on}"] = _see(look.ctl_hold_base(label, 1, bool(on)))
            out[f"ctl_hw_{key}"] = _see(look.ctl_hold_words(verb, pointer, ctl.get("hold_game"), rows))
        for name, words in look.hold_lines(ctl["hold_info"]).items():
            out[f"ctl_h_{name}"] = _see(look.ctl_help("", words))
    for key, label, words in ctl.get("toggle_rows") or ():
        for value in (0, 1):
            for on in (0, 1):
                out[f"ctl_tg_{key}_{value}_{on}"] = _see(look.ctl_toggle_row(label, bool(value), bool(on)))
        out[f"ctl_h_tog_{key}"] = _see(look.ctl_help("", words))
    return out


def ctl_words() -> dict:
    """What ctl.kit was drawn for: drawn again when the tab's words or chips change."""
    from . import controls, look, menu
    return {"help": dict(menu.CTL_HELP), "labels": ctl_labels(), "holds": {g: [list(r) for r in rows] for g, rows in
            controls.HOLD_ROWS.items()}, "speed": {k: list(v) for k, v in controls.SPEEDS.items()}, "page": 6,   # 5: "ctl_xgame", 6: "ctl_more"
            "press": look.ctl_help_words("press_A")}      # (the "press_<button>" line is made in look.py: its change redraws too)


def ctl_labels() -> list:
    """Every word a Controls chip can show."""
    from . import controls
    return sorted({controls.words(t) for t in controls.TARGETS} | {"D-pad", "L2", "R2", "None"})


def draw_ctl_pieces() -> tuple:
    """The Controls tab (button mapper, A5): the drawing with its leader lines, every chip in every state, the two rows chosen
    and not, the help lines; meta = where the chips go."""
    from . import look, screen
    panel = screen.PANEL
    out = {}
    dev, at, anchors = look.ctl_device()
    out["ctl_dev"] = _see(dev)                     # (see-through pieces: only their drawn pixels are kept, the kit stays small)
    labels = ctl_labels()
    for j, label in enumerate(labels):
        for state in look.CHIP_STATES:
            if state == "q" and j:
                continue                                          # ("?": one piece)
            out[f"ctl_c_{j}_{state}"] = _bytes(look.ctl_chip(label, state), panel)
    for scope, words in look.SCOPE_WORDS.items():
        for on in (0, 1):
            out[f"ctl_scope_{scope}_{on}"] = _see(look.ctl_row("Change for", words, 0, bool(on)))
    for on in (0, 1):
        out[f"ctl_reset_{on}"] = _see(look.ctl_row("Reset to default", "All buttons", 2, bool(on), kind="action"))
    for key in look.ctl_help_keys():
        out[f"ctl_h_{key}"] = _see(look.ctl_help(key))
    out["ctl_own"] = _see(look.paragraph(look.ctl_help_words("own")))
    from . import controls                         # the page under the drawing (G3 / G4)
    out["ctl_xhead"], out["ctl_more"] = _see(look.ctl_extra_head()), _see(look.ctl_more())
    for game, rows in controls.HOLD_ROWS.items():
        for i, (key, label, verb, pointer) in enumerate(rows):
            for on in (0, 1):
                out[f"ctl_hb_{key}_{on}"] = _see(look.ctl_hold_base(label, 1, bool(on)))
            out[f"ctl_hw_{key}"] = _see(look.ctl_hold_words(verb, pointer, game))
    out["ctl_xgame"] = _see(look.ctl_extra_head("This game"))
    for kind, (lo, hi, step, _unit, _d) in controls.SPEEDS.items():
        for v in range(lo, hi + 1, step):
            for on in (0, 1):
                out[f"ctl_sp_{kind}_{v}_{on}"] = _see(look.ctl_speed_row(v, bool(on), kind))
    hold_x = {game: look.hold_layout(game)[0] for game in controls.HOLD_ROWS}   # (the watcher has no pygame: it reads these)
    return out, {"at": list(at), "anchors": {n: list(a) for n, a in anchors.items()}, "labels": labels, "hold_x": hold_x}


def battery_key(level: int, charging: bool) -> str:
    """Which drawn battery icon shows `level` (battery_icon: 4 segments, red at 20 % or less, the bolt while charging)."""
    import math
    seg = 0 if level <= 0 else min(4, math.ceil(level / 25))
    return f"bat_{seg}_{int(level <= 20)}_{int(bool(charging))}"


def draw_status_pieces() -> dict:
    """The clock's and the %'s glyphs and every battery icon state, outlined, always see-through (they go over the game)."""
    from . import geom, look
    out = {}
    for i, tok in enumerate(geom.CLOCK_TOKENS):
        out[f"c_{i}"] = _see(look.outlined(geom.CLOCK_SIZE, tok, look.STATUS_INK))
    for i, tok in enumerate(geom.PCT_TOKENS):
        out[f"p_{i}"] = _see(look.outlined(geom.PCT_SIZE, tok, look.PCT_INK))
    for level in (0, 10, 25, 50, 75, 100):
        for charging in (False, True):
            out.setdefault(battery_key(level, charging), _see(look.battery(level, charging)))
    return out


def draw_header(title: str, info: str) -> tuple:
    """This game's header (logo, name, info line) as draw.compose draws it: (w, h, BGRX)."""
    import pygame
    from .. import logo, menu_look as ml
    from ..art import ellipsize, font, text
    from . import draw, screen
    s = pygame.Surface((screen.PANEL_W, HEADER_H), pygame.SRCALPHA)
    from . import geom
    s.blit(logo.draw(geom.LOGO_SCALE), geom.LOGO_XY)
    t = text(geom.TITLE_SIZE, ellipsize(title or "", font(geom.TITLE_SIZE), draw.TITLE_W), ml.CREAM)
    s.blit(t, (draw.TITLE_X, geom.TITLE_CY - t.get_height() // 2))
    if info:
        s.blit(text(16, ellipsize(info, font(16), screen.PANEL_W - 60), ml.WORDS), (40, draw.INFO_Y))
    return _bytes(s, screen.PANEL)


def ach_hash(ach: dict) -> str:
    """Which drawn achievements kit fits this list (titles, descriptions, pictures, %, points: not what is earned, so a refresh
    that earns one needs no new drawing)."""
    import hashlib
    keep = [{k: a.get(k) for k in ("id", "title", "desc", "pct", "points", "icon", "hard")} for a in ach.get("items", [])]
    text = {"text": ach["text"]} if ach.get("text") not in (None, 100) else {}       # Text size (2026-12-18)
    raw = json.dumps({"v": KIT_VERSION, "source": ach.get("source"), "note": ach.get("note"), "items": keep,
                      "themed": bool(ach.get("themed")), **text}, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def ach_kit_path(data_dir, ach: dict) -> Path:
    return folder(data_dir) / f"ach-{ach_hash(ach)}.kit"


def draw_ach_pieces(ach: dict) -> dict:
    """Every badge locked and earned, every card, the note: drawn once per list (the drawing child, the first time the
    Achievements tab opens for it), then pasted by the watcher."""
    from . import look, screen
    panel = screen.PANEL
    source = ach.get("source", "")
    out = {}
    for i, a in enumerate(ach.get("items", [])):
        out[f"a_badge_{i}_0"] = _bytes(look.badge(a, source, False), panel)
        out[f"a_badge_{i}_1"] = _bytes(look.badge(a, source, True), panel)
        out[f"a_card_{i}"] = _bytes(look.card(a, source), panel)
    if ach.get("note"):
        out["a_note"] = _bytes(look.note(ach["note"]), panel)
    return out


def write(path, pieces: dict, meta: dict | None = None) -> None:
    from .. import safe_fs
    index, blobs, off = {"_version": KIT_VERSION}, [], 0
    if meta:
        index["_meta"] = meta
    for name, (w, h, data) in pieces.items():
        index[name] = [w, h, off] if len(data) == w * h * 4 else [w, h, off, len(data)]
        blobs.append(data)
        off += len(data)
    head = json.dumps(index).encode("utf-8")
    from pathlib import Path
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(MAGIC + struct.pack("<I", len(head)) + head + b"".join(blobs))
    safe_fs.replace(tmp, path)


def prepare(data_dir, title: str, info: str, extra: dict | None = None, panel=None) -> None:
    """Before a game starts (CartShelf): this game's words (game.json: the name, the info line, This game's values and its
    achievements: extras.game_data), its header and This game pieces (game.kit), and the base pieces when missing, old or drawn for
    another look or other rows / words (menu_words). `panel` = the themed look's still panel (themed.from_app), None for the
    plain one. Never raises."""
    from .. import safe_fs
    d = folder(data_dir)
    look = look_of(panel) + text_look()
    size = text_percent()
    ctl = (extra or {}).get("controls") or {}
    if ctl.get("hold_info"):           # a port's own hold rows: where their chips go (the watcher has no pygame to work it out)
        try:
            from . import look as _look
            extra = {**extra, "controls": {**ctl, "hold_x": _look.hold_layout(ctl.get("hold_game"), ctl.get("hold_rows"))[0]}}
        except Exception as exc:       # noqa: BLE001 - geom's place, never a failed launch
            log.warning("in-game menu: hold rows not measured: %s", exc)
    try:
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / (GAME + ".tmp")
        more = {"text": size} if size != 100 else {}         # Text size (2026-12-18): the drawing children use it too
        tmp.write_text(json.dumps({**(extra or {}), "title": title, "info": info, "themed": panel is not None, **more}),
                       encoding="utf-8")
        safe_fs.replace(tmp, d / GAME)
        SEE[0] = panel is not None
        pieces, meta = load_kit(d / BASE)
        if not pieces or meta.get("look", "plain") != look or meta.get("words") != menu_words():
            more, meta = draw_menu_pieces()
            meta["look"] = look
            write(d / BASE, {**draw_pieces(), **more, **(draw_theme_pieces(panel) if panel is not None else {})}, meta)
        cp, cmeta = load_kit(d / CTL_KIT)
        if not cp or cmeta.get("look", "plain") != look or cmeta.get("words") != ctl_words():
            cp, cmeta = draw_ctl_pieces()
            cmeta.update(look=look, words=ctl_words())
            write(d / CTL_KIT, cp, cmeta)
        game_pieces = {"header": draw_header(title, "")}
        words = ((extra or {}).get("ach") or {}).get("words")
        if words:                      # this game's own line on the Achievements tab (the version RA supports): game.kit
            from . import look as _look
            game_pieces["ach_words"] = _see(_look.paragraph(str(words), ACH_LINES))
        game_pieces.update(draw_port_pieces((extra or {}).get("controls") or {}))
        write(d / GAME_KIT, game_pieces)
        settings = (extra or {}).get("settings")
        if isinstance(settings, dict):              # Settings / Shortcuts tabs: drawn once per system's rows and look
            name = set_name(settings, look)
            if not (d / name).exists():
                sp, sm = draw_set_pieces(settings, panel)
                write(d / name, sp, sm)
            tmp.write_text(json.dumps({**(extra or {}), "title": title, "info": info, "themed": panel is not None,
                                       "set_kit": name}), encoding="utf-8")
            safe_fs.replace(tmp, d / GAME)
    except Exception as exc:          # noqa: BLE001 - a plainer first frame, never a failed launch
        log.warning("in-game menu pieces not prepared: %s", exc)
    finally:
        SEE[0] = False
    try:
        from . import levelbar
        levelbar.prepare(d)            # the volume / brightness card's pieces: only when missing or drawn for another look
    except Exception as exc:          # noqa: BLE001 - no card over the game, never a failed launch
        log.warning("in-game level card pieces not prepared: %s", exc)


# -- the full menu from the pieces (the watcher: no pygame) -------------------------------------------------------------------------

def has_menu(pieces: dict, meta: dict) -> bool:
    return (bool(meta) and "hints" in pieces and "row_off_resume" in pieces and "row_on_other_resume" in pieces
            and meta.get("words") == menu_words())             # (drawn for other rows / words: the slower fallback draws it)


def _tokens(words: str, tokens=TOKENS) -> list:
    """The glyph pieces that spell `words`, longest first: "12 min ago" -> ["1", "2", " min ago"]; "< Slot 4 >" -> ["< ", "Slot ",
    "4", " >"]; "Updated 3 h ago" -> ["Updated ", "3", " h ago"]; "9 / 16" -> ["9", " / ", "1", "6"]. [] when something can't
    be spelled."""
    out, i = [], 0
    while i < len(words):
        best = max((t for t in tokens if words.startswith(t, i)), key=len, default=None)
        if best is None:
            return []
        out.append(best)
        i += len(best)
    return out


def put(buf, stride, x, y, piece) -> None:
    """A piece (w, h, data) at (x, y): opaque BGRX is copied in, a see-through one (themed look) is mixed with what is under it."""
    from . import blend, screen
    w, h, data = piece
    if len(data) != w * h * 4 or blend.is_see(data):
        blend.paste(buf, stride, x, y, data)
    else:
        screen.paste(buf, stride, x, y, w, h, data)


def help_y(y: int, lines: int) -> int:
    """Where a help paragraph of `lines` lines starts: under the rows, moved up so its last line ends by HELP_FOOT."""
    return min(y, HELP_FOOT - 18 * lines)


def _paste_help(buf, stride, name, y, pieces) -> None:
    if name in pieces:
        h = pieces[name][1]
        put(buf, stride, HELP_X, help_y(y, max(1, (h - 4) // 18)), pieces[name])


def _paste(buf, stride, name, x, y, pieces) -> None:
    if name in pieces:
        put(buf, stride, x, y, pieces[name])


def _glyphs(words, state, pieces, meta) -> list:
    toks = meta.get("tokens", [])
    names = [f"t_{state}_{toks.index(t)}" for t in _tokens(words, toks)]
    return names if names and all(n in pieces for n in names) else []


def _words_left(buf, stride, words, x, y_mid, state, pieces, meta) -> None:
    for n in _glyphs(words, state, pieces, meta):
        w, h, _ = pieces[n]
        put(buf, stride, x, y_mid - h // 2, pieces[n])
        x += w


def _words_right(buf, stride, words, right, y_mid, state, pieces, meta) -> None:
    """`words` from the glyph pieces, ending at `right`, centred on `y_mid` (as menu_look draws a row's value)."""
    names = _glyphs(words, state, pieces, meta)
    if not names:
        return
    x = right - sum(pieces[n][0] for n in names)
    for n in names:
        w, h, _ = pieces[n]
        put(buf, stride, x, y_mid - h // 2, pieces[n])
        x += w


def _pill(buf, stride, words, i, right, y_mid, pieces, meta) -> None:
    """A chosen choice's value as menu_look draws it: INK words on a pill of the row's colour (ends + a filled middle)."""
    from . import screen
    toks = meta.get("tokens", [])
    names = [f"t_ink{i}_{toks.index(t)}" for t in _tokens(words) if t in toks]
    colour = meta.get("pill", {}).get(str(i))
    if not names or any(n not in pieces for n in names) or colour is None or f"cap_l_{i}" not in pieces:
        _words_right(buf, stride, words, right, y_mid, "on", pieces, meta)
        return
    text_w = sum(pieces[n][0] for n in names)
    w = text_w + 28
    x0, top = right - w, y_mid - 14
    _paste(buf, stride, f"cap_l_{i}", x0, top, pieces)
    screen.fill(buf, stride, x0 + 14, top, w - 28, 28, tuple(colour))
    _paste(buf, stride, f"cap_r_{i}", x0 + w - 14, top, pieces)
    x = x0 + 14
    for n in names:
        gw, gh, _ = pieces[n]
        put(buf, stride, x, y_mid - gh // 2, pieces[n])
        x += gw


def themed(pieces: dict, info: dict) -> bool:
    """The kit was drawn for the themed look, and its panel fits this screen."""
    p = pieces.get("theme_panel")
    return bool(p) and "theme_shadow" in pieces and p[1] == info["yres"] and p[0] + 40 <= info["xres"]


def _dimmed(saved: bytes, k: float) -> bytearray:
    from . import screen
    return bytearray(bytes(saved).translate(screen.dim_table(k)))


def frame_base(saved, info: dict, pieces: dict, header) -> bytearray:
    """The dimmed game + panel with what stays while the menu is open: this game's header, the hints, the tag. Themed look: the
    still panel (the user's wall / desk) and the shadow its edge throws on the game, instead of the plain dark panel.
    `saved` None: a black page (the layer's still part, layer_static)."""
    from . import screen
    stride, w, h = info["stride"], info["xres"], info["yres"]
    look = themed(pieces, info)
    if look:
        # (a black page dimmed is black: no page made, translated and copied; still-part plan 2026-12-05, cut 2, ~19 ms on the SP)
        buf = bytearray(stride * h) if saved is None else _dimmed(saved, screen.DIM)
        pw, ph, data = pieces["theme_panel"]
        screen.paste(buf, stride, 0, 0, pw, ph, data)
    else:
        buf = screen.backdrop(black_page(info) if saved is None else saved, stride, w, h)
    if header:
        put(buf, stride, 0, 0, header)
    _game_side(buf, stride, w, pieces, look)
    return buf


def _game_side(buf, stride, w, pieces, look, x0: int = 0) -> None:
    """What frame_base puts right of the panel, over the game: the themed panel's shadow and the tag. `x0`: `buf` starts at that x
    of the screen (layer_alpha draws only the game's side)."""
    if look:
        put(buf, stride, pieces["theme_panel"][0] - x0, 0, pieces["theme_shadow"])
    if "tag" in pieces:
        from . import geom
        _paste(buf, stride, "tag", w - pieces["tag"][0] - 18 - x0, geom.TAG_TOP, pieces)     # (under the clock and battery)


# -- the menu on the hardware layer (layer.py; plan 2026-12-03 step 2): one pre-multiplied BGRA picture, the game never read --------
#
# compose() draws over the game's own pixels. Every step of it mixes linearly in the game pixel (the veil: v * DIM floored; a
# see-through piece: v * (1 - a) + pre, blend.mix), so drawn over a black game it gives exactly the colour the layer needs
# (pre-multiplied), and the difference to the same drawing over a white game is how much of the game shows through: 255 - alpha.
# Only right of the opaque panel can the game show, so only that strip is drawn a second time, over white, with the same pieces and
# the same put / _status code as the menu itself. The display engine then shows colour + game * (255 - alpha) / 255: today's look,
# at most a step or two of rounding off, and nothing of the game is read or written.

def black_page(info: dict) -> bytes:
    return bytes(info["stride"] * info["yres"])


def opaque_w(pieces: dict, info: dict) -> int:
    """Left of this x everything is opaque: the themed panel, or the plain panel and its 2 px edge line (screen.backdrop)."""
    from . import screen
    if themed(pieces, info):
        return pieces["theme_panel"][0]
    return screen.PANEL_W + 2 if screen.PANEL_W + 2 <= info["xres"] else info["xres"]


_INVERT = bytes(255 - v for v in range(256))


def layer_alpha(frame: bytes, info: dict, pieces: dict, status) -> bytes:
    """The alpha (one byte per pixel) of `frame`, a frame drawn over a black game (frame_base(black_page) + compose): 255 over the
    panel; right of it, from the same strip drawn over a white game."""
    from . import screen
    stride, w, h = info["stride"], info["xres"], info["yres"]
    x0 = opaque_w(pieces, info)
    sw = w - x0
    if sw <= 0:
        return b"\xff" * (w * h)
    white = bytearray(bytes((int(255 * screen.DIM),)) * (sw * h * 4))      # a white game under the veil (screen.dim_table)
    _game_side(white, sw * 4, w, pieces, themed(pieces, info), x0)
    _status(white, sw * 4, status, pieces)                                 # (right-aligned: the same place as on the screen)
    return _alpha_of(white, frame, stride, w, h, x0)


def layer_static(info: dict, pieces: dict, header) -> dict:
    """What every opening's layer picture shares (nothing of the game is on the layer, so it is the same each time): the base
    (frame_base over a black page), its alpha without the clock / battery corner, the white strip that alpha came from, and the
    sweep's strips (themed look). The watcher builds it at the game's first opening, after the freeze (manager 2026-12-04, B:
    made in the tap wait it held up the tap's decision), and keeps it (keep(): ~1.8 MiB) for that game's later openings (A)."""
    from . import screen
    stride, w, h = info["stride"], info["xres"], info["yres"]
    base = frame_base(None, info, pieces, header)                          # (over a black page)
    x0 = opaque_w(pieces, info)
    sw = w - x0
    white = None
    if sw > 0:
        white = bytearray(bytes((int(255 * screen.DIM),)) * (sw * h * 4))  # a white game under the veil (screen.dim_table)
        _game_side(white, sw * 4, w, pieces, themed(pieces, info), x0)
        white = bytes(white)
    alpha = _alpha_of(white, base, stride, w, h, x0)
    strips = Sweep.strips(info, pieces) if themed(pieces, info) else None
    return {"geo": dict(info), "base": base, "alpha": alpha, "white": white, "x0": x0, "strips": strips}


def keep(static: dict, info: dict) -> dict:
    """What the watcher keeps of layer_static between openings of one game (manager 2026-12-04, A): all of it but the white
    strip's rows below the clock / battery corner, the only rows status_alpha reads (SP layer, themed: ~1.8 MiB instead of
    ~2.3; plain bytes, nothing that costs CPU while the game plays). status_alpha gives the same bytes from either."""
    white = static.get("white")
    if white is None:
        return dict(static)
    _, cy, _, ch = status_rect(info["stride"])
    sw = info["xres"] - static["x0"]
    return {**static, "white": bytes(white[:sw * 4 * min(cy + ch, info["yres"])])}


def _alpha_of(white, frame, stride, w, h, x0) -> bytes:
    """layer_alpha's sum: 255 left of x0; right of it 255 minus how much more of a white game shows than of a black one."""
    sw = w - x0
    if sw <= 0:
        return b"\xff" * (w * h)
    black = b"".join(bytes(frame[y * stride + x0 * 4:y * stride + w * 4]) for y in range(h))
    shows = int.from_bytes(bytes(white[1::4]), "big") - int.from_bytes(black[1::4], "big")   # per byte, never negative: no borrows
    strip = shows.to_bytes(sw * h, "big").translate(_INVERT)
    full = b"\xff" * x0
    return b"".join(full + strip[y * sw:(y + 1) * sw] for y in range(h))


def status_alpha(static: dict, frame: bytes, info: dict, pieces: dict, status) -> bytes:
    """layer_alpha(frame, ...) for a frame composed over static["base"], working out only the clock / battery corner (compose
    draws nothing else on the game's side): the same bytes, without the whole 290 x 480 strip at every opening and minute."""
    stride, w, h = info["stride"], info["xres"], info["yres"]
    x0, white0 = static["x0"], static["white"]
    if white0 is None:
        return static["alpha"]
    cx, cy, cw, ch = status_rect(stride)
    left, right = max(cx, x0), min(cx + cw, w)
    top, bottom = max(cy, 0), min(cy + ch, h)
    if left >= right or top >= bottom:
        return static["alpha"]
    sw = w - x0
    white = bytearray(white0)                         # (the whole strip, or keep()'s rows down to the corner's bottom: filled out
    white += bytes(max(0, sw * 4 * h - len(white)))   # again, so _status's pieces always land where they do on the whole strip)
    _status(white, sw * 4, status, pieces)
    rw = right - left
    wcol, rows = (left - x0) * 4, range(top, bottom)
    white_rect = b"".join(bytes(white[y * sw * 4 + wcol:y * sw * 4 + wcol + rw * 4]) for y in rows)
    black_rect = b"".join(bytes(frame[y * stride + left * 4:y * stride + right * 4]) for y in rows)
    shows = int.from_bytes(white_rect[1::4], "big") - int.from_bytes(black_rect[1::4], "big")
    rect = shows.to_bytes(rw * len(rows), "big").translate(_INVERT)
    out = bytearray(static["alpha"])
    for i, y in enumerate(rows):
        out[y * w + left:y * w + right] = rect[i * rw:(i + 1) * rw]
    return bytes(out)


def with_alpha(frame: bytes, alpha: bytes) -> bytearray:
    """BGRA for the layer: the frame's colours (drawn over black: already pre-multiplied) and `alpha` in the fourth byte."""
    out = bytearray(frame)
    out[3::4] = alpha
    return out


_THROUGH = [None]


def _through_table() -> bytes:
    """A see-through pixel's level -> how much of a white game it lets through (blend._SCALE[level][255]); made once."""
    if _THROUGH[0] is None:
        from . import blend
        _THROUGH[0] = bytes(blend._SCALE[k][255] if k <= blend.LEVELS else 0 for k in range(256))
    return _THROUGH[0]


class Sweep:
    """R1 on the layer: the frames reveal_page draws over the game, without the game. Set up once per opening (the shadow's colours
    and how much of a white game it lets through), then each frame is row copies, the lip and two byte translations."""

    def __init__(self, settled: bytes, info: dict, pieces: dict, strips=None):
        from . import blend, screen
        self.settled, self.info, self.pieces = settled, info, pieces
        self.pw = pieces["theme_panel"][0]
        self.sw = pieces["theme_shadow"][0]
        self.dark, self.through = strips if strips is not None else Sweep.strips(info, pieces)
        self._scale, self._dim = blend._SCALE, screen.DIM

    @staticmethod
    def strips(info: dict, pieces: dict) -> tuple:
        """(the shadow's colour over black: pre-multiplied, how much of a white game each of its pixels lets through): the same at
        every opening, so layer_static makes them before the menu opens.
        Without mixing (still-part plan 2026-12-05, cut 3, ~44 ms on the SP): blend.mix over black gives exactly the piece's own
        pre-multiplied colour (every _SCALE[k][0] is 0), and over white it adds _SCALE[k][255] to it (never past 255: no carry),
        so the dark strip is the runs' colours in a black strip and "through" depends on each pixel's level alone (255 where the
        shadow is clear). The same bytes as mixing it twice (_strips_mixed, kept for an opaque piece)."""
        from . import blend
        sw, h = pieces["theme_shadow"][0], info["yres"]
        data = pieces["theme_shadow"][2]
        if not blend.is_see(data):
            return Sweep._strips_mixed(info, pieces)
        runs, pre, lvl4 = blend.runs_of(data)
        dark = bytearray(sw * h * 4)
        through = bytearray(b"\xff" * (sw * h))
        lv, table, i = lvl4[0::4], _through_table(), 0
        for j in range(0, len(runs), 3):
            a, n = runs[j] * sw + runs[j + 1], runs[j + 2]
            dark[a * 4:(a + n) * 4] = pre[i * 4:(i + n) * 4]
            through[a:a + n] = lv[i:i + n].translate(table)
            i += n
        return bytes(dark), bytes(through)

    @staticmethod
    def _strips_mixed(info: dict, pieces: dict) -> tuple:
        """strips() by mixing the shadow over a black and a white strip (the way before cut 3; tests compare the two)."""
        sw, h = pieces["theme_shadow"][0], info["yres"]
        dark = bytearray(sw * h * 4)
        put(dark, sw * 4, 0, 0, pieces["theme_shadow"])
        light = bytearray(b"\xff" * (sw * h * 4))
        put(light, sw * 4, 0, 0, pieces["theme_shadow"])
        dark = bytes(dark)
        return dark, (int.from_bytes(bytes(light[1::4]), "big") - int.from_bytes(dark[1::4], "big")).to_bytes(sw * h, "big")

    def frame(self, part: float) -> bytearray:
        from . import screen
        info, stride, w, h = self.info, self.info["stride"], self.info["xres"], self.info["yres"]
        part = max(0.0, min(1.0, part))
        edge = int(self.pw * sweep(part))
        veil = int(255 * (1 - (1 - self._dim) * part))                    # what's left of a white game under the veil now
        buf = bytearray(stride * h)
        row = edge * 4
        if row:
            for y in range(h):
                a = y * stride
                buf[a:a + row] = self.settled[a:a + row]
        if 3 <= edge and part < 1 and "theme_lip" in self.pieces:
            put(buf, stride, edge - 3, 0, self.pieces["theme_lip"])
        sw = min(self.sw, w - edge)
        if sw:
            screen.paste(buf, stride, edge, 0, sw, h, b"".join(self.dark[y * self.sw * 4:(y * self.sw + sw) * 4] for y in range(h)))
        # the shadow over the veil: each of its pixels lets through _SCALE[level][255] of white, so _SCALE[level][veil] now
        table = bytearray(range(256))
        for lv in range(len(self._scale)):
            table[self._scale[lv][255]] = 255 - self._scale[lv][veil]
        shade = self.through.translate(bytes(table))
        rest = bytes((255 - veil,)) * (w - edge - sw)
        full = b"\xff" * edge
        buf[3::4] = b"".join(full + shade[y * self.sw:y * self.sw + sw] + rest for y in range(h))
        return buf


# -- the clock and battery (owner's pick A, 2026-12-03): read when the menu opens and on the minute, never while the game plays --

POWER = "/sys/class/power_supply"


def battery_now(power: str | None = None) -> tuple:
    """(level 0-100 or None, charging), as ui._battery reads it (no pygame here)."""
    import glob
    import os
    power = power or POWER
    for path in sorted(glob.glob(os.path.join(power, "*", "capacity"))):
        try:
            with open(path) as f:
                level = max(0, min(100, int(f.read().strip())))
        except (OSError, ValueError):
            continue
        try:
            with open(path[:-len("capacity")] + "status") as f:
                charging = f.read().strip() in ("Charging", "Full")
        except OSError:
            charging = False
        return level, charging
    return None, False


def clock_words(t, h24: bool) -> str:
    """"21:47" / "9:47 PM", as the shelves' clock (Renderer.clock_text)."""
    import time
    words = time.strftime("%H:%M" if h24 else "%I:%M %p", t).upper()
    return words[1:] if words[:1] == "0" and words[1:2].isdigit() else words


def status_now(h24: bool = True, t=None, power: str | None = None) -> dict:
    import time
    level, charging = battery_now(power)
    return {"clock": clock_words(time.localtime() if t is None else t, h24), "level": level, "charging": charging}


def _spell(words: str, toks, prefix: str, pieces) -> list:
    names = [f"{prefix}{toks.index(t)}" for t in _tokens(words, toks)]
    return names if names and all(n in pieces for n in names) else []


def _status(buf, stride, st, pieces) -> None:
    """What look.status draws, from the pieces: right-aligned at the top right of the screen."""
    from . import geom
    if not st or not st.get("clock"):
        return
    pad, ipad, mid = geom.STATUS_PAD, geom.ICON_PAD, geom.STATUS_MID
    x = stride // 4 - geom.STATUS_RIGHT
    if st.get("level") is not None:
        names = _spell(f"{st['level']}%", geom.PCT_TOKENS, "p_", pieces)
        bat = battery_key(int(st["level"]), bool(st.get("charging")))
        if names and bat in pieces:
            x -= sum(pieces[n][0] - 2 * pad for n in names)
            at = x
            for n in names:
                put(buf, stride, at - pad, mid - pieces[n][1] // 2, pieces[n])
                at += pieces[n][0] - 2 * pad
            x -= geom.ICON_GAP + pieces[bat][0] - 2 * ipad
            put(buf, stride, x - ipad, mid - pieces[bat][1] // 2, pieces[bat])
            x -= geom.CLOCK_GAP
    names = _spell(st["clock"], geom.CLOCK_TOKENS, "c_", pieces)
    x -= sum(pieces[n][0] - 2 * pad for n in names)
    for n in names:
        put(buf, stride, x - pad, mid - pieces[n][1] // 2, pieces[n])
        x += pieces[n][0] - 2 * pad


def status_rect(stride: int) -> tuple:
    """(x, y, w, h): the corner the clock and battery may cover (written again on the minute)."""
    from . import geom
    w = stride // 4
    return w - 260, 0, 260, geom.TAG_TOP - 4


def sweep(part: float) -> float:
    """How far R1's edge is (0..1) at `part` (0..1) of the time: slow at the start, then faster (owner 2026-12-02). Mostly
    quadratic ease-in, with a small straight part so the first frame already moves."""
    from . import geom
    u = max(0.0, min(1.0, part))
    return geom.SWEEP_LEAD * u + (1 - geom.SWEEP_LEAD) * u * u


def reveal_page(saved: bytes, settled: bytes, info: dict, pieces: dict, part: float) -> bytearray:
    """R1 (owner's pick): `part` 0..1 of the sweep. Left of the edge: the settled menu (still: nothing moves but the edge); the lit
    lip rides the edge, the shadow falls right of it, and the game dims as the edge goes (black at alpha 120 when done)."""
    from . import screen
    stride, h = info["stride"], info["yres"]
    pw = pieces["theme_panel"][0]
    part = max(0.0, min(1.0, part))
    edge = int(pw * sweep(part))
    buf = _dimmed(saved, 1 - (1 - screen.DIM) * part)
    row = edge * 4
    if row:
        for y in range(h):
            a = y * stride
            buf[a:a + row] = settled[a:a + row]
    if 3 <= edge and part < 1 and "theme_lip" in pieces:      # (settled: no lip, as the mock-up)
        put(buf, stride, edge - 3, 0, pieces["theme_lip"])
    put(buf, stride, edge, 0, pieces["theme_shadow"])
    return buf


def compose(base: bytearray, stride: int, view: dict, kind: str, pieces: dict, meta: dict, ach: dict | None = None,
            apieces: dict | None = None, ctl: tuple | None = None, sets: tuple | None = None) -> bytearray:
    """The whole menu (menu.Menu.view()) over `base` (frame_base), as draw.compose draws it with pygame: the tab bar, then the
    tab's own page (ach = the achievements data + apieces their drawn kit, None while it is being drawn: the badges' plates show
    where they will be)."""
    from . import geom
    buf = bytearray(base)
    _status(buf, stride, view.get("status"), pieces)            # the clock and battery, top right (owner's pick A)
    tab = view.get("tab", geom.TAB_MENU)
    tabs = list(view.get("tabs") or range(len(geom.TABS)))
    if len(tabs) > len(geom.TABS):              # Settings (and Shortcuts): the 4- / 5-tab bar, the tab's place in it
        _paste(buf, stride, f"tabbar{len(tabs)}_{tabs.index(tab) if tab in tabs else 0}", geom.TABBAR[0], geom.TABBAR[1], pieces)
    else:
        _paste(buf, stride, f"tabbar_{tab}", geom.TABBAR[0], geom.TABBAR[1], pieces)
    hints = "hints" if tab == geom.TAB_MENU else f"hints_{tab}"
    if hints in pieces:
        _paste(buf, stride, hints, ROW_X, geom.HINT_Y - pieces[hints][1] // 2, pieces)
    if tab == geom.TAB_ACH:
        return _ach_tab(buf, stride, view, ach, apieces, pieces, meta)
    if tab == geom.TAB_CTL:
        cp, cm = ctl or ({}, {})
        return _ctl_tab(buf, stride, view, cp, cm)
    if tab in (geom.TAB_SET, geom.TAB_SC):
        sp, sm = sets or ({}, {})
        return _set_tab(buf, stride, view.get("set" if tab == geom.TAB_SET else "sc") or {}, sp, sm)
    return _menu_tab(buf, stride, view, kind, pieces, meta)


def _ctl_tab(buf, stride, view, pieces, meta) -> bytearray:
    """look.ctl_page from the pieces."""
    from . import controls, geom
    v = view.get("ctl") or {}
    if v.get("own"):
        _paste(buf, stride, "ctl_own", geom.PARA_XY[0], geom.PARA_XY[1] + 20, pieces)
        return buf
    cm = meta
    sel = v.get("sel")
    if v.get("page") == "extra":
        _ctl_extra(buf, stride, v, pieces, cm)
        _paste(buf, stride, f"ctl_h_{v.get('help') or 'pick'}", HELP_X, geom.CTL_HELP_Y, pieces)
        _paste(buf, stride, f"ctl_reset_{int(sel == 'reset')}", ROW_X, geom.CTL_RESET_Y, pieces)
        return buf
    _paste(buf, stride, f"ctl_scope_{v.get('scope', 'game')}_{int(sel == 'scope')}", ROW_X, geom.CTL_SCOPE_Y, pieces)
    at = cm.get("at", (0, 0))
    _paste(buf, stride, "ctl_dev", at[0], at[1], pieces)
    labels = cm.get("labels", [])
    for n, (x, y, side) in (cm.get("anchors") or {}).items():
        label, state = controls.chip_state(v, n)
        name = "ctl_c_0_q" if state == "q" else (f"ctl_c_{labels.index(label)}_{state}" if label in labels else "")
        if name in pieces:
            w, h = pieces[name][0], pieces[name][1]
            _paste(buf, stride, name, x if side == "l" else x - w, y - h // 2, pieces)
    if v.get("extras") and "ctl_more" in pieces:
        w, h = pieces["ctl_more"][0], pieces["ctl_more"][1]
        _paste(buf, stride, "ctl_more", geom.CTL_MORE_AT[0] - w, geom.CTL_MORE_AT[1] - h // 2, pieces)
    _paste(buf, stride, f"ctl_h_{v.get('help') or 'pick'}", HELP_X, geom.CTL_HELP_Y, pieces)
    _paste(buf, stride, f"ctl_reset_{int(sel == 'reset')}", ROW_X, geom.CTL_RESET_Y, pieces)
    return buf


def _ctl_extra(buf, stride, v, pieces, cm) -> None:
    """look.ctl_extra from the pieces."""
    from . import controls, geom
    sel, rows = v.get("sel"), v.get("hold_rows") or []
    toggles = v.get("toggle_rows") or []
    if rows or toggles:
        _paste(buf, stride, "ctl_xhead" if rows else "ctl_xgame", ROW_X, geom.CTL_EXTRA_HEAD_Y, pieces)
    y = geom.CTL_EXTRA_TOP
    mid_off = CTL_ROW_PITCH // 2 - 2               # the Controls tab keeps 38 px rows (look.ctl_extra)
    labels = cm.get("labels", [])
    game = v.get("hold_game")
    chip_x = v.get("hold_x") or (cm.get("hold_x") or {}).get(game) or geom.ctl_hold_at(game)[0]   # (Text size's place, drawn by CartShelf)
    for key, *_ in rows:
        _paste(buf, stride, f"ctl_hb_{key}_{int(sel == 'hold:' + key)}", ROW_X, y, pieces)
        if f"ctl_hw_{key}" in pieces:
            _paste(buf, stride, f"ctl_hw_{key}", ROW_X, y + mid_off - pieces[f"ctl_hw_{key}"][1] // 2, pieces)
        label, state = controls.hold_state(v, key)
        name = "ctl_c_0_q" if state == "q" else (f"ctl_c_{labels.index(label)}_{state}" if label in labels else "")
        if name in pieces:
            _paste(buf, stride, name, ROW_X + chip_x, y + mid_off - pieces[name][1] // 2, pieces)
        y += geom.CTL_EXTRA_PITCH
    for key, *_ in toggles:
        value, on = int(bool((v.get("toggles") or {}).get(key))), int(sel == "tog:" + key)
        _paste(buf, stride, f"ctl_tg_{key}_{value}_{on}", ROW_X, y, pieces)
        y += geom.CTL_EXTRA_PITCH
    if v.get("speed") is not None:
        _paste(buf, stride, f"ctl_sp_{v.get('speed_kind', 'gptk')}_{int(v['speed'])}_{int(sel == 'speed')}", ROW_X, y, pieces)


def ach_status(ach) -> str:
    """Which line the Achievements tab shows without a grid (ACH_WORDS)."""
    ach = ach or {}
    status = ach.get("status") or ""
    if status in ACH_WORDS:
        return status
    return "loading" if ach.get("source") == "ra" else "none"     # (opening the tab always sets a status: AchState.opened)


def ach_top_row(asel: int, n: int) -> int:
    """The first grid row on screen: the chosen badge's row stays in the 3 shown."""
    from . import geom
    last = max(0, (n - 1) // geom.COLS - geom.VISIBLE_ROWS + 1)
    return max(0, min(asel // geom.COLS - 1, last))


def _ach_tab(buf, stride, view, ach, ap, pieces, meta) -> bytearray:
    from . import geom, screen
    items = (ach or {}).get("items") or []
    if not items:
        name = "ach_words" if (ach or {}).get("words") and "ach_words" in pieces else f"ach_{ach_status(ach)}"
        _paste(buf, stride, name, geom.PARA_XY[0], geom.PARA_XY[1] + 20, pieces)
        return buf
    earned = sum(1 for a in items if a.get("earned"))
    bx, by, bw, bh = geom.BAR
    screen.fill(buf, stride, bx, by, bw, bh, tuple(meta.get("track", (60, 62, 72))))
    fill = max(bh, bw * earned // len(items)) if earned else 0
    if fill:
        screen.fill(buf, stride, bx, by, min(fill, bw), bh, tuple(meta.get("blue", (80, 120, 200))))
    _words_left(buf, stride, f"{earned} / {len(items)}", bx + bw + 10, geom.SUMMARY_Y, "on", pieces, meta)
    ap = ap or {}
    if ach.get("source") == "port":
        if "a_note" in ap:
            w, h, _ = ap["a_note"]
            _paste(buf, stride, "a_note", geom.NOTE_RIGHT - w, geom.SUMMARY_Y - h // 2, ap)
    elif ach.get("updated"):
        _words_right(buf, stride, ach["updated"], geom.NOTE_RIGHT, geom.SUMMARY_Y, "off", pieces, meta)
    asel = max(0, min(view.get("asel", 0), len(items) - 1))
    top = ach_top_row(asel, len(items))
    plate = tuple(meta.get("plate", (26, 26, 32)))
    cream = tuple(meta.get("cream", (240, 232, 214)))
    side = geom.BADGE + 14
    for i, a in enumerate(items):
        row, col = divmod(i, geom.COLS)
        if not top <= row < top + geom.VISIBLE_ROWS:
            continue
        x, y = geom.GRID_X + col * geom.CELL, geom.GRID_Y + (row - top) * geom.CELL
        name = f"a_badge_{i}_{int(bool(a.get('earned')))}"
        if name in ap:
            _paste(buf, stride, name, x, y, ap)
        else:                                            # still being drawn: the plate shows where it goes
            screen.fill(buf, stride, x + 4, y + 4, side - 8, side - 8, plate)
        if i == asel:                                    # the chosen one: a cream ring round its plate
            for rx, ry, rw, rh in ((x + 1, y + 1, side - 2, 2), (x + 1, y + side - 3, side - 2, 2),
                                   (x + 1, y + 1, 2, side - 2), (x + side - 3, y + 1, 2, side - 2)):
                screen.fill(buf, stride, rx, ry, rw, rh, cream)
    cx, cy0, cw, ch = geom.CARD
    if f"a_card_{asel}" in ap:
        _paste(buf, stride, f"a_card_{asel}", cx, cy0, ap)
        a = items[asel]
        line = ("Earned " + (a.get("date") or "")) if a.get("earned") else "Locked"
        _words_left(buf, stride, line, cx + 14, cy0 + ch - 18, "off", pieces, meta)
    return buf


# -- Settings and Shortcuts (owner 2026-12-18) ----------------------------------------------------------------------------------------

def set_words_for(settings: dict) -> dict:
    """What a set kit is drawn for (its meta "words"): the rows' labels, values and help at both levels, the shortcut rows."""
    from .. import drastic_keys, emu_rows, shortcuts
    from . import menu
    rows = list(settings.get("rows") or [])
    for r in settings.get("sys_rows") or []:
        if r[1] not in {x[1] for x in rows}:
            rows.append(r)
    return {"short": settings.get("short", ""), "rows": [[r[0], r[1], r[3]] for r in rows],
            "values": emu_rows.all_words(rows, settings.get("short", "")), "sc": bool(settings.get("ra") or settings.get("ds")),
            "sc_rows": [[k, label] for k, label, _ in (drastic_keys.ROWS if settings.get("ds") else shortcuts.ROWS)],
            "help": dict(menu.SET_HELP)}


def set_name(settings: dict, look: str) -> str:
    import hashlib
    raw = json.dumps([set_words_for(settings), look, KIT_VERSION], sort_keys=True).encode()
    return SET_KIT % hashlib.sha1(raw).hexdigest()[:12]


def draw_set_pieces(settings: dict, panel=None) -> tuple:
    """Every piece the Settings / Shortcuts tabs paste (look.set_page / sc_page draw the same surfaces), and where (meta)."""
    from .. import menu_look as ml, shortcuts
    from . import look
    words = set_words_for(settings)
    out = {}
    labels = ["Change for"] + [r[0] for r in words["rows"]]
    sc_labels = ["Change for"] + [label for _, label in words["sc_rows"]] + ["Reset to default"]
    for i, label in enumerate(labels):
        for on in (0, 1):
            out[f"r_{i}_{on}"] = _see(look.set_row(label, i, bool(on)))      # (only the row's own pixels: the kit's size)
    if words["sc"]:
        for i, label in enumerate(sc_labels):
            for on in (0, 1):
                out[f"q_{i}_{on}"] = _see(look.set_row(label, i, bool(on)))
    pill = {}
    for i in range(max(len(labels), len(sc_labels))):
        out[f"cap_l_{i}"], out[f"cap_r_{i}"] = _see(look.set_cap(i, "l")), _see(look.set_cap(i, "r"))
        pill[str(i)] = list(ml.colour(i))
    for n, w in enumerate(words["values"]):
        out[f"w_off_{n}"] = _see(look.set_words(w, "off"))
        out[f"w_ink_{n}"] = _see(look.set_words(look.ink_words(w), "ink"))
    out["dot"] = _see(look.set_dot())
    chips = []
    if words["sc"]:
        chips = ["MENU", "None"] + list(dict.fromkeys(shortcuts.BUTTONS.values()))
        chips += [look.sc_button_words(p) for p in shortcuts.PAIRS]
        for n, w in enumerate(chips):
            for st in ("n", "r"):
                out[f"chip_{n}_{st}"] = _see(look.sc_chip(w, st))
        out["chip_wait"] = _see(look.sc_chip("", "w"))
        out["plus"] = _see(look.sc_plus())
    helps = dict(words["help"])
    from .menu import row_help
    for label, key, help_text in words["rows"]:
        helps["row_" + key] = row_help(help_text)
    for key, w in helps.items():
        if w:
            out["h_" + key] = _see(look.set_help(w))
    meta = {"words": words, "values": words["values"], "chips": chips, "pill": pill, "labels": labels}
    return out, meta


def _set_tab(buf, stride, v, pieces, meta) -> bytearray:
    """look.set_page / sc_page from the pieces: the rows (scrolled), each one's value or MENU + its button, the help line."""
    from . import geom, screen
    from .menu import sc_button_words
    rows, sel, top = v.get("rows", []), v.get("sel", 0), v.get("top", 0)
    sc = any("btns" in r for r in rows)
    values, chips, labels = meta.get("values", []), meta.get("chips", []), meta.get("labels", [])
    right = geom.SET_ROW_X + geom.SET_ROW_W
    shown = 0
    for pos, i in enumerate(range(top, min(len(rows), top + geom.SET_ROWS))):
        r, y = rows[i], ROW_TOP + pos * ROW_PITCH - ROW_PITCH // 2 + 2
        cy, chosen = y + ROW_PITCH // 2 - 2, i == sel
        if sc:
            name = f"q_{i}_{int(chosen)}"
        else:                                    # (a system-level row the game level hasn't: its label's place in the kit)
            name = f"r_{labels.index(r['label']) if r['label'] in labels else i}_{int(chosen)}"
        _paste(buf, stride, name, geom.SET_ROW_X, y, pieces)
        shown += 1
        if r.get("dot"):
            _paste(buf, stride, "dot", geom.SET_ROW_X + 6, y + ROW_PITCH // 2 - 6, pieces)
        if "btns" in r:
            w = sc_button_words(r["btns"])
            st = "w" if r.get("wait") else "r" if r.get("changed") else "n"
            b = "chip_wait" if st == "w" else (f"chip_{chips.index(w)}_{st}" if w in chips else "")
            x = right
            for part in (b, "plus", f"chip_{chips.index('MENU')}_n" if "MENU" in chips else ""):
                if part in pieces:
                    pw, ph, _ = pieces[part]
                    x -= pw
                    put(buf, stride, x, cy - ph // 2, pieces[part])
                    x -= 6
            continue
        words = r.get("words", "")
        if words not in values:
            continue
        n = values.index(words)
        if not chosen:
            pw, ph, _ = pieces[f"w_off_{n}"]
            put(buf, stride, right - pw, cy - ph // 2, pieces[f"w_off_{n}"])
            continue
        tw, th, _ = pieces[f"w_ink_{n}"]
        w = tw + 28
        colour = meta.get("pill", {}).get(str(i))
        _paste(buf, stride, f"cap_l_{i}", right - w, cy - 14, pieces)
        if colour:
            screen.fill(buf, stride, right - w + 14, cy - 14, w - 28, 28, tuple(colour))
        _paste(buf, stride, f"cap_r_{i}", right - 14, cy - 14, pieces)
        put(buf, stride, right - w + 14, cy - th // 2, pieces[f"w_ink_{n}"])
    _paste_help(buf, stride, f"h_{v.get('help')}", ROW_TOP + shown * ROW_PITCH - 4, pieces)
    return buf


def _menu_tab(buf, stride, view, kind, pieces, meta) -> bytearray:
    from . import screen
    kind = "retroarch" if kind == "retroarch" else "other"
    top, pitch, x = meta.get("top", ROW_TOP), meta.get("pitch", ROW_PITCH), meta.get("x", ROW_X)
    bx, by, bw, bh = meta.get("bar", [ROW_W - 204, 15, 140, 4])
    cy = meta.get("text_cy", 17)
    rows, sel = view.get("rows", []), view.get("sel", 0)
    for i, r in enumerate(rows):
        y = top + i * pitch - pitch // 2 + 2
        key, off = r["key"], bool(r.get("off"))
        chosen = i == sel and not off
        if off:
            name = "row_off_load_none" if key == "load" else f"row_off_{key}"
        elif chosen:
            name = f"row_on_{kind}_{key}" + ("" if key != "quit" else "_closing" if view.get("closing") else
                                                   "_again" if view.get("armed") else "")
        else:
            name = f"row_off_{key}"
        _paste(buf, stride, name, x, y, pieces)
        state = "on" if chosen else "off"
        if r.get("kind") == "slider":
            value = max(0, min(100, int(r.get("value", 0))))
            colour = meta.get("fill", {}).get(kind, {}).get(key) if chosen else meta.get("dim")
            filled = bw * value // 100
            if filled and colour:
                screen.fill(buf, stride, x + bx, y + by, filled, bh, tuple(colour))
            _words_right(buf, stride, f"{value}%", x + ROW_W, y + cy, state, pieces, meta)
        elif key == "rewind" and r.get("right"):                          # Rewind while RetroArch runs without it: "Off" (glyphs)
            _words_right(buf, stride, r["right"], x + ROW_W, y + cy, state, pieces, meta)
        elif r.get("kind") == "choice" and r.get("words"):
            if chosen:
                _pill(buf, stride, r["words"], i, x + ROW_W, y + cy, pieces, meta)
            else:
                _words_right(buf, stride, r["words"], x + ROW_W, y + cy, state, pieces, meta)
    if 0 <= sel < len(rows):
        key = rows[sel].get("help_key") or rows[sel]["key"]
        _paste_help(buf, stride, f"help_{'quit_ra' if key == 'quit' and kind == 'retroarch' else key}",
                    top + len(rows) * pitch - 4, pieces)
    return buf
