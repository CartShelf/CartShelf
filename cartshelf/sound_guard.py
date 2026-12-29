"""The handheld's sound system, looked at before CartShelf opens the sound device (SP 4, 2026-12-29: WirePlumber had ended, PipeWire had only
its "Dummy Output" left, and CartShelf's next start hung for good in Mix_OpenAudioDevice > snd_pcm_prepare).

PipeWire starts WirePlumber once, at power-on, and nobody starts it again. Without it no program gets connected to an output, and opening
the device waits for ever. pygame opens it with Python's lock held, so a thread around pygame can't help: the whole program stands still.

So, on the handheld only:
  begin()   at the start, on a thread: WirePlumber started again if it is gone, then the device opened once through libasound (ctypes lets
            go of Python's lock while it waits). Runs beside the rest of the start.
  ready()   may pygame open the device? No = CartShelf goes on silent, and the next sound asks again.
  before_game()  WirePlumber gone when a game is about to start: started again first, or the game would stand still in the same place.
  watch()   while and after Bluetooth is switched or a device comes or goes: WirePlumber is started again if it ends within WATCH_S, and
            the volume is what it was. (Found on SP 4: KNULLI's own `knulli-bluetooth disable` ends WirePlumber 0.5.10 in 2 of 5 rounds,
            SIGABRT in malloc; PipeWire's Bluetooth plug-in is suspected.)
  note()    the volume now, kept in RAM: KNULLI's volume keys change only the live one, its setting follows at shutdown. After a crash the
            volume is never above the last one known.
Nothing is ever killed here.
"""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

PROC = Path("/proc")
MANAGER = "/usr/bin/wireplumber"
ON = [False]                 # begin() was called on a handheld
START_WAIT = 1.5             # s the start waits for the thread at most (it began earlier, so mostly 0)
AGAIN = 10.0                 # s between two tries; a try still waiting after this long is given up
MOST = 5                     # tries that never came back: no more after that (each is a stuck thread)
OUTPUT_WAIT = 6.0            # s for the outputs to come back with WirePlumber
WATCH_S = 20.0
NOTE = Path("/var/run/cartshelf-volume")     # the last volume known (gone with a restart: then KNULLI's setting is right)
NOTE_AFTER = 15.0            # s after the start: the volume is asked for once (~0.1 s of work, so not during the start)
_lock = threading.Lock()     # one repair at a time


class _Try:
    def __init__(self):
        self.began, self.ok = time.monotonic(), None
        self.thread = threading.Thread(target=self.work, name="sound-guard", daemon=True)
        self.thread.start()

    def work(self):
        try:
            repair()
            self.ok = opens()
        except Exception:       # noqa: BLE001 - then as before there was a guard
            log.exception("sound check")
            self.ok = True
        took = time.monotonic() - self.began
        log.info("sound device: %s after %.2f s", "answers" if self.ok else "does not open", took)


def note(value) -> None:
    """The handheld's volume is `value` now (after a volume key, a slider, or asked for). Never raises."""
    if not os.path.exists(MANAGER) or not str(value).isdigit():
        return
    try:
        NOTE.write_text(f"{value}\n", encoding="ascii")
    except OSError:
        pass


def noted() -> str:
    try:
        got = NOTE.read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return ""
    return got if got.isdigit() else ""


def _note_later() -> None:
    def ask():
        try:
            note(level())
        except Exception:       # noqa: BLE001 - never more than a log line
            log.exception("volume note")
    t = threading.Timer(NOTE_AFTER, ask)
    t.name, t.daemon = "sound-note", True
    t.start()


_now: list = [None]          # the latest try
_stuck = [0]
_told: list = [None]


def pid_of(name: str) -> int:
    """The first running process with this name, 0 = none. One that has ended but is still listed (a zombie: whoever started it hasn't
    asked how it ended, and here that can be CartShelf itself) is none."""
    try:
        pids = sorted(int(p) for p in os.listdir(PROC) if p.isdigit())
    except OSError:
        return 0
    for pid in pids:
        try:
            if (PROC / str(pid) / "comm").read_text(errors="replace").strip() == name[:15] and not _ended(pid):
                return pid
        except OSError:
            continue
    return 0


def _ended(pid: int) -> bool:
    try:
        stat = (PROC / str(pid) / "stat").read_text(errors="replace")
    except OSError:
        return False
    return stat[stat.rfind(")") + 1:].split()[:1] in (["Z"], ["X"])


def manager_gone() -> bool:
    """PipeWire runs, and WirePlumber, which this system has, does not."""
    return os.path.exists(MANAGER) and not pid_of("wireplumber") and bool(pid_of("pipewire"))


def _env() -> dict:
    """PipeWire's own environment: what WirePlumber had at power-on, so it finds its bus and the volumes it saved
    (they are in its HOME, which is / there: with another one the volume came back at 40 % instead of 0, SP 4)."""
    try:
        raw = (PROC / str(pid_of("pipewire")) / "environ").read_bytes()
        env = dict(x.split("=", 1) for x in raw.decode("utf-8", "surrogateescape").split("\0") if "=" in x)
    except OSError:
        env = {}
    return env if "XDG_RUNTIME_DIR" in env else {**os.environ, **env, "XDG_RUNTIME_DIR": "/var/run"}


def _ask(*cmd, timeout=4.0) -> str:
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,
                              env=dict(os.environ, LANG="C", XDG_RUNTIME_DIR="/var/run")).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def _outputs() -> bool:
    return any(len(f) > 1 and f[1] != "auto_null" for f in (x.split() for x in _ask("pactl", "list", "short", "sinks").splitlines()))


def _settings() -> dict:
    from .device import BatoceraConf, device_conf
    conf = BatoceraConf(device_conf())
    return {"device": conf.get("audio.device") or "auto", "volume": conf.get("audio.volume")}


def level() -> str:
    """The handheld's own volume now; "" = not known, or a Bluetooth speaker has the sound (its volume is another one)."""
    from .device import helper
    if not os.path.exists(MANAGER) or manager_gone() or _ask("pactl", "get-default-sink").startswith("bluez_"):
        return ""
    got = _ask(helper("audio"), "getSystemVolume").strip()
    return got if got.isdigit() else ""


def repair(was: str = "") -> bool:
    """WirePlumber started again if it is gone. True = it was, and the outputs are back. `was`: the volume before."""
    with _lock:
        if not manager_gone():
            return False
        log.warning("WirePlumber isn't running: started again")
        try:
            subprocess.Popen([MANAGER], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_env(),
                             cwd="/", start_new_session=True)
        except OSError as exc:
            log.warning("WirePlumber did not start: %s", exc)
            return False
        end = time.monotonic() + OUTPUT_WAIT
        while not _outputs():
            if time.monotonic() >= end:
                log.warning("WirePlumber runs again, but there is no sound output")
                return False
            time.sleep(0.25)
        from .device import helper
        audio, want = helper("audio"), _settings()
        most = noted() or want["volume"]
        _ask(audio, "set", want["device"], timeout=10)
        now = level()
        if now and was and now != was:
            _ask(audio, "setSystemVolume", was)
        elif now and not was and most.isdigit() and int(now) > int(most):
            _ask(audio, "setSystemVolume", most)       # (WirePlumber keeps the volume itself: this is only so that it's never louder)
        log.info("WirePlumber runs again: volume %s, before %s, last known %s, setting %s", now or "?", was or "?", noted() or "?",
                 want["volume"] or "?")
        return True


def opens() -> bool:
    """The default sound device opened and closed once, as SDL does it. Waits for as long as the sound system does."""
    import ctypes
    try:
        lib = ctypes.CDLL("libasound.so.2")
    except OSError:
        return True                                   # (not this kind of system: pygame finds out by itself)
    lib.snd_pcm_open.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    lib.snd_pcm_set_params.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
    lib.snd_pcm_close.argtypes = [ctypes.c_void_p]
    pcm = ctypes.c_void_p()
    if lib.snd_pcm_open(ctypes.byref(pcm), b"default", 0, 0) < 0:
        return False
    try:                                              # 16 bit little-endian, interleaved, stereo; it ends with snd_pcm_prepare
        return lib.snd_pcm_set_params(pcm, 2, 3, 2, 44100, 1, 50000) >= 0
    finally:
        lib.snd_pcm_close(pcm)


def begin() -> None:
    """Only where PipeWire and WirePlumber make the sound."""
    if not os.path.exists(MANAGER):
        return
    ON[0] = True
    _now[0] = _Try()
    _note_later()


def ready(wait: float = 0.0) -> bool:
    """May pygame open the sound device now? Waits `wait` s at most for a look under way."""
    if not ON[0]:
        return True
    look = _now[0]
    if look.ok is None:
        look.thread.join(wait)
    if look.ok and not manager_gone():
        return True
    if look.ok is None and time.monotonic() - look.began >= AGAIN:
        if _stuck[0] < MOST:
            _stuck[0] += 1
        if _stuck[0] == 1 and look is not _told[0]:
            _told[0] = look
            log.warning("the sound system doesn't answer: CartShelf goes on without sound")
    elif look.ok is None or (look.ok is False and time.monotonic() - look.began < AGAIN):
        return False
    if _stuck[0] < MOST:
        _now[0] = _Try()
    return False


def before_game(wait: float = 4.0) -> bool:
    """A game starts now. Without WirePlumber it would hang while opening its sound (SP 4 2026-12-29: RetroArch had to be killed), so it is
    started again first (about 2 s there; `wait` at most). Costs one look through the running programs when all is well."""
    if not ON[0] or not manager_gone():
        return True
    look = _now[0] = _Try()
    look.thread.join(wait)
    if not look.ok:
        log.warning("the sound system isn't back before the game")
    return bool(look.ok)


def watch(seconds: float = WATCH_S, was: str = "") -> None:
    if not os.path.exists(MANAGER):
        return

    def work():
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if manager_gone():
                try:
                    repair(was)
                except Exception:       # noqa: BLE001 - never more than a log line
                    log.exception("sound after a Bluetooth switch")
                    return
            time.sleep(1.0)
    threading.Thread(target=work, name="sound-watch", daemon=True).start()
