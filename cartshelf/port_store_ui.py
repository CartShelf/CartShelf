"""The port store on the screens (port_store.py has the rules; owner's go 2026-12-14 on mock-ups 1-5).

  - Accounts > "Port store key"                         key_row
  - Games & Library > "Get more ports" (key accepted)   library_row -> open_shelf: a "Get more ports" shelf of the store's
    ports this handheld lacks; A installs, X the game-file steps, B leaves (a download keeps going)
  - This game on a port: Update / Updating / Roll back / Game files rows   game_rows
  - badges: "Download update X?" over the chosen port on the Ports shelf (a blue dot on the others), a download dot or INSTALL / DOWNLOADING on the store shelf, its progress on the cart

Everything here reads plain attributes and the cached store list: nothing per frame touches the network or the disk beyond
port_store's small files, and those only while a store screen is up.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pygame

from . import port_store

log = logging.getLogger(__name__)

STORE_ID = "store"
TITLE = "Get more ports"
BLUE, GREEN, AMBER, WHITE = (52, 132, 232), (64, 178, 102), (240, 170, 60), (255, 255, 255)
HINTS = (("A", "Install"), ("X", "Game files"), ("B", "Back"), ("START", "Menu"))
HINTS_BUSY = (("X", "Game files"), ("Y", "Stop"), ("B", "Back (keeps going)"))


def wanted(app) -> bool:
    """The handheld build (Knulli) only."""
    from .menus import knulli_build
    return knulli_build(app)


def store(app):
    """The app's Store (made on first use)."""
    s = getattr(app, "port_store", None)
    if s is None:
        s = app.port_store = port_store.Store(app.cfg.data_dir, app.cfg.roms_dir)
    return s


def busy(app) -> bool:
    s = getattr(app, "port_store", None)
    return s is not None and s.busy


# -- after a start, and each frame ------------------------------------------------------------------------------------------------

def after_start(app) -> None:
    """The start-up screen is drawn: the quiet look at the store's list for the UPDATE badge, if a key is saved and it is due."""
    try:
        if wanted(app) and port_store.key(app.cfg.data_dir, take_drop=True) is not None:
            s = store(app)                       # (made now: the shelves' badges read it)
            if port_store.due(app.cfg.data_dir):
                s.check(quiet=True)
    except Exception as exc:  # noqa: BLE001 - never in the way of a start
        log.warning("port store: no quiet look: %s", exc)


def tick(app) -> None:
    """Finished jobs: a note, a rescan after an install / roll back, the store shelf made again; a progress row kept current."""
    s = getattr(app, "port_store", None)
    if s is None:
        return
    m = getattr(app, "menu", None)
    if m is not None and s.busy:
        for item in m.items:
            if getattr(item, "live", False):
                item.load()
    if not s.finished:
        return
    for job in s.poll():
        kind, title, err = job["kind"], job["title"], job["error"]
        if kind == "check":
            if not err and not job.get("quiet"):
                s.told = True                       # the row says "X is the latest" from now on (until a newer one shows)
            if err and not job.get("quiet"):
                app.notify("The store didn't accept the key" if job.get("refused") else "Can't reach the store: Wi-Fi on?", 4)
            if getattr(app, "store_shelf", None) is not None:
                refill(app)
            _reload_menu(app)
            continue
        if err:
            app.notify(f"{title}: {err}", 5)
        elif kind == "rollback":
            app.notify(f"{title} is back to {job['version'] or 'the earlier version'}", 4)
        elif kind == "install" and _files_popup(app, job):
            pass                                    # the pop-up says it (only when game files are missing)
        else:
            app.notify(f"{title} {job['version']} installed" if kind == "install" else f"{title} updated to {job['version']}", 4)
        if not err and _added_or_removed(app, job):
            try:
                app._start_quiet_scan()             # the new port on the Ports shelf (or a rolled-back install off it)
            except Exception:  # noqa: BLE001
                log.exception("port store: no rescan")
        if getattr(app, "store_shelf", None) is not None:
            refill(app)
        _reload_menu(app)


def _added_or_removed(app, job) -> bool:
    """Rescan only when a port came or went (owner, 2026-12-15: "only if you've added"): an install, or a roll back of a first
    install. An update or a roll back to an older version keeps the same .sh, so the shelf already has it."""
    if job["kind"] == "install":
        return True
    if job["kind"] != "rollback":
        return False
    port = next((p for p in port_store.cached(app.cfg.data_dir) if p["id"] == job["id"]), None)
    return port is not None and not (port_store.ports_dir(app.cfg.roms_dir) / port["sh"]).exists()


def _reload_menu(app) -> None:
    """This game open on a port: its rows made again for the new state (same place)."""
    m = getattr(app, "menu", None)
    rebuild = getattr(m, "rebuild", None) if m is not None else None
    if rebuild is None:
        return
    new = rebuild()
    new.parent, new.sel = m.parent, min(m.sel, max(0, len(new.items) - 1))
    new.rebuild = rebuild
    app.menu = new.load()


# -- the rows ---------------------------------------------------------------------------------------------------------------------

def key_row(app):
    from .menus import Item

    def get():
        k = port_store.key(app.cfg.data_dir, take_drop=True)
        return "" if k is None else "set"

    def put(text):
        text = (text or "").strip()
        if text in ("set",):                     # the keyboard opened on the shown word and closed unchanged
            return
        if not port_store.save_key(app.cfg.data_dir, text):
            app.notify("That isn't a store key (owner/repo:key)", 4)
            return
        if text:
            store(app).check()
            app.notify("Checking the key with the store...", 3)
        else:
            app.notify("Store key removed", 3)
    return Item("Port store key", "text", secret=True, get=get, set=put,
                help="For port updates from a private store. Type it, or put it in store-key.txt in the CartShelf folder. "
                     "It stays on this handheld only.")


def library_row(app) -> list:
    """Games & Library > Get more ports: only once the store accepted the key."""
    from .menus import Item
    if not wanted(app) or not port_store.accepted(app.cfg.data_dir):
        return []
    return [Item(TITLE, action=lambda: open_shelf(app), close=True,
                 help="Ports from your private store that this handheld doesn't have yet. They download here; some need your own game files.")]


def game_rows(app, game) -> list:
    """This game on a port: ONE row (This game keeps its 7 rows; the cart-shape row gives way for it). In order of need:
    "Version 1.2" + the shared update words (update_words, owner, 2026-12-15): "Download update 1.3?", "Downloading 42%" (Y stops),
    "Check for update" / "Checking..." / "1.3 is the latest"; or "Game files needed  How to add" (A shows the port's steps). Y on it rolls the last update back, when there
    is one. Only with a key the store accepted, for a port the store has."""
    from .menus import Item, LiveRow
    from . import update_words as uw
    data = app.cfg.data_dir
    if not wanted(app) or not port_store.accepted(data):
        return []
    port = port_store.for_game(game, data)
    if port is None:
        return []
    s = store(app)
    job = s.state_of(port["id"])
    have = port_store.installed_versions(data).get(port["id"])
    files = port_store.has_game_files(port, app.cfg.roms_dir)
    back = port_store.rollback_to(data, port["id"])
    undo = f" Y goes back to {back}." if back else ""
    newer = port_store.newer(port["version"], have)
    if not newer and job is None and not files:
        alt = dict(alt=lambda: (s.undo(port["id"], port["title"]), _reload_menu(app)), alt_words=f"Go back to {back}") if back else {}
        return [Item("Game files needed", "submenu", action=lambda: _need_page(app, port, game), right="How to add",
                     help=f"This port needs your own copy of the game: A shows how.{undo}", **alt)]

    def words():
        j = s.state_of(port["id"])
        if j is not None:
            if j["kind"] == "rollback":
                return f"Going back to {j['version']}", "Your saves and settings stay."
            return uw.downloading(j["progress"] * 100), "Keep using CartShelf; your saves and settings stay. Y stops it."
        if newer:
            mb = max(1, round(port["size"] / 1e6))
            more = "" if files else " It still needs your own game files (see Game files after)."
            return uw.offer(port["version"]), f"{port['notes'] or 'A newer version of this port.'} {mb} MB; saves and settings stay.{more}{undo}"
        if (s.job or {}).get("kind") == "check" and not s.job.get("quiet"):
            return uw.CHECKING, "Asking the port store."
        if getattr(s, "told", False):
            return uw.latest(have or port["version"]), f"The newest version of this port. A checks again.{undo}"
        return uw.CHECK, f"Asks the port store for a newer version, only when you press A.{undo}"

    def press():
        if s.state_of(port["id"]) is not None:
            return
        if newer:
            _get(app, port)
        else:
            s.check(quiet=False)

    # not from the store: which version it is isn't known (it said the store's own number, "Version X  Download update X?")
    row = LiveRow(f"Version {have}" if have else "Version unknown", words, press)
    row.live = True                     # words read each frame while something runs (tick)
    if job is not None and job["kind"] != "rollback":
        row.alt, row.alt_words = s.cancel, "Stop"
    elif back:
        row.alt, row.alt_words = (lambda: (s.undo(port["id"], port["title"]), _reload_menu(app))), f"Go back to {back}"
    return [row]


def _get(app, port) -> None:
    if not store(app).get(port):
        app.notify("Another download is still going", 3)
    _reload_menu(app)


def _files_popup(app, job) -> bool:
    """After an install: the port's game-file steps open by themselves, ONLY when its game files are missing (owner, 2026-12-15).
    B closes it (back where you were). Never over a game or the start-up screen."""
    if getattr(app, "mode", None) not in ("home", "shelf"):
        return False
    port = next((p for p in port_store.cached(app.cfg.data_dir) if p["id"] == job["id"]), None)
    if port is None or not port.get("game_files") or port_store.has_game_files(port, app.cfg.roms_dir):
        return False
    page = _need_page(app, port, installed=job.get("version") or port["version"])
    page.parent = getattr(app, "menu", None)
    app.menu = page.load()
    return True


def _need_page(app, port, game=None, installed: str = ""):
    from . import port_files
    return port_files.page(app, port_files.from_entry(port), game, installed)


def files_page(port):
    """X on the store's shelf, before the port is here: what it will need, in the store's words."""
    from .menus import Menu
    steps = tuple(port.get("instructions") or ()) or ("Copy your own game files into roms/ports/" + (port.get("folder") or "")
                                                      + " as the port's README says.",)
    return Menu(f"{port['title']}: game files", [], paragraph=steps + ("Install it first: CartShelf then helps you add them.",))


# -- the shelf --------------------------------------------------------------------------------------------------------------------

def _games(app) -> list:
    from .library import Game
    from .systems import BY_ID
    ports = BY_ID.get("ports")
    roms = Path(app.cfg.roms_dir) / "ports"
    out = []
    for p in port_store.missing(app.cfg.data_dir, app.cfg.roms_dir):
        g = Game(ports, roms / p["sh"], p["title"], None, f"{STORE_ID}:{p['id']}")
        g.store = p
        out.append(g)
    return out


def open_shelf(app) -> None:
    from .app import Shelf
    games = _games(app)
    store(app).check(quiet=True)          # a fresh list while the shelf is up (it refills when it comes)
    if not games:
        app.notify("Every port from the store is on this handheld", 3)
        return
    here = app.shelf
    app.store_from = (app.mode, here.id if here else None)
    app.store_shelf = Shelf(STORE_ID, TITLE, games, (52, 132, 232), BY_ID_ports())
    app.build_shelves()
    app.state.positions[STORE_ID] = 0
    ids = [s.id for s in app.shelves]
    app.mode = "home"
    app.enter_shelf(ids.index(STORE_ID))


def BY_ID_ports():  # noqa: N802 - the Ports system for the shelf's look (its cart shape)
    from .systems import BY_ID
    return BY_ID.get("ports")


def refill(app) -> None:
    sh = app.store_shelf
    keep = app.game.key if app.mode == "shelf" and app.shelf is sh and app.game is not None else None
    games = _games(app)
    if not games:
        close_shelf(app)
        return
    sh.games = games
    sh.refresh_shapes()
    keys = [g.key for g in games]
    app.state.positions[STORE_ID] = keys.index(keep) if keep in keys else min(app.state.positions.get(STORE_ID, 0), len(keys) - 1)


def close_shelf(app) -> None:
    mode, sid = getattr(app, "store_from", None) or ("home", None)
    app.store_shelf, app.store_from = None, None
    app.state.positions.pop(STORE_ID, None)
    app.build_shelves()
    ids = [s.id for s in app.shelves]
    i = ids.index(sid) if sid in ids else 0
    app.home_i = app.shelf_i = i
    app.home_cam = float(i)
    app.mode = "shelf" if mode == "shelf" and sid in ids else "home"
    if app.mode == "shelf":
        app.cam = float(app.index)


def shelf_action(app, a: str) -> None:
    shelf, s = app.shelf, store(app)
    if not shelf.games:
        close_shelf(app)
        return
    g = shelf.games[app.index]
    if a in ("left", "right"):
        i = app.index
        app.set_index(i + (-1 if a == "left" else 1))
        if app.index != i:
            app.sounds.play_nav("nav")
    elif a == "b":
        app.sounds.play_nav("back")
        close_shelf(app)
    elif a == "a":
        job = s.state_of(g.store["id"])
        if job is not None:
            return
        if s.busy:
            app.notify("One download at a time: wait for this one", 3)
            return
        app.sounds.play_nav("select")
        s.get(g.store)
    elif a == "x":
        app.sounds.play_nav("select")
        app.menu = files_page(g.store).load()
    elif a == "y" and s.state_of(g.store["id"]) is not None:
        s.cancel()
        app.notify("Stopping the download", 2)


def hints(app):
    g = app.game
    if g is not None and getattr(g, "store", None) and store(app).state_of(g.store["id"]) is not None:
        return HINTS_BUSY
    return HINTS


def sub_line(app, game) -> str:
    p = game.store
    job = store(app).state_of(p["id"])
    mb = max(1, round(p["size"] / 1e6))
    if job is not None:
        return f"Installing  ·  {p['version']}  ·  {int(job['progress'] * mb)} of {mb} MB"
    return f"Not installed  ·  {p['version']}  ·  {mb} MB download"


def warn_line(app, game) -> str:
    p = getattr(game, "store", None)
    if not p or not p.get("game_files"):
        return ""
    return "Needs your own game files (X shows how)"


# -- drawing ------------------------------------------------------------------------------------------------------------------------

def _font(size):
    from .art import font
    return font(size)


def pill(c, words, x, y, colour, size, arrow=True) -> None:
    """A rounded label, its top-right corner at (x, y)."""
    from .scale import px as P
    t = _font(P(size)).render(words, True, WHITE)
    w = t.get_width() + (P(20) if arrow else 0) + P(16)
    h = t.get_height() + P(6)
    r = pygame.Rect(0, 0, w, h)
    r.topright = (int(x), int(y))
    pygame.draw.rect(c, (0, 0, 0), r.inflate(P(4), P(4)), border_radius=h // 2 + P(2))
    pygame.draw.rect(c, colour, r, border_radius=h // 2)
    tx = r.x + P(8)
    if arrow:
        _arrow(c, r.x + P(15), r.centery)
        tx += P(20)
    c.blit(t, (tx, r.y + P(3)))


def _arrow(c, cx, cy) -> None:
    from .scale import px as P
    pygame.draw.line(c, WHITE, (cx, cy - P(6)), (cx, cy + P(2)), max(2, P(3)))
    pygame.draw.polygon(c, WHITE, [(cx - P(5), cy), (cx + P(5), cy), (cx, cy + P(6))])


def dot(c, cx, cy, colour) -> None:
    from .scale import px as P
    pygame.draw.circle(c, (0, 0, 0), (int(cx), int(cy)), P(13))
    pygame.draw.circle(c, colour, (int(cx), int(cy)), P(11))
    _arrow(c, int(cx), int(cy))


def badges(r, c, app, shelf, order, floor) -> None:
    """After the games are drawn: the store's marks on the carts (shelf_fx.draw_media)."""
    sid = shelf.id
    if sid != STORE_ID and not port_store.cached(app.cfg.data_dir):      # (memoised: no disk read per frame)
        return
    from .scale import px as P
    s = store(app)
    data = app.cfg.data_dir
    updates = {}
    if sid != STORE_ID:
        updates = {g.key: u["version"] for _, g, _, st in order
                   if g.system.id == "ports" and (u := port_store.update_for(g, data)) is not None}
        if not updates:
            return
    for _, g, kind, st in order:
        w = r.art.get(g, st["h"] * st.get("zoom", 1.0), real=st.get("real", False)).get_width()
        top = floor - st["h"] - st["lift"]
        right = st["x"] + w / 2
        sel = not st["dim"]
        if sid != STORE_ID:
            if g.key in updates:
                if sel:
                    from .update_words import offer
                    pill(c, offer(updates[g.key]), right + P(2), top - P(8), BLUE, 13)   # a question (owner, 2026-12-15)
                else:
                    dot(c, right - P(4), top + P(2), BLUE)
            continue
        p = getattr(g, "store", None)
        if p is None:
            continue
        job = s.state_of(p["id"])
        if not sel:
            dot(c, right - P(4), top + P(2), GREEN if job else BLUE)
            continue
        pill(c, "DOWNLOADING" if job else "INSTALL", right + P(2), top - P(8), GREEN if job else BLUE, 13)
        if job is not None:
            bw = int(w * 0.7)
            x0 = int(st["x"] - bw / 2)
            y0 = int(top + st["h"] * 0.6)
            band = pygame.Rect(x0 - P(8), y0 - P(10), bw + P(16), P(38))
            pygame.draw.rect(c, (10, 10, 14), band, border_radius=P(6))
            pygame.draw.rect(c, (60, 60, 70), (x0, y0, bw, P(8)), border_radius=P(4))
            pygame.draw.rect(c, GREEN, (x0, y0, int(bw * job["progress"]), P(8)), border_radius=P(4))
            t = _font(P(12)).render(f"{int(job['progress'] * 100)}%", True, (235, 235, 240))
            c.blit(t, (band.centerx - t.get_width() // 2, y0 + P(11)))


def header(r, c, app, shelf) -> None:
    """The store shelf's name top left with its STORE tag, and the amber game-files line under the title."""
    if shelf is None or shelf.id != STORE_ID:
        return
    from .scale import px as P
    t = _font(P(20)).render(TITLE, True, WHITE)
    c.blit(t, (P(24), P(14)))
    pill(c, "STORE", P(24) + t.get_width() + P(12) + _font(P(12)).size("STORE")[0] + P(16), P(14), BLUE, 12, arrow=False)
    g = app.game
    if g is not None:
        w = warn_line(app, g)
        if w:
            img = _font(P(16)).render(w, True, AMBER)
            c.blit(img, (r.w // 2 - img.get_width() // 2, P(430) - getattr(r, "_lift", 0)))
