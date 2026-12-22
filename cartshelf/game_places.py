"""Where the games are on a handheld that isn't the RG SP's Knulli (2026-12-21): every ROM and port on the
device, for the PortMaster build, which runs on other firmwares.

The Knulli SP never uses this: there `library.FINDER` stays None and the scan is exactly what it was (roms/<id> plus each
system's `folders`). When it is switched on (`wanted`), `find()` gives a `Places`:
  roots   folders that hold one folder per system (Knulli's roms/, muOS's ROMS/, TrimUI's Roms/ ...), the configured
          roms folder first
  ports   folders that hold PortMaster's launcher scripts (.sh at the top), where they are not a roots' ports folder
from three cheap sources:
  1. KNOWN: each firmware's own places, from PortMaster-GUI's path table (harbourmaster/config.py detect_paths and each
     platform's control.txt, read 2026-12-21). Only places that exist count; several firmwares can match.
  2. a fallback over the mounted cards (/proc/mounts, data file systems only): a roms / ports folder at the top of a
     card or one folder down. A few dozen directory listings, never a walk through the games.
  3. a folder that is a merge of others (muOS /mnt/union, ROCKNIX's games-internal / games-external under
     /storage/roms) is skipped, so no game shows twice.
Folder names are matched in any case and in other firmwares' naming (`FOLDER_NAMES`, rom_sniff.FOLDER_ALIASES, a
"(GBA)" at the end of a long name).

Cost: it runs inside library.scan (so once per start, on the quiet rescan after a quick start, and at START > Rescan
games), never before the first frame. Everything is read through `root` so tests build a fake card tree.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path

from .record import record   # (not dataclasses: no exec() at import, 4b)

log = logging.getLogger(__name__)

ENV = "CARTSHELF_FIND_GAMES"          # "1" on / "0" off, wins over the profile (tests, a developer on a Linux handheld)
ON_PROFILES = {"portmaster"}         # the PortMaster build (CARTSHELF_PROFILE=portmaster). Never rg34xx-sp: the SP is unchanged

# (firmware, marks: any one existing means it may be this firmware, ROM roots, ports script folders, merged folders to skip)
# Paths are relative to `root`. PortMaster-GUI harbourmaster/config.py + <platform>/control.txt, 2026-12-21.
KNOWN = (
    ("Knulli", ("userdata/system/knulli.conf",), ("userdata/roms",), ("userdata/roms/ports",), ()),
    ("Batocera", ("usr/share/batocera", "userdata/system/batocera.conf"), ("userdata/roms",), ("userdata/roms/ports",), ()),
    ("muOS", ("opt/muos", "mnt/mmc/MUOS"), ("mnt/mmc/ROMS", "mnt/sdcard/ROMS", "mnt/usb/ROMS"),
     ("mnt/mmc/ROMS/Ports", "mnt/sdcard/ROMS/Ports"), ("mnt/union",)),
    # ROCKNIX, JELOS, UnofficialOS, AmberELEC, EmuELEC: /storage/roms (a merge of both cards where there are two)
    ("ROCKNIX family", ("storage/roms",), ("storage/roms",), ("storage/roms/ports_scripts", "storage/roms/ports"),
     ("storage/games-internal", "storage/games-external")),
    ("ArkOS family", ("opt/system", "roms2"), ("roms", "roms2"), ("roms/ports", "roms2/ports"), ()),
    ("TrimUI", ("usr/trimui",), ("mnt/SDCARD/Roms",), ("mnt/SDCARD/Roms/PORTS", "mnt/SDCARD/Data/ports"), ()),
    ("spruce", ("mnt/SDCARD/spruce", "mnt/sdcard/spruce"), ("mnt/SDCARD/Roms",),
     ("mnt/SDCARD/Roms/PORTS", "mnt/SDCARD/Roms/PORTS64", "mnt/SDCARD/Roms/ports"), ()),
    ("Onion", ("mnt/SDCARD/.tmp_update",), ("mnt/SDCARD/Roms",), ("mnt/SDCARD/Roms/PORTS", "mnt/SDCARD/MIYOO_EX/ports"), ()),
)
RETRODECK_CONF = ".var/app/net.retrodeck.retrodeck/config/retrodeck/retrodeck.json"   # under the home folder

ROM_DIR_NAMES = {"roms", "games"}    # a card's games folder, any case ("Roms", "ROMS", "ROMs")
PORT_DIR_NAMES = {"ports", "ports64"}
DATA_FS = {"vfat", "exfat", "ext4", "ext3", "ext2", "f2fs", "ntfs", "ntfs3", "fuseblk", "btrfs", "xfs", "fuse.mergerfs",
           "sdcardfs", "fuse.exfat", "fuse.ntfs-3g"}
SYSTEM_MOUNTS = ("/", "/boot", "/flash", "/proc", "/sys", "/dev", "/tmp", "/run", "/usr", "/etc", "/var", "/opt", "/bin",
                 "/sbin", "/lib", "/lib64", "/overlay", "/rom", "/squashfs")
MEDIA_MOUNTS = ("/run/media",)     # under /run, but where cards are (not /run/muos/storage: binds of muOS's own folders)
MAX_MOUNTS = 24                      # the fallback looks at this many mounts at most
MAX_CHILDREN = 48                    # ... and this many folders on each

# Other firmwares' folder names for our systems, lower case (muOS 2606's folder.json, checked on SP 5: short and long names;
# TrimUI / Miyoo / spruce upper-case codes). rom_sniff.FOLDER_ALIASES adds the drop folder's names.
FOLDER_NAMES = {
    "nes": ("nes", "fc", "fds", "famicom", "nintendo entertainment system", "nintendo famicom",
            "nintendo famicom disk system"),
    "snes": ("snes", "sfc", "superfamicom", "nintendo super entertainment system", "nintendo super famicom"),
    "megadrive": ("genesis", "md", "megadrive", "nomad", "sega genesis", "sega mega drive", "sega nomad"),
    "mastersystem": ("ms", "sms", "mastersystem", "sega master system"),
    "gamegear": ("gg", "gamegear", "sega game gear"),
    "segacd": ("segacd", "megacd", "mdcd", "sega mega-cd", "sega cd"),
    "sega32x": ("sega32x", "32x", "thirtytwox", "sega 32x"),
    "gb": ("gb", "nintendo game boy", "gameboy"),
    "gbc": ("gbc", "nintendo game boy color", "gameboycolor"),
    "gba": ("gba", "nintendo game boy advance", "gameboyadvance"),
    "nds": ("ds", "nds", "nintendo ds"),
    "n64": ("n64", "nintendo 64"),
    "psx": ("ps", "ps1", "psx", "playstation", "sony playstation"),
    "psp": ("psp", "sony playstation portable"),
    "pcengine": ("pce", "tg16", "turbografx", "pcengine", "pc engine", "turbografx-16"),
    "pcenginecd": ("pcecd", "tgcd", "tg16cd", "turbografxcd", "pcenginecd", "pc engine cd-rom\u00b2", "turbografx cd"),
    "dreamcast": ("dc", "dreamcast", "sega dreamcast"),
    "c64": ("c64", "commodore", "commodore 64"),
    "fbneo": ("fbneo", "fba", "fbn", "final burn neo", "final burn alpha", "cps1", "cps2", "cps3"),
    "mame": ("mame", "arcade", "mame arcade"),
    "neogeo": ("neogeo", "snk neo geo"),
    "atari2600": ("a2600", "atari", "atari2600", "atari 2600"),
    "atari7800": ("a7800", "atari7800", "atari 7800"),
    "ngpc": ("ngp", "ngpc", "neo geo pocket", "neo geo pocket color"),
    "lynx": ("lynx", "atarilynx", "atari lynx"),
    "wswanc": ("ws", "wsc", "wswan", "wswanc", "wonderswan", "wonderswan color"),
    "virtualboy": ("vb", "virtualboy", "nintendo virtual boy"),
    "saturn": ("saturn", "sega saturn"),
    "scummvm": ("scummvm",),
    "pico8": ("pico8", "pico-8", "pico"),
    "dos": ("dos", "dosbox"),
    "ports": ("ports", "port", "ports64"),
}
_CODE = re.compile(r"\(([^()]+)\)\s*$")   # "Nintendo - Game Boy Advance (GBA)": the code in brackets at the end


@record
class Places:
    roots: list                # [Path] folders with one folder per system; the configured roms folder first
    ports: list                # [Path] PortMaster script folders outside the roots
    firmware: str = ""         # what matched, for the log ("muOS", "fallback" ...)


def wanted(cfg) -> bool:
    """Switched on for this run? CARTSHELF_FIND_GAMES wins; else the PortMaster build. Never the Knulli SP's profile, the
    PC, Android or the desktop dev run (preview / guard renders stay as they are)."""
    env = os.environ.get(ENV, "").strip()
    if env in ("0", "1"):
        return env == "1"
    return getattr(cfg, "profile", "") in ON_PROFILES and sys.platform.startswith("linux")


def install(cfg) -> None:
    """At start-up: give library.scan its finder when this run wants one (nothing is read yet: the scan calls it)."""
    from . import library
    if not wanted(cfg):
        library.FINDER = None
        return
    roms = Path(cfg.roms_dir)
    library.FINDER = lambda: find(roms)
    log.info("game finder on: firmware ROM folders, PortMaster folders and the cards are looked at in every scan")


# -- finding ------------------------------------------------------------------------------------------------------------

def _p(root: str, rel: str) -> str:
    return os.path.join(root, rel)


def _is_dir(path: str) -> bool:
    try:
        return os.path.isdir(path)
    except (OSError, ValueError):
        return False


def _exists(path: str) -> bool:
    try:
        return os.path.lexists(path)
    except (OSError, ValueError):
        return False


def _real(path) -> str:
    try:
        return os.path.normcase(os.path.realpath(path))
    except (OSError, ValueError):
        return os.path.normcase(os.path.abspath(path))


def _dirs(path: str, cap: int = 0) -> list:
    """Names of the folders in `path` (not hidden), at most `cap` (0 = all); [] when it can't be listed."""
    out = []
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir():
                        out.append(entry.name)
                except OSError:
                    continue
                if cap and len(out) >= cap:
                    break
    except OSError:
        return []
    return out


def _has_scripts(path: str) -> bool:
    try:
        with os.scandir(path) as it:
            return any(e.name.lower().endswith(".sh") and not e.name.startswith(".") for e in it)
    except OSError:
        return False


def norm(name: str) -> str:
    """A folder name as matched: lower case, no spaces, dashes or underscores."""
    return re.sub(r"[\s\-_]+", "", name.lower())


def _lookup() -> dict:
    from .rom_sniff import FOLDER_ALIASES
    table = {norm(k): v for k, v in FOLDER_ALIASES.items()}
    for sid, names in FOLDER_NAMES.items():
        for n in names:
            table[norm(n)] = sid
    return table


_TABLE: dict = {}


def system_of(name: str, known_ids=()) -> str:
    """Our system id for a firmware's folder name, or "". `known_ids`: ids that match as themselves (our own folders)."""
    if not _TABLE:
        _TABLE.update(_lookup())
    key = norm(name)
    if key in known_ids:
        return key
    hit = _TABLE.get(key, "")
    if not hit:
        code = _CODE.search(name)
        if code:
            hit = _TABLE.get(norm(code.group(1)), "")
    return hit


def _looks_like_roms(path: str) -> bool:
    """A folder with at least one system folder in it (any naming)."""
    return any(system_of(n) for n in _dirs(path, MAX_CHILDREN * 4))


def _mounts(root: str) -> list:
    """Data mounts from /proc/mounts (card / USB file systems), not the system's own."""
    try:
        with open(_p(root, "proc/mounts"), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        parts = line.split()
        if len(parts) < 3:
            continue
        point, fs = parts[1].replace("\\040", " "), parts[2]
        if fs not in DATA_FS:
            continue
        media = any(point == m or point.startswith(m + "/") for m in MEDIA_MOUNTS)
        if not media and any(point == s or (s != "/" and point.startswith(s + "/")) for s in SYSTEM_MOUNTS):
            continue
        if point not in out:
            out.append(point)
    return out[:MAX_MOUNTS]


def _from_mounts(root: str, skip: list) -> tuple:
    """(roms folders, ports folders) found at the top of a mounted card or one folder down."""
    roms, ports = [], []
    for point in _mounts(root):
        base = _p(root, point.lstrip("/"))
        if any(_inside(base, s) for s in skip):
            continue
        for name in _dirs(base, MAX_CHILDREN):
            low, full = name.lower(), os.path.join(base, name)
            if low in ROM_DIR_NAMES and _looks_like_roms(full):
                roms.append(full)
            elif low in PORT_DIR_NAMES and _has_scripts(full):
                ports.append(full)
            elif system_of(name):
                continue                          # a system folder at the top: the card itself is a roms folder
            else:
                for sub in _dirs(full, MAX_CHILDREN):
                    s_low, s_full = sub.lower(), os.path.join(full, sub)
                    if s_low in ROM_DIR_NAMES and _looks_like_roms(s_full):
                        roms.append(s_full)
                    elif s_low in PORT_DIR_NAMES and _has_scripts(s_full):
                        ports.append(s_full)
        if sum(1 for n in _dirs(base, MAX_CHILDREN) if system_of(n)) >= 2:
            roms.append(base)                     # a card that is all system folders (ArkOS's /roms2, a games-only card)
    return roms, ports


def _inside(path: str, folder: str) -> bool:
    a, b = _real(path), _real(folder)
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def _retrodeck(root: str, home: str) -> tuple:
    conf = os.path.join(home, RETRODECK_CONF) if home else ""
    roms = ""
    try:
        with open(_p(root, conf.lstrip("/")) if conf else "", encoding="utf-8") as f:
            data = json.load(f)
        paths = data.get("paths", {}) if isinstance(data, dict) else {}
        roms = paths.get("roms_path") or (os.path.join(paths["rd_home_path"], "roms") if paths.get("rd_home_path") else "")
    except (OSError, ValueError, TypeError, KeyError):
        pass
    if not roms and home:
        roms = os.path.join(home, "retrodeck", "roms")
    if not roms:
        return [], []
    full = _p(root, roms.lstrip("/"))
    return ([full] if _is_dir(full) else []), [os.path.join(full, "portmaster")]


def find(roms_dir, root: str = "/", home: str | None = None) -> Places:
    """Every games folder on this device (see the module's docstring). `root` = the file system's top (tests: a fake tree)."""
    home = os.path.expanduser("~") if home is None else home
    roots, ports, skip, names = [], [], [], []
    for name, marks, rom_dirs, port_dirs, merged in KNOWN:
        if not any(_exists(_p(root, m)) for m in marks):
            continue
        names.append(name)
        roots += [_p(root, r) for r in rom_dirs]
        ports += [_p(root, d) for d in port_dirs]
        skip += [_p(root, m) for m in merged]
    rd_roms, rd_ports = _retrodeck(root, home)
    if rd_roms:
        names.append("RetroDECK")
        roots += rd_roms
        ports += rd_ports
    m_roms, m_ports = _from_mounts(root, skip)
    if m_roms or m_ports:
        names.append("cards")
    roots += m_roms
    ports += m_ports

    out_roots, seen = [Path(roms_dir)], {_real(roms_dir)}   # the configured folder first, always (even when missing, as before)
    for r in roots:
        real = _real(r)
        if real in seen or any(_inside(r, s) for s in skip) or not _is_dir(r):
            continue
        seen.add(real)
        out_roots.append(Path(r))
    out_ports = []
    for d in ports:
        real = _real(d)
        if real in seen or any(_inside(d, s) for s in skip) or not _is_dir(d):
            continue
        # a roots' own ports folder is scanned with that root; listed here only when it lives elsewhere
        if any(os.path.dirname(real) == _real(r) and system_of(os.path.basename(d)) == "ports" for r in out_roots):
            continue
        seen.add(real)
        out_ports.append(Path(d))
    return Places(out_roots, out_ports, ", ".join(names) or "none")


# -- what library.scan_system walks --------------------------------------------------------------------------------------

class Folders:
    """Each root listed once per scan; `for_system` gives (folder, key prefix) pairs for one system."""

    def __init__(self, roms_dir, places: Places):
        self.main = _real(roms_dir)
        self.places = places
        self._names: dict = {}

    def _listed(self, root: Path) -> list:
        key = str(root)
        if key not in self._names:
            self._names[key] = _dirs(key)
        return self._names[key]

    def for_system(self, system) -> list:
        own = {system.id, *(f.lower() for f in system.folders)}
        out = []
        for root in self.places.roots:
            main = _real(root) == self.main
            for name in self._listed(root):
                low = name.lower()
                if low in own:
                    hit = system.id
                else:
                    hit = system_of(name)
                if hit != system.id:
                    continue
                folder = root / name
                if main:
                    # keys as before: "<id>:<file>" in the system's own folder (any case), "<id>:<folder>/<file>" in another
                    prefix = f"{system.id}:" if low == system.id else f"{system.id}:{name}/"
                else:
                    prefix = f"{system.id}:{root.as_posix().lstrip('/')}/{name}/"
                out.append((folder, prefix))
        if system.id == "ports":
            out += [(d, f"ports:{d.as_posix().lstrip('/')}/") for d in self.places.ports]
        return out


def describe(places: Places) -> str:
    """One log line: where games were looked for."""
    return (f"games looked for in ({places.firmware}): " + ", ".join(str(r) for r in places.roots)
            + ("; ports in " + ", ".join(str(p) for p in places.ports) if places.ports else ""))
