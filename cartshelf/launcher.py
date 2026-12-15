"""Builds and runs the command that starts a game."""
from __future__ import annotations

import logging
import os
import subprocess
import time
from pathlib import Path

from . import safe_fs
from .config import Config
from .library import Game

log = logging.getLogger(__name__)


INPUT_DEVICES = Path("/proc/bus/input/devices")
MAX_PLAYERS = 8


OPEN_URI = "<open-uri>"   # first word of a plan that opens a link instead of running a program
NO_EMULATOR = "<no-emulator>"   # PC build: no emulator for this game; the second word says what to install
ANDROID_INTENT = "<android-intent>"   # Android: the second word is the intent plan (cartshelf/android/app_launch.py)


class Command(list):
    """An argument list that may carry the folder to start in (PC emulators with ES-DE's %STARTDIR%)."""
    cwd = None
    found = None       # PC: (emulator, program) when CartShelf found the program by itself (pc/emulator_ask.py)


def plan(cfg: Config, game: Game, pads=None) -> list:
    """How to start `game` (PC/Lite split step 2, 2026-11-22): a game with a `uri` (Steam / Epic /
    Minecraft on the PC build) is opened as a link: [OPEN_URI, uri]; everything else is exactly
    build_command's emulator command, so the handheld's launches are unchanged."""
    if getattr(getattr(game, "system", None), "id", "") == "moonlight":   # a PC game streamed with Moonlight
        from . import moonlight
        return moonlight.plan(cfg, game)
    uri = getattr(game, "uri", None)
    if uri:
        if _is_file_link(uri) and not safe_fs.exists(uri):   # a user's program that moved or was removed
            return [NO_EMULATOR, f"{game.title}: program not found ({uri}). Moved or uninstalled? START > Remove from shelf"]
        return [OPEN_URI, uri]
    if _launcher_kind(cfg) == "pc":   # PC build: the emulator table (pc/emulators.py, step 11)
        from .pc import rom_command
        return rom_command(cfg, game)
    if _launcher_kind(cfg) == "android":   # Android: an emulator app by intent (Android session, 2026-11-23)
        from .android import app_launch
        return app_launch.plan(cfg, game)
    return build_command(cfg, game, pads)


def _launcher_kind(cfg) -> str:
    from .profiles import PROFILES
    prof = PROFILES.get(getattr(cfg, "profile", None) or "")
    return prof.launcher if prof else "emulatorlauncher"


def _is_file_link(uri: str) -> bool:
    """A plain file path (the user's own programs), not steam:// / com.epicgames... / shell:AppsFolder."""
    if uri.startswith("\\\\"):                     # a network path, \\server\share\...
        return True
    return ":" in uri[:3] and "://" not in uri and not uri.lower().startswith("shell:")


def is_uri(cmd: list) -> bool:
    return bool(cmd) and cmd[0] == OPEN_URI


def program_folder(uri: str) -> str | None:
    """The folder a program of the user's is started in: its own (owner, 2026-11-24: recomps look for their files there, and they started in
    CartShelf's). None: a link, or a shortcut, which says itself where it starts."""
    import ntpath
    if not _is_file_link(uri) or not uri.lower().endswith((".exe", ".bat", ".cmd", ".com")):
        return None
    folder = ntpath.dirname(ntpath.normpath(uri))
    return folder if ntpath.isabs(folder) else None


def open_uri(uri: str, platform: str | None = None, opener=None) -> tuple:
    """Hand a link (steam://..., com.epicgames.launcher://...) to the system: the store's
    launcher starts the game and CartShelf keeps running. Returns (ok, message)."""
    import sys
    platform = platform or sys.platform
    log.info("open link: %s", uri.split("?")[0])
    if uri.lower().startswith("riot:"):                    # a Riot game: the Riot Client with its launch arguments (pc/riot.py), never a shortcut
        from .pc import riot
        return riot.start(uri)
    try:
        if opener is not None:
            opener(uri)
        elif platform.startswith("win"):
            folder = program_folder(uri)
            if folder is None or sys.version_info < (3, 10):      # (Python 3.9, a source run: no cwd there)
                os.startfile(uri)   # noqa: S606 - the user's own launcher link
            else:
                os.startfile(uri, cwd=folder)   # noqa: S606 - the user's own program, as if opened in its folder
        else:
            subprocess.Popen(["open" if platform == "darwin" else "xdg-open", uri])
    except (OSError, AttributeError) as exc:
        log.warning("link not opened: %s", exc)
        return False, f"Couldn't open {link_owner(uri)}: is it still installed?"
    return True, ""


def link_owner(uri: str) -> str:
    """Who a link belongs to, for messages (PC build, 2026-11-22)."""
    low = uri.lower()
    if low.startswith("steam:"):
        return "Steam"
    if low.startswith("com.epicgames.launcher:"):
        return "the Epic Games Launcher"
    if low.startswith("shell:appsfolder") or "minecraft" in low:
        return "the Minecraft Launcher"
    if low.startswith("riot:"):
        return "the Riot Client"
    if low.endswith(".lnk"):
        return "this shortcut"
    return "the launcher"


def build_command(cfg: Config, game: Game, pads=None) -> list:
    """The launch command. `pads`: controller details (see `pad_info`) to hand to
    emulatorlauncher the way EmulationStation does."""
    # A launcher script on another system's shelf (Ship of Harkinian under N64) is a
    # PortMaster port, so it starts the way the Ports shelf starts its scripts.
    system_id = "ports" if game.path.suffix.lower() == ".sh" else game.system.id
    template = cfg.launch_overrides.get(system_id, cfg.launch_command)
    values = {"{system}": system_id, "{rom}": str(game.path), "{title}": game.title}
    out = []
    for part in template:
        for token, value in values.items():
            part = part.replace(token, value)
        out.append(part)
    if pads and out and Path(out[0]).name == "emulatorlauncher":
        out[1:1] = controller_args(pads)
    return out


def controller_args(pads: list) -> list:
    """EmulationStation's %CONTROLLERSCONFIG%: -p1index 0 -p1guid ... per player.

    2026-11-19: without these, emulatorlauncher knows no controllers, so it set
    SDL_GAMECONTROLLERCONFIG to "" for ports and PortMaster's gptokeyb couldn't read
    the buttons (the owner couldn't quit UFO 50 with its exit combo). Knulli's launcher
    (configgen/controller.py, find_best_controller_config) matches each player's guid +
    name against es_input.cfg, which has an "Anbernic RG34XX-SP Controller" entry.
    Argument names checked in Knulli Scarab's emulatorlauncher.py."""
    args = []
    for n, pad in enumerate(pads[:MAX_PLAYERS], start=1):
        args += [f"-p{n}index", str(pad["index"]), f"-p{n}guid", pad["guid"], f"-p{n}name", pad["name"]]
        if pad.get("devicepath"):
            args += [f"-p{n}devicepath", pad["devicepath"]]
        args += [f"-p{n}nbbuttons", str(pad["buttons"]), f"-p{n}nbhats", str(pad["hats"]),
                 f"-p{n}nbaxes", str(pad["axes"])]
    return args


def event_devices(text: str) -> dict:
    """Controller name -> /dev/input/eventN, from /proc/bus/input/devices (first wins)."""
    found: dict = {}
    for block in text.split("\n\n"):
        name = handlers = None
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line[len("N: Name="):].strip().strip('"')
            elif line.startswith("H: Handlers="):
                handlers = line[len("H: Handlers="):].split()
        if name and handlers:
            events = [h for h in handlers if h.startswith("event")]
            if events and name not in found:
                found[name] = f"/dev/input/{events[0]}"
    return found


def pad_info(joysticks: list) -> list:
    """Details of the open pygame joysticks, in the shape controller_args wants."""
    try:
        paths = event_devices(INPUT_DEVICES.read_text(errors="replace"))
    except OSError:
        paths = {}
    pads = []
    for joy in joysticks:
        try:
            name = joy.get_name()
            pads.append({"index": joy.get_id(), "guid": joy.get_guid(), "name": name,
                         "devicepath": paths.get(name), "buttons": joy.get_numbuttons(),
                         "hats": joy.get_numhats(), "axes": joy.get_numaxes()})
        except Exception as exc:   # a pad unplugged mid-way: launch without it
            log.warning("controller details not read: %s", exc)
    return pads


LAST_EXIT = [None]   # the last game's exit code (None: it didn't start); remote launches report it


MARK = [None]        # SP, "Stay open": this game's own mark for its environment (ingame/leftovers.py: what outlives it is ended)


def run(cmd: list) -> tuple:
    """Run a game and wait for it. Returns (ok, message)."""
    log.info("launch: %s", cmd)
    LAST_EXIT[0] = None
    try:
        start = time.monotonic()
        cwd = getattr(cmd, "cwd", None)   # only PC emulator commands carry one
        env = game_env()
        if MARK[0]:
            from .ingame import leftovers
            env = leftovers.env_for(env, MARK[0])
        code = subprocess.call(cmd, env=env, **({"cwd": cwd} if cwd else {}))
    except FileNotFoundError:
        return False, f"{cmd[0]} not found"
    except OSError as exc:
        return False, str(exc)
    LAST_EXIT[0] = code
    log.info("exit code %s", code)
    if code == 2 and time.monotonic() - start < 5 and "-p1index" in cmd:
        # argparse refuses arguments it doesn't know with code 2: a Knulli version without
        # the controller arguments. Start the game without them rather than not at all.
        plain = [a for i, a in enumerate(cmd) if not _is_pad_arg(cmd, i)]
        log.warning("emulatorlauncher refused the controller arguments; launching without them")
        return run(plain)
    if code != 0:
        return False, f"Emulator exited with code {code}"
    return True, ""


# What EmulationStation's games get (compared in console.log, 2026-11-19). CartShelf
# started at boot had HOME=/ and none of the rest, and PortMaster ports then failed to
# find PortMaster (exit 127). custom.sh sets these too; this covers older boot scripts.
DEVICE_ENV = {"HOME": "/userdata/system", "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8",
              "XDG_RUNTIME_DIR": "/var/run", "SDL_NOMOUSE": "1"}


def game_env(environ=None, device_home: Path = Path("/userdata/system")) -> dict:
    """The environment a game starts with: ours, with Knulli's usual values filled in
    where they are missing (on the device only). HOME=/ counts as missing."""
    env = dict(os.environ if environ is None else environ)
    if not device_home.is_dir():
        return env   # a PC: leave it alone
    for key, value in DEVICE_ENV.items():
        if not env.get(key) or (key == "HOME" and env.get(key) == "/"):
            env[key] = value
    return env


def _is_pad_arg(cmd: list, i: int) -> bool:
    a = cmd[i]
    if a.startswith("-p") and a[2:3].isdigit():
        return True
    return i > 0 and cmd[i - 1].startswith("-p") and cmd[i - 1][2:3].isdigit()
