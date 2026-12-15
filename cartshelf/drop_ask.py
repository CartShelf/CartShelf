"""The drop folder's one question (owner, mock-up approved 2026-12-15): "Which system is this game for?"

Shown on the Systems page or a shelf when nothing else is open (never during a game, a launch, a scan or a menu), for a
dropped game drop_sort couldn't tell: its likely systems as buttons, the likeliest chosen (so one A press), and last
"Not a game: leave it there". A moves it at once; B means "ask me later" (drop_sort.SNOOZE_S). A press in the first
moment after it comes up does nothing, so an A meant for the shelf can't answer it by accident.
"""
from __future__ import annotations

import time

import pygame

REST_S = 0.6


def can_ask(app) -> bool:
    if app.menu is not None or getattr(app, "mode", "") not in ("home", "shelf"):
        return False
    if getattr(app, "game_running", False) or getattr(app, "playing", None) is not None or getattr(app, "loading", None):
        return False
    if getattr(app, "switcher", None) is not None or getattr(app, "page", None) is not None or getattr(app, "at_rest", False):
        return False
    for other in ("resume_prompt", "whats_new", "filter_pick", "combo_entry"):   # another pop-up is up (update check, what's new...)
        if getattr(app, other, None) is not None:
            return False
    ok = getattr(app, "_quiet_ok", None)
    return ok() if ok is not None else True


def open_question(app, watcher, pending: dict, count: int):
    from . import rom_sniff
    from .menus import Item, Menu
    rel, maybe = pending["rel"], [s for s in pending.get("maybe", []) if s][:3]

    def pick(sid):
        def go():
            watcher.answer(rel, sid)
            watcher.asking = None
            app.menu = None
        return go
    items = [Item(rom_sniff.name_of(s) + (" (best guess)" if i == 0 else ""), action=pick(s),
                  help=f"Moves it to the {rom_sniff.name_of(s)} shelf.") for i, s in enumerate(maybe)]
    items.append(Item("Not a game: leave it there", action=pick(""), help="It stays in Drop games here, with a note saying why."))
    more = f"1 of {count} games CartShelf couldn't tell." if count > 1 else "CartShelf can't tell which system it's for."
    menu = Menu("Which system is this game for?", items, paragraph=(f"{pending.get('name') or rel} came in over File sharing.", more))
    menu.custom_draw = draw
    menu.drop_rel = rel
    opened = time.monotonic()
    menu.on_press = lambda a: "" if a == "a" and time.monotonic() - opened < REST_S else None
    app.menu = menu
    return menu


def draw(c, menu) -> None:
    from . import menu_look as L
    from .scale import px as Px
    L.header(c, menu.title)
    y = Px(104)
    for words in menu.paragraph:
        for ln in L.wrap(words, L.font(Px(20)), c.get_width() - Px(180), 2):
            t = L.text(Px(20), ln, L.CREAM)
            c.blit(t, ((c.get_width() - t.get_width()) // 2, y))
            y += Px(28)
    y = max(y + Px(34), Px(190))
    for i, item in enumerate(menu.items):
        r = pygame.Rect(0, 0, Px(380), Px(44))
        r.center = (c.get_width() // 2, y + i * Px(54))
        L.ask_button(c, r, item.label, i == menu.sel, False)
        from . import pointer
        pointer.hit(r, "row", i)
    L.help_line(c, menu.items[menu.sel].help)
    L.hints(c, [("B", "Ask later"), ("A", "Move it" if menu.sel < len(menu.items) - 1 else "Leave it")])
