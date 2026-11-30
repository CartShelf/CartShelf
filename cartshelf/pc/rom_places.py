"""Games wherever the user keeps them (owner, 2026-11-25, stage 2): folders named loosely ("GC and Wii", "GameCube ISOs", "N64 roms (USA)"), more ROM folders
than one, and the game folders an emulator was told about (Dolphin's). PC build only: a game source for library.scan (pc.sources), so the ROM folder's
own system folders are scanned exactly as ever, on every build.

What a folder's name says (`systems_in`): words, not letters; the longest name wins ("Super Nintendo" is not "Nintendo"); two systems = decided per file.
What a file is, where the name can't tell (`disc_of`): a GameCube or Wii disc says so in its first bytes, also packed (RVZ, WIA, GCZ, WBFS, CISO).
Sure = the content proves it, or the folder names ONE system and the file has one of its extensions and nothing in it speaks against that. Anything else
is left for the "Not sure" list (stage 2c) and is never on a shelf by itself. Nothing is moved, changed or written beside the user's files: only read.
"""
from __future__ import annotations

import logging
import os
import re
import struct
from pathlib import Path

log = logging.getLogger(__name__)

FILE = "rom_folders.json"          # {"folders": ["D:/Games/ISOs", ...]} in the data folder: the ROM folders after the first
DEEP = 3                           # folders below a ROM folder that are looked at for names

# system id -> the ways people name its folder, as words (lower case). Nintendo first (owner's order), then PlayStation, then the rest.
NAMES = {
    "gc": ("gc", "gamecube", "game cube", "ngc", "nintendo gamecube", "dolphin"),
    "wii": ("wii", "nintendo wii"),
    "wiiu": ("wii u", "wiiu", "nintendo wii u", "cemu"),
    "switch": ("switch", "nintendo switch", "nsw"),
    "n3ds": ("3ds", "n3ds", "nintendo 3ds", "new 3ds", "citra", "azahar"),
    "nds": ("nds", "ds", "nintendo ds", "melonds"),
    "n64": ("n64", "nintendo 64", "nintendo64", "ultra 64", "project64", "mupen64"),
    "snes": ("snes", "super nintendo", "super nintendo entertainment system", "super famicom", "sfc", "super nes"),
    "nes": ("nes", "nintendo entertainment system", "famicom", "fds", "famicom disk system"),
    "gba": ("gba", "game boy advance", "gameboy advance"),
    "gbc": ("gbc", "game boy color", "gameboy color", "game boy colour", "gameboy colour"),
    "gb": ("gb", "game boy", "gameboy"),
    "psx": ("psx", "ps1", "ps one", "psone", "playstation", "playstation 1", "sony playstation", "duckstation"),
    "ps2": ("ps2", "playstation 2", "sony playstation 2", "pcsx2"),
    "ps3": ("ps3", "playstation 3", "rpcs3"),
    "psp": ("psp", "playstation portable", "ppsspp"),
    "megadrive": ("megadrive", "mega drive", "genesis", "sega genesis", "sega mega drive", "md"),
    "mastersystem": ("mastersystem", "master system", "sega master system", "sms"),
    "gamegear": ("gamegear", "game gear", "sega game gear", "gg"),
    "segacd": ("segacd", "sega cd", "mega cd", "megacd", "sega mega cd"),
    "dreamcast": ("dreamcast", "dc", "sega dreamcast", "flycast", "redream"),
    "pcengine": ("pcengine", "pc engine", "turbografx", "turbografx 16", "tg16", "pce"),
    "pcenginecd": ("pcenginecd", "pc engine cd", "turbografx cd", "tg16cd", "pcecd"),
    "c64": ("c64", "commodore 64", "commodore"),
    # arcade (group 2): FBNeo also takes FB Alpha and the CPS boards (ES-DE / EmuDeck folders), MAME a plain "arcade"
    "fbneo": ("fbneo", "finalburn neo", "final burn neo", "finalburn", "fba", "finalburn alpha", "fb alpha",
              "cps", "cps1", "cps2", "cps3"),
    "mame": ("mame", "arcade", "mame2003", "mame 2003", "mame2003 plus", "mame 2003 plus"),
    "neogeo": ("neogeo", "neo geo", "snk neo geo", "neo geo aes", "neo geo mvs", "mvs", "aes"),
    "atari2600": ("atari2600", "atari 2600", "a2600", "2600", "atari vcs", "vcs", "stella"),
    "atari7800": ("atari7800", "atari 7800", "a7800", "7800", "prosystem"),
    "saturn": ("saturn", "sega saturn", "yabause", "yabasanshiro", "kronos"),
    "sega32x": ("sega32x", "sega 32x", "32x", "mega 32x", "genesis 32x", "mega drive 32x"),
    "scummvm": ("scummvm", "scumm vm", "scumm"),
    "dos": ("dos", "ms dos", "msdos", "dosbox", "dos games"),
    "lynx": ("lynx", "atari lynx", "atarilynx"),
    "virtualboy": ("virtualboy", "virtual boy", "nintendo virtual boy"),
    "wswanc": ("wswanc", "wswan", "wonderswan", "wonderswan color", "wonderswan colour", "bandai wonderswan", "swancrystal"),
    "ngpc": ("ngpc", "ngp", "neo geo pocket", "neo geo pocket color", "neo geo pocket colour", "neogeo pocket", "neopop"),
    "xbox": ("xbox", "original xbox", "microsoft xbox", "xemu"),
}
# words a folder name may have besides a system's: they say nothing
FILLER = {"rom", "roms", "iso", "isos", "game", "games", "backup", "backups", "dump", "dumps", "collection", "my", "the", "and", "all", "usa", "us", "eur",
          "europe", "jp", "jap", "japan", "pal", "ntsc", "set", "files", "disc", "discs", "images", "image", "cart", "carts", "nintendo", "sony", "sega",
          "emulation", "emu", "emulator", "emulators", "library", "stuff", "old", "new", "en", "de", "fr", "spiele", "jeux", "juegos"}
WORD = re.compile(r"[a-z0-9]+")
STUCK = {"rom", "roms", "iso", "isos", "game", "games"}     # "n64roms", "gcisos": these only
# a name with only these: no system (["sega"] alone isn't one)
_TABLE = sorted(((tuple(WORD.findall(n)), sid) for sid, names in NAMES.items() for n in names), key=lambda t: -len(t[0]))


def systems_in(name: str, rules: list | None = None) -> set:
    """The systems a folder's name says, longest names first; set() = none, or not clear. `rules`: given a list, the rules that matched are added to it
    ('"gamecube" -> gc', '"n64" + roms -> n64'): our own table's words, for the scan report."""
    words = WORD.findall(name.lower().replace("+", " "))
    joined = list(words)
    found, i = set(), 0
    used = [False] * len(joined)
    for seq, sid in _TABLE:                              # longest first: "super nintendo" before "nintendo", "wii u" before "wii"
        n = len(seq)
        for k in range(len(joined) - n + 1):
            if not any(used[k:k + n]) and tuple(joined[k:k + n]) == seq:
                found.add(sid)
                if rules is not None:
                    rules.append(f'"{" ".join(seq)}" -> {sid}')
                for j in range(k, k + n):
                    used[j] = True
    for k, w in enumerate(joined):                       # "n64roms", "gcisos": a name stuck to a filler word
        if used[k]:
            continue
        for seq, sid in _TABLE:
            if len(seq) == 1 and w != seq[0] and w.startswith(seq[0]) and w[len(seq[0]):] in STUCK:
                found.add(sid)
                if rules is not None:
                    rules.append(f'"{seq[0]}" + {w[len(seq[0]):]} -> {sid}')
                used[k] = True
                break
    return found


GC, WII = b"\xc2\x33\x9f\x3d", b"\x5d\x1c\x9e\xa3"


def _disc_header(head: bytes) -> str | None:
    if head[0x1C:0x20] == GC:
        return "gc"
    if head[0x18:0x1C] == WII:
        return "wii"
    return None


def disc_of(path) -> str | None:
    """"gc" / "wii" from the first bytes (a plain disc image, or packed as RVZ / WIA / GCZ / WBFS / Dolphin's CISO), None = not one of those. Reads at
    most two small pieces of the file; never raises."""
    try:
        with open(path, "rb") as f:
            head = f.read(0x60)
            if len(head) < 0x20:
                return None
            got = _disc_header(head)
            if got:
                return got
            magic = head[:4]
            if magic in (b"RVZ\x01", b"WIA\x01"):           # header 1 is 0x48 bytes; header 2 begins with the disc type (big-endian): 1 GameCube, 2 Wii
                if len(head) >= 0x4C:
                    kind = struct.unpack_from(">I", head, 0x48)[0]
                    return {1: "gc", 2: "wii"}.get(kind)
                return None
            if magic == b"\x01\xc0\x0b\xb1":                 # GCZ (0xB10BC001, little-endian): its type follows, 0 GameCube, 1 Wii
                return {0: "gc", 1: "wii"}.get(struct.unpack_from("<I", head, 4)[0])
            if magic == b"WBFS":
                return "wii"
            if magic == b"CISO":                             # Dolphin's: a 0x8000-byte map, then the disc
                f.seek(0x8000)
                return _disc_header(f.read(0x20))
    except (OSError, ValueError, struct.error):
        return None
    return None


DISC_SYSTEMS = {"gc", "wii", "psx", "ps2", "psp", "ps3"}       # systems whose disc images can be told by their content
DISCS = (".iso", ".bin", ".img", ".gcm", ".mdf", ".nrg")        # a disc image: what's in it must say so


def what_disc(path) -> tuple:
    """(system or None, what else it is): GameCube / Wii first, then a CD / DVD's own files (disc_look.py)."""
    got = disc_of(path)
    if got:
        return got, ""
    ext = Path(path).suffix.lower()
    from . import disc_look
    if ext in DISCS + (".cso",):
        return disc_look.look(path)
    if ext == ".chd" and disc_look.chd_kind(path) == "gd":
        return "dreamcast", ""
    if ext == ".zip":
        return _zip_holds(disc_look.zip_names(path)), ""
    if ext == ".rar":
        return _zip_holds(disc_look.rar_names(path)), ""
    if ext == ".7z":
        return _zip_holds(disc_look.sevenz_names(path)), ""
    return None, ""


def _zip_holds(names: list) -> str | None:
    """The one system whose own game files a ZIP holds (by the names inside), or None. Arcade sets and mixed ones: None."""
    systems = _systems()
    owners = set()
    for n in names:
        ext = os.path.splitext(n)[1].lower()
        if ext in (".txt", ".nfo", ".diz", ".jpg", ".png", ".url", ".htm", ".html", ".pdf", ""):
            continue
        mine = {sid for sid, s in systems.items() if ext in s.extensions and ext not in (".zip", ".7z", ".bin", ".iso", ".img", ".cue", ".chd", ".m3u")}
        if not mine:
            return None
        owners |= mine
    if len(owners) == 1:
        return next(iter(owners))
    return None


def _systems():
    from ..systems import for_build
    return {s.id: s for s in for_build("pc") if s.extensions}


def decide(path: Path, named: set, systems: dict) -> str | None:
    """The system of one file in a folder that names `named`; None = not sure (or not a game of these)."""
    ext = path.suffix.lower()
    takes = [sid for sid in named if sid in systems and ext in systems[sid].extensions]
    if not takes:
        return None
    got = what_disc(path)[0]
    if got is not None:
        return got if got in takes else None              # what is in it decides
    if ext == ".zip":
        return None                                       # (a ZIP that doesn't say: not sure)
    if ext in DISCS and any(sid in DISC_SYSTEMS for sid in takes):
        return None                                       # a disc image of a console whose discs say so, and this one doesn't: not sure
    return takes[0] if len(takes) == 1 else None


def extra_folders(data_dir) -> list:
    """The ROM folders after the first, as the user added them."""
    from .. import safe_fs
    try:
        got = safe_fs.read_json(Path(data_dir) / FILE).get("folders")
    except (OSError, ValueError):
        return []
    return [Path(p) for p in got if isinstance(p, str) and p.strip()] if isinstance(got, list) else []


def not_wanted(data_dir) -> list:
    """The emulators' folders the user took off the list at the first start: never offered again."""
    from .. import safe_fs
    try:
        got = safe_fs.read_json(Path(data_dir) / FILE).get("not_wanted")
    except (OSError, ValueError, AttributeError):
        return []
    return [Path(p) for p in got if isinstance(p, str) and p.strip()] if isinstance(got, list) else []


def set_not_wanted(cfg, folders: list) -> bool:
    from .. import pc
    keep = [str(p) for p in folders]

    def change(data) -> bool:
        data["not_wanted"] = keep
        return True
    return pc.change_user_file(cfg, change, FILE)


def set_folders(cfg, folders: list) -> bool:
    from .. import pc
    keep = []
    for p in folders:
        if all(os.path.normcase(os.path.normpath(str(p))) != os.path.normcase(os.path.normpath(str(k))) for k in keep):
            keep.append(str(p))

    def change(data) -> bool:
        data["folders"] = keep
        return True
    return pc.change_user_file(cfg, change, FILE)


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _root_tag(rid: int, root: Path) -> str:
    """What a game's key says of its ROM folder: nothing for the first one (as the ROM folder's own games: moving it moves nothing), else a short mark of
    the folder's own path, so taking another folder away or adding one changes no key (UI's review, 2026-11-25)."""
    import hashlib
    return "" if rid == 0 else hashlib.sha1(_norm(root).encode("utf-8")).hexdigest()[:8]


def _away(p, top=None) -> bool:
    """A file or folder that is hidden, a system one, a link or junction, or only in the cloud (stage 1's own check, emulator_places._LEAVE), or one inside
    such a folder below `top`: never gone into and never opened (opening a OneDrive online-only file makes Windows download it). Only its attributes are
    read, which downloads nothing."""
    p = Path(p)
    while True:
        if _left(p):
            return True
        if top is None or _norm(p) == _norm(top) or p.parent == p:
            return False
        p = p.parent


def _attributes(p) -> int | None:
    """Windows' attributes of p itself (not what a link points to); None = can't be read."""
    try:
        return getattr(os.stat(p, follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return None


def _left(p) -> bool:
    from .emulator_places import _LEAVE
    got = _attributes(p)
    return got is None or bool(got & _LEAVE) or os.path.islink(p)


def _subfolders(root: Path, deep: int, denied: list | None = None):
    """(folder, its name) below root, `deep` levels, without the system folders' own media folders, links and cloud-only folders. `denied`: [n] counts
    the folders that can't be listed (no permission)."""
    from ..library import SKIP_DIRS
    try:
        entries = list(os.scandir(root))
    except OSError:
        if denied is not None:
            denied[0] += 1
        return
    for e in entries:
        try:
            if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and e.name.lower() not in SKIP_DIRS and not _left(e.path):
                yield Path(e.path)
                if deep > 1:
                    yield from _subfolders(Path(e.path), deep - 1, denied)
        except OSError:
            continue


UNSURE_EXTS = (".iso", ".bin", ".img", ".chd", ".cso", ".zso", ".rvz", ".wbfs", ".wia", ".gcz", ".ciso", ".gcm", ".mdf", ".nrg", ".zip", ".7z", ".rar", ".cue",
               ".pbp", ".xci", ".nsp", ".3ds", ".cia", ".wua", ".wux", ".z64", ".n64", ".v64", ".nds", ".gba", ".gbc", ".gb", ".sfc", ".smc", ".nes", ".md", ".gen", ".sms", ".gg", ".cci")
CARTS = (".bin", ".gb", ".gbc", ".gba", ".nds", ".sfc", ".smc", ".md", ".gen", ".sms", ".gg", ".z64", ".n64", ".v64", ".nes", ".3ds", ".cci")
MOST_S = 10.0                      # seconds for all of games(): a slow USB or network drive doesn't hold up the rest (what is left is looked at next time)
ANSWERS = "not_sure.json"          # in the data folder: {"answers": {path: {"size": n, "time": t, "is": system id | "no"}}}
SEEN: dict = {"unsure": [], "not_games": 0, "away": 0, "late": False, "denied": 0, "rules": {}}   # of the last look: [(path, folder, size, why)], how many surely aren't games, how
#                                                                     many were left as links / cloud-only, and whether the time ran out


def answers(data_dir) -> dict:
    from .. import safe_fs
    try:
        got = safe_fs.read_json(Path(data_dir) / ANSWERS).get("answers")
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in got.items() if isinstance(v, dict) and isinstance(v.get("is"), str)} if isinstance(got, dict) else {}


def _still(path: Path, said: dict) -> bool:
    """The same file as when the user answered (path, size, time); a changed one is asked about again."""
    try:
        st = path.stat()
    except OSError:
        return False
    return said.get("size") == st.st_size and abs(float(said.get("time", -1)) - st.st_mtime) < 2


def answer(cfg, paths: list, what: str) -> bool:
    """The user's answer for these files: a system id, or "no" (not a game)."""
    from .. import pc
    stamp = {}
    for p in paths:
        try:
            st = Path(p).stat()
        except OSError:
            continue
        stamp[_norm(p)] = {"size": st.st_size, "time": st.st_mtime, "is": what}

    def change(data) -> bool:
        got = data.get("answers")
        got = data["answers"] = got if isinstance(got, dict) else {}
        got.update(stamp)
        return True
    return pc.change_user_file(cfg, change, ANSWERS)


def games(cfg, labels_dir: Path | None = None, clock=None, roots: list | None = None) -> dict:
    """{system id: [Game]} of the loosely named folders in the ROM folder, the other ROM folders, and those folders themselves when their name says a
    system; the files lying loose at the top of the ROM folder, looked at as an unsorted folder's (what is in them, never the ROM folder's name); and the
    files the user said what they are. The ROM folder's own system folders (gc, wii, ...) aren't looked at here: library.scan does
    that as ever. What isn't sure goes to SEEN["unsure"], never onto a shelf."""
    from .. import library
    systems = _systems()
    exact = set()
    for s in systems.values():
        exact |= {n.lower() for n in (s.id, *s.folders)}
    if roots is None:
        roots = [Path(cfg.roms_dir), *extra_folders(cfg.data_dir)]
    roots = [(k, Path(p)) for k, p in enumerate(roots)]      # (the first is the ROM folder: its own system folders are library.scan's)
    labels_dir = labels_dir or cfg.labels_dir
    said = answers(cfg.data_dir)
    import time
    clock = clock or time.monotonic
    end = clock() + MOST_S
    listing, out, seen, unsure, not_games, away, late = library.Listing(), {}, set(), [], 0, 0, False
    denied, rules = [0], {}
    for rid, root in roots:
        try:
            if not root.is_dir():
                continue
        except OSError:
            continue
        places = [root]                                   # the first ROM folder's own top too: a game lying loose there (friend's PC, 2026-11-27)
        for sub in _subfolders(root, DEEP, denied):
            rel = sub.relative_to(root)
            if rel.parts[0].lower() in exact and rid == 0:
                continue                                  # (library.scan's)
            places.append(sub)
        for folder in places:
            if clock() > end:
                late = True
                log.info("rom_places: %.0f s up; the other folders next time", MOST_S)
                break
            matched = []
            named = set() if rid == 0 and folder == root else systems_in(folder.name, matched)   # ("roms" or "Emulation" names no system)
            for rule in matched:
                rules[rule] = rules.get(rule, 0) + 1
            for sid in sorted(named):
                system = systems.get(sid)
                if system is None:
                    continue
                prefix = f"{sid}:@{_root_tag(rid, root)}/{folder.relative_to(root).as_posix() + '/' if folder != root else ''}"
                try:
                    found = library._scan_folder(system, folder, labels_dir, prefix, listing)
                except OSError:
                    continue
                for g in found:
                    n = _norm(g.path)
                    if n in seen or Path(g.path).parent != folder and systems_in(Path(g.path).parent.name):
                        continue                          # (a folder below with a name of its own: it is asked itself)
                    if _away(g.path, folder):
                        seen.add(n)
                        away += 1
                        continue
                    try:
                        if decide(Path(g.path), named, systems) != sid:
                            continue
                    except Exception:                     # noqa: BLE001 - one odd file: that file isn't sure, the rest goes on
                        log.exception("rom_places: %s", g.path)
                        continue
                    seen.add(n)
                    out.setdefault(sid, []).append(g)
            try:
                files = [e for e in os.scandir(folder) if e.is_file(follow_symlinks=False) and e.name.lower().endswith(UNSURE_EXTS)]
            except OSError:
                denied[0] += 1
                continue
            for e in files:
                p, n = Path(e.path), _norm(e.path)
                if n in seen:
                    continue
                seen.add(n)
                if _left(e.path):
                    away += 1
                    continue
                try:
                    not_games += _look_at(e, p, n, folder, named, said, systems, out, unsure, rid, root, labels_dir, listing)
                except Exception:                         # noqa: BLE001 - one odd file: that file isn't sure, the rest goes on
                    log.exception("rom_places: %s", p)
    SEEN.update(unsure=unsure, not_games=not_games, away=away, late=late, denied=denied[0], rules=rules)
    from ..sorting import title_key
    for v in out.values():
        v.sort(key=title_key)
    return out


def _look_at(e, p: Path, n: str, folder: Path, named: set, said: dict, systems: dict, out: dict, unsure: list, rid: int, root: Path, labels_dir, listing) -> int:
    """One file in the scandir loop of games(): on a shelf, not sure, or (1) surely not a game."""
    mine = said.get(n)
    if mine is not None and _still(p, mine):
        if mine["is"] in systems:             # the user said what it is
            _add_game(out, systems[mine["is"]], p, rid, root, labels_dir, listing)
        return 0
    got, what = what_disc(p)
    if got is None and p.suffix.lower() in CARTS and not p.with_suffix(".cue").exists():
        from . import disc_look
        got = disc_look.cart_of(p)                # the game's own header (in a named folder it must agree with the name)
    if got in systems and (not named or got in named):
        _add_game(out, systems[got], p, rid, root, labels_dir, listing)
        return 0
    if what:
        return 1
    if p.suffix.lower() in (".cue",) or p.suffix.lower() == ".bin" and p.with_suffix(".cue").exists():
        return 0                              # (its .cue speaks for it; a .cue alone is asked about with its folder's name)
    try:
        size = e.stat(follow_symlinks=False).st_size
    except OSError:
        size = 0
    unsure.append((p, folder, size, _why(p, named)))
    return 0


def _add_game(out, system, p: Path, rid: int, root: Path, labels_dir, listing) -> None:
    from .. import library
    try:
        g = library._game(system, p.parent, labels_dir, "", p, set(), {}, listing)
    except OSError:
        return
    if g is not None:
        g.key = f"{system.id}:@{_root_tag(rid, root)}/{p.relative_to(root).as_posix()}"
        out.setdefault(system.id, []).append(g)


def _why(p: Path, named: set) -> str:
    ext = p.suffix.lower()
    if ext in (".zip", ".7z", ".rar"):
        return "an archive; what is in it wasn't opened"
    if named:
        return "the folder's name and what is in the file don't agree"
    if ext in DISCS + (".chd", ".cso", ".zso"):
        return "a disc image; which console isn't in it"
    return "the folder's name doesn't say which console"


# -- the game folders an emulator was told about (read only: only these lines) ----------------------------------------------------------------

def dolphin_folders(exe: Path | None) -> list:
    """Dolphin's game folders: [General] ISOPath0, ISOPath1 ... (Dolphin's Source/Core/Core/Config/MainSettings.cpp) in its Dolphin.ini: beside the program
    when it is portable (portable.txt), else in the user's Dolphin Emulator folder."""
    places = []
    if exe is not None:
        if (Path(exe).parent / "portable.txt").is_file():
            places.append(Path(exe).parent / "User" / "Config" / "Dolphin.ini")
    for env, rel in (("APPDATA", "Dolphin Emulator"), ("USERPROFILE", os.path.join("Documents", "Dolphin Emulator"))):
        if os.environ.get(env):
            places.append(Path(os.environ[env]) / rel / "Config" / "Dolphin.ini")
    for ini in places:
        got = _ini_paths(ini, "general", "isopath")
        if got is not None:
            return got
    return []


def _documents() -> Path | None:
    home = os.environ.get("USERPROFILE")
    return Path(home) / "Documents" if home else None


def pcsx2_folders(exe: Path | None) -> list:
    """PCSX2's game folders: [GameList] Paths / RecursivePaths, each a line of its own (pcsx2/GameList.cpp), in inis\\PCSX2.ini of its data folder: beside
    the program when it is portable (portable.txt), else Documents\\PCSX2 (pcsx2/Pcsx2Config.cpp)."""
    places = []
    if exe is not None and (Path(exe).parent / "portable.txt").is_file():
        places.append(Path(exe).parent / "inis" / "PCSX2.ini")
    if _documents() is not None:
        places.append(_documents() / "PCSX2" / "inis" / "PCSX2.ini")
    for ini in places:
        got = _ini_values(ini, "gamelist", ("paths", "recursivepaths"))
        if got is not None:
            return got
    return []


def duckstation_folders(exe: Path | None) -> list:
    """DuckStation's game folders: [GameList] Paths / RecursivePaths (src/core/game_list.cpp) in settings.ini of its data folder: beside the program when
    portable.txt or settings.ini is there, else Documents\\DuckStation when that is there, else %LOCALAPPDATA%\\DuckStation (src/core/core.cpp)."""
    places = []
    if exe is not None and ((Path(exe).parent / "portable.txt").is_file() or (Path(exe).parent / "settings.ini").is_file()):
        places.append(Path(exe).parent / "settings.ini")
    elif _documents() is not None and (_documents() / "DuckStation").is_dir():
        places.append(_documents() / "DuckStation" / "settings.ini")
    elif os.environ.get("LOCALAPPDATA"):
        places.append(Path(os.environ["LOCALAPPDATA"]) / "DuckStation" / "settings.ini")
    for ini in places:
        got = _ini_values(ini, "gamelist", ("paths", "recursivepaths"))
        if got is not None:
            return got
    return []


MOST_CONFIG = 8 << 20            # an emulator's settings file bigger than this isn't read


def _small(path: Path) -> bytes | None:
    """The file's bytes when it is there, not a link or only in the cloud, and not big; None otherwise."""
    try:
        if not path.is_file() or _left(path) or path.stat().st_size > MOST_CONFIG:
            return None
        return path.read_bytes()
    except OSError:
        return None


def _absolute(values) -> list:
    out = []
    for v in values:
        if isinstance(v, str) and v.strip():
            p = Path(v.strip().strip('"'))
            if p.is_absolute() and p not in out:
                out.append(p)
    return out


def cemu_folders(exe: Path | None) -> list:
    """Cemu's game folders: <content><GamePaths><Entry> in settings.xml (Cemu's src/config/CemuConfig.cpp): in portable\\ beside the program (Cemu 2),
    beside the program (Cemu 1.x), else %APPDATA%\\Cemu. Only those entries are kept."""
    import xml.etree.ElementTree as ET
    places = []
    if exe is not None:
        places += [Path(exe).parent / "portable" / "settings.xml", Path(exe).parent / "settings.xml"]
    if os.environ.get("APPDATA"):
        places.append(Path(os.environ["APPDATA"]) / "Cemu" / "settings.xml")
    for xml in places:
        data = _small(xml)
        if data is None:
            continue
        if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
            return []                                    # (a settings file Cemu writes has neither)
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            return []
        return _absolute(e.text for e in root.iterfind("./GamePaths/Entry"))
    return []


def ryujinx_folders(exe: Path | None) -> list:
    """Ryujinx's game folders: "game_dirs" in Config.json (Ryujinx's ConfigurationFileFormat): in portable\\ beside the program, else %APPDATA%\\Ryujinx.
    Only that list is kept."""
    import json
    places = []
    if exe is not None:
        places.append(Path(exe).parent / "portable" / "Config.json")
    if os.environ.get("APPDATA"):
        places.append(Path(os.environ["APPDATA"]) / "Ryujinx" / "Config.json")
    for cfg in places:
        data = _small(cfg)
        if data is None:
            continue
        try:
            got = json.loads(data.decode("utf-8-sig", "replace"))
        except ValueError:
            return []
        dirs = got.get("game_dirs") if isinstance(got, dict) else None
        return _absolute(dirs) if isinstance(dirs, list) else []
    return []


def rpcs3_folders(exe: Path | None) -> list:
    """The folders RPCS3's games are in: config\\games.yml beside the program ("SERIAL: <the game's folder>/", RPCS3's games_config.cpp) gives each
    game's own folder; its parent is offered. Games inside RPCS3's own folder (dev_hdd0 ...) aren't: RPCS3 keeps those itself."""
    if exe is None:
        return []
    home = Path(exe).parent
    data = _small(home / "config" / "games.yml")
    if data is None:
        return []
    out = []
    for line in data.decode("utf-8", "replace").splitlines()[:20000]:
        key, sep, value = line.partition(":")
        if not sep or line[:1].isspace() or not key.strip():
            continue
        value = value.strip().strip('"').strip("'")
        if not value:
            continue
        game = Path(value)                                # (a trailing / or \\: Path drops it)
        if not game.is_absolute() or _norm(game).startswith(_norm(home) + os.sep):
            continue
        if game.parent not in out:
            out.append(game.parent)
    return out


def retroarch_folders(exe: Path | None, most: int = 20) -> list:
    """The folders RetroArch's playlists (playlists\\*.lpl beside the program, JSON: items[].path) take their games from; a game in an archive
    ("x.zip#game.sfc"): the archive's folder. At most `most` folders, 200 playlists. Only the folders are kept, never the files' names."""
    import json
    if exe is None:
        return []
    out = []
    try:
        lists = sorted((Path(exe).parent / "playlists").glob("*.lpl"))[:200]
    except OSError:
        return []
    for lpl in lists:
        data = _small(lpl)
        if data is None:
            continue
        try:
            got = json.loads(data.decode("utf-8-sig", "replace"))
        except ValueError:
            continue                                     # (RetroArch's old playlists, six lines a game: not read)
        items = got.get("items") if isinstance(got, dict) else None
        for item in items if isinstance(items, list) else []:
            path = item.get("path") if isinstance(item, dict) else None
            if not isinstance(path, str) or not path.strip():
                continue
            p = Path(path.split("#", 1)[0])
            if p.is_absolute() and p.parent not in out:
                out.append(p.parent)
                if len(out) >= most:
                    return out
    return out


def _ini_values(ini: Path, section: str, keys: tuple) -> list | None:
    """Every value of these keys in [section] (a key may come several times); None = no such file. Nothing else of the file is kept."""
    try:
        with open(ini, encoding="utf-8-sig", errors="replace") as f:
            lines = f.read(1 << 20).splitlines()
    except OSError:
        return None
    out, inside = [], False
    for line in lines:
        t = line.strip()
        if t.startswith("["):
            inside = t[1:-1].strip().lower() == section
            continue
        if inside and "=" in t:
            name, _, value = t.partition("=")
            value = value.strip().strip('"')
            if name.strip().lower() in keys and value and Path(value).is_absolute():
                out.append(Path(value))
    return out


def _ini_paths(ini: Path, section: str, key: str) -> list | None:
    """The values of key0, key1 ... in [section]; None = no such file. Nothing else of the file is kept."""
    try:
        with open(ini, encoding="utf-8", errors="replace") as f:
            lines = f.read(1 << 20).splitlines()
    except OSError:
        return None
    out, inside = [], False
    for line in lines:
        t = line.strip()
        if t.startswith("["):
            inside = t[1:-1].strip().lower() == section
            continue
        if inside and "=" in t:
            name, _, value = t.partition("=")
            name = name.strip().lower()
            if name.startswith(key) and name[len(key):].isdigit():
                value = value.strip().strip('"')
                if value and Path(value).is_absolute():
                    out.append(Path(value))
    return out


def offered(cfg) -> list:
    """[(emulator's name, folder)] that an emulator knows and CartShelf doesn't look in yet."""
    return known(cfg, also=extra_folders(cfg.data_dir))


def known(cfg, also=()) -> list:
    """[(emulator's name, folder)]: the game folders the emulators know that are there and aren't the ROM folder, inside it, or inside `also`, each
    once. Nothing where this PC's emulators may not be looked at (emulator_places.allowed: the built program only; never a test, a source run or the
    self-test: a test once reached this PC's real emulator settings through the More folders page)."""
    from .. import pc
    from .emulator_places import allowed
    if not allowed():
        return []
    have = {_norm(p) for p in [cfg.roms_dir, *also]}
    unwanted = {_norm(p) for p in not_wanted(cfg.data_dir)}
    out = []
    for name, emulator, read in (("Dolphin", "DOLPHIN", dolphin_folders), ("PCSX2", "PCSX2", pcsx2_folders), ("DuckStation", "DUCKSTATION", duckstation_folders),
                                 ("Cemu", "CEMU", cemu_folders), ("Ryujinx", "RYUJINX", ryujinx_folders), ("RPCS3", "RPCS3", rpcs3_folders),
                                 ("RetroArch", "RETROARCH", retroarch_folders)):
        try:
            exe = pc.emulator_table(cfg)[1].exe(emulator)
        except Exception:  # noqa: BLE001 - nothing offered is no harm
            exe = None
        for folder in read(exe):
            try:
                there = folder.is_dir()
            except OSError:
                there = False
            if there and _norm(folder) not in have and _norm(folder) not in unwanted and not any(_norm(folder).startswith(h + os.sep) for h in have):
                have.add(_norm(folder))
                out.append((name, folder))
    return out


# -- the page: ROMs & emulators > More folders ------------------------------------------------------------------------------------------

TITLE = "More folders"


def page(app):
    from ..menus import Item, Menu, info, submenu
    cfg = app.cfg
    rows = []
    for folder in extra_folders(cfg.data_dir):
        rows.append(Item(str(folder), action=lambda folder=folder: _drop(app, folder), right="Remove",
                         help="Its games are on their shelves. Remove: they leave the shelves; nothing in the folder changes."))
    for name, folder in offered(cfg):
        rows.append(Item(f"{name}'s: {folder}", action=lambda folder=folder: _add(app, folder), help=f"{name} plays games from here. Add it?"))
    if SEEN["unsure"]:
        rows.append(submenu(f"Not sure   {len(SEEN['unsure'])}", lambda: not_sure_page(app), "Files CartShelf can't tell. None of them is on a shelf: say what they are."))
    if SEEN["not_games"]:
        rows.append(info("Left out", lambda: f"{SEEN['not_games']}: installers, films"))
    if SEEN.get("away"):
        rows.append(info("Not opened", lambda: f"{SEEN['away']}: links, hidden, or only in the cloud"))
    if SEEN.get("late"):
        rows.append(info("Still to look at", lambda: "some folders: a slow drive. Next time"))
    rows.append(Item("Add a folder ...", action=lambda: _choose(app), help="Windows' folder window: mouse or keyboard. Its sub-folders may have any names: "
                     "GC and Wii, N64 roms ..."))
    menu = Menu(TITLE, rows)
    menu.paragraph = ("Games in folders besides your ROM folder. Folder names like \"GC and Wii\" or \"N64 roms\" are understood.",)
    return menu


def _drop(app, folder) -> None:
    """Remove on an added folder's row: off at once (owner, 2026-11-28: no page for one choice)."""
    set_folders(app.cfg, [p for p in extra_folders(app.cfg.data_dir) if _norm(p) != _norm(folder)])
    _changed(app)


def _choose(app):
    from .. import rom_setup
    picked = rom_setup.pick_folder("Add a folder with games", rom_setup._owner())
    if picked:
        _add(app, Path(picked))


def _add(app, folder: Path) -> None:
    if _norm(folder) == _norm(app.cfg.roms_dir) or any(_norm(folder) == _norm(p) for p in extra_folders(app.cfg.data_dir)):
        app.notify("CartShelf looks there already", 3)
        return
    if set_folders(app.cfg, [*extra_folders(app.cfg.data_dir), folder]):
        _changed(app)


def _changed(app) -> None:
    menu = app.menu
    while menu is not None and menu.title != TITLE:
        menu = menu.parent
    if menu is not None:
        menu.items = page(app).items
        app.menu = menu.load()
    app.rescan_now()


# -- Not sure (owner, 2026-11-25: unsure files are never on a shelf by themselves; the user says what they are, once) --------------------------------

NOT_SURE = "Not sure"


def _size(n: int) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{max(1, n // 1000)} KB"


PAGE = 6                           # rows of files a page (as the other long pages), then "More ..."


FIRST = "Files CartShelf can't tell"     # the Not sure page at the first start (rom_setup.first_page): Skip first


def not_sure_page(app, start: int = 0, ticked: set | None = None, first: bool = False):
    from ..menus import Item, Menu, submenu
    ticked = set() if ticked is None else ticked

    def row(entry):
        p, folder, size, why = entry
        return Item(f"{p.name}   {_size(size)}", "toggle", get=lambda: _norm(p) in ticked,
                    set=lambda on: (ticked.add if on else ticked.discard)(_norm(p)), help=f"{why[:1].upper() + why[1:]}. In {folder}")
    items = [Item("The chosen ones are ...", action=lambda: app.open_submenu(_they_are(app, ticked)), help="Say which console, or that they aren't games.")]
    if first:
        items.insert(0, Item("Skip for now", action=lambda: setattr(app, "menu", None),
                             help="They wait in Games & Library > ROM folder > More folders > Not sure."))
    entries = SEEN["unsure"]
    if any(n > 1 for n in _by_folder(entries).values()):
        items.insert(1, submenu("Answer a whole folder ...", lambda: _folders_page(app, ticked), "Chooses all the files of one folder at once."))
    items += [row(e) for e in entries[start:start + PAGE]]
    if start + PAGE < len(entries):
        items.append(submenu(f"More ...   {len(entries) - start - PAGE}", lambda: not_sure_page(app, start + PAGE, ticked, first), "The next ones. What you chose stays chosen."))
    menu = Menu(FIRST if first else NOT_SURE, items)
    menu.paragraph = ((f"{len(entries)} files could be games, but CartShelf can't tell which console. Choose some and say what they are, or skip: "
                       "they wait in More folders.",) if first else
                      ("CartShelf can't tell what these files are, so none of them is on a shelf. Choose some and say what they are: it is asked once.",))
    return menu


def _by_folder(entries) -> dict:
    """{folder: how many Not sure files are in it}, in the list's order."""
    out = {}
    for e in entries:
        out[e[1]] = out.get(e[1], 0) + 1
    return out


def _folders_page(app, ticked: set):
    """The folders with Not sure files in them (two or more): one press chooses all of its files and goes back to the list."""
    from ..menus import Item, Menu

    def tick(folder):
        ticked.update(_norm(e[0]) for e in SEEN["unsure"] if e[1] == folder)
        menu = app.menu
        while menu is not None and menu.title not in (NOT_SURE, FIRST):
            menu = menu.parent
        if menu is None:
            return
        first = next((i for i, e in enumerate(SEEN["unsure"]) if e[1] == folder), 0)
        menu.items = not_sure_page(app, first // PAGE * PAGE, ticked, menu.title == FIRST).items     # (the page its files begin on)
        menu.sel = 0                                         # (on "The chosen ones are ...": the next press says what they are)
        app.menu = menu.load()
        app.notify(f"{sum(1 for e in SEEN['unsure'] if _norm(e[0]) in ticked)} chosen", 2)
    rows = [Item(f"{Path(folder).name or folder}   {n} files", action=lambda folder=folder: tick(folder), help=f"In {folder}")
            for folder, n in sorted(_by_folder(SEEN["unsure"]).items(), key=lambda f: (Path(f[0]).name.casefold(), str(f[0]))) if n > 1]
    menu = Menu("Answer a whole folder", rows)
    menu.paragraph = ("Chooses every Not sure file of the folder. On the list, switch off any that are something else, then say what the chosen ones are.",)
    return menu


def _they_are(app, ticked: set):
    from ..menus import Item, Menu
    systems = _systems()
    order = [sid for sid in NAMES if sid in systems]
    rows = [Item(systems[sid].name, action=lambda sid=sid: _said(app, ticked, sid)) for sid in order]
    rows += [Item("Not a game", action=lambda: _said(app, ticked, "no"), help="Left out from now on, until the file changes.")]
    # (no "Ask later" row: B, or a click on the B hint, goes back the same: owner's fewest-clicks rule, 2026-11-28)
    menu = Menu(f"{len(ticked)} files", rows)
    menu.paragraph = ("Nothing is moved or renamed; only your answer is remembered.",)
    return menu


def _said(app, ticked: set, what: str) -> None:
    if not ticked:
        app.notify("Choose one first", 3)
        return
    paths = [e[0] for e in SEEN["unsure"] if _norm(e[0]) in ticked]
    if answer(app.cfg, paths, what):
        SEEN["unsure"] = [e for e in SEEN["unsure"] if _norm(e[0]) not in ticked]
        ticked.clear()
        _back_to(app, TITLE)
        app.rescan_now()


def _back_to(app, title: str) -> None:
    menu = app.menu
    while menu is not None and menu.title != title:
        menu = menu.parent
    if menu is None:                                       # (the first start: no More folders page under it)
        app.menu = not_sure_page(app, first=True).load() if title == TITLE and SEEN["unsure"] else None
        return
    if title == TITLE:
        menu.items = page(app).items
    elif title == NOT_SURE:
        menu.items = not_sure_page(app).items
    app.menu = menu.load()
