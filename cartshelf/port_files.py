"""A port that needs the user's own game files says so and shows how to add them (2026-12-25).

When: A on such a port (App.start_launch), after a port was installed from the store, and This game > Game files needed.
Nothing is remembered about having shown it: the files are looked for each time, so it stops by itself once they are there.

Which ports: only those that say which files they need. A port nobody described always just starts (a pop-up over a port that works
would be worse than none). In this order:
  1. the store's entry of the port (port_store.cached), or the copy kept when it was installed (port_store.kept_need);
  2. FILE in the port's own folder, for a port copied there by hand:
       {"game_files": ["mygame/gamefiles/*.iso"], "what": "My Game (USA) disc image (.iso)", "title": "My Game"}
game_files: patterns under roms/ports, all needed; "a|b" = either will do. Upper and lower case are the same. What can't be read counts as there. Y on the page
starts the port all the same.

How the files get in, the shortest first:
  - "Drop games here" over File sharing (drop_sort.py): while the page waits (WAIT_S from when it was last up) a file that fits what is
    missing goes to the port instead of a shelf (claim). Only for a file that is a whole game (one_file): others go to the port's folder.
  - the port's folder over File sharing;
  - the games card in a PC.
A on the page turns File sharing on for SHARE_MIN minutes: the page itself carries samba_switch.ask's warning, so there is no second
question. CartShelf never offers, names or links a place to get game files.
"""
from __future__ import annotations

import fnmatch
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import NamedTuple

from .record import record

log = logging.getLogger(__name__)

FILE = "cartshelf-files.json"
MAX_BYTES = 65536
WAIT_S = 2 * 3600        # a dropped file may still be claimed this long after the page was last up (a big disc over Wi-Fi)
SHARE_MIN = "120"        # File sharing turned on from the page: minutes (samba_switch.OPTIONS)
REST_S = 0.6             # a press this soon after the page came up was meant for the shelf
LOOK_S, FACTS_S = 1.0, 4.0
COPY_S = 8.0             # changed this lately: still being copied (drop_sort.SETTLE_S)
WHOLE_GAMES = {".iso", ".gcm", ".gcz", ".ciso", ".rvz", ".wbfs", ".z64", ".n64", ".v64", ".sfc", ".smc", ".nes", ".gba", ".gb", ".gbc",
               ".nds", ".gen", ".smd", ".sms", ".chd", ".cso", ".pbp", ".wia"}      # one file = the whole game


class Need(NamedTuple):
    title: str
    sh: str
    files: tuple           # patterns under roms/ports
    what: str              # the files in words, "" = made from the patterns
    steps: tuple = ()      # the store's own instructions


# -- what a port needs ----------------------------------------------------------------------------------------------------------

def from_entry(p, title: str = "", sh: str = "") -> Need | None:
    """A Need from a store entry or a port's FILE; None when it lists no usable pattern."""
    from .port_store import _rel_ok
    if not isinstance(p, dict) or not isinstance(p.get("game_files"), list):
        return None
    pats = [str(g) for g in p["game_files"]]
    if not pats or not all(_rel_ok(a) for g in pats for a in g.split("|")):
        return None                                  # (one bad pattern: nothing about this port is sure)
    steps = p.get("instructions") if isinstance(p.get("instructions"), list) else []
    return Need(str(p.get("title") or title)[:80], str(p.get("sh") or sh), tuple(pats[:16]), str(p.get("what") or "")[:120],
                tuple(str(s)[:400] for s in steps[:8]))


def _own_file(game) -> Need | None:
    from .port_origins import game_folder
    folder = game_folder(Path(game.path))
    if folder is None:
        return None
    try:
        with open(folder / FILE, "rb") as f:
            data = json.loads(f.read(MAX_BYTES).decode("utf-8-sig"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("%s of %s not read: %s", FILE, folder.name, type(exc).__name__)
        return None
    return from_entry(data, game.title, Path(game.path).name)


def need_of(app, game) -> Need | None:
    if getattr(getattr(game, "system", None), "id", "") != "ports" or getattr(game, "uri", "") or getattr(game, "demo", False):
        return None
    from . import port_store
    data, sh = app.cfg.data_dir, Path(game.path).name
    entry = port_store.for_game(game, data) or port_store.kept_need(data, sh)
    return from_entry(entry, game.title, sh) if entry is not None else _own_file(game)


# -- are they there -------------------------------------------------------------------------------------------------------------

def _found(base: Path, parts: list) -> list:
    """The files under `base` a pattern's parts fit, upper and lower case the same. OSError for a folder that can't be read."""
    if not parts:
        return []
    part, rest = parts[0], parts[1:]
    if part == "**":
        out = _found(base, rest)
        for e in _list(base):
            if e.is_dir():
                out += _found(Path(e.path), parts)
        return out
    out = []
    for e in _list(base):
        if fnmatch.fnmatchcase(e.name.lower(), part.lower()) and (not e.name.startswith(".") or part.startswith(".")):
            if rest:
                out += _found(Path(e.path), rest) if e.is_dir() else []
            elif e.is_file():
                out.append(Path(e.path))
    return out


def _list(folder: Path) -> list:
    try:
        with os.scandir(folder) as it:
            return list(it)
    except (FileNotFoundError, NotADirectoryError):
        return []


def look(files, roms) -> tuple:
    """(the patterns with no file, whether a file that fits is still being copied). A folder that can't be read counts as filled."""
    base, gone, copying, held = Path(roms) / "ports", [], False, None
    for pattern in files:
        hits = []
        try:
            for one in pattern.split("|"):
                hits += _found(base, one.split("/"))
        except OSError:
            continue
        if not hits:
            gone.append(pattern)
            continue
        ready = False
        for f in hits:
            try:
                fresh = 0 <= time.time() - f.stat().st_mtime < COPY_S
            except OSError:
                fresh = False
            if fresh:
                from . import drop_sort
                held = drop_sort.open_by_samba() if held is None else held
            if not fresh or str(f) not in held:
                ready = True
                break
        copying = copying or not ready
    return tuple(gone), copying


def missing(files, roms) -> tuple:
    return look(files, roms)[0]


# -- the words ------------------------------------------------------------------------------------------------------------------

def _kind(pattern: str) -> str:
    return " or ".join(f"a {n[1:]} file" if n.startswith("*.") else "its files" if "*" in n else n
                       for n in (p.rsplit("/", 1)[-1] for p in pattern.split("|")))


def words(need: Need, gone) -> str:
    """The files to add, in words: "your own ..."."""
    if need.what:
        return need.what
    return " and ".join(dict.fromkeys(_kind(p) for p in (gone or need.files)))


def folder_of(gone) -> str:
    """The folder under roms/ports the first missing file goes in, up to its first wildcard."""
    parts = []
    for part in (gone[0] if gone else "").split("|")[0].split("/")[:-1]:
        if any(ch in part for ch in "*?["):
            break
        parts.append(part)
    return "/".join(parts)


def drops(pattern: str) -> list:
    """[(folder, name pattern)] of what may be dropped in "Drop games here" for it: a whole game in one file, for one known folder
    (never the other ways it may be filled, such as the mark a port leaves once it has unpacked the disc)."""
    out = []
    for p in pattern.split("|"):
        head, _, name = p.rpartition("/")
        if head and not any(ch in head for ch in "*?[") and os.path.splitext(name)[1].lower() in WHOLE_GAMES:
            out.append((head, name.lower()))
    return out


def one_file(pattern: str) -> bool:
    return bool(drops(pattern))


# -- a dropped file for a port ---------------------------------------------------------------------------------------------------

def claim(waiting, name: str, roms) -> tuple | None:
    """(folder, port's title) for a dropped file called `name` that a waiting port still lacks, else None (drop_sort.look)."""
    if waiting is None:
        return None
    need, until = waiting
    if time.time() > until:
        return None
    for pattern in missing(need.files, roms):
        for head, fits in drops(pattern):
            if fnmatch.fnmatchcase(name.lower(), fits):
                return Path(roms) / "ports" / head, need.title
    return None


# -- the page -------------------------------------------------------------------------------------------------------------------

@record
class State:
    need: Need
    game: object = None            # to play with A when the files are there; None = not on a shelf yet
    installed: str = ""            # just installed: its version
    gone: tuple = ()
    copying: bool = False
    coming: bool = False           # it is on its way into "Drop games here"
    share: str = "?"               # "?" not known yet, "none" no File sharing here, "wifi" no network, "off", "on"
    address: str = ""              # what to open on the PC
    login: str = ""
    until: str = ""
    turning: bool = False
    anyway: bool = False           # Y starts it all the same (_anyway)
    opened: float = 0.0
    looked: float = 0.0
    asked: float = 0.0
    thread: object = None

    @property
    def ready(self) -> bool:
        return not self.gone and not self.copying

    @property
    def drop(self) -> bool:
        return bool(self.gone) and all(one_file(p) for p in self.gone)


def before_start(app, game) -> bool:
    """A on a game: True = its files are missing and the page is up instead. Only the user's own press asks (App.start_launch)."""
    need = need_of(app, game)
    if need is None:
        return False
    gone, copying = look(need.files, app.cfg.roms_dir)
    if not gone and not copying:
        return False
    log.info("port files: %s lacks %s", need.sh, ", ".join(gone) or "nothing (still copying)")
    app.menu = page(app, need, game)         # (no load(): a locked kiosk would take its one item away)
    return True


def page(app, need: Need, game=None, installed: str = ""):
    from .menus import Item, Menu
    gone, copying = look(need.files, app.cfg.roms_dir)
    if gone:
        _folder(app, folder_of(gone))
    st = State(need, game, installed, gone, copying, opened=time.monotonic())
    st.anyway = _anyway(app, st)
    menu = Menu(f"{need.title} {installed} installed" if installed else need.title, [Item("Game files", action=lambda: None)])
    menu.files = st
    menu.custom_draw = draw
    menu.on_press = lambda a: press(app, menu, a)
    _wait(app, st)
    _facts(app, st)
    return menu


def _folder(app, rel: str) -> None:
    """The folder the files go in, made when only it is missing (the port itself is there): so there is something to open on the PC."""
    base = Path(app.cfg.roms_dir) / "ports"
    try:
        if rel and (base / rel.split("/")[0]).is_dir():
            (base / rel).mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("port files: no folder %s: %s", rel, type(exc).__name__)


def _wait(app, st) -> None:
    """The drop folder's next files may be this port's."""
    w = app.__dict__.get("drop")
    if w is not None and st.drop:
        w.waiting = (st.need, time.time() + WAIT_S)


def _facts(app, st) -> None:
    """File sharing and the address, asked on a thread (they run programs: never in a frame)."""
    if st.thread is not None and st.thread.is_alive():
        return
    st.asked = time.monotonic()

    def work():
        from . import samba_switch as ss
        try:
            if not ss.here(app) or app.kiosk.locked:             # (a locked kiosk opens nothing to the network)
                share, address, login = "none", "", ""
            elif not app.device.ip_address()[:1].isdigit():
                share, address, login = "wifi", "", ""
            else:
                share, login = "on" if ss.is_on(app) else "off", f"{ss.USER} / {ss.PASSWORD}"
                address = ss.drop_address(app) if st.drop else ss.address(app) + "\\roms\\ports\\" + folder_of(st.gone).replace("/", "\\")
            st.address, st.login, st.until = address, login, ss.until(app) if share == "on" else ""
            st.share = share
        except Exception:  # noqa: BLE001 - the card in a PC still works
            log.exception("port files: File sharing not asked")
            st.share = "none"
    st.thread = threading.Thread(target=work, name="port-files", daemon=True)
    st.thread.start()


def tick(app) -> None:
    """Each frame with the page up (App.update): the files and File sharing looked at now and then; drawn again when something changed."""
    st = getattr(getattr(app, "menu", None), "files", None)
    if st is None:
        return
    now = time.monotonic()
    if now - st.looked >= LOOK_S and st.game is None:            # just installed: on the Ports shelf after the rescan
        st.game = next((g for s in app.shelves if s.id == "ports" for g in s.games if Path(g.path).name == st.need.sh), None)
    st.anyway = _anyway(app, st)
    if now - st.looked >= LOOK_S and not st.ready:
        st.looked = now
        st.coming = _coming(app, st)
        st.gone, st.copying = look(st.need.files, app.cfg.roms_dir)
        _wait(app, st)
        if st.ready:
            log.info("port files: %s has its files", st.need.sh)
    if now - st.asked >= FACTS_S and not st.ready and not st.turning:
        _facts(app, st)
    seen = (st.gone, st.copying, st.coming, st.game is None, st.anyway, st.share, st.address, st.until, st.turning)
    if seen != getattr(app.menu, "files_seen", None):
        app.menu.files_seen = seen
        app.redraw.force("port files")


def _coming(app, st) -> bool:
    """A file it lacks is being copied into the drop folder right now (Samba has it open)."""
    from . import drop_sort
    names = [name for g in st.gone for _head, name in drops(g)]
    try:
        found = [e.path for e in _list(drop_sort.folder_for(app.cfg)) if any(fnmatch.fnmatchcase(e.name.lower(), n) for n in names)]
    except OSError:
        return False
    return bool(found) and not drop_sort.open_by_samba().isdisjoint(found)


def press(app, menu, a: str):
    """The page's own keys; None = as on any page (B back, START closes)."""
    st = menu.files
    if a not in ("a", "y"):
        return None if a in ("b", "start") else ""
    if time.monotonic() - st.opened < REST_S:
        return ""
    if st.ready:
        if a == "y":
            return ""
        app.menu = None if st.game is not None else menu.parent
        if st.game is None:
            return "back"
        if app.game is st.game:
            app.start_anyway(st.game)
        else:
            app.play_from_recents(st.game)       # (its shelf first; the files are there, so it isn't asked again)
        return "select"
    if a == "y":
        if not _anyway(app, st):
            return ""
        app.menu = None
        app.start_anyway(st.game)
        return "select"
    if st.share == "off" and not st.turning:
        _share_on(app, st)
        return "select"
    return ""


def _anyway(app, st) -> bool:
    """Y starts it all the same: only for the game that is in front."""
    return st.game is not None and app.game is st.game


def _share_on(app, st) -> None:
    from . import samba_switch as ss
    st.turning = True

    def done(ok):
        st.turning = False
        app.renderer._backdrop = None
        if not ok:
            app.notify("File sharing didn't start", 5)
        _facts(app, st)
    if not app.background("Turning file sharing on...", lambda: ss.turn(app, SHARE_MIN), done):
        st.turning = False                       # (another job is at work: A again)


# -- drawing ---------------------------------------------------------------------------------------------------------------------

BIG, SAY, NOTE = 30, 24, 20        # the address, the steps, the small print: read at arm's length (owner, 2026-12-25)
AMBER, GREEN = (240, 168, 48), (96, 200, 128)


def steps_of(st) -> list:
    """[(its mark, words, big line or "")] for what File sharing is doing now."""
    if st.share == "on":
        put = "Copy your file in there. CartShelf does the rest." if st.drop else "Copy your game files into that folder."
        return [("1", "On a PC on this Wi-Fi, open File Explorer and type:", st.address),
                ("2", f"If it asks: user {st.login.split(' / ')[0]}, password {st.login.split(' / ')[-1]}", ""), ("3", put, "")]
    card = f"ports/{folder_of(st.gone)}".rstrip("/")
    by_card = ("or", "Put the games card in a PC and copy it to:", f"roms/{card}")
    if st.share == "off":
        return [("A", "Turn on File sharing, to copy it from a PC over Wi-Fi.", ""), by_card]
    if st.share == "wifi":
        return [("1", "Turn on Wi-Fi first (START > Controls & Wi-Fi) to copy it from a PC.", ""), by_card]
    if st.share == "?":
        return [("1", "Looking at the Wi-Fi...", "")]
    return [("1", "Put the games card in a PC.", ""), ("2", "Copy your file to:", f"roms/{card}")]


def _fit(words_: str, size: int, wide: int, least: int = 18):
    """The words on one line, in the largest letters up to `size` that fit (never under `least`)."""
    from . import menu_look as L
    from .scale import px as P
    while size > least and L.font(P(size)).size(words_)[0] > wide:
        size -= 1
    return size


def draw(c, menu) -> None:
    import pygame
    from . import menu_look as L
    from .scale import px as P
    st = menu.files
    x, wide = P(40), c.get_width() - P(80)
    L.header(c, menu.title)
    if st.ready:
        mid = c.get_width() // 2
        for words_, size, col, y in (("Your game files are in.", 30, GREEN, 190), ("This page won't come up again for it.", SAY, L.CREAM, 240)):
            t = L.text(P(size), words_, col)
            c.blit(t, t.get_rect(center=(mid, P(y))))
        L.hints(c, [("A", "Play" if st.game is not None else "OK"), ("B", "Back")])
        return
    y, line = P(82), max(P(29), L.font(P(SAY)).get_linesize())
    lead = "To play it, add your own copy of the game:" if st.installed else "This port needs your own copy of the game:"
    c.blit(L.text(P(SAY), lead, L.CREAM), (x, y))
    y += line
    if st.need.what or not st.need.steps:
        said = words(st.need, st.gone)
        said = said[:1].upper() + said[1:]
    else:
        said = st.need.steps[0]
    for ln in L.wrap(said, L.font(P(SAY)), wide, 2):
        c.blit(L.text(P(SAY), ln, AMBER), (x, y))
        y += line
    y += P(10)
    for i, (mark, words_, big) in enumerate(steps_of(st)):
        pygame.draw.circle(c, L.colour(i), (x + P(15), y + P(14)), P(15))
        n = L.text(P(16 if len(mark) > 1 else 18), mark, L.INK)
        c.blit(n, n.get_rect(center=(x + P(15), y + P(14))))
        for ln in L.wrap(words_, L.font(P(SAY)), wide - P(44), 2):
            c.blit(L.text(P(SAY), ln, L.CREAM), (x + P(44), y))
            y += line
        if big:
            size = _fit(big, BIG, wide - P(44) - P(28))
            t = L.text(P(size), big, L.INK)
            box = pygame.Rect(x + P(44), y + P(3), min(wide - P(44), t.get_width() + P(28)), P(42))
            pygame.draw.rect(c, L.CREAM, box, border_radius=P(8))
            c.blit(t, t.get_rect(midleft=(box.x + P(14), box.centery)))
            y += P(48)
        y += P(7)
    if st.turning:
        note, col = "Turning File sharing on...", L.CREAM
    elif st.copying or st.coming:
        note, col = "Copying your file. You can leave this page.", GREEN
    elif st.share == "on":
        note, col = "Waiting for your file. You can leave this page.", GREEN
    elif st.share == "off":
        note, col = "Never on public Wi-Fi: anyone on it can reach your files. It turns off after 2 hours.", AMBER
    else:
        note, col = "", L.CREAM
    f, at = L.font(P(NOTE)), P(432)
    pitch = max(P(24), f.get_linesize())
    lines = L.wrap(note, f, wide, 2) if note else []
    for k, ln in enumerate(lines):
        c.blit(L.text(P(NOTE), ln, col), (x, at - (len(lines) - k) * pitch))
    hints = [("A", "Turn on File sharing")] if st.share == "off" and not st.turning else []
    if st.anyway:
        hints.append(("Y", "Start anyway"))
    L.hints(c, hints + [("B", "Back")])
