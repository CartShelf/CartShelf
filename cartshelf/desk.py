"""Desk stickers and the desk editor's workings (owner, 2026-11-22: stickers to customise the desk;
chose mock-up A "free placement"). The UI session draws it all (desk_look.py: draw_stickers,
draw_editor); this file is how it works.

- `Placement`: one sticker on the desk: which sticker, centre x / y (px, multiples of GRID), angle
  (degrees, 15 deg steps), peel (corner folded back).
- `load` / `save`: <data_dir>/desk.json, its own file so theme presets never wipe the layout. What older builds don't know (sizes, the
  upright phone's own places: `Upright`, `load_upright`) is kept twice: under "more" there (so a backup carries it, also to an old build) and
  in desk_more.json, which an old build never touches: its save drops "more" from desk.json, the copy brings it back.
- `Editor`: the editor screen's state (field names agreed with desk_look: placements, selected,
  held, sheet, sheet_sel, message). `action(a)` handles a button and returns "close" when done.

Buttons (agreed with the owner via the UI session):
- Sheet open (along the bottom, the five stickers): Left / Right choose, A takes it: a new sticker
  appears mid-desk, held (one already on the desk is lifted instead: each sticker once), Up / SELECT /
  B close the sheet.
- Holding a sticker: D-pad moves it GRID px a press, faster while held down (crosses the desk in
  about a second), L / R turn 15 deg, L2 / R2 smaller / bigger, X folds / unfolds the corner, A sets it down, Y removes it.
- Nothing held: D-pad selects the nearest sticker that way (Down past the lowest one opens the
  sheet), A lifts the selected one, X peel, Y remove, SELECT opens the sheet.
- B (sheet closed) or START: done; leaving saves if anything changed.

Posters (owner, 2026-11-25; poster.py): the sheet's last tile, "Poster", opens the picker: "Rotating" first, then every game
that has art of its own. Left / Right choose (L / R ten at a time), A puts it up (held, like a new sticker), B / Up back to the
stickers. A poster is a placement named "poster:..." and moves, turns (5 deg steps), sizes and is removed like a sticker; it
doesn't peel. Turning (owner, 2026-11-25: "rotate them if needed"): L / R as always, SELECT while holding one = straight again,
the mouse wheel over the editor turns the chosen one (pointer.py), two fingers on a phone as before. At most poster.MAX. Saved under "more" (an older build keeps them and shows none).
PC and phone (landscape) only: `posters` False (the handheld, an upright phone's places) hides the tile.
"""
from __future__ import annotations

import json
import logging
import os
import time
from .record import asdict, record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

log = logging.getLogger(__name__)

STICKERS = ("heart", "star5", "rocket", "ghost", "alien")   # the owner-approved five, each once
GRID = 8
LEFT, RIGHT, TOP, BOTTOM = 40, 680, 40, 360    # centres: the whole sticker (~70 px) on screen, above the title line
TURN = 15
SMALLEST, LARGEST, SIZE_STEP = 0.6, 2.0, 0.1    # a sticker's size (owner, 2026-11-23: 60 to 200 %)
HALF = 35                                       # a bigger one keeps this x (size - 1) further from the edges
FULL = 1000                                     # Upright places: 0..FULL of the free way across and down
# held D-pad: px per repeat, by how many repeats in a row (input repeats ~14 a second, so the last
# step crosses the 672 px desk in about a second)
GLIDE = ((0, GRID), (3, 2 * GRID), (6, 4 * GRID), (9, 6 * GRID))
HELD_GAP = 0.15     # presses further apart than this are taps, not a held D-pad: the run starts over
START = (360, 200)                                          # where a new sticker appears
POSTER = "poster"                                           # the sheet's tile that opens the poster picker
POSTER_TURN = 5                                             # posters turn in smaller steps (owner: "rotate them if needed")


def snap(v: float, lo: int, hi: int) -> int:
    return int(max(lo, min(hi, round(v / GRID) * GRID)))


def a_size(v) -> float:
    """Any saved value -> a size in steps; what isn't a number = 1.0."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return 1.0
    return round(max(SMALLEST, min(LARGEST, round(max(0, min(9, v)) / SIZE_STEP) * SIZE_STEP)), 1)


@record
class Placement:
    sticker: str
    x: int
    y: int
    angle: int = 0
    peel: bool = False
    size: float = 1.0

    def clamp(self) -> "Placement":
        from .poster import is_poster
        self.size = a_size(self.size)
        if is_poster(self.sticker):                            # its centre stays on the desk; it turns all the way round
            self.x, self.y = snap(self.x, LEFT, RIGHT), snap(self.y, TOP, BOTTOM)
            self.angle = int(round(int(self.angle) / POSTER_TURN) * POSTER_TURN) % 360
            self.peel = False
            return self
        more = round(HALF * max(0.0, self.size - 1))
        self.x = snap(self.x, LEFT + more, RIGHT - more)
        self.y = snap(self.y, TOP + more, BOTTOM - more)
        self.angle = int(round(int(self.angle) / TURN) * TURN) % 360
        return self


class Upright(Placement):
    """A sticker on an upright phone's desk: x, y = 0..FULL of the free way there (android/desk_touch.py's band), so every screen
    has a legal place for it."""

    def clamp(self) -> "Upright":
        self.size = a_size(self.size)
        self.x, self.y = (int(max(0, min(FULL, round(v)))) for v in (self.x, self.y))
        self.angle = int(round(int(self.angle) / TURN) * TURN) % 360
        return self


def path_for(data_dir) -> Path:
    return Path(data_dir) / "desk.json"


def _read(path: Path, keeps: bool = False) -> dict:
    from . import safe_fs
    try:
        raw = safe_fs.read_json(path, keeps)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("%s unreadable, no stickers: %s", path.name, exc)
        return {}
    return raw if isinstance(raw, dict) else {}


def _more(path: Path, raw: dict) -> dict:
    """The sizes and upright places: desk.json's own, else (an older build saved it) the copy beside it."""
    return raw["more"] if isinstance(raw.get("more"), dict) else _read(path.with_name("desk_more.json"))


def refresh(path: Path) -> None:
    """At the start and after a restore: the copy is as desk.json's own, so a later save by an older build brings back nothing stale."""
    more, copy = _read(path).get("more"), path.with_name("desk_more.json")
    if not isinstance(more, dict) or (copy.exists() and _read(copy) == more):
        return
    try:
        _write(copy, more)
    except OSError as exc:
        log.warning("the stickers' copy wasn't refreshed: %s", exc)


def _write(path: Path, what: dict) -> None:
    from . import safe_fs
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(what, indent=1), encoding="utf-8")
    safe_fs.replace(tmp, path)   # retried: Windows may hold the file a moment


def _list(items, kind, posters: bool = False) -> list:
    """`posters`: the list is desk.json's posters (each with its size), not its stickers."""
    from .own_stickers import is_own
    from .poster import MAX, is_poster
    out, seen = [], set()
    for item in items if isinstance(items, list) else []:
        try:
            p = kind(str(item["sticker"]), int(item["x"]), int(item["y"]),
                     int(item.get("angle", 0)), bool(item.get("peel", False)),
                     item.get("size", 1.0) if (kind is Upright or posters) else 1.0).clamp()
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            continue
        ok = is_poster(p.sticker) and len(out) < MAX if posters else (p.sticker in STICKERS or is_own(p.sticker))   # (own: own_stickers.py)
        if ok and p.sticker not in seen:   # each sticker (and poster) once
            seen.add(p.sticker)
            out.append(p)
    return out


def load(path: Path) -> list:
    raw = _read(path, keeps=True)
    more = _more(path, raw)
    out, sizes = _list(raw.get("stickers"), Placement), more.get("sizes")
    for p in out if isinstance(sizes, dict) else ():
        p.size = sizes.get(p.sticker, 1.0)
        p.clamp()
    return out + _list(more.get("posters"), Placement, posters=True)


def stickers_only(placements) -> list:
    """Without the posters (the handheld, an upright phone's places)."""
    from .poster import is_poster
    return [p for p in placements if not is_poster(p.sticker)]


def load_upright(path: Path) -> list | None:
    """None = none of its own yet: the desk's stickers show (`as_upright`)."""
    more = _more(path, _read(path))
    return _list(more["upright"], Upright) if isinstance(more.get("upright"), list) else None


def as_upright(placements: list) -> list:
    """The desk's stickers spread over an upright phone's band, until it has places of its own."""
    return [Upright(p.sticker, round((p.x - LEFT) * FULL / (RIGHT - LEFT)), round((p.y - TOP) * FULL / (BOTTOM - TOP)), p.angle, p.peel,
                    p.size).clamp() for p in stickers_only(placements)]


def save(path: Path, placements: list, upright: list | None = None) -> None:
    """`upright` None = the saved upright places stay. Keys this build doesn't know are kept."""
    from . import safe_fs
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        from .poster import is_poster
        raw = _read(path)
        more = dict(_more(path, raw))
        posters = [p for p in placements if is_poster(p.sticker)]
        placements = stickers_only(placements)
        more["sizes"] = {p.sticker: p.size for p in placements if p.size != 1.0}
        more["posters"] = [asdict(p) for p in posters]
        if upright is not None:
            more["upright"] = [asdict(p) for p in upright]
        more = {k: v for k, v in more.items() if v or k not in ("sizes", "posters")}
        data = {k: v for k, v in raw.items() if k not in ("version", "stickers", "more")}
        data = {"version": 1, "stickers": [{k: v for k, v in asdict(p).items() if k != "size"} for p in placements], **data}
        copy = path.with_name("desk_more.json")
        files = [(path, data)]
        if more or "more" in raw or copy.exists():          # (nothing new used: the file is as it always was)
            data["more"] = more                             # also empty: else the copy would bring the old ones back
            files.insert(0, (copy, more))
        for to, what in files:
            try:
                _write(to, what)
            except OSError as exc:
                if to == path:
                    raise
                log.warning("the stickers' copy wasn't written: %s", exc)       # desk.json has it all
        safe_fs.save_worked(path)
    except OSError as exc:
        log.error("could not save desk.json: %s", exc)
        safe_fs.save_failed(path)


class Editor:
    """The desk editor (Theme > Desk stickers)."""

    def __init__(self, placements: list, clock=time.monotonic, field=None, posters=None, own=()):
        """`posters`: the game keys that have art, for the picker (poster.Source.order); None = no posters here (the handheld,
        an upright phone's places): the sheet has the stickers only."""
        self.clock = clock
        self.field = field                        # an upright phone's free band (android/desk_touch.py); None = the desk as always
        self.kind = Placement if field is None else Upright
        self.start = START if field is None else (FULL // 2, FULL // 2)
        self.posters = None if field is not None else posters
        self.own = list(own or ())                 # the user's own stickers (own_stickers.names(), read as the editor opens)
        if self.posters is None:
            placements = stickers_only(placements)
        self.placements = [self.kind(**asdict(p)) for p in placements]
        self.picking = False                     # the poster picker is open
        self.pick_sel = 0
        self.selected = None if not self.placements else self._nearest_to(*self.start)
        self.held = False
        self.sheet = not self.placements          # an empty desk opens on the sheet
        self.sheet_sel = 0
        self.message = ""
        self.changed = False
        self._run = (None, 0, 0.0)                # (direction, presses in a row, when) for gliding

    @property
    def chosen(self) -> Placement | None:
        return self.placements[self.selected] if self.selected is not None else None

    def placed(self, sticker: str) -> bool:
        return any(p.sticker == sticker for p in self.placements)

    @property
    def sheet_items(self) -> list:
        """The sheet's tiles: the five stickers, the user's own (own_stickers.py), then "Poster" where posters can go."""
        return list(STICKERS) + self.own + ([POSTER] if self.posters is not None else [])

    @property
    def pick_items(self) -> list:
        """The poster picker's choices: "Rotating" (a new one), then each game with art (its poster name)."""
        from .poster import ROTATING, for_game
        return [ROTATING] + [for_game(k) for k in (self.posters or ())]

    def poster_count(self) -> int:
        from .poster import is_poster
        return sum(is_poster(p.sticker) for p in self.placements)

    # -- buttons ---------------------------------------------------------------------------

    def action(self, a: str):
        self.message = ""
        if a not in ("up", "down", "left", "right"):
            self._run = (None, 0, 0.0)
        if a == "start":
            self.held, self.sheet = False, False
            return "close"
        if self.picking:
            return self._pick_action(a)
        if self.sheet:
            return self._sheet_action(a)
        if self.held:
            return self._held_action(a)
        return self._free_action(a)

    def _sheet_action(self, a: str):
        items = self.sheet_items
        self.sheet_sel %= len(items)
        if a in ("left", "right"):
            self.sheet_sel = (self.sheet_sel + (1 if a == "right" else -1)) % len(items)
        elif a == "a" and items[self.sheet_sel] == POSTER:
            self.picking = True
        elif a == "a":
            name = items[self.sheet_sel]
            if self.placed(name):        # each sticker once: lift the one on the desk
                self.selected = next(i for i, p in enumerate(self.placements) if p.sticker == name)
                self.message = "Already on the desk: moving it"
            else:
                self._add(name)
            self._lift()
            self.sheet = False
        elif a in ("up", "b", "select"):
            self.sheet = False
        return None

    def _pick_action(self, a: str):
        from .poster import MAX, ROTATING, new_rotating
        items = self.pick_items
        self.pick_sel = max(0, min(len(items) - 1, self.pick_sel))
        if a in ("left", "right"):
            self.pick_sel = (self.pick_sel + (1 if a == "right" else -1)) % len(items)
        elif a in ("l", "r"):
            self.pick_sel = max(0, min(len(items) - 1, self.pick_sel + (10 if a == "r" else -10)))
        elif a == "a":
            name = items[self.pick_sel]
            if name != ROTATING and self.placed(name):       # that game's poster is up already: lift it
                self.selected = next(i for i, p in enumerate(self.placements) if p.sticker == name)
                self.message = "Already up: moving it"
            elif self.poster_count() >= MAX:
                self.message = f"{MAX} posters at most: remove one first"
                return None
            else:
                self._add(new_rotating(p.sticker for p in self.placements) if name == ROTATING else name)
            self._lift()
            self.picking = self.sheet = False
        elif a in ("b", "up", "select"):
            self.picking = False                     # back to the stickers and the Poster tile
        return None

    def _held_action(self, a: str):
        p = self.chosen
        if a in ("up", "down", "left", "right"):
            now = self.clock()
            held = self._run[0] == a and now - self._run[2] <= HELD_GAP   # a repeat, not a new tap
            run = self._run[1] + 1 if held else 1
            self._run = (a, run, now)
            step = max(s for n, s in GLIDE if run - 1 >= n)
            dx = {"left": -step, "right": step}.get(a, 0)
            dy = {"up": -step, "down": step}.get(a, 0)
            if self.field is not None:
                dx, dy = self.field.way(p, dx, dy)
            p.x, p.y = p.x + dx, p.y + dy
            p.clamp()
            self.changed = True
        elif a in ("l", "r"):
            self.turn(1 if a == "r" else -1)
        elif a == "select":
            self.straighten()
        elif a in ("l2", "r2"):
            self.resize(1 if a == "r2" else -1)
        elif a == "x":
            self.fold()
        elif a == "a":
            self.held = False
        elif a == "y":
            self._remove()
        elif a == "b":                    # done: the held sticker stays where it is
            self.held = False
            return "close"
        return None

    def _free_action(self, a: str):
        if a in ("up", "down", "left", "right"):
            nxt = self._nearest_towards(a)
            if nxt is not None:
                self.selected = nxt
            elif a == "down":             # below the lowest sticker: the sheet
                self.sheet = True
        elif a == "a" and self.chosen is not None:
            self._lift()
        elif a == "x" and self.chosen is not None:
            self.fold()
        elif a == "y" and self.chosen is not None:
            self._remove()
        elif a == "select":
            self.sheet = True
        elif a == "b":
            return "close"
        return None

    # -- also a finger's (android/desk_touch.py) ----------------------------------------------

    def turn(self, steps: int):
        from .poster import is_poster
        p = self.chosen
        if p is not None:
            if is_poster(p.sticker):
                p.angle += steps * POSTER_TURN
                p.clamp()
            else:
                p.angle = (p.angle + steps * TURN) % 360
            self.changed = True

    def straighten(self):
        """Straight again (angle 0)."""
        p = self.chosen
        if p is not None:
            self.changed = self.changed or p.angle != 0
            p.angle = 0
            self.message = "Straight"

    def resize(self, steps: int):
        p = self.chosen
        if p is not None:
            was, p.size = p.size, p.size + steps * SIZE_STEP
            p.clamp()
            self.changed = self.changed or p.size != was
            self.message = f"Size {round(p.size * 100)} %"

    def fold(self):
        from .poster import is_poster
        if self.chosen is not None and is_poster(self.chosen.sticker):
            self.message = "Posters lie flat"
        elif self.chosen is not None:
            self.chosen.peel = not self.chosen.peel
            self.changed = True

    def take(self, name: str):
        """The sticker on the sheet: added mid-desk, or chosen when it's on the desk already."""
        if self.placed(name):
            self.selected = next(i for i, p in enumerate(self.placements) if p.sticker == name)
        else:
            self._add(name)

    def _add(self, name: str):
        self.placements.append(self.kind(name, *self.start).clamp())
        self.selected = len(self.placements) - 1
        self.changed = True

    # -- helpers ------------------------------------------------------------------------------

    def _lift(self):
        """Hold the selected sticker, on top of the others."""
        self.placements.append(self.placements.pop(self.selected))
        self.selected = len(self.placements) - 1
        self.held = True

    def _remove(self):
        self.placements.pop(self.selected)
        self.held = False
        self.changed = True
        self.selected = self._nearest_to(*self.start) if self.placements else None
        if not self.placements:
            self.sheet = True
        self.message = "Removed"

    def _nearest_to(self, x, y):
        return min(range(len(self.placements)),
                   key=lambda i: (self.placements[i].x - x) ** 2 + (self.placements[i].y - y) ** 2)

    def _nearest_towards(self, a: str):
        """The closest sticker in direction `a` from the selected one (a 90 deg cone, nearest by
        distance with sideways offset counting double); None if there's none that way."""
        here = self.chosen
        if here is None:
            return 0 if self.placements else None
        best, best_score = None, None
        for i, p in enumerate(self.placements):
            if i == self.selected:
                continue
            dx, dy = p.x - here.x, p.y - here.y
            along, side = {"left": (-dx, dy), "right": (dx, dy), "up": (-dy, dx), "down": (dy, dx)}[a]
            if along <= 0 or abs(side) > along:
                continue
            score = along + 2 * abs(side)
            if best_score is None or score < best_score:
                best, best_score = i, score
        return best
