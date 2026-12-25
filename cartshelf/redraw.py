"""A frame that would show the same picture again is not drawn or pushed (owner-approved 2026-12-04, the first of three changes
from the SP frame-parts measurement: 68 % of the frames pushed in that run were the same picture again; the still Systems page
kept the slow-clocked processor ~45 % busy redrawing it 15 times a second).

Each frame, after App.update, Redraw.plan says why this frame is drawn, or None (it isn't: no drawing, no push; the screen keeps
the picture it has). A frame is drawn when any of these holds:
  live      something moves or fades by the clock: App.animating (carts, menus, chips, stamps, posters, the lamp, wake ...),
            the selected cart's bob (idle_motion), the shelf name / level card fading, the level card's glide, a video, the
            screensaver's slide show, a held picture after a game, the search caret, the compact Systems page's bob, MENU
            held, a launch / loading screen, the start-up frames, Android's fold / jump list / kiosk / Wi-Fi pages, the PC's
            background mode sliding, the desk editor
  input     any event this frame (a press, a mouse move, a window or Android event; a stick's drift is left out: a real
            push comes through as an action) or an action (a held key's repeat)
  state     what the picture is made from changed since the last drawn frame: the App's own values, the Renderer's, the theme,
            the settings, the open menu / page / cart editor and every other CartShelf object the App or Renderer holds (their
            plain values; a list by identity and length, a dict by identity and its plain values; a dict of more than SMALL
            entries, a per-game table or a cache, by identity, and by its size too when its values are plain), plus the clock's
            text, the battery, the night light's tint, the screensaver's state, the SSH / SD status and the screen's size. Each
            object is read once (app.cfg is renderer.cfg). Compared with what they were right after the last drawn frame that
            ended its settle frames (or a probe's: the only frames after which the next one compares), so what drawing itself
            writes never counts
  art       the last drawn frame still showed stand-in carts (their art on its way): drawn until a frame has none
  gap       the frame comes late (> GAP_S since the last, on the monotonic or the wall clock): back from sleep (the monotonic
            clock stops in a suspend, the wall clock doesn't), a game, a job that held the loop
  settle    the SETTLE frames after any frame drawn for a reason above: an animation's last state often shows only in the
            frame after its clock ran out (the hints come back the frame after the shelf name has faded)
  forced    App.redraw.force(why): a picture shown outside the frame (diagnostics, the hand-off, a PC pause ...) and the start
  probe     the safety check: a still screen is drawn anyway every so often (PROBE_MIN .. PROBE_MAX s apart) and compared, pixel
            for pixel, with the picture on the screen. The same: not pushed, and the next probe waits twice as long (up to
            PROBE_MAX). Different (something changes that nothing above caught): pushed, drawn at full rate for AWAKE_S, and
            probed again soon. So nothing missed ever stays wrong on the screen for more than PROBE_MAX. Each find is logged
            (found()): the screen, the rows that changed, how long it had been still and what drew it last, and which values
            this module leaves out (IGNORE / SKIP) changed meanwhile: the likely source, to add above. At most one line per
            screen and source every LOG_EVERY_S, LOG_MAX lines per start; the finds in between are counted in the next line
Cost (SP re-run 2026-12-05: reading everything after every drawn frame cost 6-10 ms there, the item pairs of the per-game
tables most; the frame rate fell): the values are read after a drawn frame only when the next frame compares (the last settle
frame, a probe), and on each frame not drawn; a per-game table isn't walked (SMALL); the probe's picture is the canvas's
own bytes (no conversion); the wide read for a probe find's log line walks everything, once per rest. On the PC with 500
games: 0.25 -> ~0.08 ms a read, and no garbage collection set off by it.
The frame timing (frame_times.py) keeps working: a frame not drawn is still a row (its parts all but wait / update ~0); its
"redraw" column says why each frame was drawn, or "skip".
"""
from __future__ import annotations

import logging
import time

from . import gpu_layers

log = logging.getLogger(__name__)

GAP_S = 0.5              # a frame this late is drawn (sleep, a game, a held loop)
REST_GAP_S = 3.0         # ... and while the handheld rests (rest.py: REST_FPS, frames ~0.5 s apart)
PROBE_MIN = 0.125        # the safety probe: first this soon after the screen came to rest ...
PROBE_MAX = 1.0          # ... then twice as far apart each time it finds nothing, up to this
AWAKE_S = 1.0            # a probe found a change nothing else caught: every frame drawn this long
LOG_EVERY_S = 60.0       # a probe find's log line: the same screen and source at most this often ...
LOG_MAX = 30             # ... and this many lines per start
SETTLE = 2               # frames drawn after the last one drawn for a reason
OFF = "off"              # Redraw(enabled=False): every frame drawn, as before

SCALARS = (int, float, str, bool, type(None), bytes)
N_EXTRAS = 7             # _extras' values, the last of every values() list
SMALL = 16               # a dict with more entries is a table or a cache: by identity (and size when plain), not walked
# values that change on a still screen without changing the picture (checked frame by frame on the PC, 2026-12-04)
IGNORE = {
    "app": {"t", "_last_frame", "_renders", "_redraw_why", "redraw", "_frame_present",
            "_remote_checked",                             # (the remote launch's poll time, every 0.5 s: SP re-run 2026-12-05)
            "_foreign_at", "_foreign_watch", "_sound_rested", "last_press"},                  # (rest.py's clocks: _foreign_at drew every 3 s on SP 2, 2026-12-10)                            # (the remote launch's poll time, every 0.5 s: SP re-run 2026-12-05)
    "renderer": {"prefetch_ms", "_warmed", "_scratch", "_looked", "_look_t",       # (_look_t: the Look pages' cart zoom's clock)
                 "_battery"},                              # ((read time, value): the value is in "battery" below; SP 2 2026-12-10)    # (prefetch's timing; warm_shelf's off-screen draw and its list)
    "art": {"drawn_last", "loaded_last", "built_last", "made_last", "fits_last", "taken_last", "real", "_prep_near"},
}
# CartShelf objects whose values are clocks and counters, not the picture; what they show is in live / state by itself:
# the frame log, the remote command's poll, the sounds, the screensaver (its state is in the key), the effects (App.animating),
# the volume / brightness watcher (the level card's fade), the SSH / SD watcher (its "latest" is in the key), the device,
# the heat guard, the CPU clocks and the resting wait (their looks and samples drew a resting menu every 8 s, 2026-12-22)
SKIP = {"app": {"perf", "remote_cmd", "sounds", "saver", "fx", "levels", "remote", "device", "gpu_watch", "nap", "memory_keeper", "preload",
                "heat", "cpu_boost", "_input_wait"}}
# never named as a probe find's source: clocks and counters that change on every frame, drawn or not
NOISE = {"app._foreign_at", "app._sound_rested", "app._foreign_watch", "app.last_press", "renderer._battery", "app.t", "app._last_frame", "app._renders", "app._redraw_why", "app._frame_present", "app._remote_checked", "app.redraw",
         "renderer.prefetch_ms", "renderer._look_t"}
NOISE_IN = ("app.perf.", "app.remote_cmd.", "app.nap.", "app.gpu_watch.",     # (whole objects: their counters)
            "app.redraw.", "app.renderer.",     # (this module's own; the Renderer again: read as renderer.*)
            "app.fx.")                          # (an effect that runs is App.animating: drawn, never a probe's find)


def _fields(obj) -> dict:
    """An object's fields as they are now. A copy: a background thread may give the object a new field, or fill a dict, while the
    main loop walks it ("dictionary changed size during iteration" ended CartShelf 20 s after a start, 2026-12-25). dict.copy
    is one step for the other threads; a loop that builds the copy itself would not be."""
    return vars(obj).copy()


def _val(v, full: bool = False):
    if isinstance(v, SCALARS):
        return v
    if isinstance(v, tuple) and all(isinstance(x, SCALARS) for x in v):
        return v
    if isinstance(v, dict):        # its plain values (a page's "version", the SSH status); a cache of pictures filling up isn't
        if len(v) > SMALL and not full:   # a change (prefetch fills them between frames). A table (names, plays): its size, not
            try:
                first = next(iter(v.values()))                          # walked (full: the wide read)
            except (RuntimeError, StopIteration):                       # (another thread filled or emptied it just now)
                first = None
            return (id(v), len(v)) if isinstance(first, SCALARS) else id(v)
        return id(v), tuple((k, x) for k, x in v.copy().items() if isinstance(x, SCALARS))
    if isinstance(v, (list, set)):
        return id(v), len(v)
    return id(v)


def _ours(v) -> bool:
    return type(v).__module__.startswith("cartshelf") and hasattr(v, "__dict__") and not isinstance(v, type)


def _add(names, values, label, obj, ignore=(), full: bool = False) -> None:
    if names is None:                # (each frame's compare: no names, nothing made but the values)
        values.extend(_val(v) for k, v in _fields(obj).items() if k not in ignore)
        return
    for k, v in _fields(obj).items():
        if k not in ignore:
            names.append(label + "." + k)
            values.append(_val(v, full))


def snapshot(app, wide: bool = False) -> tuple:
    """(names, values): what the picture is made from (see the module's notes). `wide`: everything, IGNORE and SKIP too (once
    when the screen comes to rest, and at a probe find: what changed among them is named in its log line)."""
    names: list = []
    return names, _read(app, names, wide)


def values(app) -> list:
    """snapshot's values without the names (each frame's compare: the names only for the log, _changed)."""
    return _read(app, None)


def _read(app, names, wide: bool = False) -> list:
    values: list = []
    r = app.renderer
    ignore = {k: set() for k in IGNORE} if wide else IGNORE
    skip = {} if wide else SKIP
    seen = {id(app), id(r)}
    _add(names, values, "app", app, ignore["app"] | skip.get("app", set()), wide)
    _add(names, values, "renderer", r, ignore["renderer"], wide)
    for root, holder in (("app", app), ("renderer", r)):
        sk, ig = skip.get(root, ()), ignore.get(root, ())
        for k, v in _fields(holder).items():
            if k not in sk and k not in ig and id(v) not in seen and _ours(v):
                seen.add(id(v))      # (one object read once: app.cfg is renderer.cfg, app.renderer is the renderer)
                _add(names, values, f"{root}.{k}", v, ignore.get(k, ()), wide)
    page = getattr(app, "page", None)
    if isinstance(page, dict):
        if names is not None:
            names.append("app.page[version]")
        values.append(page.get("version"))
    _extras(app, names, values)
    return values


def extras(app) -> list:
    """The cheap part of values (the clock's text, the battery, the tint, the screensaver, the SSH / SD status, the screen):
    while the handheld rests (rest.py) these are compared every frame, the whole read only every rest.READ_S."""
    out: list = []
    _extras(app, None, out)
    return out


def _status(app):
    """The SSH / SD status's values. Not _val's (id, items): remote_status makes a new dict at every check (1 s), and its id
    alone redrew the screen (state:status + 2 settles every 2 s at rest; SP 2 frame times 2026-12-10, r4)."""
    latest = getattr(getattr(app, "remote", None), "latest", None)
    return tuple(sorted(latest.copy().items())) if isinstance(latest, dict) else _val(latest)


def caret_on(app):
    """The on-screen keyboard's blinking caret (ui.Renderer._keyboard, 2 Hz): its phase, None while no keyboard is open. The
    keyboard is drawn when it blinks or a button is pressed, not every frame (2026-12-18: SP 5 measured 112 % CPU on it)."""
    if getattr(app, "entry", None) is None:
        return None
    return 0     # a steady caret, like search's (SP 5 2026-12-18: every blink redrew the whole keyboard, ~100 ms at rest clocks;
    #              blinking kept the name keyboard at 52-58 % of a core, steady at 35 %)


def _extras(app, names, values) -> None:
    r = app.renderer
    extra = (("clock", r.clock_text), ("battery", lambda: (r.battery(), r.charging())), ("warmth", app.warmth_tint),
             ("saver", lambda: getattr(getattr(app, "saver", None), "state", None)),
             ("status", lambda: _status(app)),
             ("caret", lambda: caret_on(app)),
             ("screen", lambda: (app.canvas.get_size(), id(app.canvas), id(getattr(app, "window", None)))))
    for name, read in extra:
        try:
            got = read()
        except Exception:  # noqa: BLE001 - a half-made App (tests, the start): drawn, as before
            got = ("unreadable", time.monotonic())
        if names is not None:
            names.append(name)
        values.append(got)


def live(app, now: float):
    """Why something on the screen moves by the clock (a short word), or None."""
    from . import anim, compact_look, lamp, wall_scene
    from .osd import alpha
    if getattr(app, "_renders", 0) <= wall_scene.START_FRAMES + 1:
        return "start-up"
    if app.animating:
        return "moving"
    if app.idle_motion:
        return "cart bob"
    from . import poster_pick
    if poster_pick.sliding(app):
        return "poster search"
    small = getattr(getattr(app, "studio", None), "small", None)
    if small is not None and small.news():
        return "label picture"
    if app.shelf_label is not None and app.t - app.shelf_label[1] < anim.LABEL_TOTAL:
        return "name fade"
    levels = getattr(app, "levels", None)
    for lv in (levels.latest if levels else None, getattr(app, "level_popup", None)):
        if lv and alpha(lv, now) > 0:
            return "level card"
    r = app.renderer
    if r.level_moving(now):
        return "level card"
    if getattr(r, "look_easing", None) is not None and r.look_easing(app):
        return "look zoom"
    if app.video is not None and getattr(app.video, "wants_frames", True):
        return "video"
    pointer = getattr(app, "pointer", None)
    if pointer is not None and pointer.squeezing():
        return "touch"
    if getattr(app, "fold", None) is not None:
        return "fold"
    back = getattr(app, "back", None)
    if back is not None and back.sliding():
        return "background mode"
    saver = getattr(app, "saver", None)
    if saver is not None and getattr(saver, "state", "off") not in ("off", "dim", "blank"):
        return "slide show"
    m = getattr(app, "lamp", None)
    if m is not None and (lamp.moving(app) or getattr(m, "still", None) is None or getattr(m, "woke", None) is not None):
        return "lamp"
    for attr, why in (("_held", "after a game"), ("loading", "loading"),
                      ("desk_editor", "desk editor"), ("wifi_page", "wi-fi page"), ("kiosk_screen", "kiosk"),
                      ("combo_entry", "kiosk"), ("exit_key", "exit"), ("fresh_wait", "android"),
                      ("android_watch", "android"), ("playing", "playing")):
        if getattr(app, attr, None):
            return why
    if getattr(app, "search", None) and _touch_search(app):
        return "search caret"    # (Android's finger search draws its own caret; the pad's search.draw shows a still "_")
    ps = getattr(app, "port_store", None)
    if ps is not None and ps.busy:
        return "port store"
    held = getattr(app, "menu_held", None)
    if held is not None and held.since is not None:
        return "menu held"
    if pointer is not None and pointer._jump(app):
        return "jump list"
    if (app.mode == "home" and app.cfg.animations and compact_look.is_compact(*app.canvas.get_size())
            and not getattr(app, "at_rest", False)):
        return "compact bob"
    return None


def _touch_search(app) -> bool:
    """ui.Renderer.draw's own test for Android's finger search (touch_search.draw). The pad's search (search.draw) has no
    blinking caret: its picture changes only with app.search's values, which the read sees (2026-12-18: SP 5 measured the
    L1 search page at 59 % of a core when it was drawn every frame)."""
    inp = getattr(app, "input", None)
    return bool(getattr(inp, "remote", False)) and getattr(inp, "last_device", None) == "touch"


class Redraw:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.frame_now = None        # plan's clock reading for this frame (caret_on)
        self.ref = None              # values(app) right after the last drawn frame that ended its settle frames (or a probe's)
        self.forced = "start"
        self.shown = None            # the screen's picture (bytes) while it rests, for the probe
        self.probe_wait = PROBE_MIN
        self.next_probe = None
        self.awake_until = 0.0
        self.art_due = False
        self.settle = 0
        self.last = (None, None)     # (monotonic, wall clock) of the last frame
        self.logged: dict = {}       # a probe find's (screen, source) -> when its line was written (monotonic)
        self.lines = 0               # probe-find lines written since the start
        self.unlogged = 0            # probe finds since the last line that got none (rate limit)
        self.wide = None             # snapshot(app, wide=True) when the screen came to rest
        self.rested = None           # (monotonic, the reason of the last frame drawn before) when it came to rest
        self.cause = None            # the reason of the last frame drawn for a reason (not settle / probe / awake)
        self.seen = None             # the picture a probe drew (same())
        self.skipped = self.drawn = 0
        self.read_due = 0.0          # resting (rest.py): when values() is read whole next

    def force(self, why: str) -> None:
        if self.forced is None:
            self.forced = why

    def plan(self, app, events, acted: bool, now: float | None = None, wall: float | None = None):
        """Why this frame is drawn (a short word: "probe" means draw, compare, push only if it changed), or None."""
        now = time.monotonic() if now is None else now
        self.frame_now = now             # this frame's clock for caret_on (drawing and the ref after it read the same)
        wall = time.time() if wall is None else wall
        late = REST_GAP_S if getattr(app, "at_rest", False) else GAP_S     # (resting: frames 0.5 s apart are normal, rest.py)
        gap = self.last[0] is not None and (now - self.last[0] > late or abs(wall - self.last[1]) > late)
        self.last = (now, wall)
        if not self.enabled:
            return OFF
        if self.forced is not None:
            return "forced:" + self.forced
        if gap:
            return "gap"
        import pygame
        if acted or any(e.type not in (pygame.JOYAXISMOTION, pygame.JOYBALLMOTION, pygame.CONTROLLERAXISMOTION)
                        for e in events):
            return "input"
        why = live(app, now)
        if why:
            return why
        if now < self.awake_until:
            return "awake"
        if self.art_due:
            return "art"
        if self.ref is None:
            return "first"
        if self.settle > 0 or gpu_layers.LAST[0]:      # (never at rest on a picture that isn't on the canvas)
            return "settle"
        if getattr(app, "at_rest", False) and now < self.read_due and extras(app) == self.ref[-N_EXTRAS:]:
            pass                     # resting: the whole read only every rest.READ_S (~380 values: 40 ms a frame on the SP)
        else:
            if getattr(app, "at_rest", False):
                from . import rest
                self.read_due = now + rest.READ_S
            if values(app) != self.ref:
                return "state:" + _changed(self.ref, snapshot(app))
        if self.next_probe is None:
            self.next_probe = now + self.probe_wait
        if now >= self.next_probe and self.shown is not None:     # (a probe needs the screen's kept picture: rest() keeps it at the
            return "probe"                                        # first frame not drawn; SP 5 2026-12-18 "rows ?" finds)
        return None

    def rest(self, app) -> None:
        """A frame not drawn: the screen keeps its picture (remembered for the probe the first time, with everything the picture
        could be made from, for a find's log line)."""
        self.skipped += 1
        if self.shown is None:
            self.shown = _picture(app.canvas)
            self.rested = (time.monotonic(), self.cause)
            try:
                self.wide = snapshot(app, wide=True)
            except Exception:  # noqa: BLE001 - only for the log line
                self.wide = None

    def same(self, app) -> bool:
        """A probe's frame is drawn: the same picture as the screen's?"""
        self.seen = _picture(app.canvas) if self.shown is not None else None
        return self.seen is not None and self.seen == self.shown

    def drawn_frame(self, app, why: str, pushed: bool, standins: int, now: float | None = None) -> None:
        """After a drawn frame: what it was made from, for the next frames."""
        now = time.monotonic() if now is None else now
        self.drawn += 1
        self.forced = None
        self.art_due = standins > 0
        if why == "state:caret":             # only the keyboard's caret blinked: no settle frames, the probes' pace kept
            self.settle = 0              # (SP 5 2026-12-18: each blink cost a draw, 2 settles and a probe)
            if pushed:
                self.shown = None
                self.wide = None
            self.seen = None
            self.cause = why
            if self.enabled:
                self.ref = values(app)
            return
        if why == "probe":
            if pushed:                       # something changed that nothing else caught
                self.awake_until = now + AWAKE_S
                self.probe_wait = PROBE_MIN
                try:
                    self.found(app, now)
                except Exception as exc:  # noqa: BLE001 - only the log line: the frame is pushed and drawn at full rate anyway
                    log.info("redraw: a still screen changed by itself (%s); drawn at full rate a while", type(exc).__name__)
            else:
                from . import rest
                most = rest.PROBE_MAX if getattr(app, "at_rest", False) else PROBE_MAX     # resting: looks further apart
                self.probe_wait = min(most, self.probe_wait * 2)
            self.next_probe = now + self.probe_wait
        else:
            self.probe_wait = PROBE_MIN
            self.next_probe = None
        self.settle = self.settle - 1 if why == "settle" else 0 if why == "probe" else SETTLE
        if why not in ("settle", "probe", "awake"):
            self.cause = why
        if pushed:
            self.shown = None
            self.wide = None
        self.seen = None
        if self.enabled and (self.settle == 0 or self.ref is None):     # only then does a next frame compare (plan)
            self.ref = values(app)


    def found(self, app, now: float) -> None:
        """A probe found a change: the log line (rate-limited), naming what it can."""
        where = _screen(app)
        rows = _rows(self.shown, self.seen, app.canvas.get_pitch())
        suspects = _suspects(self.wide, snapshot(app, wide=True)) if self.wide is not None else []
        key = (where, suspects[0] if suspects else "")
        if self.lines >= LOG_MAX or now - self.logged.get(key, -1e9) < LOG_EVERY_S:
            self.unlogged += 1
            return
        self.logged[key] = now
        self.lines += 1
        since, cause = self.rested if self.rested is not None else (now, None)
        more = f"; {self.unlogged} more find(s) since the last line" if self.unlogged else ""
        last = "; no more of these lines until the next start" if self.lines >= LOG_MAX else ""
        self.unlogged = 0
        log.info("redraw: a still screen changed by itself: %s, %s, %.1f s after it came to rest (last drawn for: %s); changed "
                 "meanwhile among the values left out: %s%s%s. Drawn at full rate a while", where,
                 f"rows {rows[0]}-{rows[1]}" if rows else "rows ?", now - since, cause or "?",
                 ", ".join(suspects) if suspects else "none (a source this module doesn't see)", more, last)


def _screen(app) -> str:
    try:
        from .remote_cmd import screen
        return screen(app)
    except Exception:  # noqa: BLE001 - a half-made App (tests)
        return str(getattr(app, "mode", "?"))


def _rows(old, new, row_bytes: int):
    """(first, last) pixel row where two pictures differ, or None."""
    if not old or not new or len(old) != len(new) or row_bytes <= 0:
        return None
    rows = [y for y in range(len(old) // row_bytes)
            if old[y * row_bytes:(y + 1) * row_bytes] != new[y * row_bytes:(y + 1) * row_bytes]]
    return (rows[0], rows[-1]) if rows else None


def _suspects(old, new, most: int = 4) -> list:
    """The names (not NOISE) whose values differ between two wide snapshots: what changed while the screen was still."""
    if old is None or new is None:
        return []
    was = dict(zip(*old))
    out = []
    for name, v in zip(*new):
        if name in NOISE or name.startswith(NOISE_IN):
            continue
        if name not in was or was[name] != v:
            out.append(name)
            if len(out) >= most:
                break
    return out


def _changed(old, new) -> str:
    """The first value that differs, by name (for the frame log): old = values, new = (names, values)."""
    if len(old) != len(new[1]):
        return "attributes"
    for name, a, b in zip(new[0], old, new[1]):
        if a != b:
            return name
    return "?"


def _picture(surface) -> bytes:
    """The canvas's own bytes (a copy; no conversion: half of tobytes' time)."""
    return surface.get_buffer().raw
