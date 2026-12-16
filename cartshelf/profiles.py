"""Device profiles: which build is running and what its screen, folders and launcher are (2026-11-22).

One codebase, two builds (see ../retroshelf-pc-lite-plan.md, a notes file of that name):
  "lite"  the handheld build (Knulli). Only the Anbernic RG SP exists now; other Anbernic /
          Retroid Pocket devices become new entries in PROFILES, nothing else.
  "pc"    the Windows build that also launches Steam / Epic / Minecraft (Mac / Linux later).

`pick()` chooses one: CARTSHELF_PROFILE (or --profile) by name if set, else the RG SP when
/userdata/roms exists (what `config.on_device()` checks), else the desktop dev profile, which is
exactly what running main.py on a PC did before profiles existed (dev_roms, dev_data, dry run).
Values here are only DEFAULTS: config.json and command-line flags still win in load_config.
"""
from __future__ import annotations

import os
from .record import record   # (not dataclasses: no exec() at import, 4b)
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@record(frozen=True)
class Profile:
    name: str
    build: str                 # "lite" | "pc" | "android"
    roms_dir: Path
    data_dir: Path
    dry_run: bool
    fullscreen: bool
    width: int = 720           # the canvas everything is drawn on (in the handheld's units); 0 = from the display
    height: int = 480
    launcher: str = "emulatorlauncher"   # "emulatorlauncher" (Knulli) | "pc" (URI / emulator table)
    device: bool = False       # a Knulli handheld: batocera.conf, helper scripts, /tmp hooks
    art: tuple = ()            # art_for: cart and console pictures' heights, MB; () = the handheld's
    draw_scale: float = 1.0    # project B (scale.py): the canvas is width x height x this; sizes drawn x this


def _appdata() -> Path:
    base = os.environ.get("APPDATA")
    return Path(base) if base else Path.home() / ".config"


# "rg34xx-sp" is Knulli's board id for the Anbernic RG SP (what the OS reports); the device is the RG SP, not the RG 34XXSP.
RG_SP = Profile("rg34xx-sp", "lite", Path("/userdata/roms"), Path("/userdata/system/cartshelf"),   # (device scripts copy system/retroshelf once: 83f185a)
                dry_run=False, fullscreen=True, device=True)
DESKTOP_DEV = Profile("desktop-dev", "lite", PROJECT_ROOT / "dev_roms", PROJECT_ROOT / "dev_data",
                      dry_run=True, fullscreen=False)
PC = Profile("pc", "pc", _appdata() / "CartShelf" / "roms", _appdata() / "CartShelf",   # (moved from %APPDATA%\RetroShelf once: pc/data_move.py)
             dry_run=False, fullscreen=False, launcher="pc",
             # 16:9 at the handheld's scale (owner's choice, 2026-11-22): same height, wider, so the
             # shelf shows more carts. Project B (owner: "YES, switch the PC to 1280x720", 2026-11-22): drawn
             # 1.5x on a 1280x720 canvas (scale.py), exactly 2x on a 1440p screen, 1.5x on 1080p
             width=852, draw_scale=1.5, art=(440, 412, 160))     # (as tall as they rest at "largest")

# Android (owner GO, 2026-11-23; the Android session's plan android-full-app-plan-2026-11-23.md): the width comes from
# the screen (width=0, see units_for / config.load_config(screen_size=)), drawn 1.5x like the PC; ROMs and data in a
# shared folder (owner), log-ins in the app's private folder (Config.secrets_dir, set by the Android entry point).
ANDROID = Profile("android", "android", Path("/storage/emulated/0/ROMs"), Path("/storage/emulated/0/CartShelf"),   # (from RetroShelf: android/move_data.py)
                  dry_run=False, fullscreen=True, width=0, height=480, launcher="android", draw_scale=1.5)

PROFILES = {p.name: p for p in (RG_SP, DESKTOP_DEV, PC, ANDROID)}

CARD_DATA, OLD_CARD_DATA = "cartshelf", "retroshelf"   # OLD-NAME: the settings folder before the rename (2026-11-28)


def card_data(root) -> Path:
    """A handheld card's CartShelf folder, seen from a PC (`root` = the card, or /userdata): system/cartshelf, or on a card the
    handheld hasn't moved yet (its device scripts copy the old folder once, 83f185a) system/retroshelf. Neither: the new one."""
    new, old = Path(root) / "system" / CARD_DATA, Path(root) / "system" / OLD_CARD_DATA
    return new if new.is_dir() or not old.is_dir() else old


def art_for(prof) -> tuple:
    """scale.Art's numbers for this build / device (one place: a device may get other ones than its profile's)."""
    return prof.art


UNITS_H = 480          # a "from the display" canvas: 480 units tall (the handheld's height) ...
MIN_UNITS_W = 720      # ... at least the handheld's 720 wide; narrower screens get the compact layout


def units_for(screen_w: int, screen_h: int) -> tuple:
    """(layout, (units_w, units_h)) for a screen, by its real shape (the Android session's rule, its
    cartshelf/android/screen.units_for, owner 2026-11-22): 3:2 or wider = "wide", 480 units tall, the width from the
    screen (RP6 1920x1080 -> 853, Flip 8 2520x1080 -> 1120); narrower = "compact", 720 units wide, the height from the
    screen (at least 480)."""
    w, h = max(1, screen_w), max(1, screen_h)
    units_w = int(round(w * UNITS_H / h))
    if units_w < MIN_UNITS_W:
        return "compact", (MIN_UNITS_W, max(UNITS_H, int(round(h * MIN_UNITS_W / w))))
    return "wide", (units_w, UNITS_H)


NORMAL_LAYOUT = [False]   # a d-pad handheld: the normal shelf at any shape, never the touch "compact" look (load_config sets it)
HANDHELD_SCREEN = (720, 480)   # the RG SP; another screen is read at start-up (screen_size / handheld_screen)
NARROWEST = (4, 3)        # a handheld narrower than 4:3 (a square RG Cube): 4:3 units, centred with bars


def handheld_units(screen_w: int, screen_h: int) -> tuple:
    """((units_w, units_h), draw_scale) for a Knulli handheld's screen (owner 2026-12-15: "CartShelf should be easily
    dynamic for any screen size"). The normal shelf, 480 units tall, as wide as the screen's shape (RG SP 720x480 ->
    720x480 at 1, exactly as before; RG35XX SP / RG40XX 640x480 -> 640x480 at 1; a 1024x768 screen -> 640x480 at 1.6).
    Narrower than 4:3: 4:3 units (present() centres them with bars). Taller than 480 = drawn larger (scale.py)."""
    w, h = max(1, int(screen_w)), max(1, int(screen_h))
    if w * NARROWEST[1] < h * NARROWEST[0]:
        units_w = UNITS_H * NARROWEST[0] // NARROWEST[1]
        k = w / units_w
    else:
        units_w = int(round(w * UNITS_H / h))
        k = h / UNITS_H
    return (units_w, UNITS_H), (1.0 if k <= 1 else round(k, 3))


def handheld_screen(fb: str = "/sys/class/graphics/fb0", sdl: bool = True) -> tuple | None:
    """The handheld's screen size, read once at start-up: CARTSHELF_SCREEN=WxH (testing), else SDL's own desktop size
    (what the full-screen window will be; `sdl` False or a dummy video driver skips it), else the framebuffer's mode
    ("U:640x480p-60"). None = not known: the RG SP's 720x480 is used."""
    found = _size(os.environ.get("CARTSHELF_SCREEN", ""))
    if found:
        return found
    if sdl and os.environ.get("SDL_VIDEODRIVER", "") != "dummy":
        try:
            import pygame
            pygame.display.init()
            sizes = pygame.display.get_desktop_sizes()
            if sizes and _size(f"{sizes[0][0]}x{sizes[0][1]}"):
                return tuple(sizes[0])
        except Exception:   # no display yet / old pygame: the framebuffer below
            pass
    try:
        for line in Path(fb, "modes").read_text().split():
            mode = line.split(":")[-1]
            found = _size(mode.split("p")[0].split("i")[0])
            if found:
                return found
    except OSError:
        pass
    return None


def _size(text: str) -> tuple | None:
    try:
        w, h = (int(v) for v in text.lower().strip().split("x"))
    except ValueError:
        return None
    return (w, h) if 160 <= w <= 8192 and 120 <= h <= 8192 else None


def pick(device: bool, name: str | None = None) -> Profile:
    """The profile to run with. `device` = config.on_device(); `name` beats it when given."""
    name = name or os.environ.get("CARTSHELF_PROFILE")
    if name:
        try:
            return PROFILES[name]
        except KeyError:
            raise SystemExit(f"unknown profile {name!r}: one of {', '.join(PROFILES)}") from None
    return RG_SP if device else DESKTOP_DEV
