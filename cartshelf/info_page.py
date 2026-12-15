"""START > This game > Info (owner-approved 2026-11-22): one read-only card about the selected game.
New module so app.py / menus.py only need a hook (see HOOKS). Both builds; nothing is written, nothing leaves the device.

Shows: title, system, year, file name + size, play time / times started / last played (state.json "plays"), last saved
(last_save.py, 2026-12-05: "2 days ago, slot 3" / "none yet"; only where saves can be found), and flags
(Favourite, Hidden, the custom folders it is in). Room for later: `status` (e.g. "Playing", "Beaten") and `stars`
(0-5) are optional; when given they draw in the reserved band under the title, when None nothing is drawn and no
gap is left. A game started by a link (Steam / Epic / Minecraft: LinkGame, `path` = an install folder) shows no file
size, and no play time when it only has a count.

`build(game, state, folders=None, status=None, stars=None)` -> dict (pure, testable); `draw(c, info)` paints it.
Sizes are the handheld's units through scale.px().

GAME DETAILS (owner's pick B "side by side", 2026-11-28): when the user's gamelist.xml has a description, genre,
players or developer for the game (game_details.read, on open), the rows go in a left column and the details in a right
one; on a tall canvas (a phone held upright, the cover screen: TALL units or more) the details go UNDER the rows, full
width. A description longer than its room turns its pages IN PLACE (fewest clicks, owner 2026-11-28: no separate view):
left / right (or L / R, or a tap on the text), round and round, "Page 1 of 3" at the foot. No details = the card
exactly as before. Nothing scrolls.

EDITING ON THE CARD (owner's pick A, 2026-11-28; fewest clicks: the "About this game" page's rows live here): up / down
chooses the title (A = rename), the status, the stars or the File row (this game's file-name line); left / right change
the chosen one, L1 / R1 turn the description. Status is chosen when the card opens. Only what the game offers can be
chosen; a locked kiosk gets the read-only card. A tap chooses; a tap on the chosen one's left / right half changes it.
("File names on <system>", a whole shelf's setting, is in that shelf's settings: menus.py.)

HOOKS: App.open_info
    info = info_page.for_app(self, game)
    self.open_page(lambda c: info_page.draw(c, info), lambda a: info_page.action(info, a))
and, so the keyboard shows and gets the buttons over a page: App.on_action / App.render leave a page alone while
App.entry is open.
B / START closes it.
"""
from __future__ import annotations

import time
from pathlib import Path

import pygame

from . import game_details, logo, pointer, scale
from .art import ellipsize, font, text
from .scale import px as Px
from .stats_page import fmt_time

CREAM = logo.CREAM
GREY = (150, 152, 160)
DIM = (110, 112, 120)
TRACK = (60, 62, 72)
PANEL = (30, 32, 42)
INK = (24, 24, 30)                     # dark words on cream
DARK_GREY = (80, 82, 90)
GOLD = logo.TALL[1][0]
GREEN = logo.TALL[2][0]

MAX_STARS = 5
TALL = 680             # a canvas this many units high or more: the details go under the rows
FACTS = (("genre", "Genre"), ("players", "Players"), ("developer", "Developer"))
DESC_SIZE, DESC_PITCH = 14, 21          # the description


def fmt_size(n) -> str:
    """"512 KB", "4.2 MB", "1.35 GB"; "" when unknown."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    if n < 0:
        return ""
    if n < 1024:
        return f"{n} B"
    if n < 1024 ** 2:
        return f"{n / 1024:.0f} KB"
    if n < 1024 ** 3:
        return f"{n / 1024 ** 2:.1f} MB"
    return f"{n / 1024 ** 3:.2f} GB"


def fmt_ago(then, now=None) -> str:
    """"today", "yesterday", "3 days ago", "2 months ago", "over a year ago"; "" for none."""
    try:
        then = float(then)
    except (TypeError, ValueError):
        return ""
    if then <= 0:
        return ""
    days = int(((now if now is not None else time.time()) - then) // 86400)
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 60:
        return f"{days} days ago"
    if days < 365:
        return f"{days // 30} months ago"
    return "over a year ago"


def _file(game) -> tuple:
    """(file name, size words); a link game or a missing file has no size."""
    path = Path(game.path)
    name = path.name
    try:
        if path.is_file():
            return name, fmt_size(path.stat().st_size)
    except OSError:
        pass
    return name, ""


def build(game, state, folders=None, status=None, stars=None, now=None, details=True, saved=None) -> dict:
    """Everything the card shows, as words. `folders` = folders.load() (None = none). `saved` = last_save's words
    ("2 days ago, slot 3" / "none yet"), None = no row (a game whose saves can't be found)."""
    name, size = _file(game)
    key = game.key
    plays = (getattr(state, "plays", None) or {}).get(key) or {}
    secs = int(plays.get("secs", 0) or 0)
    n = int(plays.get("n", 0) or 0)
    in_folders = [f["name"] for f in (folders or {}).get("folders", []) if key in f.get("games", [])]
    flags = []
    if state.is_favorite(key):
        flags.append("Favourite")
    if state.is_hidden(key):
        flags.append("Hidden")
    rows = [("System", game.system.name),
            ("Year", str(game.year) if game.year else "unknown"),
            ("File", name or "-"),
            ("Size", size or "-")]
    if n or secs:
        rows.append(("Play time", fmt_time(secs) if secs else "not timed"))
        rows.append(("Started", "once" if n == 1 else f"{n} times" if n else "-"))
        ago = fmt_ago(plays.get("last"), now)
        if ago:
            rows.append(("Last played", ago))
    else:
        rows.append(("Play time", "not played yet"))
    if saved is not None:
        rows.append(("Last saved", saved))
    rows.append(("Flags", ", ".join(flags) if flags else "none"))
    rows.append(("Folders", ", ".join(in_folders) if in_folders else "none"))
    s = None if stars is None else max(0, min(MAX_STARS, int(stars)))
    return {"title": game.title, "system": game.system.name, "colour": tuple(game.system.color),
            "rows": rows, "status": status or None, "stars": s, "about": game_details.read(game) if details else None,
            "page": 0}                    # the description's page shown


def _from_app(app, game, details: bool) -> dict:
    from . import filters, folders
    status = filters.STATUS_NAMES.get(app.state.status.get(game.key, "")) or None
    from . import last_save
    try:
        saved = last_save.for_game(app.cfg, game)
    except Exception:  # noqa: BLE001 - a line on a card never stops it opening
        saved = None
    return build(game, app.state, folders.load(app.cfg.data_dir), status=None if status == "None" else status,
                 stars=app.state.stars.get(game.key), details=details, saved=saved)


def edit_items(app, game) -> list:
    """[(spot, menus.Item)] the card can change for this game, top to bottom: "name", "status", "stars", "file"."""
    from . import file_names, filters, game_names
    from .menus import Item

    def keep(setter):
        def put(v):
            setter(game.key, v)
            app.state.save()
            app.build_shelves()
        return put
    found = [("name", game_names.row(app, game)),
             ("status", Item("Status", "choice", options=filters.STATUSES,
                             get=lambda: app.state.status.get(game.key, ""), set=keep(app.state.set_status))),
             ("stars", Item("Stars", "choice", options=[(n, str(n)) for n in range(MAX_STARS + 1)],
                            get=lambda: int(app.state.stars.get(game.key, 0)),
                            set=keep(lambda key, v: app.state.set_stars(key, int(v))))),
             ("file", next(iter(file_names.rows(app, game)), None))]     # the first: this game's own line
    out = [(spot, item) for spot, item in found if item is not None]
    for _, item in out:
        item.load()
    return out


def for_app(app, game) -> dict:
    """The card for App.open_info: built from the app's own data, with what can be changed on it."""
    info = _from_app(app, game, True)
    if getattr(getattr(app, "kiosk", None), "locked", False):       # a locked kiosk reads, never changes
        return info
    info["edit"] = edit_items(app, game)
    info["at"] = next(i for i, (spot, _) in enumerate(info["edit"]) if spot == "status")

    def refresh():
        fresh = _from_app(app, game, False)
        info.update({k: fresh[k] for k in ("title", "rows", "status", "stars")})

    def rename(item):
        def done(words):
            item.change(words)
            item.load()                          # (emptied = the game's own name again)
            refresh()
            if app.page is not None:
                app.page["version"] = app.page.get("version", 0) + 1
            app._still = None                    # the page is a kept picture: draw it again
        app.open_keyboard(item.label, item.value, done)
    info["refresh"], info["rename"], info["press"] = refresh, rename, app._page_action
    return info


def action(info: dict, a: str):
    """The page's buttons (App._page_action): "stay" = handled; None = the app's own (B / START leave).
    With things to change: up / down choose one, left / right change it, A on the title renames, L1 / R1 turn the
    description's pages. A read-only card turns them with left / right too. `info["pages"]` is the last draw's."""
    pages, edit = info.get("pages", 1), info.get("edit")
    if pages > 1 and a in (("l", "r") if edit else ("left", "right", "l", "r")):
        info["page"] = (info.get("page", 0) + (1 if a in ("right", "r") else -1)) % pages
        return "stay"
    if not edit:
        return None
    if a in ("up", "down"):
        info["at"] = (info["at"] + (1 if a == "down" else -1)) % len(edit)
        return "stay"
    spot, item = edit[info["at"]]
    if spot == "name" and a == "a":
        info["rename"](item)
        return "stay"
    if spot != "name" and a in ("left", "right"):
        item.cycle(1 if a == "right" else -1)
        info["refresh"]()
        return "stay"
    return None


def wrap_all(words: str, f, width: int) -> list:
    """Every line of `words` in `width` pixels; a word wider than a line (or text without spaces) is cut across."""
    out, line = [], ""
    for word in words.split():
        trial = f"{line} {word}" if line else word
        if f.size(trial)[0] <= width:
            line = trial
            continue
        if line:
            out.append(line)
        line = word
        while len(line) > 1 and f.size(line)[0] > width:
            lo, hi = 1, len(line) - 1                    # the longest start that fits
            while lo < hi:
                mid = (lo + hi + 1) // 2
                lo, hi = (mid, hi) if f.size(line[:mid])[0] <= width else (lo, mid - 1)
            out.append(line[:lo])
            line = line[lo:]
    if line:
        out.append(line)
    return out


def _lines(info: dict, size: int, width: int) -> list:
    """The description wrapped, remembered for this size and width."""
    key = (size, width, scale.S)
    kept = info.setdefault("_lines", {})
    if key not in kept:
        kept[key] = wrap_all((info.get("about") or {}).get("desc", ""), font(Px(size)), width)
    return kept[key]


ROW_PITCH, MIN_PITCH = 28, 22     # rows close up (to 22 at most) only when they wouldn't end above the hints


def row_pitch(c, y: int, n: int) -> int:
    """28 units apart, or less when n rows from y would run into the hints line (10 rows with the status band at
    720x480: 26, 2026-12-05 "Last saved")."""
    room = c.get_height() - Px(40) - y
    return max(Px(MIN_PITCH), min(Px(ROW_PITCH), room // max(1, n)))


def _rows(c, rows, x: int, y: int, width: int, label_w: int, label_size: int, value_size: int, pitch=None) -> int:
    """Label left, value right on a thin line like the menu lists; the y under the last one."""
    pitch = pitch or Px(ROW_PITCH)
    for i, (label, value) in enumerate(rows):
        ry = y + i * pitch
        pygame.draw.line(c, TRACK, (x, ry + pitch - Px(4)), (x + width, ry + pitch - Px(4)), max(1, Px(1)))
        c.blit(text(Px(label_size), label, GREY), (x, ry + Px(4)))
        v = ellipsize(value, font(Px(value_size)), width - label_w)
        c.blit(text(Px(value_size), v, CREAM), (x + label_w, ry + Px(3)))
    return y + len(rows) * pitch


def _hint_y(c):
    """Real pixels: the foot of a taller canvas; None = the usual place (the same on a 480-unit canvas)."""
    return c.get_height() - Px(28) if c.get_height() > Px(480) else None


def _details(c, info: dict, x: int, y: int, width: int, bottom: int) -> None:
    """The facts, then the page of the description that is turned to, in the room above `bottom`. Sets
    info["pages"]. A tap on the text turns the page too (mouse / touch)."""
    about = info["about"]
    facts = [(label, about[key]) for key, label in FACTS if about.get(key)]
    if facts:
        y = _rows(c, facts, x, y, width, Px(96), 14, 15) + Px(8)
    if not about.get("desc"):
        return
    lines = _lines(info, DESC_SIZE, width)
    per = max(1, (bottom - y) // Px(DESC_PITCH))
    pages = info["pages"] = max(1, (len(lines) + per - 1) // per)
    page = info["page"] = max(0, min(pages - 1, info.get("page", 0)))
    for i, line in enumerate(lines[page * per:(page + 1) * per]):
        c.blit(text(Px(DESC_SIZE), line, CREAM), (x, y + i * Px(DESC_PITCH)))
    if pages > 1:
        pointer.hit((x, y, width, per * Px(DESC_PITCH)), "action", "r")      # R turns the text on every card


def _star(c, cx, cy, r, col) -> None:
    import math
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.42
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    pygame.draw.polygon(c, col, pts)


def _chosen(info: dict) -> str:
    """The spot the card's cursor is on ("" = nothing can be changed)."""
    return info["edit"][info["at"]][0] if info.get("edit") else ""


def _touch(info: dict, spot: str, rect) -> None:
    """Mouse / touch on something that can be changed: a tap chooses it; on the chosen one, its left / right half
    changes it (the title: renames)."""
    spots = [name for name, _ in info.get("edit") or ()]
    if spot not in spots:
        return
    rect = pygame.Rect(rect)
    if _chosen(info) != spot:
        def choose(i=spots.index(spot)):
            info["at"] = i
            info["press"]("choose")              # (no button of its own: it only has the page drawn again)
        pointer.hit(rect, "press", choose)
    elif spot == "name":
        pointer.hit(rect, "action", "a")
    else:
        half = rect.w // 2
        pointer.hit((rect.x, rect.y, half, rect.h), "action", "left")
        pointer.hit((rect.x + half, rect.y, rect.w - half, rect.h), "action", "right")


def _title(c, info: dict) -> None:
    margin, W = Px(24), c.get_width()
    chip = pygame.Rect(margin, Px(88), Px(6), Px(34))
    pygame.draw.rect(c, info["colour"], chip, border_radius=Px(3))
    f = font(Px(24))
    words = ellipsize(info["title"], f, W - 2 * margin - Px(24))
    box = pygame.Rect(margin + Px(12), Px(83), f.size(words)[0] + Px(8), Px(30))
    on = _chosen(info) == "name"
    if on:
        pygame.draw.rect(c, CREAM, box, border_radius=Px(6))
    c.blit(text(Px(24), words, INK if on else CREAM), (margin + Px(16), Px(86)))
    c.blit(text(Px(14), info["system"], GREY), (margin + Px(16), Px(114 if on else 112)))
    _touch(info, "name", box)


def _band(c, info: dict, y: int) -> int:
    """Status pill and stars under the title: there whenever they can be changed, else only when set."""
    editing = bool(info.get("edit"))
    if not (editing or info.get("status") or info.get("stars") is not None):
        return y
    on, x = _chosen(info), Px(24)
    if editing or info.get("status"):
        words = info.get("status") or "No status"
        if on == "status":
            t = text(Px(14), f"<  {words}  >", INK)
            pill = pygame.Rect(x, y - Px(2), t.get_width() + Px(28), Px(28))
            pygame.draw.rect(c, CREAM, pill, border_radius=pill.h // 2)
        else:
            t = text(Px(14), words, INK if info.get("status") else GREY)
            pill = pygame.Rect(x, y, t.get_width() + Px(20), Px(24))
            pygame.draw.rect(c, GREEN if info.get("status") else PANEL, pill, border_radius=pill.h // 2)
        c.blit(t, (pill.centerx - t.get_width() // 2, pill.centery - t.get_height() // 2))
        _touch(info, "status", pill)
        x = pill.right + Px(16)
    if editing or info.get("stars") is not None:
        r, lit = Px(9), info.get("stars") or 0
        inset = Px(20) if on == "stars" else 0
        box = pygame.Rect(x - Px(4), y - Px(2), MAX_STARS * Px(24) + Px(2) + 2 * inset, Px(28))
        if on == "stars":
            pygame.draw.rect(c, CREAM, box, max(2, Px(2)), border_radius=box.h // 2)
            for mark, at in (("<", box.x + Px(9)), (">", box.right - Px(17))):
                t = text(Px(14), mark, CREAM)
                c.blit(t, (at, box.centery - t.get_height() // 2))
        for i in range(MAX_STARS):
            _star(c, x + inset + r + i * Px(24), y + Px(12), r, GOLD if i < lit else TRACK)
        _touch(info, "stars", box)
    return y + Px(38)


def _card_rows(c, info: dict, x: int, y: int, width: int, label_w: int, label_size: int, value_size: int) -> int:
    """The card's rows; the File row, chosen, is this game's file-name line (owner's pick A)."""
    pitch = row_pitch(c, y, len(info["rows"]))
    end = _rows(c, info["rows"], x, y, width, label_w, label_size, value_size, pitch)
    spots = dict(info.get("edit") or ())
    at = next((i for i, (label, _) in enumerate(info["rows"]) if label == "File"), None)
    if "file" not in spots or at is None:
        return end
    ry = y + at * pitch
    bar = pygame.Rect(x - Px(6), ry - Px(1), width + Px(12), Px(25))
    if _chosen(info) == "file":
        pygame.draw.rect(c, CREAM, bar, border_radius=Px(6))
        c.blit(text(Px(label_size), "Name line", DARK_GREY), (x, ry + Px(4)))
        v = ellipsize(f"<  {spots['file'].shown()}  >", font(Px(value_size)), width - label_w)
        c.blit(text(Px(value_size), v, INK), (x + label_w, ry + Px(3)))
    _touch(info, "file", bar)
    return end


def draw(c, info: dict) -> None:
    from . import menu_look
    W = c.get_width()
    menu_look.header(c, "Info")
    margin = Px(24)
    _title(c, info)                  # the system's colour chip and the title; then status / stars
    y = _band(c, info, Px(142))
    info["pages"] = 1
    details = bool(info.get("about"))
    if not details:
        _card_rows(c, info, margin, y, W - 2 * margin, Px(120), 15, 16)
    else:
        bottom = c.get_height() - Px(52)
        if c.get_height() >= Px(TALL):             # tall: the details under the rows, full width
            under = _card_rows(c, info, margin, y, W - 2 * margin, Px(120), 15, 16) + Px(20)
            _details(c, info, margin, under, W - 2 * margin, bottom)
        else:                                      # side by side (owner's pick B)
            gap = Px(28)
            col = (W - 2 * margin - gap) // 2
            _card_rows(c, info, margin, y, col, Px(96), 14, 15)
            _details(c, info, margin + col + gap, y, col, bottom)
    foot = _hint_y(c) if details else None
    keys = [("B", "Back")]
    if info.get("edit"):
        keys.insert(0, ("A", "Rename") if _chosen(info) == "name" else ("< >", "Change"))
    if info["pages"] > 1:
        keys.insert(len(keys) - 1, ("L / R" if info.get("edit") else "< >", "More text"))
        t = text(Px(14), f"Page {info['page'] + 1} of {info['pages']}", GREY)
        c.blit(t, (W - margin - t.get_width(), (Px(452) if foot is None else foot) - t.get_height() // 2))
    menu_look.hints(c, keys, foot)
