"""Where each frame's time goes, part by part, while it is turned on (owner-approved, 2026-12-04: would the SP's spare
display-engine layers, e.g. the bottom bar on a layer of its own, speed up the shelf's animations? Measured first).

Off unless turned on, and then it costs nothing but an empty call at each cut (under a microsecond a frame on the PC):
  * on the handheld: the remote command `frames on` (remote_cmd.py; the SP operator's driver tools/dev/sp_frame_parts.py sends
    it), `frames off` writes the CSV (/tmp/cartshelf_frames.csv) and turns it off;
  * anywhere: CARTSHELF_FRAME_TIMES=<file.csv> in the environment at start; the CSV is written when CartShelf ends.

A frame is cut into consecutive parts, each the time since the cut before (so they add up to the frame):
  wait          the frame-rate wait / waiting for a press (App._wait), before the frame's work
  update        input and App.update
  background    the background picture, the desk's stickers, the still shelf / plank (Renderer._scene)
  bar_back      the bottom bar's back half (bars.draw_bar_back)
  covers        the consoles (Systems page) or the shelf's carts (shelf_fx.draw_media), the real shelf's board among them
  text          titles, the shelf name, hints, dots, the time chip
  top_bar       the header: clock, battery, status
  bar_front     the bottom bar's front half (bars.draw_bar_front)
  fade          the launch fade's veil
  page          whatever the frame drew instead of the scene, or after it, before the overlays: a menu's kept backdrop, the
                cart studio, search, the keyboard ...
  overlays      the menu panel, a toast, the level card, the remote status (Renderer._overlays)
  render_rest   the rest of App.render (e.g. a frame with nothing to draw)
  present_blit  the canvas onto the window (App._present, before the flip)
  flip          pygame.display.flip
  after         the rest of the step (perf bookkeeping)
And two columns "of which" (counted inside the parts above, on the main thread only, outermost call only):
  art           a cart built (art.render_media), a picture decoded (pygame.image.load), smooth resizes
  board         the real shelf's board (wall_scene.draw_board)
Per frame also: when it began (time.monotonic, the same clock as any other process on the device: the driver's phases are
joined by it), what was on screen (remote_cmd.screen), the running effects, whether it moved, carts drawn / built, the CPU clock
(read once a second), and why it was drawn (redraw.py: "skip" = not drawn, the same picture again).

Changed regions (the owner, 2026-12-04: "what about things that get redrawn the most on their own layers?"): a second mode,
`frames regions` (start(..., regions=path)), compares each frame pushed to the screen with the one before, on a TILE x TILE grid,
just before the flip. The changed tiles are joined into regions (4-connected), and each region is classed:
  move:DX:DY    the same pixels as last frame, moved (found in the frame before, shifted; checked on sample rows)
  near:DX:DY    nearly the same pixels, moved (sample rows within a few levels of the frame before, shifted: a move by a
                fraction of a pixel, or a move with a little redrawn on top; large regions only)
  fade:K        last frame's pixels times K plus a constant colour (a veil / a fade to or from one colour)
  new           anything else (newly drawn pixels: a cart built, a glow's new step, text, a fade over a picture)
Its rows go to their own CSV (REGION_COLUMNS). The compare costs a few ms a frame (a copy of the frame, row compares), so it
runs in its own pass: its time is taken out of the frame's parts, but the frames come slower, so that pass's timing isn't kept
for the tables (written apart: REGION_PASS_CSV).
"""
from __future__ import annotations

import csv
import logging
import os
import threading
import time
from pathlib import Path

from . import frame_deep, safe_fs

log = logging.getLogger(__name__)

PARTS = ("wait", "update", "background", "bar_back", "covers", "text", "top_bar", "bar_front", "fade", "page", "overlays",
         "render_rest", "present_blit", "flip", "after")
OF_WHICH = ("art", "board")
COLUMNS = ("t", "total_ms", "work_ms") + tuple(p + "_ms" for p in PARTS) + tuple(p + "_ms" for p in OF_WHICH) + (
    "screen", "fx", "moving", "drawn", "built", "mhz", "redraw")
DEVICE_CSV = "/tmp/cartshelf_frames.csv"
REGIONS_CSV = "/tmp/cartshelf_regions.csv"
REGION_PASS_CSV = "/tmp/cartshelf_frames_regionpass.csv"
TILE = 16
REGION_COLUMNS = ("t", "screen", "fx", "tiles_changed", "share", "regions", "tiles")
MAX_REGIONS = 12              # a frame's regions kept, the largest first (the rest only counted: "+N more")
LIMIT = 40000                 # frames kept at most (about 11 minutes at 60 a second): past it, the rest isn't kept
ENV = "CARTSHELF_FRAME_TIMES"

_rec = None                   # the Recorder while turned on


class Recorder:
    def __init__(self, path, limit: int = LIMIT, clock=time.perf_counter):
        self.path = Path(path)
        self.limit = limit
        self.clock = clock
        self.rows: list = []
        self.dropped = 0
        self.parts: dict = {}
        self.extra = {k: 0.0 for k in OF_WHICH}
        self.began = self.last = None
        self.mono = 0.0
        self.depth = 0
        self.mhz, self._mhz_at = "", -1.0
        self.main = threading.get_ident()
        self._undo: list = []
        self.regions = None           # Regions in the region mode
        self.deep = None              # frame_deep.Deep in the deep mode

    # -- a frame ------------------------------------------------------------------------------------------------------------
    def begin(self) -> None:
        self.began = self.last = self.clock()
        self.mono = time.monotonic()
        self.parts = {}
        for k in OF_WHICH:
            self.extra[k] = 0.0
        if self.deep is not None:
            self.deep.begin()

    def cut(self, name: str) -> None:
        if self.last is None:
            return
        now = self.clock()
        self.parts[name] = self.parts.get(name, 0.0) + (now - self.last) * 1000
        if self.deep is not None:
            self.deep.cut(name)
            own = self.clock() - now  # its own look is in no part and not in the frame
            now += own
            self.began += own
        self.last = now

    def end(self, app) -> None:
        if self.began is None:
            return
        self.cut("after")
        total = (self.last - self.began) * 1000
        if len(self.rows) >= self.limit:
            self.dropped += 1
            self.began = self.last = None
            return
        if self.mono - self._mhz_at >= 1.0:
            from .perf import cpu_mhz
            self._mhz_at = self.mono
            got = cpu_mhz()
            self.mhz = got if got is not None else ""
        row = [round(self.mono, 4), round(total, 2), round(total - self.parts.get("wait", 0.0), 2)]
        row += [round(self.parts.get(p, 0.0), 2) for p in PARTS]
        row += [round(self.extra[k], 2) for k in OF_WHICH]
        row += list(context(app)) + [self.mhz, getattr(app, "_redraw_why", "")]
        if self.deep is not None:
            row += self.deep.row(app, row[2])
        self.rows.append(row)
        self.began = self.last = None

    # -- "of which": wrappers put in only while turned on ---------------------------------------------------------------------
    def wrap(self, owner, name: str, column: str) -> None:
        real = getattr(owner, name, None)
        if real is None or getattr(real, "_frame_times", False):
            return
        rec = self

        def timed(*a, **k):
            if threading.get_ident() != rec.main or rec.depth:
                return real(*a, **k)             # another thread's, or inside one already counted
            rec.depth += 1
            t = rec.clock()
            try:
                return real(*a, **k)
            finally:
                rec.depth -= 1
                rec.extra[column] += (rec.clock() - t) * 1000
        timed._frame_times, timed.__wrapped__ = True, real       # (__wrapped__: cart_store.code_sig)
        setattr(owner, name, timed)
        self._undo.append((owner, name, real))

    def look(self, surface, app) -> None:
        """The region mode: compare the frame about to be pushed with the last; the time it takes is left out of the frame."""
        if self.regions is None or self.began is None:
            return
        t = self.clock()
        try:
            where, fx = context(app)[:2]
            self.regions.look(surface, self.mono, where, fx)
        finally:
            took = self.clock() - t
            self.began += took
            self.last += took

    def unwrap(self) -> None:
        if self.deep is not None:
            self.deep.unwrap()                   # (first: it was put round the ones below)
        for owner, name, real in reversed(self._undo):
            setattr(owner, name, real)
        self._undo.clear()

    def write(self) -> int:
        """The CSV (a .part file, then renamed); the number of frames in it."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".part")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(COLUMNS + (frame_deep.COLUMNS if self.deep is not None else ()))
            w.writerows(self.rows)
        safe_fs.replace(tmp, self.path)       # retried: Windows may hold the file a moment
        return len(self.rows)


class Regions:
    """The changed regions of each pushed frame (see the module's notes)."""

    def __init__(self, path, tile: int = TILE, limit: int = LIMIT):
        self.path = Path(path)
        self.tile = tile
        self.limit = limit
        self.prev = None
        self.size = None
        self.rows: list = []

    def look(self, surface, mono, where, fx) -> None:
        import pygame
        size = surface.get_size()
        cur = pygame.image.tobytes(surface, "RGB")
        prev, self.prev = self.prev, cur
        if prev is None or size != self.size:
            self.size = size
            return                                     # the first frame: nothing to compare with
        if len(self.rows) >= self.limit:
            return
        w, h = size
        tiles = changed_tiles(prev, cur, w, h, self.tile)
        found = []
        for box in clusters(tiles):
            x0, y0 = box[0] * self.tile, box[1] * self.tile
            x1, y1 = min(w, box[2] * self.tile), min(h, box[3] * self.tile)
            found.append(((x1 - x0) * (y1 - y0), (x0, y0, x1 - x0, y1 - y0), classify(prev, cur, w, (x0, y0, x1, y1))))
        found.sort(key=lambda f: -f[0])
        text = ";".join(f"{r[0]},{r[1]},{r[2]},{r[3]},{kind}" for _, r, kind in found[:MAX_REGIONS])
        if len(found) > MAX_REGIONS:
            text += f";+{len(found) - MAX_REGIONS} more"
        tw = (w + self.tile - 1) // self.tile
        th = (h + self.tile - 1) // self.tile
        bits = 0
        for tx, ty in tiles:
            bits |= 1 << (ty * tw + tx)
        self.rows.append([round(mono, 4), where, fx, len(tiles), round(len(tiles) / (tw * th), 4), text,
                          format(bits, "x") if bits else "0"])

    def write(self) -> int:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".part")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(REGION_COLUMNS)
            w.writerows(self.rows)
        safe_fs.replace(tmp, self.path)       # retried: Windows may hold the file a moment
        return len(self.rows)


def changed_tiles(prev: bytes, cur: bytes, w: int, h: int, tile: int = TILE) -> set:
    """{(tx, ty)} of the TILE x TILE tiles with any pixel changed (RGB bytes, w x h): whole rows first, tiles only in rows that
    changed."""
    row = w * 3
    step = tile * 3
    tw = (w + tile - 1) // tile
    out = set()
    for y in range(h):
        a = y * row
        if prev[a:a + row] == cur[a:a + row]:
            continue
        ty = y // tile
        for tx in range(tw):
            if (tx, ty) in out:
                continue
            s = a + tx * step
            e = min(a + row, s + step)
            if prev[s:e] != cur[s:e]:
                out.add((tx, ty))
    return out


def clusters(tiles: set) -> list:
    """The 4-connected groups of tiles, each as its bounding box in tiles (tx0, ty0, tx1, ty1), end exclusive."""
    left = set(tiles)
    out = []
    while left:
        start = left.pop()
        todo = [start]
        x0 = x1 = start[0]
        y0 = y1 = start[1]
        while todo:
            x, y = todo.pop()
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n in left:
                    left.discard(n)
                    todo.append(n)
        out.append((x0, y0, x1 + 1, y1 + 1))
    return out


SAMPLE_ROWS = 12
SEG = 48                      # pixels of a sample row looked for in the frame before
MAX_DY = 96
MAX_DX = 200                  # a frame's move at most (a farther match is a repeat in the picture, not a move)
NEAR = 64                     # near moves: shifts up to this, in large regions (at least NEAR_AREA pixels)
NEAR_AREA = 64 * 32
NEAR_ERR = 6.0                # mean level difference still "the same pixels"


def classify(prev: bytes, cur: bytes, w: int, box) -> str:
    """"move:DX:DY", "fade:K" or "new" for the changed box (x0, y0, x1, y1) of two RGB frames w pixels wide."""
    moved = _moved(prev, cur, w, box)
    if moved is not None:
        return f"move:{moved[0]}:{moved[1]}"
    k = _faded(prev, cur, w, box)
    if k is not None:
        return f"fade:{k:.2f}"
    near = _near(prev, cur, w, box)
    if near is not None:
        return f"near:{near[0]}:{near[1]}"
    return "new"


def _rows(box) -> list:
    x0, y0, x1, y1 = box
    n = min(SAMPLE_ROWS, y1 - y0)
    return sorted({y0 + (i * (y1 - y0)) // n + (y1 - y0) // (2 * n) for i in range(n)}) if n else []


def _moved(prev, cur, w, box):
    """(dx, dy) when most sample rows of the box are last frame's pixels shifted by one same (dx, dy) != (0, 0)."""
    x0, y0, x1, y1 = box
    row = w * 3
    h = len(cur) // row
    n = min(SEG, x1 - x0)
    if n < 4:
        return None
    xs = x0 + (x1 - x0 - n) // 2
    votes: dict = {}
    usable = []
    for y in _rows(box):
        seg = cur[y * row + xs * 3:y * row + (xs + n) * 3]
        if seg == seg[:3] * n:
            continue                                   # one colour: matches anywhere, tells nothing
        usable.append((y, seg))
        line = prev[y * row:(y + 1) * row]
        i = line.find(seg)
        while i != -1 and i % 3:
            i = line.find(seg, i + 1)
        if i != -1 and i // 3 != xs and abs(xs - i // 3) <= MAX_DX:
            d = (xs - i // 3, 0)
            votes[d] = votes.get(d, 0) + 1
            continue
        for dy in range(1, MAX_DY + 1):
            hit = None
            for d in (dy, -dy):
                py = y - d
                if 0 <= py < h and prev[py * row + xs * 3:py * row + (xs + n) * 3] == seg:
                    hit = d
                    break
            if hit is not None:
                votes[(0, hit)] = votes.get((0, hit), 0) + 1
                break
    if not usable or not votes:
        return None
    best, got = max(votes.items(), key=lambda kv: kv[1])
    return best if got >= max(2, 0.6 * len(usable)) else None


def _near(prev, cur, w, box):
    """(dx, dy), one of them 0, |d| <= NEAR, when 4 sample rows of a large box are within NEAR_ERR levels of the frame before
    shifted by it (every 4th level compared): the best such shift, if it beats no shift clearly."""
    x0, y0, x1, y1 = box
    if (x1 - x0) * (y1 - y0) < NEAR_AREA:
        return None
    row = w * 3
    h = len(cur) // row
    n = min(SEG, x1 - x0 - 2 * NEAR)
    if n < 8:
        return None
    xs = x0 + (x1 - x0 - n) // 2
    ys = [y for y in _rows(box)][::3][:4]

    def err(dx, dy):
        total = count = 0
        for y in ys:
            py = y - dy
            if not 0 <= py < h:
                return 1e9
            a = cur[y * row + xs * 3:y * row + (xs + n) * 3:4]
            b = prev[py * row + (xs - dx) * 3:py * row + (xs - dx + n) * 3:4]
            if len(a) != len(b):
                return 1e9
            total += sum(abs(p - q) for p, q in zip(a, b))
            count += len(a)
        return total / count if count else 1e9
    still = err(0, 0)
    best = None
    for d in range(1, NEAR + 1):
        for cand in ((d, 0), (-d, 0), (0, d), (0, -d)):
            if cand[0] and not (x0 <= xs - cand[0] and xs - cand[0] + n <= w):
                continue
            e = err(*cand)
            if best is None or e < best[0]:
                best = (e, cand)
    if best is not None and best[0] <= NEAR_ERR and best[0] < still / 2:
        return best[1]
    return None


def _faded(prev, cur, w, box):
    """K when the box's pixels are last frame's times K plus one constant colour (a veil, a fade to / from a colour)."""
    x0, y0, x1, y1 = box
    row = w * 3
    ps, cs = [], []
    gx = max(1, (x1 - x0) // 16)
    gy = max(1, (y1 - y0) // 16)
    for y in range(y0, y1, gy):
        for x in range(x0, x1, gx):
            i = y * row + x * 3
            ps.extend(prev[i:i + 3])
            cs.extend(cur[i:i + 3])
    n = len(ps)
    if n < 12:
        return None
    mp, mc = sum(ps) / n, sum(cs) / n
    vp = sum((p - mp) ** 2 for p in ps) / n
    if vp < 100:
        return None                                    # last frame's pixels too even to tell a fade from new pixels
    k = sum((p - mp) * (c - mc) for p, c in zip(ps, cs)) / n / vp
    b = mc - k * mp
    err = sum(abs(c - (k * p + b)) for p, c in zip(ps, cs)) / n
    return k if err <= 3.0 and abs(k - 1) > 0.02 and -0.05 < k < 1.6 else None


def context(app) -> tuple:
    """(screen, effects, moving, carts drawn, built) for a frame's row."""
    try:
        from .remote_cmd import screen
        where = screen(app)
    except Exception:  # noqa: BLE001 - a half-made app (tests)
        where = "?"
    items = getattr(getattr(app, "fx", None), "items", None) or []
    fx = "+".join(sorted({getattr(e, "kind", "?") for e in items}))
    art = getattr(getattr(app, "renderer", None), "art", None)
    moving = int(bool(getattr(app, "animating", False)))
    return where, fx, moving, getattr(art, "drawn_last", ""), getattr(art, "built_last", "")


# -- the switch ----------------------------------------------------------------------------------------------------------------

def on() -> bool:
    return _rec is not None


def start(path=DEVICE_CSV, limit: int = LIMIT, regions=None, deep: bool = False) -> Recorder:
    """Turn it on (again: a fresh recording). The "of which" wrappers go in now and come out at stop(). `regions`: a CSV path
    for the changed regions too (the region mode). `deep`: frame_deep's columns too."""
    global _rec
    if _rec is not None:
        _rec.unwrap()
    rec = Recorder(path, limit)
    if regions:
        rec.regions = Regions(regions, limit=limit)
    import pygame
    from . import art, wall_scene
    rec.wrap(art, "render_media", "art")
    rec.wrap(pygame.image, "load", "art")
    rec.wrap(pygame.transform, "smoothscale", "art")
    rec.wrap(wall_scene, "draw_board", "board")
    if deep:
        rec.deep = frame_deep.Deep()
        rec.deep.wrap_all()
    _rec = rec
    log.info("frame times on: %s", rec.path)
    return rec


def stop(write: bool = True) -> tuple:
    """Turn it off; (frames written, path, frames past the limit). Nothing written when it was off. The region mode's CSV
    is written too (regions_written() says where)."""
    global _rec, _last_regions
    rec, _rec = _rec, None
    _last_regions = None
    if rec is None:
        return 0, None, 0
    rec.unwrap()
    n = rec.write() if write else 0
    if rec.regions is not None and write:
        _last_regions = (rec.regions.write(), rec.regions.path)
    log.info("frame times off: %d frames -> %s (%d past the limit)", n, rec.path, rec.dropped)
    return n, rec.path, rec.dropped


_last_regions = None


def regions_written():
    """(rows, path) of the region CSV the last stop() wrote, or None."""
    return _last_regions


def push_times(n: int = 30) -> dict:
    """What pushing the frame to the screen costs on its own, the screen unchanged: n full flips, n pushes of a 64 x 64
    square, n of a full-width 48-pixel strip (pygame.display.update with a rect). {name: (median ms, p95 ms)}."""
    import pygame
    surf = pygame.display.get_surface()
    if surf is None:
        return {}
    w, h = surf.get_size()
    tests = (("flip", pygame.display.flip),
             ("rect64", lambda: pygame.display.update(pygame.Rect(0, 0, min(64, w), min(64, h)))),
             ("strip48", lambda: pygame.display.update(pygame.Rect(0, max(0, h - 48), w, min(48, h)))))
    out = {}
    for name, fn in tests:
        times = []
        for _ in range(n):
            t = time.perf_counter()
            fn()
            times.append((time.perf_counter() - t) * 1000)
        times.sort()
        out[name] = (round(times[len(times) // 2], 3), round(times[min(len(times) - 1, int(len(times) * 0.95))], 3))
    return out


def from_env() -> None:
    """CARTSHELF_FRAME_TIMES=<file.csv>: on from the start (written at App's end)."""
    path = os.environ.get(ENV)
    if path:
        start(path)
    elif frame_deep.asked():                 # (/tmp/cartshelf_frames_deep, for the start after a game)
        start(frame_deep.CSV, deep=True)


# -- the calls in the frame (each an empty call while off) ---------------------------------------------------------------------

def begin() -> None:
    if _rec is not None:
        _rec.begin()


def cut(name: str) -> None:
    if _rec is not None:
        _rec.cut(name)


def end(app) -> None:
    if _rec is not None:
        _rec.end(app)


def look(surface, app) -> None:
    """Just before the flip: the region mode's compare (nothing unless that mode is on)."""
    if _rec is not None and _rec.regions is not None:
        _rec.look(surface, app)
