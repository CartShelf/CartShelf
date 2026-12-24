"""The Cart Editor's Shell colour page: every cart of this shelf at once (owner 2026-12-02: "an option to apply one color to all,
make all get their cart color from their label, or randomize all colors"; picture B "always shown", and "Ask once").

A row under the colour chips, always there, reached with Down from the last chip row:
    Whole shelf (8 carts):   [● Sapphire]   [Match labels]   [Shuffle]
  - the colour picked with A on the chips (owner 2026-12-24; it was the one the cursor passed last), for all of them: the system's colour (cart_systems[id], as Theme > Cart & console colours sets it)
  - Match labels: each cart's colour from its own label (the system's colour "label")
  - Shuffle: each cart a shell colour of the chips', neighbours (A-Z) never the same; kept per game, marked "shuffled_colour"
Carts with a colour picked for them are asked about once, only when there are some: "N have their own colour. Them too?"
[Keep theirs] [All M]. A shuffled colour is not one of them, nor the cart being edited (it follows the shelf it was opened from).
Only on a system's own shelf (as the whole shelf's shape: Studio.on_home_shelf).

Shuffle is on the PC and Android; on the handheld only with a file called shelf_colour_shuffle in CartShelf's data folder (its speed
bench first: up to 27 tinted shells for a shelf, the shell cache keeps 64 there). One colour and Match labels: everywhere.
"""
from __future__ import annotations

import pygame

from . import menu_look as ml
from .scale import px as P

SHUFFLED = "shuffled_colour"           # cart_games[key]: its colour came from this Shuffle
BENCH_FILE = "shelf_colour_shuffle"    # the handheld: Shuffle shows only with this file in the data folder (its speed bench)
OWN_KEYS = ("colour", "finish", "dealt", "hsv", SHUFFLED)


def shuffle_offered(cfg) -> bool:
    from .profiles import PROFILES
    if getattr(PROFILES.get(getattr(cfg, "profile", "")), "build", "lite") != "lite":
        return True
    from . import safe_fs
    return safe_fs.is_file(cfg.data_dir / BENCH_FILE)


def here(st) -> bool:
    """The row shows: the Shell colour page, on the game's own shelf."""
    return st.page == "shell" and st.on_home_shelf


def choices(st) -> list:
    """[(what, words, rgb or None)]: the picked colour, Match labels, Shuffle (where offered)."""
    from .shells import parse_hex
    name, value, _ = st.pick
    rgb = parse_hex(value) if isinstance(value, str) and value.startswith("#") else None
    out = [("one", name, rgb), ("labels", "Match labels", None)]
    if shuffle_offered(st.app.cfg):
        out.append(("shuffle", "Shuffle", None))
    return out


def _entry(st, key) -> dict:
    got = (st.theme.cart_games or {}).get(key)
    return got if isinstance(got, dict) else {}


def has_own(entry: dict) -> bool:
    """A colour picked for this game (a pick, Shuffle's "Colours too" of the shapes), not one this row's Shuffle gave it."""
    if entry.get(SHUFFLED):
        return False
    return entry.get("colour", "default") != "default" or "dealt" in entry


def games(st) -> tuple:
    """(the shelf's games that follow it, those with their own colour); never hidden ones; the edited one always follows."""
    from . import shapes
    base = shapes.base_of(st.game.system)
    hidden = set(st.app.state.hidden)
    shelf = [g for g in st.app.library.get(base.id, []) if g.key not in hidden]
    own = [g for g in shelf if g.key != st.game.key and has_own(_entry(st, g.key))]
    return [g for g in shelf if g not in own], own


def choose(st) -> None:
    """A on the row: asks first when some carts have their own colour, else does it."""
    what = choices(st)[st.row][0]
    follow, own = games(st)
    if own:
        st.row_ask, st.ask_sel = what, 0
        st.app.sounds.play("open")
        return
    apply(st, what, change_own=False)


def apply(st, what: str, change_own: bool) -> int:
    """Every cart of the shelf (`change_own`: those with their own colour too). Returns how many follow it now.
    `st`: the Cart Editor open on a game of that shelf (app.open_studio()); `what`: "one" (the picked colour), "labels",
    "shuffle". The SP bench deals with apply(app.studio, "shuffle", change_own=True), then app.close_studio()."""
    from . import cart_shuffle, sorting
    th = st.theme
    words = dict((w, n) for w, n, _ in choices(st)).get(what, "Shuffle")      # (a bench may deal without the row offering it)
    follow, own = games(st)
    change = follow + (own if change_own else [])
    cart_games = dict(th.cart_games or {})

    def clear(key) -> None:
        rest = {k: v for k, v in cart_games.pop(key, {}).items() if k not in OWN_KEYS}
        if rest:
            cart_games[key] = rest
        cart_shuffle.picked(th, key)
    if what == "shuffle":
        from .studio import SHELL_COLOURS
        hexes = [v for _, v in SHELL_COLOURS if v.startswith("#")]
        before = None
        for g in sorting.sort_games(change, "az"):
            clear(g.key)
            pick = st.rng.choice([h for h in hexes if h != before])
            before = pick
            cart_games[g.key] = {**cart_games.get(g.key, {}), "colour": pick, "finish": "solid", SHUFFLED: True}
    else:
        name, value, finish = st.pick
        value = "label" if what == "labels" else value
        systems = dict(th.cart_systems or {})
        for sid in sorted({g.system.id for g in change} | {st.game.system.id}):
            entry = {k: v for k, v in systems.pop(sid, {}).items() if k not in ("colour", "finish", "hsv")}
            if value != "original":                      # Auto: as drawn
                entry["colour"] = value
                entry["finish"] = finish or st.finish() or "solid"
                if entry["finish"] == "default":
                    entry["finish"] = "solid"
            if entry:
                systems[sid] = entry
            cart_shuffle.picked(th, cart_shuffle.SYSTEM + sid)
        th.cart_systems = systems
        for g in change:
            clear(g.key)
    th.cart_games = cart_games
    st.row_ask = None
    st._set()                                              # saves the theme once
    art = st.app.renderer.art
    for g in follow + own:
        art.forget(g.key)
    st.app.sounds.play("select")
    note = f"{len(change)} cart{'s' if len(change) != 1 else ''}: {words}"
    if what == "shuffle":                # the dealt shells made now, behind "Shuffling...", as the shape Shuffle does (SP check
        from . import shuffle_prep       # 2026-12-02: else 5 tints of ~94 ms each while the shelf scrolled, worst frame 133 ms)
        shuffle_prep.prepare(st.app, list(change), note)
    else:
        st.app.notify(note)
    return len(change)


def action(st, a: str) -> bool:
    """The row's keys (and its question's); True = taken. Up leaves the row for the chips."""
    snd = st.app.sounds.play
    if st.row_ask is not None:
        if a in ("left", "right"):
            st.ask_sel = 1 - st.ask_sel
            snd("move")
        elif a == "a":
            apply(st, st.row_ask, change_own=st.ask_sel == 1)
        elif a == "b":
            st.row_ask = None
            snd("back")
        return True
    n = len(choices(st))
    if a in ("left", "right"):
        st.row = (st.row + (1 if a == "right" else -1)) % n
        snd("move")
    elif a == "up":
        _to_chips(st)
        snd("move")
    elif a == "a":
        choose(st)
    elif a == "b":
        _to_chips(st)
        snd("back")
    return True


def _to_chips(st) -> None:
    st.row = None
    st.try_colour(st.shell_items()[min(st.grid, len(st.shell_items()) - 1)])       # (where the ring is, that shows)


def hints(st) -> list:
    if st.row_ask is not None:
        return [("B", "Cancel"), ("A", "OK")]
    return [("B", "Back"), ("A", "Use it")]


# -- the drawing --------------------------------------------------------------------------------------------------------------------

def _icon(c, kind, x, y, r, rgb) -> None:
    if kind == "one":
        pygame.draw.circle(c, rgb or (44, 46, 58), (x, y), r)
        pygame.draw.circle(c, ml.CREAM, (x, y), r, max(1, P(1)))
    elif kind == "labels":                                   # a little label in three colours
        rect = pygame.Rect(x - r, y - int(r * 0.8), 2 * r, int(1.6 * r))
        pygame.draw.rect(c, ml.CREAM, rect, border_radius=max(1, P(2)))
        third = max(1, (rect.w - P(4)) // 3)
        for k, col in enumerate(((200, 60, 60), (60, 150, 90), (70, 100, 210))):
            pygame.draw.rect(c, col, (rect.x + P(2) + k * third, rect.y + P(2), third, rect.h - P(4)))
    elif kind == "shuffle":                                  # three dots of different colours, fanned
        import math
        for k, col in enumerate(((232, 88, 42), (42, 158, 90), (106, 72, 184))):
            a = math.radians(-90 + k * 120)
            pygame.draw.circle(c, col, (x + int(r * 0.5 * math.cos(a)), y + int(r * 0.5 * math.sin(a))), int(r * 0.62))


def draw(c, st, y: int) -> None:
    """The row (or its question) with its small title at `y` (real pixels), centred in the editor's panel."""
    from . import pointer, studio
    from .art import ellipsize, font, text
    mid = P(studio.PANEL_MID) + studio._off(c)
    on_row = st.row is not None or st.row_ask is not None
    follow, own = games(st)
    total = len(follow) + len(own)
    if st.row_ask is not None:
        title = f"{len(own)} {'has' if len(own) == 1 else 'have'} {'its' if len(own) == 1 else 'their'} own colour. {'It' if len(own) == 1 else 'Them'} too?"
        items = [(None, "Keep theirs" if len(own) > 1 else "Keep its", None), (None, f"All {total}", None)]
        sel = st.ask_sel
    else:
        title = f"Whole shelf ({total} cart{'s' if total != 1 else ''}):"
        items = choices(st)
        sel = st.row
    t = text(P(15), title, ml.GREY if on_row else (110, 112, 124))
    c.blit(t, (mid - t.get_width() // 2, y))
    hh, gap, pad, r = P(34), P(5), P(8), P(7)         # (owner: the row on one line at the SP's size, the text not smaller)
    room = P(720 - studio.PANEL_X) - P(12)
    size = P(15)

    def width(kind, words) -> int:
        return pad * 2 + (2 * r + P(4) if kind else 0) + font(size).size(words)[0]
    widths = [width(k, w) for k, w, _ in items]
    extra = sum(widths) + gap * (len(items) - 1) - room
    if extra > 0 and items[0][0] == "one":                   # (every Shell colour name fits; a longer console preset's is shortened)
        kind, words, rgb = items[0]
        keep = max(P(30), font(size).size(words)[0] - extra)
        items[0] = (kind, ellipsize(words, font(size), keep), rgb)
        widths[0] = width(kind, items[0][1])
    x = mid - (sum(widths) + gap * (len(items) - 1)) // 2
    yy = y + t.get_height() + P(5)
    for i, ((kind, words, rgb), w) in enumerate(zip(items, widths)):
        rect = pygame.Rect(x, yy, w, hh)
        chosen = on_row and i == sel
        pygame.draw.rect(c, ml.CREAM if chosen else (40, 42, 54), rect, border_radius=hh // 2)
        if not chosen:
            pygame.draw.rect(c, (70, 72, 86), rect, max(1, P(1)), border_radius=hh // 2)
        ink = ml.INK if chosen else (ml.CREAM if on_row else (120, 122, 134))
        lab = text(size, words, ink)
        lx = rect.x + pad
        if kind:
            _icon(c, kind, lx + r, rect.centery, r, rgb)
            lx += 2 * r + P(4)
        c.blit(lab, (lx, rect.centery - lab.get_height() // 2))
        pointer.hit(rect, "press", (lambda i=i: _pressed(st, i)))
        x += w + gap


def _pressed(st, i: int) -> None:
    """A click / tap on a button of the row (or of its question)."""
    if st.row_ask is not None:
        st.ask_sel = i
        apply(st, st.row_ask, change_own=i == 1)
        return
    st.to_row(i)
    choose(st)
