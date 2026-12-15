"""System Information > Storage: what fills the card, as one coloured bar and a paragraph under the rows (owner, 2026-12-04:
"just a breakdown of what file types are taking up the SD ... like this % games and this % scraped art and this % OS").
Read-only: nothing is ever moved, changed or deleted; the only files written are CartShelf's own cache/storage.json and
cache/storage-games.json (the biggest game files and what the disc lists name, for Free up space: storage_clean.py).

Measured without walking everything (no du of the whole card):
- Free and the partition's size: statvfs (shutil.disk_usage), at once.
- OS: Knulli's own partitions on the same card (boot with the system squashfs, ...), from /proc/partitions; never a walk of /.
- Games, Ports, Scraped art, Saves, BIOS, CartShelf: a walk of only those folders (file sizes from the folder listing).
- Other: what the partition says is used, minus what those folders hold.
Games first: the walk runs on a thread of the lowest priority, paced, and only while CartShelf is on screen. It waits while a
game runs (or while the PC window is hidden) and goes on afterwards; it is never one of handoff's jobs, so it never keeps a
game waiting. Only real folders are followed: no symlinks, no junctions, no folder twice, no other filesystem, never /proc,
/sys, /dev or /run.
The last result is kept with its time and shown at once; the page says "as of <time>" or "Counting ..." while it refreshes.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

# key, the name shown, its colour in the bar (in this order, left to right; Free is the bar's own dark ground)
PARTS = (
    ("games", "Games", (226, 86, 78)),
    ("ports", "Ports", (238, 146, 60)),
    ("art", "Scraped art", (234, 200, 72)),
    ("saves", "Saves", (104, 194, 104)),
    ("bios", "BIOS", (72, 186, 188)),
    ("cartshelf", "CartShelf", (92, 136, 230)),
    ("os", "OS", (168, 116, 222)),
    ("other", "Other", (160, 162, 170)),
    ("counting", "Not counted yet", (104, 106, 116)),
    ("free", "Free", (58, 60, 70)),
)
NAMES = {k: n for k, n, _ in PARTS}
COUNTED = ("games", "ports", "art", "saves", "bios", "cartshelf")      # the walked ones

# folders inside a system's ROM folder (or a port's) that hold scraped media, saves or BIOS, not games (library.SKIP_DIRS)
ROM_ART = {"images", "videos", "manuals", "media", "downloaded_images", "downloaded_videos", "thumbnails"}
ROM_SAVES = {"saves", "states"}
ROM_BIOS = {"bios"}
# CartShelf's art and media caches in its data folder (android/move_data.BIG without its own carts and wallpapers). Not cache/
# (what CartShelf makes itself: blur and cart pictures, sounds, the library) nor consoles/ (console photos, often the user's
# own): those count as CartShelf (manager, 2026-12-05)
APP_ART = ("labels", "boxart", "cartphotos", "altart", "shapes", "videos", "covers", "achievements")
NEVER = ("/proc", "/sys", "/dev", "/run")
USERDATA = Path("/userdata")
SYSTEM_POINT = "/boot"                          # Knulli's boot partition (the system squashfs lives on it)
USER_POINTS = ("/userdata", "/media", "/mnt")   # a system card's partition mounted here holds user data, not Knulli
CACHE_NAME = "storage.json"
GAMES_NAME = "storage-games.json"
BIG_FILE = 1 << 20       # game files this big or bigger are kept by name for Free up space (smaller ones never make its list)
MOST_FILES = 8000        # at most this many of them (the biggest)
LISTS = (".cue", ".gdi", ".m3u", ".ccd", ".toc")     # disc lists: what they name is kept too (romdelete.LISTS)
STALE = 10 * 60          # a result this old is counted again when the page opens
EVERY, NAP = 64, 0.004   # the walk rests NAP seconds after every EVERY entries (the menu stays smooth on the SP)
WAIT = 0.5               # how often a paused walk looks again
STEP_BITS = 26           # Scanner.progress counts 64 MiB steps (the page is drawn again as it grows; redraw.py)
THREAD = "storage scan"  # (not in handoff.JOB_THREADS on purpose: a game never waits for it)


class Stopped(Exception):
    pass


# -- what is where ---------------------------------------------------------------------------------------------

def plan(roms_dir, data_dir, userdata=None, app_root=None) -> list:
    """The folders to walk and what each one holds, [(Path, key)]. A planned folder inside another is counted as itself only
    (ports inside roms, roms inside the PC's data folder, the art caches inside the data folder)."""
    roms_dir, data_dir = Path(roms_dir), Path(data_dir)
    roots = [(roms_dir, "games"), (roms_dir / "ports", "ports")]
    if userdata is not None:                     # Knulli: the rest of the user's partition that has a name of its own
        u = Path(userdata)
        roots += [(u / "saves", "saves"), (u / "bios", "bios"),
                  (u / "system" / ".emulationstation" / "downloaded_media", "art")]
    roots += [(data_dir, "cartshelf")] + [(data_dir / name, "art") for name in APP_ART]
    if app_root is not None:
        roots.append((Path(app_root), "cartshelf"))
    out, seen = [], set()
    for path, key in roots:
        k = _norm(path)
        if k not in seen:
            seen.add(k)
            out.append((path, key))
    return out


def child_key(key: str, name: str) -> str:
    """What a folder named `name` inside a `key` folder holds."""
    low = name.lower()
    if key in ("games", "ports"):
        if low in ROM_ART:
            return "art"
        if key == "games" and low in ROM_SAVES:
            return "saves"
        if key == "games" and low in ROM_BIOS:
            return "bios"
    return key


def _norm(path) -> str:
    p = os.path.normpath(os.path.abspath(str(path)))
    return os.path.normcase(p)


def _never(path: str) -> bool:
    p = path.replace("\\", "/")
    return any(p == n or p.startswith(n + "/") for n in NEVER)


def size_of(st) -> int:
    """The room a file takes: its blocks where the system gives them (a cluster's slack counts), else its length."""
    blocks = getattr(st, "st_blocks", 0) or 0
    return blocks * 512 if blocks > 0 else max(0, st.st_size)


def cluster_of(path) -> int:
    """The filesystem's allocation unit (exFAT on the SP: 128 KiB), read once per count; 0 where it can't be told."""
    try:
        return int(os.statvfs(path).f_frsize) if hasattr(os, "statvfs") else 0
    except (OSError, ValueError):
        return 0


def on_disk(st, cluster: int = 0) -> int:
    """size_of, and where the system gives no blocks (exFAT through FUSE: lengths only) the length rounded up to whole
    clusters, as du counts it (manager, 2026-12-05: so a folder of small files isn't read low and Other high)."""
    size = size_of(st)
    if cluster > 0 and not (getattr(st, "st_blocks", 0) or 0):
        size = -(-size // cluster) * cluster
    return size


def _list_names(path: str) -> list:
    """What a disc list names, as written ([] when it can't be read)."""
    from . import romdelete
    try:
        return [str(n) for n in romdelete._names(path)][:64]
    except (OSError, ValueError, romdelete.Refused):
        return []


def walk(root, key, counts: dict, *, skip=frozenset(), seen=None, dev=None, pace=lambda: None, systems=None, games=None,
         cluster=0) -> None:
    """Add the files under `root` to counts[key] (and its media / save / BIOS folders to theirs). Real folders only: symlinks
    and junctions are passed over, so is a folder already seen, one on another filesystem (`dev`), one in `skip` (counted
    as itself) and /proc, /sys, /dev, /run. pace() is called every EVERY entries (it rests, waits, or raises Stopped).
    With `systems` (the ROMs folder): its games' files are also added up per top folder, systems["gba"] (lower case); with
    `games` ({"files": {}, "lists": {}}) the big ones are kept by their path under root ("psx/a.bin", lower case) and the
    disc lists' names too. Folders starting with "." (CartShelf's trash) are counted, never kept per system."""
    seen = set() if seen is None else seen
    root = str(root)
    stack, n = [(root, key, None)], 0
    while stack:
        folder, k, top = stack.pop()
        try:
            entries = os.scandir(folder)
        except OSError:
            continue
        with entries:
            for e in entries:
                n += 1
                if n % EVERY == 0:
                    pace()
                try:
                    if e.is_symlink() or getattr(e, "is_junction", lambda: False)():
                        continue
                    if e.is_dir(follow_symlinks=False):
                        path = os.path.join(folder, e.name)
                        if _never(path) or _norm(path) in skip:
                            continue
                        st = os.stat(path, follow_symlinks=False)
                        if dev is not None and st.st_dev != dev:
                            continue
                        mark = (st.st_dev, st.st_ino)
                        if st.st_ino:
                            if mark in seen:
                                continue
                            seen.add(mark)
                        if top is None and systems is not None:
                            sub = "" if e.name.startswith(".") else e.name.lower()
                        else:
                            sub = top
                        stack.append((path, child_key(k, e.name), sub))
                    elif e.is_file(follow_symlinks=False):
                        st = e.stat(follow_symlinks=False)
                        size = on_disk(st, cluster)
                        counts[k] = counts.get(k, 0) + size
                        if top and k == "games":
                            systems[top] = systems.get(top, 0) + size
                            if games is not None:
                                low = e.name.lower()
                                if st.st_size >= BIG_FILE or low.endswith(LISTS):
                                    rel = os.path.relpath(os.path.join(folder, e.name), root).replace(os.sep, "/").lower()
                                    games["files"][rel] = size
                                    if low.endswith(LISTS):
                                        games["lists"][rel] = _list_names(os.path.join(folder, e.name))
                except OSError:
                    continue


# -- the OS's partitions -----------------------------------------------------------------------------------------

def _unescape(s: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), s)


def mounts(mounts_text: str):
    """(mount point, source, type) for each line of /proc/mounts' text."""
    for line in mounts_text.splitlines():
        bits = line.split()
        if len(bits) >= 3:
            yield _unescape(bits[1]), _unescape(bits[0]), bits[2]


def mount_of(path, mounts_text: str):
    """(mount point, source, type) of the mount holding `path`, from /proc/mounts' text; None if none matches."""
    p = str(path).replace("\\", "/")
    best = None
    for point, source, kind in mounts(mounts_text):
        if p == point or p.startswith(point.rstrip("/") + "/"):
            if best is None or len(point) > len(best[0]):
                best = (point, source, kind)
    return best


def _partition(source: str):
    """/dev/mmcblk0p1 -> ("mmcblk0p1", "mmcblk0"); None for anything that isn't a partition of a disk."""
    if not source.startswith("/dev/"):
        return None
    name = source.rsplit("/", 1)[-1]
    disk = disk_of(name)
    return None if disk == name else (name, disk)


def _sizes(partitions_text: str) -> dict:
    """/proc/partitions' sizes in bytes, by name."""
    out = {}
    for line in partitions_text.splitlines():
        bits = line.split()
        if len(bits) == 4 and bits[2].isdigit():
            out[bits[3]] = int(bits[2]) * 1024
    return out


def disk_of(name: str) -> str:
    """mmcblk0p4 -> mmcblk0, nvme0n1p2 -> nvme0n1, sda1 -> sda; a whole disk's own name stays."""
    m = re.match(r"^((?:mmcblk|nvme\d+n|loop|md)\d+)p\d+$", name)
    if m:
        return m.group(1)
    m = re.match(r"^((?:sd|vd|hd|xvd)[a-z]+)\d+$", name)
    return m.group(1) if m else name


def os_bytes(source: str, partitions_text: str) -> int:
    """The other partitions of the disk the user's partition (`source`, /dev/mmcblk0p4) is on: Knulli's boot partition with
    its system squashfs and the rest of its own. From /proc/partitions' sizes (1 KiB blocks); 0 when it isn't a partition."""
    if not source.startswith("/dev/"):
        return 0
    name = source.rsplit("/", 1)[-1]
    disk = disk_of(name)
    if disk == name:
        return 0
    total = 0
    for line in partitions_text.splitlines():
        bits = line.split()
        if len(bits) != 4 or not bits[2].isdigit():
            continue
        part = bits[3]
        if part not in (name, disk) and disk_of(part) == disk:
            total += int(bits[2]) * 1024
    return total


def system_card(user_source: str, mounts_text: str, partitions_text: str, statvfs=None):
    """A handheld with two cards (Knulli's sharedevice=ANYEXTERNAL: /userdata on the games card, Knulli on the other): the
    system card's size and what Knulli's mounted partitions on it use, {"used", "size"} in bytes (owner's pick, 2026-12-05:
    "System card: Knulli X GB of Y GB" under the bar). None with one card (its OS is in the bar) or when unsure. The size
    from /proc/partitions, the use from statvfs of the system partitions mounted (/boot ...); never a walk of /. A partition
    of that card mounted for user data (/userdata, /media, /mnt) isn't Knulli's."""
    statvfs = os.statvfs if statvfs is None else statvfs
    found = list(mounts(mounts_text))
    boot = next((_partition(s) for p, s, _ in found if p == SYSTEM_POINT), None)
    user = _partition(user_source)
    if boot is None or user is None or boot[1] == user[1]:
        return None
    disk = boot[1]
    size = _sizes(partitions_text).get(disk)
    if not size:
        return None
    used, seen = 0, set()
    for point, source, _ in found:
        part = _partition(source)
        if part is None or part[1] != disk or source in seen:
            continue
        if any(point == u or point.startswith(u + "/") for u in USER_POINTS):
            continue
        try:
            st = statvfs(point)
        except OSError:
            continue
        seen.add(source)
        used += max(0, st.f_blocks - st.f_bfree) * st.f_frsize
    return {"used": used, "size": size}


def knulli_disks(path):
    """(OS bytes on the card holding `path`, the system card or None): Linux only; (0, None) elsewhere or when unsure."""
    try:
        text = Path("/proc/mounts").read_text(encoding="utf-8", errors="replace")
        found = mount_of(os.path.realpath(path), text)
        if found is None:
            return 0, None
        parts = Path("/proc/partitions").read_text(encoding="utf-8", errors="replace")
        return os_bytes(found[1], parts), system_card(found[1], text, parts)
    except (OSError, ValueError, AttributeError):
        return 0, None


def knulli_os(path) -> int:
    """OS bytes on the card holding `path` (Linux only; 0 elsewhere or when unsure)."""
    return knulli_disks(path)[0]


# -- the result ------------------------------------------------------------------------------------------------

def result(counts: dict, total: int, free: int, os_size: int, at: float, done: bool, card=None, systems=None) -> dict:
    """What the page shows: the counted parts, OS, Other (= used on the partition and not counted) and Free; with two cards,
    the system card too ("card": {"used", "size"}, not part of the bar)."""
    parts = {k: int(counts.get(k, 0)) for k in COUNTED}
    used = max(0, total - free)
    rest = max(0, used - sum(parts.values()))
    parts["os"] = int(os_size)
    parts["other" if done else "counting"] = rest
    parts["free"] = max(0, int(free))
    res = {"v": 1, "at": at, "done": done, "total": int(total) + int(os_size), "parts": parts}
    if card:
        res["card"] = {"used": int(card["used"]), "size": int(card["size"])}
    if systems:
        res["systems"] = {k: int(v) for k, v in systems.items() if v > 0}
    return res


def system_bytes(res, system):
    """What a system's games take in a count (its ROM folder and the other names it goes by, systems.py), or None when
    the count has no sizes per system (one kept before they were counted) or none of its folders."""
    sizes = (res or {}).get("systems")
    if not isinstance(sizes, dict):
        return None
    got = [sizes[f] for f in {system.id.lower(), *(f.lower() for f in system.folders)} if f in sizes]
    return sum(got) if got else None


def card_words(res) -> str:
    """ "System card: Knulli 2.3 GB of 15.9 GB.", or "" with one card."""
    card = (res or {}).get("card")
    if not isinstance(card, dict) or not card.get("size"):
        return ""
    return f"System card: Knulli {size_words(card.get('used', 0))} of {size_words(card['size'])}."


def breakdown(res: dict) -> list:
    """[(key, name, colour, bytes, share 0..1)] in the bar's order; parts with nothing in them are left out (Free stays)."""
    if not res:
        return []
    parts, total = res.get("parts", {}), max(1, sum(res.get("parts", {}).values()))
    return [(k, name, col, parts[k], parts[k] / total) for k, name, col in PARTS
            if k in parts and (parts[k] > 0 or k == "free")]


def size_words(n: int) -> str:
    gb = n / 2 ** 30
    if gb >= 100:
        return f"{gb:.0f} GB"
    if gb >= 1:
        return f"{gb:.1f} GB"
    mb = n / 2 ** 20
    return f"{mb:.0f} MB" if mb >= 1 else "<1 MB"


def share_words(share: float) -> str:
    if share <= 0:
        return "0%"
    return "<1%" if share < 0.005 else f"{share * 100:.0f}%"


def when_words(at: float, now: float | None = None) -> str:
    now = time.time() if now is None else now
    t, today = time.localtime(at), time.localtime(now)
    clock = time.strftime("%H:%M", t)
    if (t.tm_year, t.tm_yday) == (today.tm_year, today.tm_yday):
        return clock
    return f"{t.tm_mday} {time.strftime('%b', t)}, {clock}"


# -- the scanner ---------------------------------------------------------------------------------------------------

def _low_priority() -> None:
    """Linux: this thread (only) at the lowest CPU priority; the menu and a game come first."""
    if sys.platform.startswith("linux"):
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
        except (OSError, AttributeError):
            pass


class Scanner:
    """One per app (for_app). start() counts on a thread; shown() is the result to draw now: the live count while there's
    no earlier one, else the kept one until the new one is done."""

    def __init__(self, roots, where, cache: Path, *, os_size=lambda: 0, card=lambda: None, paused=lambda: False, nap=NAP,
                 clock=time.time):
        self.roots, self.where, self.cache = list(roots), Path(where), Path(cache)
        self.os_size, self.card, self.paused, self.nap, self.clock = os_size, card, paused, nap, clock
        self.kept = self._load()
        self.live = None
        self.failed = False
        self.progress = 0        # what is counted so far, in STEP_BITS steps: a plain value, so redraw.py draws the bar again
        self._counts = None      # as it grows (it compares the App's objects' plain values between frames)
        self._games = None       # storage-games.json, once read (games())
        self._stop = threading.Event()
        self._thread = None

    # the kept result
    def _load(self):
        try:
            res = json.loads(self.cache.read_text(encoding="utf-8"))
            return res if isinstance(res, dict) and res.get("v") == 1 and res.get("done") else None
        except (OSError, ValueError):
            return None

    def _save(self, res) -> None:
        try:
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache.with_name(self.cache.name + ".tmp")
            tmp.write_text(json.dumps(res), encoding="utf-8")
            from . import safe_fs
            safe_fs.replace(tmp, self.cache)
        except OSError as exc:
            log.info("storage: the result wasn't kept (%s)", exc)

    def _save_games(self, games, at, root) -> None:
        """cache/storage-games.json: the biggest MOST_FILES game files and every disc list (written before storage.json, so
        a kept count never points at older names)."""
        files = games["files"]
        if len(files) > MOST_FILES:
            keep = sorted(files, key=lambda k: -files[k])[:MOST_FILES]
            files = {k: files[k] for k in keep} | {k: files[k] for k in games["lists"] if k in files}
        data = {"v": 1, "at": at, "root": str(root or ""), "files": files, "lists": games["lists"]}
        path = self.cache.with_name(GAMES_NAME)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            from . import safe_fs
            safe_fs.replace(tmp, path)
            self._games = None
        except OSError as exc:
            log.info("storage: the game sizes weren't kept (%s)", exc)

    def games(self):
        """The kept game files of the last finished count ({"at", "root", "files", "lists"}), or None; read once per count."""
        if self.kept is None:
            return None
        have = getattr(self, "_games", None)
        if have is not None and have.get("at") == self.kept.get("at"):
            return have
        try:
            data = json.loads(self.cache.with_name(GAMES_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or data.get("v") != 1 or data.get("at") != self.kept.get("at") \
                or not isinstance(data.get("files"), dict) or not isinstance(data.get("lists"), dict):
            return None
        self._games = data
        return data

    # the thread
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def stale(self, now=None) -> bool:
        now = self.clock() if now is None else now
        return self.kept is None or not 0 <= now - self.kept.get("at", 0) < STALE

    def start(self, force=False) -> bool:
        """Count again (on its own thread) when the kept result is old or missing; True if it started."""
        if self.running or not (force or self.stale()):
            return False
        self._stop.clear()
        self.failed = False
        self._thread = threading.Thread(target=self._run, name=THREAD, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout=None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _pace(self) -> None:
        if self._stop.is_set():
            raise Stopped
        counts = self._counts
        if counts is not None:
            self.progress = sum(counts.values()) >> STEP_BITS
        while self.paused():                 # a game runs, the window is hidden: wait, then go on where it was
            if self._stop.wait(WAIT):
                raise Stopped
        if self.nap:
            time.sleep(self.nap)

    def _run(self) -> None:
        _low_priority()
        began = time.monotonic()
        try:
            usage = shutil.disk_usage(self.where)
            os_size, card = self.os_size(), self.card()
            here = os.stat(self.where).st_dev
            counts = {k: 0 for k in COUNTED}
            self._counts, self.progress = counts, 0
            self.live = (counts, usage, os_size, card)
            roots = [(p, k) for p, k in self.roots if _on(p, here)]
            skip = {_norm(p) for p, _ in roots}
            seen, systems, games = set(), {}, {"files": {}, "lists": {}}
            cluster = cluster_of(self.where)
            for i, (path, key) in enumerate(roots):
                first = key == "games" and i == 0                     # the ROMs folder (plan() puts it first)
                walk(path, key, counts, skip=skip - {_norm(path)}, seen=seen, dev=here, pace=self._pace,
                     systems=systems if first else None, games=games if first else None, cluster=cluster)
            res = result(counts, usage.total, usage.free, os_size, self.clock(), True, card, systems)
            self._save_games(games, res["at"], roots[0][0] if roots and roots[0][1] == "games" else None)
            self._save(res)
            self.kept = res
            log.info("storage: counted in %.1f s: %s", time.monotonic() - began,
                     ", ".join(f"{k} {size_words(v)}" for k, v in res["parts"].items() if v))
        except Stopped:
            log.info("storage: count stopped")
        except Exception:  # noqa: BLE001 - a count must never take CartShelf down
            self.failed = True
            log.exception("storage: count failed")
        finally:
            self.live, self._counts = None, None

    # what the page shows
    def shown(self):
        live = self.live
        if self.kept is None and live is not None:
            counts, usage, os_size, card = live
            return result(dict(counts), usage.total, usage.free, os_size, self.clock(), False, card)
        return self.kept

    def system_words(self, system) -> str:
        """ " · 4.1 GB" for a console's hold sheet, from the last finished count only (it never starts one), or ""."""
        if system is None or self.kept is None:
            return ""
        n = system_bytes(self.kept, system)
        return f" · {size_words(n)}" if n else ""

    def words(self, place="card") -> str:
        """The help paragraph's words under the bar; with two cards, the system card's line after them."""
        card = card_words(self.shown())
        if self.kept is not None:
            when = when_words(self.kept["at"], self.clock())
            said = f"Counting again ... (as of {when})." if self.running else f"As of {when}."
        elif self.running:
            said = f"Counting what's on the {place} ..."
        else:
            said = f"Couldn't count the {place}." if self.failed else f"What's on the {place}."
        return f"{said} {card}" if card else said


def _on(path, dev) -> bool:
    try:
        return os.stat(path).st_dev == dev and Path(path).is_dir()
    except OSError:
        return False


def for_app(app):
    """The app's scanner (made once; nothing is counted until start()). None where it doesn't apply (Android, a test app
    without folders, a headless run: previews, the SP guard, the self-test and demo recordings keep the plain row, so a
    count racing their pictures never makes them differ)."""
    have = getattr(app, "_storage", None)
    if have is not None:
        return have
    if getattr(app, "_headless", False):
        return None
    cfg = app.cfg
    roms, data = getattr(cfg, "roms_dir", None), getattr(cfg, "data_dir", None)
    if roms is None or data is None:
        return None
    from .config import PROJECT_ROOT, on_device
    knulli = on_device() and getattr(cfg, "profile", "") == "rg34xx-sp"
    roms = Path(roms)
    where = roms if roms.exists() else roms.parent
    app_root = Path(sys.executable).parent if getattr(sys, "frozen", False) else PROJECT_ROOT

    def paused() -> bool:
        if getattr(app, "game_running", False):
            return True
        playing = getattr(app, "playing_now", None)
        if callable(playing) and playing():
            return True
        nap = getattr(app, "nap", None)                     # PC: the window is hidden (pc/pause.py)
        return bool(getattr(nap, "state", False))

    scan = Scanner(plan(roms, data, USERDATA if knulli else None, app_root), where, Path(data) / "cache" / CACHE_NAME,
                   os_size=(lambda: knulli_os(where)) if knulli else (lambda: 0),
                   card=(lambda: knulli_disks(where)[1]) if knulli else (lambda: None), paused=paused)
    app._storage = scan
    return scan
