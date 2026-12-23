"""Settings, with device defaults when running on Knulli and desktop defaults otherwise.

Anything here can be overridden in <data_dir>/config.json, for example:

    {
      "roms_dir": "C:/Emulation/roms",
      "show_empty_systems": true,
      "launch_overrides": {"ports": ["/bin/bash", "{rom}"]}
    }
"""
from __future__ import annotations

import json
import logging
import os
from .record import field, record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

from . import profiles, safe_fs

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEVICE_ROMS = profiles.RG_SP.roms_dir
DEVICE_DATA = profiles.RG_SP.data_dir


def on_device() -> bool:
    return DEVICE_ROMS.is_dir()


OLD_ART = "retroshelf"          # cart_art / console_art as saved before the rename (2026-11-28): read as "cartshelf"  # OLD-NAME

@record
class Config:
    roms_dir: Path
    data_dir: Path
    dry_run: bool
    fullscreen: bool
    window_scale: float = 2
    sharp_scaling: bool = True  # PC only: enlarge by whole numbers without smoothing
    width: int = 720
    height: int = 480
    fps: int = 60
    show_empty_systems: bool = False
    clock_24h: bool = True
    show_hints: bool = True
    start_on: str = "last"  # "home" = Systems page, "last" = last system's shelf
    animations: bool = True
    motion: str = ""          # "full" / "calm" ("" = the build's own start); Off = animations False (motion.py)
    text_size: int = 100      # PC: Display & Sound > Text size, 80-120 % (screens' letters; art.TEXT_SCALE)
    warmth: int = 0           # night light, 0-100: CartShelf's screens tinted warm (MENU + L/R)
    sounds: str = "all"       # interface sounds: "all" (menus + shelves), "menus" or "off"
    vibration: str = "medium"  # handheld: every game's rumble strength, "off" / "low" / "medium" / "high" (rumble.py; owner 2026-12-08)
    logo_labels: bool = True   # a game with no label scan shows its logo over its blurred box art (logo_label.py; owner's pick B 2026-12-19)
    poster_guest_art: bool = False   # posters only: ask ScreenScraper with CartShelf's own ID with no sign-in. Off until ScreenScraper agrees
    ss_id_only: bool = False   # test (2026-12-19): ask ScreenScraper with CartShelf's own ID even with no member sign-in
    auto_art: bool = True      # Download art runs by itself for games without art, at start and when new games come (App._auto_art)
    cart_art: str = "skraper"  # "skraper" (shown as "Your own pictures" since 2026-11-28) = Skraper's photo of the game's real
                               # cart when there is one, else the user's own blank-cart photo <data_dir>/carts/<shape>.png, else
                               # CartShelf's drawn cart (ui.Renderer.cart_dirs); "cartshelf" = always CartShelf's own carts
    # unused since 2026-11-21 (the badges and their editor were removed with the AI art); kept so
    # older config.json files still load and keep their values
    system_icons: dict = field(default_factory=dict)
    system_icon_colours: dict = field(default_factory=dict)
    console_art: str = "cartshelf"  # Systems page: "cartshelf" = our drawn console icons; "own" = the owner's
                                     # pictures in <data_dir>/consoles first (Nicer pictures.txt)
    backdrop: str = "walnut"   # the old Interface > Backdrop (removed 2026-11-26, owner): read from old files, not used
    games_zoom: str = "normal"    # carousel size on the games shelf: config.ZOOMS: "smallest" ... "largest"
    systems_sort: str = "default"   # Systems page order: sorting.SYSTEM_SORTS (R1 there)
    screensaver_minutes: int | None = None   # idle minutes before it starts, 0 = off (None: 3 handheld, 5 PC)
    screensaver_blank_s: int | None = None   # handheld: seconds from dim to blank, 0 = stay dim (None: 60)
    screensaver_style: str = "lamp"          # PC: "lamp" (the light closes round the chosen cart and stays) or "art" (a slideshow); owner, 2026-11-25
    idle_backlight: int = 10                 # handheld: the backlight in % while idle, the person's level back at wake; 0 = off (idle_light.py)
    screensaver_dark_m: int = 10             # PC, the lamp: minutes until the screen is black, 0 = never
    kiosk: bool = False             # kiosk mode (kiosk.py, owner 2026-11-22): off by default everywhere
    kiosk_touch: bool = False       # Android: the two corners have unlocked it once (android/kiosk_corners.py)
    thumb_arrows: bool = True       # Android, upright / cover: the arrows by the thumb (android/thumbs.py)
    kiosk_combo: list = field(default_factory=lambda: ["y", "l2", "r2"])   # held, then START, unlocks
    press_lock: bool = False        # press-code lock (press_lock.py, owner 2026-12-08): off by default
    press_lock_code: dict = field(default_factory=dict)   # {"n", "salt", "hash"}: the code as a salted hash, never the presses
    shown_systems: list = field(default_factory=list)   # empty systems the user added (add_system.py): their ids
    empty_systems: str = ""         # Shelves > Systems without games (add_system.mode): "hidden" / "added" / "all" / "demo"; "" = from the older keys
    hidden_systems: list = field(default_factory=list)  # systems the user took off the Systems page (add_system.py, owner 2026-11-25)
    file_names: dict = field(default_factory=dict)      # system id -> "on": file names under the titles (file_names.py, owner 2026-11-25)
    add_button: bool = True         # the "+" bay at the end of the Systems page
    new_games_shelf: bool = True    # the New Games shelf (item 9; shown while it has games)
    all_games_shelf: bool = True    # the All Games shelf after Favorites / Recently Played (owner, 2026-11-22)
    demo_games: bool | None = None   # PC: made-up games on systems without any (pc/demo_games.py); None = never asked, off
    demo: bool = False          # the Windows demo .exe: games never start (insert + eject only, no toast)
    video_snaps: str = "label"   # video.MODES: "label" | "behind" | "off" (START > Look)
    quick_start: bool = True   # start from last time's library, rescan in the background (library_cache.py)
    game_memory: str = "exit"  # the handheld while a game runs: "exit" = CartShelf closes (handoff.py), "stay" = stays open (game_memory.py)
    game_memory_games: dict = field(default_factory=dict)  # game key -> "exit" / "stay": that game's own While playing (handoff.game_choice)
    ingame_menu: bool = True   # the SP: a tap of MENU in a game opens CartShelf's menu in front of it (cartshelf/ingame/)
    ingame_look: str = "themed"  # its background: "themed" = the user's own wall / desk (R1), "black" = the plain dark panel (owner 2026-12-01)
    ingame_keep_running: bool = False  # the game behind the open menu: False = Pause game (frozen), True = Keep running (owner 2026-12-03; watcher.RUN_KEY)
    game_log_days: int = 7     # the handheld: days game logs, crash reports and core files are kept (gamelog.py; 0 = no game logs)
    gpu_carts: bool | None = None   # turned 3D carts drawn by the GPU (gpu_carts.py): None = on on Knulli (older: Gladiator II), else off
    gpu_layers: bool = True   # the whole moving shelf put together by the GPU, where gpu_carts runs (gpu_layers.py)
    sleep_never: bool = False  # the SP, for testing only (System > Advanced): Knulli never puts it to sleep by itself (knulli_saver.py)
    sleep_control: bool = True  # the SP: CartShelf sets Knulli's dimming / sleep (knulli_saver.py); a new install: Off until chosen (welcome.py)
    welcome: str = ""         # the SP's first-launch page (welcome.py): "pending" on a new install until Continue, then "done"
    shelf_sorts: dict = field(default_factory=dict)   # shelf id -> sorting.SORTS name (R1 on a shelf)
    shelf_filters: dict = field(default_factory=dict)  # shelf id -> filters.FILTERS name (hold R1 on a shelf)
    ra_view: str = "list"     # a game's Achievements page: "list" / "grid" (X there; owner 2026-12-01)
    ra_sort: str = "ra"       # ... and its order: ra_look.SORTS ("ra" / "locked" / "points"; Y there)
    port_ach_sort: str = "game"  # a port's Achievements page order: ra_look.PORT_SORTS ("game" / "locked" / "rare")
    systems_zoom: str = "normal"  # the same for the Systems page (X cycles the page in view)
    shelf_name: str = "fade"  # "fade" = slot-style name above the bar that fades; "top" = always top left
    launch_command: list = field(default_factory=lambda: [
        "emulatorlauncher", "-system", "{system}", "-rom", "{rom}"])
    launch_overrides: dict = field(default_factory=dict)
    poweroff_command: list = field(default_factory=lambda: ["poweroff"])
    reboot_command: list = field(default_factory=lambda: ["reboot"])
    display_mode: str = ""       # PC: "windowed" | "borderless" | "fullscreen" (display_mode.py); "" = use `fullscreen`
    rom_setup: str = ""          # PC first-start ROM folder question: "" = not asked, "done" / "skipped" (rom_setup.py)
    last_full_mode: str = ""     # PC: which full-screen kind F11 goes back to
    steam_trailers: bool = True  # PC: stream Steam trailers on a Steam cart's label (pc/steam_trailers.py)
    pause_when: str = "hidden"   # PC: "hidden" | "unfocused" | "never" (pc/pause.py)
    epic_covers: bool = False    # off until the user turns it on (public build). PC: download Epic's own covers for the Epic shelf (pc/epic_covers.py)
    profile: str = "desktop-dev"   # profiles.PROFILES name: which build / device this is (2026-11-22)
    draw_scale: float = 1.0        # project B: sizes drawn x this (scale.py); width / height are the real canvas
    layout: str = "wide"           # "wide" | "compact" (a narrow screen; profiles.units_for)
    secrets_dir: Path | None = None   # where log-ins live (accounts.json); = data_dir unless CARTSHELF_SECRETS_DIR

    @property
    def labels_dir(self) -> Path:
        return self.data_dir / "labels"

    @property
    def wallpapers_dir(self) -> Path:
        return self.data_dir / "wallpapers"


# carousel sizes (owner, 2026-11-21): START > Look > Games size / Systems size, X cycles (smallest to largest, then round);
# Small and Smallest (85 % / 70 %, owner 2026-11-25, a friend's wish)
ZOOMS = {"smallest": 0.7, "small": 0.85, "normal": 1.0, "large": 1.15, "largest": 1.3}


def zoom_factor(name: str) -> float:
    return ZOOMS.get(name, 1.0)


_JSON_KEYS = {
    "dry_run", "fullscreen", "window_scale", "width", "height", "fps",
    "show_empty_systems", "launch_command", "launch_overrides",
    "poweroff_command", "reboot_command", "clock_24h", "show_hints", "start_on", "animations", "motion",
    "sharp_scaling", "logo_labels", "auto_art", "ss_id_only", "poster_guest_art", "shelf_name", "sounds", "vibration", "warmth", "text_size", "cart_art", "console_art", "system_icons",
    "display_mode", "last_full_mode", "rom_setup", "games_zoom", "systems_zoom", "shelf_sorts", "quick_start", "game_memory", "game_memory_games", "ingame_menu", "ingame_look", "ingame_keep_running", "video_snaps", "demo", "systems_sort", "system_icon_colours",
    "backdrop", "steam_trailers", "epic_covers", "pause_when", "all_games_shelf", "screensaver_minutes", "screensaver_blank_s", "game_log_days", "sleep_never", "gpu_carts", "gpu_layers", "sleep_control", "welcome", "screensaver_style", "screensaver_dark_m", "idle_backlight", "kiosk", "kiosk_touch", "thumb_arrows", "kiosk_combo", "press_lock", "press_lock_code", "new_games_shelf", "demo_games", "shown_systems", "empty_systems", "hidden_systems", "file_names", "add_button", "shelf_filters", "ra_view", "ra_sort", "port_ach_sort",
}


def save_setting(cfg: Config, key: str, value) -> None:
    """Change one setting now and remember it in config.json."""
    if key not in _JSON_KEYS:
        raise KeyError(key)
    setattr(cfg, key, value)
    update_json(cfg.data_dir / "config.json", {key: value})


def update_json(path: Path, changes: dict) -> bool:
    """`changes` into a settings file, the rest of it kept; False = not saved (the user is told: safe_fs.save_failed). Never raises over a file.
    One that can't be read is not written over; of a damaged one a copy is kept (safe_fs.replace)."""
    try:
        try:
            data = safe_fs.read_json(path)
        except (FileNotFoundError, ValueError):
            data = {}
        data = {**data, **changes} if isinstance(data, dict) else dict(changes)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        safe_fs.replace(tmp, path)   # retried: Windows may hold it open
    except OSError as exc:
        log.error("could not save %s: %s", path.name, exc)
        safe_fs.save_failed(path)
        return False
    safe_fs.save_worked(path)
    return True


def load_config(roms: str | None = None, data: str | None = None,
                dry_run: bool | None = None, windowed: bool = False,
                scale: float | None = None, fullscreen: bool = False,
                profile: str | None = None, screen_size=None) -> Config:
    prof = profiles.pick(on_device(), profile)
    cfg = Config(
        roms_dir=prof.roms_dir,
        data_dir=prof.data_dir,
        dry_run=prof.dry_run,
        fullscreen=prof.fullscreen,
        width=prof.width,
        height=prof.height,
        profile=prof.name,
    )
    roms = roms or os.environ.get("CARTSHELF_ROMS")
    data = data or os.environ.get("CARTSHELF_DATA")
    if roms:
        cfg.roms_dir = Path(roms)
    if data:
        cfg.data_dir = Path(data)

    path = cfg.data_dir / "config.json"
    if safe_fs.is_file(path):
        try:
            from . import old_paths
            saved = safe_fs.read_json(path)
            fixed, moved = old_paths.remap(saved, cfg.data_dir)     # paths into the folder of the old name (2026-11-30)
            if moved:
                old_paths.said("config.json", moved, old_paths.old_folder(cfg.data_dir))
                update_json(path, {k: v for k, v in fixed.items() if v != saved.get(k)})
            for key, value in fixed.items():
                if key == "roms_dir":
                    cfg.roms_dir = Path(value)
                elif key in _JSON_KEYS:
                    if key in ("cart_art", "console_art") and value == OLD_ART:
                        value = "cartshelf"            # (saved before the rename)
                    setattr(cfg, key, value)
                else:
                    log.warning("config.json: unknown key %r ignored", key)
        except (OSError, ValueError) as exc:
            log.error("config.json unreadable, using defaults: %s", exc)

    if roms:  # typed on the command line: wins over config.json
        cfg.roms_dir = Path(roms)
    if dry_run is not None:
        cfg.dry_run = dry_run
    if windowed:   # typed on the command line: wins over a saved display_mode too (this run only)
        cfg.fullscreen = False
        if cfg.display_mode:
            cfg.display_mode = "windowed"
    if fullscreen:
        cfg.fullscreen = True
        if cfg.display_mode:
            cfg.display_mode = "fullscreen"
    if scale:
        cfg.window_scale = scale
    # project B (scale.py): the profile's drawing scale; CARTSHELF_DRAW_SCALE = a developer switch on a PC while
    # it's being built (never on the handheld: the SP always draws at 1)
    draw = prof.draw_scale
    env = os.environ.get("CARTSHELF_DRAW_SCALE")
    if env and not prof.device:
        try:
            draw = float(env)
        except ValueError:
            log.warning("CARTSHELF_DRAW_SCALE=%r ignored", env)
    from . import scale as scale_module
    cfg.draw_scale = draw if draw > 0 else 1.0
    units = (prof.width, prof.height)
    profiles.NORMAL_LAYOUT[0] = prof.device   # a d-pad handheld: the normal shelf at any shape (compact_look.is_compact)
    if prof.device:   # a Knulli handheld: the canvas from its screen (owner 2026-12-15); the RG SP's 720x480 = as before
        from . import fb_layout
        fb_layout.before_display(on_device())   # a crashed game's framebuffer layout put back before SDL first looks (SP 4, 2026-12-19)
        screen = profiles.handheld_screen(sdl=on_device())   # (not screen_size: that one is Android's)
        if screen and tuple(screen) != profiles.HANDHELD_SCREEN:
            units, cfg.draw_scale = profiles.handheld_units(*screen)
            cfg.width, cfg.height = units
            log.info("screen %dx%d: canvas %dx%d units, drawn x%g", screen[0], screen[1], units[0], units[1], cfg.draw_scale)
    if prof.width == 0:   # "from the display" (Android): the width (or a compact height) from the screen's shape
        cfg.layout, units = profiles.units_for(*(screen_size or DEFAULT_SCREEN))
        cfg.width, cfg.height = units
    if cfg.draw_scale != 1:
        cfg.width, cfg.height = scale_module.canvas_size(units[0], units[1], cfg.draw_scale)
    scale_module.set_scale(cfg.draw_scale, scale_module.Art(*profiles.art_for(prof)))
    secrets = os.environ.get("CARTSHELF_SECRETS_DIR")   # Android: the app's private folder (owner, 2026-11-23)
    cfg.secrets_dir = Path(secrets) if secrets else cfg.data_dir
    return cfg


DEFAULT_SCREEN = (1920, 1080)   # a "from the display" profile loaded before the screen is known: 16:9


def shown_folder(data_dir, name: str) -> str:
    r"""A folder in the data folder as the user finds it, for help texts and toasts: from the card's root on a handheld
    ("system/cartshelf/carts"), under %APPDATA% on the PC ("%APPDATA%\CartShelf\carts"), from the app's files folder on
    Android ("CartShelf/carts"), else the full path."""
    path = Path(data_dir) / name
    parts = path.parts
    if "userdata" in parts:
        return "/".join(parts[parts.index("userdata") + 1:])
    if "files" in parts and ("Android" in parts or parts[1:2] == ("data",)):        # .../Android/data/<app>/files, /data/user/0/<app>/files
        at = len(parts) - 1 - parts[::-1].index("files")
        return "/".join(parts[at + 1:])
    appdata = os.environ.get("APPDATA")
    if appdata:
        try:
            return "%APPDATA%\\" + str(path.relative_to(appdata))
        except ValueError:
            pass
    return str(path)
