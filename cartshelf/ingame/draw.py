"""The full in-game menu, drawn with pygame and CartShelf's own menu pieces (menu_look) into fb0 over the frozen game (mock-ups 1 / 2a).

Stage 1 (cold start): the watcher starts this as a child the moment the placeholder is on screen; importing pygame and the fonts takes
~0.8-1.3 s on the SP (proof test), then each change (the cursor, a slider) is drawn again in a few ms. It reads one JSON view per line
on stdin (menu.Menu.view() plus "title" / "info") and answers "drawn <ms>" on stdout after each frame; it ends when stdin closes
(the watcher resumed the game, or died). It never touches the pad or the game's processes.

  python3 -m cartshelf.ingame.draw --page FILE --fb /dev/fb0 --offset N --width 720 --height 480 --stride 2880 --yv 960
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from .geom import TITLE_W, TITLE_X  # noqa: E402,F401 - (kit.draw_header and the tests read them here too)
INFO_Y = 76


def _surface_from(page: bytes, width: int, height: int, stride: int):
    import pygame
    from . import screen
    data = screen.backdrop(page, stride, width, height)
    if stride != width * 4:
        data = b"".join(bytes(data[y * stride:y * stride + width * 4]) for y in range(height))
    data = bytearray(data)
    data[3::4] = bytes([255]) * (len(data) // 4)   # opaque: fb0's 4th byte is padding (0 on the game's side), and a see-through
    #                                              piece blitted over alpha 0 came out black (the clock and battery, 2026-12-03)
    try:
        return pygame.image.frombuffer(bytes(data), (width, height), "BGRA").copy()
    except ValueError:
        rgba = bytearray(data)
        rgba[0::4], rgba[2::4] = rgba[2::4], rgba[0::4]
        return pygame.image.frombuffer(bytes(rgba), (width, height), "RGBA").copy()


def compose(base, view: dict):
    """The full menu over `base` (the dimmed game + panel), as mock-up 2a, with stage 3's tabs (Menu | Achievements):
    the cold-start fallback, and the tests' reference for the watcher's pasted menu (kit.compose)."""
    import pygame
    from .. import logo, menu_look as ml
    from ..art import ellipsize, font, text
    from . import geom, look, screen
    c = base.copy()
    c.blit(logo.draw(geom.LOGO_SCALE), geom.LOGO_XY)
    title = ellipsize(view.get("title") or "", font(geom.TITLE_SIZE), TITLE_W)
    t = text(geom.TITLE_SIZE, title, ml.CREAM)
    c.blit(t, (TITLE_X, geom.TITLE_CY - t.get_height() // 2))
    tab = view.get("tab", geom.TAB_MENU)
    tabs = list(view.get("tabs") or range(len(geom.TABS)))
    if tabs == list(range(len(geom.TABS))):
        c.blit(look.tab_bar(tab), geom.TABBAR)
    else:                                       # Settings / Shortcuts too (2026-12-18)
        c.blit(look.tab_bar(tabs.index(tab) if tab in tabs else 0, [geom.ALL_TABS[t] for t in tabs]), geom.TABBAR)
    if tab == geom.TAB_ACH:
        _ach_tab(c, view)
    elif tab == geom.TAB_CTL:
        look.ctl_page(c, view)
    elif tab == geom.TAB_SET:
        look.set_page(c, view)
    elif tab == geom.TAB_SC:
        look.sc_page(c, view)
    else:
        _menu_tab(c, view)
    hs = look.hints(look.HINTS.get(tab, look.HINTS[geom.TAB_MENU]))
    c.blit(hs, (24, geom.HINT_Y - hs.get_height() // 2))
    look.status(c, view.get("status") or {})                    # the clock and battery (owner's pick A)
    tag = text(15, "Game paused", ml.CREAM)
    box = pygame.Rect(c.get_width() - tag.get_width() - 38, geom.TAG_TOP, tag.get_width() + 20, 28)
    pygame.draw.rect(c, screen.PANEL, box, border_radius=14)
    c.blit(tag, (box.x + 10, box.centery - tag.get_height() // 2))
    return c


def _help(c, words: str, y: int) -> None:
    from .. import menu_look as ml
    from ..art import font, text
    from . import screen
    from . import kit
    lines = ml.wrap(words, font(15), screen.PANEL_W - 70)
    y = kit.help_y(y, len(lines))
    for j, ln in enumerate(lines):
        c.blit(text(15, ln, ml.GREY), (44, y + j * 18))


def _menu_tab(c, view: dict) -> None:
    from .. import menu_look as ml
    from ..menus import Item
    from . import kit, screen
    rows = view.get("rows", [])
    sel = view.get("sel", 0)
    x, width, top, pitch = 24, screen.PANEL_W - 48, kit.ROW_TOP, kit.ROW_PITCH
    for i, r in enumerate(rows):
        off = bool(r.get("off"))
        kind = r.get("kind") if r.get("kind") in ("slider", "choice") else "action"
        if kind == "choice":
            item = Item(r["label"], "choice", options=[(r.get("value"), r.get("words", ""))], value=r.get("value"),
                        help=r.get("help", ""))
        else:
            item = Item(r["label"], kind, value=r.get("value", 0), right=r.get("right", ""), help=r.get("help", ""),
                        off=(lambda: True) if off else None)
        if r.get("kind") == "slider" and r.get("key") == "brightness":
            item.lo = 0
        c.blit(ml._row(item, i, i == sel and not off, width, h=pitch), (x, top + i * pitch - pitch // 2 + 2))
    if 0 <= sel < len(rows) and rows[sel].get("help"):
        _help(c, rows[sel]["help"], top + len(rows) * pitch - 4)


def _ach_tab(c, view: dict) -> None:
    import pygame
    from .. import menu_look as ml, ra_look
    from ..art import font
    from . import geom, kit, look
    ach = view.get("ach") or {}
    items = ach.get("items") or []
    if not items:
        words = ach.get("words") or kit.ACH_WORDS[kit.ach_status(ach)]
        c.blit(look.paragraph(str(words), kit.ACH_LINES), (geom.PARA_XY[0], geom.PARA_XY[1] + 20))
        return
    earned = sum(1 for a in items if a.get("earned"))
    bx, by, bw, bh = geom.BAR
    pygame.draw.rect(c, ra_look.TRACK, (bx, by, bw, bh))
    if earned:
        pygame.draw.rect(c, ra_look.BLUE, (bx, by, min(bw, max(bh, bw * earned // len(items))), bh))
    f18 = font(18)
    t = f18.render(f"{earned} / {len(items)}", True, ml.CREAM)
    c.blit(t, (bx + bw + 10, geom.SUMMARY_Y - t.get_height() // 2))
    if ach.get("source") == "port" and ach.get("note"):
        n = look.note(ach["note"])
        c.blit(n, (geom.NOTE_RIGHT - n.get_width(), geom.SUMMARY_Y - n.get_height() // 2))
    elif ach.get("updated"):
        n = f18.render(ach["updated"], True, ml.DIM)
        c.blit(n, (geom.NOTE_RIGHT - n.get_width(), geom.SUMMARY_Y - n.get_height() // 2))
    asel = max(0, min(view.get("asel", 0), len(items) - 1))
    top = kit.ach_top_row(asel, len(items))
    side = geom.BADGE + 14
    for i, a in enumerate(items):
        row, col = divmod(i, geom.COLS)
        if not top <= row < top + geom.VISIBLE_ROWS:
            continue
        x, y = geom.GRID_X + col * geom.CELL, geom.GRID_Y + (row - top) * geom.CELL
        c.blit(look.badge(a, ach.get("source", ""), bool(a.get("earned"))), (x, y))
        if i == asel:
            for r in ((x + 1, y + 1, side - 2, 2), (x + 1, y + side - 3, side - 2, 2), (x + 1, y + 1, 2, side - 2),
                      (x + side - 3, y + 1, 2, side - 2)):
                pygame.draw.rect(c, ml.CREAM, r)
    cx, cy0, cw, ch = geom.CARD
    a = items[asel]
    c.blit(look.card(a, ach.get("source", "")), (cx, cy0))
    line = ("Earned " + (a.get("date") or "")) if a.get("earned") else "Locked"
    lt = f18.render(line, True, ml.DIM)
    c.blit(lt, (cx + 14, cy0 + ch - 18 - lt.get_height() // 2))


def bgrx(surface) -> bytes:
    import pygame
    try:
        return pygame.image.tostring(surface, "BGRA")
    except ValueError:
        rgba = bytearray(pygame.image.tostring(surface, "RGBA"))
        rgba[0::4], rgba[2::4] = rgba[2::4], rgba[0::4]
        return bytes(rgba)


def ach_kit(game_json: str, out: str, stdout=None) -> int:
    """The achievements' pieces for the list in game.json, into `out` (kit.draw_ach_pieces); says "kit-ready" when done."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    import pygame
    from .. import art, menu_look
    from . import kit
    pygame.font.init()
    art.reset_fonts()
    menu_look.clear()
    with open(game_json, encoding="utf-8") as f:
        ach = (json.load(f) or {}).get("ach") or {}
    kit.use_text(ach.get("text"))                       # CartShelf's Text size (2026-12-18)
    kit.SEE[0] = bool(ach.get("themed"))                # the themed look: see-through pieces (blend.py)
    kit.write(out, kit.draw_ach_pieces(ach), {"hash": kit.ach_hash(ach)})
    print("kit-ready", file=stdout or sys.stdout, flush=True)
    return 0


def main(argv=None, stdin=None, stdout=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--achkit"]:
        return ach_kit(argv[1], argv[2], stdout)
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", required=True)
    ap.add_argument("--fb", default="/dev/fb0")
    ap.add_argument("--offset", type=int, required=True)
    ap.add_argument("--width", type=int, default=720)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--stride", type=int, default=2880)
    ap.add_argument("--yv", type=int, default=960)
    a = ap.parse_args(argv)
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    t0 = time.monotonic()
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    import pygame
    from .. import art, menu_look
    pygame.font.init()
    art.reset_fonts()
    menu_look.clear()
    from . import screen
    with open(a.page, "rb") as f:
        page = f.read()
    base = _surface_from(page, a.width, a.height, a.stride)
    info = {"xres": a.width, "yres": a.height, "xv": a.width, "yv": a.yv, "xo": 0, "yo": 0, "bpp": 32, "stride": a.stride}
    fb = screen.Screen(a.fb, info=info)
    print(f"ready {1000 * (time.monotonic() - t0):.0f}", file=stdout, flush=True)
    try:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            t1 = time.monotonic()
            view = json.loads(line)
            from . import kit
            kit.use_text(view.get("text"))       # CartShelf's Text size (2026-12-18)
            data = bgrx(compose(base, view))
            if a.stride == a.width * 4:
                fb.write(a.offset, data)
            else:
                row = a.width * 4
                for y in range(a.height):
                    fb.write(a.offset + y * a.stride, data[y * row:(y + 1) * row])
            print(f"drawn {1000 * (time.monotonic() - t1):.0f}", file=stdout, flush=True)
    finally:
        fb.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
