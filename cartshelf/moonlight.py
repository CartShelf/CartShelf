"""Game streaming with Moonlight (2026-11-22; owner: play PC games such as Queen's Domain on the RG SP).

An OPTIONAL system. "Moonlight" is a shelf only after the user has paired the handheld with a PC that runs
Sunshine (START > Accounts > Moonlight streaming); until then nothing here touches the shelves, the scan
or the network. No pygame in this file (pure logic; the page and the background job are moonlight_menus.py).

What Knulli gives us (checked read-only on the SP, 2026-11-22): Moonlight Embedded 2.7.0 at /usr/bin/moonlight
(`moonlight [action] (options) [host]`; actions pair / unpair / stream / list / quit / map; options -width -height
-fps (default 60) -bitrate (kbps) -codec -platform -app -keydir -mapping). No video decoder device, so decoding is
FFmpeg software: the default is 720p30 H.264 at 5 Mbps, `-platform sdl` (no Allwinner backend exists).

How we use it:
- The pairing keys live in OUR data folder (`<data_dir>/moonlight/`, `-keydir`), so CartShelf never depends on where
  Knulli's own Moonlight page keeps its keys; the user pairs once in CartShelf. Never logged, never printed.
- `moonlight pair <host> -keydir ...` prints a 4-digit PIN; the user types it in Sunshine's web page (PIN tab).
- `moonlight list <host> -keydir ...` prints "1. Desktop" lines: the shelf's games. They are cached in
  `<data_dir>/moonlight_apps.json`; the scan reads only that cache (a library scan never waits for Wi-Fi), and
  the background refresh (moonlight_menus.start) rewrites it.
- Launch = `moonlight stream <host> -app "<name>" ...` run like any emulator (launcher.plan -> plan() here);
  Start + Select + L1 + R1 leaves the stream (Moonlight's own combo), and CartShelf is back on the shelf.
- Every subprocess goes through an injectable `runner(cmd, timeout) -> (code, text)`, so tests use a fake.

Settings: `<data_dir>/moonlight.json` {"host", "paired", "quality", "bitrate", "client"}.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path

from . import safe_fs
from .library import LinkGame
from .systems import EXTRA, MOONLIGHT_SYSTEM

log = logging.getLogger(__name__)

SETTINGS = "moonlight.json"
APPS = "moonlight_apps.json"
KEYS = "moonlight"                      # folder under data_dir holding the pairing keys
CLIENT_PATHS = ("/usr/bin/moonlight", "/usr/local/bin/moonlight")
PIN_WAIT = 75                           # seconds the pair command waits for the PIN to be typed on the PC
LIST_WAIT = 12
REFRESH_EVERY = 600                     # seconds between background refreshes of the games list

# Stream presets: key -> (label, width, height, fps, default bitrate kbps). Software decoding: 30 fps is the
# default; 60 is offered with a warning.
QUALITY = {
    "720p30": ("720p, 30 fps (recommended)", 1280, 720, 30, 5000),
    "720p60": ("720p, 60 fps (may stutter)", 1280, 720, 60, 8000),
    "480p30": ("480p, 30 fps (lightest)", 854, 480, 30, 3000),
}
DEFAULT_QUALITY = "720p30"
BITRATES = (2, 3, 5, 8, 10, 15)         # Mbps


# -- settings -----------------------------------------------------------------------------------------------

def settings_path(data_dir) -> Path:
    return Path(data_dir) / SETTINGS


def load(data_dir) -> dict:
    """The saved settings, defaults filled in; a missing or damaged file = nothing set up."""
    out = {"host": "", "paired": False, "quality": DEFAULT_QUALITY, "bitrate": 0, "client": ""}
    try:
        data = safe_fs.read_json(settings_path(data_dir))
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        out["host"] = clean_host(str(data.get("host", "")))
        out["paired"] = bool(data.get("paired")) and bool(out["host"])
        if data.get("quality") in QUALITY:
            out["quality"] = data["quality"]
        try:
            out["bitrate"] = max(0, int(data.get("bitrate", 0)))
        except (TypeError, ValueError):
            pass
        out["client"] = str(data.get("client", "") or "")
    return out


def save(data_dir, settings: dict) -> None:
    path = settings_path(data_dir)
    keep = {k: settings.get(k) for k in ("host", "paired", "quality", "bitrate", "client")}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(keep, indent=1), encoding="utf-8")
        safe_fs.replace(tmp, path)
        safe_fs.save_worked(path)
    except OSError as exc:
        log.error("could not save the Moonlight settings: %s", exc)
        safe_fs.save_failed(path)


def update(data_dir, **changes) -> dict:
    current = load(data_dir)
    current.update(changes)
    save(data_dir, current)
    return load(data_dir)


_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?$")


def clean_host(text: str) -> str:
    """An IP address or host name, nothing else (it ends up as a command argument): "" when it isn't one."""
    text = (text or "").strip()
    return text if _HOST.match(text) else ""


# -- the client -----------------------------------------------------------------------------------------------

def find_client(settings: dict | None = None, which=None, exists=os.path.isfile) -> str:
    """The moonlight program: the saved override, `moonlight` on PATH, else Knulli's /usr/bin/moonlight. "" = none.
    `which`: shutil.which unless given (imported here, not at the top: a start loads this module; lean imports, 2026-12-05)."""
    if which is None:
        import shutil
        which = shutil.which
    saved = (settings or {}).get("client") or ""
    if saved and exists(saved):
        return saved
    found = which("moonlight")
    if found:
        return found
    for path in CLIENT_PATHS:
        if exists(path):
            return path
    return ""


def keydir(data_dir) -> Path:
    return Path(data_dir) / KEYS


def _bitrate_kbps(settings: dict) -> int:
    mbps = int(settings.get("bitrate") or 0)
    return mbps * 1000 if mbps else QUALITY[settings.get("quality", DEFAULT_QUALITY)][4]


def stream_options(settings: dict) -> list:
    _label, w, h, fps, _rate = QUALITY.get(settings.get("quality"), QUALITY[DEFAULT_QUALITY])
    return ["-width", str(w), "-height", str(h), "-fps", str(fps), "-bitrate", str(_bitrate_kbps(settings)),
            "-codec", "h264", "-platform", "sdl"]


def pair_command(client: str, data_dir, host: str) -> list:
    return [client, "pair", host, "-keydir", str(keydir(data_dir))]


def list_command(client: str, data_dir, host: str) -> list:
    return [client, "list", host, "-keydir", str(keydir(data_dir))]


def stream_command(client: str, data_dir, settings: dict, app_name: str) -> list:
    """moonlight stream <host> -app "<name>" ...: an argument list (never a shell string), so an app name
    with quotes or spaces needs no escaping."""
    return [client, "stream", settings["host"], "-app", app_name, *stream_options(settings),
            "-keydir", str(keydir(data_dir))]


def real_runner(cmd: list, timeout: float) -> tuple:
    """(exit code, output text). Code -1 = the program is missing / could not start, -2 = it ran too long."""
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
    except FileNotFoundError:
        return -1, "moonlight not found"
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", "replace")
        return -2, out
    except OSError as exc:
        return -1, str(exc)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


# -- output parsing ---------------------------------------------------------------------------------------------

_PIN = re.compile(r"\bPIN\b\D{0,60}?(\d{4})\b", re.I)
_APP = re.compile(r"^\s*\d+\.\s+(.+?)\s*$")


def parse_pin(text: str) -> str:
    """The 4-digit PIN moonlight shows ("Please enter the following PIN on the target PC: 1234")."""
    m = _PIN.search(text or "")
    return m.group(1) if m else ""


def parse_apps(text: str) -> list:
    """The app names of `moonlight list` ("1. Desktop", "2. Steam Big Picture"), in order, no duplicates."""
    seen, apps = set(), []
    for line in (text or "").splitlines():
        m = _APP.match(line)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            apps.append(m.group(1))
    return apps


def explain(code: int, text: str) -> str:
    """A short message for a failed moonlight run (the user's words, never the raw output)."""
    low = (text or "").lower()
    if code == -1:
        return "Moonlight isn't installed on this device"
    if code == -2:
        return "The PC didn't answer in time"
    if "pair" in low and ("must" in low or "not paired" in low):
        return "Not paired with that PC yet"
    if "unable to connect" in low or "failed to connect" in low or "no route" in low or "timed out" in low:
        return "Can't reach the PC (is it on, with Sunshine running?)"
    if "fail" in low and "pair" in low:
        return "Pairing failed (wrong PIN, or it timed out)"
    return f"Moonlight stopped (code {code})"


# -- actions (each returns (ok, text-or-list)) ----------------------------------------------------------------------

class Pairing:
    """Runs `moonlight pair` on a thread: the PIN appears in its output a moment after it starts and the command
    keeps running until the user has typed the PIN on the PC. `pin` is "" until then; `done` / `ok` after."""

    def __init__(self, data_dir, host: str, client: str, popen=subprocess.Popen):
        self.data_dir, self.host, self.client = Path(data_dir), host, client
        self.pin = ""
        self.done = False
        self.ok = False
        self.text = ""
        self._popen = popen
        self._proc = None

    def start(self) -> None:
        import threading
        keydir(self.data_dir).mkdir(parents=True, exist_ok=True)
        threading.Thread(target=self._run, name="moonlight-pair", daemon=True).start()

    def _run(self) -> None:
        cmd = pair_command(self.client, self.data_dir, self.host)
        try:
            self._proc = self._popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     errors="replace", bufsize=1)
            deadline = time.monotonic() + PIN_WAIT
            out = []
            for line in self._proc.stdout:
                out.append(line)
                if not self.pin:
                    self.pin = parse_pin("".join(out))
                if time.monotonic() > deadline:
                    self._proc.kill()
                    break
            code = self._proc.wait(timeout=5)
            self._proc.stdout.close()
            self.text = "".join(out)
            low = self.text.lower()
            self.ok = code == 0 and "fail" not in low
            if not self.ok:
                self.text = explain(code, self.text)
        except FileNotFoundError:
            self.text = explain(-1, "")
        except (OSError, ValueError) as exc:
            log.warning("pairing failed: %s", exc)
            self.text = "Pairing could not start"
        self.done = True

    def cancel(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass


def list_apps(data_dir, settings: dict | None = None, runner=real_runner, client: str = "") -> tuple:
    """(True, [names]) from the PC, or (False, message)."""
    settings = settings or load(data_dir)
    host = settings.get("host", "")
    if not host:
        return False, "Enter the PC's address first"
    client = client or find_client(settings)
    if not client:
        return False, explain(-1, "")
    code, text = runner(list_command(client, data_dir, host), LIST_WAIT)
    apps = parse_apps(text)
    if code == 0 and apps:
        return True, apps
    if code == 0:
        return False, "The PC has no apps listed (add some in Sunshine > Applications)"
    return False, explain(code, text)


def reachable(host: str, port: int = 47989, timeout: float = 1.5, connect=None) -> bool:
    """Sunshine's HTTP port answers: a quick check before launching, so a stream that can't start says why."""
    import socket
    try:
        (connect or socket.create_connection)((host, port), timeout).close()
        return True
    except OSError:
        return False


def forget(data_dir) -> None:
    """Remove Moonlight: unpair locally (our keys and cache go), the shelf disappears. The PC keeps the paired
    client until the user removes it in Sunshine (the page says so)."""
    import shutil
    d = Path(data_dir)
    shutil.rmtree(keydir(d), ignore_errors=True)
    for name in (APPS, SETTINGS):
        try:
            (d / name).unlink()
        except OSError:
            pass
    EXTRA.pop(MOONLIGHT_SYSTEM.id, None)


# -- the cache of the PC's apps -------------------------------------------------------------------------------------

def load_apps(data_dir) -> dict:
    try:
        data = json.loads((Path(data_dir) / APPS).read_text(encoding="utf-8"))
        apps = [str(a) for a in data.get("apps", []) if str(a).strip()]
        return {"host": str(data.get("host", "")), "apps": apps, "time": float(data.get("time", 0))}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"host": "", "apps": [], "time": 0.0}


def save_apps(data_dir, host: str, apps: list, now: float | None = None) -> None:
    path = Path(data_dir) / APPS
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"host": host, "apps": list(apps), "time": time.time() if now is None else now}),
                   encoding="utf-8")
    safe_fs.replace(tmp, path)


def stale(data_dir, now: float | None = None) -> bool:
    cached = load_apps(data_dir)
    return (time.time() if now is None else now) - cached["time"] > REFRESH_EVERY


# -- CartShelf's side: the shelf, its games, the launch ------------------------------------------------------------------

def is_set_up(data_dir) -> bool:
    return bool(load(data_dir)["paired"])


def setup(cfg) -> bool:
    """Call once at start-up, before the library cache is read (App.__init__): when Moonlight is set up, the
    system is registered so the quick-start cache can read its games back. Returns whether it is."""
    if is_set_up(cfg.data_dir):
        EXTRA[MOONLIGHT_SYSTEM.id] = MOONLIGHT_SYSTEM
        return True
    EXTRA.pop(MOONLIGHT_SYSTEM.id, None)
    return False


def visible_systems(systems, data_dir) -> tuple:
    """The handheld's system list, plus the Moonlight shelf at the END when it is set up (a user who never set it
    up sees exactly the list they had)."""
    systems = tuple(systems)
    if is_set_up(data_dir) and not any(s.id == MOONLIGHT_SYSTEM.id for s in systems):
        return systems + (MOONLIGHT_SYSTEM,)
    return systems


def games(data_dir) -> dict:
    """library.scan source: {"moonlight": [LinkGame]} from the cached apps. Reads two small files, no network."""
    if not is_set_up(data_dir):
        return {}
    cached = load_apps(data_dir)
    host = load(data_dir)["host"]
    if cached["host"] != host:
        return {}
    folder = Path(data_dir) / "moonlight"
    out = [LinkGame(MOONLIGHT_SYSTEM, folder / f"{_safe(name)}.moonlight", name, None, f"moonlight:{name}")
           for name in cached["apps"]]
    out.sort(key=lambda g: g.title.casefold())
    return {MOONLIGHT_SYSTEM.id: out} if out else {}


def source(data_dir):
    """A library.scan source for App.sources (handheld hook)."""
    def moonlight_games():
        return games(data_dir)
    return moonlight_games


_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _safe(name: str) -> str:
    return _BAD.sub("_", name).strip(" .") or "app"


def app_name(game) -> str:
    """The Sunshine app a game stands for: its key after "moonlight:"."""
    key = getattr(game, "key", "")
    return key.split(":", 1)[1] if key.startswith("moonlight:") else getattr(game, "title", "")


def plan(cfg, game) -> list:
    """launcher.plan for a Moonlight game: the stream command, or [NO_EMULATOR, message] when it can't run.
    Uses launcher.NO_EMULATOR's convention so the app shows the message as a toast."""
    from .launcher import NO_EMULATOR, Command
    data_dir = cfg.data_dir
    settings = load(data_dir)
    if not settings["paired"]:
        return [NO_EMULATOR, "Moonlight isn't set up (START > Accounts > Moonlight streaming)"]
    client = find_client(settings)
    if not client:
        return [NO_EMULATOR, explain(-1, "")]
    if not reachable(settings["host"], timeout=1.0):    # at most a second, and only when the PC is off
        return [NO_EMULATOR, "Can't reach the PC (is it on, with Sunshine running?)"]
    return Command(stream_command(client, data_dir, settings, app_name(game)))


def preflight(cfg, connect=None) -> str:
    """"" when a stream can start, else the message to show (the PC's Sunshine isn't answering)."""
    settings = load(cfg.data_dir)
    if not settings["paired"]:
        return "Moonlight isn't set up"
    if not reachable(settings["host"], connect=connect):
        return "Can't reach the PC (is it on, with Sunshine running?)"
    return ""
