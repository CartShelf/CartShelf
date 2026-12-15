"""Move to trash: its row, its confirm page and the Trash pages (owner: "Yes, as drawn", 2026-11-23). The files are
romdelete.py's. Handheld and phone: CartShelf's trash; PC: Windows' Recycle Bin. A confirm page opens on Cancel, and doing it
takes the button (or a finger / the mouse) held for HOLD seconds; a short press never does anything.

Nothing but the files moves: artwork, saves, states and the theme stay, and so do Favorites, folders, play time ... (a game
that isn't there is simply not shown), so a game that is put back is just as it was.
"""
from __future__ import annotations

import logging
import threading
import time

import pygame

from . import menu_look as ml
from . import bin_drop, pointer, romdelete
from .art import ellipsize, font, text
from .info_page import fmt_size
from .scale import px as P

log = logging.getLogger(__name__)

HOLD = 1.5                # seconds
LOOK = 0.1                # a plan that takes longer shows "Looking..." (200 .cue games: about a second on a PC)
LISTED = 4                # files shown at once; up / down scrolls
ROWS = 6                  # games a Trash page shows
# Builds it is switched on for: the PC first (owner, 2026-11-23); the SP ("lite") since its real move on its card passed
# (tools/dev/sp_trash_check.py, 10/10, 2026-12-05). Android stays off until its real check (its touch pages, a TV remote, a move
# on a phone and a card)
ON = ("pc", "lite")
# Builds with the trash but no "Move to trash..." row on a game's menu or hold sheet: the SP (owner's pick A, 2026-12-05: "Trash via
# Storage only", its game menu stays at 7 rows). There a game goes to the trash from Storage > Free up space; the Trash pages as elsewhere.
NO_GAME_ROW = ("lite",)
RED, GREY, DIM, BOX, GROUND = (222, 84, 74), (172, 172, 180), (150, 150, 158), (30, 30, 38), (18, 18, 24)


# -- where it is on ------------------------------------------------------------------------------------------------------

def _build(app) -> str:
    from .profiles import PROFILES
    return getattr(PROFILES.get(getattr(app.cfg, "profile", "")), "build", "lite")


def uses_trash(app) -> bool:
    """CartShelf's own trash (handheld, phone), not Windows' Recycle Bin."""
    return _build(app) != "pc"


def enabled(app) -> bool:
    build = _build(app)
    if build not in ON:
        return False
    if build == "android":
        from .android import storage
        return storage.has_all_files()               # without it Android lets no app move the files
    return True


def roots(app) -> list:
    out = [str(app.cfg.roms_dir)]
    if _build(app) == "android":
        from .android import storage
        out += [str(r) for r in storage.card_roms(main=app.cfg.roms_dir)]
    return out


def row(app, game) -> list:
    """This game's last row, or none: not on a custom folder's shelf (that page is full), not in a locked kiosk, not on the SP
    (NO_GAME_ROW: Free up space there)."""
    from .menus import Item
    shelf = app.shelf if app.mode == "shelf" else None
    if not enabled(app) or _build(app) in NO_GAME_ROW or not romdelete.offered(game) or not app.kiosk.allows("hide_game") \
            or (shelf is not None and shelf.id.startswith("folder-")):
        return []
    name, where = ("Move to trash...", "CartShelf's trash") if uses_trash(app) else \
        ("Move to Recycle Bin...", "Windows' Recycle Bin")
    return [Item(name, action=lambda: ask_move(app, game),
                 help=f"Takes this game out of your ROMs folder, to {where}. Asks first.")]


# -- the confirm page ----------------------------------------------------------------------------------------------------


def _log_name() -> str:
    import cartshelf
    return cartshelf.LOG_NAME

class Confirm:
    """What an App page shows and does: draw(c), action(a) and update(app, now). `do()` returns the words for a toast, or
    raises romdelete.Refused (shown on the page; nothing else happens)."""

    def __init__(self, title: str, red: str, do, button: str, path: str = "", files=(), total: str = "", lines=()):
        self.title, self.red, self.do, self.button = title, red, do, button
        self.path, self.files, self.total, self.lines = path, list(files), total, list(lines)
        self.sel = 0                    # 0 = Cancel (always first), 1 = do it
        self.top = 0
        self.since = None               # when the hold began
        self.part = 0.0                 # how far it is (0..1)
        self.error = ""
        self.rect = pygame.Rect(0, 0, 0, 0)     # the button's place (a finger / the mouse holds it)
        self.done = None                # the toast's words once it was done
        self.ahead = None               # called every frame of the hold (bin_drop.ahead)
        self.back = None                # once done: the page to show (Free up space comes back), else none

    # -- buttons

    def action(self, a: str):
        if self.error:
            return "close" if a in ("a", "b", "start") else "stay"
        if a in ("left", "right"):
            self.sel = 1 - self.sel
            self._let_go()
        elif a in ("up", "down"):
            self.top = max(0, min(max(0, len(self.files) - LISTED), self.top + (1 if a == "down" else -1)))
        elif a == "a":
            if self.sel == 0:
                return "close"
            self.since, self.part = time.monotonic(), 0.0
        elif a in ("b", "start"):
            return "close"
        return "stay"

    def _let_go(self) -> None:
        self.since, self.part = None, 0.0

    def update(self, app, now: float) -> bool:
        """Every frame. True = draw again. The button must stay held, all the time, on THIS page's button."""
        if self.error or self.done is not None:
            return False
        press = getattr(app.pointer, "down", None) if getattr(app, "pointer", None) is not None else None
        on_button = press is not None and press.get("button") in (1, None) and not press.get("moved") \
            and press.get("pos") is not None and self.rect.collidepoint(press["pos"])
        if on_button:
            press["long"] = True             # this hold is ours: not a finger's long-press (= START), nor a click after
            if self.since is None:
                self.sel, self.since = 1, now
        held = on_button or (self.sel == 1 and app.input.is_down("a"))
        if self.since is None:
            return False
        if not held:
            self._let_go()
            return True
        self.part = min(1.0, (now - self.since) / HOLD)
        if self.part < 1.0:
            if self.ahead is not None:
                self.ahead()
            return True
        self._let_go()
        why = romdelete.busy(app)
        if why:
            self.error = why + "."
            return True
        try:
            self.done = self.do()
        except romdelete.Refused as exc:
            self.error = f"{exc}."
        except Exception:  # noqa: BLE001 - say so, never stop CartShelf
            log.exception("trash")
            self.error = f"Something went wrong (see {_log_name()})."
        return True

    # -- look

    def draw(self, c) -> None:
        pointer._hits.clear()                        # only this page's places (a page is drawn once, then copied)
        pointer._shown.clear()
        w, h = c.get_size()
        c.fill(GROUND)
        pygame.draw.rect(c, RED, (0, 0, w, P(6)))
        pointer.hit((0, 0, w, h), "panel")
        x, wide = P(40), w - P(80)
        y = self._lines(c, self.title, P(24), ml.CREAM, x, P(24), wide, 2)
        y = self._lines(c, self.red, P(19), RED, x, y + P(4), wide, 2)
        if self.path:
            y = self._lines(c, self.path, P(14), GREY, x, y + P(2), wide, 2)
        if self.files:
            y = self._files(c, x, y + P(6), wide)
        for words in self.lines:
            y = self._lines(c, words, P(15), ml.CREAM if words is self.lines[0] else GREY, x, y + P(2), wide, 2)
        if self.error:
            self._lines(c, self.error, P(17), RED, x, h - P(112), wide, 2)
            ml.hints(c, [("B", "Back")])
            self.rect = pygame.Rect(0, 0, 0, 0)
            return
        bw, bh, by = P(200), P(34), h - P(90)
        self._button(c, pygame.Rect(x, by, bw, bh), "Cancel", self.sel == 0, 0.0, ml.CREAM)
        pointer.hit((x, by, bw, bh), "hint", "B")
        words = f"{self.button}: hold A"
        wide_b = max(bw, text(P(15), words, RED).get_width() + P(40))
        self.rect = pygame.Rect(x + bw + P(20), by, wide_b, bh)
        self._button(c, self.rect, words, self.sel == 1, self.part, RED)
        ml.hints(c, [("B", "Cancel")] + ([("A", "Hold")] if self.sel == 1 else [("A", "Cancel")]))

    @staticmethod
    def _lines(c, words, size, colour, x, y, wide, most) -> int:
        for ln in ml.wrap(words, font(size), wide, most):
            s = text(size, ellipsize(ln, font(size), wide), colour)
            c.blit(s, (x, y))
            y += s.get_height() + P(3)
        return y

    def _files(self, c, x, y, wide) -> int:
        shown = self.files[self.top:self.top + LISTED]
        line = P(21)
        box = pygame.Rect(x, y, wide, P(14) + line * (len(shown) + 1))
        pygame.draw.rect(c, BOX, box, border_radius=P(8))
        yy = y + P(7)
        for name, size in shown:
            s = text(P(14), size, GREY)
            c.blit(text(P(14), ellipsize(name, font(P(14)), wide - s.get_width() - P(50)), ml.CREAM), (x + P(14), yy))
            c.blit(s, (box.right - P(14) - s.get_width(), yy))
            yy += line
        more = len(self.files) - LISTED
        total = self.total + (f"   (up / down: all {len(self.files)})" if more > 0 else "")
        c.blit(text(P(13), total, GREY), (x + P(14), yy))
        return box.bottom + P(4)

    @staticmethod
    def _button(c, rect, words, chosen, part, colour) -> None:
        pygame.draw.rect(c, ml.CREAM if chosen else (46, 46, 56), rect, border_radius=P(8))
        if part > 0:
            fill = rect.copy()
            fill.w = max(1, int(rect.w * part))
            pygame.draw.rect(c, RED, fill, border_radius=P(8))
        ink = ml.INK if chosen and (colour == ml.CREAM or part > 0) else ((150, 34, 28) if chosen else colour)
        s = text(P(15), words, ink)
        c.blit(s, (rect.centerx - s.get_width() // 2, rect.centery - s.get_height() // 2))


def show(app, page: Confirm) -> None:
    """Open a confirm page (App.open_page); App.update feeds page.update while it's up."""
    def action(a):
        return page.action(a)
    app.open_page(page.draw, action)
    app.page["update"] = lambda now: _tick(app, page, now)


def _tick(app, page: Confirm, now: float) -> bool:
    again = page.update(app, now)
    if page.done is not None:
        app.page = None
        app.menu = None
        if page.back is not None:
            try:
                app.menu = page.back()
            except Exception:  # noqa: BLE001 - the move is done; a page that can't come back is only closed
                log.exception("trash: page after")
        app.renderer._backdrop = None
        app.notify(page.done, 4)
        page.done = None
    return again


# -- moving a game -------------------------------------------------------------------------------------------------------

def _others(app, game) -> list:
    return [g.path for games in app.library.values() for g in games if g is not game and not hasattr(g, "uri")]


def _forget(app, game) -> None:
    """The game is off the shelves now (and not in next time's quick start)."""
    from . import library_cache
    for games in app.library.values():
        games[:] = [g for g in games if g.key != game.key]
    library_cache.save(library_cache.path_for(app.cfg.data_dir), app.library, app.cfg.roms_dir, app.cfg.labels_dir)
    app.renderer.art.forget(game.key)
    app.renderer._warmed.clear()
    app.build_shelves()
    if app.mode == "shelf" and (app.shelf is None or not app.shelf.games):
        app.mode = "home"


def ask_move(app, game, back=None) -> None:
    """Looks which files it would be (on its own thread: that only reads) and opens the confirm page."""
    why = romdelete.busy(app)
    if why:
        app.notify(why, 5)
        return
    where, others, got = roots(app), _others(app, game), []

    def look():
        try:
            got.append(romdelete.plan(game.path, where, others))
        except romdelete.Refused as exc:
            got.append(exc)
        except Exception:  # noqa: BLE001 - say so, never stop CartShelf
            log.exception("trash")
            got.append(romdelete.Refused(f"Something went wrong (see {_log_name()})"))

    thread = threading.Thread(target=look, name="trash-look", daemon=True)
    thread.start()
    thread.join(LOOK)

    def ready(now=0.0) -> bool:
        if not got:
            return False
        page, app.page = app.page, None             # the Looking page (left = never called again, so nothing opens)
        if page is not None:
            app.menu = page["back"]
            app.renderer._backdrop = None
        if isinstance(got[0], romdelete.Refused):
            app.notify(str(got[0]), 5)
        else:
            _confirm_move(app, game, got[0], back)
        return False

    if got:
        ready()
        return

    def draw(c):
        pointer._hits.clear()
        pointer._shown.clear()
        c.fill(GROUND)
        w, h = c.get_size()
        pointer.hit((0, 0, w, h), "panel")
        pygame.draw.rect(c, RED, (0, 0, w, P(6)))             # the red line and the name, as on the page it turns into
        Confirm._lines(c, _move_title(app, game), P(24), ml.CREAM, P(40), P(24), w - P(80), 2)
        s = text(P(20), "Looking which files belong to it...", ml.CREAM)
        c.blit(s, ((w - s.get_width()) // 2, h // 2 - s.get_height()))
        ml.hints(c, [("B", "Cancel")])
    app.open_page(draw, lambda a: "close" if a in ("b", "start") else "stay")
    app.page["update"] = ready


def _move_title(app, game) -> str:
    return f"Move {game.title} to {'the trash' if uses_trash(app) else 'the Recycle Bin'}?"


def _confirm_move(app, game, plan, back=None) -> None:
    trash = uses_trash(app)
    where = "the trash" if trash else "the Recycle Bin"
    size = fmt_size(plan.size)
    n = len(plan.files)

    def do():
        if trash:
            romdelete.to_trash(plan, game.title, game.system.id, game.key)
        else:
            romdelete.recycle(plan)
        m = bin_drop.before(app, game)
        _forget(app, game)
        bin_drop.after(app, m)
        return f"{game.title}: in {where}"
    if trash:
        lines = [f"It goes to CartShelf's trash and can be put back. {size} stay used until you empty the trash."]
    else:
        lines = ["It goes to Windows' Recycle Bin. Windows can put it back from there."]
    lines += [f"Not found or left alone: {'; '.join(plan.left)}"] if plan.left else []
    lines.append("Saves, save states and artwork stay.")
    page = Confirm(_move_title(app, game), "This takes the game out of your ROMs folder.", do,
                   "Move to trash" if trash else "Move to Recycle Bin", path=str(game.path),
                   files=[(plan.relative(f).rsplit("/", 1)[-1], fmt_size(f.size)) for f in reversed(plan.files)],
                   total=f"{n} file{'s' if n != 1 else ''}, {size}", lines=lines)
    page.ahead = lambda: bin_drop.ahead(app, game)
    page.back = back
    show(app, page)


# -- the Trash pages -----------------------------------------------------------------------------------------------------

def shelves_row(app) -> list:
    """Games & Library > Shelves: "Trash (3 games, 616 MB)", while there is something in it."""
    from .menus import submenu
    if not enabled(app) or not uses_trash(app) or not app.kiosk.allows("hide_game"):
        return []
    found = romdelete.entries(roots(app))
    if not found:
        return []
    return [submenu(f"Trash ({_count(found)}, {fmt_size(sum(e.size for e in found))})", lambda: trash_menu(app),
                    "Games you moved to the trash: put one back, or empty it.")]


def _count(found) -> str:
    return f"{len(found)} game{'s' if len(found) != 1 else ''}"


def _name(e) -> str:
    from .systems import BY_ID
    if e.problem == "unknown":
        return f"Unknown   ({fmt_size(e.size)})"
    system = BY_ID[e.system].name if e.system in BY_ID else e.system
    return f"{e.title}   ({system + ', ' if system else ''}{fmt_size(e.size)})"


def trash_menu(app, start: int = 0):
    from .menus import Item, Menu, submenu
    found = romdelete.entries(roots(app))
    items = [submenu(_name(e), lambda e=e: entry_menu(app, e), "Put it back, or delete it for good.")
             for e in found[start:start + ROWS - 1]]
    if len(found) > start + ROWS - 1:
        items.append(submenu("More", lambda: trash_menu(app, start + ROWS - 1), "The other games in the trash."))
    if found:
        items.append(Item(f"Empty trash...   ({_count(found)}, {fmt_size(sum(e.size for e in found))})",
                          action=lambda: ask_empty(app), help="Deletes everything in the trash for good. Asks first."))
    return Menu("Trash", items, paragraph=() if items else ("The trash is empty.",))


def entry_menu(app, e):
    from .menus import Item, Menu, info
    n = len(e.items)
    items = []
    if e.problem != "unknown":
        items += [info("Files", lambda: f"{n}, {fmt_size(e.size)}"), info("From", lambda: e.items[-1]["from"]),
                  info("Moved", lambda: time.strftime("%d %b %Y", time.localtime(e.when)).lstrip("0"))]
    if not e.problem:
        items.append(Item("Put it back", action=lambda: restore(app, e), help="Back to where it was in your ROMs folder."))
    else:
        items.append(info("Can't be put back", lambda: "files are missing" if e.problem == "partly" else "no record of it"))
    items.append(Item("Delete for good...", action=lambda: ask_delete(app, e),
                      help=f"Frees {fmt_size(e.size)}. Asks first, hold to confirm."))
    return Menu(e.title if e.problem != "unknown" else "Unknown", items)


def restore(app, e) -> None:
    why = romdelete.busy(app)
    try:
        if why:
            raise romdelete.Refused(why)
        romdelete.put_back(e)
    except romdelete.Refused as exc:
        app.notify(str(exc), 5)
        return
    app.menu = None
    app.notify(f"{e.title}: back in your ROMs folder", 4)
    if app._quiet is None:
        app._start_quiet_scan()                      # it comes back to its shelf


def _delete_page(app, title, red, found, do) -> None:
    size = fmt_size(sum(e.size for e in found))
    show(app, Confirm(title, red, do, "Delete for good", files=[(e.title, fmt_size(e.size)) for e in found],
                      total=f"{_count(found)}, {size}", lines=["Nothing else in your ROMs folder is touched."]))


def ask_delete(app, e) -> None:
    def do():
        freed = romdelete.delete_entry(e)
        return f"{e.title}: deleted for good, {fmt_size(freed)} freed"
    _delete_page(app, f"Delete {e.title} for good?", f"This deletes it, {fmt_size(e.size)}. It can NOT come back.", [e], do)


def ask_empty(app) -> None:
    found = romdelete.entries(roots(app))
    known = [e for e in found if e.problem != "unknown"]

    def do():
        n, freed, left = romdelete.empty(roots(app))
        if left:
            log.warning("trash not emptied completely: %s", "; ".join(left))
        if not n and left:
            raise romdelete.Refused(left[0])
        return f"Trash: {n} game{'s' if n != 1 else ''} deleted, {fmt_size(freed)} freed" + \
            (f", {len(left)} left" if left else "")
    if not known:
        app.notify("CartShelf can't tell what is in the trash, so it isn't emptied", 5)
        return
    _delete_page(app, "Empty the trash?", f"This deletes {_count(known)} for good, {fmt_size(sum(e.size for e in known))}. "
                 + ("They" if len(known) != 1 else "It") + " can NOT come back.", known, do)


def recover(app) -> None:
    """At the start, before the library is read: undo moves a crash or power cut stopped."""
    if not app.cfg.dry_run and uses_trash(app):
        try:
            n = romdelete.recover(roots(app))
        except Exception:  # noqa: BLE001 - never stop a start-up
            log.exception("trash not checked")
            return
        if n:
            log.info("trash: %d stopped moves were undone", n)
