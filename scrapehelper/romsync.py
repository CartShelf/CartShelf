"""The Helper's Games tab: which games are only on the PC, only on the SD card, or on both; and copying them across
(2026-12-02, owner's pick B: two columns, both directions).

Built on ROM Tools (romtools/): its scan (Knulli's system folders and the other layouts' names, .cue / .gdi tracks,
.m3u disc sets) and its copy step (each file written as "<name>.part", read back and SHA-256 checked, then renamed;
never over an existing file; Stop leaves no half file). Rules (owner):
  * COPY only: nothing is ever moved or deleted, on either side; a file already at the destination is never
    overwritten (it's skipped and said so).
  * The same game = the same file name and size. Only when the sizes agree but the names don't are the files' CRC32s
    compared (a renamed copy). Same name, different size = a different file: never copied over, listed.
  * To the SD: roms/<CartShelf's system id>/ (Knulli's folders, systems.py). To the PC: the folder name the PC already
    uses for that console (e.g. "genesis"), else the system id; sub-folders (a disc game's own folder) kept.
  * BIOS / firmware / keys are never copied: listed as skipped. Ports (PortMaster scripts) aren't games here.
  * Nothing is downloaded (no network code here or in romtools).
  * A free-space check per direction (5 % margin): the button says why it can't run instead of overfilling.
"""
from __future__ import annotations

import os
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from cartshelf.systems import BY_ID
from romtools import importer, scan as rscan

# BIOS / firmware / key files by name. Words a game title may hold too ("Key", "Keys") are NOT used; only file names
# emulators look for, "bios" / "firmware" as a separate word, and key files (.keys).
BIOS_NAME = re.compile(r"^scph\d|^dc_(boot|flash)\.|^disksys\.rom$|^syscard\d|\.keys$|^gba_bios|^bios[79]\.bin$|"
                       r"^kick\d+\.rom$|^(dc|psx|ps2|segacd|saturn)_?bios|^bios_cd_[uej]\.bin$", re.I)
# "bios" / "firmware" as a word only on image-type files (a game called "Firmware Fighter.md" is still a game)
BIOS_WORD = re.compile(r"(^|[^a-z])(bios|firmware)([^a-z].*)?\.(bin|rom|img)$", re.I)
SKIP_SYSTEMS = {"ports"}                 # PortMaster scripts: not games to copy


def is_bios(name: str) -> bool:
    """A BIOS / firmware / key file by its name (never copied by the Games tab)."""
    base = os.path.basename(name)
    return bool(BIOS_NAME.search(base) or BIOS_WORD.search(base))


@dataclass
class Game:
    side: str                       # "pc" | "sd"
    system: str
    name: str                       # the game's file name (the .cue / .m3u for disc games)
    rel: str                        # below its system folder, with "/" (keeps a game's own sub-folder)
    folder: str                     # the system folder's name on this side (e.g. "genesis")
    files: list = field(default_factory=list)   # [(source Path, path relative to the system folder)]
    size: int = 0
    crc: str = ""                   # the whole file's CRC32, worked out only for a possible renamed match


@dataclass
class Console:
    system: str
    name: str
    only_pc: list = field(default_factory=list)
    only_sd: list = field(default_factory=list)
    both: list = field(default_factory=list)           # [(pc Game, sd Game)]
    differ: list = field(default_factory=list)         # [(pc Game, sd Game)]: same name, a different file
    skipped: list = field(default_factory=list)        # [(side, name, why)]: BIOS / keys ...

    def size(self, side: str) -> int:
        return sum(g.size for g in (self.only_pc if side == "pc" else self.only_sd))


@dataclass
class Compare:
    consoles: list = field(default_factory=list)
    pc_roots: list = field(default_factory=list)
    card_roms: str = ""
    pc_folder: dict = field(default_factory=dict)      # system -> the PC's own folder for it (where copies go)
    errors: list = field(default_factory=list)

    def all(self, side: str) -> list:
        return [g for c in self.consoles for g in (c.only_pc if side == "pc" else c.only_sd)]


# -- where the PC keeps games --------------------------------------------------------------------------------------------

def pc_roots(extra=()) -> list:
    """The PC's ROM folders that exist: CartShelf PC's own, the user's ES-DE / EmuDeck folder, RetroBat's and
    EmuDeck's usual places, then the folders the user added. A folder with a roms\\ folder in it counts as that."""
    found = []
    try:
        from . import cards
        found.append(cards.pc_place().roms_dir)
        found.append(cards._esde_roms())
    except Exception:          # an odd install: the usual places still count
        pass
    home = Path.home()
    for drive in ("C:", "D:", "E:", "F:"):
        found += [Path(drive + "\\RetroBat\\roms"), Path(drive + "\\Emulation\\roms")]
    found += [home / "Emulation" / "roms", *[Path(p) for p in extra]]
    out, seen = [], set()
    for p in found:
        if not p:
            continue
        p = Path(p)
        if (p / "roms").is_dir():
            p = p / "roms"
        try:
            key = os.path.normcase(str(p.resolve()))
        except OSError:
            continue
        if key in seen or not p.is_dir():
            continue
        seen.add(key)
        out.append(p)
    return out


# -- one side ------------------------------------------------------------------------------------------------------------

def _tracks(cue: Path) -> list:
    """The files a .cue / .gdi names (FILE "x" lines / a .gdi's 5th field), relative to it."""
    out = []
    try:
        text = cue.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    if cue.suffix.lower() == ".gdi":
        for line in text.splitlines()[1:]:
            f = line.split()
            if len(f) >= 5:
                out.append(f[4].strip('"'))
    else:
        out += re.findall(r'FILE\s+"([^"]+)"', text, re.I)
    return out


def _files(e, by_path: dict) -> list:
    """(source, path relative to the game's own folder) for a game and everything it needs: .cue / .gdi tracks, an
    .m3u's discs (also in a hidden sub-folder such as .multidisc/, which the scan doesn't walk) and their tracks."""
    out = list(importer._game_files(e))
    if e.ext == ".m3u":
        here = Path(e.path).parent
        for line in e.m3u:
            disc = here / line.strip().replace("\\", "/")
            if not disc.is_file():
                continue
            rel = Path(line.strip().replace("\\", "/"))
            out.append((disc, rel.as_posix()))
            if disc.suffix.lower() in (".cue", ".gdi"):
                for t in _tracks(disc):
                    if (disc.parent / t).is_file():
                        out.append((disc.parent / t, (rel.parent / t).as_posix()))
    seen, uniq = set(), []
    for src, rel in out:
        if rel.casefold() not in seen:
            seen.add(rel.casefold())
            uniq.append((src, rel))
    return uniq


def side_games(root, side: str, cache=None, cancelled=None) -> tuple:
    """({system: {name key: Game}}, [(system, name, why)] skipped, {system: folder name}) for one side."""
    s = rscan.scan(root, "library", cache=cache, cancelled=cancelled)
    roms = Path(s.roms)
    by_path = {os.path.normcase(os.path.normpath(e.path)): e for e in s.entries}
    games: dict = {}
    skipped: list = []
    folders: dict = {}
    for e in s.entries:
        system = e.system or e.folder_sys
        if not e.is_game or e.in_m3u or system not in BY_ID or system in SKIP_SYSTEMS:
            continue
        name = os.path.basename(e.path)
        if is_bios(name):
            skipped.append((system, name, "BIOS / firmware / keys: never copied"))
            continue
        top = e.rel.split("/")[0]
        folders.setdefault(system, top)
        try:
            rel_dir = Path(e.path).parent.relative_to(roms / top)
        except ValueError:
            rel_dir = Path()
        files = [(src, (rel_dir / rel).as_posix()) for src, rel in _files(e, by_path)]
        size = 0
        for src, _rel in files:
            try:
                size += src.stat().st_size
            except OSError:
                pass
        g = Game(side, system, name, (rel_dir / name).as_posix(), top, files, size)
        games.setdefault(system, {}).setdefault(name.casefold(), g)
    return games, skipped, folders


def _crc(path) -> str:
    c = 0
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            c = zlib.crc32(b, c)
    return f"{c & 0xFFFFFFFF:08x}"


def _same_content(a: Game, b: Game) -> bool:
    """Only for a pair of the same size with different names: the files' CRC32s (worked out once)."""
    if a.size != b.size or len(a.files) != 1 or len(b.files) != 1:
        return False
    try:
        a.crc = a.crc or _crc(a.files[0][0])
        b.crc = b.crc or _crc(b.files[0][0])
    except OSError:
        return False
    return a.crc.lower() == b.crc.lower()


def compare(pc, card_root, cache=None, cancelled=None) -> Compare:
    """Both sides, console by console. `pc`: the PC's ROM folders; `card_root`: the card (its roms\\ is used)."""
    out = Compare(pc_roots=[str(p) for p in pc])
    card = Path(card_root)
    card_roms = card / "roms" if (card / "roms").is_dir() else card
    out.card_roms = str(card_roms)
    pc_games: dict = {}
    for root in pc:
        try:
            g, sk, folders = side_games(root, "pc", cache, cancelled)
        except OSError as exc:
            out.errors.append(f"{root}: {exc}")
            continue
        for system, items in g.items():
            for k, v in items.items():
                pc_games.setdefault(system, {}).setdefault(k, v)
        for system, folder in folders.items():
            out.pc_folder.setdefault(system, str(Path(root) / folder))
        for system, name, why in sk:
            _console(out, system).skipped.append(("pc", name, why))
    sd_games, sk, _folders = side_games(card_roms, "sd", cache, cancelled)
    for system, name, why in sk:
        _console(out, system).skipped.append(("sd", name, why))
    for system in sorted(set(pc_games) | set(sd_games), key=lambda s: BY_ID[s].name.casefold()):
        con = _console(out, system)
        a, b = dict(pc_games.get(system, {})), dict(sd_games.get(system, {}))
        for k in sorted(set(a) & set(b)):
            pair = (a.pop(k), b.pop(k))
            (con.both if pair[0].size == pair[1].size else con.differ).append(pair)
        for k in sorted(a):                       # renamed copies: same size, then the same CRC32
            g = a[k]
            twin = next((kk for kk, h in b.items() if h.size == g.size and _same_content(g, h)), None)
            if twin is not None:
                con.both.append((g, b.pop(twin)))
                continue
            con.only_pc.append(g)
        con.only_sd = [b[k] for k in sorted(b)]
    out.consoles = [c for c in out.consoles if c.only_pc or c.only_sd or c.both or c.differ or c.skipped]
    out.consoles.sort(key=lambda c: c.name.casefold())
    return out


def _console(out: Compare, system: str) -> Console:
    for c in out.consoles:
        if c.system == system:
            return c
    c = Console(system, BY_ID[system].name)
    out.consoles.append(c)
    return c


# -- copying ---------------------------------------------------------------------------------------------------------

def plan(games, to: str, cmp: Compare, pc_dest=None) -> importer.Plan:
    """The copy plan for `games` (all from one side) to the other side. to = "sd" | "pc". pc_dest: the PC folder
    the user picked for copies (default: the PC's own folder for each console, else the first PC ROM folder)."""
    if to == "sd":
        roms = Path(cmp.card_roms)
    else:
        roms = Path(pc_dest) if pc_dest else (Path(cmp.pc_roots[0]) if cmp.pc_roots else None)
    p = importer.Plan(str(roms or ""), str(roms or ""))
    if roms is None:
        p.blocked = "No PC folder to copy into: add one (Add folder) or pick where copies go."
        return p
    taken: set = set()
    for g in games:
        if to == "sd":
            dst_dir = roms / g.system                                     # Knulli's folder for the system
        else:
            own = cmp.pc_folder.get(g.system)
            dst_dir = Path(own) if own and not pc_dest else roms / (Path(own).name if own else g.system)
        for src, rel in g.files:
            dst = dst_dir / rel
            why = importer._reserve(dst, taken)
            size = 0
            try:
                size = src.stat().st_size
            except OSError as exc:
                p.actions.append(importer.Action("skip", str(src), str(dst), note=f"can't read: {exc}"))
                continue
            p.actions.append(importer.Action("skip", str(src), str(dst), note=why) if why else
                             importer.Action("copy", str(src), str(dst), size))
    _space(p, roms)
    return p


def _space(p: importer.Plan, roms: Path) -> None:
    """Like ROM Tools' check, measured on the nearest folder that exists (the destination may be new)."""
    here = roms
    while not here.exists() and here.parent != here:
        here = here.parent
    try:
        import shutil
        free = shutil.disk_usage(here).free
    except OSError:
        return
    need = p.bytes
    if need * importer.MARGIN > free:
        p.blocked = f"Won't fit: needs {importer.mb(need)}, {importer.mb(free)} free."


def fits_words(p: importer.Plan) -> str:
    return p.blocked or "Fits"


def summary(runner: importer.Runner) -> dict:
    """What the done line says: {"copied", "skipped": [(name, why)], "failed": [(name, why)], "stopped"}."""
    acts = runner.plan.actions
    out = {"copied": 0, "skipped": [], "failed": [], "stopped": runner.cancelled}
    for a in acts:
        st = a.status or ("skipped: " + a.note if a.kind == "skip" else "")
        name = os.path.basename(a.dst or a.src)
        if st == "done":
            out["copied"] += 1
        elif st.startswith("failed"):
            out["failed"].append((name, st.split(":", 1)[-1].strip()))
        elif st:
            out["skipped"].append((name, st.split(":", 1)[-1].strip()))
    return out
