"""Remote test commands on the handheld (owner-approved, 2026-11-22), next to the remote-launch hook.

A test session writes ONE command to /tmp/cartshelf_cmd (e.g. `echo ping > /tmp/cartshelf_cmd`);
CartShelf reads it at most every CHECK_EVERY seconds, deletes it, logs it, runs it and writes one
line to /tmp/cartshelf_cmd.result (replaced whole, via .tmp + rename):
  "ok ..."          it ran (ping: "ok <profile> <screen>"; restart: "ok restarting";
                    selftest: "ok SELFTEST: N passed, W warnings, F failed", after about a minute)
  "error <reason>"  refused: empty / several lines / unknown command / bad arguments / a game is
                    running / the request was written while a game was running
Device profiles only: on a PC the channel doesn't exist (Channel(None)), so nothing is read.

Adding a command: write `def _name(app, args, reply)` and decorate it with @command("name", "help").
`reply(line)` writes the result; a command that ends CartShelf (restart) replies BEFORE doing it.
Ideas for later (not built): `screenshot`, `open <menu>`. `selftest` blocks CartShelf while it runs
(like the diagnostics), then leaves its result page open.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

log = logging.getLogger(__name__)

REQUEST, RESULT = "cartshelf_cmd", "cartshelf_cmd.result"
CHECK_EVERY = 0.5
MAX_LEN = 200
COMMANDS: dict = {}      # name -> (function(app, args, reply), help)


def command(name: str, help_text: str):
    def add(fn):
        COMMANDS[name] = (fn, help_text)
        return fn
    return add


def parse(text: str):
    """(name, args) or (None, reason). One command, one line; the name is case-insensitive."""
    text = (text or "").strip()
    if not text:
        return None, "empty request"
    if "\n" in text or "\r" in text:
        return None, "one command per request"
    if len(text) > MAX_LEN:
        return None, "request too long"
    name, *args = text.split()
    name = name.lower()
    if name not in COMMANDS:
        return None, f"unknown command {name!r} (known: {', '.join(sorted(COMMANDS))})"
    return name, args


def screen(app) -> str:
    """What's on screen now, as one word or two (for ping)."""
    ld = getattr(app, "loading", None)
    if ld:
        return "launch-error" if ld.get("error") else "loading"
    if getattr(app, "wizard", None) is not None:
        return "button-setup"
    if getattr(app, "scanning", None) is not None:
        return "rescan"
    if getattr(app, "desk_editor", None) is not None:
        return "desk-editor"
    if getattr(app, "studio", None) is not None:
        return "cart-editor"
    if getattr(app, "search", None) is not None:
        return "search"
    if getattr(app, "entry", None) is not None:
        return "keyboard"
    menu = getattr(app, "menu", None)
    if menu is not None:
        return "menu:" + "-".join(str(getattr(menu, "title", "?")).lower().split())
    if app.mode == "shelf" and app.shelf is not None:
        return f"shelf:{app.shelf.id}"
    return "systems"


@command("ping", "reply ok, the profile and what's on screen")
def _ping(app, args, reply):
    if args:
        return reply("error ping takes no arguments")
    reply(f"ok {app.cfg.profile} {screen(app)}")


@command("frames", "frame times by part (frame_times.py): on | deep (and what the time went on: frame_deep.py) | regions (the changed regions too) | off (writes the CSVs) | "
                   "where (screen and choice) | push (the flip's own cost)")
def _frames(app, args, reply):
    from . import frame_times
    if args == ["on"]:
        frame_times.start(frame_times.DEVICE_CSV)
        return reply(f"ok frames on -> {frame_times.DEVICE_CSV}")
    if args == ["deep"]:
        from . import frame_deep
        frame_times.start(frame_deep.CSV, deep=True)
        return reply(f"ok frames deep -> {frame_deep.CSV}")
    if args == ["regions"]:
        frame_times.start(frame_times.REGION_PASS_CSV, regions=frame_times.REGIONS_CSV)
        return reply(f"ok frames regions -> {frame_times.REGIONS_CSV} (times: {frame_times.REGION_PASS_CSV})")
    if args == ["off"]:
        if not frame_times.on():
            return reply("error frames were not on")
        n, path, past = frame_times.stop()
        more = frame_times.regions_written()
        return reply(f"ok frames off: {n} frames -> {path}" + (f" ({past} past the limit, not kept)" if past else "")
                     + (f"; {more[0]} region rows -> {more[1]}" if more else ""))
    if args == ["where"]:
        return reply("ok " + where(app))
    if args == ["push"]:
        if frame_times.on():
            return reply("error push while recording: frames off first")
        got = frame_times.push_times()
        return reply("ok push " + " ".join(f"{k}={m}/{p}" for k, (m, p) in got.items()) + " (median/p95 ms)"
                     if got else "error no screen")
    reply("error frames takes on, deep, regions, off, where or push")


def where(app) -> str:
    """What's on screen and what is chosen there, for a driver that must never start a game: "systems sel=gba kind=system
    games=12", "shelf:gba index=3 games=12", else the screen word; and the data folder, recording on or off."""
    what = screen(app)
    shelves = getattr(app, "shelves", None) or []
    if what == "systems" and shelves:
        s = shelves[max(0, min(app.home_i, len(shelves) - 1))]
        from . import add_system
        kind = "bay" if add_system.is_bay(s) else "program" if getattr(s, "program", None) is not None else "system"
        what += f" sel={s.id} kind={kind} games={len(s.games)}"
    elif what.startswith("shelf:") and app.shelf is not None:
        what += f" index={app.index} games={len(app.shelf.games)}"
    from . import frame_times
    return f"{what} data={app.cfg.data_dir} frames={'on' if frame_times.on() else 'off'}"


@command("gpu", "turned carts on the GPU (gpu_carts.py, prototype): status | on | off (A/B in one run; the screen stays SCALED) | "
                "reset (zero the counters) | mode decal|layer | vsync gpu|all|off (1 = gpu, 0 = off) | band 0|1 (upload only the "
                "rows from the carts down) | side 0|1 (0 = only the picked cart turns; A/B for speed) | "
                "check 1|0 (compare the rows above the carts on screen with the canvas, slow; `gpu check` = the count so far) | "
                "flip 0|1 (1 = frames without turned carts are shown the way the night light shows them; A/B, not saved)")
def _gpu(app, args, reply):
    import pygame
    from .gpu_carts import GPU, STATS0
    if args == ["off"]:
        GPU.paused = True
        return reply("ok gpu off: turned carts on the CPU (tilt3d)")
    if args == ["on"]:
        if not GPU.ren:
            return reply(f"error gpu unavailable: {GPU.why}")
        GPU.paused = False
        return reply("ok gpu on")
    if args == ["reset"]:
        GPU.stats.update(STATS0)
        return reply("ok gpu counters zeroed")
    if len(args) == 2 and args[0] == "mode" and args[1] in ("decal", "layer"):
        GPU.mode = args[1]
        return reply(f"ok gpu mode {GPU.mode}")
    if len(args) == 2 and args[0] == "vsync" and args[1] in ("0", "1", "gpu", "all", "off"):
        GPU.vs_pref = {"1": "gpu", "0": "off"}.get(args[1], args[1])
        GPU._vs_now, GPU._vs_tries = None, 0          # (set by the next frames, after their swap)
        return reply(f"ok gpu vsync {GPU.vs_pref}")
    if len(args) == 2 and args[0] == "band" and args[1] in ("0", "1"):
        from . import gpu_carts
        gpu_carts.BAND = args[1] == "1"
        GPU._band.clear()
        return reply(f"ok gpu band {args[1]}")
    if args[:1] == ["check"] and args[1:] in ([], ["0"], ["1"]):
        from . import gpu_carts
        c = gpu_carts.CHECK
        said = f"{c['wrong']} of {c['frames']} frames wrong, worst {c['worst']}" if c else "off"
        if args[1:]:
            gpu_carts.CHECK = {"frames": 0, "wrong": 0, "worst": 0} if args[1] == "1" else None
        return reply(f"ok gpu check {'on' if args[1:] == ['1'] else said}")
    if len(args) == 2 and args[0] == "flip" and args[1] in ("0", "1"):
        GPU.flip_all = args[1] == "1"
        return reply(f"ok gpu flip {args[1]}")
    if len(args) == 2 and args[0] == "side" and args[1] in ("0", "1"):
        from . import tilt3d
        tilt3d.NEIGHBOURS[0] = args[1] == "1"
        return reply(f"ok gpu side {args[1]}")
    if args not in ([], ["status"]):
        return reply("error gpu takes status, on, off, reset, mode decal|layer, vsync gpu|all|off, band 0|1, side 0|1, check 0|1 or flip 0|1")
    from . import gpu_carts, tilt3d
    st = GPU.stats
    n = st["frames"] or 1
    try:
        vs = GPU.vsync()
    except pygame.error:
        vs = None
    reply(f"ok gpu {'paused' if GPU.paused and GPU.ren else GPU.state()} mode={GPU.mode} renderer={GPU.driver or '-'} vsync={GPU.vs_pref}:{vs} ring={GPU.ring} "
          f"frames={st['frames']} present_avg_ms={st['ms'] / n:.2f} (upload {st['upload_ms'] / n:.2f} draw {st['draw_ms'] / n:.2f} "
          f"swap {st['swap_ms'] / n:.2f}) uploads={st['uploads']} decals={st['decals']} "
          f"band={'on' if gpu_carts.BAND else 'off'}:{st.get('band_rows', 0) / n:.0f}rows "
          f"side={'on' if tilt3d.NEIGHBOURS[0] else 'off'} pygame={pygame.version.ver} "
          f"sdl={'.'.join(map(str, pygame.get_sdl_version()))} video={pygame.display.get_driver()}")


@command("layers", "the whole moving shelf put together by the GPU (gpu_layers.py): status | on | off (this run; A/B) | "
                   "on keep (also after a game, until the handheld restarts) | "
                   "reset (zero the counters) | check 1|0 (compare every picture with what the GPU was given, slow)")
def _layers(app, args, reply):
    from . import gpu_layers
    from .gpu_carts import GPU
    if args in (["on"], ["on", "keep"], ["off"]):
        if args[0] == "on" and not GPU.ren:
            return reply(f"error layers unavailable: {GPU.why}")
        gpu_layers.SET[0] = args[0] == "on"
        gpu_layers.keep(args[1:] == ["keep"])
    elif args == ["reset"]:
        gpu_layers.STATS.update(gpu_layers.STATS0)
    elif args in (["check", "1"], ["check", "0"]):
        gpu_layers.CHECK[0] = {"frames": 0, "pictures": 0, "wrong": 0} if args[1] == "1" else None
    elif args not in ([], ["status"]):
        return reply("error layers takes status, on, on keep, off, reset or check 0|1")
    reply(f"ok layers {gpu_layers.state(app.cfg)}")


@command("art", "game art on the shelf (art.py): status (blank carts drawn since the last reset, labels waiting) | reset | "
                "cold (reset + an empty label folder, the kept labels untouched: a first visit) | warm (back to the kept labels) | "
                "ahead 0|1 (0 = about as before 0.9.18: no art made ahead while scrolling; not saved; A/B in one run)")
def _art(app, args, reply):
    from . import art
    cache = app.renderer.art
    if args == ["reset"]:
        cache.standins = 0
        with cache.loader.lock:
            cache.loader.done.clear()
        cache.clear()                        # every cart loads again from the kept labels, so both runs of an A/B start alike
    elif args in (["cold"], ["warm"]):
        cache.standins = 0
        if not cache.cold(args == ["cold"]):
            return reply("error art: no label folder")
    elif len(args) == 2 and args[0] == "ahead" and args[1] in ("0", "1"):
        art.AHEAD[0] = args[1] == "1"
    elif args:
        return reply("error art takes nothing, reset, cold, warm, or ahead 0|1")
    reply(f"ok art{' cold,' if cache._kept_dir else ''} ahead {int(art.AHEAD[0])}, blank carts drawn {cache.standins}, labels waiting {len(cache.loader.busy)}, "
          f"prepared {cache.prepped}")


@command("threads", "every thread of CartShelf with its share of one core since the last `threads` (thread_names.py); names them for top -H")
def _threads(app, args, reply):
    import threading
    from . import thread_names
    if args:
        return reply("error threads takes no arguments")
    for t in threading.enumerate():
        thread_names.tag(t)
    now, got = time.monotonic(), thread_names.times()
    if not got:
        return reply("error threads: not known on this system")
    since, _THREADS[:] = list(_THREADS), [now, got]
    if not since:
        return reply("ok threads: counting from now; ask again")
    span, was = max(0.001, now - since[0]), since[1]
    use = sorted(((s - was.get(n, 0.0)) / span * 100, n) for n, s in got.items())
    reply(f"ok threads over {span:.1f} s: " + ", ".join(f"{n} {p:.0f}%" for p, n in reversed(use) if p >= 0.5))


_THREADS: list = []          # [when, {name: seconds}] at the last `threads`


@command("warmth", "the night light (night_light.py): status | 0-100 (not saved) | way auto|gpu|sdl|fill (fill = as before 0.9.18; "
                   "A/B in one run) | time (what each CPU way costs a frame here)")
def _warmth(app, args, reply):
    from . import night_light
    from .gpu_carts import GPU
    if len(args) == 1 and args[0].isdecimal() and int(args[0]) <= 100:
        app.cfg.warmth = int(args[0])            # (the redraw check sees it; config.json keeps the person's own level)
        return reply(f"ok warmth {app.cfg.warmth}")
    if len(args) == 2 and args[0] == "way" and args[1] in ("auto", "gpu", "sdl", "fill"):
        night_light.WAY[0] = None if args[1] == "auto" else args[1]
        app.redraw.force("night light")
        return reply(f"ok warmth way {args[1]}")
    if args == ["time"]:
        got = night_light.cost(app.canvas, (255, 235, 210))
        return reply("ok warmth time " + " ".join(f"{k}={ms:.2f}" for k, ms in got.items()) + " (ms a frame)")
    if args not in ([], ["status"]):
        return reply("error warmth takes status, 0-100, way auto|gpu|sdl|fill, or time")
    now = "off" if not app.warmth_tint() else "gpu" if app._tint_due else "canvas"
    reply(f"ok warmth {app.cfg.warmth} on={now} way={night_light.WAY[0] or 'auto'} gpu={'yes' if GPU.can_show() else GPU.why}")


@command("poster", "the poster picker for a test: (nothing) = where it is | open WORDS (on the poster shelf: the first game whose title begins "
                   "with the words, else holds them, as A would) | nokey on|off (as if no SteamGridDB key were saved: in memory only, never saved) | "
                   "noaccounts on|off (as if no picture site's log-in were saved: an empty set that is never saved stands in)")
def _poster(app, args, reply):
    from . import poster_pick
    flow = getattr(app, "poster_pick", None)
    if args[:1] == ["nokey"] and args[1:] in (["on"], ["off"]):
        acc = getattr(app, "accounts", None)
        if acc is None:
            return reply("error poster nokey: no accounts")
        if args[1] == "on" and not _KEY:
            _KEY.append(acc.sgdb_key)
            acc.sgdb_key = ""
        elif args[1] == "off" and _KEY:
            acc.sgdb_key = _KEY.pop()
        return reply(f"ok poster nokey {args[1]}")
    if args[:1] == ["noaccounts"] and args[1:] in (["on"], ["off"]):
        acc = getattr(app, "accounts", None)
        if acc is None:
            return reply("error poster noaccounts: no accounts")
        if args[1] == "on" and not _ACCOUNTS:
            _ACCOUNTS.append(acc)
            app.accounts = type(acc)()                            # (no path: its save() writes nothing)
        elif args[1] == "off" and _ACCOUNTS:
            app.accounts = _ACCOUNTS.pop()
        return reply(f"ok poster noaccounts {args[1]}")
    if args[:1] == ["open"] and len(args) > 1:
        if flow is None or flow.stage != "game":
            return reply("error poster open: no game is being picked for a poster")
        words = " ".join(args[1:]).lower()
        named = [(title, g) for games in app.library.values() for g in games if words in (title := str(getattr(g, "title", "")).lower())]
        named.sort(key=lambda got: not got[0].startswith(words))      # (a title that begins with the words comes first)
        game = named[0][1] if named else None
        if game is None:
            return reply("error poster open: no game called that")
        poster_pick._open_styles(app, flow, game)
        return reply(f"ok poster open {game.key}")
    if args:
        return reply("error poster takes nothing, open WORDS, nokey on|off or noaccounts on|off")
    ed = getattr(app, "desk_editor", None)
    if flow is None:
        posters = sum(1 for p in ed.placements if getattr(p, "sticker", "").startswith("poster:")) if ed is not None else -1
        return reply(f"ok poster none editor={'open' if ed is not None else 'closed'} posters={posters} held={int(bool(ed and ed.held))}")
    every = {c[1] for _shape, pics in flow.styles for c in pics}
    reply(f"ok poster stage={flow.stage} styles={len(flow.styles)} pictures={len(every)} cands={len(flow.cands)} sel={flow.sel} "
          f"style_sel={flow.style_sel} shapes={','.join(s or 'own' for s, _ in flow.styles) or '-'} busy={int(flow.busy)} "
          f"more={int(poster_pick.can_load_more(flow))} loading_more={int(flow.more_from is not None)} putting={int(flow.putting is not None)} "
          f"needs={int(bool(flow.needs))} noaccount={int(poster_pick._no_account(flow))}")


_KEY: list = []          # the SteamGridDB key put aside by `poster nokey on`
_ACCOUNTS: list = []     # the log-ins put aside by `poster noaccounts on`


@command("labels", "the Cart Editor's Label page and Download art for a test, on a shelf: (nothing) = where they are | bare (moves to the first game "
                   "with no real scan) | open (the game in view's Label page) | best (its Download art > Best picture) | shelf (Download art for this shelf)")
def _labels(app, args, reply):
    st, job, shelf = getattr(app, "studio", None), getattr(app, "job", None), app.shelf if app.mode == "shelf" else None
    if len(args) > 1 or args and args[0] not in ("bare", "open", "best", "shelf"):
        return reply("error labels takes nothing, bare, open, best or shelf")
    if args:
        if shelf is None or not shelf.games or st is not None or getattr(app, "menu", None) is not None:
            return reply(f"error labels {args[0]}: not on a shelf")
        from .art_menus import can_download, start_art
        if args[0] == "bare":
            from .art import real_choice
            i = next((i for i, g in enumerate(shelf.games) if can_download(g) and real_choice(g) is None
                      and (g.label is None or g.label_kind not in ("label", "cart"))), None)
            if i is None:
                return reply("error labels bare: every game here has a real scan")
            app.set_index(i)
        elif args[0] == "open":
            app.open_studio()
            if app.studio is None:
                return reply("error labels open: the Cart Editor doesn't open now")
            app.studio.show("printer")
            app.studio.page = "printer"
        elif args[0] == "best":
            start_art(app, [app.game], True, one=app.game)
        else:
            start_art(app, [g for g in shelf.games if can_download(g)])
        return reply(f"ok labels {args[0]} {app.game.key}")
    if job is None:
        said = "job=none"
    else:
        p = job.progress
        said = f"job={'auto' if getattr(job, 'auto', False) else 'on'} done={p.done} total={p.total} found={p.found} missing={p.missing} errors={p.errors}"
    if st is None or st.game is None or st.page != "printer":
        return reply(f"ok labels page=closed {said}")
    search = st.search
    found = len(search.shown) if search is not None else 0
    more = int(st.choices[-1][0] == "more")
    reply(f"ok labels page=open own={len(st.choices) - found - more} new={found} more={more} sel={st.printer} "
          f"looking={int(search is not None and not search.settled)} putting={int(search is not None and search.putting is not None)} {said}")


@command("shot", "save what is on the screen now as a PNG: shot PATH (under /tmp or the data folder)")
def _shot(app, args, reply):
    import pygame
    if len(args) != 1:
        return reply("error shot takes one path")
    path = Path(args[0])
    roots = [Path("/tmp"), Path(app.cfg.data_dir or "/nowhere")]
    if path.suffix.lower() != ".png" or not any(r in path.parents for r in roots):
        return reply("error shot: a .png under /tmp or the data folder")
    screen_ = pygame.display.get_surface()
    if screen_ is None:
        return reply("error shot: no screen")
    pygame.image.save(screen_, str(path))
    reply(f"ok shot {path} {screen_.get_width()}x{screen_.get_height()}")


@command("restart", "restart the handheld exactly like START > Quit > Reboot")
def _restart(app, args, reply):
    if args:
        return reply("error restart takes no arguments")
    reply("ok restarting")          # first: CartShelf ends as the restart starts
    app.reboot()


@command("selftest", "run the settings self-test; replies its summary (report: system/retroshelf/selftest.txt)")  # RENAME-STEP2
def _selftest(app, args, reply):
    if args:
        return reply("error selftest takes no arguments")
    summary = app.run_selftest()
    reply(f"ok {summary}" if summary else "error selftest wrote no report (see selftest.log)")


def report_summary(path, since: float | None = None):
    """The diagnostics report's count line ("20 passed, 1 warnings, 2 failed"), or None when there is none
    (or the report is older than `since`, a time.time())."""
    import re
    try:
        if since is not None and Path(path).stat().st_mtime < since - 1:
            return None
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = re.findall(r"^\s*(\d+ passed, \d+ warnings?, \d+ failed)\s*$", text, re.M)
    return found[-1] if found else None


@command("diagnostics", "run the diagnostics exactly like START > System > Diagnostics; replies the counts "
                        "(report: system/retroshelf/diagnostics.txt)")  # RENAME-STEP2
def _diagnostics(app, args, reply):
    """Manager, 2026-11-22: the SP operator can't press buttons, and the launch hook refuses the hidden
    Diagnostics port. Runs like the menu item (CartShelf lets go of the screen; about a minute)."""
    if args:
        return reply("error diagnostics takes no arguments")
    import time
    started = time.time()
    app.run_diagnostics()
    summary = report_summary(app.cfg.data_dir / "diagnostics.txt", since=started)
    reply(f"ok {summary}" if summary else "error diagnostics wrote no new report (see cartshelf.log)")


@command("storage", "START > Storage's count (storage_view.py; System Information > Storage on the PC): `storage open` opens the page "
                    "(as if pressed; B closes it); `storage` replies its state, words and parts")
def _storage(app, args, reply):
    """Manager, 2026-12-04: the SP test of the Storage breakdown runs over SSH with no presses. The handheld's Storage tile
    (2026-12-18): its own page, the bar always shown."""
    from . import menus, storage_view as sv
    tile = menus.knulli_build(app)
    if args == ["open"]:
        page = menus.storage_page(app) if tile else menus.system_info(app)
        page.parent = None
        app.menu = page.load()
        if getattr(app, "_storage", None) is None:
            return reply("error no Storage breakdown on this build")
        if not tile:
            labels = [i.label for i in page.items]
            if "Storage" not in labels:
                return reply("error no Storage breakdown on this build")
            page.sel = labels.index("Storage")
        return reply("ok storage open")
    if args:
        return reply("error storage takes no arguments or `open`")
    scan = getattr(app, "_storage", None)
    if scan is None:
        return reply("error the Storage page hasn't been opened yet (storage open)")
    menu = getattr(app, "menu", None)
    if tile:
        page = chosen = menu is not None and getattr(menu, "title", "") == "Storage"
    else:
        page = menu is not None and getattr(menu, "title", "") == "System Information"
        chosen = page and bool(menu.items) and getattr(menu.items[menu.sel], "label", "") == "Storage"
    state = "counting" if scan.running else "done" if scan.kept else "failed" if scan.failed else "not-started"
    parts = " ".join(f"{k}={sv.size_words(n).replace(' ', '')}/{sv.share_words(s)}" for k, _, _, n, s in sv.breakdown(scan.shown()))
    reply(f"ok storage {state} page={'yes' if page else 'no'} chosen={'yes' if chosen else 'no'} "
          f"words={scan.words('card')!r}" + (f" {parts}" if parts else ""))


MENU_PROFILE = ["/tmp/cartshelf_menu_profile.txt"]     # where menu-profile writes its table (a list: tests point it elsewhere)


@command("menu-profile", "profile one START opening as if it were the first since start-up: the kept menu backdrop is "
                         "forgotten, then the open and one drawn frame run under Python's profiler (dev only; the top "
                         "functions go to /tmp/cartshelf_menu_profile.txt, the times to the reply)")
def _menu_profile(app, args, reply):
    """Manager, 2026-12-06 (beta speed fix): the START menu's first frame took 149-158 ms on the RG SP (update 83 / draw 66),
    1-3 ms on the PC, so the slow part is only on the device. Run it on the Systems page or a shelf with no menu open,
    best right after a boot before START was pressed (the first opening's own caches are cold then too). It leaves the
    menu open, as the press would; START closes it."""
    if args:
        return reply("error menu-profile takes no arguments")
    if getattr(app, "menu", None) is not None:
        return reply("error close the menu first")
    import cProfile
    import io
    import pstats
    import time
    r = app.renderer
    r._backdrop = r._backdrop_kept = r._panel_in_backdrop = None    # as on the first opening since start-up
    prof = cProfile.Profile()
    t0 = time.perf_counter()
    prof.enable()
    try:
        app.open_menu()
        t1 = time.perf_counter()
        r.draw(app.canvas, app)            # the frame's drawing (not shown: the next frame shows it)
    finally:
        prof.disable()
    t2 = time.perf_counter()
    out = io.StringIO()
    st = pstats.Stats(prof, stream=out)
    st.sort_stats("cumulative").print_stats(25)
    st.sort_stats("tottime").print_stats(15)
    text = f"open {(t1 - t0) * 1000:.1f} ms, draw {(t2 - t1) * 1000:.1f} ms (profiled: slower than real)\n" + out.getvalue()
    path = Path(MENU_PROFILE[0])
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        return reply(f"error menu profile not written: {exc}")
    reply(f"ok menu-profile open {(t1 - t0) * 1000:.0f} ms draw {(t2 - t1) * 1000:.0f} ms -> {path}")


class Channel:
    """The command file in `folder` (/tmp on the device; None = off, e.g. any PC profile)."""

    def __init__(self, folder):
        self.folder = Path(folder) if folder else None
        self.checked = -1.0

    def reply(self, line: str) -> None:
        try:
            out = self.folder / RESULT
            tmp = out.with_suffix(".tmp")
            tmp.write_text(line + "\n", encoding="utf-8")
            from . import safe_fs
            safe_fs.replace(tmp, out)   # retried: Windows may hold the file a moment
        except OSError as exc:
            log.warning("remote command result not written: %s", exc)

    def check(self, app, now: float) -> None:
        if self.folder is None or now - self.checked < CHECK_EVERY:
            return
        self.checked = now
        req = self.folder / REQUEST
        try:
            if not req.exists():
                return
            written = req.stat().st_mtime
            text = req.read_text(encoding="utf-8", errors="replace")
            req.unlink()
        except OSError as exc:
            log.warning("remote command unreadable: %s", exc)
            return
        log.info("remote command: %r", text.strip()[:MAX_LEN])
        if getattr(app, "game_running", False) or getattr(app, "playing", None):
            return self._refuse("a game is running")
        window = getattr(app, "last_game", None)       # (start, end) wall-clock of the last game
        if window and window[0] <= written <= window[1]:
            return self._refuse("a game was running when this was sent")
        name, args = parse(text)
        if name is None:
            return self._refuse(args)
        try:
            COMMANDS[name][0](app, args, self.reply)
        except Exception as exc:     # a test command must never take CartShelf down
            log.exception("remote command %s failed", name)
            self.reply(f"error {name} failed: {exc}")

    def _refuse(self, reason: str) -> None:
        log.warning("remote command refused: %s", reason)
        self.reply(f"error {reason}")
