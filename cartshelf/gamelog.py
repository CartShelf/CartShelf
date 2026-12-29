"""Game logs (owner 2026-12-21: "everything should have detailed logs ... ports, games ... anything that ever crashes"; public release,
so Discord testers can send a crash log). Every game the handheld starts (RetroArch through emulatorlauncher, standalone emulators,
PortMaster ports, the launch queue) runs under this small wrapper:

    python3 -S .../cartshelf/gamelog.py --data DATA --keep DAYS --title T --system S --rom R -- COMMAND...

It starts COMMAND (posix_spawn), waits for it and ends exactly as it ended (the same exit code, or the same signal raised again), so
every caller's checks are unchanged (code 2 = controller arguments refused, MENU + START, leftovers). It never costs fps: the game's
stdout + stderr go straight into output.txt (the kernel writes them; no pipe through us), and the wrapper itself, at nice 10, wakes
every SAMPLE_S for a handful of sysfs reads (about a millisecond).

Per run, DATA/game-logs/<YYYYmmdd-HHMMSS>-<title>/:
  output.txt   the game's own stdout + stderr (over OUTPUT_CAP: its first HEAD_KEEP bytes go to output.head.txt, then it starts again)
  samples.csv  every SAMPLE_S: temperatures, CPU / GPU MHz, per-core busy %, MemAvailable, swap, battery; every PROC_EVERY samples
               the game's processes (name:pid:RSS MB:CPU %)
  kernel.txt   the kernel's lines while the game ran (/dev/kmsg, read live, so a hard reset keeps what was written)
  port-log.txt the end of a PortMaster port's own log.txt, when it changed during the run
  run.json     the game, the command, CartShelf's version, how it ended (exit code / signal / core file / out-of-memory kill /
               MENU + START), the start temperature, peaks
and one line per run in DATA/game-logs/runs.csv.

A crash (a fatal signal, a new core file, or the kernel's segfault / out-of-memory lines about the game) also gets one zip for
testers to send, DATA/crash-logs/<stamp>-<title>.zip (reachable over File sharing: system/cartshelf/crash-logs), with the files
above plus device facts, a backtrace and a mini core, under 10 MB with private values blanked (crash_report.py). CartShelf shows
where it is when it comes back (`take_note`).

Core files: the game gets core_dump.py's limit (its cap, only with its free space); core_dump.tidy keeps only the newest one.
Space (owner: "only if there's space on the SD card ... if there's no space, then too bad"): below MIN_FREE_MB free nothing is
written and the game is simply exec'd; logs stop being written when the card fills up during a run; all game logs together stay
under TOTAL_CAP_MB (oldest deleted first). Kept days (config.json "game_log_days", START > System > Checks > Game logs, default 7,
0 = off): older runs, crash zips and core files are deleted at every game start and at CartShelf's start (`prune`).

Plain Python standard library only, no pygame: it runs beside the game. Nothing here ever stops a game from starting."""
from __future__ import annotations

import json
import os
import re
import signal
import sys
import time

FOLDER = "game-logs"
CRASH_FOLDER = "crash-logs"     # crash_report.FOLDER
NOTE = "last-crash.json"        # in FOLDER: the newest crash, for CartShelf's message on its way back (taken once)
RUNS = "runs.csv"
DAYS = (0, 3, 7, 14, 30)
DEFAULT_DAYS = 7
MIN_FREE_MB = 512               # below this, nothing is written
STOP_FREE_MB = 256              # during a run: below this, writing stops
OUTPUT_CAP = 20 * 1024 * 1024
HEAD_KEEP = 1024 * 1024
TOTAL_CAP_MB = 500
SAMPLE_S = 2.0
PROC_EVERY = 5                  # samples (10 s)
PORT_LOG_TAIL = 2 * 1024 * 1024
KERNEL_LINES_MAX = 5000
CRASH_SIGNALS = {signal.SIGSEGV, signal.SIGBUS, signal.SIGABRT, signal.SIGILL, signal.SIGFPE, getattr(signal, "SIGSYS", 31)}
KERNEL_CRASH = re.compile(r"segfault|unhandled|out of memory|oom-kill|killed process|oom_reaper|internal error|"
                          r"unable to handle|potentially unexpected fatal signal", re.I)
ROOT = "/"
PATTERN_FILE = None             # tests: another core_pattern file
DEVICE_NAMES = ("snum", "mac_addr", "wifi_mac", "bt_mac", "specialstr")      # as in crash_report.py (not loaded beside a game)
EXIT_PRESSED = "/tmp/cartshelf_exit_pressed"   # game-exit-key.sh: the last MENU + START press (in RAM)


# -- settings and wrapping (CartShelf's side) ----------------------------------------------------------------------------------------

def days(cfg) -> int:
    value = getattr(cfg, "game_log_days", DEFAULT_DAYS)
    return value if isinstance(value, int) and value >= 0 else DEFAULT_DAYS


def prune_days(cfg) -> int:
    """How long old logs stay: the setting, or DEFAULT_DAYS when it is Off (Off stops new logs; crash reports not sent yet stay,
    SP 6 2026-12-21: Off + a restart deleted them all)."""
    return days(cfg) or DEFAULT_DAYS


def enabled(cfg) -> bool:
    """On the Knulli handheld, not a dry run, and not turned off."""
    if days(cfg) <= 0 or getattr(cfg, "dry_run", False) or getattr(cfg, "demo", False):
        return False
    from . import game_memory
    return game_memory.handheld(cfg) and sys.platform.startswith("linux")


def wrap(cfg, game, cmd, python=None):
    """`cmd` run under the wrapper (same type: a launcher.Command keeps its cwd), or `cmd` itself when logs are off or it isn't a
    program (a link, no emulator)."""
    try:
        if not cmd or str(cmd[0]).startswith("<") or not enabled(cfg):
            return cmd
        if any(os.path.basename(str(a)) == "gamelog.py" for a in cmd[:3]):
            return cmd                                  # (already wrapped)
        system = getattr(getattr(game, "system", None), "id", "") or ""
        rom = str(getattr(game, "path", "") or "")
        head = [python or sys.executable or "python3", "-S", os.path.abspath(__file__), "--data", str(cfg.data_dir),
                "--keep", str(days(cfg)), "--title", str(getattr(game, "title", "") or ""), "--system", system, "--rom", rom, "--"]
        out = type(cmd)(head + [str(a) for a in cmd]) if isinstance(cmd, list) else head + list(cmd)
        for attr in ("cwd", "found"):
            if hasattr(cmd, attr):
                try:
                    setattr(out, attr, getattr(cmd, attr))
                except AttributeError:
                    pass
        return out
    except Exception:  # noqa: BLE001 - logs never stop a game
        return cmd


def take_note(cfg) -> dict | None:
    """The newest crash's note ({"title", "zip", "share"}), once; None when there is none."""
    path = os.path.join(str(cfg.data_dir), FOLDER, NOTE)
    try:
        with open(path, encoding="utf-8") as f:
            note = json.load(f)
        os.remove(path)
    except (OSError, ValueError):
        return None
    return note if isinstance(note, dict) and note.get("zip") else None


def crash_message(note: dict) -> str:
    where = note.get("share") or note.get("zip")
    if note.get("title") == "CartShelf":
        return f"CartShelf crashed last time. Crash report to send: {where}"
    return f"{note.get('title') or 'The game'} crashed. Crash report to send: {where}"


# -- keeping ------------------------------------------------------------------------------------------------------------------------

def free_mb(path: str) -> int:
    try:
        st = os.statvfs(path)
        return st.f_bavail * st.f_frsize // (1024 * 1024)
    except OSError:
        return 0


def _size(path: str) -> int:
    total = 0
    for top, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(top, name)).st_size
            except OSError:
                pass
    return total


def _remove(path: str) -> None:
    import shutil
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            os.remove(path)
    except OSError:
        pass


def _core_files(pattern_file: str | None = None) -> list:
    """(mtime, path) of the core files (core_dump.core_files: a plain core_pattern folder, or core-save.sh's <data>/cores when the
    kernel pipes cores to it), oldest first; [] when there is no folder to look in."""
    try:
        from cartshelf import core_dump
    except ImportError:
        return []
    try:
        where = core_dump.core_files(pattern_file or PATTERN_FILE or core_dump.PATTERN)
        if where is None:
            return []
        folder, prefix = where
        out = []
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if name.startswith(prefix) and not name.endswith(".part") and os.path.isfile(path) and not os.path.islink(path):
                out.append((os.path.getmtime(path), path))
        return sorted(out)
    except OSError:
        return []


PART_OLD_S = 600                # a core still being saved is never this old: the save was cut off (power-off, a full card)


def _parts(pattern_file: str | None = None) -> list:
    """(mtime, path) of the unfinished core files: core-save.sh writes core.<program>.part and renames it at the end."""
    try:
        from cartshelf import core_dump
        where = core_dump.core_files(pattern_file or PATTERN_FILE or core_dump.PATTERN)
        names = os.listdir(where[0]) if where else []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for name in names:
        path = os.path.join(where[0], name)
        try:
            if name.startswith(where[1]) and name.endswith(".part") and os.path.isfile(path) and not os.path.islink(path):
                out.append((os.path.getmtime(path), path))
        except OSError:                          # finished meanwhile
            pass
    return out


def _cores_since(start: float, wait_s: float = 10.0) -> list:
    """The core files written since `start` (core-save.sh keeps one name per program, so a path seen before can be new again);
    waits up to wait_s while a core of this run is still being saved. A left-over .part from before counts for nothing: one from an
    earlier crash kept the screen black for these 10 s after every game (SP, 2026-12-28)."""
    end = time.monotonic() + wait_s
    while time.monotonic() < end and any(start - 2 <= t <= time.time() + PART_OLD_S for t, _p in _parts()):
        time.sleep(0.2)
    return [p for t, p in _core_files() if t >= start - 1]


def prune(data_dir, keep_days: int, now: float | None = None, total_cap_mb: int = TOTAL_CAP_MB, pattern_file: str | None = None) -> str | None:
    """Delete runs, crash zips and core files older than keep_days (all of them when 0), then the oldest runs past total_cap_mb.
    Returns a line for the log when anything went, else None. Never raises."""
    try:
        now = time.time() if now is None else now
        limit = now - keep_days * 86400
        gone = 0
        for sub in (FOLDER, CRASH_FOLDER):
            root = os.path.join(str(data_dir), sub)
            try:
                names = sorted(os.listdir(root))
            except OSError:
                continue
            for name in names:
                path = os.path.join(root, name)
                if name in (RUNS, NOTE) or not re.match(r"\d{8}-\d{6}", name):
                    continue
                try:
                    if os.path.getmtime(path) < limit:
                        _remove(path)
                        gone += 1
                except OSError:
                    pass
        cores = 0
        for mtime, path in _core_files(pattern_file):
            if mtime < limit:
                _remove(path)
                cores += 1
        for mtime, path in _parts(pattern_file):
            if abs(now - mtime) > PART_OLD_S:
                _remove(path)
                cores += 1
        root = os.path.join(str(data_dir), FOLDER)
        runs = []
        try:
            for name in os.listdir(root):
                path = os.path.join(root, name)
                if re.match(r"\d{8}-\d{6}", name) and os.path.isdir(path):
                    runs.append((name, path, _size(path)))
        except OSError:
            pass
        runs.sort()
        total = sum(r[2] for r in runs)
        while runs and total > total_cap_mb * 1024 * 1024:
            name, path, size = runs.pop(0)
            _remove(path)
            total -= size
            gone += 1
        _trim_runs(os.path.join(root, RUNS))
        if gone or cores:
            return f"game logs: {gone} old run(s) / crash log(s) and {cores} core file(s) deleted (kept {keep_days} days)"
    except Exception as exc:  # noqa: BLE001
        return f"game logs: not tidied ({exc})"
    return None


def tidy_later(cfg):
    """The handheld, once the shelf shows: `prune` on a thread. It asks the card about every kept log; as a step of the start, with the
    loading's files being read beside it, that took 4 s after a big game (SP 4 2026-12-24). Returns the thread, None elsewhere."""
    import logging
    import threading
    from cartshelf import game_memory
    if not game_memory.handheld(cfg):
        return None

    def run():
        line = prune(str(cfg.data_dir), prune_days(cfg))        # (Off: no new logs, the old ones age out as ever)
        if line:
            logging.getLogger("cartshelf.gamelog").info("%s", line)
    t = threading.Thread(target=run, name="log-tidy", daemon=True)
    t.start()
    return t


def _trim_runs(path: str, max_bytes: int = 512 * 1024, keep_lines: int = 2000) -> None:
    try:
        if os.path.getsize(path) <= max_bytes:
            return
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        with open(path + ".part", "w", encoding="utf-8") as f:
            f.writelines(lines[:1] + lines[-keep_lines:])
        _replace(path + ".part", path)
    except OSError:
        pass


# -- readings -----------------------------------------------------------------------------------------------------------------------

class Readings:
    """The device's numbers, from files opened once and read again with pread (sysfs / procfs give fresh values at offset 0)."""

    def __init__(self, root: str = ROOT):
        self.root = root
        self.zones = self._open_glob("sys/class/thermal", "thermal_zone", "temp", "type")
        self.cpus = self._open_glob("sys/devices/system/cpu/cpufreq", "policy", "scaling_cur_freq", None)
        self.dev = self._open_glob("sys/class/devfreq", "", "cur_freq", None)
        self.batt = []
        base = os.path.join(root, "sys/class/power_supply")
        for name in self._list(base):
            kind = self._text(os.path.join(base, name, "type"))
            if kind == "Battery":
                self.batt = [(name, self._fd(os.path.join(base, name, "capacity")), self._fd(os.path.join(base, name, "status")))]
                break
        self.stat = self._fd(os.path.join(root, "proc/stat"))
        self.mem = self._fd(os.path.join(root, "proc/meminfo"))
        self.last_cpu: dict = {}
        self.clk = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        self.last_proc: dict = {}
        self.last_proc_t = None

    @staticmethod
    def _list(path):
        try:
            return sorted(os.listdir(path))
        except OSError:
            return []

    @staticmethod
    def _fd(path):
        try:
            return os.open(path, os.O_RDONLY)
        except OSError:
            return None

    @staticmethod
    def _text(path):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.read().strip()
        except OSError:
            return ""

    def _open_glob(self, sub, prefix, leaf, label_leaf):
        out = []
        base = os.path.join(self.root, sub)
        for name in self._list(base):
            if not name.startswith(prefix):
                continue
            fd = self._fd(os.path.join(base, name, leaf))
            if fd is None:
                continue
            label = self._text(os.path.join(base, name, label_leaf)) if label_leaf else ""
            out.append((label or name, fd))
        return out

    @staticmethod
    def read(fd, n: int = 65536) -> str:
        if fd is None:
            return ""
        try:
            return os.pread(fd, n, 0).decode("ascii", "replace")
        except OSError:
            return ""

    def header(self) -> list:
        cols = ["time", "uptime"]
        cols += [f"temp_{name}_C" for name, _fd in self.zones]
        cols += [f"cpu_{name}_MHz" for name, _fd in self.cpus]
        cols += [f"{name}_MHz" for name, _fd in self.dev]
        cols += [f"core{n}_busy" for n in range(self._ncores())]
        cols += ["mem_avail_MB", "swap_used_MB", "battery", "charging", "game_procs"]
        return cols

    def _ncores(self) -> int:
        return sum(1 for line in self.read(self.stat).splitlines() if re.match(r"cpu\d+ ", line))

    def temps(self) -> list:
        out = []
        for _name, fd in self.zones:
            v = self.read(fd, 32).strip()
            out.append(round(int(v) / 1000, 1) if v.lstrip("-").isdigit() else "")
        return out

    def row(self, procs: str = "") -> list:
        out = [time.strftime("%H:%M:%S"), self.uptime()]
        out += self.temps()
        for _name, fd in self.cpus:
            v = self.read(fd, 32).strip()
            out.append(int(v) // 1000 if v.isdigit() else "")
        for _name, fd in self.dev:
            v = self.read(fd, 32).strip()
            out.append(int(v) // 1000000 if v.isdigit() else "")
        out += self.busy()
        mem = self.meminfo()
        out.append(mem.get("MemAvailable", 0) // 1024 if mem else "")
        out.append((mem.get("SwapTotal", 0) - mem.get("SwapFree", 0)) // 1024 if mem else "")
        if self.batt:
            _n, cap, status = self.batt[0]
            out += [self.read(cap, 16).strip(), self.read(status, 32).strip()]
        else:
            out += ["", ""]
        out.append(procs)
        return out

    def uptime(self):
        v = self.read(self._fd_up(), 64).split()
        return v[0] if v else ""

    def _fd_up(self):
        if not hasattr(self, "_up"):
            self._up = self._fd(os.path.join(self.root, "proc/uptime"))
        return self._up

    def busy(self) -> list:
        out = []
        for line in self.read(self.stat).splitlines():
            m = re.match(r"(cpu\d+) (.*)", line)
            if not m:
                continue
            v = [int(x) for x in m.group(2).split()]
            idle, total = v[3] + (v[4] if len(v) > 4 else 0), sum(v[:8])
            old = self.last_cpu.get(m.group(1))
            self.last_cpu[m.group(1)] = (idle, total)
            if old and total > old[1]:
                out.append(round(100 * (1 - (idle - old[0]) / (total - old[1]))))
            else:
                out.append("")
        return out

    def meminfo(self) -> dict:
        out = {}
        for line in self.read(self.mem).splitlines():
            k, _, rest = line.partition(":")
            if k in ("MemAvailable", "SwapTotal", "SwapFree", "MemFree"):
                try:
                    out[k] = int(rest.split()[0])
                except (ValueError, IndexError):
                    pass
        return out

    def procs(self, top_pid: int) -> list:
        """The game's processes [(name, pid, rss MB, cpu %)], largest first: top_pid and everything below it."""
        table = {}
        proc = os.path.join(self.root, "proc")
        for name in self._list(proc):
            if not name.isdigit():
                continue
            try:
                with open(os.path.join(proc, name, "stat"), "rb") as f:
                    raw = f.read().decode("utf-8", "replace")
            except OSError:
                continue
            comm = raw[raw.find("(") + 1:raw.rfind(")")]
            rest = raw[raw.rfind(")") + 2:].split()
            try:
                table[int(name)] = (comm, int(rest[1]), int(rest[11]) + int(rest[12]), int(rest[21]))
            except (ValueError, IndexError):
                continue
        kids: dict = {}
        for pid, (_c, ppid, _t, _r) in table.items():
            kids.setdefault(ppid, []).append(pid)
        mine, todo = [], [top_pid]
        while todo:
            pid = todo.pop()
            if pid in table:
                mine.append(pid)
                todo.extend(kids.get(pid, []))
        now = time.monotonic()
        dt = (now - self.last_proc_t) if self.last_proc_t else 0
        page = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
        out, seen = [], {}
        for pid in mine:
            comm, _ppid, ticks, rss = table[pid]
            seen[pid] = ticks
            old = self.last_proc.get(pid)
            cpu = round(100 * (ticks - old) / self.clk / dt) if old is not None and dt > 0 else ""
            out.append((comm, pid, round(rss * page / 1048576, 1), cpu))
        self.last_proc, self.last_proc_t = seen, now
        return sorted(out, key=lambda p: -p[2])


class Kernel:
    """The kernel's new lines (/dev/kmsg from the game's start; read without waiting)."""

    def __init__(self, path: str = "/dev/kmsg"):
        try:
            self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            os.lseek(self.fd, 0, os.SEEK_END)
        except OSError:
            self.fd = None

    def lines(self) -> list:
        out = []
        while self.fd is not None:
            try:
                rec = os.read(self.fd, 8192)
            except BlockingIOError:
                break
            except BrokenPipeError:            # (lines overwritten before we read them: go on with the next)
                out.append("[lines lost: the kernel's buffer went round]")
                continue
            except OSError:
                break
            if not rec:
                break
            text = rec.decode("utf-8", "replace")
            head, _, msg = text.partition(";")
            parts = head.split(",")
            try:
                stamp = f"[{int(parts[2]) / 1e6:12.6f}] "
            except (IndexError, ValueError):
                stamp = ""
            out.append(stamp + msg.split("\n", 1)[0])
        return out


# -- the run ------------------------------------------------------------------------------------------------------------------------

def _name(title: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", title).strip("-.")[:40]
    return safe or "game"


def _now_stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def _replace(src: str, dst: str) -> None:
    """safe_fs.replace (retries a moment when the target is held open); an OSError when CartShelf's package can't be found."""
    try:
        from cartshelf import safe_fs
    except ImportError as exc:
        raise OSError(str(exc)) from exc
    safe_fs.replace(src, dst)


def _tail(path: str, n: int) -> bytes:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - n))
            return f.read()
    except OSError:
        return b""


def _port_dir(rom: str, roms_root: str = "/userdata/roms"):
    """The folder a PortMaster .sh names in GAMEDIR, or None (the same rules as the dev Bugs tab, which public builds don't
    have): GAMEDIR="/$directory/ports/<name>" ($directory = roms, i.e. <roms_root>/ports/<name>) or
    GAMEDIR="$(dirname -- "$(readlink -f -- "$0")")/<name>" (beside the .sh)."""
    try:
        with open(rom, "r", encoding="utf-8", errors="replace") as f:
            text = f.read(32 * 1024)
    except OSError:
        return None
    line = next((ln.strip() for ln in text.splitlines() if ln.strip().startswith("GAMEDIR=")), "")
    value = line[len("GAMEDIR="):].strip()
    if not value:
        return None
    if "dirname" in value and "$0" in value:
        rest = value[value.rindex(")") + 1:].strip("\"' ")
        gamedir = os.path.join(os.path.dirname(os.path.realpath(rom)), rest.lstrip("/"))
    else:
        gamedir = value.strip("\"'")
        for var in ("${directory}", "$directory"):
            gamedir = gamedir.replace(var, "roms")
        gamedir = "/" + gamedir.lstrip("/")
        if not os.path.isdir(gamedir) and "/ports/" in gamedir:
            gamedir = os.path.join(roms_root, "ports", gamedir.split("/ports/", 1)[1])
    gamedir = os.path.normpath(gamedir)
    return gamedir if os.path.isdir(gamedir) else None


def _port_log(rom: str, roms_root: str = "/userdata/roms"):
    """A PortMaster port's own log: log.txt in its GAMEDIR, else its newest .log; None if none."""
    if not rom.endswith(".sh"):
        return None
    try:
        gamedir = _port_dir(rom, roms_root)
        if not gamedir:
            return None
        best = os.path.join(gamedir, "log.txt")
        if not os.path.isfile(best):
            logs = [os.path.join(gamedir, n) for n in os.listdir(gamedir) if n.endswith((".log", "log.txt"))]
            best = max(logs, key=os.path.getmtime, default="")
        return best or None
    except Exception:  # noqa: BLE001
        return None


class Run:
    def __init__(self, data: str, title: str, system: str, rom: str, cmd: list, root: str = ROOT):
        self.data, self.title, self.system, self.rom, self.cmd = data, title, system, rom, cmd
        self.stamp = _now_stamp()
        base = os.path.join(data, FOLDER)
        os.makedirs(base, exist_ok=True)
        self.dir = os.path.join(base, f"{self.stamp}-{_name(title)}")
        n = 1
        while os.path.exists(self.dir):
            n += 1
            self.dir = os.path.join(base, f"{self.stamp}-{_name(title)}-{n}")
        os.makedirs(self.dir)
        self.out_path = os.path.join(self.dir, "output.txt")
        self.out = os.open(self.out_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        os.write(self.out, f"--- CartShelf game log {time.strftime('%Y-%m-%d %H:%M:%S')}: {' '.join(cmd)}\n".encode("utf-8", "replace"))
        self.read = Readings(root)
        self.kernel = Kernel(os.path.join(root, "dev/kmsg"))
        self.samples = open(os.path.join(self.dir, "samples.csv"), "w", encoding="utf-8", buffering=1)
        self.samples.write(",".join(self.read.header()) + "\n")
        self.kfile = open(os.path.join(self.dir, "kernel.txt"), "w", encoding="utf-8", buffering=1)
        self.klines = 0
        self.kcrash: list = []
        self.writing = True
        self.head_saved = False
        self.start_wall, self.start_mono = time.time(), time.monotonic()
        self.start_temps = self.read.temps()
        self.peak_temp = max([t for t in self.start_temps if t != ""], default=None)
        self.min_avail = None
        self.peak_rss: dict = {}
        self.n = 0

    def tick(self, pid: int) -> None:
        """One sample (and the kernel's new lines). Never raises."""
        try:
            self.n += 1
            if self.n % PROC_EVERY == 1:
                if free_mb(self.dir) < STOP_FREE_MB:
                    self._stop_writing()
            procs = ""
            if self.n % PROC_EVERY == 1:
                got = self.read.procs(pid)
                procs = " ".join(f"{c}:{p}:{r}:{u}" for c, p, r, u in got[:8])
                for c, _p, r, _u in got:
                    self.peak_rss[c] = max(self.peak_rss.get(c, 0), r)
            row = self.read.row(procs)
            temps = [t for t in row[2:2 + len(self.read.zones)] if t != ""]
            if temps:
                self.peak_temp = max([self.peak_temp or temps[0]] + temps)
            mem = self.read.meminfo().get("MemAvailable")
            if mem is not None:
                self.min_avail = mem // 1024 if self.min_avail is None else min(self.min_avail, mem // 1024)
            if self.writing:
                self.samples.write(",".join(str(v).replace(",", ";") for v in row) + "\n")
            self._kernel()
            self._cap_output()
        except Exception:  # noqa: BLE001 - a reading never stops the game
            pass

    def _kernel(self) -> None:
        for line in self.kernel.lines():
            if KERNEL_CRASH.search(line):
                self.kcrash.append(line)
            if self.writing and self.klines < KERNEL_LINES_MAX:
                self.kfile.write(line + "\n")
                self.klines += 1

    def _cap_output(self) -> None:
        try:
            size = os.fstat(self.out).st_size
        except OSError:
            return
        if size <= (OUTPUT_CAP if self.writing else 0):
            return
        if self.writing and not self.head_saved:
            with open(self.out_path, "rb") as f, open(os.path.join(self.dir, "output.head.txt"), "wb") as h:
                h.write(f.read(HEAD_KEEP))
            self.head_saved = True
        os.ftruncate(self.out, 0)
        os.write(self.out, f"--- {time.strftime('%H:%M:%S')}: output over {size // 1048576} MB, earlier part dropped "
                           "(its start is in output.head.txt)\n".encode())

    def _stop_writing(self) -> None:
        if self.writing:
            self.writing = False
            os.write(self.out, b"--- the card is almost full: game log stopped\n")

    def end(self, status: int, data: str) -> dict:
        """After the game: run.json, runs.csv, and for a crash the zip + CartShelf's note. Returns run.json's content."""
        self._kernel()
        self.tick_last = self.read.row("")
        dur = round(time.monotonic() - self.start_mono, 1)
        sig = os.WTERMSIG(status) if os.WIFSIGNALED(status) else None
        code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else None
        cores = _cores_since(self.start_wall)
        forced = self._closed_on_purpose(data)
        why = []
        if sig is not None:
            why.append(f"signal {sig} ({_signame(sig)})")
        elif code and code > 128 and code - 128 in CRASH_SIGNALS:
            why.append(f"exit {code} = signal {code - 128} ({_signame(code - 128)}) in the game")
        elif code and code >= 256 - 64 and 256 - code in CRASH_SIGNALS:
            why.append(f"exit {code} = signal {256 - code} ({_signame(256 - code)}) passed on by emulatorlauncher")
        if cores:
            why.append("core file " + ", ".join(os.path.basename(c) for c in cores))
        if self.kcrash:
            why.append("kernel: " + self.kcrash[-1][:200])
        crashed = bool(why) and not (sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP) and not cores and not self.kcrash)
        if forced and not cores and not self.kcrash:
            crashed = False
        info = {"title": self.title, "system": self.system, "rom": self.rom, "command": self.cmd, "cartshelf": _version(),
                "kernel": os.uname().release if hasattr(os, "uname") else "", "start": time.strftime("%Y-%m-%d %H:%M:%S",
                time.localtime(self.start_wall)), "seconds": dur, "exit_code": code, "signal": sig, "closed_with_menu_start": forced,
                "crashed": crashed, "why": why, "core_files": cores, "kernel_crash_lines": self.kcrash[-20:],
                "start_temps_C": dict(zip([n for n, _f in self.read.zones], self.start_temps)), "peak_temp_C": self.peak_temp,
                "min_mem_avail_MB": self.min_avail, "peak_rss_MB": dict(sorted(self.peak_rss.items(), key=lambda kv: -kv[1])[:8]),
                "log_folder": self.dir}
        for f in (self.samples, self.kfile):
            try:
                f.close()
            except OSError:
                pass
        try:
            os.write(self.out, f"--- the game ended after {dur} s: "
                               f"{'signal ' + str(sig) if sig is not None else 'exit ' + str(code)}\n".encode())
            os.close(self.out)
        except OSError:
            pass
        port_log = _port_log(self.rom)                    # (looked for now: a port may write its first log.txt during the run)
        if port_log:
            try:
                if os.path.getmtime(port_log) >= self.start_wall - 2:
                    with open(os.path.join(self.dir, "port-log.txt"), "wb") as f:
                        f.write(_tail(port_log, PORT_LOG_TAIL))
                    info["port_log"] = port_log
            except OSError:
                pass
        if self.writing:
            _write_json(os.path.join(self.dir, "run.json"), info)
            try:
                runs = os.path.join(data, FOLDER, RUNS)
                new = not os.path.exists(runs)
                with open(runs, "a", encoding="utf-8") as f:
                    if new:
                        f.write("start,title,system,seconds,exit,signal,crashed,peak_temp_C,min_mem_MB,folder\n")
                    f.write(",".join(str(v).replace(",", ";") for v in (info["start"], self.title, self.system, dur, code, sig,
                            int(crashed), self.peak_temp, self.min_avail, os.path.basename(self.dir))) + "\n")
            except OSError:
                pass
            if crashed:
                self._crash_zip(info, cores, data)
        return info

    def _closed_on_purpose(self, data: str) -> bool:
        """MENU + START (Knulli's emukill; game-exit-key.sh marks every press in RAM, and the start loop's handoff/exit-pressed) or
        the in-game menu's Quit (its mark), during this run."""
        if os.path.exists(os.path.join(data, "handoff", "exit-pressed")):
            return True
        for path in (EXIT_PRESSED, os.path.join(data, "ingame", "quit-asked")):
            try:
                if os.path.getmtime(path) >= self.start_wall - 1:
                    return True
            except OSError:
                pass
        return False

    def _crash_zip(self, info: dict, cores: list, data: str) -> None:
        """One file for testers to send (crash_report.py: under 10 MB, private values blanked); CartShelf's note on the way back."""
        try:
            from cartshelf import crash_report
        except ImportError:
            return
        files = {}
        for name in ("kernel.txt", "output.head.txt", "output.txt", "port-log.txt", "samples.csv"):
            if os.path.exists(os.path.join(self.dir, name)):
                files[name] = os.path.join(self.dir, name)
        for name, path in (("config.json", os.path.join(data, "config.json")),
                           ("knulli.conf", "/userdata/system/knulli.conf"), ("batocera.conf", "/userdata/system/batocera.conf"),
                           ("retroarchcustom.cfg", "/userdata/system/configs/retroarch/retroarchcustom.cfg"),
                           ("cartshelf.log", os.path.join(data, "cartshelf.log")), ("boot.log", os.path.join(data, "boot.log"))):
            if os.path.isfile(path) and not (name == "batocera.conf" and "knulli.conf" in files):
                files[name] = path
        path = crash_report.build(data, os.path.basename(self.dir), info, files, cores[-1] if cores else None)
        if path:
            info["crash_report"] = path
            _write_json(os.path.join(self.dir, "run.json"), info)
            share = path.replace("/userdata/", "", 1) if path.startswith("/userdata/") else path
            _write_json(os.path.join(data, FOLDER, NOTE), {"title": self.title, "zip": path, "share": share})


def own_crash_report(data: str, pattern_file: str | None = None) -> str | None:
    """CartShelf's own crash (main.py, the start after it): one report zip like a game's, with fault.log (every Python thread's
    stack), crash-dmesg.txt, CartShelf's logs and its core (the newest core since the run before this one whose program is Python).
    Leaves the note for the first frame. Returns the zip's path or None."""
    try:
        from cartshelf import crash_report
        fault = os.path.join(data, "fault.log")
        text = _tail(fault, 256 * 1024).decode("utf-8", "replace")
        starts = re.findall(r"--- CartShelf started (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", text)
        since = time.mktime(time.strptime(starts[-2], "%Y-%m-%d %H:%M:%S")) if len(starts) >= 2 else 0
        last = text.rfind("--- CartShelf started", 0, text.rfind("--- CartShelf started"))
        crash_text = text[last:] if last >= 0 else text
        fatal = next((ln.strip() for ln in crash_text.splitlines() if ln.startswith("Fatal Python error")), "Fatal Python error")
        core = None
        for mtime, path in reversed(_core_files(pattern_file)):
            if mtime < since - 1:
                break
            try:
                c = crash_report.Core(path)
                exe = c.files[0][3] if c.files else ""
                c.close()
            except Exception:  # noqa: BLE001
                continue
            if "python" in os.path.basename(exe):
                core = path
                break
        info = {"title": "CartShelf", "program": "CartShelf", "system": "cartshelf", "cartshelf": _version(), "crashed": True,
                "why": [fatal] + ([f"core file {os.path.basename(core)}"] if core else []), "core_files": [core] if core else [],
                "previous_start": starts[-2] if len(starts) >= 2 else ""}
        files = {}
        for name, path in (("fault.log", fault), ("crash-dmesg.txt", os.path.join(data, "crash-dmesg.txt")),
                           ("cartshelf.log", os.path.join(data, "cartshelf.log")), ("boot.log", os.path.join(data, "boot.log")),
                           ("perf.log", os.path.join(data, "perf.log")), ("config.json", os.path.join(data, "config.json")),
                           ("knulli.conf", "/userdata/system/knulli.conf")):
            if os.path.isfile(path):
                files[name] = path
        path = crash_report.build(data, f"{_now_stamp()}-CartShelf", info, files, core)
        if path:
            os.makedirs(os.path.join(data, FOLDER), exist_ok=True)
            share = path.replace("/userdata/", "", 1) if path.startswith("/userdata/") else path
            _write_json(os.path.join(data, FOLDER, NOTE), {"title": "CartShelf", "zip": path, "share": share})
        return path
    except Exception:  # noqa: BLE001
        return None


def _signame(sig: int) -> str:
    try:
        return signal.Signals(sig).name
    except ValueError:
        return str(sig)


def _version() -> str:
    try:
        import cartshelf
        return getattr(cartshelf, "__version__", "")
    except ImportError:
        return ""


def _write_json(path: str, data: dict) -> None:
    try:
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        _replace(path + ".part", path)
    except OSError:
        pass


def _core_limit(data: str) -> None:
    """The game's core limit: core_dump.py's cap when its folder has room (inherited by the game and what it starts)."""
    try:
        from cartshelf import core_dump
        core_dump.enable(data)
    except Exception:  # noqa: BLE001
        pass


def _parse(argv: list) -> tuple:
    opts = {"--data": "", "--keep": str(DEFAULT_DAYS), "--title": "", "--system": "", "--rom": ""}
    i = 0
    while i < len(argv) and argv[i] != "--":
        if argv[i] in opts and i + 1 < len(argv):
            opts[argv[i]] = argv[i + 1]
            i += 2
        else:
            i += 1
    return opts, argv[i + 1:]


def main(argv=None, root: str = ROOT, sample_s: float = SAMPLE_S, own_process: bool = True) -> int:
    """`own_process` False (tests): no nice, no exec, signals and the mask given back, a signal's end returned as -signal."""
    opts, cmd = _parse(sys.argv[1:] if argv is None else argv)
    if not cmd:
        print("gamelog.py: no command", file=sys.stderr)
        return 2
    data = opts["--data"]
    try:
        keep = int(opts["--keep"])
    except ValueError:
        keep = DEFAULT_DAYS
    run = None
    if data and keep > 0:
        try:
            prune(data, keep)
            if free_mb(data) >= MIN_FREE_MB:
                if own_process:
                    _core_limit(data)
                run = Run(data, opts["--title"], opts["--system"], opts["--rom"], cmd, root)
        except Exception:  # noqa: BLE001
            run = None
    if run is None and not own_process:
        import subprocess
        return subprocess.call(cmd)
    if run is None:                                      # off, no room or no data folder: the game alone, as if we weren't here
        try:
            os.execvp(cmd[0], cmd)
        except OSError as exc:
            print(f"gamelog.py: {cmd[0]}: {exc}", file=sys.stderr)
            return 127
    return _supervise(run, cmd, data, sample_s, own_process)


def _supervise(run: Run, cmd: list, data: str, sample_s: float, own_process: bool = True) -> int:
    old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGCHLD})
    old_handlers = {}
    try:
        # (Knulli's launcher prints its whole environment into the log: not this handheld's serial number and addresses, 2026-12-29)
        pid = os.posix_spawnp(cmd[0], cmd, {k: v for k, v in os.environ.items() if k not in DEVICE_NAMES},
                              file_actions=[(os.POSIX_SPAWN_DUP2, run.out, 1), (os.POSIX_SPAWN_DUP2, run.out, 2),
                                            (os.POSIX_SPAWN_CLOSE, run.out)],
                              setsigmask=(), setsigdef=(signal.SIGPIPE, signal.SIGXFSZ, signal.SIGCHLD))
    except OSError as exc:
        os.write(run.out, f"--- not started: {exc}\n".encode())
        run.end(127 << 8, data)
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
        return 127

    def forward(sig, _frame):
        try:
            os.kill(pid, sig)
        except OSError:
            pass
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT, signal.SIGUSR1, signal.SIGUSR2):
        try:
            old_handlers[s] = signal.signal(s, forward)
        except (OSError, ValueError):
            pass
    if own_process:
        try:
            os.nice(10)                                   # (after the spawn: the game keeps its own priority)
        except OSError:
            pass
    run.tick(pid)
    status = None
    while status is None:
        signal.sigtimedwait({signal.SIGCHLD}, sample_s)
        try:
            got, st = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            got, st = pid, 0
        if got == pid:
            status = st
        else:
            run.tick(pid)
    run.end(status, data)
    if not own_process:
        for s, h in old_handlers.items():
            signal.signal(s, h)
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
        return -os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)
    if os.WIFSIGNALED(status):                            # end the same way: the same signal, without a core of our own
        sig = os.WTERMSIG(status)
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_CORE, (0, resource.getrlimit(resource.RLIMIT_CORE)[1]))
        except (ImportError, OSError, ValueError):
            pass
        signal.signal(sig, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {sig})
        os.kill(os.getpid(), sig)
        return 128 + sig
    return os.WEXITSTATUS(status)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    if sys.path and os.path.abspath(sys.path[0] or ".") == here:
        sys.path[0] = os.path.dirname(here)               # the app folder: `cartshelf` is a package, its modules don't shadow the stdlib
    sys.exit(main())
