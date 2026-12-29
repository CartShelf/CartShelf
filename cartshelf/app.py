"""The main loop: a systems page, then a shelf of games per system."""
from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path
import threading
import time
from .record import field, record   # (not dataclasses: no exec() at import, 4b)

import pygame

from . import add_system, anim, art, rest, rest, awake, bin_drop, desk, empty_shelf, fb_layout, frame_times, jump_tab, lamp, launcher, library_cache, menus, motion, redraw, safe_fs, seal_stamp, sort_shuffle, sorting, star_sticker, studio_move, time_chip, video, wake, wall_scene
from .anim import Effects
from .config import ZOOMS, Config, on_device, save_setting
from .device import Device
from .inputs import K_SELECT, Input
from .menus import Menu
from .keyboard import TextEntry
from .library import scan
from .perf import Perf
from .state import State
from .theme import Theme
from .systems import SYSTEMS, System
from .systems import for_build as systems_for_build
from . import profiles
from . import gpu_layers, night_light
from .ui import Renderer

log = logging.getLogger(__name__)


@record
class Shelf:
    id: str
    title: str
    games: list
    color: tuple
    system: System | None = None
    medias: list = field(default_factory=list)
    shaped: bool = False       # a game here has a cart shape picked for it (shapes.py)
    by_width: bool = False     # more than one shape: each cart takes its own width, not the widest one's (shelf_fx._WidthSpacing)
    allow_real: bool = False   # this build draws mixed shelves at real-life sizes (real_sizes_on)
    program: object = None     # PC: this place on the Systems page is one of the user's own programs (its game): A opens it, it is no shelf
    real: bool = False         # drawn at real-life sizes: more than one shape, filters ignored (owner, 2026-11-23)

    def __post_init__(self):
        self.refresh_shapes()

    def refresh_shapes(self) -> None:
        """Its games' shapes: after a Cart shape change too (2026-11-22: the spacing used to keep the
        shelf's old shapes, so a wide Genesis cart picked on a Deck shelf covered its neighbours)."""
        self.medias = sorted({g.system.media for g in self.games}) or ["port"]
        folder = self.id.startswith("folder-")
        # `shaped`: for the bottom bar and the stand-ins, on its own shelf and the user's folders only (where mixed shelves have
        # real-life sizes: everywhere). The spacing is by width on every shelf of more than one shape: spaced by the widest one, a
        # single wide cart in Recently Played or All Games put all the narrow ones far apart (2026-12-22).
        picks = self.system is not None or folder or self.allow_real
        self.shaped = picks and any("_base" in g.system.__dict__ for g in self.games) or (
            folder and len(self.medias) > 1)   # a custom folder mixing shapes
        self.by_width = self.shaped or len(self.medias) > 1
        # the unfiltered games decide, so hold-R1 filters never change the sizes
        self.real = self.allow_real and sorting.mixed(getattr(self, "all_games", self.games))


def real_sizes_on(cfg) -> bool:
    """Mixed shelves at real-life sizes: on for the PC and Android; off on the handheld until its speed test has passed
    (owner's pick "compromise", 2026-11-23). CARTSHELF_REAL_SIZES=1 / 0 tries it either way, and a file called
    real_sizes in CartShelf's data folder turns it on (for the SP's speed test, however CartShelf was started)."""
    asked = os.environ.get("CARTSHELF_REAL_SIZES")
    if asked in ("0", "1"):
        return asked == "1"
    if (cfg.data_dir / "real_sizes").is_file():
        return True
    from .profiles import PROFILES
    return getattr(PROFILES.get(cfg.profile), "build", "lite") != "lite"


def clipboard_text() -> str:
    """Text on the system clipboard (Ctrl+V in text fields), or "" if there is none."""
    try:
        get = getattr(pygame.scrap, "get_text", None)
        if get:  # pygame-ce 2.2+
            return get() or ""
        if not pygame.scrap.get_init():
            pygame.scrap.init()
        raw = pygame.scrap.get(pygame.SCRAP_TEXT) or b""
        return raw.decode("utf-8", errors="ignore").replace("\x00", "")
    except (pygame.error, AttributeError, NotImplementedError):
        return ""


class ScanProgress:
    """START > Rescan games running on a background thread (owner, 2026-11-21: "a loading bar
    when scanning the library from the settings menu, like Knulli does"). The thread only
    writes these fields; App._poll_background applies the result on the main thread."""
    HOLD = 0.45      # the full bar stays this long, so the end can be read
    MIN_SHOW = 0.9   # and the screen shows at least this long (a fast scan isn't a flicker)

    def __init__(self):
        self.done, self.total, self.system, self.games = 0, 1, None, 0
        self.ids = []          # the systems read so far, in the scan's order (scan_look.py: each case's colour)
        self.finished = False
        self.result = None
        self.started = time.monotonic()
        self.finished_at = 0.0

    def update(self, done, total, system, games):
        if system is not None:
            self.ids.append(system.id)      # before `done` moves: the drawing thread reads ids[done]
        self.done, self.total, self.games = done, total, games
        self.system = system.name if system is not None else None

    @property
    def fraction(self) -> float:
        return max(0.0, min(1.0, self.done / max(1, self.total)))

    def ready(self, now: float) -> bool:
        return (self.finished and now - self.finished_at >= self.HOLD
                and now - self.started >= self.MIN_SHOW)


# presses of a pad (not its releases): see App.pad_quiet
PAD_PRESSES = (pygame.JOYBUTTONDOWN, pygame.JOYHATMOTION, pygame.JOYAXISMOTION, getattr(pygame, "CONTROLLERBUTTONDOWN", -1),
               getattr(pygame, "CONTROLLERAXISMOTION", -1))
# what ends rest mode (rest.py) besides an action: a key / button / hat / mouse / finger going down, a pad plugged in
# (not a stick's drift, not a window or audio event)
REST_ENDERS = (pygame.KEYDOWN, pygame.JOYBUTTONDOWN, pygame.JOYHATMOTION, getattr(pygame, "CONTROLLERBUTTONDOWN", -1),
               pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL, getattr(pygame, "FINGERDOWN", -1), pygame.JOYDEVICEADDED)


class Wizard:
    SKIP_AFTER = 6.0

    def __init__(self, only: tuple | None = None, base: dict | None = None):
        self.steps = [
            ("up", "UP", False), ("down", "DOWN", False),
            ("left", "LEFT", False), ("right", "RIGHT", False),
            ("a", "A", False), ("b", "B", False), ("x", "X", True), ("y", "Y", True),
            ("l", "L", True), ("r", "R", True),
            ("l2", "L2", True), ("r2", "R2", True),
            ("select", "SELECT", False), ("start", "START", False),
            ("menu", "MENU", True),
        ]
        if only:   # just these buttons, keeping the rest of an existing map (L2 / R2 setup)
            self.steps = [s for s in self.steps if s[0] in only]
        self.step = 0
        self.map: dict = {k: v for k, v in (base or {}).items() if not only or v not in only}
        self.ignore_until = 0.0
        self.deadline = time.monotonic() + self.SKIP_AFTER
        self.guid = None           # PC: the controller it is for (pc/pads.py); the first one pressed, if not given
        self.held = None           # START down now: (signature, since), until it is let go (wizard_hold.py)
        self.last_set = None       # (action, monotonic time) of the button just set: drawn with a short flash


# Android (A5): screen size changes, going to / coming back from the background (another app, an emulator)
ANDROID_EVENTS = (getattr(pygame, "WINDOWSIZECHANGED", -1001), getattr(pygame, "APP_WILLENTERBACKGROUND", -1002),
                  getattr(pygame, "APP_DIDENTERFOREGROUND", -1003), getattr(pygame, "WINDOWFOCUSLOST", -1004),
                  getattr(pygame, "WINDOWFOCUSGAINED", -1005))


AUTO_ART_DELAY = 20.0          # s after start-up (and between tries) before Download art runs by itself (App._auto_art)
AUTO_ART_AFTER_SCAN = 2.0      # s after a scan before its new games' art is looked up
TV_QUIET = 0.35                # s after a press in which a TV makes nothing ready (App._between_presses)


def tv_key(event):
    from .android import tv
    return tv.key(event)



def _log_name() -> str:
    """The log's name in messages: the PC's cartshelf.log, the handheld's retroshelf.log (main.py sets it)."""
    import cartshelf
    return cartshelf.LOG_NAME

def _mixer_open() -> bool:
    try:
        return bool(pygame.mixer.get_init())
    except pygame.error:
        return False


def _night_light_free(app) -> bool:
    """MENU + Left / Right is the night light, except while a Shortcuts row waits for MENU + its new button (game_pages.py)."""
    m = app.menu
    if m is None or not getattr(m, "panel", False):
        return True
    from . import game_pages
    return game_pages.night_light_free(app)


START_IMPORTS = ("self_update", "whats_new", "update_check", "port_store_ui", "port_store", "fail_screen",
                 "studio", "console_editor",      # (the Systems page's hints ask console_editor: its first frame imported both)
                 "port_origins", "scraper", "gamelog")       # (Download art by itself, 20 s after the start: http and ssl, on a frame of a moving shelf)


START_IMPORTS_AFTER_S = 0.4   # the first frames first: the imports wait this long (SP 4 2026-12-19, round 3: they took CPU from the first frames)


def _start_imports():
    """The modules the start-up chores use (self_update.chores, from START_FRAMES on), imported on a thread after the first frame
    (SP 4 2026-12-19: importing them, whats_new's notes file included, was most of a 240-340 ms frame). An import the main thread
    asks for while this one runs just waits for it (Python's import lock); a failure here only means the chore imports it later."""
    def run():
        import importlib
        time.sleep(START_IMPORTS_AFTER_S)
        for name in START_IMPORTS:
            try:
                importlib.import_module(f"{__package__}.{name}")
            except Exception as exc:  # noqa: BLE001 - the chore imports it again and logs there
                log.info("start imports: %s not loaded ahead: %s", name, exc)
    try:
        t = threading.Thread(target=run, name="start-imports", daemon=True)
        t.start()
        return t
    except Exception as exc:  # noqa: BLE001 - never in the way of the start
        log.info("start imports: no thread: %s", exc)
    return None


class App:
    def __init__(self, cfg: Config, headless: bool = False):
        from . import start_steps
        from . import poster_look
        poster_look.BACKGROUND = not headless      # posters made on their own thread (a headless run draws them at once)
        self._steps = None if headless else start_steps.Steps()   # cartshelf.log's "start-up steps" line at the first frame
        self.cfg = cfg
        safe_fs.only_for(cfg.data_dir, getattr(cfg, "secrets_dir", None))
        from . import first_run        # asked before the welcome page's save below: after it no folder looks new (2026-12-15)
        new = not headless and first_run.is_new(cfg.data_dir)
        from . import welcome          # a new handheld: every choice that changes Knulli saved Off first, before anything else writes
        welcome.first_start(cfg, headless)       # config.json (welcome.py; owner 2026-12-01)
        from . import handoff
        self._after = handoff.after_game(cfg)   # started again by the start loop after a game (handoff.py): its record, else None
        self._loop_waits = handoff.loop_waits()   # ... the loop waits for the first frame, record or not (handoff.shown)
        if self._steps is not None and self._after:
            self._steps.before = handoff.since_end(self._after)   # (python's start and the imports: from the game's end)
        self.exit_code = 0                      # handoff.EXIT: ended to hand a game to the start loop
        self._prep_at = None                    # when the art preparation begins (handoff.PREP_AFTER; every start with a screen, P3 A)
        self._held = None                       # after a game: the picture it left, over the shelf until that is drawn (handoff.Hold)
        self.preload = None                     # handhelds: every shelf's carts loaded behind the loading screen (preload.py)
        self._warm_later = []                   # any start with a screen: the warm-up's other pieces, one per still frame (_warm_tick)
        self._awards_due = False                # after a handed-over game: RetroAchievements' refresh, once the shelf is still
        video.SCREEN = (cfg.width, cfg.height)   # "behind" video frames at the canvas size (PC: 852 wide)
        if new:            # a new install starts with the built-in look (owner's theme, 2026-11-22); headless
            first_run.apply(cfg, new=True)   # runs (tests, previews, the self-test, diagnostics) keep the plain defaults
        self.state = State.load(cfg.data_dir / "state.json")
        if not headless and on_device():
            from . import sound_guard
            sound_guard.begin()                 # does the sound system answer? On a thread, before the sounds open the device
        if not pygame.display.get_init():
            fb_layout.before_display(on_device())   # (config.load_config has usually done it already)
        pygame.display.init()
        art.reset_fonts()  # fonts from an earlier pygame session are invalid (before the init: art.reset_fonts)
        pygame.font.init()
        self.window = None
        self.gpu_watch = None      # PC: does the GPU's picture still arrive? (pc/gpu_watch.py)
        self._gpu_history, self._gpu_changes, self._gpu_off, self._keep_window, self._same_window = [], [], False, None, False
        self._keep_on = None
        self.back = None           # PC on Windows: the background mode (pc/background.py), on or not
        if not headless and profiles.PROFILES.get(getattr(cfg, "profile", ""), profiles.DESKTOP_DEV).build == "pc":
            from .pc import background
            self.back = background.start(self)
        self._mark("screen")
        self._open_display()
        if not headless:                        # after a game too: one loading screen for both (owner 2026-12-22, preload.py)
            self.splash()
            if self._after:
                handoff.hold(self, self._after)
        self._boot_step(0.05, "Controllers")
        self.input = Input(self.state.joy_map, pad_defaults=not on_device())
        self._boot_step(self.BOOT["Controllers"], "Sounds and theme")
        from .config import PROJECT_ROOT
        from . import sounds as sounds_mod
        from .sounds import Sounds
        sounds_mod.CACHE[0] = None if headless else cfg.data_dir / "cache"   # the made sounds kept on the card (sounds.load / save)
        from . import bars as bars_mod
        bars_mod.DISK[0] = None if headless else cfg.data_dir / "cache"   # the bars' grain map kept on the card (bars._grain_load / save)
        self.sounds = Sounds(cfg.sounds if not headless else "off")
        self._mark("theme")          # (start-up steps: "Sounds and theme" is the sounds' share; owner 2026-12-03, 1.3-1.4 s after a game)
        self.theme = Theme.load(cfg.data_dir / "theme.json", handheld=self._handheld())
        from . import cart_shuffle
        cart_shuffle.ON[0] = cart_shuffle.offered(cfg)
        self._mark("renderer")
        self.renderer = Renderer(cfg, self.theme)
        art.use_cart_photos(cfg.cart_art != "cartshelf")
        art.use_logo_labels(cfg.logo_labels)
        self.library: dict = {}
        self.shelves: list = []
        self.mode = "home"
        self.home_i = 0
        self.home_cam = 0.0
        self.shelf_i = 0
        self.cam = 0.0
        self.shelf_t = 1.0
        self.shelf_dir = 0
        self.menu: Menu | None = None
        self.loading = None        # the loading screen (loading_look.py): {game, start, error, wait}
        self.toast = None
        self.bin_drop = None       # a game on its way into the bin (bin_drop.py)
        self.waking = None         # the console waking up as its shelf opens (wake.py)
        self.lamp = None           # the lamp going out when the idle dim starts (lamp.py)
        self.studio_move = None    # the cart on its way to / from the Cart Editor (studio_move.py)
        self.jump_tab = None       # the tab after an L2 / R2 jump (jump_tab.py)
        self.star_peel = None      # the favourite's star being peeled off (star_sticker.py)
        self.time_chip = None      # the time just played, counting up (time_chip.py)
        self.seal_data = self.seal_waits = self.seal_stamp = None     # a new award being stamped (seal_stamp.py)
        self.shuffle = None        # the carts hopping to a new sort's places (sort_shuffle.py)
        self.empty_move = None     # an empty shelf's plus drawing itself (empty_shelf.py)
        self.fold = None           # Android: the last screen size's picture, fading (android/fold.py)
        self.toast_in = None       # how it comes in (motion.py)
        self.wizard: Wizard | None = None
        self.pads = None           # PC: a button set-up per controller (pc/pads.py)
        self.entry: TextEntry | None = None
        self.device = Device(cfg.data_dir, live=on_device())
        from . import cpu_speed
        cpu_speed.at_start(self.device)    # Game Settings > CPU speed, put back if a game's script changed it (cpu_speed.py)
        from .ingame import setting as ingame
        if ingame.here(cfg):
            ingame.apply(cfg, self.device.conf)      # RetroArch listens for the in-game menu while it is On (knulli.conf)
            ingame.clear_layer()                     # (a menu layer a killed watcher left on over the screen: off)
            ingame.swaps_back(cfg, start=True)       # (a game's swap CartShelf was closed over before it had gone off)
            ingame.one_listener(cfg)                 # (games played while CartShelf was closed: each left one more listener on the pad)
        if self.device.live:                         # every game's rumble strength (Controls & Wi-Fi > Vibration, rumble.py)
            from . import rumble
            rumble.apply(self.device, cfg.vibration)
        from . import art_download
        downloads = art_download.menus()
        self.accounts = downloads.load_accounts(cfg) if downloads else None      # the picture sites' log-ins; none in the Android app (art_download.py)
        self.job = None                                              # Download art's job (scraper.ScrapeJob)
        self._auto_art_at = None if headless else time.monotonic() + AUTO_ART_DELAY   # App._auto_art: first try after start-up
        self._art_rescan = False                                    # a self-started job found art the shelves don't show yet
        self._auto_art_seen = set()                                  # game keys a self-started job already went through
        self._art_asked_keys = None                                  # App._art_asked (read on first use)
        self._asked_lock = threading.Lock()                          # ... and added to from the art job's thread
        self._auto_art_found = 0                                     # found by self-started runs not yet told (a game stopped one)
        self.scanning: ScanProgress | None = None   # START > Rescan games in progress
        self._quiet = None   # the background rescan after starting from the saved library
        self._first_frame = threading.Event()   # set by the first render; headless (no frames): set now
        if headless:
            self._first_frame.set()
        poster_look.after_first_frame(self._first_frame)   # (SP 6 t1: making 4 posters in the first frame's time: 234 ms vs 81)
        self._quiet_steps, self._quiet_lib = [], None   # its result swapped in a piece per update (_finish_quiet_scan)
        from . import gone
        self.gone = gone.Watch()                   # games whose file is gone leave the shelf on screen (gone.py)
        self.video = None          # the video snap playing (video.Player), see _update_video
        self._clip_done = None     # the game whose preview had its minute (CLIP_MAX_S): label art until another is picked
        self.last_press = time.monotonic()   # the last real press: idle heat (long_idle) and rest mode (rest.py) count from it
        self.ffmpeg_line = None    # PC: the one line asking to get FFmpeg when a video needs it (pc/ffmpeg_line.py)
        self._rest = (None, 0.0)   # (game key, since when) the shelf has rested on that game
        self._signin_result = None
        self.running = True
        self._bg = None             # one slow device job on a thread (Wi-Fi), see App.background
        self.t = 0.0               # animation clock (seconds), see anim.py
        self.fx = Effects()
        self.pending = None        # (game, time) to launch once the insert animation ends
        self.remote_dir = Path("/tmp") if on_device() and (cfg.data_dir / "test-hooks").is_file() else None   # remote launch hook, only for testing: an empty file "test-hooks" in the data folder turns it on
        self._remote_checked = -1.0
        # remote test commands (remote_cmd.py, 2026-11-22): device profiles only, never a PC
        from . import remote_cmd
        from .profiles import PROFILES
        device = getattr(PROFILES.get(cfg.profile), "device", False)
        self.remote_cmd = remote_cmd.Channel(self.remote_dir if device else None)
        frame_times.from_env()      # CARTSHELF_FRAME_TIMES=<file.csv>: every frame's parts from the start (frame_times.py)
        # a frame that would show the same picture again isn't drawn or pushed (redraw.py; CARTSHELF_REDRAW=all: every frame)
        self.redraw = redraw.Redraw(enabled=os.environ.get("CARTSHELF_REDRAW", "") != "all")
        from . import cpu_boost
        self.cpu_boost = cpu_boost.for_app(cfg)    # a short CPU floor after a still screen (RG SP only; cpu_boost.py)
        self.cpu_boost.loading()                   # ... and a gentler clock from here until the shelf is up, while the chip is warm
        self.memory_keeper = None                  # (memory_keeper: likewise)
        self.heat = None                           # (heat_guard: made once the build and pointer are known, below)
        self._redraw_why = ""
        self._frame_present = False
        self.pad_quiet = 0.0        # PC: pads are ignored until then (a press meant for the game that has just gone)
        self.playing = None         # PC: the emulator game running beside CartShelf (pc/playing.py)
        self.game_running = False   # True while launcher.run has a game on screen
        self.last_game = None       # (start, end) wall-clock of the last game: requests from then are refused
        self.spins: dict = {}      # disc key -> resting spin angle
        self.level_popup = None    # (kind, value, time) shown by CartShelf itself (night light)
        self.studio = None         # the cart studio, while it's open (studio.py)
        self._select_at = None     # SELECT went down here (App.t): a tap = Favourite, held = Random
        self._spin = None          # Random's spin onto its pick (pick.py), while it runs
        desk.refresh(desk.path_for(cfg.data_dir))
        from . import own_stickers
        own_stickers.use(cfg.data_dir)                       # <data>/stickers: the user's own stickers (own_stickers.py)
        self.desk = desk.load(desk.path_for(cfg.data_dir))   # stickers on the desk (desk.py)
        self.desk_upright = desk.load_upright(desk.path_for(cfg.data_dir))   # ...and an upright phone's
        self.desk_editor = None    # Theme > Desk stickers, while it's open
        self.poster_pick = None    # a poster's game and picture being chosen (poster_pick.py), the Desk Editor waiting
        if self.cfg.data_dir:      # pictures fetched for a poster and not picked, left by a crash or a power-off: gone
            from . import poster_pick
            poster_pick.clear_fetched(self.cfg.data_dir)
        self.program_pics: dict = {}   # PC: what the pictures of the user's programs on the Systems page were made of
        self.search = None         # the search screen, while it's open (search.py)
        self.search_shelf = None   # the "Search" shelf of the last search's matches
        self.store_shelf = None    # the private port store's "Get more ports" shelf while it is open (port_store_ui)
        self.search_from = None    # (mode, shelf id) to go back to when it closes
        self._warmth_save = None
        self.shelf_label = None    # (shelf id, time) when a shelf was opened: its name fades
        self._boot_step(self.BOOT["Sounds and theme"], "Your games")
        # PC/Lite split (2026-11-22): the PC build adds the store shelves (Steam...) and their
        # scanners; the handheld keeps exactly SYSTEMS and no sources (pc/ is never imported there)
        build = profiles.PROFILES.get(getattr(cfg, "profile", ""), profiles.DESKTOP_DEV).build
        self.build = build
        if build == "pc":
            from .pc.ffmpeg_line import Line
            self.ffmpeg_line = Line()
        from . import game_defaults as _game_defaults
        _game_defaults.text_at_start(self)        # Large text once per handheld, any later pick kept (owner 2026-12-20)
        from . import art as _art
        _art.set_text_scale(self.text_percent())   # Text size: the PC's slider, the handheld's four steps (Android: as drawn)
        from . import shapes as _shapes
        _shapes.use_disk_cache(cfg.data_dir / "cache" / "picture_sizes.json")   # shape pictures' sizes known from the last start
        from . import wall_scene as _wall_scene
        # the start-up wall's big blurs from the last start, only those, at most wall_scene.BLUR_MB (owner, 2026-11-28: "Just cache
        # it once"; for every view it made 134 files / 49 MB on the SP in an hour): render / on_action end the start-up window
        _wall_scene.keep_blurs_in(cfg.data_dir / "cache" / "blur")
        self._renders = 0
        self.exit_key = None          # Android: the game whose cart still has to come out (android/exit_show.py)
        self.exit_frames, self.exit_cold = 0, False
        self.fresh_plan = None         # Android: started so that an old RetroArch may only end itself (android/fresh.py)
        self.fresh_left = None         # ... (game key, when) it was left: its save may not be written yet
        self.fresh_wait = None         # ... the question about it
        self.android_watch = None      # Android: looking for its return (android/launch_watch.py)
        self.android_game = None      # Android: (game key, start time) of a game an emulator is showing
        self._epic_poll = None          # PC: pc/epic_covers.poll (new Epic covers -> quiet rescan)
        self.systems = systems_for_build(build)
        if cfg.profile == "portmaster" or os.environ.get("CARTSHELF_FIND_GAMES"):   # other firmwares: game_places.py (never imported on the SP)
            from . import game_places
            game_places.install(cfg)
        if build == "pc":
            from . import pc
            pc.setup(cfg)   # ES-DE's ROM folder when the user has none of their own; launcher icons
            self.systems = pc.visible_systems(self.systems)   # no shelf for a launcher that isn't installed
            self.sources = pc.sources()
            from .pc import epic_covers
            self._epic_poll = epic_covers.poll
            from .pc import pads as pads_mod
            self.pads = pads_mod.Pads(cfg.data_dir)
            self.input.use_pads(self.pads)
            self.scan_systems = self.systems    # + the newer consoles (PS2 ... Switch)
            notices = pc.start_notices(cfg)     # e.g. "ROM folder not found: D:\ROMs"
            from .pc import custom_menus        # the user's own shelves and programs (PC/Lite session)
            self.pc_menus = custom_menus
            from . import pointer as pointer_mod   # mouse + touch (PC/Lite session; owner-approved 2026-11-22)
            pointer_mod.enable(True)
            self.pointer = pointer_mod.Pointer()
        elif build == "android":   # the full app on Android (Android session, android-full-app-plan-2026-11-23.md)
            from .android import app_setup
            app_setup.setup(cfg)                # the shared data / art folders and the private log-in folder
            self.systems = app_setup.visible_systems(self.systems)   # shelves only where an installed app can play
            from . import pointer as pointer_mod   # touch first on phones, pads too (pointer.py, as on the PC)
            pointer_mod.enable(True)
            self.pointer = pointer_mod.Pointer()
            self.pc_menus = None                # never import cartshelf.pc on Android
            self.scan_systems = self.systems    # the playable ones only, on the phone and on cards
            self.sources = (app_setup.card_source(cfg, self.scan_systems),)   # ROMs on SD cards / USB drives (A9)
            notices = []
        else:
            from . import pointer as pointer_mod   # the handheld: no mouse / touch, nothing recorded
            pointer_mod.enable(False)
            self.pointer = None
            self.pc_menus = None                # never import cartshelf.pc on the handheld
            self.sources = ()
            self.scan_systems = None            # library.SYSTEMS, as always
            notices = []
        from . import heat_guard
        from . import memory_keeper
        self.memory_keeper = memory_keeper.for_app(self)       # gives freed memory back at rest, keeps less when little is left
        self.heat = heat_guard.for_app(self)    # idle on the menu and dangerously hot: sleep (live handheld only; heat_guard.py)
        self._headless = headless
        self.nap = None
        if build == "pc" and not headless:
            from .pc import pause
            self.nap = pause.start(self)
        from . import kiosk as kiosk_mod                 # kiosk mode (its own session's module; off by default)
        can_lock = True
        if build == "android":       # judged at the start only (owner, 2026-11-23): no controller = no way to unlock
            from .android import pads
            can_lock = pads.connected(self)
            pads.log_list(self)
            if cfg.kiosk_touch and not can_lock:       # ...or a touch screen that has unlocked it before
                from .android import kiosk_corners
                can_lock = kiosk_corners.touchscreen()
        self.kiosk = kiosk_mod.from_config(cfg, can_lock)
        from . import press_lock               # press-code lock (owner 2026-12-08, pick A): off by default
        self.press_lock = press_lock.from_config(cfg)
        self.code_entry = None                 # press_lock.CodeEntry while a code is being chosen
        if self.press_lock.recover(cfg):       # cartshelf-unlock.txt on the card: the way back without the code
            self.save_press_lock()
        if not headless:
            self.press_lock.start()            # locked after a power-on or a sleep (not after a restart in the same boot)
        self.wifi_page = None        # Android: Add games over Wi-Fi's page (android/wifi_look.py)
        self.kiosk_screen = None     # "notice": the unlock buttons, shown when kiosk is turned on
        self.combo_entry = None      # kiosk.ComboEntry while the user picks unlock buttons
        self.page = None             # a full-screen page (Info, Play stats, Backup & restore): App.open_page
        self.resume_prompt = None    # (game, resume.ResumePrompt) while "Resume / Start over" is asked
        self.whats_new = None        # whats_new.Card: the "New in X" card after an update, until it closes
        from . import switcher as switcher_mod     # quick switcher (its own session; owner: hold START 0.5 s)
        self.start_hold = switcher_mod.StartHold()
        self.switcher = None         # a switcher.Switcher while the recent-games carousel is open
        self._r_at = None            # R1 went down here (App.t): a tap = sort, held = the filter picker
        self.filter_pick = None      # {"shelf": id, "sel": i} while "Show on this shelf" is open
        self._resume = None          # (game key, choice, prompt) for the launch that follows the answer
        menus.KIOSK[0] = self.kiosk
        from . import screensaver, screensaver_look     # screensaver (owner-approved 2026-11-22; its own session)
        self.saver = screensaver.from_config(cfg)
        self.idle_light = None       # handheld: the real backlight down while idle (idle_light.py, owner 2026-12-18)
        if self.build == "lite" and menus.knulli_build(self):
            from .idle_light import IdleLight
            self.idle_light = IdleLight(self.device, cfg)
            self.idle_light.at_start()
            self.saver.on_change = self.idle_light.on_change
        self._saver_cache = screensaver_look.Cache()
        try:      # Moonlight (moonlight_menus, its own session): paired -> its shelf + PC games list; else nothing
            from . import moonlight_menus
            moonlight_menus.startup(self)
        except Exception:  # noqa: BLE001 - streaming must never stop a start-up
            log.exception("Moonlight start-up hook failed")
        if not headless:     # a move to the trash that a crash or power cut stopped is undone first (trash_pages.py)
            from . import trash_pages
            trash_pages.recover(self)
        self._mark("library")
        self.rescan(initial=True)
        if self._after:                         # back after a handed-over game: where the user was, its play time, the eject
            self._mark("back where you were")
            try:
                handoff.pick_up(self, self._after)
            except Exception:  # noqa: BLE001 - the way back must never stop a start
                log.exception("after the game: not picked up")
            self._mark("pages")
        for text in notices:
            self.notify(text, 6)
        if build == "pc" and not headless:   # first start: where are your games? (rom_setup.py, 2026-11-22;
            # headless runs: tests, previews, the self-test, never ask)
            from . import rom_setup
            if rom_setup.needed(cfg):
                try:
                    from .pc import demo_games
                    self.menu = (demo_games.ask(self, lambda: rom_setup.page(self)) or rom_setup.page(self)).load()
                except Exception as exc:  # noqa: BLE001 - a question must never stop start-up
                    log.warning("ROM folder setup not shown: %s", exc)
            else:
                try:
                    from .pc import demo_games
                    page = demo_games.ask_again(self)            # (once)
                    if page is not None:
                        self.menu = page.load()
                except Exception as exc:  # noqa: BLE001
                    log.warning("demo games not asked: %s", exc)
        elif build == "android" and not headless:   # no games: say where we looked and why (owner, 2026-11-23)
            from .android import first_run
            first_run.maybe(self)
        if welcome.pending(self) and welcome.applies(cfg, headless):   # the handheld's first-launch page, until Continue (welcome.py)
            self.menu = welcome.page(self).load()
        if build == "android":                    # a game was out when CartShelf was closed: its shelf, its cart
            from .android import exit_show
            exit_show.cold(self)
        self._boot_step(self.BOOT["Your games"], "Pictures")
        # the first frame's pieces only, the rest one per still frame (_warm_tick): after a game, and since P1 (manager 2026-12-05) at
        # every start that shows a screen too (SP cold boots: Pictures 3.9-4.1 s vs 0.6-0.9 s after a game). Headless: everything now
        if not headless:
            from . import preload
            if preload.here(self):
                preload.early(self)
        self.renderer.warm_up(self, later=self._warm_later if (self._after or not headless) else None)
        if self.preload is not None:
            self._mark("loading")
            preload.loading_screen(self)
            if self._held is not None:
                self._held.pic = self.canvas.copy()
        if self.preload is None:
            self._boot_step(self.BOOT["Pictures"], "Ready")
        self._mark("logo")           # (start-up steps, measurement only (P2): the logo motion's set-up; ~0 after a game, none is made)
        self.opening = None          # the start-up logo becoming the shelf (logo_shelf.py)
        if not headless and motion.on(cfg, "logo") and not self._after:
            from . import logo_shelf
            try:
                self.opening = logo_shelf.start(self)
            except Exception as exc:  # noqa: BLE001 - a picture must never stop start-up
                log.warning("start-up motion not made: %s", exc)
        self._splash_bg = None
        self._mark("prep")           # (start-up steps, P2: the rest of App's set-up, up to the first frame; the art preparation waits, P3 A)
        if not headless:   # every cart's art, prepared once in the background (art.start_prep)
            from . import scale
            if build == "pc" and scale.ART != scale.OLD and self.renderer.art.cache_dir is not None:
                from .pc import label_store
                self.renderer.art.keeper = label_store.Keeper(self.renderer.art.cache_dir, art.base_h(), self.renderer.art.used_files)
            # the shelf first, the preparation a little later: after a game, and since P3 A (manager 2026-12-05) at a cold start too
            # (at once it was most of the SP cold boot's 1.3 s "prep" step; the labels are fitted on demand meanwhile, as after a game)
            self._prep_at = time.monotonic() + handoff.PREP_AFTER
        self.perf = Perf(cfg.data_dir / "perf.log" if not headless else None)
        if not headless:
            self.perf.watch()            # names the cause of a stalled frame in perf.log (2026-11-22)
        # the device's volume / brightness keys: show the new level (osd.py)
        self.levels = None
        from .menu_held import Held
        self.menu_held = Held()      # MENU held: its symbol, then the controls overlay (menu_held.py)
        if on_device() and not headless:
            from .osd import LevelWatcher
            self.levels = LevelWatcher(self.device.volume, self.device.live_brightness).start()
        from . import knulli_saver
        knulli_saver.at_start(self)      # Knulli's own idle dim off, its sleep kept (knulli_saver.py; owner 2026-12-01)
        from . import game_defaults
        game_defaults.at_start(self)     # Rewind on out of the box, once, a person's own choice kept (game_defaults.py; owner 2026-12-18)
        # SSH connected / SD card being written, for the bottom line (remote_status.py, 2026-11-22)
        self.remote = None
        if on_device() and not headless:
            from .remote_status import Status
            self.remote = Status().start()
        if on_device() and not headless:
            # a preview ffmpeg an earlier CartShelf left behind (games first, 2026-12-10), on a thread: its /proc walk at start-up
            # is the kind of read that stalled behind start-up I/O (SP 4 2026-12-19). me=-1: only orphans (parent 1), so it can
            # never end a video snap this CartShelf starts meanwhile
            threading.Thread(target=video.sweep, kwargs={"me": -1}, name="video-sweep", daemon=True).start()
        if self.levels is not None:
            self.levels.on_post = rest.wake       # a volume / brightness card ends a resting wait at once (rest.py)
            if self.idle_light is not None:
                self.levels.own_light = self.idle_light.moving     # the light coming back from idle is no brightness key
        if on_device() and not headless and os.path.exists("/dev/disp"):
            # the in-game menu's hardware layer: asked on a new board / screen (the first setup, a card moved to another
            # handheld), in the background; the answer is kept in the data folder (ingame/layer.probe; owner 2026-12-15)
            def _probe_layer(data=str(cfg.data_dir)):
                try:
                    from .ingame import layer as layer_mod
                    layer_mod.probe(saved=os.path.join(data, layer_mod.SAVED_NAME))
                except Exception as exc:          # noqa: BLE001 - the watcher asks again at the first opening
                    log.warning("layer probe: %s", exc)
            threading.Thread(target=_probe_layer, name="layer-probe", daemon=True).start()
        self._last_frame = time.perf_counter()
        self.at_rest = False                  # rest.py: no bob, no video snap, REST_FPS while nothing moves
        self._input_wait = rest.InputWait() if (rest.applies(self) and on_device() and not self._headless) else None   # resting: block on the buttons
        self.foreign_game = None              # rest.py: a game CartShelf didn't start holds the screen (its command line)
        self._foreign_at = 0.0                # when to look for one next (monotonic)
        self._foreign_watch = None            # rest.ForeignWatch: the look runs on its own thread (made at the first look, device only)
        self._sound_rested = False            # the sound device let go while resting (_rest_sound)
        # the button setup starts by itself on the device only; a PC uses the keyboard and SDL's
        # standard pad mapping (START > Controllers > Set up controller is still there) (2026-11-22)
        if on_device() and not headless and self.input.joysticks and not self.state.joy_map:
            from . import knulli_pads      # Knulli already knows the built-in pad: its buttons, no setup (owner, 2026-12-15)
            known = knulli_pads.for_pads(self.input.joysticks)
            if known:
                self.state.joy_map = known
                self.state.xy_right = True
                self.input.joy_map = dict(known)
                self.state.save()
            else:                          # a pad Knulli doesn't know: Button setup as before
                self.wizard = Wizard()
        elif on_device() and not headless and self._mend_buttons():
            pass
        elif on_device() and self.needs_trigger_setup():   # a button map from before L2 / R2 were used: ask once
            self.state.asked_triggers = True
            self.state.save()
            if not headless and self.input.joysticks:
                self.start_trigger_setup()
        if not headless:
            # everything made at start-up (library, art tables, ~270 MB on the SP) is kept for good: the
            # garbage collector stops re-walking it in every full pass (SP perf.log 2026-11-22: 35-50 ms
            # "still" frames with nothing drawn)
            import gc
            gc.freeze()

    def _mend_buttons(self) -> bool:
        """X and Y the right way round, where an earlier version took them from an entry that has them swapped (knulli_pads.XY_SWAPPED).
        Once only: whoever swaps them in Button setup afterwards keeps them so (such a map looks just like the wrong one)."""
        from . import knulli_pads
        if not self.state.joy_map or self.state.xy_right or not knulli_pads.listed(self.input.joysticks):
            return False
        known = knulli_pads.mend(self.state.joy_map, self.input.joysticks)
        self.state.xy_right = True
        if not known:
            self.state.save()
            return False
        log.info("buttons: X and Y put the right way round for this pad")
        self.state.joy_map = known
        self.input.joy_map = dict(known)
        self.state.save()
        return True

    def needs_trigger_setup(self) -> bool:
        m = self.state.joy_map
        return bool(m) and not self.state.asked_triggers and not {"l2", "r2"} & set(m.values())

    # -- display ------------------------------------------------------------

    def _android(self) -> bool:
        """The full app on Android (profile build "android"); _open_display runs before App.build is set."""
        prof = profiles.PROFILES.get(getattr(self.cfg, "profile", "") or "", profiles.DESKTOP_DEV)
        return prof.build == "android"

    def _open_display(self):
        gpu_screen = False        # the handheld: opened for the graphics chip (gpu_carts.py)
        if self._android():   # Android: the whole screen; the canvas is its own surface (resize_canvas, present)
            self.window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            from .android import orientation
            orientation.free()                 # SDL has just locked it to this shape
            pygame.mouse.set_visible(False)
        elif on_device():   # the handheld: exactly as always
            from . import gpu_carts
            if self.cfg.fullscreen and gpu_carts.wanted(self.cfg) and os.environ.get("CARTSHELF_GPU_CARTS_SCALED", "1") == "1":
                # turned carts on the GPU (gpu_carts.py, prototype): the same screen through SDL's own renderer, so the
                # carts can be drawn on it; the CPU path (pygame.display.flip) uploads the canvas exactly as SDL did before
                gpu_carts.GPU.fail = gpu_carts.forced_failure()
                try:
                    if gpu_carts.GPU.fail == "screen":
                        raise pygame.error("a test asked for it")
                    self.window = pygame.display.set_mode((self.cfg.width, self.cfg.height), pygame.FULLSCREEN | pygame.SCALED)
                    gpu_screen = True
                except pygame.error as exc:
                    log.warning("gpu carts: SCALED screen refused (%s): the plain one", exc)
                    gpu_carts.REFUSED[0] = f"screen refused: {exc}"
                    pygame.display.quit()      # (nothing of the refused one left behind)
                    pygame.display.init()
                    self.window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                pygame.mouse.set_visible(False)
            elif self.cfg.fullscreen:
                self.window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                pygame.mouse.set_visible(False)
            else:
                s = self.window_scale()
                self.window = pygame.display.set_mode((int(self.cfg.width * s), int(self.cfg.height * s)))
                pygame.mouse.set_visible(True)
        else:             # a PC: Window / Borderless / Full screen (display_mode.py, owner 2026-11-22)
            from . import display_mode
            mode = display_mode.mode_of(self.cfg)
            at = None
            if self.back is not None:
                self.back.closing()
                at = self.back.area if self.back.on else None
            extra = () if at is None else (at, False) if self._same_window else (at,)      # False: it isn't hidden meanwhile
            self._fit_canvas(display_mode.canvas_units(
                mode if at is None else "borderless",
                (at[2] - at[0], at[3] - at[1]) if at is not None else (self._keep_on[1][2:] if self._keep_on is not None else display_mode.desktop_size()),
                self._normal_units()))
            s = self.window_scale() if mode == "windowed" else 1
            wanted = (int(self.cfg.width * s), int(self.cfg.height * s))
            on = {"on": self._keep_on} if self._keep_on is not None else {}
            if self._keep_window is not None:
                wanted = self._keep_window[1]
            # PC speed fix 1 (pc-speed-2026-11-22): SDL scales the picture on the GPU when it can (same look as the
            # CPU path below; display_mode.plan_for); anything it can't do opens the CPU way, as before
            got = None if self._gpu_off else \
                display_mode.open_gpu(mode, wanted, (self.cfg.width, self.cfg.height), self.cfg.sharp_scaling, *extra,
                                      **({"keep": self._keep_window[0]} if self._keep_window is not None else {}), **on)
            self._gpu = got[1] if got else None
            self.window = got[0] if got else display_mode.open_window(mode, wanted, *extra, **on)
            self.gpu_watch = None
            if got:
                from .pc import gpu_watch
                self.gpu_watch = gpu_watch.GpuWatch(display_mode.handle(), self._gpu_history, self._gpu_changes,
                                                    full=mode in display_mode.FULL and at is None)
            self.cfg.fullscreen = mode in display_mode.FULL   # older code still reads it
            from .profiles import PROFILES
            if getattr(PROFILES.get(self.cfg.profile), "build", "") == "pc":
                from .pc import pause
                pause.let_go()
            if at is not None:
                self.back.opened()
        pygame.display.set_caption("CartShelf")
        size = (self.cfg.width, self.cfg.height)
        fmt = (self.window.get_bitsize(), tuple(self.window.get_masks()))
        log.info("screen: %s, %sx%s, %s bits, masks %s", pygame.display.get_driver(),
                 *self.window.get_size(), fmt[0], fmt[1])
        from .gpu_carts import GPU
        if not GPU.attach(self.cfg) and gpu_screen:
            # no working graphics chip behind it: SDL would draw that screen in software, slowly or not at all. The plain
            # screen instead, made anew as after a game, and no second try in this run.
            gpu_carts.REFUSED[0] = GPU.why
            log.warning("gpu carts: %s: the plain screen instead", GPU.why)
            GPU.lost()
            pygame.display.quit()
            pygame.display.init()
            return self._open_display()
        log.info("gpu carts: %s%s", GPU.why, f" ({GPU.driver})" if GPU.driver else "")
        first = getattr(self, "_screen_fmt", None)
        if first is None:
            self._screen_fmt = fmt
        changed = first is not None and fmt != first
        if changed:
            log.warning("the screen came back in another format (was %s bits, masks %s): drawing "
                        "off-screen and copying each frame", first[0], first[1])
        if self.window.get_size() == size and not changed and not self._android():
            self.canvas = self.window   # the RG SP: draw straight onto the screen, no copy per frame
        else:   # the PC (drawn, then scaled), or a screen whose format changed after a game
            self.canvas = pygame.Surface(size).convert()
        self._after_canvas_change()       # PC, canvas B: a new shape of screen

    def _normal_units(self) -> tuple:
        """The profile's canvas in the handheld's units (the PC: 852 x 480)."""
        prof = profiles.PROFILES.get(getattr(self.cfg, "profile", "") or "", profiles.DESKTOP_DEV)
        if prof.device:   # a handheld profile run on a PC (CARTSHELF_SCREEN tests): the units its screen gave (config.load_config)
            k = getattr(self.cfg, "draw_scale", 1.0) or 1.0
            return int(round(self.cfg.width / k)), int(round(self.cfg.height / k))
        return prof.width or 852, prof.height

    def _fit_canvas(self, units) -> None:
        """PC, canvas B: the canvas's real size for `units` (display_mode.canvas_units); set before the window opens, so
        the window and the GPU plan are made for it. What was drawn at the old size is let go after (App._canvas_changed)."""
        from . import scale as scale_module
        size = scale_module.canvas_size(units[0], units[1], getattr(self.cfg, "draw_scale", 1.0) or 1.0)
        if size != (self.cfg.width, self.cfg.height):
            log.info("canvas %sx%s -> %sx%s (the shape of the screen)", self.cfg.width, self.cfg.height, *size)
            self.cfg.width, self.cfg.height = size
            video.SCREEN = size
            self._canvas_changed = True

    def _after_canvas_change(self) -> None:
        """After _open_display made a canvas of another size (canvas B): as resize_canvas, without a new surface."""
        if not getattr(self, "_canvas_changed", False):
            return
        self._canvas_changed = False
        if getattr(self, "renderer", None) is None:          # (at start-up the Renderer is made after this)
            return
        video.SCREEN = (self.cfg.width, self.cfg.height)
        self._scaled = self._mid = self._still = None
        self.renderer = Renderer(self.cfg, self.theme)
        self.renderer.warm_up(self)
        from . import pointer as pointer_mod
        pointer_mod.enable(pointer_mod.ACTIVE[0])
        if getattr(self, "desk_editor", None) is not None:
            self._keep_desk(self.desk_editor)
            self._new_desk_editor()

    def resize_canvas(self, width: int, height: int) -> bool:
        """Android (C4, 2026-11-22): the screen changed size without a restart (the Galaxy Z Flip folded to its cover
        screen or opened, the phone turned). `width` x `height` = the new canvas in real pixels, from
        cartshelf/android/screen.fit (the caller has already re-opened the display if it needed to). The canvas is
        always a new surface (never the old window), the scaled copies, the still page picture and the Renderer with
        all its caches are made fresh at the new size; state, shelves, selection, menus and the draw scale are kept.
        Never called on the SP or the PC. False when the size didn't change."""
        size = (int(width), int(height))
        if size == self.canvas.get_size() and self.canvas is not self.window:
            return False
        if motion.on(self.cfg, "fold"):
            from .android import fold
            self.fold = fold.start(self.cfg, self.canvas, size)
        self.cfg.width, self.cfg.height = size
        video.SCREEN = size
        win = pygame.display.get_surface()
        if win is not None:
            self.window = win
        self.canvas = pygame.Surface(size).convert() if win is not None else pygame.Surface(size)
        self._scaled = None          # present()'s scaled copies, sized from the old canvas
        self._mid = None
        self._still = None           # the cached page / resume-prompt picture
        self.renderer = Renderer(self.cfg, self.theme)
        self.renderer.warm_up(self)  # as at start-up and after a game: the first frame at the new size isn't bare
        from . import pointer as pointer_mod
        pointer_mod.enable(pointer_mod.ACTIVE[0])   # drops the tap targets of the old size, keeps it on / off
        if getattr(self, "desk_editor", None) is not None:      # turned or folded in the Desk Editor: that way's stickers
            self._keep_desk(self.desk_editor)
            self._new_desk_editor()
        log.info("canvas resized to %sx%s", *size)
        return True

    def splash(self) -> None:
        """A start-up picture, shown at once while the library loads (2026-11-19: with
        EmulationStation off at power-on, this follows Knulli's boot logo). Uses
        <data_dir>/splash.png if there is one, else draws the name."""
        from .scale import px as P          # project B: the handheld's units at the canvas scale
        c = self.canvas
        w, h = c.get_size()
        c.fill((16, 16, 22))
        path = self.cfg.data_dir / "splash.png"
        shown = False
        if path.is_file():
            try:
                img = pygame.image.load(str(path))
                k = min(w / img.get_width(), h / img.get_height())
                img = pygame.transform.smoothscale(img, (max(1, int(img.get_width() * k)),
                                                         max(1, int(img.get_height() * k))))
                c.blit(img, ((w - img.get_width()) // 2, (h - img.get_height()) // 2))
                shown = True
            except (pygame.error, OSError) as exc:
                log.warning("splash.png not shown: %s", exc)
        if not shown:   # CartShelf's own start-up screen: the code-drawn desk wood (scene.backdrop,
            # owner 2026-11-21: replaced the AI picture) + the code-drawn shelf-of-cases logo (logo.py)
            from . import boot_look, logo, scene
            try:
                where = boot_look.place(w, h)
                c.blit(scene.backdrop(w, h), (0, 0))
                c.blit(logo.draw(where.zoom), where.at)
                title = art.font(P(48)).render("CartShelf", True, (240, 236, 226))
                c.blit(title, ((w - title.get_width()) // 2, where.title_y))
                self._splash_bar_y = where.bar_y  # the progress bar sits under the name
                shown = True
            except (pygame.error, OSError) as exc:
                log.warning("start-up art not shown: %s", exc)
        if not shown:
            title = art.font(P(54)).render("CartShelf", True, (240, 236, 226))
            c.blit(title, ((w - title.get_width()) // 2, h // 2 - title.get_height() + P(6)))
            pygame.draw.line(c, (210, 140, 50), (w // 2 - P(70), h // 2 + P(20)), (w // 2 + P(70), h // 2 + P(20)), P(3))
            self._splash_bar_y = h // 2 + P(44)
        elif not hasattr(self, "_splash_bar_y"):   # the owner's own splash.png: bar near the bottom
            self._splash_bar_y = h - P(70)
        self._splash_bg = c.copy()
        self._boot_step(0.0, "Starting")

    # start-up steps and how much of the bar each fills when it's done (2026-11-22; weights from
    # tools/profile_startup.py: controllers ~0.5 s, pictures ~0.5 s, the rest quick)
    BOOT = {"Controllers": 0.35, "Sounds and theme": 0.42, "Your games": 0.58, "Pictures": 1.0}

    def _mark(self, name: str) -> None:
        """A start-up step begins (start_steps.py; nothing headless or after the first frame)."""
        steps = getattr(self, "_steps", None)
        if steps is not None:
            steps.mark(name)

    def _boot_step(self, fraction: float, label: str, mark: bool = True) -> None:
        """Redraw the start-up screen with the bar at `fraction` and the step's name (only
        while the start-up screen is up: headless runs never draw it). The step's start is marked for the log."""
        if mark:
            self._mark(label)
        bg = getattr(self, "_splash_bg", None)
        if bg is None:
            return
        from . import boot_look
        self._tint_due = None
        self.canvas.blit(bg, (0, 0))
        boot_look.draw(self.canvas, fraction, label, self._splash_bar_y)
        self.present()
        pygame.event.pump()

    def window_scale(self) -> float:
        """The window size multiplier, made smaller if the window wouldn't fit the screen
        (whole numbers when sharp scaling is on, so pixels stay square and crisp)."""
        s = self.cfg.window_scale
        if self.cfg.sharp_scaling:
            s = max(1, int(s))
        try:
            sizes, n = pygame.display.get_desktop_sizes(), self._keep_on[0] if getattr(self, "_keep_on", None) is not None else 0
            desk_w, desk_h = sizes[n if n < len(sizes) else 0]
        except (AttributeError, IndexError, pygame.error):
            info = pygame.display.Info()
            desk_w, desk_h = info.current_w, info.current_h
        if desk_w > 0 and desk_h > 0:  # leave room for the title bar and taskbar
            while s > 1 and (self.cfg.width * s > desk_w - 40 or self.cfg.height * s > desk_h - 100):
                s = s - 1 if self.cfg.sharp_scaling else s - 0.25
            if getattr(self.cfg, "draw_scale", 1.0) != 1:
                # project B (owner, 2026-11-22): the 1280x720 canvas would jump between whole-number windows
                # (1280 or 2560 wide on 1440p): open at the largest size within WINDOW_FILL of the desktop
                # instead, smooth-scaled by present() (2048x1152 on 1440p, 1536x864 on 1080p)
                fill = App.WINDOW_FILL
                fit = min(desk_w * fill / self.cfg.width, desk_h * fill / self.cfg.height)
                s = max(s, int(fit * 20) / 20)
                from .display_mode import room
                space = room(getattr(self, "_keep_on", None))             # a small laptop (1366x768): 1280x720 with its title bar doesn't fit beside the taskbar (owner, 2026-11-24)
                if space is not None:
                    most = min(space[0] / self.cfg.width, space[1] / self.cfg.height)
                    if s > most:
                        s = max(0.5, int(most * 80) / 80) + 1e-9       # eightieths: the picture stays exactly 16:9
        return s

    WINDOW_FILL = 0.8   # share of the desktop a PC window opens at when the canvas is drawn above 1x

    def resize_display(self):
        self._scaled = None
        if on_device():
            if not self.cfg.fullscreen:
                self._open_display()
            return
        from . import display_mode
        if self.back is not None and self.back.on:
            return
        if display_mode.mode_of(self.cfg) == "windowed":
            self._open_display()

    def toggle_fullscreen(self):
        """F11 / Alt+Enter: on a PC a window <-> the last full-screen kind (Borderless or Full screen),
        remembered; the handheld only flips full screen, as always."""
        if on_device():
            self.cfg.fullscreen = not self.cfg.fullscreen
            self._open_display()
            return
        if self.back is not None and (self.back.on or self.back.missing is not None):
            was_on = self.back.on
            self.back.leave()                       # F11 leaves the background mode
            if was_on:
                return
        from . import display_mode
        current = display_mode.mode_of(self.cfg)
        if current in display_mode.FULL:
            save_setting(self.cfg, "last_full_mode", current)
        self.set_display_mode(display_mode.toggled(self.cfg))

    def set_display_mode(self, mode: str) -> None:
        """Display & Sound > Window (PC): "windowed" | "borderless" | "fullscreen", saved, opened now."""
        from . import display_mode
        if mode not in display_mode.MODES:
            return
        if self.back is not None and self.back.on:       # another kind of window is chosen: that leaves the background mode
            self.back.leave()
        self.cfg.window_now = False
        save_setting(self.cfg, "display_mode", mode)
        save_setting(self.cfg, "fullscreen", mode in display_mode.FULL)
        self._scaled = None
        self._keep_on = display_mode.on_display() if self.build == "pc" else None      # the display it is on, when that isn't the first
        try:
            self._open_display()
        finally:
            self._keep_on = None
        self.renderer._backdrop = None

    def reopen_display(self, why: str, lost: bool = False) -> None:
        """PC: a new renderer in the same window, where it is (pc/gpu_watch.py); it isn't raised and takes no focus. The third loss: on the CPU.
        It never gives up: displays may be asleep, a driver may be on its way (while it waits there is no window, and nothing is heard)."""
        from . import display_mode
        watch, now = self.gpu_watch, time.monotonic()
        if lost and watch is not None:
            self._gpu_off = self._gpu_off or watch.give_up()
        (self._gpu_history if lost else self._gpu_changes).append(now)
        del self._gpu_changes[:-1]
        log.warning("display opened again: %s%s", why, " (drawn by the CPU from now on)" if self._gpu_off else "")
        back = self.back if self.back is not None and (self.back.on or self.back.missing is not None) else None
        behind = back is not None and back.on
        place = display_mode.place() if display_mode.mode_of(self.cfg) == "windowed" and not behind else None
        if place is not None and not display_mode.fits(place):
            place = None                               # undocked: as at a start, on the display that is left
        on = display_mode.on_display() if display_mode.mode_of(self.cfg) in display_mode.FULL and not behind else None
        self.stop_video()
        fmt, tries = self._screen_key(), 0
        while True:
            try:
                if tries:                          # the window itself is made anew, then
                    left = pygame.event.get(pygame.QUIT) if pygame.display.get_init() else []
                    from .gpu_carts import GPU
                    GPU.lost()
                    pygame.display.quit()
                    pygame.display.init()
                    for event in left:
                        pygame.event.post(event)
                self._scaled = self._mid = self._still = None
                self._keep_window, self._same_window, self._keep_on = place, not tries, None if tries else on
                self._open_display()
                break
            except pygame.error as exc:
                tries += 1
                wait = min(30.0, 2.0 ** (tries - 1))
                log.warning("display not opened (%s): again in %.0f s", exc, wait)
                self._gpu_off = self._gpu_off or tries >= 3
                time.sleep(wait)
            finally:
                self._keep_window, self._same_window, self._keep_on = None, False, None
        if place is not None:
            display_mode.put(place)
        if tries:
            self.input.open_joysticks()
            self._settle_input("after the screen reopened")
        if tries or self._screen_key() != fmt:
            self.renderer.art.clear(same=True)
            self.renderer._warmed.clear()
            self.renderer.forget_screen()
            self.renderer.warm_up(self)
        if back is not None:
            back.display_reopened()
        if self.pointer is not None:
            self.pointer.cursor = None             # shown or hidden anew at its next move
        self._last_frame = time.perf_counter()
        self.perf.skip()

    def present(self):
        if not getattr(self, "_frame_present", False) and getattr(self, "redraw", None) is not None:
            self.redraw.force("shown outside the frame")    # (diagnostics, the hand-off, a pause ...): the next frame is drawn
        watch = getattr(self, "gpu_watch", None)
        if watch is None:
            self._present()
            return
        pygame.set_error("")
        began = time.perf_counter()
        self._present()
        watch.flipped(time.perf_counter() - began, pygame.get_error())

    def _present(self):
        win = self.window
        edge, low, lift = (0, 0, 0), False, 0
        if getattr(self, "back", None) is not None and self.back.on:      # PC background mode: the strips beside the picture, which stands on the taskbar
            low, lift = True, self.back.lift()
            edge = self.back.edge(self.canvas)
            if self._gpu is not None:
                self._gpu["renderer"].draw_color = (*edge, 255)           # what pygame's flip clears the window with
        self._shown = None               # where the canvas sits in the window (pointer.py: mouse / touch)
        from .gpu_carts import GPU
        skipped = False
        if win is self.canvas:
            pass                         # already drawn on the screen (PC with a GPU "direct" plan: SDL scales it)
        elif getattr(self, "_gpu", None) is not None and self._gpu["kind"] == "mid":
            from . import display_mode   # the whole-number step here, the rest on the GPU (display_mode.plan_for)
            display_mode.show(self.canvas, win, self._gpu)
        elif win.get_size() == self.canvas.get_size() and not lift:
            if GPU.split_done:
                skipped = True           # a GPU frame shows the canvas itself (gpu_carts.present): no copy into pygame's
            else:
                win.blit(self.canvas, (0, 0))
        else:
            ww, wh = win.get_size()
            wh -= lift                                    # (an auto-hiding taskbar that is out: the picture fits the height above it)
            k = min(ww / self.cfg.width, wh / self.cfg.height)
            sharp = self.cfg.sharp_scaling and k >= 1
            from .display_mode import FILL
            if sharp and int(k) / k < (FILL if getattr(self, "build", "") == "pc" else 0.85):   # project B step 9: a whole-number step would leave a wide border
                sharp = False                  # (a 1280x720 canvas on 1080p): the smooth path below fills the screen
            if sharp:  # whole-number steps, no smoothing: each pixel becomes a crisp k x k block
                k = int(k)
            size = (int(self.cfg.width * k), int(self.cfg.height * k))
            if getattr(self, "_scaled", None) is None or self._scaled.get_size() != size:
                self._scaled = pygame.Surface(size)
            if sharp:
                pygame.transform.scale(self.canvas, size, self._scaled)
            elif k >= 2:
                # project B step 0 (owner, 2026-11-22): a whole-number nearest step first, then smooth only the
                # rest (e.g. 2x then 1.125x on 1080p): fills the screen and stays much crisper than one smooth
                # stretch (~1 ms more per frame at 1080p)
                n = int(k)
                mid = (self.cfg.width * n, self.cfg.height * n)
                if getattr(self, "_mid", None) is None or self._mid.get_size() != mid:
                    self._mid = pygame.Surface(mid)
                pygame.transform.scale(self.canvas, mid, self._mid)
                pygame.transform.smoothscale(self._mid, size, self._scaled)
            else:
                pygame.transform.smoothscale(self.canvas, size, self._scaled)
            win.fill(edge)
            at = (ww - size[0]) // 2, wh - size[1] if low else (wh - size[1]) // 2
            win.blit(self._scaled, at)
            self._shown = (*at, size[0], size[1])
        if getattr(self, "_gpu", None) is not None:   # GPU scaling: where SDL shows it, in window pixels (mouse)
            from . import display_mode
            self._shown = display_mode.gpu_shown(self._gpu, low, lift)
        frame_times.cut("present_blit")
        frame_times.look(self.canvas, self)   # the region mode only (`frames regions`): this frame against the last, untimed
        due = getattr(self, "_tint_due", None)   # the night light, where the canvas hasn't got it yet
        layers = GPU.layers is not None       # nothing of this frame is on the canvas (gpu_layers.py)
        shown = GPU.present(due)              # a frame with turned carts on the GPU is shown by gpu_carts (its own layers)
        if layers and not shown:              # (the chip couldn't put it together: drawn on the canvas after all)
            layers = False
            self.renderer.draw(self.canvas, self)
            shown = GPU.present(due)
        gpu_layers.LAST[0] = shown and layers
        if not shown:
            if skipped:
                win.blit(self.canvas, (0, 0))   # (it couldn't: the copy after all)
            own = due or (GPU.flip_all and win.get_size() == self.canvas.get_size() and GPU.can_show())
            if not own or not GPU.show(self.canvas, due):
                if due:                       # (the renderer has just gone: on the CPU after all, once)
                    night_light.tint(win, due)
                    if win is self.canvas:
                        self._tint_due = None
                pygame.display.flip()
        frame_times.cut("flip")

    # -- library ------------------------------------------------------------

    @property
    def shelf(self) -> Shelf | None:
        if not self.shelves:
            return None
        return self.shelves[self.home_i if self.mode == "home" else self.shelf_i]

    @property
    def index(self) -> int:
        shelf = self.shelf
        if not shelf or not shelf.games:
            return 0
        return max(0, min(len(shelf.games) - 1, self.state.positions.get(shelf.id, 0)))

    @property
    def game(self):
        shelf = self.shelf
        if self.mode != "shelf" or not shelf or not shelf.games:
            return None
        return shelf.games[self.index]

    def _prep_order(self) -> list:
        """Every game, the shelf you're on first, then the rest in shelf order."""
        shelves = list(self.shelves)
        if self.shelves:
            k = self.shelf_i if self.mode == "shelf" else self.home_i
            shelves = shelves[k:] + shelves[:k]
        seen, out = set(), []
        for s in shelves:
            for g in s.games:
                if g.key not in seen:
                    seen.add(g.key)
                    out.append(g)
        return out

    def set_cart_art(self, value: str) -> None:
        """Interface > Cart pictures: redraw every cart with the new choice."""
        save_setting(self.cfg, "cart_art", value)
        art.use_cart_photos(value != "cartshelf")
        art.set_cart_dirs(self.renderer.cart_dirs())        # (also forgets the blank carts and stand-ins)
        self.apply_shapes()                                  # ports with a real cart / disc picture change shape (shapes.real_shape)
        self.renderer.art.clear()
        self.renderer._warmed.clear()
        if value != "cartshelf":   # Your own pictures: say what was found, like Console pictures
            from .config import shown_folder
            found = art.own_shapes(self.cfg.data_dir / "carts")
            if not found:
                self.notify(f"No cart pictures in {shown_folder(self.cfg.data_dir, 'carts')}: CartShelf's stay", 4)
            else:
                self.notify(f"Own carts: {len(found)} shape{'s' if len(found) != 1 else ''}", 3)

    def set_console_art(self, value: str) -> None:
        """Interface > Console pictures: redraw the Systems page with the new choice."""
        save_setting(self.cfg, "console_art", value)
        self.renderer.consoles = self.renderer.make_consoles()
        self.renderer._warmed.clear()
        if value == "own":   # say so when there's nothing to show (2026-11-22: the SP had no folder)
            from . import safe_fs
            folder = self.cfg.data_dir / "consoles"
            ids = {s.id for s in self.shelves if s.system is not None}   # consoles only (not All Games, folders)
            found = [p for p in safe_fs.listdir(folder) if p.suffix.lower() == ".png" and p.stem in ids]
            if not found:
                from .config import shown_folder
                self.notify(f"No pictures in {shown_folder(self.cfg.data_dir, 'consoles')}: CartShelf's stay", 4)
            else:
                self.notify(f"Own pictures: {len(found)} of {len(ids)} systems", 3)

    def rescan(self, initial: bool = False):
        roms, labels = self.cfg.roms_dir, self.cfg.labels_dir
        cache = library_cache.path_for(self.cfg.data_dir)
        if initial and self.cfg.quick_start:   # start from last time's library (2026-11-21)
            cached = library_cache.load(cache, roms, labels)
            if cached is not None:
                self.library = cached
                self._library_changed(initial)
                if not getattr(self, "_after", None):   # after a game nothing new came in: no rescan on the way back (handoff.py)
                    self._start_quiet_scan(after_first_frame=True)
                return
        began = time.monotonic()
        from . import gone
        new = scan(roms, labels, sources=self.sources, systems=self.scan_systems)
        if gone.keep_old(self.library, new, roms):
            log.warning("rescan: no game file found at all, the card? The library stays as it was")
            return
        self.library = new
        library_cache.save(cache, self.library, roms, labels)
        self._scan_report(self.library, time.monotonic() - began)
        self._library_changed(initial)

    # -- video snaps (video.py; owner, 2026-11-22) ------------------------------

    def video_mode(self) -> str:
        mode = getattr(self.cfg, "video_snaps", "label")
        if mode == "behind" and self.build == "android":     # stills, on the label only (android/stills.py)
            return "label"
        return mode if mode in video.MODES else "label"

    def _video_wanted(self, now: float):
        """The game whose video should play now, or None: resting on it for video.REST s on a
        shelf, with nothing open or moving (the theme editor's live preview is fine)."""
        game = self.game
        calm = (self.mode == "shelf" and game is not None and game.video is not None
                and self.video_mode() != "off"
                and not (self.studio or self.search or self.entry or self.wizard
                         or self.desk_editor or self.scanning is not None or self.pending
                         or self.fx.active(self.t)
                         or getattr(self, "loading", None))     # a game starting (its loading card): no clip (idle heat)
                and (self.menu is None or getattr(self.menu, "preview", False))
                and self.cam == float(self.index) and self.shelf_t >= 1.0
                and not getattr(getattr(self, "saver", None), "active", False))     # no clip under the screensaver
        if game is None or getattr(self, "_clip_done", None) != game.key:
            self._clip_done = None             # another game selected: its own minute (owner 2026-12-08)
        if not calm or getattr(self, "at_rest", False):      # resting (rest.py): its still label stays
            self._rest = (None, 0.0)
            return None
        if self._clip_done == game.key:        # this selection's minute is over: its label art until another game is picked
            return None
        if self._rest[0] != game.key:
            self._rest = (game.key, now)
        return game if now - self._rest[1] >= video.REST else None

    CLIP_MAX_S = 60.0   # owner 2026-12-08 (idle heat, SP 1 at ~61 C: ffmpeg's endless loop ~48 % of the CPU): a game's preview
    #                     plays at most this long after it is selected, then its label art shows until another game is picked;
    #                     a press on the same game doesn't start it again

    def _update_video(self, now: float):
        v = self.video
        if v is not None and self.game is not None and v.key == self.game.key and now - getattr(v, "started", now) >= self.CLIP_MAX_S:
            self._clip_done = v.key
        want = self._video_wanted(now) if self.playing is None else None      # no clips beside a running game
        if want is not None and self.back is not None and self.back.on and not self.back.may_act(now):
            want = None
        behind = self.video_mode() == "behind"
        if self.video is not None and (want is None or self.video.key != want.key
                                       or getattr(self.video, "behind", False) != behind):
            self.stop_video()
        own = getattr(want.video, "make_player", None) if want is not None else None
        if want is not None and self.ffmpeg_line is not None and not video.ffmpeg():
            self.ffmpeg_line.offer(self)          # PC: a video preview / Steam trailer needs ffmpeg and there is none: ask once
        if want is not None and own is None and self.video is None and self.build == "android":
            from .android import stills
            own = stills.player(self)
        if want is not None and self.video is None and (own or video.ffmpeg()):
            # a game's own player when its video says how (PC: a Steam trailer, pc/steam_trailers.py; it deals
            # with ffmpeg itself); else a video file through ffmpeg (video.Player), as always
            maker = video.Player
            if self.build == "pc" and not behind:
                from .pc import clips
                maker = clips.maker()
            self.video = (own or maker)(want.key, want.video, now, behind=behind)

    def _look_for_foreign(self, now: float) -> None:
        """Device only: a game started outside CartShelf (SSH, a script) is running. Then CartShelf rests at once and its video
        snap's ffmpeg ends (games first: SP 2 2026-12-10, ffmpeg beside a big port broke its memory margin).
        The look itself runs on rest.ForeignWatch's thread, asked for every rest.FOREIGN_EVERY s; each frame here only reads its
        last answer (SP 4 2026-12-19: on the main thread a look stalled behind start-up I/O, a 1093 ms frame on the Systems page)."""
        if self._headless or not rest.applies(self):
            return
        if self._foreign_watch is None:          # (the device is asked for until the watch exists: a look at the SD card every frame
            if not on_device():                  # showed up in SP 6's slow still frames, 2026-12-22)
                return
            self._foreign_watch = rest.ForeignWatch(when_found=lambda: video.sweep())   # (leftover ffmpegs of ours: swept on the watch's thread)
        watch = self._foreign_watch
        tick = now >= self._foreign_at
        if tick:
            self._foreign_at = now + rest.FOREIGN_EVERY
            watch.request()                   # returns at once; the answer is read on a later frame
        found = watch.found
        changed = (found is None) != (self.foreign_game is None)
        if changed:
            log.info("a game outside CartShelf %s%s", "is running: resting, no video snap: " if found else "has ended",
                     found or "")
        self.foreign_game = found
        if found is not None and (changed or tick):
            self.stop_video()                 # (a signal; any of ours that lost its Player: the watch's thread sweeps them, when_found)

    def _foreign_hold(self) -> None:
        """CartShelf starts its own game: the foreign-game look running or asked for now is dropped (rest.ForeignWatch.hold)."""
        if self._foreign_watch is not None:
            self._foreign_watch.hold()

    REST_SOUND_WAIT_S = 0.5    # the rest's sound close is waited for this long at most (normally ~0.23 s on the SP)

    def _rest_sound(self, resting: bool) -> None:
        """Resting (rest.py, handheld): the sound device is let go, opened again by the press that ends the rest. An open SDL audio
        device keeps its threads busy with silence (SP 1 2026-12-10, r4 at rest: pipewire data-loop 103 ticks, SDLHotplugALSA 41,
        SDLAudioP2 18 in 20 s, ~8 % of a core beside the main loop's)."""
        if resting:
            if not self._sound_rested and rest.applies(self) and not self.sounds.closing() and (self.sounds.ok or _mixer_open()):
                # (2026-12-17: also a mixer the sounds never used: SP 1's still menu still showed pipewire's data-loop.0 at ~5 %)
                self.sounds.suspend(self.REST_SOUND_WAIT_S)   # (never for good: a stuck audio thread froze rc3, SP 4)
                self._sound_rested = True
        elif self._sound_rested:
            self._sound_rested = False
            if getattr(self, "playing", None) is None:
                self.sounds.resume()

    def stop_video(self):
        if self.video is not None:
            self.video.stop()
            self.video = None

    def _scan_report(self, library: dict, seconds: float) -> None:
        """PC: <data_dir>/scan-report.txt, the games' names and no paths (pc/scan_report.py; owner, 2026-11-25). Never on the handheld or Android."""
        if self.build == "pc" and not getattr(self.cfg, "dry_run", False):
            from .pc import report_zip, scan_report       # (their own thread: archives' name lists, emulators' versions, the zip never hold up a start)
            playing = getattr(self, "playing", None) is not None
            data = self.cfg.data_dir

            def both():
                scan_report.write(data, library, seconds)
                if not playing:
                    report_zip.write(data)                       # CartShelf-report.zip with this report in it (not during a game)
            report_zip.start(both, "scan-report")           # (counted: the end of run() waits for it)

    IMPORTS_WAIT_FRAMES = 120    # the start chores wait for the start-imports thread, at most until this frame
    QUIET_AFTER_S = 1.0          # the start's quiet rescan begins this long after the first frame (its folder listings took CPU and
    QUIET_WAIT_MAX_S = 10.0      # the card from the first frames: SP 4 2026-12-19, round 3); never later than this for the first frame

    def _breather(self, stopped=None, most: float | None = None):
        """For a pass that runs by itself beside the screen: it rests between games and waits while the shelf scrolls."""
        from .background_work import Breather
        return Breather(self.renderer.art._scrolling, stopped, most)

    def _start_quiet_scan(self, after_first_frame: bool = False):
        """Scan again on a thread; _finish_quiet_scan swaps the result in when it differs. `after_first_frame` (the start's own):
        the thread first waits for the first frame (App.render sets _first_frame) and QUIET_AFTER_S more."""
        # the comparison and the save run on the thread too: on the main thread they were the
        # slowest frame of a start-up (signature over ~2,600 paths + JSON + write; profiling session)
        quiet = self._quiet = {"result": None, "done": False, "base": self.library, "changed": None}
        roms, labels = self.cfg.roms_dir, self.cfg.labels_dir
        cache = library_cache.path_for(self.cfg.data_dir)
        sources, systems = self.sources, self.scan_systems

        first = self._first_frame if after_first_frame and not self._first_frame.is_set() else None   # (headless: at once)

        def work():
            try:
                if first is not None:
                    if first.wait(self.QUIET_WAIT_MAX_S):
                        time.sleep(self.QUIET_AFTER_S)
                    # waiting it is no job yet (handoff.busy reads "quiet-rescan" threads: a launch in the first second hands over
                    # as before; App._quiet still says a rescan is due); scanning, it is one
                    threading.current_thread().name = "quiet-rescan"
                began = time.monotonic()
                new = scan(roms, labels, sources=sources, systems=systems, breathe=self._breather(most=10.0))
                from . import gone
                if gone.keep_old(quiet["base"], new, roms):
                    log.warning("background rescan: no game file found at all, the card? The library stays as it was")
                    quiet["done"] = True
                    return
                library_cache.save(cache, new, roms, labels)
                self._scan_report(new, time.monotonic() - began)
                old_sig, new_sig = library_cache.signature(quiet["base"]), library_cache.signature(new)
                quiet["changed"] = [k for k in old_sig.keys() | new_sig.keys()
                                    if old_sig.get(k) != new_sig.get(k)]
                quiet["result"] = new
            except Exception:
                log.exception("background rescan failed")
            quiet["done"] = True
        threading.Thread(target=work, name="quiet-rescan-soon" if first is not None else "quiet-rescan", daemon=True).start()

    def _quiet_ok(self) -> bool:
        """Nothing on screen would be interrupted by new shelves: no menu, editor, search,
        keyboard, wizard, launch, animation or scrolling."""
        return not (self.menu or self.studio or self.search or self.entry
                    or self.desk_editor
                    or self.wizard or self.scanning is not None or self.pending
                    or self.fx.active(self.t) or self.cam != float(self.index)
                    or self.home_cam != float(self.home_i) or self.shelf_t < 1.0)

    def _finish_quiet_scan(self):
        """The background rescan's result swapped in, a piece per update (SP 4 2026-12-19: all of it in one update was
        160-190 ms): the library and the changed games' pictures, then saved keys that follow a renamed game, then the New
        Games list, then each new shelf's console picture, then the shelves. Each piece waits for a moment when new shelves
        wouldn't interrupt anything (_quiet_ok), as the whole swap did; a library replaced meanwhile drops the rest."""
        steps = getattr(self, "_quiet_steps", None)
        if steps:
            if not self._quiet_ok():
                return
            step = steps.pop(0)
            if self.library is not self._quiet_lib:
                steps.clear()               # a full rescan replaced the library: it rebuilt the shelves itself
                return
            step()
            return
        quiet = self._quiet
        if quiet is None or not quiet["done"]:
            return
        if quiet["result"] is not None and quiet["changed"] and not self._quiet_ok():
            return                       # (nothing to swap in: over at once, also under an open page; the art run waited for it, 2026-12-23)
        self._quiet = None
        new, changed = quiet["result"], quiet["changed"]
        if new is None or quiet["base"] is not self.library or not changed:
            return   # failed, the library was replaced meanwhile, or nothing changed
        log.info("background rescan: %d games changed (%s%s)", len(changed), ", ".join(sorted(changed)[:5]),
                 ", ..." if len(changed) > 5 else "")
        self._art_soon()
        for key in changed:
            self.renderer.art.forget(key)
        self.library = self._quiet_lib = new

        def migrate():
            from . import key_migrate
            key_migrate.migrate(self)   # saved keys follow games whose file changed extension (.7z -> .chd)

        def pictures():
            self._quiet_steps[:0] = [lambda sid=sid: self.renderer.consoles.aspect(sid)
                                     for sid in self._new_page_shelves() if sid not in self.renderer.consoles.base]

        def shelves():
            self.build_shelves()   # keeps each shelf's selected game and the page you're on
            # the changed games' pictures again: until now the shelves held the old games, drawn (and kept) once more from
            # their old pictures; a game's first picture or first shape stayed its printed card until a restart (SP 5 s5)
            for key in changed:
                self.renderer.art.forget(key)
            self.cam = float(self.index)            # same game, maybe a new position: no scrolling
            self.home_cam = float(self.home_i)
            self.renderer._warmed.clear()
            if getattr(self.renderer.art, "_prep_thread", None) is not None:
                self.renderer.art.start_prep(self._prep_order())
        self._quiet_steps = [migrate, self._note_new_games, pictures, shelves]

    def _new_page_shelves(self) -> list:
        """The shelves without a system that build_shelves will show (their pictures are drawings, made when first shown)."""
        out = ["favorites"] if self.state.favorites else []
        if self.state.recents:
            out.append("recents")
        if self.cfg.new_games_shelf and self.state.new_games:
            out.append("new")
        if self.cfg.all_games_shelf:
            out.append("all")
        return out

    def _library_changed(self, initial: bool = False):
        from . import key_migrate
        key_migrate.migrate(self)   # saved keys follow games whose file changed extension (.7z -> .chd)
        self._note_new_games()
        self._library_extras()
        self.renderer.art.clear()
        self.renderer._warmed.clear()
        self.build_shelves()
        if getattr(self.renderer.art, "_prep_thread", None) is not None:
            self.renderer.art.start_prep(self._prep_order())   # new games, new pictures
        if initial and self.state.last_shelf:
            for i, s in enumerate(self.shelves):
                if s.id == self.state.last_shelf:
                    self.home_i = i
                    self.home_cam = float(i)
                    if self.cfg.start_on == "last" and s.games:
                        self.enter_shelf(i)
                        self.shelf_t = 1.0

    def apply_shapes(self, everything: bool = False) -> None:
        """Cart shapes picked in the Cart Editor (shapes.py, owner 2026-11-22): the games take them now;
        their pictures are redrawn (all of them when a whole shelf changed)."""
        from . import shapes
        if shapes.apply(self.theme, self.library) or everything:
            self.renderer.art.clear()
            self.renderer._warmed.clear()
        for s in self.shelves:
            s.refresh_shapes()

    def build_shelves(self):
        from . import game_names, shapes
        shapes.apply(self.theme, self.library)   # Ports / PC games in the cart shape picked for them
        game_names.apply(self.state, self.library)   # your own names (owner, 2026-11-25)
        from . import file_names
        self.twins = file_names.twins(self.library)  # files with one title: their file names on a shelf set to Only same names
        keep_home = self.shelves[self.home_i].id if self.shelves else None
        keep_shelf = self.shelves[self.shelf_i].id if self.shelves else None
        # the game selected on each shelf, so a new order (sort, a game just played) keeps it
        chosen = {}
        for s in self.shelves:
            i = self.state.positions.get(s.id)
            if s.games and i is not None and 0 <= i < len(s.games):
                chosen[s.id] = s.games[i].key
        hidden = set(self.state.hidden)   # games the user hid (item 4): off every shelf, search, Random
        by_key = {g.key: g for games in self.library.values() for g in games if g.key not in hidden}
        shelves = [self.search_shelf] if self.search_shelf else []
        if self.store_shelf is not None:
            shelves.insert(0, self.store_shelf)
        if self.build == "pc":
            from .pc import demo_games
        from .sorting import title_key
        favs = sorted((by_key[k] for k in self.state.favorites if k in by_key), key=title_key)
        if favs:
            shelves.append(Shelf("favorites", "Favorites", favs, (220, 170, 60)))
        recents = [by_key[k] for k in self.state.recents if k in by_key]
        if recents:
            shelves.append(Shelf("recents", "Recently Played", recents, (90, 150, 200)))
        if self.cfg.new_games_shelf:     # games a scan found, until played (item 9; newgames.py)
            new = [by_key[k] for k in self.state.new_games if k in by_key]
            if new:
                shelves.append(Shelf("new", "New Games", new, (236, 190, 70)))
        if self.cfg.all_games_shelf and by_key:   # every game, one shelf (owner, 2026-11-22; Up / Down skip it)
            shelves.append(Shelf("all", "All Games", list(by_key.values()), (150, 150, 160)))
        from . import folders            # the user's own folders, right after: always shown (folders.py)
        for sid, name, colour, games in folders.shelves(self.cfg.data_dir, by_key):
            shelves.append(Shelf(sid, name, games, colour))
        if self.build == "pc" and not self.kiosk.locked:       # the user's own programs on the Systems page (owner, 2026-11-23; not in a locked kiosk)
            from .pc import custom
            for sid, name, colour, game in custom.page_shelves(self.cfg.data_dir, by_key):
                shelves.append(Shelf(sid, name, [game], colour, program=game))
                looks = custom.picture_stamp(game)
                if self.program_pics.get(sid, looks) != looks:         # another picture, or another program with an id used before
                    self.renderer.consoles.forget(sid)
                self.program_pics[sid] = looks
        added = add_system.shown(self.cfg)           # empty systems the user added
        off, kept = add_system.hidden(self.cfg), []      # systems the user hid (owner, 2026-11-25); shown again when nothing else would be
        for system in self.systems:
            games = [g for g in self.library.get(system.id, []) if g.key not in hidden]
            if not games and self.build == "pc":
                games = demo_games.games(self, system)       # none of the user's: made-up ones, when they are on
            if system.id == add_system.ADD_ID:       # the PC's "+" bay: last, below
                continue
            if games or self.cfg.show_empty_systems or system.id in added or self._always_shown(system.id):
                (kept if system.id in off else shelves).append(Shelf(system.id, system.name, games, system.color, system))
        if kept and not any(s.system is not None or s.program is not None or s.id.startswith("folder-") for s in shelves):
            shelves += kept
        for s in shelves:
            s.allow_real = real_sizes_on(self.cfg)
            s.refresh_shapes()
            if s.id not in sorting.FIXED and s.program is None and s is not self.store_shelf:
                s.games = sorting.sort_games(s.games, self.sort_of(s.id),
                                             self.state.recents, self.state.favorites, self.state.plays)
                from . import filters      # hold R1 (items 5a + 10): what this shelf shows
                s.unfiltered, s.all_games = len(s.games), list(s.games)   # search / Random ignore filters
                s.filter = (self.cfg.shelf_filters or {}).get(s.id, "all")
                s.games, s.filter_matched = filters.apply(s.filter, s.games, self.state)
                if len(s.games) != s.unfiltered:
                    s.refresh_shapes()     # the shapes on show may be fewer now
            if s.id in chosen:
                keys = [g.key for g in s.games]
                if chosen[s.id] in keys:
                    self.state.positions[s.id] = keys.index(chosen[s.id])
        before = [s.id for s in self.shelves]
        shelves = sorting.sort_shelves(shelves, getattr(self.cfg, "systems_sort", "default"),
                                       self.state.recents)
        self._bay_locked = self.kiosk.locked
        if add_system.wanted(self, bool(shelves)):       # the "+" bay: always last (only the PC's has a system of its own)
            shelves.append(Shelf(add_system.ADD_ID, "Add", [], add_system.COLOR,
                                 add_system.system() if self.build == "pc" else None))
        self.shelves = shelves
        ids = [s.id for s in shelves]
        # the system in view is gone (e.g. hidden as empty, 2026-11-21): the first visible system
        self.home_i = ids.index(keep_home) if keep_home in ids else 0
        if keep_shelf in ids:
            self.shelf_i = ids.index(keep_shelf)
        else:
            self.shelf_i = 0
            if self.mode == "shelf":
                self.mode = "home"
        self.home_cam = min(self.home_cam, max(0.0, len(ids) - 1.0))
        if before and before != ids:      # a new order (sort, a game just played): no sliding across
            self.home_cam = float(self.home_i)

    # -- actions ------------------------------------------------------------

    def notify(self, text: str, seconds: float = 2.2, whole: bool = False):
        """`whole`: shown fully open at once, not sliding in: the next frame may be held a while (busy), and a note's first
        frame is only its coloured bar (the "Shuffling..." note on the SP stayed an empty pill while the blanks were made, 2026-12-02)."""
        log.info("toast: %s", text)
        t = time.monotonic()
        self.toast_in = motion.toast_in(self.cfg, self.toast, self.toast_in, text, t)
        if whole and self.toast_in is not None:
            self.toast_in.start = motion.now() - 2 * self.toast_in.seconds      # its opening long over: the next note grows from its width
        self.toast = (text, t + seconds)

    def set_index(self, i: int):
        shelf = self.shelf
        if shelf and shelf.games:
            n = len(shelf.games)
            if (i < 0 or i >= n) and self.mode == "shelf" and self.cfg.animations:
                # pushed past the end of the shelf: the selected item wobbles
                self.fx.add("bump", self.t, anim.BUMP, key=shelf.games[self.index].key,
                            dir=-1 if i < 0 else 1)
            self.state.positions[shelf.id] = max(0, min(n - 1, i))

    def covered(self) -> bool:
        """A menu, page, card, picker or editor is open (or a game is on its way): nothing else may open by itself over it, e.g. a button held since
        before (owner, 2026-11-23: never two on top of each other)."""
        from .hold_menu import OVER
        return any(getattr(self, n, None) not in (None, False) for n in (*OVER, "pending"))

    @property
    def lock_shown(self) -> bool:
        """The press-code lock screen is up (hold_menu.OVER: nothing opens by itself over it)."""
        lock = getattr(self, "press_lock", None)
        return lock is not None and lock.locked

    def on_action(self, a: str):
        if self.lock_shown:                          # press-code lock: every press is part of the code, nothing else
            if self.press_lock.press(a, time.monotonic()) == "open":
                self.redraw.force("unlocked")
            return
        if self.code_entry is not None:
            self._code_entry_action(a)
            return
        if a == "hold":                             # a TV remote's OK held (inputs.py): a game's or console's own menu, else START
            from . import hold_menu
            if hold_menu.by_remote(self):
                return
            a = "start"
        if a != "menu" and self.input.is_down("menu"):
            self.menu_held.combo()                   # a MENU combo: the symbol and overlay stay away until the next press
        if self._renders:                            # the first press: the start-up wall is drawn (wall_scene.start_done)
            wall_scene.start_done(background=True)
        seal_stamp.drop(self)
        time_chip.drop(self)
        star_sticker.drop(self)
        jump_tab.drop(self, a)
        studio_move.drop(self)
        wake.drop(self)
        bin_drop.drop(self)
        self.shuffle = None                          # any press: the carts are in place
        self.opening = None                          # a press is on the page at once
        if motion.dots_running(self.renderer.dots_move, self.t):
            self.renderer.dots_move = None           # a press skips to the new dot
        if self.whats_new is not None:
            from . import whats_new
            if whats_new.action(self, a):        # the "New in X" card after an update takes the press while it shows
                return
        if self.filter_pick is not None:
            self._filter_action(a)
            return
        if self.switcher is not None:
            self._switcher_action(a)
            return
        if self.resume_prompt is not None:
            self._resume_action(a)
            return
        if self.ffmpeg_line is not None and self.ffmpeg_line.action(self, a):   # PC: A / B answer the FFmpeg line while it asks
            return
        if self.page is not None and self.entry is None:   # (the keyboard over a page gets the buttons: Info's Name)
            self._page_action(a)
            return
        if self.kiosk_screen or self.combo_entry:
            self._kiosk_action(a)
            return
        if self._spin is not None:
            self._land_spin()       # a press while Random spins: on the pick at once, then as usual
        if self.build == "android" and self.fx.blocking(self.t):
            from .android import exit_show
            if exit_show.skip(self):
                return                     # a press ends the cart coming out
        if self.fx.blocking(self.t) or self.pending or self.scanning is not None:
            return  # mid insert / eject animation, or a rescan's progress bar
        if self.loading:
            self.loading_action(a)
            return
        if a in ("left", "right") and self.input.is_down("menu") and not self.entry and _night_light_free(self):
            self.adjust_warmth(10 if a == "right" else -10)   # MENU + Left / Right: night light
            return
        if self.studio:
            self.studio.action(a)
            return
        if self.poster_pick is not None:
            from . import poster_pick
            if poster_pick.action(self, a):
                return
        if self.desk_editor:
            got = self.desk_editor.action(a)
            if got == "close":
                self.close_desk_editor()
            elif got == "poster_game":                    # a poster style chosen: its game on the shelf (poster_pick.py)
                from . import poster_pick
                poster_pick.start(self)
            return
        if self.search:
            self.search_action(a)
            return
        if self.entry:
            self.entry.action(a)
            self._entry_closed()
            return
        if self.menu:
            self.menu_action(a)
            return
        if a == "start":   # only Start: the Menu (Function) key is Knulli's, e.g. Function +
            self.kiosk.on_start(self.input.is_down)   # kiosk: the unlock buttons held -> the full menu
            if self.input.is_down("start"):   # the button itself: a tap = the menu (on release), held 0.5 s = switcher
                self.start_hold.press(self.t)
                return
            self.open_menu()   # volume for brightness (owner's request, 2026-11-19)
            return
        if not self.shelves:
            return
        if self.mode == "home":
            self.home_action(a)
        else:
            self.shelf_action(a)

    def home_action(self, a: str):
        if a == "select":   # the Systems page: hold = Random from every game (a tap does nothing here)
            if self.input.is_down("select"):
                self._select_at = self.t
            return
        if a == "x":   # bigger / smaller consoles (2026-11-21)
            self.cycle_zoom("systems_zoom")
            return
        if a == "y":   # the console's colours (owner's #27; the badge studio's old place)
            self.open_console_editor()
            return
        if a == "l":   # L1: search every system (owner, 2026-11-21)
            self.open_search()
            return
        if a == "r":   # R1: the next order for the Systems page (owner, 2026-11-22)
            self.cycle_systems_sort()
            return
        n = len(self.shelves)
        before = self.home_i
        self._home_move(a, n)
        if self.home_i != before:
            self.sounds.play_nav("nav_home")

    def _home_move(self, a: str, n: int):
        if a == "left":
            self.home_i = max(0, self.home_i - 1)
        elif a == "right":
            self.home_i = min(n - 1, self.home_i + 1)
        elif a == "l":
            self.home_i = max(0, self.home_i - 4)
        elif a == "r":
            self.home_i = min(n - 1, self.home_i + 4)
        elif a == "a":
            self.sounds.play_nav("select")
            if add_system.is_bay(self.shelves[self.home_i]):   # the "+" bay: its page (the PC's has programs too)
                pcm = self.pc_menus
                self.menu = (pcm.add_menu(self) if pcm is not None else add_system.add_menu(self)).load()
                return
            if self.shelves[self.home_i].program is not None:
                self.open_program(self.shelves[self.home_i].program)
                return
            m = wake.opening(self, self.shelves[self.home_i].id)
            self.enter_shelf(self.home_i)
            wake.opened(self, m)

    def _always_shown(self, system_id: str) -> bool:
        """PC: the "+" bay and the user's own shelves stay on the Systems page with no games."""
        pcm = getattr(self, "pc_menus", None)
        return bool(pcm is not None and pcm.always_shown(system_id))

    def open_program(self, game) -> None:
        """One of the user's own programs, from the Systems page: opened with Windows' own "open"; no shelf is entered or remembered."""
        if self.covered() or self._playing_first(game):
            return
        cmd = launcher.plan(self.cfg, game, launcher.pad_info(self.input.joysticks))
        if cmd and cmd[0] == launcher.NO_EMULATOR:
            self.notify(cmd[1], 4)
            return
        if not launcher.is_uri(cmd):
            return
        self.state.add_recent(game.key)
        self.state.started(game.key)
        self.state.save()
        if self.cfg.dry_run or getattr(self.cfg, "demo", False):
            self.notify("Dry run: " + " ".join(cmd), 3.5)
        else:
            ok, message = launcher.open_uri(cmd[1])
            self.loading = {"game": game, "start": time.monotonic(), "error": None if ok else message, "wait": ok}
        self.build_shelves()

    def enter_shelf(self, i: int):
        if self.shelves[i].program is not None:                  # no shelf: nothing to go into
            self.home_i = i
            return
        empty = not self.shelves[i].games
        if empty and not empty_shelf.shows(self, self.shelves[i]):
            self.notify("No games here yet")
            return
        self.empty_move = empty_shelf.opened(self) if empty else None
        self.renderer.dots_move = None
        self.shelf_i = i
        self.mode = "shelf"
        self.cam = float(self.index)
        self.shelf_dir, self.shelf_t = 1, 1.0
        self.state.last_shelf = self.shelves[i].id
        self.shelf_label = (self.shelves[i].id, self.t)   # the name fades in, then away
        if self.cfg.animations and not empty:
            n = len(self.shelves[i].games)
            self.fx.add("enter", self.t, anim.ENTER + anim.ENTER_STAGGER * min(n, 8), sel=self.index)

    def shelf_action(self, a: str):
        shelf = self.shelf
        if shelf is not None and shelf is self.store_shelf:     # "Get more ports": A installs, X game files, B leaves
            from . import port_store_ui
            port_store_ui.shelf_action(self, a)
            return
        if not shelf.games and empty_shelf.shows(self, shelf):      # nothing here: the rest needs a game
            empty_shelf.action(self, a)
            return
        if not shelf.games and a in ("a", "l2", "r2"):       # its last game went while it was open and no empty shelf is drawn: these need one
            return
        i = self.index
        if a in ("left", "right"):
            self.set_index(i + (-1 if a == "left" else 1))
            if self.index != i:
                self.sounds.play_nav("nav")
        elif a == "l" or (a == "r" and shelf.id in sorting.FIXED):   # L1: search (owner, 2026-11-21)
            self.open_search(shelf.title if shelf.id == "search" else "")
        elif a == "r":   # R1: the next sort for this shelf (owner, 2026-11-21); held: the filter picker (5a)
            if self.input.is_down("r"):
                self._r_at = self.t
            else:
                self.cycle_sort()
        elif a in ("up", "down"):
            if shelf.id == "search":   # the matches are their own shelf: B goes back
                return
            self.sounds.play_nav("change")
            self.switch_shelf(-1 if a == "up" else 1)
        elif a == "b" and shelf.id == "search":
            self.sounds.play_nav("back")
            self.close_search_shelf()
        elif a == "b":
            self.sounds.play_nav("back")
            self.mode = "home"
            self.home_i = self.shelf_i
            self.state.save()
        elif a == "a":
            self.sounds.play_nav("select")
            self.start_launch(shelf.games[i])
        elif a == "select":
            if self.input.is_down("select"):   # the button itself: tap = Favourite, hold = Random (update)
                self._select_at = self.t
            else:
                self.toggle_favorite()
        elif a == "y":   # the cart studio (2026-11-20; Y used to be a second favourite button)
            self.open_studio()
            studio_move.opened(self)
        elif a == "x":   # bigger / smaller carts (owner, 2026-11-21; X used to jump letters)
            self.cycle_zoom("games_zoom")
        elif a == "r2":
            self.next_letter()
        elif a == "l2":
            self.prev_letter()

    def switch_shelf(self, d: int):
        """Up / Down on a shelf: the next system with games, round the ends. Favorites, Recently Played and
        the Search shelf are skipped (owner, 2026-11-22: only reachable from the Systems page / search);
        from one of them, the nearest system that way."""
        n = len(self.shelves)
        j = self.shelf_i
        for step in range(1, n + 1):
            k = (self.shelf_i + d * step) % n
            if self.shelves[k].games and self.shelves[k].id not in sorting.PINNED \
                    and not self.shelves[k].id.startswith("folder-") and self.shelves[k].program is None:   # custom folders too (owner, 2026-11-22)
                j = k
                break
        if j == self.shelf_i:
            return
        r = self.renderer
        r.dots_move = motion.dots(self.cfg, r.dots_move, tuple(s.id for s in self.shelves[:add_system.dot_count(self)]),
                                  self.shelf_i, j, self.t)
        self.shelf_i = self.home_i = j
        self.cam = float(self.index)
        self.shelf_dir, self.shelf_t = d, 0.0
        self.state.last_shelf = self.shelves[j].id
        self.shelf_label = (self.shelves[j].id, self.t)

    def next_letter(self):
        """R2: the next group of the shelf's sort (letter, year, shape ...: jump_tab.py), round to the first game."""
        self.set_index(jump_tab.target(self, 1))
        jump_tab.show(self)

    # -- search (search.py) ------------------------------------------------

    def open_search(self, query: str = ""):
        from .search import Search
        games = [g for s in self.shelves if s.system is not None for g in getattr(s, "all_games", s.games) if not getattr(g, "demo", False)]
        off = add_system.hidden(self.cfg)               # a hidden system's games are still found (owner, 2026-11-25)
        if off:
            gone = set(self.state.hidden)
            games += [g for sid in sorted(off) for g in self.library.get(sid, ()) if g.key not in gone]
        self.search = Search(games, query)
        self.sounds.play_nav("select")

    def search_action(self, a: str):
        result = self.search.action(a)
        if result == "close":
            self.search = None
            self.sounds.play_nav("back")
        elif result == "done":
            self.show_search_results()

    def show_search_results(self):
        """The matches become a "Search" shelf in front of the others; B leaves it."""
        s, self.search = self.search, None
        if self.search_from is None:
            here = self.shelf
            self.search_from = (self.mode, here.id if here else None)
        self.search_shelf = Shelf("search", s.query.strip(), list(s.results), (236, 228, 208))
        self.build_shelves()
        self.state.positions["search"] = 0
        self.mode = "home"
        self.enter_shelf(0)
        self.sounds.play_nav("select")

    def close_search_shelf(self):
        mode, sid = self.search_from or ("home", None)
        self.search_shelf, self.search_from = None, None
        self.state.positions.pop("search", None)
        self.build_shelves()
        ids = [s.id for s in self.shelves]
        i = ids.index(sid) if sid in ids else 0
        self.home_i = self.shelf_i = i
        self.home_cam = float(i)
        self.mode = "shelf" if mode == "shelf" and sid in ids else "home"
        if self.mode == "shelf":
            self.cam = float(self.index)

    def search_key(self, event):
        """A real keyboard typing into search (PC)."""
        if self.input.tv and self.input.last_device == "keyboard" and event.key in (pygame.K_AC_BACK, K_SELECT):
            self.search_action("start" if event.key == K_SELECT else "select")      # a TV (tv_key): its Enter, its Esc
        elif event.key == pygame.K_RETURN:
            self.search_action("start")
        elif event.key == pygame.K_ESCAPE:
            self.search_action("select")
        elif event.key == pygame.K_BACKSPACE:
            self.search_action("b")
        elif event.unicode and (event.unicode.isalnum() or event.unicode == " "):
            self.search.type_text(event.unicode)
            if self.input.tv:
                self.input.last_device = "keyboard"
        else:
            for a in self.input.actions(event, time.monotonic()):
                if a == "b" and self.pointer is not None and self.pointer._touch_search(self):
                    a = "select"      # Android + finger: the phone's Back closes it (its own keyboard has delete)
                self.on_action(a)

    def cycle_systems_sort(self):
        """R1 on the Systems page: Standard -> Recently used -> A-Z -> Most games -> Release year;
        saved; the system in view stays in view."""
        self.set_systems_sort(sorting.next_system_sort(getattr(self.cfg, "systems_sort", "default")))

    def set_systems_sort(self, name: str):
        save_setting(self.cfg, "systems_sort", name)
        self.build_shelves()
        self.sounds.play_nav("change")
        self.notify("Systems: " + sorting.SYSTEM_NAMES[name])

    def sort_of(self, shelf_id: str) -> str:
        default = "played" if shelf_id == "recents" else "added" if shelf_id == "new" else "az"
        return (self.cfg.shelf_sorts or {}).get(shelf_id, default)

    def cycle_sort(self):
        """R1 on a shelf: A-Z -> Recently played -> Most played -> Favourites first -> Newest added ->
        Release year (-> Cart shape, only on a shelf with more than one shape) -> A-Z; saved per shelf. The
        selected game stays selected."""
        shelf = self.shelf
        self.set_sort(sorting.next_sort(self.sort_of(shelf.id), sorting.mixed(getattr(shelf, "all_games", shelf.games))))

    def set_sort(self, name: str):
        shelf = self.shelf
        save_setting(self.cfg, "shelf_sorts", {**(self.cfg.shelf_sorts or {}), shelf.id: name})
        key, old = self.game.key if self.game else None, list(shelf.games)
        self.build_shelves()
        if key:
            keys = [g.key for g in self.shelf.games]
            if key in keys:
                self.state.positions[self.shelf.id] = keys.index(key)
        self.cam = float(self.index)
        self.shuffle = sort_shuffle.start(self, old, key)
        self.sounds.play_nav("change")
        self.notify("Sort: " + sorting.NAMES[name])

    def prev_letter(self):
        """L2: to the first game of this group, or if already there, of the group before."""
        self.set_index(jump_tab.target(self, -1))
        jump_tab.show(self)

    def cycle_zoom(self, key: str):
        """X: the next size (config.ZOOMS: Smallest ... Largest, then Smallest again) for the page in view; saved."""
        names = list(ZOOMS)
        now = getattr(self.cfg, key)
        value = names[(names.index(now) + 1) % len(names) if now in names else 0]
        self.set_zoom(key, value)
        self.sounds.play_nav("change")
        self.notify(("Games" if key == "games_zoom" else "Systems") + " size: " + value.capitalize())

    ZOOM_IN = (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS)        # Ctrl + "+" ("=" is its key without Shift)
    ZOOM_OUT = (pygame.K_MINUS, pygame.K_KP_MINUS)

    def step_zoom(self, d: int) -> None:
        """PC, Ctrl + "+" / "-" (owner, 2026-11-26): one size bigger / smaller for the page in view, Smallest .. Largest,
        without going round (C / X still goes round)."""
        key = "systems_zoom" if self.mode == "home" else "games_zoom"
        names = list(ZOOMS)
        now = getattr(self.cfg, key)
        i = names.index(now) if now in names else names.index("normal")
        j = max(0, min(len(names) - 1, i + d))
        label = ("Games" if key == "games_zoom" else "Systems") + " size: "
        if j == i:
            self.notify(label + names[i].capitalize() + (" (the largest)" if d > 0 else " (the smallest)"))
            return
        self.set_zoom(key, names[j])
        self.sounds.play_nav("change")
        self.notify(label + names[j].capitalize())

    def zoom_keys_here(self) -> bool:
        """Ctrl + "+" / "-" change the size only on a shelf or the Systems page: not in a menu, the on-screen keyboard,
        an editor, the switcher or button setup (there + and - may mean something else)."""
        return (self.build == "pc" and self.mode in ("shelf", "home") and self.menu is None and not self.entry
                and self.studio is None and self.desk_editor is None and self.switcher is None and not self.wizard)

    def set_zoom(self, key: str, value: str):
        save_setting(self.cfg, key, value)

    def toggle_favorite(self):
        game = self.game
        if not game or self._demo_refused(game):
            return
        added = self.state.toggle_favorite(game.key)
        self.state.save()
        if added and self.cfg.animations:
            self.fx.add("hop", self.t, anim.HOP, key=game.key)
        self.notify("Added to Favorites" if added else "Removed from Favorites")
        self.build_shelves()
        if not added:
            star_sticker.removed(self, game.key)

    def start_launch(self, game):
        """A on a game: first "Resume / Start over" when it has a saved state and auto save is on (resume.py,
        its own session; owner-approved 2026-11-22), then the insert animation and the launch (see update).
        Remote launches (/tmp/cartshelf_launch) call launch() directly: never asked."""
        if getattr(game, "demo", False):      # PC: the insert, a line, the eject (launch)
            self._begin_launch(game)
            return
        if self._playing_first(game):
            return
        if self.build == "android":      # an emulator that has to be given the games folder first (owner, 2026-11-23)
            try:
                from .android import folder_help
                shown = folder_help.ask(self, game)
            except Exception:  # noqa: BLE001 - a page must never stop a game from starting
                log.exception("folder steps not shown")
                shown = False
            if shown:
                return
            from .android import cores, fresh
            if fresh.ask(self, game) or cores.ask(self, game):     # TV: the last game's save first; a core's first game
                return
        if self.build == "pc":           # its emulator was found by CartShelf itself: asked once (owner, 2026-11-25)
            try:
                from .pc import emulator_ask
                if emulator_ask.ask(self, game):
                    return
            except Exception:  # noqa: BLE001 - a page must never stop a game from starting
                log.exception("a found emulator was not asked about")
        if self.build not in ("pc", "android"):      # a port without the user's game files: how to add them (owner, 2026-12-25)
            try:
                from . import port_files
                if port_files.before_start(self, game):
                    return
            except Exception:  # noqa: BLE001 - a page must never stop a game from starting
                log.exception("port files not looked for")
        self.start_anyway(game)

    def start_anyway(self, game):
        """The rest of start_launch (Y on port_files' page comes in here)."""
        from . import resume
        try:
            prompt = resume.check(self.cfg, self.device.conf, game)
        except Exception:  # noqa: BLE001 - a prompt must never stop a game from starting
            log.exception("resume check failed")
            prompt = None
        if prompt is not None:
            self.resume_prompt = (game, prompt)
            return
        self._begin_launch(game)

    def _resume_action(self, a: str) -> None:
        game, prompt = self.resume_prompt
        choice = prompt.handle(a)
        if choice is None:
            return
        self.resume_prompt = None
        from . import update_check
        if game == update_check.MARK:            # the start-up update check's pop-up sits in this place (update_check.py)
            update_check.answer(self, choice)
            return
        if choice == "cancel":
            return
        self._resume = (game.key, choice, prompt)
        self._begin_launch(game)

    def _playing_first(self, game) -> bool:
        """PC: a game of ours still runs: the same one = back to it, another = refused."""
        if self.playing is not None:
            self._playing_tick()               # it may have ended while we rested: its time first
        if self.playing is not None and not getattr(self.playing, "holds", True):
            self.playing.drop()                # Steam hasn't started it (yet), or Windows: that keeps nobody from another game
            self.playing = None
        if self.playing is None or self.playing.ended is not None:
            return False
        if game.key == self.playing.game.key:
            from .pc import playing
            if playing.back(self.playing) is False:      # (None: it has no window, or is just closing: nothing to say)
                self.notify("Switch to the game with Alt+Tab", 4)
        else:
            self.notify(f"{self.playing.game.title} is still running. Close it first.", 4)
        return True

    def _begin_launch(self, game):
        if not self.cfg.animations:
            self.launch(game)
            return
        kind = anim.kind_of(game.system.media)
        self.fx.add("insert", self.t, anim.INSERT[kind], key=game.key)
        self.pending = (game, self.t + anim.INSERT[kind])

    # -- remote launch ------------------------------------------------------
    # 2026-11-21, owner (via the manager session): test sessions on the PC used to start games
    # over SSH around CartShelf; it never released the display and stayed half-drawn. Now they
    # ask CartShelf to start the game, so it hands the screen over and takes it back as usual.
    #   request: write /tmp/cartshelf_launch = the ROM's path, or "<system id><TAB><path>"
    #   result:  /tmp/cartshelf_launch.result = "started <path>", then "exited <code>" when the
    #            game returns (or "error <reason>"; code "dry-run" on a PC test)
    # Checked about every 0.5 s (idle frames still run at 15 fps). Device only; tests switch it on.
    REMOTE_EVERY = 0.5

    def check_remote_launch(self, now: float) -> None:
        if not self.remote_dir or now - self._remote_checked < self.REMOTE_EVERY:
            return
        self._remote_checked = now
        req = self.remote_dir / "cartshelf_launch"
        if not req.exists():
            return
        try:
            text = req.read_text(encoding="utf-8", errors="replace").strip()
            req.unlink()
        except OSError as exc:
            log.warning("remote launch unreadable: %s", exc)
            return
        sid, _, path = text.rpartition("\t")
        game, error = self._remote_game(sid.strip(), path.strip())
        if error:
            self._remote_result(f"error {error}")
            log.warning("remote launch refused: %s", error)
            return
        log.info("remote launch: %s", game.path)
        self.menu = None             # close whatever is open: the game takes the screen
        self.search = None
        from . import poster_pick
        poster_pick.leave(self)      # (a poster's game being picked: close_desk_editor then keeps the wall as it is)
        self.page = self.resume_prompt = self.switcher = self.filter_pick = self.combo_entry = None
        self.close_desk_editor()
        self.close_studio()
        self.entry = None
        self._remote_result(f"started {game.path}")
        self._remote_launch = True
        try:
            self.launch(game)
        finally:
            self._remote_launch = False
        from . import handoff, launcher as _launcher
        code = _launcher.LAST_EXIT[0]
        if self.exit_code == handoff.EXIT:
            pass                                 # handed to the start loop: it writes "exited <code>" when the game ends
        elif self.cfg.dry_run:
            self._remote_result("exited dry-run")
        elif code is None:
            self._remote_result("error the game didn't start")
        else:
            self._remote_result(f"exited {code}")

    def _remote_game(self, sid: str, path: str):
        """(game, None) or (None, reason)."""
        if not path:
            return None, "empty request"
        if (self.wizard is not None or self.pending is not None or self.fx.blocking(self.t)
                or self.scanning is not None):
            return None, "busy"
        roms = Path(self.cfg.roms_dir).resolve()
        try:
            want = Path(path).resolve()
            want.relative_to(roms)
        except (ValueError, OSError):
            return None, f"not under {roms}: {path}"
        for shelf in self.shelves:
            if shelf.system is None:       # favorites / recents repeat the same games
                continue
            if sid and shelf.system.id != sid:
                continue
            for g in shelf.games:
                if Path(g.path).resolve() == want:
                    return g, None
        return None, f"not in the library: {path}"

    def _remote_result(self, line: str) -> None:
        try:
            out = self.remote_dir / "cartshelf_launch.result"
            tmp = out.with_suffix(".tmp")
            tmp.write_text(line + "\n", encoding="utf-8")
            from . import safe_fs
            safe_fs.replace(tmp, out)   # whole lines only, never half a line; retried if Windows holds it
        except OSError as exc:
            log.warning("remote launch result not written: %s", exc)

    def launch(self, game):
        from . import gone
        if gone.at_start(self, game):              # its file isn't there any more: said, taken off the shelf, nothing is started or counted
            launcher.LAST_EXIT[0] = None           # (a remote launch: "the game didn't start", never the last game's code)
            return
        self.cpu_boost.for_game()                  # never during play (games first)
        if self.job is not None and getattr(self.job, "auto", False):
            self.job.cancel()                      # a self-started art download never runs beside a game (App._auto_art)
            self._auto_art_seen.clear()            # (looked up again after the game)
        from . import knulli_check
        if knulli_check.upgrading():           # Knulli's own update is writing the system card: no game now (2026-12-01)
            self.notify("Knulli is updating: games wait until it is done", 4)
            return
        if getattr(game, "demo", False):      # nothing is planned, started, counted or remembered
            from .pc import demo_games
            self.stop_video()
            self.notify(demo_games.LINE, 3)
            return
        if self._playing_first(game):
            return
        self.stop_video()
        if self.loading and self.loading.get("error"):   # a new game clears the last one's "ended" card (owner 2026-12-08:
            self.loading = None                           # a remote run left DEADBOLT's card up under 15 later games)
        try:
            from . import moonlight_menus, ra_menus
            moonlight_menus.cancel(self)   # a pairing still waiting for its PIN
            ra_menus.cancel(self)      # no RetroAchievements hashing I/O while the emulator runs
        except Exception:  # noqa: BLE001
            log.exception("RetroAchievements job not cancelled")
        part = self.perf.part if self.build == "android" else (lambda name: None)      # perf.log names what takes the time
        part("")
        cmd = launcher.plan(self.cfg, game, launcher.pad_info(self.input.joysticks))
        part("plan")
        if self.device.live and self.build == "lite":   # a pad that was reset is back at full rumble: set it again, on the gain thread (rumble.py; SP 4 12-19: 1.2 s frame here)
            from . import rumble
            rumble.apply(self.device, self.cfg.vibration, conf=False)
        if self.build == "pc" and getattr(cmd, "found", None) is not None:      # found by itself only now: nothing unasked is started
            try:
                from .pc import emulator_ask
                asked = emulator_ask.about(self, game, cmd.found)
            except Exception:  # noqa: BLE001 - the last gate: not asked = not started
                log.exception("a found emulator could not be asked about")
                self.notify(f"Couldn't ask about the emulator: see {_log_name()}", 5)
                asked = True
            if asked:
                self._resume = None
                self.build_shelves()
                return
        if cmd and cmd[0] == launcher.NO_EMULATOR:   # PC build: says which emulator to install
            self.notify(cmd[1], 4)
            self.build_shelves()
            return
        answer, self._resume = self._resume, None
        if (answer is not None and answer[0] == game.key and cmd and not launcher.is_uri(cmd)
                and self.build != "android"):     # Android: the emulator keeps its own saves
            from . import resume
            cmd, err = resume.apply(cmd, answer[1], answer[2])   # Start over sets the old save aside first
            if err:
                self.notify(err, 4)
                self.build_shelves()
                return
        self.state.add_recent(game.key)
        self.state.started(game.key)          # play count (Most played sort), 2026-11-22
        self.state.last_shelf = self.shelf.id
        self.state.save()
        part("save")
        if launcher.is_uri(cmd) and not (self.cfg.dry_run or getattr(self.cfg, "demo", False)):
            # PC build: Steam / Epic / Minecraft start in their own launcher; CartShelf stays open
            ok, message = launcher.open_uri(cmd[1])
            # the loading screen animates until the game's window takes over (App.update), or the error
            self.loading = {"game": game, "start": time.monotonic(), "error": None if ok else message,
                            "wait": ok}
            if ok:
                from .pc import steam_playing
                self.playing = steam_playing.start(cmd[1], game)      # (its cart comes out when the game has ended)
            self.build_shelves()
            return
        if self.build == "android":   # an emulator app starts on top of CartShelf (cartshelf/android/app_launch.py)
            from .android import app_launch
            if cmd and cmd[0] == app_launch.ANDROID_INTENT:
                if self.cfg.dry_run:
                    self.notify(f"Dry run: {cmd[1].package} {cmd[1].extras.get('ROM', '')}", 3.5)
                    self.build_shelves()
                    return
                ok, message = app_launch.start(cmd[1])
                part("start")
                self.android_game = (game.key, time.time()) if ok else None
                if ok:
                    from .android import exit_show, fresh, launch_watch, play_clock
                    play_clock.begin(self)
                    fresh.started(self, cmd[1])
                    exit_show.out(self, game.key)      # its cart comes out when CartShelf is in front again
                    self.android_watch = launch_watch.Watch(time.monotonic())
                # the loading screen until the emulator takes the screen (as for the PC's links), or the reason
                self.loading = {"game": game, "start": time.monotonic(), "error": None if ok else message,
                                "wait": ok}
                self.build_shelves()
                part("shelves")
                return
        if self.cfg.dry_run or getattr(self.cfg, "demo", False):
            # the demo .exe (owner, 2026-11-22: "If they try and start a game play the enter and exit
            # animation"): no message; the insert has played and update() plays the eject next
            if not getattr(self.cfg, "demo", False):
                self.notify("Dry run: " + " ".join(cmd), 3.5)
            self.build_shelves()
            return
        if self.build == "pc" and self.nap is not None:      # not waited for: CartShelf rests behind it
            from .pc import playing
            log.info("launch: %s", cmd)
            self.playing, message = playing.start(cmd, game, launcher.game_env())
            if self.playing is not None:
                self.sounds.suspend()
            self.loading = {"game": game, "start": time.monotonic(), "error": message or None, "wait": not message}
            self.build_shelves()
            return
        stopped = video.stop_all()           # games first: no preview ffmpeg beside the game, one still starting too (SP 2, 2026-12-10)
        if stopped:
            log.info("launch: %d video snap process(es) stopped first", stopped)
        from . import handoff
        from .ingame import setting as ingame
        ingame.end_old_games(self.cfg)      # nothing of an old game left drawing beside this one (gift SP 3, 2026-12-14)
        ingame.prepare(self, game)          # the in-game menu's name line and pre-drawn pieces (SP; owner 2026-12-01)
        from . import ds_window, gamelog
        cmd = ds_window.wrap(cmd, game.path)      # (DS, handheld: a black screen when graphics memory has no large piece left)
        cmd = gamelog.wrap(self.cfg, game, cmd)   # every game's own log, temperatures, kernel lines, crash report (gamelog.py, 2026-12-21)
        from . import sound_guard
        sound_guard.before_game()                 # (WirePlumber gone: the game would stand still, sound_guard.py)
        if handoff.mode(self.cfg, game=game) == "exit":   # "Close CartShelf while playing" (owner 2026-11-29; per game 2026-12-01): the start loop runs it
            why = handoff.busy(self)
            if why:
                log.info("game handoff: CartShelf stays open (%s is running)", why)
            elif handoff.leave(self, game, cmd, remote=getattr(self, "_remote_launch", False)):
                self.loading_frame(game)
                self.present()
                self.loading = {"game": game, "start": time.monotonic(), "error": None, "wait": True}
                self.exit_code, self.running = handoff.EXIT, False
                return
        self.loading_frame(game)   # a still picture while the emulator loads (owner's "B", 2026-11-21)
        self.present()
        from .gpu_carts import GPU
        GPU.lost()                 # (the renderer and its textures go with the display)
        pygame.display.quit()
        if self.levels:
            self.levels.paused = True
        self.sounds.suspend()
        self.renderer.art.paused = True      # no background work while the game plays
        # and give the game the memory of the drawn carts (they come back from the raw cache in a fraction of a millisecond each,
        # 2026-11-20), the screen's pictures and, on the handheld, everything else that can be drawn again, handed back to the system
        # (game_memory.py, owner 2026-11-29)
        from . import game_memory
        game_memory.free(self, handheld=game_memory.handheld(self.cfg))
        import gc
        self._tell_loop()                   # (a remote launch before our first frame after a game: the loop must not wait through it)
        self._foreign_hold()                # (a look running now would see our own game as one started outside CartShelf)
        self.game_running, started, began = True, time.time(), awake.now()
        watcher = ingame.start(self)        # the in-game menu beside the game ("Stay open"; the start loop does it otherwise)
        if watcher is not None:
            ingame.use_copy(self.cfg, cmd)  # (the layer hides the real pad's node: the launch names its copy)
        ingame.note_swaps(self.cfg)
        launcher.MARK[0] = mark = ingame.game_mark(self.cfg)   # (SP: the game's own mark: what outlives it is ended, leftovers.py)
        try:
            ok, message = launcher.run(cmd)
        finally:
            launcher.MARK[0] = None
            ingame.stop(watcher)
            ingame.end_layer(self.cfg)       # the button layer (its own process) and the pad's nodes, back as they were
            ingame.end_leftovers(mark)
            ingame.swaps_back(self.cfg)
            ingame.one_listener(self.cfg)
            if ingame.quit_asked(self.cfg):  # closed from the in-game menu: a normal quit, not an error
                ok, message = True, ""
            self.cpu_boost.game_over()       # the clocks as before it, whatever it (or its killed launcher) left
            self.game_running, self.last_game, secs = False, (started, time.time()), awake.since(began)
            video.reopen()                   # video snaps may play again
            self.renderer.art.paused = False
            self.sounds.resume()
            if self.levels:
                self.levels.paused = False
            fb_layout.before_display(on_device())   # a game killed mid-flip leaves fb0 panned / resized (SP 4, 2026-12-19)
            pygame.display.init()
            self._open_display()
            self.input.open_joysticks()
            pygame.event.clear()
            self._settle_input("after the game")
        handheld = game_memory.handheld(self.cfg)
        self._game_ended(game, ok, message, secs, awards_later=handheld)
        self.renderer.forget_screen()    # pictures made for the old screen: rebuild (black background bug)
        self.renderer.warm_up(self, later=self._warm_later)   # the first frame's pieces; the rest on still frames (_warm_tick)
        if self.preload is not None and self.running:
            self._load_again(game if ok else None)
        elif handheld and ok:
            self._eject_ahead(game)
        gc.freeze()              # kept for good again, as after start-up
        self._launched = True    # this frame's time includes the game: perf.log skips it

    def _load_again(self, game) -> None:
        """Stay open: the game is over, everything it was given the memory of is loaded again behind the same loading screen as at power-on
        (preload.py); then the shelf, and `game`'s eject."""
        from . import handoff, preload
        self.splash()
        try:
            preload.loading_screen(self)
            handoff.hold(self)
            if game is not None and self.cfg.animations and self.mode == "shelf" and self.game is not None and self.game.key == game.key:
                self._held.eject = (game.key, anim.EJECT[anim.kind_of(game.system.media)])
        finally:
            self._splash_bg = None

    def _eject_ahead(self, game) -> None:
        """Stay open, on the handheld: the eject's frames drawn once, unseen, before the eject begins. The memory trim before the game let
        go of the cart pictures, so its first frames made them again on screen (owner 2026-12-03, picked 1a: 469 and 462 ms eject frames
        after Victory Heat Rally). As handoff.rehearse after a handed-over game; nothing of it stays. The screen just reopened is left as
        it is meanwhile (on the SP the canvas is the screen: nothing is shown until the next present); no copy of the loading picture
        is kept through the game for it (games first: that memory is the game's)."""
        if not self.cfg.animations or self.mode != "shelf" or self.game is None or self.game.key != game.key:
            return
        from . import handoff
        keep = self.canvas.copy()
        handoff.rehearse(self, (game.key, anim.EJECT[anim.kind_of(game.system.media)]))
        self.canvas.blit(keep, (0, 0))

    def _game_ended(self, game, ok, message, secs=None, awards_later=False) -> None:
        """`awards_later`: the RetroAchievements refresh waits for a still shelf (_warm_tick), as after a handed-over game: Stay open
        on the handheld (owner 2026-12-03, picked 1b: it ran beside the eject)."""
        from .ingame import extras as ingame_extras    # what the in-game menu changed (This game, a fresher RA list): CartShelf
        ingame_extras.apply_changes(self)              # applies it itself, in both "While playing" modes (one writer)
        self.device.wifi_back_soon()                   # the Wi-Fi dropped meanwhile: the watcher tries now, not when it would be due
        try:
            from .ingame import controls as ingame_controls    # the Controls tab's change (button layer), saved once
            ingame_controls.apply_changes(self.cfg.data_dir)
        except Exception as exc:       # noqa: BLE001
            log.warning("in-game controls not saved: %s", exc)
        try:
            from . import drastic_keys          # DS shortcuts changed while DraStic ran: written now that it has saved its file
            drastic_keys.apply(self.cfg.data_dir)
        except Exception as exc:       # noqa: BLE001
            log.warning("DS shortcuts not saved: %s", exc)
        if ok:       # time played: until CartShelf had the screen back (state.MIN_PLAY_S / MAX_PLAY_S)
            before = self.state.play_secs(game.key)
            self.state.played(game.key, self.last_game[1] - self.last_game[0] if secs is None else secs)
            self.state.save()
            time_chip.begin(self, game.key, before)
            if awards_later or self._after and getattr(self, "_renders", 0) == 0:   # back after a handed-over game: once the shelf is live and still,
                self._awards_due = True             # not on a thread beside the start-up (owner 2026-12-02: the way back)
            else:
                self._fetch_awards()
            from . import port_menus                  # a port: the game's own new unlocks, now that it has ended
            port_menus.after_game(game)
        if not ok and self.covered():        # PC: CartShelf was in use meanwhile: said, not put over what is open
            log.info("launch failed: %s", message)
            self.notify(f"{game.title} ended: {message}", 6)
        elif not ok:   # the loading screen turns into the reason, until a button is pressed
            self.loading = {"game": game, "start": time.monotonic(), "error": message, "wait": False}
            log.info("launch failed: %s", message)
        self._crash_note()
        self.build_shelves()
        self.gone.after_game()

    def _crash_note(self) -> None:
        """A crash's report zip (gamelog.py / crash_report.py): where it is, once, so a tester can send it."""
        from . import gamelog
        note = gamelog.take_note(self.cfg)
        if note:
            self.notify(gamelog.crash_message(note), 8)

    def _playing_tick(self) -> None:
        """PC: the game has ended: as after a launch that was waited for. Its time is the process's own, not when we looked."""
        p = self.playing
        if p is None or p.ended is None:
            return
        if getattr(p, "never", False):         # Steam never started it, or it couldn't be told: no time, no cart coming out
            self.playing = None
            return
        self.playing, self.last_game = None, (p.started, p.ended)
        launcher.LAST_EXIT[0] = p.code
        log.info("exit code %s", p.code)
        if self.loading and self.loading.get("wait"):
            self.loading = None
        self.sounds.resume()
        self._settle_input("after the game")
        self.pad_quiet = time.monotonic() + 0.5
        self._game_ended(p.game, p.code == 0, "" if p.code == 0 else f"Emulator exited with code {p.code}",
                         getattr(p, "secs", None))
        if (self.cfg.animations and self.mode == "shelf" and self.game is not None and self.game.key == p.game.key
                and not self.pending and not self.fx.blocking(self.t)):
            secs = anim.EJECT[anim.kind_of(p.game.system.media)]
            from . import slot_show
            self.fx.add("eject", self.t - slot_show.SEATED * secs, secs, key=p.game.key, played=slot_show.depth())     # from where it is: no black first

    def _fetch_awards(self) -> None:
        """A game has ended: RetroAchievements' new awards (ra_menus.after_game; nothing without a key)."""
        if getattr(self, "_headless", True):
            return
        try:
            from . import ra_menus
            ra_menus.after_game(self)
        except Exception:  # noqa: BLE001 - never stops the way back
            log.exception("achievements not fetched")

    def loading_frame(self, game) -> None:
        """The loading screen into the canvas, once, just before the emulator takes the screen. Never
        stops a launch: if it can't be drawn, the old plain "Starting <title>" is shown."""
        try:
            from . import loading_look
            loading_look.draw(self.canvas, self, game, 0.0)
        except Exception as exc:  # noqa: BLE001 - a picture must never stop a game from starting
            log.warning("loading screen not drawn: %s", exc)
            self.canvas.fill((0, 0, 0))
            self.renderer._centered(self.canvas, f"Starting {game.title}", 30, 220, (255, 255, 255))
        self._tint_due = None                  # (its tint goes on here, whatever the last frame's still waited for)
        tint = self.warmth_tint()
        if tint:
            night_light.tint(self.canvas, tint)

    def loading_action(self, a: str) -> None:
        """Buttons while the loading screen is up: B (or A / START on an error) closes it."""
        if a == "b" or (self.loading.get("error") and a in ("a", "start")):
            self.loading = None
            self.renderer._backdrop = None

    def _loading_tick(self) -> None:
        """PC store games: step back once the game's window has the focus, or after LINGER s."""
        from . import loading_look
        ld = self.loading
        if ld and ld.get("error"):     # the "ended" card closes by itself (owner 2026-12-08: "it should close auto")
            if time.monotonic() - ld["start"] >= loading_look.ERROR_SHOW:
                self.loading = None
                self.renderer._backdrop = None
            return
        if not ld or not ld.get("wait"):
            return
        shown = time.monotonic() - ld["start"]
        if shown >= loading_look.MIN_SHOW and (not pygame.key.get_focused() or shown >= loading_look.LINGER):
            self.loading = None

    # -- menu ---------------------------------------------------------------

    def open_menu(self):
        """START: always the tiles, the first one chosen (owner, 2026-12-25; until then the page last left came back)."""
        self.sounds.play("open")
        self.menu = menus.main_menu(self).load()

    def open_submenu(self, menu: Menu):
        menu.parent = self.menu
        self.menu = menu.load()

    def menu_action(self, a: str):
        menu = self.menu
        # a setting may change what's behind the menu: redraw it then, but not for a press that only moves the
        # selection (the tile grid's left / right, the L / R jumps). Rebuilding the dimmed desk on every sideways
        # move in the START menu was the 83-102 ms "Systems page, menu" frames on the RG SP (perf.log 2026-11-22).
        moves_only = a in ("up", "down", "l", "r") or (getattr(menu, "tiles", False) and a in ("left", "right"))
        if not moves_only:
            self.renderer._backdrop = None
        menus.steady(menu)
        if not menu.items:
            if not menu.paragraph or a in ("a", "b", "start"):           # (a page of words stays until it is left)
                self.menu = menu.parent
            return
        item = menu.items[menu.sel]
        snd = self.sounds.play
        own = getattr(menu, "on_press", None)       # a page with keys of its own (ra_menus' Achievements: X, its grid)
        played = own(a) if own is not None else None
        if played is not None:
            if played:
                snd(played)
            return
        was = menu.sel
        menu.step = None             # a press ends it
        if not moves_only:
            menu.glide = None
        if menu.tiles and a in ("up", "down", "left", "right"):   # the main menu's tile grid
            from .menu_look import tile_move
            if tile_move(menu, a):
                snd("move")
        elif a == "up":
            menu.sel = menus.beside(menu.items, menu.sel, -1)
            snd("move")
        elif a == "down":
            menu.sel = menus.beside(menu.items, menu.sel, 1)
            snd("move")
        elif a in ("l", "r"):
            before = menu.sel
            menu.sel = menus.nearest(menu.items, max(0, min(len(menu.items) - 1, menu.sel + (-6 if a == "l" else 6))), -1 if a == "l" else 1)
            if menu.sel != before:
                snd("move")
        elif a in ("left", "right"):
            if item.kind in ("choice", "toggle", "slider"):
                self._cycle(menu, item, -1 if a == "left" else 1)
                snd("toggle" if item.kind == "toggle" else "change")
        elif a == "b":
            self.menu = menu.parent
            snd("back" if menu.parent else "close")
        elif a == "start":
            self.menu = None
            snd("close")
        elif a == "y" and item.alt is not None:
            snd("select")
            item.alt()
        elif a == "a":
            if item.kind == "submenu":
                snd("select")
                self.open_submenu(item.action())
            elif item.kind in ("choice", "toggle"):
                self._cycle(menu, item, 1)
                snd("toggle" if item.kind == "toggle" else "change")
            elif item.kind == "text":
                snd("select")
                self.open_keyboard(getattr(item, "title", None) or item.label, str(item.value or ""), item.change, item.secret)
            elif item.kind == "action" and item.action:
                if menu.question and item is menu.items[-1] and motion.now() - menu.question < menus.ASK_REST:
                    return                           # it has only just come up
                snd("select")
                if item.close:
                    self.menu = None
                item.action()
        if self.menu is not menu and a in ("a", "b"):
            move = motion.step(self.cfg, menu, self.menu, -1 if a == "b" else 1, motion.now())
            if move is not None:
                self.menu.step = move
        if moves_only and menu.sel != was:
            from .menu_look import COLS
            menu.glide = motion.glide(self.cfg, menu, was, a, COLS if menu.tiles else 1, motion.now())
        if self.menu is not None:
            menus.steady(self.menu)                  # (its own action may have taken rows away)

    def _idle_closes_menu(self) -> None:
        """Idle with the START menu (or a page of it) open (owner 2026-12-21: the spotlight on a menu row "looked kind of weird"):
        it closes as START would, and the shelf or Systems page it was opened on idles, its selection as it was.
        Not the in-game menu (its own process)."""
        log.info("idle: the menu closes, back to the %s", "Systems page" if self.mode == "home" else "shelf")
        self.menu = None
        self.page = None
        self._still = None
        self.renderer._backdrop = None
        self.redraw.force("idle closed the menu")

    def _poster_fading(self) -> bool:
        """A rotating poster is crossfading on the desk (poster_look): drawn at full speed for those two seconds."""
        if not self.desk or self.build == "lite":
            return False
        from . import poster_look, poster_pick
        pick = self.poster_pick
        if pick is not None:
            poster_pick.poll(self)
        return poster_look.fading(self.desk) or poster_look.making() or (pick is not None and pick.busy)

    @property
    def _small_motion(self) -> bool:
        """The shelf dots, a menu's value or highlight, or the Cart Editor's paint are moving (motion.py): draw at full
        speed until they are done."""
        menu, t = self.menu, motion.now()
        held = getattr(self, "_held", None)
        return ((held is not None and held.fade_at is not None)        # after a game: the last picture fading (handoff.Hold)
                or motion.dots_running(self.renderer.dots_move, self.t)
                or (self.opening is not None and self.opening.running(t))
                or seal_stamp.running(self) or time_chip.running(self) or star_sticker.running(self) or jump_tab.running(self) or studio_move.running(self) or lamp.moving(self) or self._poster_fading() or wake.running(self) or bin_drop.running(self) or (self.empty_move is not None and self.empty_move.running(t))
                or (menu is not None and any(m is not None and m.running(t) for m in (menu.roll, menu.glide, menu.step)))
                or (self.studio is not None and self.studio.paint is not None and self.studio.paint.running(t)))

    def _cycle(self, menu, item, way: int) -> None:
        """A value changes at once; its old word rolls away (motion.py)."""
        from .menu_look import _value_words
        old, was = _value_words(item), item.value
        menu.roll = None
        item.cycle(way)
        menu.roll = motion.roll(self.cfg, item, old, _value_words(item), way, was, motion.now())

    def open_keyboard(self, title: str, value: str, done, secret: bool = False):
        self.entry = TextEntry(title, value, done, secret)

    def _entry_closed(self):
        if self.entry and self.entry.closed:
            self.entry = None

    def background(self, label: str, work, done=None) -> bool:
        """Run `work()` on a thread so the screen keeps going (SP perf.log 2026-11-22: knulli-wifi froze it
        for 10.8 s). `label` shows meanwhile ("Connecting..."); `done(result)` runs on the main thread after
        (App._poll_background). One job at a time: False (and a note) while another runs."""
        if self._bg is not None:
            self.notify(f"Still busy: {self._bg['label']}")
            return False
        job = {"label": label, "result": None, "error": None, "finished": False, "done": done}

        def run():
            try:
                job["result"] = work()
            except Exception as exc:  # noqa: BLE001 - reported on the main thread
                log.exception("%s failed", label)
                job["error"] = exc
            job["finished"] = True
        self._bg = job
        self.notify(label, 120)
        threading.Thread(target=run, name="device-job", daemon=True).start()
        return True

    def _finish_background(self) -> None:
        job = self._bg
        if job is None or not job["finished"]:
            return
        self._bg = None
        if self.toast and self.toast[0] == job["label"]:
            self.toast = None
        if job["error"] is not None:
            self.notify(f"{job['label'].rstrip('.')} failed (see {_log_name()})", 4)
        elif job["done"] is not None:
            job["done"](job["result"])

    def busy(self, text: str):
        """Show a message right away, before something slow (fully open: this frame stays up meanwhile)."""
        self.notify(text, 30, whole=True)
        self.render()
        self.present()

    def _demo_refused(self, game) -> bool:
        """PC: a demo game (pc/demo_games.py) has no favourite, info, hiding ...: says so."""
        if not getattr(game, "demo", False):
            return False
        from .pc import demo_games
        return demo_games.refused(self, game)

    def set_favorite(self, game, on: bool):
        if self._demo_refused(game):
            return
        if self.state.is_favorite(game.key) != on:
            self.state.toggle_favorite(game.key)
            if on and self.cfg.animations:
                self.fx.add("hop", self.t, anim.HOP, key=game.key)
            self.state.save()
            self.build_shelves()

    def all_games(self) -> list:
        return [g for games in self.library.values() for g in games]

    def _note_new_games(self) -> None:
        """After a scan: games the library had never seen go on New Games (newest first) with a note; the very
        first scan only remembers every game (newgames.py; owner 2026-11-22: they stay until played)."""
        from . import newgames
        try:
            added = newgames.update(self.cfg.data_dir, [g.key for g in self.all_games()])
        except Exception:  # noqa: BLE001 - never stop a scan over this
            log.exception("new games not noted")
            return
        if not added:
            return
        self.state.new_games = added + [k for k in self.state.new_games if k not in added]
        self.state.save()
        n = len(added)
        words = f"{n} new game{'s' if n != 1 else ''}"
        self.notify(f"{words}: on the New Games shelf" if self.cfg.new_games_shelf else words, 4)

    def set_saver_style(self) -> None:
        """PC: the screensaver is the one the settings name (the lamp or the slideshow), at once."""
        from . import screensaver
        if self.build == "pc":
            show = screensaver.style_of(self.cfg) == "art"
            self.saver.set_mode(screensaver.SHOW if show else screensaver.DIM, screensaver.collect_art(self.all_games()) if show else ())

    def _library_extras(self) -> None:
        """After the library is loaded or changed: the PC screensaver's pictures, and RetroAchievements'
        progress job (ra_menus / ra_progress, RA session) when a Web API key is saved: without one the
        feature stays hidden and nothing is hashed (no SD-card work for a feature nobody set up)."""
        saver = getattr(self, "saver", None)
        if saver is not None and saver.mode == "show":
            from . import screensaver
            saver.set_art(screensaver.collect_art(self.all_games()))
        from . import poster, poster_look                        # posters in the Desk Editor: the user's own art (poster.py)
        poster_look.set_state(source=poster.Source(self.all_games()))      # (the handheld too since 0.9.17, owner 12-21)
        if getattr(self, "_headless", True):
            return
        try:
            from . import moonlight_menus
            moonlight_menus.start(self)        # refreshes the PC's games list when it's older than 10 min; else nothing
        except Exception:  # noqa: BLE001
            log.exception("Moonlight refresh not started")
        try:
            from . import ra_menus
            if ra_menus.ready(self):
                ra_menus.start(self)
        except Exception:  # noqa: BLE001 - achievements must never stop a start-up
            log.exception("RetroAchievements job not started")

    # -- hidden games and Random (owner, 2026-11-22, item 4; pick.py) ----------------------------------------

    def set_hidden(self, game, on: bool) -> None:
        if not self.kiosk.allows("hide_game"):
            return
        if game is None or self._demo_refused(game) or self.state.is_hidden(game.key) == on:
            return
        self.state.set_hidden(game.key, on)
        self.state.save()
        self.notify(f"Hidden: {game.title}" if on else f"Back on its shelves: {game.title}", 3)
        self.build_shelves()

    def _held_select(self, now: float) -> None:
        """SELECT: let go before pick.HOLD_S = Favourite (shelf), still down at HOLD_S = Random."""
        from . import pick
        if self._select_at is None:
            return
        if not self.input.is_down("select"):
            self._select_at = None
            if self.mode == "shelf" and not self.covered():
                self.toggle_favorite()
        elif self.t - self._select_at >= pick.HOLD_S:
            self._select_at = None
            if not self.covered():
                self.random_game()

    def random_game(self) -> None:
        """A random game: on a shelf from that shelf, else (Systems page, a menu there) from every game, its own
        system's shelf opening first. The shelf spins onto it; nothing starts by itself."""
        from . import pick
        self.menu = None
        if self.mode == "shelf" and self.shelf is not None and self.shelf.games and self.shelf.id != "search":
            game = pick.choose(pick.without_programs(self.shelf.games, self.build), self.game.key if self.game else None)
        else:
            systems = [s for s in self.shelves if s.system is not None and s.games and not getattr(s.games[0], "demo", False)]
            game = pick.choose([g for s in systems for g in s.games])   # what the shelves show (filters too)
            if game is not None:
                shelf_i = next(i for i, s in enumerate(self.shelves) if s.system is not None and game in s.games)
                self.mode = "home"
                self.enter_shelf(shelf_i)
        if game is None:
            self.notify("No games to pick from")
            return
        target = next(i for i, g in enumerate(self.shelf.games) if g is game)
        if not self.cfg.animations or len(self.shelf.games) < 2:
            self.set_index(target)
            self.notify("Random pick", 2)
            return
        path = pick.spin_path(len(self.shelf.games), self.index, target)
        waits = pick.delays(len(path))
        self._spin = {"path": path, "waits": waits, "k": 0, "next": self.t + waits[0]}

    def _spin_step(self) -> None:
        sp = self._spin
        if sp is None or self.t < sp["next"] or self.mode != "shelf":
            return
        self.set_index(sp["path"][sp["k"]])
        self.sounds.play_nav("nav")
        sp["k"] += 1
        if sp["k"] >= len(sp["path"]):
            self._spin = None
            self.notify("Random pick", 2)
        else:
            sp["next"] = self.t + sp["waits"][sp["k"]]

    # -- full-screen pages (info_page / stats_page / backup, their own session; hook note
    #    info-stats-backup-hooks-2026-11-22.md) ------------------------------------------------------------

    def open_page(self, draw, action=None) -> None:
        """Show a page drawn by `draw(canvas)` over the dimmed screen; `action(a)` gets the buttons (return
        "close" to leave); B / START leave too. The menu it came from comes back after."""
        self.page = {"draw": draw, "action": action, "back": self.menu, "version": 0}
        self.menu = None
        self._still = None

    def _page_action(self, a: str) -> None:
        page = self.page
        done = page["action"](a) if page["action"] is not None else None
        page["version"] = page.get("version", 0) + 1            # redraw it (App._render_still)
        if done == "close" or (done is None and a in ("b", "start")):
            self.page = None
            self.menu = page["back"]
            if self.menu is not None:
                self.menu.load()
            self.renderer._backdrop = None

    def open_info(self, game) -> None:
        if self._demo_refused(game):
            return
        from . import info_page
        info = info_page.for_app(self, game)
        self.open_page(lambda c: info_page.draw(c, info), lambda a: info_page.action(info, a))

    def open_stats(self) -> None:
        from . import stats_page
        stats = stats_page.compute(self.state.plays, {g.key: g for g in self.all_games()})
        self.open_page(lambda c: stats_page.draw(c, stats))

    def open_backup(self) -> None:
        """System > Backup & restore: Back up now, or pick a saved backup -> its confirm card -> A restores."""
        from . import backup, share_saves
        data = self.cfg.data_dir
        share = (share_saves.TITLE, "Ways to have the same saves on several devices. Help only.")
        st = {"sel": 0, "message": "", "plan": None, "zip": None, "rows": backup.list_backups(data)[:5], "ask": 0, "since": 0.0}

        def press(i):                                        # the mouse on one of the question's buttons
            st["ask"] = i
            self._page_action("a")

        def rows():
            return st["rows"]

        def draw(c):
            if st["plan"] is not None:
                backup.draw(c, {**backup.confirm_view(st["plan"]), "ask": st["ask"], "press": press})
            else:
                backup.draw(c, backup.list_view(rows(), st["sel"], st["message"], share))

        def act(a):
            if st["plan"] is not None:                       # the confirm card: Cancel is chosen (menus.ask_first's rule), B goes back
                if a in ("left", "right", "up", "down"):
                    st["ask"] = 1 - st["ask"]
                    return "stay"
                if a == "a" and st["ask"] == 0:
                    st["plan"] = None
                    return "stay"
                if a == "a" and motion.now() - st["since"] < menus.ASK_REST:
                    return "stay"
                if a == "a":
                    try:
                        res = backup.restore(st["zip"], data, confirmed=True)
                        self.reload_settings()
                        backup.after_restore(self, res)
                        st["message"] = res.summary
                    except backup.BackupError as exc:
                        st["message"] = (exc.problems or [str(exc)])[0]
                    st["plan"] = None
                    return "stay"
                if a in ("b", "start"):
                    st["plan"] = None
                    return "stay"
                return "stay"
            n = 2 + len(rows())                              # Back up now, the saved ones, Share saves
            if a in ("up", "down"):
                st["sel"] = (st["sel"] + (1 if a == "down" else -1)) % n
                return "stay"
            if a == "a" and st["sel"] == n - 1:              # Share saves: its own menu, B goes on from where we came
                below = self.page["back"]
                self.page, self.menu = None, share_saves.menu(self).load()
                self.menu.parent = below
                self.renderer._backdrop = None
                return "stay"
            if a == "a":
                if st["sel"] == 0:
                    try:
                        st["message"] = f"Saved {backup.make_backup(data).name}"
                    except backup.BackupError as exc:
                        st["message"] = (exc.problems or [str(exc)])[0]
                    st["rows"] = backup.list_backups(data)[:5]
                else:
                    zp = rows()[st["sel"] - 1][0]
                    try:
                        st["plan"], st["zip"], st["ask"], st["since"] = backup.plan_restore(zp, data), zp, 0, motion.now()
                    except backup.BackupError as exc:
                        st["message"] = (exc.problems or [str(exc)])[0]
                return "stay"
            return None                                       # B / START: back to the menu
        self.open_page(draw, act)

    def reload_settings(self) -> None:
        """After a restore: read state / theme / desk / config back from the data folder, so the next save
        doesn't write the old ones over the restored files."""
        import json
        from . import desk
        from .config import _JSON_KEYS
        self.state = State.load(self.cfg.data_dir / "state.json")
        fresh = Theme.load(self.cfg.data_dir / "theme.json", handheld=self._handheld())
        self.theme.__dict__.update({k: v for k, v in fresh.__dict__.items() if k != "path"})
        self.renderer.reset_theme()
        desk.refresh(desk.path_for(self.cfg.data_dir))
        self.desk = desk.load(desk.path_for(self.cfg.data_dir))
        self.desk_upright = desk.load_upright(desk.path_for(self.cfg.data_dir))
        try:
            saved = json.loads((self.cfg.data_dir / "config.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            saved = {}
        for key, value in saved.items() if isinstance(saved, dict) else ():
            if key in _JSON_KEYS and key not in ("roms_dir", "dry_run", "demo") and hasattr(self.cfg, key):
                setattr(self.cfg, key, value)
        from . import kiosk as kiosk_mod
        self.kiosk = kiosk_mod.from_config(self.cfg, self.kiosk.can_lock)
        menus.KIOSK[0] = self.kiosk
        from . import screensaver
        self.saver.set_options(minutes=self.cfg.screensaver_minutes, blank_s=screensaver.dark_s(self.cfg) if self.build == "pc" else
                               screensaver.lite_blank(self.cfg) if self.build == "lite" else self.cfg.screensaver_blank_s)
        self.set_saver_style()
        self.renderer.art.clear()
        self.renderer._warmed.clear()
        self.build_shelves()

    # -- shelf filters (filters.py / filter_look.py; items 5a + 10, owner: hold R1, shelves only) -----------------

    def _r_tick(self) -> None:
        from . import filters
        if self._r_at is None:
            return
        if not self.input.is_down("r"):
            self._r_at = None
            if self.mode == "shelf" and not self.covered():
                self.cycle_sort()
        elif self.t - self._r_at >= filters.HOLD_S:
            self._r_at = None
            self.open_filter_pick()

    def open_filter_pick(self) -> None:
        from . import filters
        shelf = self.shelf
        if self.mode != "shelf" or shelf is None or shelf.id in sorting.FIXED or self.covered():
            return
        now = (self.cfg.shelf_filters or {}).get(shelf.id, "all")
        names = [n for n, _ in filters.FILTERS]
        self.filter_pick = {"shelf": shelf.id, "sel": names.index(now) if now in names else 0}

    def _filter_action(self, a: str) -> None:
        from . import filters
        pick = self.filter_pick
        if a in ("up", "down"):
            pick["sel"] = (pick["sel"] + (1 if a == "down" else -1)) % len(filters.FILTERS)
            self.sounds.play("move")
        elif a == "a":
            name = filters.FILTERS[pick["sel"]][0]
            chosen = dict(self.cfg.shelf_filters or {})
            if name == "all":
                chosen.pop(pick["shelf"], None)
            else:
                chosen[pick["shelf"]] = name
            save_setting(self.cfg, "shelf_filters", chosen)
            self.filter_pick = None
            self.build_shelves()
            self.cam = float(self.index)
        elif a in ("b", "start", "r"):
            self.filter_pick = None

    def _draw_filters(self) -> None:
        """The picker while it's open, and the gold chip on a filtered shelf (nothing else open)."""
        from . import filter_look, filters
        if getattr(self, "filter_pick", None) is not None:
            filter_look.draw_picker(self.canvas, filters.FILTERS, self.filter_pick["sel"])
            return
        if self.mode == "shelf" and self.shelf is not None and not (self.menu or getattr(self, "page", None)):
            words = filters.chip_text(self.shelf)
            if words:
                filter_look.draw_chip(self._drawn_on(), words)

    # -- quick switcher (switcher.py / switcher_look.py, its own session; hook note quick-switcher-hooks-2026-11-22.md)

    def _start_tick(self, dt: float) -> None:
        """START held on a shelf / the Systems page: let go before switcher.HOLD_S = the menu, held = the switcher."""
        if self.start_hold.down:
            if not self.input.is_down("start"):
                if self.start_hold.release(self.t) == "tap" and not self.covered():
                    self.open_menu()
            elif self.start_hold.update(self.t) == "open":
                self.open_switcher()
        if self.switcher is not None:
            self.switcher.update(dt)

    def open_switcher(self) -> None:
        """The last games played, in a carousel (A plays one, B / START closes)."""
        from . import switcher as switcher_mod
        if self.covered():
            return
        entries = switcher_mod.build_entries(self.state, {g.key: g for g in self.all_games()})
        if not entries:
            self.notify("No games played yet")
            return
        self.switcher = switcher_mod.Switcher(entries)
        if not self.cfg.animations:
            self.switcher.settle()

    def _switcher_action(self, a: str) -> None:
        result = self.switcher.handle(a)
        if not self.cfg.animations:
            self.switcher.settle()
        if result == "close":
            self.switcher = None
        elif result:
            _, game = result
            self.switcher = None
            self.play_from_recents(game)

    def play_from_recents(self, game) -> None:
        """Start `game` as from the Recently Played shelf (its own shelf when that's hidden): that shelf, that game,
        then the usual A (the resume question, the insert)."""
        ids = [s.id for s in self.shelves]
        where = next((i for i, s in enumerate(self.shelves) if s.id == "recents" and game in s.games), None)
        if where is None:
            where = next((i for i, s in enumerate(self.shelves) if s.system is not None and game in s.games), None)
        if where is None:                   # (its system is hidden: All Games, Favorites, a folder)
            where = next((i for i, s in enumerate(self.shelves) if game in s.games), None)
        if where is None:
            self.notify(f"{game.title} isn't on a shelf now")
            return
        self.mode = "home"
        self.home_i = where
        self.enter_shelf(where)
        self.set_index(self.shelf.games.index(game))
        self.cam = float(self.index)
        self.shelf_t = 1.0
        self.start_launch(game)

    # -- kiosk mode (kiosk.py / kiosk_look.py, its own session; hook note kiosk-hooks-2026-11-22.md) -------------

    def try_kiosk_touch(self) -> bool:
        """Android, turned on with a finger: first the two corners have to work once (android/kiosk_corners.py). PC: the buttons or keys
        (owner, 2026-11-25: a friend was locked out; some keyboards can't hold them together)."""
        if self.build == "pc":
            self.kiosk_screen = "try"
            return True
        if self.pointer is None or not self.pointer._touch(self):
            return False
        from .android import kiosk_corners
        kiosk_corners.reset()
        self.kiosk_screen = "corners"
        return True

    def show_kiosk_notice(self) -> None:
        self.kiosk_screen = "notice"

    def ask_kiosk_combo(self) -> None:
        from . import kiosk as kiosk_mod
        self.combo_entry = kiosk_mod.ComboEntry(self.kiosk)

    def save_kiosk(self, kiosk) -> None:
        for key, value in kiosk.to_config().items():
            save_setting(self.cfg, key, value)

    def _kiosk_action(self, a: str) -> None:
        from .kiosk import COMBO_BUTTONS
        if self.kiosk_screen == "wifi":
            from .android import wifi_look
            wifi_look.action(self, a)
            return
        if self.kiosk_screen == "try":
            if a == "start" and self.kiosk.combo_held(self.input.is_down):
                self.kiosk.set_enabled(True)
                self.save_kiosk(self.kiosk)
                self.menu = None
                self.kiosk_screen = "notice"
                return
            if a != "b" or any(self.input.is_down(b) for b in COMBO_BUTTONS if b != "b"):
                return                                     # (B alone leaves it off; B held as part of the buttons doesn't)
        if self.kiosk_screen:
            if a in ("a", "b", "start"):
                self.kiosk_screen = None
                if self.menu is not None:
                    self.menu.roll = None
                    self.menu.load()           # "Leave it off": the row must not say On
            return
        entry = self.combo_entry
        if a == "start":
            if entry.confirm():
                self.save_kiosk(self.kiosk)
                from .kiosk import combo_text, unlock_text
                self.notify(f"Unlock: {unlock_text(self.kiosk.combo, True)}" if self.build == "pc" else
                            f"Unlock: hold {combo_text(self.kiosk.combo)}, then START", 6 if self.build == "pc" else 4)
        elif a == "b" and not any(self.input.is_down(b) for b in COMBO_BUTTONS if b != "b"):
            entry.cancel()                     # B alone cancels; B held as part of a combo doesn't
        if entry.done:
            self.combo_entry = None

    # -- press-code lock (press_lock.py / press_lock_look.py; owner 2026-12-08, pick A) ------------------------------

    def ask_press_code(self) -> None:
        from . import press_lock
        self.code_entry = press_lock.CodeEntry(self.press_lock)

    def save_press_lock(self) -> None:
        for key, value in self.press_lock.to_config().items():
            save_setting(self.cfg, key, value)

    def _code_entry_action(self, a: str) -> None:
        entry = self.code_entry
        if a == "start":
            if entry.confirm():
                self.save_press_lock()
                self.notify("Press-code lock is on", 3)
        elif a == "select":
            entry.clear()
        else:
            entry.press(a)
        if entry.done:
            self.code_entry = None
            self.press_lock.rows_again(self)       # the toggle says On / Off as it really is now

    def _lock_tick(self) -> None:
        lock = self.press_lock
        if lock.notice:
            self.notify(lock.notice, 5)
            lock.notice = ""
        if self.game_running:
            return                                 # games first: nothing while a game runs (checked when it ends)
        if lock.tick(time.monotonic()):
            self.redraw.force("locked")

    def _kiosk_tick(self) -> None:
        if self.combo_entry is not None:
            self.combo_entry.update(self.input.is_down)
        elif self.menu is None and self.kiosk.unlocked and not self.kiosk_screen and not self.start_hold.down:
            self.kiosk.relock()                # unlocked only while the menu it opened is open (or START is held)
        if self.kiosk.locked != self._bay_locked:
            self.build_shelves()               # the "+" bay goes and comes with the lock

    def _land_spin(self) -> None:
        sp, self._spin = self._spin, None
        if sp is not None and self.mode == "shelf":
            self.set_index(sp["path"][-1])
            self.cam = float(self.index)

    # -- accounts and art -------------------------------------------------------

    def sign_out(self):
        if self.accounts is None:
            return
        self.accounts.clear()
        if self.accounts.save(new=self.accounts.path is not None and safe_fs.damaged(self.accounts.path)):
            self.notify("Accounts forgotten")          # (else App.update says it couldn't be saved: the log-ins are still there)
        if self.menu:
            self.menu.load()

    def test_signin(self):
        from . import art_menus
        art_menus.test_signin(self)

    def start_art(self, games, force: bool = False):
        from . import art_menus
        art_menus.start_art(self, games, force)

    CHORE_LOG_MS = 50.0          # a background chore's piece on the main thread this long gets a line in the log

    def _timed(self, what: str, do, *args) -> None:
        """One chore of _poll_background; a long one is named in the log with its length (SP 6 2026-12-22: 181-258 ms updates that
        no log line explained)."""
        t = time.perf_counter()
        do(*args)
        ms = (time.perf_counter() - t) * 1000
        if ms >= self.CHORE_LOG_MS:
            log.info("main thread: %s took %.0f ms", what, ms)

    def _poll_background(self):
        self._timed("a background job's result", self._finish_background)
        self._timed("the rescan's result", self._finish_scan, time.monotonic())
        steps = len(getattr(self, "_quiet_steps", None) or ())      # (which piece: 4 or more = saved keys, 3 = new games, 1 = shelves)
        self._timed(f"the background rescan's result, {steps} steps left", self._finish_quiet_scan)
        self._timed("the look for games that are gone", self.gone.tick, self, time.monotonic())
        self._timed("the art job", self._poll_art)

    def _poll_art(self):
        if self._signin_result:
            self.notify(self._signin_result, 4)
            self._signin_result = None
        job = self.job
        if job and job.progress.finished:
            self.job = None
            self._remember_asked(getattr(job, "asked", ()))     # by hand too: Download art by itself won't ask again
            if getattr(job, "auto", False):     # self-started: quiet unless it found something; no full rescan (a hitch)
                self._auto_art_found += job.progress.found    # (a run stopped for a game goes on after it: one count)
                if self._auto_art_found and job.progress.message != "Stopped":
                    n, self._auto_art_found = self._auto_art_found, 0
                    self.notify(f"Art for {n} {'game' if n == 1 else 'games'} downloaded", 3)
                if job.progress.message.startswith("Memory card"):
                    self.notify(job.progress.message, 5)
                self._art_rescan = self._art_rescan or bool(job.progress.found)
                return
            one = getattr(job, "one", None)
            if one is not None:                 # This game > Download art: named, and no full rescan for one picture
                p = job.progress
                self.notify(p.message if p.message.startswith(("ScreenScraper", "No internet", "Stopped", "Memory card")) else
                            self._new_art_words(one, p) if p.found else
                            "No art found: couldn't reach the art sites" if p.errors else
                            f"No art found: {p.why}" if p.why else f"No art found for {one.title}", 4 if p.found else 6)
                if p.found:
                    self.renderer.art.forget(one.key)        # (same file name, new picture: the quiet scan sees no change)
                    if self._quiet is None and self.scanning is None:
                        self._start_quiet_scan()
                return
            self.notify(job.progress.message, 4.5)
            if job.progress.found:
                self.rescan()
        if self._art_rescan and self._quiet is None and self.scanning is None and not getattr(self, "_quiet_steps", None):
            self._art_rescan = False                # (new art found while an earlier rescan's shelves still waited: after those)
            self._start_quiet_scan()
        self._auto_art(time.monotonic())

    def _new_art_words(self, game, p) -> str:
        """This game > Download art found something: whether the cart shows it (SP 6 2026-12-24: "New art" while it looked the same)."""
        from .art import pick_applies
        own = (self.theme.cart_games or {}).get(game.key) or {}
        if not p.changed:
            return "No better art found: try Choose a picture"
        if own.get("label") and pick_applies(own, game, game.system.media):
            return "New art found: the one you picked stays"
        return f"New art for {game.title}"

    def _art_asked(self) -> set:
        """Games Download art by itself already asked about, found or not (owner 2026-12-19: one automatic pass when the
        ROMs are found, then Download art by hand). Kept in <data_dir>/cache/art_asked.json, so a game no site has is
        not asked again at every start (ScreenScraper counts every request); a new game is asked once."""
        with self._asked_lock:
            return self._load_asked()

    def _load_asked(self) -> set:
        if self._art_asked_keys is None:
            import json
            try:
                keys = json.loads((self.cfg.data_dir / "cache" / "art_asked.json").read_text(encoding="utf-8"))
                self._art_asked_keys = set(keys) if isinstance(keys, list) else set()
            except (OSError, ValueError):
                self._art_asked_keys = set()
        return self._art_asked_keys

    def _remember_asked(self, keys) -> None:
        """Keep `keys` in art_asked.json. Called on the art job's thread as each answer comes in (ScrapeJob.on_asked) and once
        more when it ends (nothing new by then: no write on the main thread)."""
        import json
        with self._asked_lock:
            asked = self._load_asked()
            if not keys or set(keys) <= asked:
                return
            asked.update(keys)
            text = json.dumps(sorted(asked))
            path = self.cfg.data_dir / "cache" / "art_asked.json"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(text, encoding="utf-8")
                from . import safe_fs
                safe_fs.replace(tmp, path)
            except OSError as exc:
                log.warning("art_asked.json not saved: %s", exc)

    def _forget_asked(self, keys) -> None:
        """Ask again for these games (every kind of asked key): art_asked.json rewritten. Any thread."""
        import json
        from .scraper import PORT_ASKED, SGDB_ASKED, SS_ASKED
        drop = {p + k for k in keys for p in ("", PORT_ASKED, SS_ASKED, SGDB_ASKED)}
        with self._asked_lock:
            asked = self._load_asked()
            if not asked & drop:
                return
            asked -= drop
            path = self.cfg.data_dir / "cache" / "art_asked.json"
            try:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(sorted(asked)), encoding="utf-8")
                from . import safe_fs
                safe_fs.replace(tmp, path)
            except OSError as exc:
                log.warning("art_asked.json not saved: %s", exc)

    def _store_cards_checked(self) -> bool:
        """Saved store / download cards moved aside, once, on a thread, before the first art run (store_cards.py, owner
        2026-12-22); their games are asked again, so they get their box art, and the shelves pick the change up. False while
        that runs."""
        state = getattr(self, "_store_sweep", None)
        if state == "done":
            return True
        if state == "running":
            return False
        if isinstance(state, list):
            self._store_sweep = "done"
            if state:
                self._start_quiet_scan()
                return False                         # (the art run waits for the rescan)
            return True
        from . import store_cards
        if (self.cfg.data_dir / "cache" / store_cards.SWEPT).exists():
            self._store_sweep = "done"
            return True
        from .library import rom_stem
        from .shapes import base_of
        games = [(g.key, base_of(g.system).id, rom_stem(g.path)) for g in self.all_games()
                 if getattr(g, "path", None) is not None and not getattr(g, "uri", "")]
        picked = [own.get("label") for own in (getattr(self.theme, "cart_games", None) or {}).values()
                  if isinstance(own, dict) and own.get("label") not in (None, "text")]
        picked += [self.cfg.data_dir / p.art for p in self.desk or () if p.art]      # (a poster on the wall shows it)
        self._store_sweep = "running"
        data_dir = self.cfg.data_dir

        def work():
            moved = []
            try:
                moved = store_cards.sweep(data_dir, games, picked)
                if moved:
                    self._forget_asked(moved)
            except Exception:
                log.exception("store card check failed")
            self._store_sweep = moved
        threading.Thread(target=work, name="store-cards", daemon=True).start()
        return False

    def _asked_now(self) -> set:
        """A copy of the asked keys (the art job's thread adds to them)."""
        with self._asked_lock:
            return set(self._load_asked())

    def _art_soon(self):
        """A scan just finished: new games get their art right after it, not at the next 20 s try (owner 2026-12-19:
        the scan stays fast, art follows in the background)."""
        if self._auto_art_at is not None:
            self._auto_art_at = min(self._auto_art_at, time.monotonic() + AUTO_ART_AFTER_SCAN)

    def _auto_art(self, now: float):
        """Download art by itself (owner, 2026-12-19, "download a user's labels automatically"): a while after start-up and
        after each rescan, games not looked up yet this run are looked up in the background (only those without art cost
        a request: ScrapeJob skips the rest). Never during a game, a scan or a Download art the user started."""
        if self._auto_art_at is None or now < self._auto_art_at or not getattr(self.cfg, "auto_art", True):
            return
        quiet = self._quiet
        if self.job is not None or self.scanning is not None or self.pending or quiet is not None and not quiet["done"]:
            return
        if self.playing is not None or self.accounts is None or getattr(self.cfg, "dry_run", False):
            return
        if not self._store_cards_checked():
            return
        asked = self._asked_now()
        from .port_origins import is_candidate
        from .scraper import PORT_ASKED, SGDB_ASKED, SS_ASKED
        ss, fan_made = self.accounts.ss_use, bool(self.accounts.sgdb_key)
        # asked again once signed in (ScrapeJob._todo: real scans for box-art games, the second scan for the rest; no request without);
        # a port once more, looked up as the console game it is named after (port_origins.py, owner 2026-12-22)
        # new shelves waiting for an open page to close: their games already
        there = [g for gs in quiet["result"].values() for g in gs] if quiet is not None and quiet["result"] is not None else self.all_games()
        games = [g for g in there
                 if g.key not in self._auto_art_seen and not getattr(g, "uri", "")
                 and (g.key not in asked or (ss and SS_ASKED + g.key not in asked)
                      or (PORT_ASKED + g.key not in asked and is_candidate(g))
                      or (fan_made and g.label is None and SGDB_ASKED + g.key not in asked))]
        self._auto_art_at = now + AUTO_ART_DELAY
        if not games:
            return
        self._auto_art_seen.update(g.key for g in games)
        from .scraper import ScrapeJob
        self.job = ScrapeJob(games, self.cfg.labels_dir, self.accounts, logos=getattr(self.cfg, "logo_labels", True), auto=True,
                             id_only=getattr(self.cfg, "ss_id_only", False), ss_asked=asked)
        self.job.on_asked = self._remember_asked
        self.job.breathe = self._breather(self.job._cancel.is_set, most=10.0)
        self.job.start()

    def rescan_now(self):
        """START > Rescan games: scan on a thread while a progress bar shows (scan_look.py);
        buttons wait until it's done."""
        if self.scanning is not None:
            return
        progress = self.scanning = ScanProgress()
        roms, labels = self.cfg.roms_dir, self.cfg.labels_dir
        sources, systems = self.sources, self.scan_systems

        def work():
            try:
                began = time.monotonic()
                progress.result = scan(roms, labels, progress=progress.update, sources=sources, systems=systems)
                self._scan_report(progress.result, time.monotonic() - began)
            except Exception:   # never leave the bar up forever
                log.exception("rescan failed")
            progress.finished_at = time.monotonic()
            progress.finished = True
        threading.Thread(target=work, name="rescan", daemon=True).start()

    def _finish_scan(self, now: float):
        progress = self.scanning
        if progress is None or not progress.ready(now):
            return
        self.scanning = None
        if progress.result is None:
            self.notify(f"Rescan failed (see {_log_name()})", 4)
            return
        from . import gone
        if gone.keep_old(self.library, progress.result, self.cfg.roms_dir) and not gone._lists(self.cfg.roms_dir):
            self.notify("Can't read the games card right now: your shelves stay as they are", 5)
            return                                  # (a folder that lists and holds no game: asked for by hand, so it is believed)
        self.library = progress.result
        library_cache.save(library_cache.path_for(self.cfg.data_dir), self.library,
                           self.cfg.roms_dir, self.cfg.labels_dir)
        self._quiet = None   # this scan is newer than a background one still running
        self._library_changed()
        self.notify(f"Found {sum(len(v) for v in self.library.values())} games")
        self._art_soon()
        if self.build == "android":
            from .android import first_run
            first_run.after_scan(self)      # only after Look again / a new ROM folder

    def start_wizard(self, guid=None):
        self.wizard = Wizard()
        self.wizard.guid = guid

    def playing_now(self) -> bool:
        """PC: an emulator game of ours runs."""
        p = getattr(self, "playing", None)
        return p is not None and p.ended is None

    def forget_button_map(self):
        """PC: back to SDL's standard pad layout (Controllers > Use standard layout)."""
        self.state.joy_map = {}
        self.input.joy_map = {}
        if self.pads is not None:
            self.pads.forget()
        self.state.save()
        self.notify("Standard controller layout")

    def start_trigger_setup(self):
        """Ask only for L2 and R2 (they jump letters on the shelf), keeping the other buttons."""
        self.wizard = Wizard(only=("l2", "r2"), base=self.state.joy_map)

    def reboot(self):
        # 2026-11-22 (owner-approved): Knulli's own reboot writes /boot/restart.flag, so a plugged-in
        # SP restarts instead of stopping at the charging screen (plain reboot / shutdown skip it).
        # Only a handheld profile restarts at all: a PC build never restarts the computer.
        from .profiles import PROFILES
        if not getattr(PROFILES.get(self.cfg.profile), "device", False):
            self.notify("Restart is for the handheld only")
            return
        self._system(["knulli-shutdown", "-r"], self.cfg.reboot_command, "/tmp/restart.please",
                     "Restarting")

    def power_off(self):
        # 2026-11-22: only a handheld profile powers off; a PC build never shuts the computer down
        # (the PC Quit menu only offers "Quit CartShelf", this is the second line of defence)
        from .profiles import PROFILES
        if not getattr(PROFILES.get(self.cfg.profile), "device", False):
            self.notify("Power off is for the handheld only")
            return
        self._system(self.cfg.poweroff_command, ["shutdown", "-h", "now"], "/tmp/shutdown.please",
                     "Powering off")

    _off_page = None      # turning off: the page for after the window closed (power_look.prepare)

    def _system(self, cmd, backup, flag, doing):
        """Power off / restart. 2026-11-20: on the device Power off seemed to do nothing,
        three times. The log showed Knulli's shutdown had started (settings saved, sound
        gone) but CartShelf stayed on screen and the handheld never went off. Knulli's
        own menu closes itself once it has asked for the shutdown; CartShelf now does
        the same. Each try is logged, Knulli's shutdown command is the backup, a failure
        says so on screen, and Knulli's flag file (what its menu writes) tells the boot
        script not to bring Knulli's menu back while the handheld goes down (it does
        after a minute if the handheld is somehow still on).
        2026-12-05 (owner, "Yes, check + harden"): CartShelf's own background writers end first (labels, art preparation,
        storage count, badge downloads, job threads; 2 s in all, power_safe.py), then the state, then the card flush: sync and
        an fsync on the card, which makes fuse-exfat write the card's metadata (Knulli's halt ends with a forced umount that can
        abort it; power_safe.flush_card), then the command. Power off stays plain `poweroff`: knulli-shutdown -s forces the
        power off after 20 s, with no umount at all."""
        if self.cfg.dry_run:
            self.state.save()
            self.notify("Dry run: " + " ".join(cmd))
            return
        log.info("%s: %s", doing, cmd)
        from . import power_look, power_safe
        power_safe.step("asked: " + doing)

        def work() -> bool:                 # on a thread, the page's ring turning meanwhile (power_look.py)
            power_safe.stop_writers(self)
            power_safe.step("writers ended")
            self.state.save()
            try:
                Path(flag).touch()
            except OSError as exc:
                log.warning("%s not written: %s", flag, exc)
            power_safe.step("state saved")
            power_safe.flush_card(getattr(self.state, "path", None))   # (state.json, on the card)
            power_safe.step("card flushed")
            for c in (cmd, backup):
                try:
                    code = subprocess.call(c)
                except OSError as exc:
                    log.warning("%s failed: %s", c, exc)
                    continue
                log.info("%s exit code %s", c, code)
                power_safe.step("command returned")
                if code == 0:
                    return True
            return False
        if power_look.run(self, doing, work):
            self._off_page = power_look.prepare(self, doing, flag)   # (put up again once the window has closed: App.run)
            self.running = False     # out of the way, like Knulli's own menu
            return
        log.warning("%s didn't happen", doing)
        try:
            Path(flag).unlink()
        except OSError:
            pass
        power_safe.reopen(self)          # CartShelf goes on: the pictures load again
        self.notify(f"{doing} didn't work: see {_log_name()}", 5)

    def quit(self):
        self.running = False

    def open_studio(self, back=None):
        """`back`: the menu page it was opened from: B there comes back to it (owner, 2026-11-25)."""
        self.studio_back = None
        if not self.kiosk.allows("cart_studio"):
            return
        game = self.game
        if game is None or self.fx.active(self.t):
            return
        from .studio import Studio
        self.studio, self.studio_back = Studio(self, game), back
        self.sounds.play("open")

    def _console_here(self) -> str:
        shelf = self.shelves[self.home_i] if 0 <= self.home_i < len(self.shelves) else None
        return getattr(getattr(shelf, "system", None), "id", "")

    def console_colours_here(self) -> bool:
        """Y on the Systems page opens the Console Editor for the console in view."""
        from . import console_editor
        return self.kiosk.allows("cart_studio") and console_editor.offered(self._console_here())

    def open_console_editor(self, sid: str | None = None):
        """Y on the Systems page (owner's #27), or Look > Theme > Cart & console colours: the console's colours (console_editor.py)."""
        if not self.kiosk.allows("cart_studio"):
            return
        from . import console_editor
        if sid is None:
            sid = self._console_here()
        if not console_editor.offered(sid):
            self.notify("No console colours here")
            return
        self.menu = None
        self.studio = console_editor.ConsoleEditor(self, sid)
        self.sounds.play("open")

    def _handheld(self) -> bool:
        """The handheld's build ("lite"), known from the profile before self.build is set."""
        return profiles.PROFILES.get(getattr(self.cfg, "profile", ""), profiles.DESKTOP_DEV).build == "lite"

    def open_desk_editor(self):
        """Theme > Desk stickers (2026-11-22): the menu closes and the desk editor takes over."""
        self.menu = None
        self.stop_video()
        self._new_desk_editor()
        self.sounds.play("open")

    def _new_desk_editor(self):
        if self._android():                 # upright: its own places (android/desk_touch.py)
            from .android import desk_touch
            self.desk_editor = desk_touch.editor(self)
        else:
            from . import desk_look, own_stickers
            self.desk_editor = desk.Editor(self.desk, posters=self.poster_keys(), own=own_stickers.names(),   # (the folder read now: new files show)
                                           rotating=self.build != "lite", styles=True,   # (posters' styles, owner 12-21)
                                           outline=desk_look.outline,       # (never on top of each other, owner 12-21)
                                           window=self.theme.scene == "wall")          # (the window light: the house wall only)
            from . import poster_pick
            self.desk_editor.fits_style = lambda p, shape: poster_pick.placed_fits(self, p, shape)   # (X skips styles it can't fill)

    def poster_keys(self):
        """The games the Desk Editor's poster picker offers (those with art of their own; the handheld too since owner 12-21)."""
        from . import poster_look
        return list(poster_look.STATE["source"].order)

    def close_desk_editor(self):
        editor, self.desk_editor = self.desk_editor, None
        if editor is None:
            return
        self._keep_desk(editor)
        self.sounds.play("close")

    def _keep_desk(self, editor):
        if getattr(editor, "held", False) and hasattr(editor, "settle"):
            editor.settle()                     # carried over another one when the editor closed: back where it was lifted
        if editor.changed:
            if editor.field is not None:
                self.desk_upright = editor.placements
            elif editor.posters is None:                       # an editor without posters: the ones up stay
                from .poster import is_poster
                self.desk = editor.placements + [p for p in self.desk if is_poster(p.sticker)]
            else:
                self.desk = editor.placements
            desk.save(desk.path_for(self.cfg.data_dir), self.desk, self.desk_upright if editor.field is not None else None)
            if self.cfg.data_dir:
                from . import poster_pick
                poster_pick.tidy(self.cfg.data_dir, self.desk)       # pictures no poster uses any more
            self.renderer.reset_theme()     # the desk picture is cached with its stickers

    def close_studio(self, back: bool = False):
        """`back`: to the page it was opened from, if it was from one."""
        page, self.studio_back = getattr(self, "studio_back", None), None
        if getattr(self.studio, "search", None) is not None:
            from . import label_search
            label_search.leave(self)
        if back and page is not None and self.studio is not None:
            self.menu = page.load()
        if self.studio and self.studio.game is not None:            # (the Console Editor has none)
            art = self.renderer.art
            self.studio.untry()                                     # (a colour only looked at goes)
            art.forget(self.studio.game.key)
            if hasattr(art, "build_now") and self.studio.game is self.game:
                art.build_now(self.game)     # built anew now, as each edit in the editor did: not a blank stand-in on the shelf's first frame (2026-12-02)
        self.studio = None
        self.renderer._backdrop = None

    # -- Text size (PC, owner's pick b, 2026-11-25) --------------------------------------

    def text_percent(self) -> int:
        """The Text size in use: the PC's saved 80-140 %, the handheld's nearest step (Look > Text size, 90-120 %; owner
        2026-12-18), Android 100 (the letters as drawn)."""
        from .menus import TEXT_SIZES, handheld_text_size
        if self.build == "pc":
            return max(TEXT_SIZES[0], min(TEXT_SIZES[1], int(round((self.cfg.text_size or 100) / 10) * 10)))
        if self.build == "lite":
            return handheld_text_size(self.cfg.text_size)
        return 100

    def set_text_size(self, percent) -> None:
        """Text size (PC: Display & Sound; handheld: Look): the letters of every page, saved; what was drawn with the old
        size is let go."""
        from . import art, menu_look
        from .menus import TEXT_SIZES, handheld_text_size
        percent = (handheld_text_size(percent) if self.build == "lite"
                   else max(TEXT_SIZES[0], min(TEXT_SIZES[1], int(round((percent or 100) / 10) * 10))))
        save_setting(self.cfg, "text_size", percent)
        art.set_text_scale(percent)
        menu_look._cache.clear()
        r = self.renderer
        r._caps_cache = {}
        r.__dict__.pop("_toast_cache", None)
        self._still = None

    # -- night light (2026-11-20) -----------------------------------------------------

    def adjust_warmth(self, d: int) -> None:
        """Night light, like slot's blue-light slider (slot: SELECT + Left / Right; the owner
        chose MENU + Left / Right). Saved a second after the last change, so holding the
        button doesn't write config.json fourteen times a second."""
        value = max(0, min(100, self.cfg.warmth + d))
        self.cfg.warmth = value
        self.level_popup = ("warmth", value, time.monotonic())
        self._warmth_save = time.monotonic()
        self.sounds.play("change")

    _tint_due = None      # the night light's colour the canvas hasn't got yet: _present puts it on (night_light.py)
    _tint_own = None      # ... and the one the last drawn canvas has in it
    WARMTH_MAX = (0.0, 0.15, 0.35)   # at 100%: green and blue turned down this much

    def warmth_tint(self):
        """The colour to multiply the screen by for the night light, or None when it's off."""
        w = max(0, min(100, self.cfg.warmth)) / 100
        if w <= 0:
            return None
        return tuple(int(255 * (1 - k * w)) for k in self.WARMTH_MAX)

    DIAGNOSTICS_SH = Path("/userdata/roms/ports/CartShelf Diagnostics.sh")
    OLD_DIAGNOSTICS_SH = Path("/userdata/roms/ports/RetroShelf Diagnostics.sh")  # OLD-NAME: a card from before the rename

    def run_selftest(self, reply=None) -> str | None:
        """The settings self-test (owner, 2026-11-21; cartshelf/selftest.py) as its own off-screen
        process on a copy of the settings, so this CartShelf and the user's files stay as they are.
        Shows how far it is (B stops it) and what it found as a menu page; `reply` (the remote command) gets the summary line too."""
        import os
        import shutil
        import tempfile
        from . import menus, selftest
        self.state.save()
        env = dict(os.environ, CARTSHELF_PROFILE=self.cfg.profile, SDL_VIDEODRIVER="dummy",
                   SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
        log_path = self.cfg.data_dir / "selftest.log"
        files = None
        try:
            files = Path(tempfile.mkdtemp(prefix="retroshelf-selftest-"))  # RENAME-STEP2
            env[selftest.STOP_FILE], env[selftest.COUNT_FILE] = str(files / "stop"), str(files / "count")
            with open(log_path, "w", encoding="utf-8") as f:
                code = self._follow_selftest(subprocess.Popen(selftest.command(self.cfg), env=env, stdout=f, stderr=subprocess.STDOUT), files)
            log.info("settings self-test exit code %s", code)
        except OSError as exc:
            log.warning("settings self-test not run: %s", exc)
        finally:
            if files is not None:
                shutil.rmtree(files, ignore_errors=True)
            pygame.event.clear()
            self._settle_input("after the self-test")
            self.renderer._backdrop = None
            self._launched = True   # this frame's time was the self-test: perf.log skips it
        summary, lines = selftest.read_report(self.cfg.data_dir)
        page = menus.selftest_result(self, summary, lines)
        page.parent = self.menu
        self.menu = page.load()
        return summary

    def _follow_selftest(self, run, files: Path, wait: float = 900.0, kill: float = 20.0):
        """Until the self-test ends: what it has tried so far, how long it has been going; B asks it to stop."""
        start, shown, stopping = time.monotonic(), None, None
        while True:
            code = run.poll()
            if code is not None:
                return code
            now = time.monotonic()
            for event in rest.take_events():
                if event.type == pygame.QUIT:
                    self.running, stopping = False, stopping or now
                elif "b" in self.input.actions(event, now):
                    stopping = stopping or now
            if stopping is not None and not (files / "stop").exists():
                (files / "stop").touch()
            if now - start > wait or stopping is not None and now - stopping > kill:
                run.kill()
                log.warning("settings self-test ended after %.0f s", now - start)
                return run.wait()
            try:
                n = int((files / "count").read_text(encoding="ascii"))
            except (OSError, ValueError):
                n = 0
            state = (n, int(now - start), stopping is not None)
            if state != shown:
                shown = state
                self._tint_due = None
                self.canvas.fill((16, 16, 22))
                self.renderer._centered(self.canvas, "Stopping..." if state[2] else "Running the settings self-test...", 30, 190, (240, 240, 240))
                self.renderer._centered(self.canvas, f"{n} settings checked, {state[1]} s so far", 20, 238, (190, 190, 196))
                self.renderer._centered(self.canvas, "Your settings stay as they are. B: stop", 20, 270, (190, 190, 196))
                self.present()
            time.sleep(0.05)

    def run_diagnostics(self):
        """Run the diagnostics from the menu (owner's request, 2026-11-19), the way a game
        is run: CartShelf lets go of the screen, the report is written, CartShelf comes
        back. On the device: the same script as Ports > CartShelf Diagnostics (system  [RENAME-STEP2]
        details + python checks + logs). On a PC: the python checks only, into
        <data_dir>/diagnostics.txt. CARTSHELF_PARENT tells the report which CartShelf
        started it, so it isn't counted as a second copy running."""
        import os
        import sys
        from .config import PROJECT_ROOT
        self.state.save()
        self.perf.flush()   # so this session is in the report's perf.log section
        out = self.cfg.data_dir / "diagnostics.txt"
        env = launcher.game_env()
        env["CARTSHELF_PARENT"] = str(os.getpid())
        env["CARTSHELF_NO_SELFTEST"] = "1"   # the menu has its own settings self-test item
        self._tint_due = None
        self.canvas.fill((16, 16, 22))
        self.renderer._centered(self.canvas, "Running diagnostics...", 30, 200, (240, 240, 240))
        self.renderer._centered(self.canvas, "About a minute. Please don't press any buttons.", 20, 246,
                                (190, 190, 196))
        self.present()
        self.cpu_boost.drop()
        from .gpu_carts import GPU
        GPU.lost()
        pygame.display.quit()
        if self.levels:
            self.levels.paused = True
        self.sounds.suspend()
        self.renderer.art.paused = True
        ok = True
        try:
            script = next((s for s in (self.DIAGNOSTICS_SH, self.OLD_DIAGNOSTICS_SH) if s.is_file()), None)
            if script is not None:
                code = subprocess.call(["/bin/bash", str(script)], env=env)
            else:
                with open(out, "w", encoding="utf-8") as f:
                    code = subprocess.call([sys.executable, "-m", "cartshelf.diagnostics"],
                                           cwd=str(PROJECT_ROOT), env=env, stdout=f, stderr=subprocess.STDOUT)
            ok = code in (0, 1)   # 1 = the report found a failure; it was still written
            log.info("diagnostics exit code %s", code)
        except OSError as exc:
            ok = False
            log.warning("diagnostics not run: %s", exc)
        finally:
            self.renderer.art.paused = False
            self.sounds.resume()
            if self.levels:
                self.levels.paused = False
            fb_layout.before_display(on_device())   # a game killed mid-flip leaves fb0 panned / resized (SP 4, 2026-12-19)
            pygame.display.init()
            self._open_display()
            self.input.open_joysticks()
            pygame.event.clear()
            self._settle_input("after the diagnostics")
            self.renderer._backdrop = None
            self._launched = True   # this frame's time was the diagnostics: perf.log skips it
        self.notify("Diagnostics saved: system/retroshelf/diagnostics.txt" if ok  # RENAME-STEP2
                    else f"Diagnostics could not run (see {_log_name()})", 5)

    def open_retroarch(self):
        """START > Game Settings > RetroArch menu (retroarch_menu.py): RetroArch on its own menu, no game; CartShelf lets go of the
        screen as for a game ("Stay open") and comes back when RetroArch quits, on the page it was opened from (the row keeps the
        menu open: SP 4 2026-12-18 landed on the shelf)."""
        from . import retroarch_menu
        exe = retroarch_menu.program()
        if self.cfg.dry_run or not self.device.live:
            self.notify("Dry run: " + " ".join(retroarch_menu.command(exe or "retroarch", append=None)), 3.5)
            return
        if exe is None:
            self.notify("RetroArch isn't installed on this device", 4)
            return
        self.state.save()
        self._tint_due = None
        self.canvas.fill((16, 16, 22))
        self.renderer._centered(self.canvas, "Opening RetroArch...", 30, 200, (240, 240, 240))
        self.renderer._centered(self.canvas, "Quit RetroArch saves your changes and brings you back.", 20, 246, (190, 190, 196))
        self.present()
        self.cpu_boost.for_game()
        from . import sound_guard
        sound_guard.before_game()
        from .gpu_carts import GPU
        GPU.lost()
        pygame.display.quit()
        if self.levels:
            self.levels.paused = True
        self.sounds.suspend()
        self.renderer.art.paused = True
        self.game_running = True              # remote commands, update checks and drops wait, as for a game
        self._foreign_hold()
        before = retroarch_menu.saved_line()   # Knulli's config_save_on_exit line, put back after the save on quit
        try:
            from types import SimpleNamespace
            from . import gamelog                 # RetroArch's own menu gets a log too (gamelog.py)
            ok, message = launcher.run(gamelog.wrap(self.cfg, SimpleNamespace(title="RetroArch menu", system=None, path=""),
                                                    retroarch_menu.command(exe)))
        finally:
            retroarch_menu.restore(before)
            self.cpu_boost.game_over()
            self.game_running = False
            self.renderer.art.paused = False
            self.sounds.resume()
            if self.levels:
                self.levels.paused = False
            fb_layout.before_display(on_device())   # a game killed mid-flip leaves fb0 panned / resized (SP 4, 2026-12-19)
            pygame.display.init()
            self._open_display()
            self.input.open_joysticks()
            self.input.reset()
            pygame.event.clear()
            self._settle_input("after RetroArch")
            self.renderer._backdrop = None
            self._launched = True   # this frame's time was RetroArch's: perf.log skips it
        if not ok:
            log.info("RetroArch menu: %s", message)
            self.notify(f"RetroArch: {message}", 5)

    # -- wizard -------------------------------------------------------------

    def wizard_event(self, event, now: float):
        wz = self.wizard
        if event.type == pygame.KEYDOWN:
            self.wizard = None
            self.notify("Button setup cancelled")
            return
        from . import wizard_hold
        for sig, pressed in self.input.raw(event):
            pressed = wizard_hold.press(self, wz, event, sig, pressed, now)   # START: taken when let go; held 2 s it cancels
            if not pressed or now < wz.ignore_until or sig in wz.map:
                continue
            if self.pads is not None:                  # PC: from one controller only
                pad = self.input.ids.get(getattr(event, "instance_id", None))
                if pad is None or (wz.guid is not None and pad[0] != wz.guid):
                    continue
                wz.guid = pad[0]
            wz.map[sig] = wz.steps[wz.step][0]
            wz.last_set = (wz.steps[wz.step][0], time.monotonic())   # its symbol flashes green (button_symbols.py)
            self._wizard_next(now)
            break

    def _wizard_next(self, now: float):
        wz = self.wizard
        wz.step += 1
        wz.ignore_until = now + 0.25
        wz.deadline = now + Wizard.SKIP_AFTER
        if wz.step >= len(wz.steps):
            if self.pads is not None:
                if wz.guid is not None and wz.map:
                    from .pc import pads as pads_mod
                    self.pads.put(wz.guid, pads_mod.name_of(self, wz.guid), wz.map)
                self.input.reset()
            else:
                self.state.joy_map = wz.map
                self.state.xy_right = True
                self.input.joy_map = dict(wz.map)
                self.state.save()
            self.wizard = None
            self.notify("Buttons saved")

    # -- loop ---------------------------------------------------------------

    def entry_key(self, event):
        """A real keyboard typing into the on-screen keyboard."""
        if self.input.tv and event.key == K_SELECT:
            if self.input.last_device == "keyboard":     # letters were typed: its Enter
                self.entry.finish(True)
            else:                                        # the remote's OK: the key it is on, when it is let go (step)
                self.input.actions(event, time.monotonic())
        elif event.key == pygame.K_RETURN:
            self.entry.finish(True)
        elif event.key == pygame.K_ESCAPE:
            self.entry.finish(False)
        elif event.key == pygame.K_AC_BACK and getattr(self.input, "remote", False):
            self.entry.finish(False)      # Android: the phone's or the TV remote's Back = Cancel (it did nothing)
        elif event.key == pygame.K_BACKSPACE:
            self.entry.value = self.entry.value[:-1]
        elif event.key == pygame.K_v and event.mod & pygame.KMOD_CTRL:
            pasted = clipboard_text()
            self.entry.type_text(pasted.strip())
            if pasted:
                self.notify(f"Pasted {len(pasted.strip())} characters")
        elif event.key in (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT):
            self.entry.action({pygame.K_UP: "up", pygame.K_DOWN: "down",
                               pygame.K_LEFT: "left", pygame.K_RIGHT: "right"}[event.key])
            if self.input.tv:
                self.input.last_device = "remote"
        elif event.unicode:
            self.entry.type_text(event.unicode)
            if self.input.tv:
                self.input.last_device = "keyboard"
        self._entry_closed()

    WARM_QUIET = 0.3     # s since the last press before a warm-up piece may run (a piece is tens to hundreds of ms on the SP)

    def _warm_tick(self) -> None:
        """After any start with a screen (P1): one of the warm-up's other pieces (Renderer.warm_up `later`) on a still frame: the
        picture gone, the first frame drawn, nothing moving (the start-up logo neither), no loading screen, no press in the last
        WARM_QUIET s. Never while a game runs (this loop is stopped then).
        A handed-over game's RetroAchievements refresh (_awards_due) starts first, at the first frame with the picture gone and
        nothing moving (the eject over)."""
        if (not self._warm_later and not self._awards_due) or self._held is not None or self.animating or self.loading:
            return
        if self._awards_due:
            self._awards_due = False
            self._fetch_awards()
            return
        if not self._warm_later or not self._renders:   # P3 C: never before the first frame (a cold start has no picture held)
            return
        saver = getattr(self, "saver", None)
        if saver is not None and saver.clock() - saver.last_input < self.WARM_QUIET:
            return
        self._warm_piece()

    def _warm_piece(self) -> None:
        job = self._warm_later.pop(0)
        try:
            job()
        except Exception:  # noqa: BLE001 - a head start must never stop CartShelf
            log.exception("warm-up piece failed")

    def _levels_to_menu(self) -> None:
        """A volume / brightness key pressed while Display & Sound is open: its row shows the new level (RG35XX SP test
        2026-12-15: the keys changed it, the row kept the old one). Only the row's value: nothing is set again."""
        levels = self.levels
        latest = getattr(levels, "latest", None) if levels is not None else None
        if latest is None or latest is getattr(self, "_levels_seen", None):
            return
        self._levels_seen = latest
        if self.menu is None:
            return
        label = {"volume": "Volume", "brightness": "Brightness"}.get(latest[0])
        for item in self.menu.items:
            if item.label == label and item.kind == "slider" and item.value != latest[1]:
                item.value = latest[1]
                if getattr(self, "redraw", None) is not None:
                    self.redraw.force("level row")

    def _network_to_menu(self, now: float) -> None:
        """The Network row is on the screen: it follows the connection (owner, 2026-12-18: "not connected until it reconnects")."""
        for item in self.menu.items if self.menu is not None else ():
            follow = getattr(item, "follow", None)
            if follow is not None and follow(now) and getattr(self, "redraw", None) is not None:
                self.redraw.force("network row")

    def update(self, dt: float, now: float):
        dt = min(dt, 0.1)  # a game just ran for minutes: don't skip animations
        self.t += dt
        self._look_for_foreign(now)
        self.at_rest = rest.resting(self, now) or self.foreign_game is not None   # (a plain value: its change draws once, redraw.py)
        self._rest_sound(self.at_rest)
        if self.preload is not None:
            self.preload.tick(now, not self.animating)
        if self._prep_at is not None and time.monotonic() >= self._prep_at and (self.preload is None or self.preload.ended):
            self._prep_at = None
            self.renderer.art.start_prep(self._prep_order())
        self._warm_tick()
        self._levels_to_menu()
        self._network_to_menu(now)
        if self.loading:
            self._loading_tick()
        seal_stamp.tick(self)
        if self.playing is not None:
            self._playing_tick()
        if self.android_watch is not None:
            from .android import launch_watch
            launch_watch.tick(self)
        if self.fresh_wait is not None:
            from .android import fresh
            fresh.tick(self)
        if self.exit_key is not None:
            from .android import exit_show
            exit_show.tick(self)
        if self.pending and self.t >= self.pending[1]:
            game = self.pending[0]
            self.pending = None
            self.launch(game)
            if (self.cfg.animations and self.android_game is None and self.playing is None and self._held is None    # (_held: it starts it)
                    and not self.gone.just_left(game)):
                kind = anim.kind_of(game.system.media)
                self.fx.add("eject", self.t, anim.EJECT[kind], key=game.key)
        self.fx.prune(self.t)
        self.saver.update(busy=bool(self.pending or self.loading or self.scanning is not None or self.entry
                                    or self.wizard or self.search or self._spin or self.fx.active(self.t)
                                    or self.switcher is not None or self.wifi_page is not None
                                    or getattr(self, "game_running", False) or self.playing is not None or self._bg is not None
                                    or self.back is not None and self.back.on
                                    or getattr(self, "port_store", None) is not None and self.port_store.busy))
        if self.saver.active and (self.menu is not None or getattr(self, "page", None) is not None):
            self._idle_closes_menu()
        lamp.tick(self)
        if self.idle_light is not None and self.idle_light.rise:
            self.idle_light.tick(time.monotonic())
        if getattr(self, "port_store", None) is not None:
            from . import port_store_ui
            port_store_ui.tick(self)
        if getattr(self, "_update_check", None) is not None:
            from . import update_check
            update_check.tick(self)               # the start-up update check: its pop-up, the download, the restart
        if self.menu is not None and getattr(self.menu, "ra_page", False):
            from . import ra_menus
            ra_menus.poll(self, self.menu)
        if self.menu is not None and getattr(self.menu, "ml_page", False):
            from . import moonlight_menus
            moonlight_menus.poll(self, self.menu)
        self._held_select(now)
        self._spin_step()
        self._kiosk_tick()
        self._lock_tick()
        if self.wifi_page is not None:
            from .android import wifi_look
            wifi_look.tick(self)
        self._start_tick(dt)
        self._r_tick()
        self.check_remote_launch(now)
        self.remote_cmd.check(self, now)
        if self.t > 5.0:                          # (not during start-up)
            from . import drop_sort
            drop_sort.tick(self, now)             # the drop folder over File sharing (drop_sort.py; the handheld only)
        if self.menu is not None and getattr(self.menu, "files", None) is not None:
            from . import port_files
            port_files.tick(self)
        self._update_video(now)
        if self.ffmpeg_line is not None:
            self.ffmpeg_line.tick(self)
        if self.page is not None and self.page.get("update") is not None:     # hold to confirm (trash_pages.py)
            page = self.page
            if page["update"](now):
                page["version"] += 1
        # (the selected disc used to spin slowly here; the owner asked for it to stay still,
        # 2026-11-19. Discs still roll while moving and spin on insert / eject.)
        self._poll_background()
        if safe_fs.tell_once():            # the theme, the state or the desk stickers couldn't be saved
            self.notify(safe_fs.SAVE_FAILED, 5)
        if safe_fs.SAYS and self.toast is None:
            self.notify(safe_fs.SAYS.pop(0), 8)
        if self.wizard:
            wz = self.wizard
            from . import wizard_hold
            if wizard_hold.too_long(wz, now):          # START held 2 s: setup left, the old buttons kept (wizard_hold.py)
                wizard_hold.leave(self)
            elif wz.held is None and wz.steps[wz.step][2] and now >= wz.deadline:
                self._wizard_next(now)
        k = min(1.0, dt * 14) if self.cfg.animations else 1.0      # Animations Off: the carousels are where they go at once
        target = float(self.index)
        self.cam += (target - self.cam) * k
        if abs(target - self.cam) < 0.002:
            self.cam = target
        if (self.cam == target and not self.fx.active(self.t) and not self.menu and not self._between_presses()
                and rest.prefetch_allowed(self, now)):    # (a minute after the last press it stops: rest.py)
            self.renderer.prefetch(self)   # nothing moving: ready the next carts (labels
            #                                load on a background thread: art.LabelLoader)
        elif self.cam != target and not self.menu:
            self.renderer.look_ahead(self)
        self.home_cam += (self.home_i - self.home_cam) * k
        if abs(self.home_i - self.home_cam) < 0.002:
            self.home_cam = float(self.home_i)
        self.shelf_t = min(1.0, self.shelf_t + dt / 0.28) if self.cfg.animations else 1.0
        if self._warmth_save and time.monotonic() - self._warmth_save > 1.0:
            self._warmth_save = None
            save_setting(self.cfg, "warmth", self.cfg.warmth)
        if self.toast and now > self.toast[1]:
            self.toast = None

    @property
    def animating(self) -> bool:
        return self.carts_moving or self._small_motion

    @property
    def carts_moving(self) -> bool:
        """Animating in a way that may draw the carts coarser (art.DRAFT): not for a small motion on a resting shelf."""
        return (sort_shuffle.moving(self) is not None
                or (self.studio is not None and self.studio.busy)
                or self.cam != float(self.index) or self.home_cam != float(self.home_i)
                or self.shelf_t < 1.0 or self.toast is not None or self.wizard is not None
                or self.fx.active(self.t) or self.pending is not None      # (the keyboard: redraw.caret_on, 2026-12-18)
                or self.scanning is not None or self._spin is not None
                or (self.page is not None and self.page.get("update") is not None and self.input.is_down("a"))
                or self.start_hold.down or self.switcher is not None or self.filter_pick is not None
                or getattr(self.renderer, "slot_moving", False)   # the bar's opening sliding
                or getattr(self.renderer, "hints_moving", False))  # the hints opening above the bar

    INPUT_GAP_S = 3.0             # a frame later than this (slowest idle frame: 0.5 s) = a sleep / game / stall: input settled anew
    IDLE_STILL_S = rest.REST_S    # (30 s) idle heat (2026-12-08, SP 1 at ~61 C on the menu): after this long without a press the bob rests,
    #                        a video snap stops and a still screen drops to IDLE_FPS; the next press brings all of it back

    def long_idle(self) -> bool:
        """No real press for IDLE_STILL_S. Not the screensaver's last_input: Saver.update resets that on every frame while
        anything counts as busy (a loading / ended card, a background job, ...), which kept SP 1 at 15 fps and ~70 % CPU after
        3 min without a press (2026-12-08). Anything that moves is drawn at full rate anyway (_frame_rate's `moving`)."""
        return time.monotonic() - getattr(self, "last_press", time.monotonic()) >= self.IDLE_STILL_S

    @property
    def idle_motion(self) -> bool:
        """The selected cart bobs: keep a modest frame rate. A selected disc rests still. After IDLE_STILL_S without a press
        the cart rests too (idle heat), until the next press."""
        game = self.game
        from . import poster_pick
        return (self.cfg.animations and self.mode == "shelf" and not self.menu and not self.entry
                and not self.search                              # (the L1 search covers the shelf: SP 5 2026-12-18, 65 %)
                and not poster_pick.covers(self)                 # (the poster picker's panel covers it too: SP 5 g1)
                and not getattr(self, "at_rest", False)          # resting (rest.py): the cart settles
                and not (game and anim.kind_of(game.system.media) == "disc")   # dvd / gcdisc too
                and not self.long_idle())

    def _tell_loop(self) -> None:
        """After a game the start loop waits for our first frame (cartshelf-loop.sh, at most FIRST_FRAME_S): told once, at the first
        frame or before a game runs inside CartShelf, whichever comes first, so the loop never waits through a game."""
        waits = getattr(self, "_loop_waits", None)
        if waits is not None:
            self._loop_waits = None
            from . import handoff
            handoff.shown(self.cfg, waits)

    def render(self):
        if lamp.still(self):
            return
        self._renders += 1
        if self._renders == 1:
            from . import handoff
            self._first_frame.set()                 # the start's quiet rescan may begin (QUIET_AFTER_S later)
            self._tell_loop()                       # the start loop stops waiting (cartshelf-loop.sh FIRST_FRAME_S)
            self._imports = _start_imports()        # what START_FRAMES' chores need, loaded on a thread meanwhile
            if self._after:
                handoff.first_frame(self, self._after)
            else:
                self._crash_note()                  # CartShelf's own crash last time (main.py _fault_log wrote its report)
            steps = getattr(self, "_steps", None)
            if steps is not None:
                steps.mark("first frame")
                try:
                    self._render_frame()
                finally:
                    log.info("start-up steps: %s", steps.line())
                return
        self._render_frame()

    def _tidy_logs(self):
        from . import gamelog
        gamelog.tidy_later(self.cfg)

    def _render_frame(self):
        held = getattr(self, "_held", None)
        if held is not None:                      # after a game: the picture it left stays over this frame until it is ready
            standins = self.renderer.art.standins
            try:
                self._render_live()
            finally:
                from . import handoff
                handoff.over(self, self.renderer.art.standins - standins)
            return
        self._render_live()

    def _render_live(self):
        if self._renders == wall_scene.START_FRAMES:   # the start-up wall is drawn: its blurs are kept, no more disk for them
            wall_scene.start_done(background=True)
            from . import self_update, port_store_ui
            self._start_chores = self_update.chores(self) + [lambda: port_store_ui.after_start(self), self._tidy_logs]
            # (one a frame, below; SP 4 2026-12-19: all in one frame was 200-230 ms) this version starts here: the update's ok
            # mark, the fail screens (handheld); the private port store's quiet look for the UPDATE badge (key saved, 6 h)
        chores = getattr(self, "_start_chores", None)
        imports = getattr(self, "_imports", None)
        if chores and imports is not None and imports.is_alive() and self._renders < self.IMPORTS_WAIT_FRAMES:
            chores = None                           # their modules are still loading on the thread: not on this frame (round 3)
        if chores:
            try:
                chores.pop(0)()
            except Exception as exc:  # noqa: BLE001 - never in the way of the app
                log.warning("start-up chore failed: %s", exc)
        job = getattr(self, "_fail_job", None)
        if job is not None and job.step():         # the fail screens, when an install changed them: one drawn a frame, then a thread
            self._fail_job = None
        from . import poster_look, window_light
        wall = self.theme.scene == "wall"
        if wall != getattr(self, "_wall_was", None):              # the window light belongs to the house wall (window_light.follow)
            window_light.follow(self, wall, start=getattr(self, "_wall_was", None) is None)
            self._wall_was = wall
        poster_look.set_state(scene=self.theme.scene, on=True, data_dir=self.cfg.data_dir)   # posters: plain on a wall, pinned on a desk (handheld too, 12-21)
        if self.poster_pick is not None:                          # a poster's art fetch done: its styles grow (poster_pick.py)
            from . import poster_pick
            poster_pick.poll(self)
        if self.studio is not None and self.studio.game is not None:      # the Label page's search for more (label_search.py)
            from . import label_search
            label_search.follow(self)
        page = getattr(self, "page", None)
        prompt = getattr(self, "resume_prompt", None)
        ptr = getattr(self, "pointer", None)
        jump_list = ptr is not None and ptr._jump(self)
        still = prompt is not None or page is not None and self.entry is None   # typing for a page: drawn live below
        # night light: put on by the graphics chip as the frame is shown (free there), else on the canvas below (night_light.py)
        warm = self.warmth_tint()
        self._tint_due = warm if warm and night_light.at_present(self) else None
        own = None if self._tint_due else warm     # the tint in the canvas itself: another one = every row is another one, so the
        if own != self._tint_own:                  # GPU's kept rows above the carts (gpu_carts.band_top) don't hold any more
            self._tint_own = own
            from .gpu_carts import GPU
            GPU.forget_rows()
        if still:
            self._render_still(page, prompt)
        elif jump_list:                           # Android + finger: covers the screen (android/jump_back.py)
            from .android import jump_back
            jump_back.draw(self.canvas, self)
        else:
            self.renderer.draw(self.canvas, self)
            if self.pointer is not None:          # PC mouse / touch: the quick switcher's "Recent" chip (pointer.py)
                self.pointer.draw(self, self.canvas)
        if not still:
            if warm and not self._tint_due:   # night light: CartShelf's own screens only (games keep their colours)
                night_light.tint(self.canvas, warm)
        if getattr(self, "kiosk_screen", None) or getattr(self, "combo_entry", None):
            from . import kiosk_look
            if self.kiosk_screen == "corners":
                from .android import kiosk_corners
                kiosk_corners.draw_try(self.canvas, self)
            if self.kiosk_screen == "wifi":
                from .android import wifi_look
                wifi_look.draw(self.canvas, self)
            if self.menu is not None and (self.kiosk_screen in ("notice", "try") or self.combo_entry is not None):
                self.canvas.fill((18, 18, 26))             # in the menu's place, not over it (as App.open_page's pages)
            if self.kiosk_screen == "try":
                kiosk_look.draw_try(self.canvas, self.kiosk)
            if self.kiosk_screen == "notice":
                kiosk_look.draw_notice(self.canvas, self.kiosk, self.build == "pc")
            if self.combo_entry is not None:
                kiosk_look.draw_combo_entry(self.canvas, self.combo_entry, self.build == "pc")
        self._draw_filters()
        if page is None and prompt is None and not jump_list:
            from . import menu_held
            menu_held.draw(self._drawn_on(), self, time.monotonic())   # MENU held: its symbol, then the controls overlay, over all
        if getattr(self, "switcher", None) is not None or getattr(self, "start_hold", None) is not None \
                and self.start_hold.down:
            from . import switcher_look
            if jump_list:
                pass                              # drawn above
            elif self.switcher is not None:
                switcher_look.draw(self.canvas, self.switcher, lambda g, h: self.renderer.art.get(g, h))
            else:
                switcher_look.draw_hold_ring(self.canvas, self.start_hold.progress(self.t))
        if getattr(self, "code_entry", None) is not None or self.lock_shown:
            from . import press_lock_look
            if self.lock_shown:
                press_lock_look.draw_lock(self.canvas, self.press_lock)   # over everything, the games hidden
            else:
                if self.menu is not None:
                    self.canvas.fill((18, 18, 26))     # in the menu's place, as the kiosk cards
                press_lock_look.draw_entry(self.canvas, self.code_entry)
        saver = getattr(self, "saver", None)
        if lamp.draw(self):
            pass
        elif saver is not None and saver.active:
            from . import screensaver_look
            screensaver_look.draw(self.canvas, saver, self._saver_cache)
        if self.opening is not None:              # the start-up logo becomes the shelf (logo_shelf.py)
            from . import logo_shelf
            logo_shelf.draw(self)
        if self.fold is not None:                 # Android: the old screen size's picture fades (android/fold.py)
            from .android import fold
            fold.draw(self)

    def _drawn_on(self):
        """What this frame was drawn on: the canvas, or the list of blits for the graphics chip (gpu_layers.py)."""
        from .gpu_carts import GPU
        return GPU.layers if GPU.layers is not None else self.canvas

    def _render_still(self, page, prompt) -> None:
        """A full-screen page (Info, Play stats, Backup) or the resume prompt: drawn once, then copied each frame
        until it changes (SP 2026-11-22: redrawing the shelf under them every frame held them at 22-29 fps).
        A page covers the screen (a solid dark ground, tidy-up 2A); the prompt sits over a still of the shelf."""
        tint = None if self._tint_due else self.warmth_tint()       # (what this picture itself gets)
        key = (id(page), id(prompt[1]) if prompt else None, getattr(prompt[1], "index", None) if prompt else None,
               (page or {}).get("version", 0), self.canvas.get_size(), tint)
        still = getattr(self, "_still", None)
        if still is not None and still[0] == key:
            self.canvas.blit(still[1], (0, 0))
            return
        if page is not None:
            self.canvas.fill((18, 18, 26))
            from . import pointer
            pointer.begin_frame(self)
            pointer._shown.clear()                    # (a page is drawn once: what it has now counts at once)
            page["draw"](self.canvas)
        else:
            self.renderer.draw(self.canvas, self)
            prompt[1].draw(self.canvas)               # it dims the screen itself
        if tint:
            night_light.tint(self.canvas, tint)
        self._still = (key, self.canvas.copy())

    def run(self):
        from . import shell_store
        shell_store.BACKGROUND[0] = True        # kept shells go to the card on their own thread, not in a frame (SP bench v5: 164 ms)
        if self.back is not None:
            self.back.after_start()
        try:
            while self.running:
                self.step()
        finally:
            self.cpu_boost.drop()
            if self.idle_light is not None:
                self.idle_light.up()             # the person's level back before anything else
                self.idle_light.finish()
        if self.playing is not None:       # it ended while we rested; one that still runs goes on
            self._playing_tick()
        self.state.save()                  # before anything else is put away: twice a handheld crashed right here (2026-12-24, exit 139)
        from . import ending
        ending.stop(self)                  # downloads and the cart loader: they end while the rest is put away
        if self._warmth_save:
            save_setting(self.cfg, "warmth", self.cfg.warmth)
        if on_device():
            ending.note(self.cfg.data_dir, self.exit_code)      # all is saved: a crash from here on changes nothing for the player
        self.stop_video()
        self.perf.flush()
        if frame_times.on():
            frame_times.stop()                     # still recording (CARTSHELF_FRAME_TIMES, or `frames on` and no `off`): written now
        if self.wifi_page is not None:             # Quit meanwhile: no half-written file stays
            from .android import wifi_look
            wifi_look.close(self, wait=1.0)
        if self.back is not None:
            self.back.end()
        if self.build == "pc":
            from .pc import report_zip
            report_zip.wait(3.0)                   # a scan's report and zip finish: no half-made RetroShelf-report.zip.part left behind  # RENAME-STEP2
        self.renderer.art.stop(3.0)     # the label threads and the preparation end: no half-written label file stays
        shell_store.BACKGROUND[0] = False       # (the kept shells written by now: art.stop waited for them)
        if on_device() or self.sounds.closing():
            self.sounds.suspend()               # (on its own thread, CLOSE_WAIT_S at most: without WirePlumber the device never lets go, SP 4 12-29)
        if self.sounds.closing():
            log.warning("quitting without pygame.quit(): the sound device is stuck closing")   # (pygame.quit would wait for it for good)
        elif on_device() and (left := ending.busy()):
            ending.SKIP[0] = True               # (never taken down under a thread that still works: ending.py)
            log.info("closing without pygame.quit(): still at work: %s", ", ".join(left))
        else:
            pygame.quit()
        if self._off_page:
            from . import power_look, power_safe
            power_look.keep(self._off_page)
            power_safe.step("CartShelf closed")
        return self.exit_code           # handoff.EXIT: the start loop runs the game and starts CartShelf again

    PC_IDLE_FPS = 5        # PC only (speed fix 2): frames a second once nothing at all has happened for 2 s

    def _pc_idle_fps(self) -> int:
        """The PC's still-screen frame rate: 15 while the mouse / a key was used in the last 2 s or the pointer still
        waits on something (hover delay, long-press, hiding the cursor), else PC_IDLE_FPS. Anything that moves, a
        video or a trailer, a toast or a fade never gets here (_wait's 30 / full rate come first); an event always
        ends the wait at once."""
        if self.pointer.busy() or self.saver.clock() - self.saver.last_input < 2.0:
            return 15
        return self.PC_IDLE_FPS

    BOB_FPS = 15     # the selected cart's bob alone (owner-approved 2026-12-04, the third change from the SP frame-parts
    #                  measurement: 30 whole shelf frames a second for a 2 px bob kept the RG SP ~70 % busy; it moves at most
    #                  ~5 px a second, drawn between pixels, so 15 frames show the same motion)

    VIDEO_FPS = 15   # a video snap playing, off the PC (idle heat): the clip's 12 frames a second each get drawn
    IDLE_FPS = rest.REST_FPS     # (2; was 5 before rest mode, 2026-12-10) off the PC: a still screen after IDLE_STILL_S without a press (idle heat); a press still ends the wait at once

    def _quiet_long(self) -> bool:
        """A still screen long enough for IDLE_FPS: no press for IDLE_STILL_S and no screensaver up (its slide show keeps
        its own rate; dim / blank have lower caps anyway)."""
        return self.long_idle() and not getattr(self.saver, "active", False)

    def _frame_rate(self) -> tuple:
        """(frames per second for this wait, whether something moves at full speed)."""
        # Android, under a finger: full speed, but not `animating` (that draws the carts coarser)
        moving = self.animating or (self.pointer is not None and self.pointer.squeezing()) \
            or self.fold is not None or self.back is not None and self.back.sliding() \
            or self.renderer.level_moving(time.monotonic())     # the level card's 0.2 s glide: full speed, then 30 again
        fading = self.shelf_label is not None and self.t - self.shelf_label[1] < anim.LABEL_TOTAL
        from .osd import alpha
        for lv in (self.levels.latest if self.levels else None, self.level_popup):
            if lv:
                fading = fading or alpha(lv, time.monotonic()) > 0
        playing = self.video is not None and getattr(self.video, "wants_frames", True)
        # a video snap: its frames come at video.FPS (12) / BEHIND_FPS (10), so off the PC the screen is drawn at VIDEO_FPS, not
        # 30 (idle heat 2026-12-08: 30 whole-screen frames a second for a 12 fps clip); the PC's trailers keep 30
        video_fps = 30 if self.build == "pc" else self.VIDEO_FPS
        fps = self.cfg.fps if moving else 30 if fading else video_fps if playing else self.BOB_FPS if self.idle_motion else \
            (self.IDLE_FPS if self._quiet_long() else 15) if self.pointer is None else self._pc_idle_fps()   # PC speed fix 2
        from . import poster_pick
        if not moving and not fading and not playing and poster_pick.sliding(self):
            fps = poster_pick.SPIN_FPS                        # the poster picker's spinner alone turns (pictures still coming)
        cap = self.saver.fps_cap() if getattr(self, "saver", None) is not None else None
        if cap and not lamp.moving(self):
            fps = min(fps, cap)
        if (not moving and not fading and not playing and getattr(self, "at_rest", False)
                and redraw.live(self, time.monotonic()) is None):
            fps = min(fps, rest.REST_FPS)         # the handheld rests: nothing moves, nobody pressed for REST_S (rest.py)
        return fps, moving

    def _wait(self) -> list:
        """Wait for the next frame and return the events that arrived. While nothing
        moves, a button press ends the wait at once (it used to sleep up to 66 ms first,
        which felt like lag on the device)."""
        fps, moving = self._frame_rate()
        remaining = self._last_frame + 1 / fps - time.perf_counter()
        events = []
        if remaining > 0.001:
            if moving:
                pygame.time.wait(int(remaining * 1000))
            else:
                resting = getattr(self, "at_rest", False)
                inputs = getattr(self, "_input_wait", None) if resting else None    # (the device: block on the buttons, rest.InputWait)
                rest.wait_for_event(remaining, rest.POLL_REST_S if resting else rest.POLL_S,
                                    **({"inputs": inputs} if inputs is not None else {}))
        return events + rest.take_events()

    def _screen_key(self) -> tuple:
        """What prepared pictures depend on: the window's pixel format and the canvas size."""
        win = pygame.display.get_surface()
        return (None if win is None else (win.get_bitsize(), win.get_masks()), self.canvas.get_size())

    def _android_event(self, event) -> None:
        """Android only (A5, Android session 2026-11-23). The screen changed size (the Flip folded / opened, the phone
        turned): a new canvas from cartshelf.android.screen. Going to the background (an emulator took over, Home):
        save first (Android may end the app right after), then quiet everything. Coming back: fresh screen pictures,
        nothing stale behind a menu or page, and the play time of the game the emulator was showing."""
        if event.type == ANDROID_EVENTS[0]:
            from .android import screen
            win = pygame.display.get_surface()
            want = (getattr(event, "x", 0), getattr(event, "y", 0))
            if win is None or (all(want) and win.get_size() != want):
                win = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)   # the surface hasn't followed yet
            from .android import orientation
            orientation.free()
            self.window = win
            self.resize_canvas(*screen.fit(*win.get_size()).canvas)
            if self.input.tv:                      # the smaller surface, late (android/tv.py)
                from .android import tv
                tv.arrived(win.get_size())
        elif event.type == ANDROID_EVENTS[1]:
            if self.wifi_page is not None:         # Add games over Wi-Fi: only while its page is in front
                from .android import wifi_look
                wifi_look.close(self)
            try:
                self.state.save()
            except Exception:  # noqa: BLE001 - never stop the rest of the pause
                log.exception("state not saved before the background")
            self._screen_made_for = self._screen_key()
            self._r_at = None                      # an R1 held as we left must not open the picker on return
            if self.pointer is not None:
                self.pointer.down = None           # a finger's "up" goes elsewhere now
            if self.desk_editor is not None:
                from .android import desk_touch
                desk_touch.forget(self.desk_editor)
                self._keep_desk(self.desk_editor)
            if self.android_game is not None:
                from .android import launch_watch
                launch_watch.gone(self)
            self.stop_video()
            self.sounds.suspend()
            self.renderer.art.paused = True
        elif event.type in ANDROID_EVENTS[3:]:
            from .android import focus              # who gets the keys (android/focus.py)
            focus.lost() if event.type == ANDROID_EVENTS[3] else focus.gained()
        elif event.type == ANDROID_EVENTS[2]:
            from .android import focus
            focus.gained()
            part = self.perf.part
            part("")
            from .android import kiosk_corners, lit_keys, orientation
            orientation.free()
            lit_keys.clear()
            kiosk_corners.reset()                  # fingers that were down when we left
            self.sounds.resume()
            self.renderer.art.paused = False
            if self._screen_key() != getattr(self, "_screen_made_for", None):   # the same screen: every picture is still
                self.renderer.forget_screen()      # good (making them again froze the Flip 2 to 5 s on each return)
                self.renderer.warm_up(self)
            part("resume")
            self.renderer._backdrop = None         # a menu / page open when we left: no old picture
            self._still = None
            if self.loading and self.loading.get("wait"):    # the emulator came and went while we slept (C64, Z Flip 8)
                self.loading = None
            from .android import storage
            if not storage.games_readable():       # switched off while away (Google TV drops it after a restart)
                self.notify('CartShelf needs "All files access" to read your games: Android Settings > Apps > '
                            'CartShelf > Permissions', 8)
            part("access")
            again = False
            if self.android_game is not None:
                from .android import fresh
                again = fresh.again(self)          # RetroArch has only ended an old game: on its way once more
            if self.android_game is not None and not again:     # the emulator gave the screen back: time played
                from .android import launch_watch, play_clock
                key, started = self.android_game
                self.android_game = None
                away = time.time() - started
                launch_watch.returned(self)
                before = self.state.play_secs(key)
                self.state.played(key, play_clock.secs(self, started, away))     # without sleep
                self.state.save()
                time_chip.begin(self, key, before)
                self._fetch_awards()
                part("save")
                self.build_shelves()
                part("shelves")
                try:
                    from .android import did_start         # back within seconds: "Did it start?" (owner's pick A)
                    did_start.after(self, key, away)
                except Exception:  # noqa: BLE001 - a page must never stop the return
                    log.exception("Did it start? not shown")

    def _settle_input(self, why: str, events=()) -> None:
        """Nothing held any more, and buttons still down from the game (or from before a sleep or a stall) press and repeat
        nothing until let go (inputs.Input.settle; the stuck Down after Strikers, SP 4 2026-12-15). `events`: this frame's,
        not yet handled; a button pressed in them is a new press and is kept."""
        try:
            down = self.input.settle(self.input.fresh(events))
        except Exception:  # noqa: BLE001 - never stop the way back
            log.exception("input not settled")
            self.input.reset()
            return
        if down:
            log.info("input settled %s: %s down, ignored until let go", why, " ".join(sorted(down)))

    def _between_presses(self) -> bool:
        """A TV, a moment after a press: one cart made ready takes its slow processor 25 to 50 ms (perf.log, 20038), so that waits."""
        return self.input.tv and self.saver.clock() - self.saver.last_input < TV_QUIET

    def step(self):
        """One frame: wait, read input, update, draw, show."""
        frame_times.begin()            # (frame_times: an empty call each while it is off)
        was_moving = self.animating
        nap = getattr(self, "nap", None)
        if nap is None:
            events = self._wait()
        else:                          # PC: nothing at all while hidden (pc/pause.py)
            events = nap.step()
            if events is None:
                return
            events = events or self._wait()
        events = rest.drop_wakes(events)
        if self._sound_rested and self.foreign_game is None and any(e.type in REST_ENDERS for e in events):
            self._rest_sound(False)           # before the press is handled: its own sound plays. (Not beside a game started outside
            #                                   CartShelf: update() rests again in the same frame, and each press opened and closed
            #                                   the sound device, ~0.3 s a frame, beside the game too: SP 5 2026-12-22)
        frame_times.cut("wait")
        start = time.perf_counter()
        self.perf.begin(start)
        self.renderer.art.begin_frame()
        self.renderer.prefetch_ms = 0.0
        dt = start - self._last_frame
        self._last_frame = start
        now = time.monotonic()
        pressed = False
        if dt > self.INPUT_GAP_S and not self.wizard:   # a sleep, a game or a stall since the last frame: releases may be lost
            self._settle_input(f"after a {dt:.1f} s gap", events)
        if self.gpu_watch is not None:
            self.gpu_watch.poll()
            for event in events:
                self.gpu_watch.event(event)
        if nap is not None:
            nap.pads.look(events, now)             # a controller is use, also for Windows' screens and sleep
        if self.back is not None:
            events = self.back.events(events, now)
        for event in events:
            if self.input.tv:                      # a TV's remote (android/tv.py)
                event = tv_key(event)
            if event.type == pygame.QUIT:
                self.running = False
            elif self.build == "android" and event.type in ANDROID_EVENTS:
                self._android_event(event)         # screen size, going to / coming back from an emulator
            elif event.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
                self.input.open_joysticks()
                if (self.wizard and self.pads is not None and self.wizard.guid is not None
                        and self.wizard.guid not in {g for g, _ in self.input.ids.values()}):
                    self.wizard = None                 # its controller went away
                    self.notify("Button setup cancelled: the controller is gone", 4)
            elif (event.type == pygame.KEYDOWN and event.key == pygame.K_F11 and event.mod & pygame.KMOD_CTRL
                  and self.build == "pc"):
                self.reopen_display("asked for")
            elif (event.type == pygame.KEYDOWN and event.key in self.ZOOM_IN + self.ZOOM_OUT and event.mod & pygame.KMOD_CTRL
                  and self.zoom_keys_here()):
                self.step_zoom(1 if event.key in self.ZOOM_IN else -1)
            elif (event.type == pygame.KEYDOWN and event.key in (pygame.K_0, pygame.K_KP0) and event.mod & pygame.KMOD_CTRL
                  and self.build == "pc" and not self.entry and self.cfg.text_size != 100):
                self.set_text_size(100)            # Ctrl + 0: Text size back to 100 %
                self.notify("Text size: 100 %")
            elif event.type == pygame.KEYDOWN and (
                    event.key == pygame.K_F11
                    or (event.key == pygame.K_RETURN and event.mod & pygame.KMOD_ALT)):
                self.toggle_fullscreen()
            elif self.pointer is not None and event.type in self.pointer.EVENTS:
                # mouse / touch (PC; pointer.py): ends in the same actions a button press does
                if self.wizard or (self.saver.note_input() and event.type != pygame.MOUSEMOTION):
                    continue                       # button setup listens to buttons only; or it only woke the screen
                self.pointer.handle(self, event, now)
                if event.type in (pygame.MOUSEBUTTONDOWN, pygame.FINGERDOWN):
                    wake.drop(self)
                pressed = pressed or event.type not in (pygame.MOUSEMOTION, pygame.FINGERMOTION)
            elif self.wizard:
                self.wizard_event(event, now)
            elif self.entry and event.type == pygame.KEYDOWN:
                self.entry_key(event)
            elif self.search and event.type == pygame.KEYDOWN:
                self.search_key(event)
            elif self.entry and event.type == pygame.KEYUP and not (self.input.tv and event.key == K_SELECT):
                continue
            else:
                if now < self.pad_quiet and event.type in PAD_PRESSES:
                    continue
                if self.pads is not None:              # PC: a controller nobody knows asks to be set up
                    from .pc import pads as pads_mod
                    if pads_mod.look(self, event, now):
                        self.saver.note_input()
                        pressed = True
                        continue
                acts = self.input.actions(event, now)
                if acts and self._own_screen():
                    self.cpu_boost.on_input(now)   # first: the press's own work (and a screen it wakes) runs at the floor
                    self.last_press = now          # (also the press that only wakes the screen: idle heat)
                if acts and self.saver.note_input():
                    continue                       # this press only woke the screen
                for a in acts:
                    pressed = True
                    self.on_action(a)
        if not self.wizard:
            for a in self.input.repeats(now):
                if self.lock_shown or self.code_entry is not None:
                    continue                       # a held button is one press of a code, never several
                pressed = True
                self.on_action(a)
        self.menu_held.update(self, now)
        if self.pads is not None:
            from .pc import pads as pads_mod
            pads_mod.tick(self, now)
        if self.pointer is not None:
            self.pointer.update(self, now)    # hover delay, long-press, hiding an idle mouse pointer
            if self._epic_poll is not None and self._quiet is None and self.scanning is None and self._epic_poll():
                self._start_quiet_scan()   # new Epic covers arrived (pc/epic_covers.py)
        if pressed or any(e.type in REST_ENDERS for e in events):
            self.last_press = now                 # rest mode (rest.py) waits REST_S from here
            if self.at_rest:
                self.at_rest = False               # this frame already draws awake (the bob, the full rate)
        if pressed and self._own_screen():         # (a game's own presses reach CartShelf too: never its clocks, cpu_boost.py)
            self.cpu_boost.on_input(now)
            self.perf.press(start)
            if getattr(self, "_held", None) is not None:   # after a game: a press shows the live shelf at once
                from . import handoff
                handoff.let_go(self, "a press", time.monotonic())
        idle = self.long_idle()
        if idle != getattr(self, "_idle_logged", False):
            self._idle_logged = idle
            log.info("idle: %s", "no press for %d s: bob rests, still screen at %d fps" % (self.IDLE_STILL_S, self.IDLE_FPS)
                     if idle else "a press: back to the normal frame rate")
        if not was_moving and self.animating:
            dt = min(dt, 1 / self.cfg.fps)  # first frame after a pause: move one step, don't jump
        self.update(dt, now)
        frame_times.cut("update")
        self.perf.mark("update")   # perf.log's slow lines split the frame: input + update / draw / show
        why = self.redraw.plan(self, events, pressed)
        self._redraw_why = why or "skip"
        if why is None:                    # the same picture again: not drawn, not pushed (redraw.py)
            self.redraw.rest(self)
            frame_times.cut("render_rest")
            self.perf.mark("draw")
            self.perf.mark("show")
        else:
            standins = self.renderer.art.standins
            self.render()
            if self.back is not None:
                self.back.draw(self.canvas)
            frame_times.cut("render_rest")
            self.perf.mark("draw")
            push = why != "probe" or not self.redraw.same(self)    # the safety probe: pushed only when it changed
            if push:
                self._frame_present = True
                try:
                    self.present()
                finally:
                    self._frame_present = False
            self.perf.mark("show")
            self.redraw.drawn_frame(self, why, push, self.renderer.art.standins - standins)
        if self.gpu_watch is not None:
            why, lost = self.gpu_watch.due()
            if why:
                self.reopen_display(why, lost)
        if getattr(self, "_launched", False):
            self._launched = False
            self._last_frame = time.perf_counter()
            self.last_press = time.monotonic()    # back from a game: awake, as after a press
            self.perf.press_at = None
            self.perf.skip()
        else:
            self.perf.frame(start, time.perf_counter(), self.animating or was_moving, self._describe)
        if self.menu is None and not self.animating and self.saver.clock() - self.saver.last_input >= 1.0:
            self.renderer.warm_backdrop(self, self.saver.last_input)   # START's dimmed backdrop, made while nobody waits (ui.py)
        self.cpu_boost.tick(now, busy=self.animating)   # dropped 1.5 s after the last press, once nothing moves
        on_menu = self._own_screen()
        self.cpu_boost.rest(getattr(self, "at_rest", False) and on_menu, game=self.foreign_game is not None)   # the rest cap (cpu_boost.py): lifted by any press; hands off during a game
        if self.memory_keeper is not None:
            self.memory_keeper.tick(now, bool(getattr(self, "at_rest", False)))
        if self.heat is not None and self.heat.tick(rest.idle_s(self, now), on_menu):
            self._after_heat_sleep()
        frame_times.end(self)

    def _own_screen(self) -> bool:
        """CartShelf's own screen with no game: none launching, none running beside it, none started outside it."""
        return (self.playing is None and self.foreign_game is None and not self.pending and self.loading is None
                and not getattr(self, "_launched", False))

    def heat_sleep(self) -> None:
        """heat_guard.py: the way to sleep (games first: nothing raised stays raised), then knulli-suspend (back after the wake)."""
        self.cpu_boost.drop()
        self.stop_video()
        self._rest_sound(True)
        from . import heat_guard
        heat_guard.knulli_suspend()

    def _after_heat_sleep(self) -> None:
        """Back from the heat guard's sleep: awake as after a press (the power button woke it)."""
        self.last_press = time.monotonic()
        self._last_frame = time.perf_counter()
        self.perf.skip()
        if getattr(self, "redraw", None) is not None:
            self.redraw.force("heat guard wake")

    def _describe(self) -> str:
        """What was on screen, for perf.log's slow-frame lines."""
        r = self.renderer
        where = f"shelf {self.shelf.id}" if self.mode == "shelf" and self.shelf else "Systems page"
        fx = sorted({e.kind for e in self.fx.items}) if hasattr(self.fx, "items") else []
        what = ("+".join(fx) if fx else "menu" if self.menu else "moving" if self.animating else "still")
        return (f"{where}, {what}, carts drawn {r.art.drawn_last} (built {r.art.built_last}),"
                f" labels loaded here {r.art.loaded_last}, prefetch {r.prefetch_ms:.0f} ms,"
                f" new texts {art.STATS['text']}, smooth resizes {art.STATS['resize']}")
