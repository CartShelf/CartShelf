"""The in-game menu's watcher: plain python3 next to a running game (cartshelf-loop.sh starts it beside the game in "Close CartShelf"
mode, App.launch in "Stay open" mode). It reads the pad without taking it, and on a tap of MENU (taps.py) it:
1. checks the gates: the setting is On, a game runs, it isn't a port that keeps MENU for itself, no key is still down, and memory:
   Pause game, MemAvailable at least PAUSED_FLOOR_MB (the game is frozen before the menu builds anything); Keep running,
   MemAvailable (plus a share of free zram swap: a port's own) at least FLOOR_MB and alone HARD_FLOOR_MB (the menu would push the
   game out); under FLOOR_MB an opening is lean (nothing kept after it);
2. freezes the game's processes, keeps the page on screen and draws the first frame at once without pygame: the WHOLE menu over the
   frozen game, dimmed, put together from CartShelf's pre-drawn pieces (kit.compose; owner's pick D, "close to instant"); with a
   missing or older kit, the placeholder (the dimmed game, the panel, a spinner) while draw.py draws the menu with pygame (~1 s);
   then takes the pad. The real light and sound are read beside the first frame and the sliders follow them a moment later;
3. runs the menu (menu.py) with the pad: Up / Down / Left / Right / A / B,
   a MENU tap or B resumes, MENU + START quits, Vol and MENU + Vol change the sound and the light (the volume keys are on the
   pad's device, so Knulli's key service doesn't see them while the pad is taken);
4. waits until no key is down, puts the game's page back byte for byte, gives the pad back and unfreezes the game - ALWAYS, also on
   an error or a signal - and only then does what was chosen: RetroArch's SAVE_STATE / LOAD_STATE / QUIT, or Knulli's way of closing
   any other game. Everything is logged to <data>/ingame.log with the timings (tap -> first pixel, tap -> full menu).
In-game menu "Keep running" (owner 2026-12-03; RUN_KEY): step 2 takes the pad first and freezes nothing, the menu shows on the
hardware layer over the running game (no "Game paused" tag); an opening drawn into fb0 freezes the game anyway (logged).
Owner 2026-12-01 ("pressing the menu button on the SP opens a overlay infront of your game"); the SP proof test the same day.
"""
from __future__ import annotations

import os
import sys
import time

from . import pad as pad_mod, taps

# The menu's modules: loaded once by main() right after the watcher starts, while the game is still loading (owner 2026-12-04,
# "Yes, load at game start (Recommended)": the first opening no longer imports them inside its tap wait, ~0.09 s on the SP; they
# hold ~2 MB all game and no CPU). Importing this module itself stays light (the tap rule and the pad), and _lazy() is still called
# where they are used: tests, and a start whose load failed, load them there.
geom = kit = menu_mod = procs = retroarch = screen = None


def _lazy() -> None:
    """The menu's modules (geom, kit, menu, procs, retroarch, screen, and blend, which kit's put() imports at its first use), once:
    nothing when they are already there. blend came in at the first opening's still part, ~45 ms on the SP (still-part plan
    2026-12-05, cut 1): now it loads here with the rest."""
    global geom, kit, menu_mod, procs, retroarch, screen
    if kit is None:
        from . import blend as _b, geom as _g, kit as _k, menu as _m, procs as _p, retroarch as _r, screen as _s  # noqa: F401
        geom, kit, menu_mod, procs, retroarch, screen = _g, _k, _m, _p, _r, _s


def _loaded(name: str) -> bool:
    """The module is imported already (the timing line says when an opening paid for an import: D, 2026-12-05)."""
    return name in sys.modules


LOG_FILE = [None]          # main: <data>/ingame.log


class _Log:
    """The watcher's log. `logging` (~2.5 MB) is imported at its first line, which comes with a tap, never while waiting: the
    start / end lines are written straight to the file (note)."""

    def _real(self):
        import logging
        lg = logging.getLogger("cartshelf.ingame")
        if LOG_FILE[0] and not logging.getLogger().handlers:
            logging.basicConfig(filename=LOG_FILE[0], level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        return lg

    def info(self, msg, *a):
        self._real().info(msg, *a)

    def warning(self, msg, *a):
        self._real().warning(msg, *a)


log = _Log()


def note(msg: str) -> None:
    """One line in ingame.log without importing logging (the watcher's start and end)."""
    if LOG_FILE[0]:
        try:
            with open(LOG_FILE[0], "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " INFO " + msg + "\n")
        except OSError:
            pass

# The memory gate (swap-aware 2026-12-07: a big port's MENU was refused at MemAvailable 68-69 MB, 12:33-12:34). MemAvailable plus a
# share of the FREE ZRAM swap must reach FLOOR_MB, and MemAvailable alone HARD_FLOOR_MB. Ports that bring their own 768 MB lz4 zram
# (the big ports) sit at ~70-115 MB available by design: the kernel keeps RAM busy and pushes cold
# pages into zram, which MemAvailable doesn't count. An opening itself peaks at ~9 MB (the layer picture; fb0 ~8 MB; tracemalloc on
# the PC with the real kit) + the layer's 1.4 MB from CMA, and the game is frozen while it's open (Keep running: it isn't).
# A quarter of the free zram counts (a page squeezed into lz4 zram still costs about a third to a half of its RAM), at most
# ZRAM_COUNT_MB. Disk swap never counts (an SD card under a frozen game). No zram: FLOOR_MB as before.
# That rule is Keep running's now. Pause game (the default; manager's OK 2026-12-07, after the SP install: a big port's zram was 759 of
# 767 MB used, so its credit was ~2 MB when it mattered): the game is frozen BEFORE the menu builds anything, so the opening only
# needs room for its own ~11 MB peak plus a margin: MemAvailable alone >= PAUSED_FLOOR_MB, no zram credit. Under FLOOR_MB it's lean.
# Each opening under FLOOR_MB logs zram used / total at the tap, and every opening logs a "memory:" line (MemAvailable with the
# menu up = its low point, this process's VmHWM since the tap and VmRSS) so the floor can be tuned from SP numbers.
FLOOR_MB = 80
HARD_FLOOR_MB = 32
PAUSED_FLOOR_MB = 40
ZRAM_SHARE, ZRAM_COUNT_MB = 4, 48
SWAPS = "/proc/swaps"
SELF_STATUS = "/proc/self/status"
CLEAR_REFS = "/proc/self/clear_refs"    # "5" resets this process's VmHWM (Linux 4.0+): the peak since the tap, not since start-up
GPU_SETTLE_S = 0.035      # the game's last frame lands after it's frozen
SPIN_EVERY = 0.08
REPEAT_FIRST, REPEAT_EVERY = 0.4, 0.15     # a held key, as CartShelf's volume-key.sh (FIRST 0.4, EVERY 0.15)
ALL_UP_S = 3.0
PAGE_COPY = "/tmp/cartshelf-ingame-page.raw"
SETTING = "ingame_menu"
SLEEP_CMD = ["knulli-suspend"]          # what Knulli's power button runs on a short press (SP operator, 2026-12-01)
# Sleep: from the game running again to the suspend. 0.5 s was too short (SP test 2026-12-03, RetroArch: "Freezing of tasks failed
# ... retroarch D", stuck in a FUSE openat). RetroArch's SRAM autosave (autosave_interval 10) is overdue after the freeze and runs as
# soon as the game does; /userdata is FUSE exFAT (mount.exfat), and the kernel freezes that daemon with the rest of user space, so a
# write still in flight then can never finish and the freeze gives up after 20 s. 2 s covers the overdue write (one SRAM file:
# open + write + close, each a trip through mount.exfat) with room to spare; then up to SLEEP_IO_WAIT_S more until no process of
# the game waits on the disk (state D, two reads in a row), then `sync`, so the kernel's own sync before the freeze has nothing left.
# The owner sees the game run ~2 s after Sleep before the screen goes dark.
SLEEP_SETTLE_S = 2.0
SLEEP_IO_WAIT_S = 5.0
IO_POLL_S = 0.1
SYNC_CMD = ["sync"]
SYNC_WAIT_S = 10.0        # (a sync stuck on a dead card: logged, the suspend goes ahead; never waited on for ever)
# A refused suspend (the kernel restarts every task and pm-suspend's resume hooks light the screen again) is tried once more, after
# the same settle, only if the game is still there, running (not frozen by a menu opened meanwhile) and no other suspend runs.
SLEEP_RETRIES = 1
SLEPT_MIN_S = 0.5         # CLOCK_BOOTTIME - CLOCK_MONOTONIC grew at least this much: the SP really slept
SUSPEND_STATS = ("/sys/power/suspend_stats", "/sys/kernel/debug/suspend_stats")   # (5.x sysfs folder; 4.9's debugfs file)
SUSPEND_LOCK = "/var/run/knulli-suspend.lock"   # knulli-suspend holds it (flock) from its start to after the wake
LOCKS = "/proc/locks"


def suspend_started(lock: str = SUSPEND_LOCK, locks: str = LOCKS) -> bool:
    """True while knulli-suspend runs: a power press, a lid close or Knulli's idle suspend all go through it, and it holds a flock
    on SUSPEND_LOCK the whole time. Read-only: /proc/locks lists the lock by device:inode. Nothing is locked here, so a real
    suspend is never refused. The open menu checks this on each pass (fix 2026-12-03): with the game frozen a suspend can't
    finish in a Weston port (the frozen seatd can't answer the kernel's console switch), so the menu closes and the game runs."""
    try:
        st = os.stat(lock)
        with open(locks, encoding="ascii", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return False
    dev = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}" if hasattr(os, "major") else None
    for line in lines:
        for tok in line.split():
            if tok.count(":") == 2:            # MAJ:MIN:INODE (the line's other fields have no two colons)
                where, _, ino = tok.rpartition(":")
                if ino.isdigit() and int(ino) == st.st_ino and (dev is None or where == dev):
                    return True
    return False


def slept_so_far():
    """Seconds spent suspended since boot (CLOCK_BOOTTIME counts them, CLOCK_MONOTONIC doesn't); None where there's no such clock."""
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)
    except (AttributeError, OSError):
        return None


def suspend_stats(paths=SUSPEND_STATS) -> dict:
    """The kernel's suspend counters (success, fail, failed_freeze, ..., last_failed_step / _errno / _dev): the sysfs folder of
    newer kernels or 4.9's debugfs file ("fail: 1", "  last_failed_step:\tfreeze"). {} when neither can be read."""
    for p in paths:
        try:
            if os.path.isdir(p):
                out = {}
                for name in os.listdir(p):
                    with open(os.path.join(p, name), encoding="ascii", errors="replace") as f:
                        out[name] = f.read().strip()
                return out
            with open(p, encoding="ascii", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        out = {}
        for line in text.splitlines():
            key, sep, val = line.strip().partition(":")
            if sep and key and " " not in key:
                out[key] = val.strip()
        return out
    return {}


def refusal(before: dict, after: dict) -> tuple:
    """(counted, why) for a suspend that didn't sleep: counted True when the kernel's failure counters grew, False when they can be
    read and didn't (knulli-suspend chose not to), None when they can't be read."""
    if not before or not after:
        return None, "the kernel's suspend_stats can't be read"
    num = lambda d, k: int(d[k]) if d.get(k, "").isdigit() else 0      # noqa: E731
    grew = [f"{k} +{num(after, k) - num(before, k)}" for k in sorted(after) if k.startswith("fail") and num(after, k) > num(before, k)]
    if not grew:
        return False, "no failure counted by the kernel"
    last = ", ".join(f"{k[len('last_failed_'):]} {after[k]}" for k in ("last_failed_step", "last_failed_errno", "last_failed_dev")
                     if after.get(k))
    return True, ", ".join(grew) + (f"; last {last}" if last else "")


LOG_NAME = "ingame.log"
LOG_MAX = 256 * 1024


def _config_word(data_dir, key: str) -> str:
    """What config.json's `key` is set to, read without the json module (it is checked before the watcher waits: nothing extra in
    memory): "true", "false", or "" (never set, another value, or unreadable)."""
    try:
        with open(os.path.join(str(data_dir), "config.json"), encoding="utf-8") as f:
            text = f.read()
    except (OSError, ValueError):
        return ""
    i = text.find('"' + key + '"')
    if i < 0:
        return ""
    rest = text[i + len(key) + 2:].lstrip()
    if not rest.startswith(":"):
        return ""
    rest = rest[1:].lstrip()
    return "false" if rest.startswith("false") else "true" if rest.startswith("true") else ""


def config_true(data_dir, key: str) -> bool:
    """A config.json switch that is On when never set or unreadable: only `"key": false` turns it off."""
    return _config_word(data_dir, key) != "false"


def config_set(data_dir, key: str) -> bool:
    """A config.json switch that is Off when never set or unreadable: only `"key": true` turns it on."""
    return _config_word(data_dir, key) == "true"


def setting_on(data_dir) -> bool:
    """config.json "ingame_menu" (System > Advanced > In-game menu)."""
    return config_true(data_dir, SETTING)


# The game behind the open menu (owner 2026-12-03, for once the menu was on the hardware layer): Pause game (the default: frozen,
# as always) or Keep running: the game, its sound and its frames carry on under the layer while the controls are the menu's (the
# pad taken before anything is drawn), a little CPU while it is open (the menu's own loop) and none after. Drawn into fb0 (the
# layer refused, its hidden setting, no kit) the menu would be painted over by the game's next frame, so such an opening pauses
# anyway and says so in the log. Sleep, Quit, Save / Load state already run with the game running (after the menu closes).
RUN_KEY = "ingame_keep_running"


def keep_running(data_dir) -> bool:
    """config.json "ingame_keep_running" (In-game menu: Keep running); read at each opening."""
    return config_set(data_dir, RUN_KEY)


# The menu on the hardware layer (layer.py): each opening that the layer refuses uses fb0 instead; after LAYER_FAILS_MAX of them
# since power-on (a mark in /tmp, gone at reboot) every opening uses fb0. Hidden setting: config.json "ingame_layer": false = fb0.
LAYER_KEY = "ingame_layer"
LAYER_FAILS = "/tmp/cartshelf-ingame-layer-refused"      # (not the name up to 0.9.21: that one also counted openings without memory)
LAYER_FAILS_MAX = 2

# The volume / brightness card over a game (levelbar.py). While this watcher can show it, its pid is in LEVEL_BAR_MARK and
# device/knulli/volume-key.sh skips RetroArch's own "Volume N%" message (manager, 2026-12-04: the card replaces it). The script only
# believes a mark whose pid is a live cartshelf.ingame.watcher, so a mark left behind (kill -9) never silences RetroArch for good;
# /var/run is emptied at boot too. BAR_KIT = kit.FOLDER / levelbar.KIT, checked without importing either (a test keeps them equal).
LEVEL_BAR_MARK = "/var/run/cartshelf-level-bar"
BAR_KIT = os.path.join("ingame", "levels.kit")


def mem_mb(path: str = "/proc/meminfo"):
    try:
        with open(path) as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def zram_mb(path: str = SWAPS):
    """(used, total) zram swap in MB (/proc/swaps: Filename Type Size Used Priority, in kB); None without any. Disk swap never
    counts."""
    used = total = 0
    seen = False
    try:
        with open(path) as f:
            lines = f.read().splitlines()[1:]
    except OSError:
        return None
    for line in lines:
        parts = line.split()
        if len(parts) >= 4 and os.path.basename(parts[0]).startswith("zram"):
            try:
                size, u = int(parts[2]), int(parts[3])
            except ValueError:
                continue
            total, used, seen = total + size, used + min(u, size), True
    return (used // 1024, total // 1024) if seen else None


def zram_free_mb(path: str = SWAPS) -> int:
    """Free zram swap in MB; 0 without any. Disk swap never counts."""
    z = zram_mb(path)
    return 0 if z is None else z[1] - z[0]


def vm_mb(path: str = SELF_STATUS) -> dict:
    """{"VmHWM": MB, "VmRSS": MB} of this process (those found), for the "memory:" line."""
    got = {}
    try:
        with open(path) as f:
            for line in f:
                key = line.split(":", 1)[0]
                if key in ("VmHWM", "VmRSS"):
                    got[key] = int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return got


def headroom(meminfo: str = "/proc/meminfo", swaps: str = SWAPS) -> tuple:
    """(MemAvailable MB or None, the MB of free zram swap counted with it: a ZRAM_SHARE-th, at most ZRAM_COUNT_MB). /proc/swaps is
    only read when MemAvailable alone is under FLOOR_MB."""
    m = mem_mb(meminfo)
    if m is None or m >= FLOOR_MB:
        return m, 0
    return m, min(zram_free_mb(swaps) // ZRAM_SHARE, ZRAM_COUNT_MB)


def cma_kb(path: str = "/proc/meminfo") -> str:
    """CmaFree for the log at a layer opening (G2: ~2 MB free under RetroArch, yet the ION buffer came from its own region)."""
    try:
        with open(path) as f:
            for line in f:
                if line.startswith("CmaFree:"):
                    return f"CmaFree {int(line.split()[1])} kB"
    except (OSError, ValueError, IndexError):
        pass
    return "CmaFree ?"


class Drawer:
    """The full menu's drawing child (draw.py): send it views, hear when a frame is on screen."""

    def __init__(self, args: list, spawn=None):
        import subprocess
        self.p = (spawn or subprocess.Popen)(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self._buf = b""

    def send(self, view: dict) -> bool:
        try:
            import json
            self.p.stdin.write((json.dumps(view) + "\n").encode("utf-8"))
            return True
        except (OSError, ValueError):
            return False

    def lines(self) -> list:
        """What the child said since last time (never waits)."""
        import select
        fd = self.p.stdout.fileno()
        try:
            while select.select([fd], [], [], 0)[0]:
                got = os.read(fd, 4096)
                if not got:
                    break
                self._buf += got
        except (OSError, ValueError):
            pass
        out, _, self._buf = self._buf.rpartition(b"\n")
        return [ln.decode("utf-8", "replace") for ln in out.split(b"\n") if ln] if out else []

    def stop(self) -> None:
        import subprocess
        try:
            self.p.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.p.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait(timeout=1.0)


class Levels:
    """The screen's light and the sound, the way CartShelf sets them (device.Device)."""

    def __init__(self, data_dir):
        from ..device import Device
        from pathlib import Path
        self.device = Device(Path(data_dir), live=True)

    def read(self) -> tuple:
        light = self.device.live_brightness()
        return (light if light is not None else 50), self.device.volume()

    def set(self, key: str, value: int) -> None:
        if key == "brightness":
            self.device.set_brightness(value)
        else:
            self.device.set_volume(value)


def _write_json(path, data) -> None:
    import json
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        from .. import safe_fs
        safe_fs.replace(tmp, path)
    except OSError as exc:
        log.warning("%s not written: %s", path.name, exc)


def _wireless(net: str, name: str) -> bool:
    """A Wi-Fi interface whatever its name (SP 1 2026-12-19: "rename_wlan0" read as no Wi-Fi): the kernel's wireless/ or
    phy80211 entry, else a name with "wlan" in it or starting "wlp"."""
    if os.path.exists(os.path.join(net, name, "wireless")) or os.path.exists(os.path.join(net, name, "phy80211")):
        return True
    return "wlan" in name or name.startswith("wlp")


def wifi_up(net: str = "/sys/class/net") -> bool:
    try:
        names = [n for n in os.listdir(net) if _wireless(net, n)]
    except OSError:
        return False
    for n in names:
        try:
            with open(os.path.join(net, n, "operstate")) as f:
                if f.read().strip() == "up":
                    return True
        except OSError:
            pass
    return False


REFRESH_EVERY_S = 120          # at most one RA call per 2 min (polite; the owner's "in the background")


class _MemStore:
    """ra_progress.fetch_game_detail saves through a store: here only kept in memory (CartShelf writes its own cache)."""

    def __init__(self):
        self.saved = None

    def save_game(self, user, game_id, title, achievements):
        self.saved = {"user": user, "ra_id": int(game_id), "title": title, "achievements": achievements}


class AchState:
    """The Achievements tab while the menu is open: its drawn pieces (from the cache, else drawn by a child the first time) and,
    for RetroAchievements, one fetch in the background when the tab opens (owner: "Yes" on opening the tab only; Wi-Fi only,
    above the memory floor; never while the game plays; the key is never logged). A list CartShelf has saved is refreshed at most
    every REFRESH_EVERY_S; a game with none yet is fetched whenever the tab opens, with "Loading..." meanwhile, else one line
    saying why not (ach["status"]: kit.ACH_WORDS). Every fetch, and every reason for none, is a line in ingame.log."""

    def __init__(self, watcher, ach, spawn=None, get=None):
        self.w, self.ach = watcher, (dict(ach) if isinstance(ach, dict) else None)
        self.pieces, self.child, self.job, self.fresh = None, None, None, None
        self._buf, self._changed, self._opened = b"", False, False
        self.spawn, self.get = spawn, get
        if self.ach is not None and self.ach.get("source") == "ra":
            self.ach["updated"] = self._updated_words(self.ach.get("fetched_at"))

    @staticmethod
    def _updated_words(t) -> str:
        if not t:
            return ""
        words = retroarch.age_words(float(t))
        return "Updated" if words == "Just now" else f"Updated {words}"

    def opened(self) -> None:
        if self._opened or self.ach is None:
            return
        self._opened = True
        self._load_or_draw()
        if self.ach.get("source") == "ra":
            self._refresh()

    def _load_or_draw(self) -> None:
        if not self.ach.get("items"):
            return
        path = kit.ach_kit_path(self.w.data, self.ach)
        got, meta = kit.load_kit(path)
        if got and meta.get("hash") == kit.ach_hash(self.ach):
            self.pieces, self._changed = got, True
            return
        src = kit.folder(self.w.data) / "ach-now.json"
        _write_json(src, {"ach": self.ach})
        try:
            import subprocess
            spawn = self.spawn or (lambda args: subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                                 stderr=subprocess.DEVNULL, bufsize=0))
            self.child = (path, spawn([self.w.py, "-m", "cartshelf.ingame.draw", "--achkit", str(src), str(path)]))
            log.info("achievements: drawing their pieces (first time for this list)")
        except OSError as exc:
            log.warning("achievements: not drawn: %s", exc)

    def _why_not(self, status: str, line: str, *args) -> None:
        log.info("achievements: game %s: " + line, self.ach.get("ra_id"), *args)
        if not self.ach.get("items"):
            self.ach["status"] = status         # (a saved list stays on screen: the reason is only logged)
            self._changed = True

    def _refresh(self) -> None:
        import json
        from pathlib import Path as _P
        empty = not self.ach.get("items")
        pace = kit.folder(self.w.data) / "ach-refresh.json"
        if not empty:
            try:
                last = json.loads(pace.read_text(encoding="utf-8")).get("t", 0)
            except (OSError, ValueError, AttributeError):
                last = 0
            if time.time() - float(last or 0) < REFRESH_EVERY_S:
                log.info("achievements: game %s: the saved list (refreshed less than %d s ago)", self.ach.get("ra_id"),
                         REFRESH_EVERY_S)
                return
        user = str(self.ach.get("user") or "")
        try:
            from .. import ra_progress
            key = ra_progress.load_credentials(_P(self.ach.get("accounts") or ""))[1]
        except Exception:                   # noqa: BLE001 - as no key
            key = ""
        if not user or not key or not self.ach.get("ra_id"):
            return self._why_not("no_key", "no RetroAchievements %s on CartShelf: no fetch", "user" if not user else "key")
        if not wifi_up(getattr(self.w, "net", "/sys/class/net")):
            return self._why_not("no_wifi", "no Wi-Fi: no fetch")
        m = mem_mb(self.w.meminfo)
        if m is not None and m < FLOOR_MB + 40:
            return self._why_not("memory", "MemAvailable %s MB: no fetch", m)
        _write_json(pace, {"t": time.time()})
        if empty:
            self.ach["status"] = "loading"
            self._changed = True
        rid, get = int(self.ach["ra_id"]), self.get
        out = {}
        log.info("achievements: game %s: fetching (%s)", rid, "none saved yet" if empty else "a refresh")

        def work():
            try:
                client = ra_progress.RAClient(user, key, **({"get": get} if get else {}))
                store = _MemStore()
                ra_progress.fetch_game_detail(client, store, rid)
                out["saved"] = store.saved
            except Exception as exc:          # noqa: BLE001 - RAError texts never hold the key; the saved list stays
                out["error"] = type(exc).__name__
        import threading
        self.job = (threading.Thread(target=work, name="ingame-ach", daemon=True), out)
        self.job[0].start()

    def poll(self) -> bool:
        """True when something new is there to draw."""
        new = self._changed
        self._changed = False
        if self.child is not None:
            path, proc = self.child
            done = proc.poll() is not None
            if done:
                self.child = None
                got, meta = kit.load_kit(path)
                if got and meta.get("hash") == kit.ach_hash(self.ach or {}):
                    self.pieces, new = got, True
        if self.job is not None and not self.job[0].is_alive():
            saved, error = self.job[1].get("saved"), self.job[1].get("error")
            self.job = None
            if saved:
                new = self._take(saved) or new
            else:
                self._why_not("failed", "the fetch failed: %s", error or "no answer")
                new = True
        return new

    def _take(self, saved: dict) -> bool:
        items = [{"id": str(a.get("id")), "title": a.get("title", ""), "desc": a.get("description", ""), "earned": bool(a.get("earned")),
                  "date": str(a.get("earned") or "")[:10], "hard": bool(a.get("hardcore")), "points": a.get("points")}
                 for a in saved.get("achievements") or [] if isinstance(a, dict)]
        old = self.ach.get("items") or []
        self.fresh = saved
        same_list = [(a["id"], a["title"], a["desc"], a.get("points")) for a in items] == \
            [(a.get("id"), a.get("title"), a.get("desc"), a.get("points")) for a in old]
        newly = sum(1 for a, b in zip(items, old) if a["earned"] and not b.get("earned")) if same_list else 0
        self.ach = {**self.ach, "items": items, "updated": "Updated", "status": "" if items else "none"}
        log.info("achievements: game %s: fetched %d (%s)", self.ach.get("ra_id"), len(items),
                 f"{newly} newly earned" if same_list else "a new list")
        if not same_list:
            self.pieces = None
            self._load_or_draw()
        return True

    def stop(self) -> None:
        if self.child is not None:
            try:
                self.child[1].terminate()
            except OSError:
                pass
            self.child = None


class LevelsJob:
    """Levels.read() (~70 ms on the SP: knulli-audio) beside the first frame; `take` gives the result once. `make` gives the
    Levels object (or None): the game's first opening makes it here too, so its import of cartshelf.device and the settings read
    stay off the main thread (2026-12-04: the first "menu data" was 69 / 106 ms, later ones 8)."""

    def __init__(self, make):
        import threading
        self.result, self._done, self._given = None, threading.Event(), False

        def work():
            try:
                levels = make()
                if levels is not None:
                    self.result = levels.read()
            except Exception as exc:          # noqa: BLE001
                log.warning("levels: %s", exc)
            self._done.set()
        threading.Thread(target=work, name="ingame-levels", daemon=True).start()

    def take(self):
        if self._given or not self._done.is_set() or self.result is None:
            return None
        self._given = True
        return tuple(self.result)

    def cancel(self) -> None:
        self._given = True


def _minute():
    """Which minute it is (the menu's clock is read again when this changes)."""
    t = time.localtime()
    return t.tm_yday, t.tm_hour, t.tm_min


def first_frame(saved: bytes, info: dict, pieces: dict, nrows: int, animate: bool = True) -> bytearray:
    """The frozen game dimmed as the menu's backdrop, the panel, the rows' outlines, the pre-drawn pieces and the spinner's first frame."""
    _lazy()
    stride, w, h = info["stride"], info["xres"], info["yres"]
    buf = screen.backdrop(saved, stride, w, h)
    widths = (70, 92, 96, 98, 76, 52, 88)
    for i in range(nrows):
        y = kit.ROW_TOP + i * kit.ROW_PITCH
        screen.fill(buf, stride, 44, y - 7, widths[i % len(widths)], 12, (44, 46, 56))
        screen.fill(buf, stride, 24, y + 15, screen.PANEL_W - 48, 1, (34, 35, 44))
    for name, x, y in kit.placements(pieces, w, h):
        pw, ph, _ = pieces[name]
        if 0 <= x and x + pw <= w and 0 <= y and y + ph <= h:
            kit.put(buf, stride, x, y, pieces[name])           # (themed kits keep their pieces see-through)
    if not animate and "loading" in pieces:                   # CartShelf's one Animations setting Off: a still "Loading..."
        lw, lh, _ = pieces["loading"]
        sx, sy = kit.spinner_at(rows=nrows)
        kit.put(buf, stride, sx + kit.SPIN // 2 - lw // 2, sy + kit.SPIN // 2 - lh // 2, pieces["loading"])
    elif "spin0" in pieces:
        sx, sy = kit.spinner_at(rows=nrows)
        kit.put(buf, stride, sx, sy, pieces["spin0"])
    return buf


def menu_mod_rewind_start() -> int:
    from . import menu
    return menu.REWIND_START


class Watcher:
    def __init__(self, data_dir, pad=None, proc: str = "/proc", fb: str = "/dev/fb0", kill=os.kill, levels=None,
                 drawer=None, ra=None, run=None, meminfo: str = "/proc/meminfo", page_copy: str = PAGE_COPY,
                 py: str = sys.executable, screen_info=None, saves: str | None = None, suspend_lock: str = SUSPEND_LOCK,
                 locks: str = LOCKS, slept=slept_so_far, stats_paths=SUSPEND_STATS, layer_open=None,
                 layer_fails: str = LAYER_FAILS, bar_layer_open=None, bar_kw=None, bar_mark: str | None = None,
                 swaps: str = SWAPS, self_status: str = SELF_STATUS, clear_refs: str = CLEAR_REFS, layer=None, conf_path=None):
        self.data = data_dir
        self.layer = layer                     # the button layer (remap.Runner) of this game, else None   # (a str from main: pathlib isn't imported while waiting)
        self.ctl_live = None                   # the Controls tab as last changed in this game (owner 12-18/12-19, Hollow Knight: reopening
                                               # the menu showed the start-of-game mapping again and closing it put that back on the layer)
        self.conf_path = conf_path             # knulli.conf (tests: a temporary one); None = device.DEVICE_CONFS
        self.rewinding = None
        self.swaps, self.self_status, self.clear_refs = swaps, self_status, clear_refs
        self.lean = False                      # this opening got through the memory gate under FLOOR_MB (Pause game: >= PAUSED_FLOOR_MB;
                                               # Keep running: with zram counted): its layer picture's still part isn't kept after
                                               # it (1.8 MB less held while the game plays)
        self.run_now = False                   # Keep running, as read by this opening's gates (open() uses the same answer)
        self.tap_mem = None                    # MemAvailable MB at this opening's gate (the "memory:" line)
        self.closing = None                    # after a Quit: the layer that still shows the menu, until the game is gone (closed())
        self.layer_open, self.layer_fails = layer_open, layer_fails     # (None: layer.Layer.open where /dev/disp exists)
        self.layer_split = None                # (the last _layer(): the import was its first, its ms, the open's ms)
        self.suspend_lock, self.locks = suspend_lock, locks
        self.slept, self.stats_paths = slept, stats_paths
        self.pad = pad
        self.proc, self.fb, self.kill, self.meminfo, self.page_copy, self.py = proc, fb, kill, meminfo, page_copy, py
        self._levels, self.levels = levels, None
        self._levels_lock = None               # (made at the first opening: threading isn't imported while waiting)
        self.make_drawer = drawer or (lambda args: Drawer(args))
        self._ra, self._run, self.screen_info, self.saves = ra, run, screen_info, saves
        self.prefetched = None                 # (when, /proc table, kits): read in the 0.1 s after a MENU release
        self.still = None                      # (this game's key, kit.keep(...)): the layer picture's still part, made at the
                                               # game's first opening and kept for its later ones (plain bytes: no CPU in play)
        self.parent = os.getppid() if hasattr(os, "getppid") else None
        self.timings: list = []
        self.known = (50, 50)                  # the last light and sound seen (the first frame shows them)
        self.rewind_s = menu_mod_rewind_start()  # Rewind's "how far" (menu.REWIND_S), as last chosen
        self.last_loaded: dict = {}            # rom -> the slot loaded last from the menu (Load state starts there next time)
        self.top_slot: dict = {}               # rom -> the highest slot seen (the menu's save steps down past it)
        self.save_notice: dict = {}            # rom -> a help key: the last save missed its slot; the next menu says so, once
        self.bar_layer_open, self.bar_kw = bar_layer_open, dict(bar_kw or {})   # (tests: a fake layer, fake level reads)
        self.bar = None                        # the volume / brightness card over the game (levelbar.Bar), made at the first
        self.bar_tried = False                 # volume key press (none: the setting is Off, fb0 only, or no kit)
        self.bar_mark, self.marked = bar_mark, False    # (main: LEVEL_BAR_MARK; None = no mark, as in tests)
        self.menu_open = False                 # an opening is under way (Keep running: the game isn't frozen, so Sleep's
                                               # second try looks here too)

    # -- the waiting loop -------------------------------------------------------------------------------------------------------

    def run(self, until=None) -> None:
        # Owner: "As little overhead as possible". While the game plays this only sleeps in select() on the pad: no timeout, no
        # periodic wake-up, no disk, no log. It wakes for a key (and, after a MENU release, once more 0.1 s later to decide the
        # tap). If its starter dies, the kernel sends SIGTERM (PR_SET_PDEATHSIG, main): nothing needs checking.
        # The volume / brightness card (levelbar.py) only adds wake-ups while it is up or a level read is due after a press.
        rule, tap_wall = taps.TapRule(), None
        from . import stranded                             # (a killed start file: looked at after a press only, no wake-ups of its own)
        look = stranded.Look(self.proc)
        self.mark()                                        # (once, as the game starts: config.json + two stats)
        try:
            while until is None or not until():
                if self.parent is not None and os.getppid() != self.parent:
                    log.info("the game's starter is gone: the watcher ends")
                    return
                now = time.monotonic()
                wakes = [w for w in (rule.wake_at(), self.bar.wake_at() if self.bar is not None else None) if w is not None]
                if self.pad.wait(max(0.0, min(wakes) - now) if wakes else None):
                    for mono, wall, code, value in self.pad.events():
                        rule.feed(mono, code, value)
                        if code == taps.MENU and value == 0:
                            tap_wall = wall
                            if rule.candidate():           # it may be a tap: read what the menu needs during the 0.1 s wait
                                self.prefetch()
                        elif code in (pad_mod.VOL_UP, pad_mod.VOL_DOWN) and value in (0, 1):
                            self.level_key(code == pad_mod.VOL_UP, value == 1, rule.down)
                if self.bar is not None:
                    self.bar.tick()
                    if self.marked and self.bar.disabled:
                        self.unmark()                      # (refused: RetroArch's own message shows the level again)
                look.woke()
                if rule.due(time.monotonic()):
                    self.open(tap_wall)
                elif rule.wake_at() is None:
                    self.prefetched = None                 # (a hold or a chord: what was read goes)
        finally:
            if self.bar is not None:
                self.bar.close()
            self.unmark()

    def level_key(self, up: bool, down: bool, menu_down: bool) -> None:
        """A volume key over the running game: the card shows the volume, or the brightness with MENU held (Knulli changes the
        level itself: volume-key.sh). MENU + Vol is never a MENU tap (taps.py: another key in the press)."""
        if self.bar is None:
            if self.bar_tried:
                return
            self.bar_tried = True
            self.bar = self.make_bar()
            if self.bar is None:
                return
        if down:
            self.bar.press("brightness" if menu_down else "volume", up)
        else:
            self.bar.release()

    def bar_possible(self, say: bool = False) -> bool:
        """Can this game have the card? Not when the In-game menu is Off, the layer isn't used (the hidden setting, the boot's
        refusals, no display engine) or there is no levels.kit (CartShelf draws it before the game). Cheap: config.json, the
        refusals' mark, two stats; nothing imported."""
        if not setting_on(self.data) or not config_true(self.data, LAYER_KEY) or self._layer_fails() >= LAYER_FAILS_MAX:
            return False
        if self.layer_open is None and not (os.path.exists("/dev/disp") and self._layer_here()):
            return False
        if not os.path.exists(os.path.join(str(self.data), BAR_KIT)):
            if say:
                log.info("level card: no %s: none in this game", os.path.basename(BAR_KIT))
            return False
        return True

    def make_bar(self):
        """The card, or None (bar_possible). None also takes the mark away: RetroArch's own message shows the level again."""
        if not self.bar_possible(say=True):
            self.unmark()
            return None
        _lazy()
        from . import layer, levelbar
        opener = self.bar_layer_open or (lambda w, h: layer.Layer.open(w, h))
        return levelbar.Bar(self.data, opener, log=log, **self.bar_kw)

    def mark(self) -> None:
        """This watcher's pid in the mark (bar_mark) when the card can show: volume-key.sh leaves RetroArch's message out."""
        if not self.bar_mark or not self.bar_possible():
            return
        tmp = self.bar_mark + ".tmp"
        try:
            with open(tmp, "w", encoding="ascii", newline="\n") as f:
                f.write(f"{os.getpid()}\n")
            from .. import safe_fs                      # (os + logging only: nothing heavy while the game plays)
            safe_fs.replace(tmp, self.bar_mark)
            self.marked = True
        except OSError as exc:
            log.warning("level card: mark not written (%s): RetroArch's own level message stays", exc)

    def unmark(self) -> None:
        """The mark away (the card was refused, or the watcher ends): only if it still names this watcher."""
        if not self.marked:
            return
        self.marked = False
        try:
            with open(self.bar_mark, encoding="ascii") as f:
                if f.read().strip() != str(os.getpid()):
                    return
            os.unlink(self.bar_mark)
        except OSError:
            pass

    # -- one opening ------------------------------------------------------------------------------------------------------------

    def prefetch(self) -> None:
        """The slow reads of an opening (every process, ~2 MB of pieces), done in the 0.1 s the tap rule waits after a MENU release
        that may be a tap: only then, never during plain play (SP timing test: ~290 ms from a tap to the menu). Only reads: the
        layer's still part is made after the freeze (G3c: made here, it held up the tap's decision to 235-280 ms)."""
        _lazy()
        t0 = time.monotonic()
        try:
            got = (procs.table(self.proc), self.kits())
            now = time.monotonic()
            self.prefetched = (now, got[0], got[1], 1000 * (now - t0))   # (its own time: the timing line's "prefetch", D 2026-12-05)
        except Exception as exc:          # noqa: BLE001 - read again at the opening
            log.warning("prefetch: %s", exc)
            self.prefetched = None

    def still_key(self, t, tree):
        """Which game and which pieces a kept still part belongs to: the game's emulatorlauncher (pid + start time) and the two
        kit files (size + time). Another game, or a kit CartShelf drew again, makes it anew. None: nothing is kept."""
        _lazy()
        try:
            files = tuple((s.st_size, s.st_mtime_ns) for s in (os.stat(kit.file(self.data, n)) for n in (kit.BASE, kit.GAME_KIT)))
            return tree[0], t[tree[0]][1], files
        except (OSError, LookupError, TypeError):
            return None

    def _kept_still(self, key):
        if self.still is not None and key is not None and self.still[0] == key:
            return self.still[1]
        self.still = None                      # (another game's, or none: let it go now)
        return None

    def _take_prefetch(self):
        got, self.prefetched = self.prefetched, None
        return got if got is not None and time.monotonic() - got[0] < 1.0 else None

    def gates(self, table=None):
        """(tree table, tree, kind) when the menu may open now, else None (and why, in the log)."""
        _lazy()
        if not setting_on(self.data):
            log.info("tap: In-game menu is Off")
            return None
        t = table if table is not None else procs.table(self.proc)
        tree = procs.game_tree(t)
        if not tree:
            self.still = None                  # (the game is gone: what was kept for it goes)
            log.info("tap: no game running")
            return None
        if procs.skipped(t, tree):
            log.info("tap: this port keeps MENU for itself (its gptokeyb map): left alone")
            return None
        down = self.pad.keys_down()
        if down:
            log.info("tap: keys still down %s: not a tap", sorted(down))
            return None
        run = keep_running(self.data)
        m = mem_mb(self.meminfo)
        zr = zram_mb(self.swaps) if m is not None and m < FLOOR_MB else None    # (/proc/swaps: only when memory is tight)
        zs = f" (zram {zr[0]} of {zr[1]} MB used)" if zr else ""
        if run:
            z = min((zr[1] - zr[0]) // ZRAM_SHARE, ZRAM_COUNT_MB) if zr else 0
            if m is not None and m < HARD_FLOOR_MB:
                log.warning("tap: MemAvailable %s MB < %s MB (the least, swap or not; Keep running)%s: the menu stays shut (the "
                            "game needs it)", m, HARD_FLOOR_MB, zs)
                return None
            if m is not None and m + z < FLOOR_MB:
                if z:
                    log.warning("tap: MemAvailable %s MB + %s MB of free zram swap counted < %s MB (Keep running)%s: the menu "
                                "stays shut (the game needs it)", m, z, FLOOR_MB, zs)
                else:
                    log.warning("tap: MemAvailable %s MB < %s MB (Keep running)%s: the menu stays shut (the game needs it)",
                                m, FLOOR_MB, zs)
                return None
        elif m is not None and m < PAUSED_FLOOR_MB:
            log.warning("tap: MemAvailable %s MB < %s MB with the game paused%s: the menu stays shut (the game needs it)",
                        m, PAUSED_FLOOR_MB, zs)
            return None
        self.run_now, self.tap_mem = run, m
        self.lean = m is not None and m < FLOOR_MB
        if self.lean:
            self.still = None                  # (the kept still part goes now: memory is tight)
            if run:
                log.info("tap: MemAvailable %s MB + %s MB of free zram swap counted >= %s MB (Keep running)%s: opening (lean: "
                         "nothing kept after)", m, z, FLOOR_MB, zs)
            else:
                log.info("tap: MemAvailable %s MB >= %s MB with the game paused%s: opening (lean: nothing kept after)",
                         m, PAUSED_FLOOR_MB, zs)
        try:                                   # this opening's peak, not start-up's: VmHWM from here (the "memory:" line)
            with open(self.clear_refs, "w") as f:
                f.write("5")
        except OSError:
            pass
        return t, tree, procs.kind(t, tree)

    def kits(self) -> tuple:
        """The pre-drawn pieces (base.kit) and this game's header (game.kit), CartShelf made them before the game. Read at each
        opening and let go when the menu closes (owner, 2026-12-01: "Load on first tap": nothing extra held while the game
        plays). Only the first read comes from the card (~2 MB, ~20-40 ms on the SP); later ones come from the kernel's page
        cache, which the game can still take back when it needs the memory."""
        pieces, meta = kit.load_kit(kit.file(self.data, kit.BASE))
        game = kit.load(kit.file(self.data, kit.GAME_KIT))
        return pieces, meta, game

    def open(self, tap_wall=None) -> str | None:
        _lazy()
        if self.bar is not None:
            self.bar.close()                   # (the menu takes the layer: the card goes at once)
        phases, t0 = [], time.time()
        if tap_wall is not None:
            phases.append(("decided", 1000 * (t0 - tap_wall)))
        pre = self._take_prefetch()
        if pre is not None and len(pre) > 3:
            # (part of "decided": the reads in the tap wait. Past 100 ms decided = the reads ran over, or the wake-up came late
            # behind a busy game; sc1 2026-12-05, D)
            phases.append(("prefetch", pre[3]))
        got = self.gates(pre[1] if pre else None)
        if got is None:
            return None
        t, tree, kind = got
        args = procs.launch_args(t, tree)
        pieces, meta, gkit = pre[2] if pre else self.kits()
        header = gkit.get("header")
        if "ach_words" in gkit:                  # this game's own Achievements line (kit.prepare: the version RA supports)
            pieces = {**pieces, "ach_words": gkit["ach_words"]}
        info = kit.game_info(self.data)
        t1 = time.time()
        phases.append(("gates+kit" + (" (prefetched)" if pre else ""), 1000 * (t1 - t0)))
        if self._levels_lock is None:
            import threading
            self._levels_lock = threading.Lock()
        levels = LevelsJob(self._levels_obj)            # the real light and sound, read beside the first frame
        tl = time.time()
        rom = args.get("rom", "")
        slot_list, states, rewind = [], False, True
        if kind == "retroarch":
            states = retroarch.core_has_states(procs.core_path(t, tree))
            rewind = (None if args.get("system", "") in retroarch.NO_REWIND
                      else retroarch.rewind_on(retroarch.config_paths(self.ra_argv(t, tree))))
            slot_list = retroarch.slots(args.get("system", ""), rom, self.saves or retroarch.SAVES) if states else []
            if slot_list:
                self.top_slot[rom] = max(self.top_slot.get(rom, 0), max(n for n, _ in slot_list))
        ts = time.time()
        m = menu_mod.Menu(menu_mod.rows(kind, slot_list, *self.known, now=time.time(), last_loaded=self.last_loaded.get(rom),
                                        states=states, notice=self.save_notice.pop(rom, None) if kind == "retroarch" else None,
                                        rewind=rewind, rewind_s=self.rewind_s))
        ach = info.get("ach") if isinstance(info.get("ach"), dict) else None
        m.ach = list((ach or {}).get("items") or [])
        ctl = info.get("controls")
        if isinstance(ctl, dict):
            m.ctl = self.ctl_for_menu(ctl)
            m.ctl["live"] = self.layer is not None or kind == "retroarch"     # (else a changed button waits for the next start)
            m.csel = m.ctl_first()
            m.ctl_own_rows = {k: v for k, v in gkit.items() if k.startswith("ctl_")}    # (kit.draw_port_pieces)
        self.more_tabs(m, info, kind, args)
        state = AchState(self, ach)
        if state.ach is not None and "theme_panel" in pieces:
            state.ach["themed"] = True          # its pieces see-through too (the themed look), in their own kit (ach_hash)
        if state.ach is not None and info.get("text") not in (None, 100):
            state.ach["text"] = info["text"]    # drawn at CartShelf's Text size (2026-12-18), in their own kit (ach_hash)
        m.h24 = info.get("clock_24h", True) is not False
        m.status, m.status_dirty, m.minute = kit.status_now(m.h24), False, _minute()   # the clock and battery: now, once
        action = None
        tr = time.time()
        run = self.run_now                     # (gates read it: the memory floor it chose and the freeze always agree)
        hold = procs.Hold(tree, self.kill)
        self.menu_open = True
        if self.layer is not None:
            self.layer.set_mapping({})         # the menu reads the real buttons (the copy, unchanged while it is open)
        try:
            if run:
                self.pad.take()                # the controls are the menu's before anything shows: no press reaches the game
                nproc = len(tree)
            else:
                nproc = len(hold.freeze())
            tf = time.time()
            first_log = not _loaded("logging")            # (the watcher's first log line imports logging: _Log)
            if run:
                log.info("menu: %s game, %d processes left running (Keep running)", kind, nproc)
            else:
                log.info("menu: %s game, %d processes frozen", kind, nproc)
            t2 = time.time()
            # D (manager 2026-12-05): "menu data" split, to see why a game's first opening takes ~25 ms more than the next ones
            phases += [("menu data", 1000 * (t2 - t1)), ("menu data: levels", 1000 * (tl - t1)),
                       ("menu data: saves", 1000 * (ts - tl)), ("menu data: rows", 1000 * (tr - ts)),
                       ("menu data: " + ("freeze" if not run else "pad"), 1000 * (tf - tr)),
                       ("menu data: log" + (" (logging loaded)" if first_log else ""), 1000 * (t2 - tf))]
            self.layer_split = None
            lay = self._layer() if kit.has_menu(pieces, meta) else None     # the hardware layer (plan step 3), else fb0
            shown = False
            if lay is not None:
                t2b = time.time()
                phases.append(("layer open", 1000 * (t2b - t2)))
                if self.layer_split is not None:  # D: the module's import (the first opening's only), then the layer's own open
                    phases += [("layer open: import" + (" (first)" if self.layer_split[0] else ""), self.layer_split[1]),
                               ("layer open: open", self.layer_split[2])]
                key = None if self.lean else self.still_key(t, tree)     # (lean: made for this opening only, never kept)
                lpieces = pieces
                if run:                        # no "Game paused" tag over a game that isn't (kept apart from the paused still part)
                    lpieces = {n: v for n, v in pieces.items() if n != "tag"}
                    key = None if key is None else key + ("running",)
                shown, action = self._on_layer(lay, m, kind, lpieces, meta, header, info, state, levels, tap_wall, phases, t2b,
                                               static=self._kept_still(key), key=key)
            if not shown:
                if run:                        # (the pad stays the menu's all along: given back below, then the game runs)
                    log.warning("menu: Keep running, but this opening is drawn into fb0 (no hardware layer): the game is paused "
                                "for it (%d processes frozen)", len(hold.freeze()))
                action = self._on_fb0(m, kind, pieces, meta, header, info, state, levels, tap_wall, phases, t2)
        finally:
            self.menu_open = False
            if self.pad.grabbed:               # (a failure before the drawing took it: given back before the game runs again)
                self.pad.release()
            self.layer_after(m)
            hold.thaw()
        state.stop()
        self.leave_changes(m, info, state)
        log.info("menu: game given back; then %s", action)
        self._memory("menu closed")
        if m.value_of("rewind") in [v for v, _ in menu_mod.REWIND_S]:
            self.rewind_s = m.value_of("rewind")         # how far Rewind goes: kept for this game run's next openings
        try:
            self.after(action, kind, t, tree, args, slot=m.value_of(action) if action in ("save", "load", "rewind") else None)
            if self.closing is not None:       # (Knulli's own clean-up after the game, about a second; the loop's TERM ends this too)
                end = time.monotonic() + CLOSING_MORE_S
                while time.monotonic() < end and procs.runs(tree[0], self.proc):
                    time.sleep(0.05)
        finally:
            self.closed()
        return action

    def closed(self) -> None:
        """The game is gone after a Quit (or something failed before that): the menu that said "Closing..." goes off."""
        lay, self.closing = self.closing, None
        if lay is not None:
            lay.close()

    def _on_fb0(self, m, kind, pieces, meta, header, info, state, levels, tap_wall, phases, t2):
        """The menu written into fb0 over the frozen game's own page, put back byte for byte at the end (stage 2; the fallback
        when the hardware layer can't be used)."""
        action = None
        time.sleep(GPU_SETTLE_S)
        scr = screen.Screen(self.fb, info=self.screen_info)
        off, saved, took, stays = None, None, False, False
        try:
            off = scr.page_offset()
            saved = scr.page(off)
            t3 = time.time()
            phases.append(("freeze+settle+page", 1000 * (t3 - t2)))
            paint = None
            if kit.has_menu(pieces, meta):                  # stage 2: the whole menu at once, from the pieces
                base = kit.frame_base(saved, scr.info, pieces, header)
                stride = scr.info["stride"]
                painted = []

                def paint(frame=None):
                    if frame is None:
                        frame = kit.compose(base, stride, {**m.view(), "status": m.status}, kind, pieces, meta,
                                            ach=state.ach, apieces=state.pieces, ctl=self.ctl_pieces(m), sets=self.set_pieces(m))
                    if not painted:                    # the first frame: the whole page
                        scr.write(off, frame)
                        painted.append(True)
                        m.status_dirty = False
                        return
                    row = (screen.PANEL_W + 2) * 4     # then only the panel changes: its rows, not the game's side
                    for y in range(scr.info["yres"]):
                        at = y * stride
                        scr.write(off + at, frame[at:at + row])
                    if m.status_dirty:                 # a new minute / charge: the corner too
                        m.status_dirty = False
                        cx, cy, cw, ch = kit.status_rect(stride)
                        for y in range(cy, cy + ch):
                            at = y * stride + cx * 4
                            scr.write(off + at, frame[at:at + cw * 4])
                first = kit.compose(base, stride, {**m.view(), "status": m.status}, kind, pieces, meta, ach=state.ach,
                                    apieces=state.pieces, ctl=self.ctl_pieces(m), sets=self.set_pieces(m))
                if kit.themed(pieces, scr.info) and info.get("animate", True) is not False:
                    # R1 (owner's pick): an edge sweeps right over the still menu; CartShelf's one Animations setting Off: none
                    t4 = time.time()
                    phases.append(("themed frame", 1000 * (t4 - t3)))
                    n = self.reveal(scr, off, saved, first, pieces, first=lambda: self._timing("first pixel", tap_wall))
                    phases.append((f"reveal ({n} frames)", 1000 * (time.time() - t4)))
                else:
                    n = 0
                paint(first)
                phases.append(("frame+write", 1000 * (time.time() - t3)))
                if not n:
                    self._timing("first pixel", tap_wall)      # (with the sweep: logged at its first frame, as on the layer)
                self._timing("full menu", tap_wall)
            else:                                           # the fallback: the placeholder, then draw.py's cold start
                scr.write(off, first_frame(saved, scr.info, pieces, len(m.rows), animate=info.get("animate", True) is not False))
                phases.append(("placeholder+write", 1000 * (time.time() - t3)))
                self._timing("first pixel", tap_wall)
            log.info("timing: %s", ", ".join(f"{n} {ms:.0f} ms" for n, ms in phases))
            self._memory("menu up")
            if not self.pad.grabbed:               # (Keep running: open() took it before the drawing and gives it back)
                self.pad.take()
                took = True
            action = self.menu(m, kind, scr, off, saved, pieces, paint, levels, tap_wall, info=info, state=state)
            if action == "quit" and paint is not None and m.show_closing():
                paint()
                stays = True                       # (the game ends: its old picture isn't put back)
            if paint is not None and closes(action, pieces, scr.info, info):
                now = kit.compose(base, stride, {**m.view(), "status": m.status}, kind, pieces, meta, ach=state.ach,
                                  apieces=state.pieces, ctl=self.ctl_pieces(m), sets=self.set_pieces(m))
                tc = time.time()
                n = self.conceal(scr, off, saved, now, pieces)
                log.info("timing: close (%d frames) %.0f ms", n, 1000 * (time.time() - tc))
            if not self.pad.wait_all_up(ALL_UP_S):
                log.warning("menu: a key is still held after %.0f s: giving the pad back anyway", ALL_UP_S)
        finally:
            if saved is not None and not stays:
                scr.write(off, saved)
            if took and self.pad.grabbed:
                self.pad.release()
            scr.close()
            try:
                os.unlink(self.page_copy)
            except OSError:
                pass
        return action

    # -- the menu on the hardware layer (layer.py, plan 2026-12-03 step 3; gates c2 and G1 passed) ------------------------------

    def _layer(self):
        """This opening's layer (layer.Layer), or None for fb0: the hidden setting, the boot's failures, a display engine here."""
        if not config_true(self.data, LAYER_KEY):
            return None
        if self._layer_fails() >= LAYER_FAILS_MAX:
            return None
        first, ti = not _loaded(__package__ + ".layer"), time.time()
        from . import layer
        tj = time.time()
        try:
            if self.layer_open is not None:
                lay = self.layer_open()
            else:
                lay = layer.Layer.open() if self._layer_here(layer) else None
        except layer.LayerError as exc:
            self._layer_failed(exc)
            return None
        self.layer_split = (first, 1000 * (tj - ti), 1000 * (time.time() - tj))   # (D: open()'s timing line)
        return lay

    def _layer_here(self, layer=None) -> bool:
        """This handheld has a usable free layer (layer.probe: asked once per boot, the answer kept in /tmp). A "no" is said once
        and means fb0 quietly: it is no failure (RG35XX SP and other Anbernics, 2026-12-15)."""
        if layer is None:
            from . import layer
        got = layer.probe(saved=os.path.join(str(self.data), layer.SAVED_NAME))
        if not got.get("ok") and not getattr(self, "_said_no_layer", False):
            self._said_no_layer = True
            log.info("layer: not on this handheld (%s): the in-game menu uses fb0", got.get("why"))
        return bool(got.get("ok"))

    def _layer_fails(self) -> int:
        try:
            with open(self.layer_fails, encoding="ascii") as f:
                return int(f.read().strip() or 0)
        except (OSError, ValueError):
            return 0

    def _layer_failed(self, exc) -> None:
        from . import layer
        layer.forget(os.path.join(str(self.data), layer.SAVED_NAME))   # (the probe asks again at the next opening)
        self._said_no_layer = False
        if isinstance(exc, layer.NoMemory):        # (another time there may be: not one of the refusals that switch the layer off till power-on)
            log.warning("layer: %s: fb0 for this opening (%s)", exc, cma_kb(self.meminfo))
            return
        n = self._layer_fails() + 1
        try:
            with open(self.layer_fails, "w", encoding="ascii") as f:
                f.write(f"{n}\n")
        except OSError:
            pass
        log.warning("layer: %s: fb0 for this opening (%d failure(s) since power-on%s; %s)", exc, n,
                    "; fb0 until the next start" if n >= LAYER_FAILS_MAX else "", cma_kb(self.meminfo))

    def _on_layer(self, lay, m, kind, pieces, meta, header, info, state, levels, tap_wall, phases, t2, static=None,
                  key=None) -> tuple:
        """The whole menu as one picture on the free layer over the frozen game: the game's page is never read or written. Off and
        freed at the end, before the game runs again. (shown, action); (False, None) when the layer was refused before anything
        showed: the caller uses fb0. `static`: the picture's still part kept from this game's last opening, else made here (and
        kept under `key` for the next one, when there is a key)."""
        geo = {"stride": lay.stride, "xres": lay.w, "yres": lay.h}
        stride, x0 = lay.stride, kit.opaque_w(pieces, geo)
        took = False
        try:
            try:
                kept = static is not None and static.get("geo") == geo
                st = static if kept else kit.layer_static(geo, pieces, header)
                if not kept and key is not None:
                    self.still = (key, kit.keep(st, geo))
                ta = time.time()
                base = st["base"]
                first = kit.compose(base, stride, {**m.view(), "status": m.status}, kind, pieces, meta, ach=state.ach,
                                    apieces=state.pieces, ctl=self.ctl_pieces(m), sets=self.set_pieces(m))
                tb = time.time()
                alpha = [kit.status_alpha(st, first, geo, pieces, m.status)]
                tc = time.time()
                settled = kit.with_alpha(first, alpha[0])
                t3 = time.time()
                # (C, manager 2026-12-04: the ~70 ms "picture" split: the still part, the menu drawn on it, the clock corner's
                # see-through, the see-through put in)
                phases += [("picture" + (" (still part kept)" if kept else ""), 1000 * (t3 - t2)),
                           ("picture: still part " + ("kept" if kept else "made"), 1000 * (ta - t2)),
                           ("picture: menu", 1000 * (tb - ta)), ("picture: corner", 1000 * (tc - tb)),
                           ("picture: alpha", 1000 * (t3 - tc))]
                swept = False
                if kit.themed(pieces, geo) and info.get("animate", True) is not False:
                    n = self.reveal_layer(lay, settled, pieces, geo, strips=st["strips"],
                                          first=lambda: self._timing("first pixel", tap_wall))     # R1: the edge sweeps right
                    swept = n > 0
                    phases.append((f"reveal ({n} frames)", 1000 * (time.time() - t3)))
                lay.write(0, settled)
                if not lay.on:
                    lay.show()
            except Exception as exc:          # noqa: BLE001 - a refused ioctl (layer.LayerError) or anything else: fb0 draws it
                self._layer_failed(exc)
                return False, None
            m.status_dirty = False
            phases.append(("frame+show", 1000 * (time.time() - t3)))
            if not swept:
                self._timing("first pixel", tap_wall)
            self._timing("full menu", tap_wall)
            log.info("timing: %s (hardware layer; %s)", ", ".join(f"{n} {ms:.0f} ms" for n, ms in phases), cma_kb(self.meminfo))
            self._memory("menu up")
            self._shot(lay, m)

            def paint(frame=None):
                """Only the panel changes while the menu is open (opaque: alpha 255), and the clock's corner on the minute."""
                if frame is None:
                    frame = kit.compose(base, stride, {**m.view(), "status": m.status}, kind, pieces, meta, ach=state.ach,
                                        apieces=state.pieces, ctl=self.ctl_pieces(m), sets=self.set_pieces(m))
                rows = bytearray(b"".join(bytes(frame[y * stride:y * stride + x0 * 4]) for y in range(lay.h)))
                rows[3::4] = b"\xff" * (x0 * lay.h)
                w = x0 * 4
                for y in range(lay.h):
                    lay.write(y * stride, rows[y * w:(y + 1) * w])
                if m.status_dirty:                     # a new minute / charge: the corner too, with its own see-through
                    m.status_dirty = False
                    alpha[0] = kit.status_alpha(st, frame, geo, pieces, m.status)
                    pic = kit.with_alpha(frame, alpha[0])
                    cx, cy, cw, ch = kit.status_rect(stride)
                    for y in range(cy, cy + ch):
                        at = y * stride + cx * 4
                        lay.write(at, pic[at:at + cw * 4])
                self._shot(lay, m)
            if not self.pad.grabbed:               # (Keep running: open() took it before the drawing and gives it back)
                self.pad.take()
                took = True
            action = self.menu(m, kind, None, None, None, pieces, paint, levels, tap_wall, info=info, state=state)
            if action == "quit":                       # the menu stays up, its Quit row says "Closing...", until the game is gone (open())
                self.closing = lay
                try:
                    if m.show_closing():
                        paint()
                except Exception as exc:      # noqa: BLE001 - only the look: the game is closed all the same
                    log.warning("layer: closing: %s", exc)
            if closes(action, pieces, geo, info):
                try:
                    frame = kit.compose(base, stride, {**m.view(), "status": m.status}, kind, pieces, meta, ach=state.ach,
                                        apieces=state.pieces, ctl=self.ctl_pieces(m), sets=self.set_pieces(m))
                    now = kit.with_alpha(frame, kit.status_alpha(st, frame, geo, pieces, m.status))
                    tc = time.time()
                    n = self.conceal_layer(lay, now, pieces, geo, strips=st["strips"])
                    log.info("timing: close (%d frames) %.0f ms (hardware layer)", n, 1000 * (time.time() - tc))
                except Exception as exc:      # noqa: BLE001 - the close is only a look: the game comes back without it
                    log.warning("layer: close sweep: %s", exc)
            if not self.pad.wait_all_up(ALL_UP_S):
                log.warning("menu: a key is still held after %.0f s: giving the pad back anyway", ALL_UP_S)
            return True, action
        finally:
            if self.closing is not lay:
                lay.close()                            # off, then freed: before the pad and the game are given back
            if took and self.pad.grabbed:
                self.pad.release()

    def _shot(self, lay, m) -> None:
        """Only for tests, with the folder "ingame-shots" in the data folder: the picture on the layer kept as a PNG (shots.py)."""
        folder = os.path.join(str(self.data), "ingame-shots")
        if not os.path.isdir(folder):
            return
        try:
            from . import shots
            log.info("shot: %s", shots.save(folder, lay, m.view()))
        except Exception as exc:          # noqa: BLE001 - never the menu's problem
            log.warning("shot: %s", exc)

    def reveal_layer(self, lay, settled, pieces, geo, clock=time.monotonic, strips=None, first=None) -> int:
        """R1's sweep on the layer, timed by the clock (geom.REVEAL_S) as reveal(): the layer goes on with the first frame
        (`first()` is called right after it shows: the opening's first pixel). A frame isn't started when the last one's time
        would carry it past REVEAL_S (manager 2026-12-04, option 5): the settled menu comes next anyway, the length stays."""
        sweep = kit.Sweep(settled, geo, pieces, strips)
        start = prev = clock()
        n, step = 0, 0.0
        while True:
            now = clock()
            if n:
                step, prev = now - prev, now          # how long the last frame took (write, show, the loop)
            elapsed = now - start
            if elapsed >= geom.REVEAL_S or (n and elapsed + step > geom.REVEAL_S):
                return n
            lay.write(0, sweep.frame(elapsed / geom.REVEAL_S))
            if not lay.on:
                lay.show()
            if n == 0:
                prev = now
                if first is not None:
                    first()
            n += 1


    def _levels_obj(self):
        """The Levels object, made the first time (in LevelsJob's thread). The lock: a slider moved while the thread still makes
        it waits for that one instead of making a second."""
        lock = self._levels_lock
        if lock is not None:
            lock.acquire()
        try:
            if self._levels is None:
                try:
                    self._levels = Levels(self.data)
                except Exception as exc:          # noqa: BLE001 - the menu works without the sliders' real values
                    log.warning("levels: %s", exc)
            return self._levels
        finally:
            if lock is not None:
                lock.release()

    def _timing(self, what: str, tap_wall) -> None:
        if tap_wall is not None:
            ms = 1000 * (time.time() - tap_wall)
            self.timings.append((what, ms))
            log.info("timing: tap -> %s %.0f ms", what, ms)

    def _memory(self, when: str) -> None:
        """The "memory:" line (2026-12-07, to tune the floors from SP numbers): MemAvailable now and at the tap, this process's
        VmHWM since the tap and its VmRSS. Read after the drawing, never before it."""
        vm = vm_mb(self.self_status)
        log.info("memory: %s: MemAvailable %s MB (%s MB at the tap); this process VmHWM %s MB, VmRSS %s MB", when,
                 mem_mb(self.meminfo), self.tap_mem, vm.get("VmHWM"), vm.get("VmRSS"))

    def menu(self, m, kind, scr, off, saved, pieces, paint, levels, tap_wall, info=None, state=None):
        """The open menu; returns "resume" / "save" / "load" / "quit". `paint` draws it from the kit; None = draw.py draws it."""
        info = kit.game_info(self.data) if info is None else info
        state = state or AchState(self, None)
        drawer = None
        if paint is None:
            try:
                with open(self.page_copy, "wb") as f:
                    f.write(saved)
                i = scr.info
                drawer = self.make_drawer([self.py, "-m", "cartshelf.ingame.draw", "--page", self.page_copy, "--fb", self.fb,
                                           "--offset", str(off), "--width", str(i["xres"]), "--height", str(i["yres"]),
                                           "--stride", str(i["stride"]), "--yv", str(i["yv"])])
            except Exception as exc:          # noqa: BLE001 - the placeholder still works: Resume, B, MENU
                log.warning("menu: the full menu can't be drawn: %s", exc)

        def view():
            return {**m.view(), "title": info.get("title", ""), "info": info.get("info", ""),
                    "ach": state.ach, "status": getattr(m, "status", None),
                    **({"text": info["text"]} if info.get("text") not in (None, 100) else {})}   # Text size (draw.py)

        def redraw():
            if paint is not None:
                paint()
            elif drawer is not None:
                drawer.send(view())

        if drawer is not None:
            drawer.send(view())
        rule, menu_held, drawn, spin, next_spin = taps.TapRule(), False, paint is not None, 0, time.monotonic() + SPIN_EVERY
        held: dict = {}                        # a repeating key -> when it steps again (REPEAT_FIRST, then every REPEAT_EVERY)

        def step_key(code) -> bool:
            """Vol / MENU + Vol, or Left / Right on a slider: one step; True when the key repeats while held."""
            if code in (pad_mod.VOL_UP, pad_mod.VOL_DOWN):
                key, way = ("brightness" if menu_held else "volume"), (1 if code == pad_mod.VOL_UP else -1)
            elif code in (pad_mod.LEFT, pad_mod.RIGHT) and m.tab == geom.TAB_MENU and m.row.kind == "slider":
                key, way = m.row.key, (1 if code == pad_mod.RIGHT else -1)
            else:
                return False
            row = next(r for r in m.rows if r.key == key)
            new = (menu_mod.light_step if key == "brightness" else menu_mod.sound_step)(row.value, way)
            if new != row.value:
                row.value = new
                self._set(key, new)
                redraw()
            return True
        spinning = paint is None and "spin0" in pieces and info.get("animate", True) is not False    # Off: it stands still
        nrows = len(m.rows)
        try:
            while True:
                if suspend_started(self.suspend_lock, self.locks):     # (only while the menu is open: ~12 reads a second)
                    log.info("menu: a suspend started (power key, lid or idle): the menu closes and the game runs first")
                    return "resume"
                if hasattr(m, "minute") and _minute() != m.minute:     # a new minute while the menu is open: the clock, the charge
                    m.minute, m.status, m.status_dirty = _minute(), kit.status_now(m.h24), True
                    redraw()
                if state.poll():                   # the achievements' pieces or a fresher list arrived
                    if state.ach is not None:
                        m.ach = list(state.ach.get("items") or [])
                    redraw()
                got = levels.take()
                if got is not None:                    # the real light and sound arrived: the sliders show them
                    self.known = got
                    for r in m.rows:
                        if r.key == "brightness":
                            r.value = got[0]
                        elif r.key == "volume":
                            r.value = got[1]
                    redraw()
                if drawer is not None:
                    for line in drawer.lines():
                        if line.startswith("ready"):
                            spinning = False          # the full menu comes next: the spinner never paints over it
                        if line.startswith("drawn") and not drawn:
                            drawn = True
                            self._timing("full menu", tap_wall)
                now = time.monotonic()
                if spinning and not drawn and now >= next_spin:
                    spin = (spin + 1) % kit.SPIN_FRAMES
                    sx, sy = kit.spinner_at(rows=nrows)
                    pw, ph, data = pieces[f"spin{spin}"]
                    st = scr.info["stride"]
                    for j in range(ph):
                        scr.write(off + (sy + j) * st + sx * 4, data[j * pw * 4:(j + 1) * pw * 4])
                    next_spin = now + SPIN_EVERY
                for code, at in list(held.items()):       # held keys keep stepping (owner: "keep doing in the direction held")
                    if now >= at:
                        step_key(code)
                        held[code] = at + REPEAT_EVERY
                wake = rule.wake_at()
                timeout = SPIN_EVERY
                if wake is not None:
                    timeout = min(timeout, max(0.0, wake - now))
                if held:
                    timeout = min(timeout, max(0.0, min(held.values()) - now))
                if self.pad.wait(timeout):
                    for mono, _, code, value in self.pad.events():
                        rule.feed(mono, code, value)
                        if code == taps.MENU:
                            menu_held = value != 0
                            if value == 1 and m.ctl_cancel():     # a button pick waiting: MENU cancels it (owner 12-19),
                                rule.other = True                 # and this press is no tap: the menu stays open
                                redraw()
                            continue
                        if value == 0:
                            held.pop(code, None)
                        if value != 1:
                            continue
                        capturing = m.tab == geom.TAB_SC and bool((m.sc or {}).get("capture"))
                        if code == pad_mod.START and menu_held and not capturing:
                            return "quit"
                        if step_key(code):
                            held[code] = time.monotonic() + REPEAT_FIRST
                            continue
                        act = m.key(code, held=menu_held)
                        if isinstance(act, tuple) and act[0] == "tab":
                            if act[1] == geom.TAB_ACH:
                                state.opened()          # its pieces, and RA's refresh: only now, never during play
                            elif act[1] in (geom.TAB_SET, geom.TAB_SC):
                                self.fill_sets(m)       # knulli.conf's values: only now
                        elif isinstance(act, tuple) and act[0] in ("conf", "set_scope", "sc_scope", "sc_assign", "sc_reset"):
                            self.sets_changed(m, act)
                        elif isinstance(act, tuple):
                            if act[0] == "set":         # a slider; ("slot", ...): only drawn again below
                                self._set(act[1], act[2])
                            elif act[0] == "ctl":       # the Controls tab changed: kept for CartShelf (it saves it later)
                                self.ctl_changed(act[1])
                        elif act is not None:                   # (Sleep too: the menu closes first, see sleep())
                            return act
                        redraw()
                if rule.due(time.monotonic()):
                    return "resume"
        finally:
            levels.cancel()
            state.stop()
            if drawer is not None:
                drawer.stop()

    def reveal(self, scr, off, saved, settled, pieces, clock=time.monotonic, first=None) -> int:
        """R1's sweep, timed by the clock (geom.REVEAL_S), not by frames: a slow frame skips ahead, never stretches it. The
        settled menu is written next (paint). Returns how many sweep frames were shown; `first()` after the first one (the
        opening's first pixel, logged only: fb0 draws as before)."""
        start, n = clock(), 0
        while True:
            part = (clock() - start) / geom.REVEAL_S
            if part >= 1:
                return n
            scr.write(off, kit.reveal_page(saved, settled, scr.info, pieces, part))
            if n == 0 and first is not None:
                first()
            n += 1

    def ctl_pieces(self, m):
        """The Controls tab's pieces (ctl.kit), read only once the tab shows, then kept for the rest of this opening."""
        if getattr(m, "tab", None) != geom.TAB_CTL:
            return None
        got = getattr(m, "_ctl_kit", None)
        if got is None:
            got = kit.load_kit(kit.file(self.data, kit.CTL_KIT))
            got = m._ctl_kit = ({**got[0], **(getattr(m, "ctl_own_rows", None) or {})}, got[1])
        return got

    # -- Settings / Shortcuts tabs (owner 2026-12-18) -------------------------------------------------------------------------------

    def more_tabs(self, m, info: dict, kind: str, args: dict) -> None:
        """Settings for every game CartShelf started but ports, Shortcuts for RetroArch ones (game.json "settings": extras.py)."""
        _lazy()
        st = info.get("settings")
        if not isinstance(st, dict) or not st.get("sid") or not info.get("set_kit"):
            return
        m._settings = st
        sc = (st.get("ra") and kind == "retroarch") or st.get("ds")
        m.tabs = menu_mod.BASE_TABS + (geom.TAB_SET,) + ((geom.TAB_SC,) if sc else ())

    def knulli_conf(self):
        from pathlib import Path
        from ..device import DEVICE_CONFS, BatoceraConf
        path = Path(self.conf_path) if self.conf_path is not None else next((p for p in DEVICE_CONFS if p.exists()), None)
        return BatoceraConf(path) if path is not None else None

    def fill_sets(self, m) -> None:
        """The tab's rows from knulli.conf, at the level shown (This game first)."""
        _lazy()
        from types import SimpleNamespace
        from .. import emu_rows, shortcuts
        st = getattr(m, "_settings", None)
        conf = self.knulli_conf()
        if not st or conf is None:
            return
        sid, short, file = st["sid"], st.get("short", ""), st.get("file", "")
        if m.tab == geom.TAB_SET:
            s = m.sets or {"scope": "game", "sel": 0, "top": 0}
            game = s["scope"] == "game"
            rows = st.get("rows") if game else (st.get("sys_rows") or st.get("rows"))
            s.update(short=short, rows=emu_rows.values(rows or [], conf, sid, short, file if game else ""))
            m.sets = s
        elif m.tab == geom.TAB_SC and st.get("ds"):           # DraStic: one set for every DS game, in drastic.cfg
            from .. import drastic_keys
            c = m.sc or {"scope": "system", "sel": 0, "top": 0, "capture": None, "note": ""}
            b = drastic_keys.now(self.data)
            c.update(scope="system", short=short, ds=True, rows=[{"key": k, "label": label, "btns": (b.get(k),),
                                                         "changed": drastic_keys.changed(b, k)} for k, label, _ in drastic_keys.ROWS])
            m.sc = c
        elif m.tab == geom.TAB_SC:
            c = m.sc or {"scope": "game", "sel": 0, "top": 0, "capture": None, "note": ""}
            g = SimpleNamespace(system=SimpleNamespace(id=sid), path=SimpleNamespace(name=file))
            b = shortcuts.effective(conf, c["scope"], g, sid)
            c.update(short=short, rows=[{"key": k, "label": label, "btns": shortcuts.row_buttons(b, k),
                                         "changed": shortcuts.changed(b, k)} for k, label, _ in shortcuts.ROWS])
            m.sc = c

    def sets_changed(self, m, act) -> None:
        """A change on Settings / Shortcuts: into knulli.conf now (Knulli reads it at the game's next start), the rows again."""
        _lazy()
        from types import SimpleNamespace
        from .. import shortcuts
        st = getattr(m, "_settings", None) or {}
        conf = self.knulli_conf()
        if conf is None:
            return
        sid, file = st.get("sid", ""), st.get("file", "")
        g = SimpleNamespace(system=SimpleNamespace(id=sid), path=SimpleNamespace(name=file))
        try:
            if act[0] == "conf":
                conf.set(act[1], act[2])
            elif act[0] == "set_scope":
                m.sets["scope"] = act[1]
            elif act[0] == "sc_scope":
                if not st.get("ds"):                           # DS: DraStic has one set for all its games
                    m.sc["scope"] = act[1]
            elif act[0] in ("sc_assign", "sc_reset") and st.get("ds"):
                from .. import drastic_keys                    # kept until DraStic has closed (it saves its file then)
                if act[0] == "sc_reset":
                    drastic_keys.reset_all(self.data)
                elif drastic_keys.set_row(self.data, act[1], act[2]):
                    m.sc["note"] = "sc_taken"
                    return
            elif act[0] == "sc_assign":
                row, new = act[1], act[2]
                if row != "slot":
                    taken = shortcuts.taken_by_pair(shortcuts.effective(conf, m.sc["scope"], g, sid), row, new)
                    if taken:
                        m.sc["note"] = "sc_pair_taken"
                        return
                shortcuts.assign(conf, row, new, m.sc["scope"], g, sid)
            elif act[0] == "sc_reset":
                shortcuts.reset(conf, m.sc["scope"], g, sid)
        except Exception as exc:          # noqa: BLE001 - the menu stays up; the line wasn't written
            log.warning("in-game settings: %s not written: %s", act[0], exc)
        log.info("in-game settings: %s", act)
        self.fill_sets(m)

    def set_pieces(self, m):
        """Settings / Shortcuts pieces (set-<hash>.kit), read only once one of those tabs shows, then kept for this opening."""
        _lazy()
        if getattr(m, "tab", None) not in (geom.TAB_SET, geom.TAB_SC):
            return None
        got = getattr(m, "_set_kit", None)
        if got is None:
            name = (kit.game_info(self.data) or {}).get("set_kit") or ""
            got = kit.load_kit(kit.file(self.data, name)) if name else ({}, {})
            m._set_kit = got
        return got

    def ctl_for_menu(self, ctl: dict) -> dict:
        """The Controls tab for this opening: the game's start-up mapping, or what the tab last changed in this game."""
        live = self.ctl_live
        if isinstance(live, dict) and live.get("key", "") == ctl.get("key", ""):
            ctl = {**ctl, **{k: live[k] for k in ("map", "scope", "holds", "toggles", "speed", "pending") if k in live}}
        return {**ctl, "map": dict(ctl.get("map") or {}),
                **{k: dict(ctl[k]) for k in ("holds", "toggles") if isinstance(ctl.get(k), dict)}}

    def ctl_changed(self, ctl: dict) -> None:
        """The Controls tab's latest mapping -> controls-changes.json (CartShelf saves it when it is back: the watcher never writes
        CartShelf's own files). The layer takes it when the menu closes (layer_after)."""
        from . import controls
        self.ctl_live = {**ctl, "map": dict(ctl.get("map") or {}),
                         **{k: dict(ctl[k]) for k in ("holds", "toggles") if isinstance(ctl.get(k), dict)}}
        try:
            controls.write_changes(str(kit.folder(self.data)), ctl)
        except OSError as exc:
            log.warning("controls: not kept: %s", exc)

    def layer_after(self, m) -> None:
        """The menu closes: the tab's mapping goes to the layer, which every game starts with. Where it couldn't start then, RetroArch
        gets one now (it takes the copy as a plugged-in pad); any other game keeps its pad and takes the change at its next start: a
        pad swapped under a running port left it without any input (SP 6 2026-12-24)."""
        ctl = getattr(m, "ctl", None) or {}
        if ctl.get("own"):
            return
        if ctl.get("port_file"):
            from . import controls
            controls.write_port_file(ctl)      # the port's hold buttons (it reads the file once a second)
        mapping = dict(ctl.get("map") or {})
        if self.layer is not None:
            self.layer.set_mapping(mapping)
            return
        if not mapping:
            return
        if not ctl.get("live", True):
            log.info("controls: changed, from the game's next start (no button layer under it)")
            return
        if self.pad.grabbed:
            self.pad.release()                 # (the layer grabs the real pad itself)
        runner = start_layer(self.data, {"controls": ctl}, ready=False)
        if runner is None:
            return
        old, self.layer = self.pad, runner
        try:
            self.pad = pad_mod.Pad(runner.copy_path)
            old.close()
        except OSError as exc:                 # the watcher keeps its own pad: the layer can't be read, so it goes again
            log.warning("controls: the copy can't be read (%s): layer off", exc)
            runner.stop()
            self.layer = None

    def conceal(self, scr, off, saved, settled, pieces, clock=time.monotonic) -> int:
        """The close (owner 2026-12-18): R1's sweep run backwards in geom.CLOSE_S, timed by the clock as reveal(): the edge goes
        back left and the veil lifts. The game's own page is written next (open()'s finally). Returns the frames shown."""
        if geom.CLOSE_S <= 0:
            return 0
        start, n = clock(), 0
        while True:
            part = (clock() - start) / geom.CLOSE_S
            if part >= 1:
                return n
            scr.write(off, kit.reveal_page(saved, settled, scr.info, pieces, 1 - part))
            n += 1

    def conceal_layer(self, lay, settled, pieces, geo, clock=time.monotonic, strips=None) -> int:
        """conceal() on the layer: Sweep's frames backwards; the layer goes off next (lay.close()). As reveal_layer, a frame isn't
        started when the last one's time would carry it past CLOSE_S: the game never waits longer than that for the close."""
        if geom.CLOSE_S <= 0:
            return 0
        sweep = kit.Sweep(settled, geo, pieces, strips)
        start = prev = clock()
        n, step = 0, 0.0
        while True:
            now = clock()
            if n:
                step, prev = now - prev, now
            elapsed = now - start
            if elapsed >= geom.CLOSE_S or (n and elapsed + step > geom.CLOSE_S):
                return n
            lay.write(0, sweep.frame(1 - elapsed / geom.CLOSE_S))
            if n == 0:
                prev = now
            n += 1

    def leave_changes(self, m, info, state) -> None:
        """A fresher RA list -> ach-fresh.json: CartShelf saves it when it is back (the watcher never writes CartShelf's own files)."""
        from . import extras
        if state.fresh is not None:
            _write_json(kit.folder(self.data) / extras.FRESH, state.fresh)

    def _set(self, key: str, value: int) -> None:
        lv = self._levels if self._levels is not None else self._levels_obj()     # (the first opening's may still be made)
        if lv is not None:
            try:
                lv.set(key, value)
            except Exception as exc:          # noqa: BLE001
                log.warning("levels: %s", exc)

    @property
    def ra(self):
        _lazy()
        return self._ra or retroarch

    def run_cmd(self, cmd):
        import subprocess
        return (self._run or subprocess.Popen)(cmd)

    def sleep(self, tree=()) -> None:
        """The menu's Sleep, done as Knulli's power button does it during play (fix 2026-12-03). By now the menu is closed: open()
        put the game's page back, gave the pad back and unfroze the game. Before, Sleep ran knulli-suspend with the game still
        frozen; with a Weston port (StS2) the SP then neither slept nor woke, because a frozen seatd can't answer the kernel's
        console switch before a suspend. So: anything of the game still stopped is unfrozen again, the game gets a moment, then
        Knulli's own suspend. After the wake the game simply runs on, as after the power button. The suspend's end is logged by a
        waiting thread (no CPU while it waits) so the log shows the wake, or that the kernel refused (fix 2026-12-03b)."""
        _lazy()
        still = procs.still_stopped(tree, self.proc)
        if still:
            log.warning("sleep: %d of the game's processes still stopped: unfrozen first", len(still))
            procs.send(list(reversed(still)), procs.SIGCONT, self.kill)
        self.settle(tree)
        log.info("menu: sleep (the game runs again; Knulli's suspend, as the power button)")
        self.suspend(tree, SLEEP_RETRIES)

    def settle(self, tree) -> None:
        """The game runs SLEEP_SETTLE_S, then until none of it waits on the disk (at most SLEEP_IO_WAIT_S more), then `sync`."""
        time.sleep(SLEEP_SETTLE_S)
        end, clean, busy = time.monotonic() + SLEEP_IO_WAIT_S, 0, []
        while True:
            busy = procs.in_state(tree, "D", self.proc)
            clean = 0 if busy else clean + 1
            if clean >= 2 or time.monotonic() >= end:
                break
            time.sleep(IO_POLL_S)
        if busy:
            log.warning("sleep: %d of the game's processes still wait on the disk: suspending anyway", len(busy))
        try:
            child = self.run_cmd(SYNC_CMD)
        except OSError as exc:
            log.warning("sleep: sync: %s", exc)
            return
        if hasattr(child, "wait"):
            import subprocess
            try:
                child.wait(timeout=SYNC_WAIT_S)
            except subprocess.TimeoutExpired:
                log.warning("sleep: sync still running after %.0f s: suspending anyway", SYNC_WAIT_S)

    def suspend(self, tree, retries: int) -> None:
        """knulli-suspend, then (in a waiting thread) whether the SP really slept: the time CLOCK_BOOTTIME gained on CLOCK_MONOTONIC.
        knulli-suspend returns 0 either way (a refused freeze ends in pm-suspend's "echo: I/O error"), so its code can't tell."""
        if suspend_started(self.suspend_lock, self.locks):
            log.info("sleep: a suspend is already under way (power key, lid or idle): not started twice")
            return
        before, stats0, t0 = self.slept(), suspend_stats(self.stats_paths), time.time()
        try:
            child = self.run_cmd(SLEEP_CMD)
        except OSError as exc:
            log.warning("sleep: %s", exc)
            return
        if not hasattr(child, "wait"):
            return
        import threading

        def ended():
            code = child.wait()                    # (also reaps it: no zombie)
            took, after = time.time() - t0, self.slept()
            if before is None or after is None:
                log.info("sleep: knulli-suspend ended (code %s) %.0f s later", code, took)
                return
            if after - before >= SLEPT_MIN_S:
                log.info("sleep: knulli-suspend ended (code %s) %.0f s later: awake (asleep %.0f s)", code, took, after - before)
                return
            counted, why = refusal(stats0, suspend_stats(self.stats_paths))
            log.warning("sleep refused by the kernel (%s): knulli-suspend ended (code %s) %.0f s later; the game runs on",
                        why, code, took)
            if retries <= 0 or counted is False:
                return
            if not procs.alive(tree, self.proc):
                log.info("sleep: no second try: the game has ended")
            elif procs.still_stopped(tree, self.proc):
                log.info("sleep: no second try: the game is frozen (the menu is open again)")
            elif self.menu_open:
                log.info("sleep: no second try: the menu is open again (Keep running)")
            else:
                log.info("sleep: one more try")
                self.settle(tree)
                if procs.still_stopped(tree, self.proc):
                    log.info("sleep: no second try: the game is frozen (the menu is open again)")
                    return
                if self.menu_open:
                    log.info("sleep: no second try: the menu is open again (Keep running)")
                    return
                self.suspend(tree, retries - 1)
        threading.Thread(target=ended, name="sleep-wait", daemon=True).start()

    # -- after the game runs again ----------------------------------------------------------------------------------------------

    def check_save(self, ra, system, rom, saves, slot, before, auto) -> None:
        """Which state file the save really wrote. Not the chosen slot (RetroArch's slot moved under it), or none at all: a log
        line, a short message from RetroArch on the game's screen, and the next menu says so on its first row (save_notice)."""
        got = retroarch.written_slots(ra, system, rom, before, saves)
        if slot in got:
            self.top_slot[rom] = max(self.top_slot.get(rom, 0), max(got))
            log.info("retroarch save slot %d: written%s", slot,
                     "" if got == [slot] else f" (also changed meanwhile: slot {', '.join(str(n) for n in got if n != slot)})")
            return
        if got:
            self.top_slot[rom] = max(self.top_slot.get(rom, 0), max(got))
            log.warning("retroarch save slot %d: RetroArch wrote slot %s instead (incremental savestates %s)", slot,
                        ", ".join(map(str, got)), "on" if auto else "off")
            words, self.save_notice[rom] = f"Saved into slot {got[-1]}, not slot {slot}", "save_moved"
        else:
            log.warning("retroarch save slot %d: no state file was written in %.0f s", slot, retroarch.SAVE_CHECK_S)
            words, self.save_notice[rom] = "The save state may not have been written", "save_missing"
        ra.command(f"SHOW_MSG {words}")

    @staticmethod
    def ra_argv(t, tree) -> list:
        """RetroArch's command line (its config files), from the game's process tree."""
        return next((t[p][2] for p in tree if p in t and t[p][2] and os.path.basename(t[p][2][0]) == "retroarch"), [])

    def rewind_back(self, seconds, configs) -> None:  # noqa: D401
        """Rewind: REWIND one a frame for `seconds` (retroarch.rewind), in a thread; a new opening of the menu stops it."""
        ra = self.ra
        steps = retroarch.rewind_steps(float(seconds), configs)

        def run():
            getattr(ra, "wait", time.sleep)(0.1)
            sent = retroarch.rewind(ra, steps, stop=lambda: self.menu_open)
            log.info("retroarch rewind %s s: %d of %d steps sent", seconds, sent, steps)
        import threading
        th = threading.Thread(target=run, name="ingame-rewind", daemon=True)
        th.start()
        self.rewinding = th

    def rewind_turn_on(self, system: str) -> None:
        """Rewind's "Off" row: Knulli's <system>.rewind=1 (as Game Settings > Per-system settings > Rewind), so the game's next start
        has it; RetroArch says so on the game's screen."""
        ra = self.ra
        if system in retroarch.NO_REWIND:
            ra.command("SHOW_MSG Rewind isn't available for this system")
            return
        from pathlib import Path
        from ..device import DEVICE_CONFS, BatoceraConf
        path = next((p for p in DEVICE_CONFS if p.exists()), None)
        if self.conf_path is not None:
            path = Path(self.conf_path)
        ok = path is not None and BatoceraConf(path).set(f"{system}.rewind", "1")
        log.info("rewind: %s.rewind=1 %s", system, "written" if ok else "NOT written")
        ra.command("SHOW_MSG Rewind is on from this game's next start" if ok else "SHOW_MSG Rewind couldn't be turned on")

    def after(self, action, kind, t, tree, args, slot=None) -> None:
        _lazy()
        if action == "rewind" and kind == "retroarch":
            self.rewind_back(slot or self.rewind_s, retroarch.config_paths(self.ra_argv(t, tree)))
            return
        if action == "rewind_on" and kind == "retroarch":
            self.rewind_turn_on(args.get("system", ""))
            return
        if action == "ra_menu" and kind == "retroarch":
            ra = self.ra
            getattr(ra, "wait", time.sleep)(0.1)
            log.info("retroarch menu: %s", "sent" if ra.command("MENU_TOGGLE") is not None else "not sent")
            return
        if action in ("save", "load") and kind == "retroarch":
            ra = self.ra
            getattr(ra, "wait", time.sleep)(0.1)
            rom, system = args.get("rom", ""), args.get("system", "")
            saves = self.saves or retroarch.SAVES
            slot = 0 if slot is None else int(slot)
            top = max(self.top_slot.get(rom, 0), slot)
            if action == "save":
                argv = self.ra_argv(t, tree)
                auto = retroarch.auto_index(retroarch.config_paths(argv))
                before = retroarch.state_files(system, rom, saves)
                cmds = ra.save_to(slot, top, auto_index=auto)
            else:
                cmds = ra.load_from(slot, top)
            sent = retroarch.send_paced(ra, cmds)  # (one step a press: RetroArch counts a step only on a new press)
            if sent:
                self.top_slot[rom] = top
                if action == "load":
                    self.last_loaded[rom] = slot
            log.info("retroarch %s slot %d: %s", action, slot, "sent" if sent else "not sent")
            if sent and action == "save":
                self.check_save(ra, system, rom, saves, slot, before, auto)
        elif action == "sleep":
            self.sleep(tree)
        elif action == "quit":
            from pathlib import Path
            handoff = Path(self.data) / "handoff"
            # a game closed on purpose comes back as a normal quit, not an error: the start loop's mark ("Close CartShelf"), else
            # CartShelf's own ("Stay open": setting.quit_asked)
            mark = handoff / "exit-pressed" if (handoff / "playing").exists() else kit.folder(self.data) / "quit-asked"
            try:
                mark.parent.mkdir(parents=True, exist_ok=True)
                mark.touch()
            except OSError:
                pass
            if kind == "retroarch" and self.ra.command("QUIT") is not None:
                end = time.monotonic() + 5.0
                while time.monotonic() < end and any(os.path.exists(os.path.join(self.proc, str(p))) for p in tree[1:]):
                    time.sleep(0.1)
                if not any(os.path.exists(os.path.join(self.proc, str(p))) for p in tree[1:]):
                    log.info("quit: RetroArch closed itself")
                    return
            log.info("quit: closing the game the Knulli way")
            # The start loop TERMs this watcher once the launcher ends, which can be in the middle of this sweep: a game process
            # that ignores TERM (SlayTheSpire2, G3 2026-12-04) was then never sent the kill -9 and stayed on as an orphan. A stop
            # signal waits until the sweep is done (bounded: procs.close's wait_s, then the kill -9).
            HOLD["on"] = True
            try:
                if kind == "port":
                    procs.close_port(t, tree, kill=self.kill, alive=lambda p: procs.runs(p, self.proc),
                                     again=lambda: procs.table(self.proc))
                else:
                    procs.close(t, tree, kill=self.kill, alive=lambda p: procs.runs(p, self.proc))
                self.end_stranded(t, tree)
            finally:
                HOLD["on"] = False
                if HOLD["pending"]:
                    HOLD["pending"] = False
                    log.info("quit: the close sweep is done; ending on the stop signal that came during it")
                    raise SystemExit(0)


    def end_stranded(self, t, tree) -> None:
        """After a Quit: emulatorlauncher still waits because its start file was killed earlier and the game runs on without it
        (stranded.py): what carries this game's mark goes too, the game included."""
        from . import stranded
        root, end = tree[0], time.monotonic() + 1.0
        while procs.runs(root, self.proc):
            now = procs.table(self.proc)
            if root not in now or now[root][1] != t[root][1]:
                return
            if time.monotonic() >= end:
                if stranded.waits(now, [root] + [p for p in now if now[p][0] == root], self.proc):
                    stranded.end(root, self.proc, everything=True)
                return
            time.sleep(0.1)


def closes(action, pieces, geo, info) -> bool:
    """Whether the menu closes with the sweep: back to the game (Resume, B, MENU, a save / load, Sleep), with the themed look
    and CartShelf's Animations on; a Quit just ends (the game goes, nothing to sweep back to)."""
    return action != "quit" and kit.themed(pieces, geo) and (info or {}).get("animate", True) is not False


CLOSING_MORE_S = 3.0        # "Closing..." stays up this long after the game at most, for emulatorlauncher to end
HOLD = {"on": False, "pending": False}      # a stop signal held back while the Quit's close sweep runs (Watcher.after)


def on_stop(signum, _frame):
    """SIGTERM / SIGHUP / SIGINT: end the watcher, unless the Quit's close sweep is running: then it ends right after (HOLD)."""
    if HOLD["on"]:
        HOLD["pending"] = True
        return
    raise SystemExit(0)


def load_at_start() -> None:
    """The menu's modules, once, as the watcher starts beside the game (the game is loading: nobody plays yet). Owner 2026-12-04:
    imports at game start, never in a frame's path, never in a loop, no thread left behind. A failure only leaves them for the
    first tap, as before."""
    t = time.monotonic()
    try:
        _lazy()
    except Exception as exc:                          # noqa: BLE001 - the first tap tries again (and logs what it meets)
        note(f"menu modules not loaded at the start ({type(exc).__name__}: {exc}): loaded at the first tap")
        return
    note(f"menu modules loaded at the start in {(time.monotonic() - t) * 1000:.0f} ms")


def parent_death_signal() -> bool:
    """Linux: SIGTERM to this process when its starter (the start loop, CartShelf) dies, so the waiting loop never has to wake up to
    check (prctl PR_SET_PDEATHSIG). False where there is no such call."""
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(1, 15, 0, 0, 0) == 0           # 1 = PR_SET_PDEATHSIG, 15 = SIGTERM
    except (OSError, AttributeError, TypeError):
        return False


LAYER_NONE = "layer-none"        # no layer for this game (own controls, or it couldn't start): the start loop needn't wait
LAYER_READY = "layer-ready"      # (remap.READY) CartShelf waits a moment for it before the game starts (the game then finds only the copy)
LAYER_WAIT_S = 1.5


class LayerProc:
    """The button layer's own process (remap.main): it outlives this watcher, so a watcher that dies never takes the game's
    buttons with it (SP 4 test 2026-12-17). CartShelf / the start loop end it after the game (remap.end)."""

    def __init__(self, data, proc, copy_path):
        self.data, self.proc, self.copy_path = data, proc, copy_path

    def set_mapping(self, mapping: dict) -> None:
        from . import remap
        remap.send_map(self.data, self.proc.pid, mapping)

    def stop(self) -> None:
        from . import remap
        remap.end(self.data, log=note)


def start_layer(data, info=None, ready: bool = True, wait_s: float = LAYER_WAIT_S, spawn=None):
    """The button layer for this game (every game, an empty mapping too), or None: it keeps its own controls (Melee), or the copy can't be made
    in time (the game then gets the real pad, as before). `ready` is kept for the callers (the layer writes its own mark)."""
    _lazy()
    ctl = (info if info is not None else kit.game_info(data)).get("controls") or {}
    if not isinstance(ctl, dict) or not ctl or ctl.get("own"):   # (an empty map too: a pass-through copy, so a change mid-game works at once, owner 12-18)
        return None
    import json
    from . import remap
    folder = str(kit.folder(data))
    if remap.layer_pid(data) is not None:      # one left over from an earlier game: ended first, or this game finds no pad to copy
        note("a button layer was left over from an earlier game")
        remap.end(data, log=note)
    for name in (remap.READY, remap.PID):
        try:
            os.unlink(os.path.join(folder, name))
        except OSError:
            pass
    remap._write(os.path.join(folder, remap.MAP), json.dumps(dict(ctl.get("map") or {})))
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    proc = (spawn or subprocess.Popen)([sys.executable, "-S", "-m", "cartshelf.ingame.remap", "--data", str(data)], cwd=root,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       start_new_session=True)
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        try:
            with open(os.path.join(folder, remap.READY)) as f:
                copy = f.read().strip()
            if copy:
                return LayerProc(data, proc, copy)
        except OSError:
            pass
        if proc.poll() is not None:
            break
        time.sleep(0.02)
    note("button layer not up in time: the game keeps the real pad")
    remap.end(data, log=note)
    return None


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)      # (no argparse: nothing extra imported while the game plays)
    opts = dict(zip(argv[::2], argv[1::2]))
    if "--data" not in opts:
        print("usage: python3 -m cartshelf.ingame.watcher --data DIR [--device /dev/input/eventN]", file=sys.stderr)
        return 2
    a = type("Args", (), {"data": opts["--data"], "device": opts.get("--device")})
    data = a.data
    LOG_FILE[0] = logf = os.path.join(data, LOG_NAME)
    try:
        if os.path.getsize(logf) > LOG_MAX:             # never more than ~256 KB (+ one old copy)
            from .. import safe_fs                      # (only then: safe_fs brings logging + pathlib)
            safe_fs.replace(logf, logf + ".old")
    except OSError:
        pass
    if not setting_on(data):
        note("In-game menu is Off: the watcher ends")
        return 0
    import _signal                                    # (the signal module pulls in enum: _signal is the same, lighter)
    for name in ("SIGTERM", "SIGHUP", "SIGINT"):
        if hasattr(_signal, name):
            _signal.signal(getattr(_signal, name), on_stop)
    parent_death_signal()
    runner = None
    try:
        runner = start_layer(data)
    except Exception as exc:          # noqa: BLE001 - the game gets the real pad, as before
        note(f"button layer not started: {exc}")
    if runner is None:                # the start loop waits for the layer's mark or this one before it runs the game
        try:
            with open(os.path.join(str(kit.folder(data)), LAYER_NONE), "w"):
                pass
        except OSError:
            pass
    try:
        pad = pad_mod.Pad(runner.copy_path if runner is not None else a.device)
    except OSError as exc:
        note(f"no pad ({exc}): the watcher ends")
        if runner is not None:
            runner.stop()
        return 0
    note(f"watcher started (pid {os.getpid()}, pad {pad.path})")
    load_at_start()
    w = None
    try:
        w = Watcher(data, pad=pad, bar_mark=LEVEL_BAR_MARK, layer=runner)
        w.run()
    finally:
        (w.pad if w is not None else pad).close()
        layer = w.layer if w is not None else runner
        if layer is not None:
            layer.stop()                 # the real pad's nodes back before anything else runs
        try:
            os.unlink(os.path.join(str(kit.folder(data)), LAYER_READY))
        except OSError:
            pass
        note("watcher ended")
    return 0


if __name__ == "__main__":
    sys.exit(main())
