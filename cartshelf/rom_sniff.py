"""Which system a game file is for, from its name and a few of its bytes (owner, 2026-12-15: the drop folder, drop_sort.py).

Only small parts of a file are read: its first bytes, a few fixed spots (SNES, Master System, disc sectors 0, 1 and 16), a
.zip's directory and the first bytes of the game inside it, a .chd's track list and a few sectors (chd.py). Nothing is
ever written. The PC ROM tools (romtools/identify.py) began this; the header checks here are the same, plus discs:
  Sega CD "SEGADISCSYSTEM", Saturn "SEGA SEGASATURN", Dreamcast "SEGA SEGAKATANA" in sector 0; PlayStation / PSP by
  the ISO 9660 system id in sector 16; PC Engine CD "PC Engine CD-ROM SYSTEM" at 32 in sector 1 of its data track
  (the same marks ra_progress.py checks for RetroAchievements); a .chd with GD-ROM metadata ("CHGD") is a Dreamcast
  disc, one with DVD metadata a PSP UMD (no PS2 on the H700).
`guess(path)` gives a Guess: the system ("" = can't tell), the systems it could be (`maybe`, most likely first), what
was seen, and whether it is no game at all.
"""
from __future__ import annotations

import os
import re
import zipfile

ARCHIVES = (".zip", ".7z")
# never game files ("left here: not a game"); a .md is a Mega Drive game only in a Mega Drive folder (romtools' rule)
NOT_GAMES = {".xml", ".txt", ".nfo", ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".mp4", ".mkv", ".webm", ".avi", ".pdf",
             ".srm", ".sav", ".state", ".dat", ".db", ".ini", ".cfg", ".json", ".md", ".html", ".url", ".log", ".bak",
             ".ips", ".bps", ".ups", ".xdelta", ".exe", ".dll", ".doc", ".docx", ".mp3", ".wav", ".ogg", ".flac"}
# a PC's or a Mac's own litter: not even said in the log
JUNK = {"thumbs.db", "desktop.ini", ".ds_store", "what happened.txt"}
# systems CartShelf doesn't show: extension -> what it is (said in the log, the file stays)
OTHER_EXTS = {".3ds": "Nintendo 3DS", ".cia": "Nintendo 3DS", ".nsp": "Nintendo Switch", ".xci": "Nintendo Switch",
              ".rvz": "GameCube / Wii", ".wbfs": "Wii", ".gcm": "GameCube", ".wua": "Wii U", ".wux": "Wii U",
              ".col": "ColecoVision", ".int": "Intellivision", ".min": "Pokemon Mini", ".sg": "SG-1000",
              ".adf": "Amiga", ".j64": "Atari Jaguar"}
# folder names other layouts use -> Knulli's folder (a dropped "gba" or "Genesis" folder says what is inside)
FOLDER_ALIASES = {
    "fc": "nes", "famicom": "nes", "fds": "nes", "nes": "nes", "sfc": "snes", "snes": "snes", "superfamicom": "snes",
    "md": "megadrive", "genesis": "megadrive", "megadrive": "megadrive", "sms": "mastersystem",
    "mastersystem": "mastersystem", "gg": "gamegear", "gamegear": "gamegear", "segacd": "segacd", "megacd": "segacd",
    "gb": "gb", "gbc": "gbc", "gba": "gba", "nds": "nds", "ds": "nds", "n64": "n64",
    "ps": "psx", "ps1": "psx", "psx": "psx", "playstation": "psx", "pce": "pcengine", "tg16": "pcengine",
    "pcengine": "pcengine", "pcecd": "pcenginecd", "tg16cd": "pcenginecd", "pcenginecd": "pcenginecd",
    "dc": "dreamcast", "dreamcast": "dreamcast", "psp": "psp", "c64": "c64", "pico8": "pico8", "pico-8": "pico8",
    "fbneo": "fbneo", "fba": "fbneo", "cps1": "fbneo", "cps2": "fbneo", "cps3": "fbneo", "mame": "mame",
    "arcade": "mame", "neogeo": "neogeo", "atari2600": "atari2600", "a2600": "atari2600", "atari7800": "atari7800",
    "a7800": "atari7800", "saturn": "saturn", "sega32x": "sega32x", "32x": "sega32x", "ngpc": "ngpc", "ngp": "ngpc",
    "lynx": "lynx", "atarilynx": "lynx", "wswanc": "wswanc", "wswan": "wswanc", "wonderswan": "wswanc",
    "virtualboy": "virtualboy", "vb": "virtualboy",
}
# where an extension fits several systems: the likeliest first (asked on the handheld, this one chosen)
LIKELY = ("megadrive", "psx", "psp", "mastersystem", "gamegear", "pcengine", "pcenginecd", "segacd", "dreamcast",
          "atari2600", "atari7800", "sega32x", "saturn", "dos")
NINTENDO_LOGO = bytes.fromhex("CEED6666CC0D000B03730083000C000D0008111F8889000E")   # GB, at 0x104
GBA_LOGO = bytes.fromhex("24FFAE51699AA2213D84820A84E409AD")                         # GBA 0x04, NDS 0xC0
SYNC = b"\x00" + b"\xff" * 10 + b"\x00"                                             # a raw (2352-byte) CD sector
PCE_MAGIC = b"PC Engine CD-ROM SYSTEM"
DISC_EXTS = (".bin", ".iso", ".img")
TRACKS = (".cue", ".gdi", ".m3u")


class Guess:
    __slots__ = ("system", "maybe", "seen", "not_game", "other")

    def __init__(self, system: str = "", maybe=(), seen: str = "", not_game: bool = False, other: str = ""):
        self.system, self.maybe, self.seen, self.not_game, self.other = system, list(maybe), seen, not_game, other

    def __repr__(self):
        return f"Guess({self.system!r}, maybe={self.maybe}, seen={self.seen!r}, not_game={self.not_game}, other={self.other!r})"


def ext_of(name: str) -> str:
    low = name.lower()
    if low.endswith(".p8.png"):
        return ".p8.png"
    return os.path.splitext(low)[1]


def _systems():
    from .systems import SYSTEMS
    return SYSTEMS


def systems_for_ext(ext: str) -> list:
    """The handheld's systems that take this extension (archives and Ports' .sh left out), likeliest first."""
    if ext == ".p8.png":
        return ["pico8"]
    if ext in ARCHIVES or ext in (".sh", ".png") or not ext:
        return []
    ids = [s.id for s in _systems() if ext in s.extensions and s.id != "ports"]
    return sorted(ids, key=lambda s: LIKELY.index(s) if s in LIKELY else -1)


def name_of(sid: str) -> str:
    from .systems import BY_ID
    s = BY_ID.get(sid)
    return s.name if s else sid


# -- cartridge headers ------------------------------------------------------------------------------------------------

def sniff(head: bytes, read_at=None, size: int = 0) -> tuple:
    """(system id(s) joined by "|", or "", what was seen) from a file's first bytes; read_at(offset, n) reads more."""
    h = head
    if h[:4] == b"NES\x1a":
        return "nes", "iNES header"
    if h[:4] == b"FDS\x1a" or h[1:15] == b"*NINTENDO-HVC*":
        return "nes", "Famicom Disk System"
    if len(h) >= 0x150 and h[0x104:0x104 + len(NINTENDO_LOGO)] == NINTENDO_LOGO:
        cgb = h[0x143]
        if cgb == 0xC0:
            return "gbc", "Game Boy Color header"
        if cgb == 0x80:
            return "gbc|gb", "Game Boy Color header (also plays on Game Boy)"
        return "gb", "Game Boy header"
    if len(h) >= 0xC0 and h[0x04:0x04 + len(GBA_LOGO)] == GBA_LOGO and h[0xB2] == 0x96:
        return "gba", "GBA header"
    if len(h) >= 0xD0 and h[0xC0:0xC0 + len(GBA_LOGO)] == GBA_LOGO:
        return "nds", "Nintendo DS header"
    if h[:4] in (b"\x80\x37\x12\x40", b"\x37\x80\x40\x12", b"\x40\x12\x37\x80"):
        return "n64", "N64 header"
    if h[0x100:0x104] == b"SEGA" or h[0x100:0x105] == b" SEGA":
        if "32X" in h[0x100:0x110].decode("ascii", "replace").upper():
            return "sega32x", "Sega 32X header"
        return "megadrive", "Mega Drive header"
    if h[:4] == b"LYNX":
        return "lynx", "Lynx header"
    if h[1:10] == b"ATARI7800":
        return "atari7800", "Atari 7800 header"
    if h[:4] == b"CISO":
        return "psp", "compressed PSP ISO"
    if h[:4] == b"\x00PBP":
        return "psx|psp", "PBP (PSP eboot)"
    if h[:16] == b"C64 CARTRIDGE   ":
        return "c64", "C64 cartridge"
    if h.lstrip()[:15].lower() == b"pico-8 cartridg":
        return "pico8", "PICO-8 text cart"
    if read_at is None:
        return "", ""
    for off in (0x7FF0, 0x3FF0, 0x1FF0):                       # Master System: "TMR SEGA"
        if read_at(off, 8) == b"TMR SEGA":
            return "mastersystem", "Master System header"
    disc = disc_system(_FileSectors(read_at))
    if disc[0]:
        return disc
    copier = 512 if size % 1024 == 512 else 0                  # SNES: its header at 0x7FC0 / 0xFFC0 (+512 copier header)
    for base in (0x7FC0, 0xFFC0, 0x40FFC0):
        hdr = read_at(base + copier, 32)
        if len(hdr) == 32:
            comp, chk = hdr[0x1C] | hdr[0x1D] << 8, hdr[0x1E] | hdr[0x1F] << 8
            if comp ^ chk == 0xFFFF and chk not in (0, 0xFFFF) and all(32 <= b < 127 for b in hdr[:21]):
                return "snes", "SNES header"
    return "", ""


# -- discs --------------------------------------------------------------------------------------------------------------

class _FileSectors:
    """2048-byte user-data sectors of a disc image file: cooked (.iso) or raw 2352-byte sectors (.bin / .img)."""

    def __init__(self, read_at):
        self.read_at = read_at
        first = read_at(0, 16)
        self.raw = first[:12] == SYNC
        self.data = 24 if self.raw and first[15:16] == b"\x02" else 16

    def sector(self, lba: int) -> bytes:
        if self.raw:
            return self.read_at(lba * 2352 + self.data, 2048)
        return self.read_at(lba * 2048, 2048)


def disc_system(disc) -> tuple:
    """(system, what) from a disc's sectors (disc.sector(lba) -> 2048 bytes)."""
    try:
        s0 = disc.sector(0)
        if s0[:16] == b"SEGADISCSYSTEM  ":
            return "segacd", "Sega CD disc"
        if s0[:15] == b"SEGA SEGASATURN":
            return "saturn", "Saturn disc"
        if s0[:15] == b"SEGA SEGAKATANA":
            return "dreamcast", "Dreamcast disc"
        if disc.sector(1)[32:32 + len(PCE_MAGIC)] == PCE_MAGIC:
            return "pcenginecd", "PC Engine CD disc"
        pvd = disc.sector(16)
        if pvd[1:6] == b"CD001":
            sysid = pvd[8:40].decode("ascii", "replace").strip().upper()
            if "PSP GAME" in sysid:
                return "psp", "PSP disc"
            if "PLAYSTATION" in sysid:
                return "psx", "PlayStation disc"
            return "", f"CD image ({sysid or 'no system name'})"
    except (OSError, ValueError, IndexError):
        pass
    return "", ""


def chd_system(path) -> tuple:
    """(system, what) for a .chd: GD-ROM = Dreamcast, DVD = PSP, else its data tracks' marks."""
    from . import chd
    try:
        with chd.Chd(path) as c:
            tags = {tag for tag, _ in c.metadata()}
            if b"CHGD" in tags:
                return "dreamcast", "Dreamcast disc (CHD)"
            if c.dvd:
                return "psp", "PSP disc (CHD)"
            base = 0
            for t in c.tracks:
                if t.is_data and t.data_offset is not None:
                    got = disc_system(chd.TrackReader(c, t))
                    if got[0]:
                        return got[0], got[1] + " (CHD)"
                base += t.frames
            return "", "CD image (CHD)"
    except Exception as exc:   # noqa: BLE001 - a damaged or unsupported CHD is just "can't tell"
        return "", f"CHD not readable ({exc.__class__.__name__})"


# -- text lists of tracks / discs -------------------------------------------------------------------------------------

CUE_FILE = re.compile(r'^\s*FILE\s+"?(.+?)"?\s+\w+\s*$', re.I | re.M)


def read_text(path, limit: int = 65536) -> str:
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def parts_of(path) -> list:
    """The files a .cue / .gdi / .m3u names (as written, relative to it)."""
    text, ext = read_text(path), ext_of(str(path))
    if ext == ".cue":
        return [m.group(1) for m in CUE_FILE.finditer(text)]
    if ext == ".gdi":
        out = []
        for line in text.splitlines()[1:]:
            m = re.match(r'^\s*\d+\s+\d+\s+\d+\s+\d+\s+(".*?"|\S+)', line)
            if m:
                out.append(m.group(1).strip('"'))
        return out
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


# -- one file ----------------------------------------------------------------------------------------------------------

def _decide(ext: str, head_sys: str, seen: str, hint: str = "") -> Guess:
    """A header beats the extension; a folder name ("hint") settles a tie."""
    from_ext = systems_for_ext(ext)
    hs = [s for s in head_sys.split("|") if s]
    if hs:
        best = hint if hint in hs else next((s for s in hs if s in from_ext), hs[0])
        return Guess(best, hs if len(hs) > 1 and hint not in hs else (), seen)
    if hint and hint in from_ext:
        return Guess(hint, (), f"in a {hint} folder")
    if len(from_ext) == 1:
        return Guess(from_ext[0], (), seen or f"{ext} file")
    if from_ext:
        return Guess("", from_ext, seen or f"{ext} file")
    if ext in OTHER_EXTS:
        return Guess("", (), seen, other=OTHER_EXTS[ext])
    return Guess("", (), seen)


def guess(path, hint: str = "") -> Guess:
    """What the file at `path` is. `hint` = the system a folder name says ("" = none)."""
    path = str(path)
    name, ext = os.path.basename(path), ext_of(path)
    if name.lower() in JUNK or name.startswith("._"):
        return Guess("", (), "junk", not_game=True)
    if ext == ".md" and hint not in ("megadrive", "sega32x"):
        return Guess("", (), "text file", not_game=True)
    if ext in NOT_GAMES or ext == ".png":
        return Guess("", (), "not a game file", not_game=True)
    if ext == ".chd":
        sid, seen = chd_system(path)
        return _decide(ext, sid, seen, hint)
    if ext in TRACKS:
        return _guess_list(path, ext, hint)
    try:
        f = open(path, "rb")
    except OSError as exc:
        return Guess("", (), f"can't read ({exc.__class__.__name__})")
    with f:
        head = f.read(0x200)
        if head[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
            return _guess_zip(path, hint)
        if head[:6] == b"7z\xbc\xaf\x27\x1c":
            return _guess_7z(path, hint)
        if ext in ARCHIVES:
            return Guess("", (), f"has a {ext} name but isn't one (an unfinished copy?)")

        def read_at(off, n):
            f.seek(off)
            return f.read(n)
        sid, seen = sniff(head, read_at, os.fstat(f.fileno()).st_size)
    return _decide(ext, sid, seen, hint)


def _guess_list(path, ext: str, hint: str) -> Guess:
    """.cue / .gdi / .m3u: the files it names, looked at in turn (a PC Engine CD's track 1 is often music)."""
    if ext == ".gdi":
        return Guess(hint if hint else "dreamcast", (), "GD-ROM track list")
    folder = os.path.dirname(path)
    for p in parts_of(path)[:4]:
        full = os.path.join(folder, p)
        if not os.path.isfile(full):
            continue
        g = guess(full, hint)
        if g.system or g.maybe:
            if ext == ".m3u":
                return g
            if g.system:
                return g
    return _decide(ext, "", "track list", hint)


def zip_members(path) -> list:
    """[(name, size)] of a zip's files (no folders); [] if it can't be read."""
    try:
        with zipfile.ZipFile(path) as z:
            return [(i.filename, i.file_size) for i in z.infolist() if not i.is_dir()]
    except (OSError, zipfile.BadZipFile, ValueError):
        return []


def _arcade(stem: str) -> bool:
    from .arcade_table import TABLE
    from .arcade_names import OWN
    return stem.lower() in TABLE or stem.lower() in OWN


def _guess_zip(path, hint: str) -> Guess:
    stem = os.path.splitext(os.path.basename(path))[0]
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile, ValueError):
        return Guess("", (), "not a readable zip (an unfinished copy?)")
    with z:
        infos = [i for i in z.infolist() if not i.is_dir() and ext_of(i.filename) not in NOT_GAMES]
        exts = {ext_of(i.filename) for i in infos}
        known = [i for i in infos if systems_for_ext(ext_of(i.filename))]
        if hint in ("fbneo", "mame", "neogeo") or (_arcade(stem) and len(known) < len(infos)):
            return Guess(hint or "fbneo", (), "arcade set")       # FinalBurn Neo: Knulli's arcade core on the H700
        if not known:
            if not infos:
                return Guess("", (), "zip with no game inside", not_game=True)
            return Guess("", (), f"zip of {', '.join(sorted(exts))[:40] or 'unknown files'}")
        lists = [i for i in known if ext_of(i.filename) in (".cue", ".gdi", ".m3u")]
        if lists and ext_of(lists[0].filename) == ".gdi":
            return Guess(hint or "dreamcast", (), "GD-ROM in a zip")
        main = max((i for i in known if ext_of(i.filename) not in TRACKS), key=lambda i: i.file_size, default=known[0])
        inner = ext_of(main.filename)
        want = 16 * 2352 + 2400 if inner in DISC_EXTS else 0x10000 if inner in (".sms", ".gg", ".bin", ".sfc", ".smc") else 0x200
        try:
            with z.open(main) as m:
                buf = m.read(want)
        except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError):
            return _decide(inner, "", "zip (inside not readable)", hint)
    sid, seen = sniff(buf, lambda o, n: buf[o:o + n], main.file_size)
    g = _decide(inner, sid, seen, hint)
    g.seen = (g.seen + " in a zip").strip()
    return g


def _guess_7z(path, hint: str) -> Guess:
    """A .7z is listed by 7-Zip when the device has it (7zr / 7z / 7za); never unpacked."""
    import shutil
    import subprocess
    exe = next((shutil.which(n) for n in ("7zr", "7z", "7za") if shutil.which(n)), None)
    stem = os.path.splitext(os.path.basename(path))[0]
    if _arcade(stem):
        return Guess(hint or "fbneo", (), "arcade set")
    if exe is None:
        return Guess(hint, (), "7z (not looked inside)")
    try:
        out = subprocess.run([exe, "l", "-slt", "-ba", path], capture_output=True, timeout=30).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return Guess(hint, (), "7z (not readable)")
    names = [ln[7:].strip() for ln in out.splitlines() if ln.startswith("Path = ")]
    exts = [ext_of(n) for n in names if ext_of(n) not in NOT_GAMES]
    sets = [set(systems_for_ext(e)) for e in exts if systems_for_ext(e)]
    if not sets:
        return Guess(hint, (), "7z with no game file we know")
    common = set.intersection(*sets)
    pick = sorted(common, key=lambda s: LIKELY.index(s) if s in LIKELY else -1)
    if hint in common:
        return Guess(hint, (), "7z, folder name")
    if len(pick) == 1:
        return Guess(pick[0], (), "7z, file type inside")
    return Guess("", pick or sorted(set.union(*sets)), "7z, file type inside")
