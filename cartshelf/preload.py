"""Everything a shelf shows, loaded before it is shown (owner, 2026-12-22): one loading screen at
power-on and after a game, and nothing loaded on the go afterwards.

One procedure, `loading_screen`, used at power-on, when CartShelf starts again after a game, and after a game it stayed open behind. The start-up
picture stays up, its cases filling, until every cart of every shelf is in memory and the warm-up's pieces (Renderer.warm_up `later`) are
made. A press goes in at once. What is left then (after a press, after MOST_S, or carts drawn for the first time ever) goes on in the
background: one thread, giving way to the screen.

  * The carts come from the card, finished (cart_store.py), on THREADS threads; the drawing thread only takes them (`adopt`). One that isn't
    kept yet is drawn by the label threads as ever and then kept.
  * Order (`plan`): this shelf from the picked game outwards; what each other shelf shows first, nearest shelf first (`shelf_order`, the bars use it
    too); then the rest of each.
  * Memory (`room`): nothing more is loaded once less than FLOOR_MB is available on the device. That is only met by a very large
    library: about 0.3 MB a game. The carts left out are read from the card as the shelf comes near them (`ask`), and the number kept stays
    as it is then. memory_keeper.py (under 150 MB: half of the carts go) ends it for this run.
  * A game gets all of it back: CartShelf closes, or game_memory.free drops the carts and `stop` ends the threads' work.
Handhelds only (`here`): a PC and a phone start with their own pictures, sizes and memory rules."""
from __future__ import annotations

import gc
import logging
import os
import threading
import time
from collections import Counter, deque

import pygame

from . import game_memory, thread_names
from .background_work import Breather

log = logging.getLogger(__name__)

FLOOR_MB = 320.0         # so much stays available on the device: the menu itself takes up to ~90 MB more in use, and memory_keeper halves the carts under 150
THREADS = 3              # behind the loading screen; the fourth core draws it
MOST_S = 15.0            # the loading screen at most
PRESS_AFTER_S = 0.4      # a press this soon after it came up was still meant for the game
FIRST_VIEW = 7           # carts either side of the picked one that a shelf can show or reach in its first moment
BUILDS = 6               # carts being drawn for the first time at once (the label threads' queue)
FAST_BUILDS = 12         # ... behind the loading screen, where a third label thread helps (the writer has the fourth core)
DRAW_EVERY_S = 0.2       # the loading screen's picture (one costs the RG35XX SP about 20 ms of the drawing core)
LOOK_S = 0.25            # how often the memory is looked at
AGAIN_S = 1.0            # carts dropped (a colour, new art): loaded again this long after the last change
SCROLL_S = 0.6           # at most this long for the first scroll's frames, drawn unseen (first_scroll)
SCROLL_STEPS = 6         # ... this many carts to either side
SCROLL_AT = (0.8, 0.25)  # ... each at these distances still to go
FROM = 0.65              # where the bar stands when the loading begins (App.BOOT)


def piece(job, kind: str):
    """A warm-up piece with its kind (what each took is in the log)."""
    job.kind = kind
    return job


def here(app) -> bool:
    return game_memory.handheld(app.cfg) and os.environ.get("CARTSHELF_PRELOAD") != "0" and app.renderer.art.cache_dir is not None


def shelf_order(app) -> list:
    """The shelves' places in the order they are loaded: the one shown (Systems page: the console in view), then one to the right, one to
    the left, two to the right ... round the ends, as L / R goes."""
    n = len(app.shelves)
    if not n:
        return []
    at = (app.shelf_i if app.mode == "shelf" else app.home_i) % n
    out = [at]
    for d in range(1, n):
        for i in ((at + d) % n, (at - d) % n):
            if i not in out:
                out.append(i)
    return out


def room(mb: float = 0.0, available=game_memory.available_mb) -> bool:
    """May this many MB more be loaded ahead? (True where the memory can't be read.)"""
    left = available()
    return left is None or left - mb >= FLOOR_MB


def plan(app) -> list:
    """[(game, at real-life sizes)], each once, in loading order."""
    out, seen, rest = [], set(), []

    def add(shelf, games):
        real = bool(getattr(shelf, "real", False))
        for g in games:
            if g.system is not None and (g.key, real) not in seen:
                seen.add((g.key, real))
                out.append((g, real))
    for k, i in enumerate(shelf_order(app)):
        shelf = app.shelves[i]
        games = shelf.games
        if not games:
            continue
        at = max(0, min(len(games) - 1, app.state.positions.get(shelf.id, 0)))
        near = sorted(range(len(games)), key=lambda j: abs(j - at))
        near = [games[j] for j in near]
        if k == 0:
            add(shelf, near)
        else:
            add(shelf, near[:2 * FIRST_VIEW + 1])
            rest.append((shelf, near[2 * FIRST_VIEW + 1:]))
    for shelf, games in rest:
        add(shelf, games)
    return out


class Preloader:
    """One per App (app.preload), beside its ArtCache (art.finished)."""

    def __init__(self, app):
        from .cart_store import Store
        self.app, self.art = app, app.renderer.art
        self.store = Store(self.art)
        self.lock = threading.Condition()
        self.todo: deque = deque()          # (game, real): the plan's, in order
        self.asked: deque = deque()         # ... and those the shelf needs now, before them
        self.asked_keys: set = set()
        self.got: deque = deque()           # (generation, game, real, name, cart, asked): read (None: not on the card, False: not looked for), for the drawing thread
        self.absent: set = set()            # (key, real) not on the card: drawn as ever
        self.builds: deque = deque()        # ... those of the plan
        self.building: dict = {}            # key -> (game, real, label args): with the label threads
        self.names: set = set()             # every file of the library as it is (Store.tidy)
        self.order: list = []               # ... in the order they were loaded (read_ahead.py)
        self.gen = None                     # the ArtCache generation the plan is for
        self.seen = (None, None)            # ... and the generation and library it was last looked at with
        self.total = self.done = 0
        self.drawn = 0                      # ... of them not on the card: drawn
        self.busy = 0                       # threads with a cart in hand
        self.fast = False                   # behind the loading screen
        self.full = False                   # no more room: the rest as the shelf comes near it
        self.ended = True                   # nothing (more) to load ahead
        self.tidied = False
        self.changed_at = 0.0
        self.looked = float("-inf")
        self.threads: list = []
        self.breathe = Breather(self.art._scrolling, lambda: self.fast or self.art.paused or not self.threads)
        self.store.breathe = self.breathe
        self.limit = self.art.scaled_limit
        self.report = "not run yet"
        self.art.finished = self

    # -- the threads --------------------------------------------------------------------------------------------

    def _start_threads(self) -> None:
        while len(self.threads) < THREADS:
            t = threading.Thread(target=self._run, args=(len(self.threads),), name=f"carts-{len(self.threads)}", daemon=True)
            self.threads.append(t)
            t.start()

    def _next(self, n: int):
        """The next cart for thread `n` (waiting for one), or None: this thread is to end."""
        with self.lock:
            while True:
                if threading.current_thread() not in self.threads:
                    return None
                if not self.art.paused:
                    if self.asked:
                        job = (*self.asked.popleft(), True)
                        break
                    if self.todo and (self.fast or n == 0):       # (in the background one thread is enough)
                        job = (*self.todo.popleft(), False)
                        break
                self.lock.wait()
            self.busy += 1
            return self.art._gen, job

    def _run(self, n: int) -> None:
        thread_names.tag()
        while (got := self._next(n)) is not None:
            gen, (game, real, asked) = got
            name, cart = None, False
            try:
                if not asked and not self.fast:
                    self.breathe()
                name = self.store.name(game, real)
                if name is not None and (asked or not self.full) and not self.has(game, real):
                    cart = self.store.read(name)
                    if cart is not None:
                        self._stickers(game, cart[0])
            except Exception as exc:  # noqa: BLE001 - drawn as ever then
                log.warning("cart of %s not loaded ahead: %s", game.title, exc)
            with self.lock:
                self.busy -= 1
                self.got.append((gen, game, real, name, cart, asked))
                self.lock.notify_all()

    def _stickers(self, game, sizes) -> None:
        """Where the star / seal sits on a whole-cart photo (sticker_place.ahead: tens of ms in the first frame otherwise)."""
        from . import art, sticker_place
        sides = self.art.stickers(game) if self.art.stickers is not None else ()
        if sides:
            args = self.art._label_args(game)
            if args is not None and args[4] == art.PHOTO:
                sticker_place.ahead(game.system.media, str(args[0]), next(iter(sizes.values())), sides)

    # -- the drawing thread --------------------------------------------------------------------------------------

    def begin(self) -> None:
        """Load the library as it is now, from the shelf shown outwards."""
        from . import room, shadow_store
        want = plan(self.app)
        if room.STORE[0] is None or room.STORE[0].closed:
            room.STORE[0] = shadow_store.Store(self.art.cache_dir.parent / "shadows")
        with self.lock:
            self.todo = deque(want)              # (those in memory already only give their file's name)
            self.asked.clear()
            self.asked_keys.clear()
            self.gen = self.art._gen
            self.seen = (self.gen, self.app.library)
            self.absent.clear()
            self.builds.clear()
            self.building.clear()
            self.names, self.order = set(), []
            self.total, self.done, self.drawn = len(self.todo), 0, 0
            self.ended = self.tidied = False
            self.full = self.full and not self.fast
            if not self.full:
                self.art.scaled_limit = max(self.limit, 2 * len(want) + self.limit)
            self._start_threads()
            self.lock.notify_all()

    def stop(self) -> None:
        """A game starts (Stay open) or CartShelf ends: the threads end, what they still held is dropped."""
        from . import room
        room.stop_ahead()
        if room.STORE[0] is not None:
            room.STORE[0].stop()
            room.STORE[0] = None
        with self.lock:
            self.threads = []
            for q in (self.todo, self.asked, self.got, self.builds):
                q.clear()
            self.asked_keys.clear()
            self.building.clear()
            self.fast, self.ended = False, True
            self.art.scaled_limit = self.limit
            self.lock.notify_all()

    def has(self, game, real: bool) -> bool:
        rests = self.store.rests(game, real)
        return bool(rests) and all((game.key, q, dim) in self.art.scaled for q, dim in rests)

    def ask(self, game, real: bool, urgent: bool) -> bool:
        """ArtCache needs this cart soon: read from the card before the others. False: it isn't kept there (or not known to be in time)."""
        key = (game.key, real)
        if not self.threads or key in self.absent or self.gen != self.art._gen or game.key in self.building:
            return False
        with self.lock:
            if key in self.asked_keys:
                return True
            self.asked_keys.add(key)
            (self.asked.appendleft if urgent else self.asked.append)((game, real))
            self.lock.notify()
        return True

    def adopt(self) -> None:
        """The carts read since the last frame, into the ArtCache."""
        from . import tilt3d
        if not self.got:
            return
        while self.got:
            gen, game, real, name, cart, asked = self.got.popleft()
            if asked:
                self.asked_keys.discard((game.key, real))
            else:
                self.done += 1
            if gen != self.art._gen or gen != self.gen:
                continue
            if name is not None:
                if name not in self.names:
                    self.order.append(name)
                self.names.add(name)
            if not cart:
                if self.has(game, real):
                    continue
                if cart is False and name is not None:       # (in memory a moment ago, or no more room: read when it is asked for)
                    continue
                self.absent.add((game.key, real))
                if not asked and not self.full:
                    self.builds.append((game, real))
                    self.total += 1
                    self.drawn += 1
                continue
            sizes, outline = cart
            for (q, dim), surf in sizes.items():
                key = (game.key, q, dim)
                if key not in self.art.scaled:
                    self.art.scaled[key] = surf
                    if not asked:
                        self.art.scaled.move_to_end(key, last=False)     # (the farthest go first when there is too little room)
            if outline is not None:
                tilt3d.keep_outline((game.key, False), outline)
        self.art._fit_memory()

    def _look_at_memory(self, now: float) -> None:
        if self.full or now - self.looked < LOOK_S:
            return
        self.looked = now
        if self.art.lean or not room():
            self.full = True
            self.art.scaled_limit = max(self.limit, len(self.art.scaled))        # as many as now, whichever they are
            self.art._fit_memory()
            self.builds.clear()
            log.info("carts: %d pictures in memory and no more room (%.0f MB available): the others as the shelf comes near them",
                     len(self.art.scaled), game_memory.available_mb() or 0)

    def _build(self) -> None:
        """Carts not on the card yet: a few at a time to the label threads, each kept by `built` as it is taken over."""
        art = self.art
        for key, (game, real, args) in list(self.building.items()):
            if args in art.loader.busy:
                continue
            del self.building[key]
            self.done += 1
            if art._built_ahead(game, args):
                art._base(game)
                art.base.pop(key, None)          # (its two sizes are what the shelf shows)
            # (else: dropped by a scroll, or its picture can't be read: drawn when it is shown)
        while self.builds and len(self.building) < (FAST_BUILDS if self.fast else BUILDS):
            game, real = self.builds.popleft()
            if self.has(game, real) or game.key in self.building:
                self.done += 1
                continue
            art.base.pop(game.key, None)
            args = art._job_args(game)
            was, art.real = art.real, real
            try:
                art._ask(game, args, store=False)
            finally:
                art.real = was
            self.building[game.key] = (game, real, args)

    def built(self, game, sizes: dict, outline) -> None:
        """ArtCache took over a cart the label threads drew."""
        self.store.keep(game, sizes, outline)

    @property
    def left(self) -> bool:
        return bool(self.todo or self.got or self.busy or self.builds or self.building)

    def tick(self, now: float, still: bool) -> None:
        """Once a frame."""
        self.adopt()
        if not self.threads:
            return
        self._look_at_memory(now)
        if self.seen[0] != self.art._gen or self.seen[1] is not self.app.library:
            self.seen, self.changed_at, self.gen = (self.art._gen, self.app.library), now, None     # (no more of the old ones)
            with self.lock:
                self.todo.clear()
            self.builds.clear()
            self.building.clear()
        if self.gen is None:
            if still and now - self.changed_at >= AGAIN_S and self.app.studio is None:
                self.begin()
            return
        if still or self.fast:
            self._build()
        if not self.left and not self.ended:
            self.ended = True
            log.info("carts: %d pictures in memory, %s", len(self.art.scaled), self.words())
        if self.ended and not self.tidied and still and not self.fast:       # (once the loading screen is gone)
            self.tidied = True
            from . import room
            if room.STORE[0] is not None:
                room.STORE[0].write(self.breathe)
            names = set(self.names)
            threading.Thread(target=self._tidy, args=(names, self._read_first, list(self.order)), name="cart-tidy", daemon=True).start()

    def _read_first(self) -> list:
        """What a start reads before and beside the carts: the library, the consoles, the shadows (below <data>/cache)."""
        from . import room
        r, shadows = self.app.renderer, room.STORE[0]
        consoles = r.__dict__.get("console_store")
        cache = self.store.folder.parent
        small = [f"{f.parent.name}/{f.name}" if f.parent != cache else f.name for pat in ("bars-grain-*.bin", "blur/*") for f in sorted(cache.glob(pat))]
        return ["library.json"] + small + [f"{consoles.folder.name}/{n}" for n in dict.fromkeys(list(consoles.used.values()) if consoles else ())] + [
            f"shadows/{n}" for n in (sorted(shadows.used) if shadows is not None else ())]

    def _tidy(self, names: set, first, order: list) -> None:
        from . import read_ahead
        if read_ahead.said():
            log.info("%s", read_ahead.said())
        read_ahead.stop()
        try:
            read_ahead.write(self.store.folder.parent, first() + [f"carts/{n}" for n in order])
        except (OSError, RuntimeError) as exc:       # (a set that changed under it: the list of the last start stays)
            log.info("no list for the next start: %s", exc)
        gone = self.store.tidy(names)
        if gone:
            log.info("carts: %d files of carts that look different now removed", gone)

    def words(self) -> str:
        mb = sum(s.get_width() * s.get_height() * 4 for s in list(self.art.scaled.values())) / 2**20
        left = game_memory.available_mb()
        return f"{mb:.0f} MB" + ("" if left is None else f", {left:.0f} MB available") + (", no more room" if self.full else "")


def _shadows(app) -> list:
    from . import room
    p = app.preload
    shown = [(g, p.art.scaled.get((g.key, q, dim))) for g, real in plan(app) for q, dim in p.store.rests(g, real)]
    order = shelf_order(app)
    first = {g.key for g in app.shelves[order[0]].games} if order else set()
    now, later = room.warm_steps(app.renderer, [(g, surf) for g, surf in shown if surf is not None], first)
    room.make_ahead(later)
    return now


def first_scroll(app, clock=time.perf_counter) -> int:
    """The first frames of a scroll, to both sides, drawn once behind the loading screen: the graphics chip gets its pictures, and the names
    and turned carts are made, before the first press (SP 5 2026-12-23: three frames of 65 to 107 ms in the first second after a game).
    Nothing of it is seen and nothing stays: the place on the shelf is put back. Returns the frames drawn (0: the chip doesn't put the
    moving shelf together here)."""
    from . import gpu_layers
    from .gpu_carts import GPU
    shelf, r = app.shelf, app.renderer
    if app.mode != "shelf" or shelf is None or len(shelf.games) < 2 or not gpu_layers.on(app.cfg) or GPU.mode != "decal" or not GPU.ready():
        return 0
    places, at, cam, drawn, start = app.state.positions, app.index, app.cam, 0, clock()
    had = places.get(shelf.id)
    try:
        for n in range(1, SCROLL_STEPS + 1):
            for way in (-1, 1):
                to = at + n * way
                if not 0 <= to < len(shelf.games):
                    continue
                for left in SCROLL_AT:
                    if clock() - start >= SCROLL_S:
                        return drawn
                    places[shelf.id], app.cam = to, to - way * left
                    if not r.unseen(app):
                        return drawn
                    drawn += 1
    except Exception as exc:  # noqa: BLE001 - only a head start: the first scroll makes them then, as before
        log.warning("the first scroll not drawn ahead: %s", exc)
    finally:
        app.cam = cam
        if had is None:
            places.pop(shelf.id, None)
        else:
            places[shelf.id] = had
    return drawn


def _pressed() -> bool:
    """A button or key went down since the last look. Everything else in the queue stays there."""
    downs = pygame.event.get((pygame.KEYDOWN, pygame.JOYBUTTONDOWN, pygame.JOYHATMOTION))
    return any(e.type != pygame.JOYHATMOTION or any(e.value) for e in downs)


def early(app) -> None:
    """At a start, as soon as the library is there: the threads read while the drawing thread makes the first page's pieces."""
    from . import sticker_place
    app.preload = p = Preloader(app)
    if p.art.stickers is None:
        p.art.stickers = lambda game: sticker_place.sides(app, game)
    p.fast = True
    p.begin()


def _shares(before: dict, secs: float) -> str:
    """Which thread worked how long: "MainThread 0.90, carts-0 0.31"."""
    now = {k: v - before.get(k, 0.0) for k, v in thread_names.times().items()}
    return f"{sum(now.values()) / max(secs, .01):.1f} cores: " + ", ".join(f"{k} {v:.1f} s" for k, v in sorted(now.items(), key=lambda x: -x[1]) if v >= .1)


def _when(carts, shadows, loaded: float, end: float) -> str:
    """Where the loading screen's seconds went, for the log, with the 3D room's shadows read from the card and drawn."""
    from . import room
    s = room.STORE[0]
    return ("carts there at " + ("-" if carts is None else f"{carts:.1f}") + (f", shadows {shadows:.1f} to {loaded:.1f}" if shadows is not None else "")
            + (f" ({s.read} kept, {s.drawn} drawn)" if s is not None else "") + f", graphics chip {loaded:.1f} to {end:.1f} s")


def loading_screen(app, clock=time.monotonic) -> dict:
    """The one procedure (see the top): the start-up picture is up (App.splash); returns when the shelf may be shown."""
    p, jobs = app.preload, app._warm_later
    start = clock()
    p.art.loader.workers(3)
    begun = p.fast and p.gen == p.art._gen and p.seen[1] is app.library       # (early)
    p.fast, p.full, worked = True, False, thread_names.times()
    if not begun:
        p.begin()
    shadows, carts_at, drawing_at = False, None, None
    pieces, ran, shown, drawn, why, took = len(jobs), 0, None, float("-inf"), "all loaded", Counter()
    while True:
        now = clock()
        p.tick(now, True)
        took["carts"] += clock() - now
        if carts_at is None and not p.left:
            carts_at = now - start
        if jobs:
            n, kind, at = len(jobs), getattr(jobs[0], "kind", "other"), clock()
            app._warm_piece()
            ran += len(jobs) < n
            took[kind] += clock() - at
        if not jobs and not p.left:
            if shadows or not app.theme.room():
                break
            shadows, drawing_at = True, now - start                       # the 3D room: the carts' shadows, now that the carts are there
            jobs.extend(piece(j, "shadows") for j in _shadows(app))
            continue
        part = (min(p.done, p.total) + ran) / max(1, p.total + max(pieces, ran + len(jobs)))
        if now - drawn >= DRAW_EVERY_S:
            drawn = now
            app.cpu_boost.loading()                                           # (warm from a game: a gentler clock, cpu_boost.py)
            shown = max(shown or 0.0, part)
            app._boot_step(FROM + (1 - FROM) * shown, "Your shelves", mark=False)
            took["picture"] += clock() - now
            if _pressed() and now - start >= PRESS_AFTER_S:
                why = "a press"
                break
            if pygame.event.peek(pygame.QUIT):
                why = "closing"
                break
        if now - start >= MOST_S:
            why = "time"
            break
        if not jobs:
            with p.lock:
                if not p.got:
                    p.lock.wait(0.01)
    loaded = clock() - start
    p.fast, worked = False, _shares(worked, loaded)
    p.art.loader.workers(2)
    from .gpu_carts import GPU
    if why != "closing":
        GPU.rehearse(app.canvas, [s for s in list(app.renderer.art.scaled.values())[-3:] if s.get_width() > 8])
    ahead = first_scroll(app) if why == "all loaded" else 0
    gc.freeze()              # all this stays: the garbage collector needn't walk it while the shelf scrolls (as App does after its start)
    app._boot_step(1.0, "Ready", mark=False)
    secs, drawn_anew = clock() - start, p.drawn
    p.report = (f"{secs:.1f} s on the loading screen ({why}), {p.done} of {p.total} carts, {ran} pieces, "
                f"{drawn_anew} drawn for the first time, {len(p.builds) + len(p.building)} still to be, {p.words()}, {ahead} frames of the first scroll; {_when(carts_at, drawing_at, loaded, secs)}; "
                + ", ".join(f"{k} {v * 1000:.0f}" for k, v in took.most_common(9)) + f" ms; {worked}")
    log.info("loading: %s", p.report)
    return {"secs": secs, "why": why}
