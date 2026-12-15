"""Which system a file belongs to: header bytes ("magic") first, then the extension, then the folder.

Only small parts of a file are read (the first 512 bytes, plus a few fixed spots for SNES / Master
System / disc images), never the whole file. Archives: .zip is listed with Python's zipfile (names,
sizes and CRCs are in its directory, free) and its first member's first bytes are unpacked; .7z is
listed by 7-Zip's 7z.exe if it is installed (names, sizes, CRCs), never unpacked.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from cartshelf.systems import BY_ID, SYSTEMS

ARCHIVES = (".zip", ".7z")
# folder names other layouts use -> Knulli's folder (EmuDeck, RetroBat, Anbernic stock OS, ...)
FOLDER_ALIASES = {
    "fc": "nes", "famicom": "nes", "fds": "nes", "nes": "nes",
    "sfc": "snes", "snes": "snes", "superfamicom": "snes",
    "md": "megadrive", "genesis": "megadrive", "megadrive": "megadrive",
    "sms": "mastersystem", "mastersystem": "mastersystem",
    "gg": "gamegear", "gamegear": "gamegear", "segacd": "segacd", "megacd": "segacd", "scd": "segacd",
    "gb": "gb", "gbc": "gbc", "gba": "gba", "nds": "nds", "ds": "nds", "n64": "n64",
    "ps": "psx", "ps1": "psx", "psx": "psx", "playstation": "psx",
    "pce": "pcengine", "tg16": "pcengine", "pcengine": "pcengine", "tg-16": "pcengine",
    "pcecd": "pcenginecd", "tg16cd": "pcenginecd", "pcenginecd": "pcenginecd",
    "dc": "dreamcast", "dreamcast": "dreamcast", "psp": "psp", "c64": "c64",
    "pico8": "pico8", "pico-8": "pico8", "ports": "ports",
    "fbneo": "fbneo", "fba": "fbneo", "cps": "fbneo", "cps1": "fbneo", "cps2": "fbneo", "cps3": "fbneo",
    "mame": "mame", "arcade": "mame", "neogeo": "neogeo",
    "atari2600": "atari2600", "a2600": "atari2600", "atari7800": "atari7800", "a7800": "atari7800",
    "saturn": "saturn", "sega32x": "sega32x", "32x": "sega32x", "ngpc": "ngpc", "ngp": "ngpc",
    "scummvm": "scummvm", "dos": "dos", "lynx": "lynx", "atarilynx": "lynx",
    "wswanc": "wswanc", "wswan": "wswanc", "wonderswan": "wswanc", "wonderswancolor": "wswanc",
    "virtualboy": "virtualboy", "vb": "virtualboy",
}
# systems CartShelf doesn't show (Knulli may still run them): extension -> name, for the report
OTHER_EXTS = {
    ".3ds": "Nintendo 3DS",
    ".cia": "Nintendo 3DS", ".nsp": "Nintendo Switch", ".xci": "Nintendo Switch", ".rvz": "GameCube / Wii",
    ".wbfs": "Wii", ".gcm": "GameCube", ".col": "ColecoVision", ".int": "Intellivision",
    ".min": "Pokemon Mini", ".sg": "SG-1000", ".adf": "Amiga", ".dsk": "Amstrad / MSX disk",
    ".rom": "MSX / other", ".mx1": "MSX", ".mx2": "MSX", ".j64": "Atari Jaguar",
}
# never game files: listed as "not a game file" so they don't count as problems
NOT_GAMES = {".xml", ".txt", ".nfo", ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".mp4", ".mkv",
             ".webm", ".avi", ".pdf", ".srm", ".sav", ".state", ".dat", ".db", ".ini", ".cfg", ".json",
             ".md", ".html", ".url", ".log", ".bak", ".ips", ".bps", ".ups", ".xdelta", ".exe", ".dll"}
# ".md" is also a Mega Drive ROM's extension (systems.py): a game only inside a Mega Drive folder (megadrive / genesis /
# md ..., FOLDER_ALIASES), a text file everywhere else (owner via the manager, 2026-12-02)
GAME_ONLY_IN = {".md": "megadrive"}


def not_a_game(ext: str, folder_sys: str = "") -> bool:
    """True for a file that's never a game here: NOT_GAMES, except a .md in a Mega Drive folder."""
    return ext in NOT_GAMES and GAME_ONLY_IN.get(ext) != folder_sys


NINTENDO_LOGO = bytes.fromhex("CEED6666CC0D000B03730083000C000D0008111F8889000E")   # GB, at 0x104
GBA_LOGO = bytes.fromhex("24FFAE51699AA2213D84820A84E409AD")                         # GBA 0x04, NDS 0xC0
SEVEN_ZIP = (r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe")
NO_WINDOW = 0x08000000
BELOW_NORMAL = 0x00004000


def ext_of(name: str) -> str:
    low = name.lower()
    if low.endswith(".p8.png"):
        return ".p8.png"
    return os.path.splitext(low)[1]


def systems_for_ext(ext: str) -> list:
    """Systems (CartShelf ids) whose extensions include ext (archives excluded)."""
    if ext == ".p8.png":
        return ["pico8"]
    if ext in ARCHIVES:
        return []
    return [s.id for s in SYSTEMS if ext in s.extensions and not (ext == ".png" and s.id == "pico8")]


def folder_system(rel_parts: tuple) -> tuple:
    """(system id, the folder name as written) from a file's folders below the roms folder:
    the first folder name we know, nearest the top. ("", "") if none."""
    for part in rel_parts:
        low = part.lower()
        if low in FOLDER_ALIASES:
            return FOLDER_ALIASES[low], part
    return "", ""


# -- header sniffing -----------------------------------------------------------------------------

def _read_at(f, offset: int, n: int) -> bytes:
    try:
        f.seek(offset)
        return f.read(n)
    except (OSError, ValueError):
        return b""


def sniff(head: bytes, read_at=None, size: int = 0) -> tuple:
    """(system id or "", what was seen) from a file's first bytes. read_at(offset, n) reads more
    (SNES / Master System headers, disc images); without it only `head` is used."""
    h = head
    if h[:4] == b"NES\x1a":
        return "nes", "iNES header"
    if h[:4] == b"FDS\x1a" or h[1:15] == b"*NINTENDO-HVC*":
        return "nes", "Famicom Disk System"
    if len(h) >= 0x150 and h[0x104:0x104 + len(NINTENDO_LOGO)] == NINTENDO_LOGO:
        cgb = h[0x143]
        if cgb == 0xC0:
            return "gbc", "Game Boy Color header (GBC only)"
        if cgb == 0x80:
            return "gbc|gb", "Game Boy Color header (also plays on Game Boy)"
        return "gb", "Game Boy header"
    if len(h) >= 0xC0 and h[0x04:0x04 + len(GBA_LOGO)] == GBA_LOGO and h[0xB2] == 0x96:
        return "gba", "GBA header"
    if len(h) >= 0xD0 and h[0xC0:0xC0 + len(GBA_LOGO)] == GBA_LOGO:
        return "nds", "Nintendo DS header"
    if h[:4] in (b"\x80\x37\x12\x40", b"\x37\x80\x40\x12", b"\x40\x12\x37\x80"):
        order = {b"\x80\x37\x12\x40": ".z64 byte order", b"\x37\x80\x40\x12": ".v64 byte order",
                 b"\x40\x12\x37\x80": ".n64 byte order"}[h[:4]]
        return "n64", "N64 header, " + order
    if h[0x100:0x104] == b"SEGA" or h[0x100:0x105] == b" SEGA":
        text = h[0x100:0x110].decode("ascii", "replace").upper()
        if "32X" in text:
            return "sega32x", "Sega 32X header"
        return "megadrive", "Mega Drive header"
    if h[:8] == b"MComprHD":
        return "", "CHD disc image"
    if h[:4] == b"CISO":
        return "psp", "CSO (compressed PSP ISO)"
    if h[:4] == b"\x00PBP":
        return "psx|psp", "PBP (PSP eboot)"
    if h[:16] == b"C64 CARTRIDGE   ":
        return "c64", "C64 cartridge"
    if h[:8] == b"\x89PNG\r\n\x1a\n":
        return "", "PNG picture"
    if h.lstrip()[:15].lower() == b"pico-8 cartridg":
        return "pico8", "PICO-8 text cart"
    if h[:2] == b"#!" or h[:12].lstrip().startswith(b"#!/"):
        return "", "shell script"
    if read_at is None:
        return "", ""
    # Master System: "TMR SEGA" at 0x7FF0 (or 0x1FF0 / 0x3FF0 for small ROMs)
    for off in (0x7FF0, 0x3FF0, 0x1FF0):
        if read_at(off, 8) == b"TMR SEGA":
            return "mastersystem", "Master System header"
    # disc images: ISO 9660 volume descriptor at sector 16 (2048-byte ISO or 2352-byte raw .bin)
    for off, step in ((0x8000, 0), (16 * 2352 + 16, 0), (16 * 2352 + 24, 0)):
        pvd = read_at(off, 64)
        if pvd[1:6] == b"CD001":
            sysid = pvd[8:40].decode("ascii", "replace").strip().upper()
            if "PSP GAME" in sysid:
                return "psp", "PSP disc (ISO)"
            if "PLAYSTATION" in sysid:
                return "psx", "PlayStation disc"
            return "", f"CD image ({sysid or 'no system id'})"
    if read_at(0, 16)[:15] == b"SEGA SEGAKATANA":
        return "dreamcast", "Dreamcast disc"
    # SNES: internal header at 0x7FC0 (LoROM) / 0xFFC0 (HiROM), +512 if a copier header
    copier = 512 if size % 1024 == 512 else 0
    for base in (0x7FC0, 0xFFC0, 0x40FFC0):
        hdr = read_at(base + copier, 32)
        if len(hdr) == 32:
            comp = hdr[0x1C] | hdr[0x1D] << 8
            chk = hdr[0x1E] | hdr[0x1F] << 8
            if comp ^ chk == 0xFFFF and chk not in (0, 0xFFFF) and all(32 <= b < 127 for b in hdr[:21]):
                return "snes", "SNES header" + (" (+ copier header)" if copier else "")
    return "", ""


# -- archives ------------------------------------------------------------------------------------

@dataclass
class Member:
    name: str
    size: int
    crc: str = ""          # 8 hex digits, upper case ("" = unknown)


@dataclass
class Archive:
    kind: str                       # "zip" | "7z"
    members: list = field(default_factory=list)
    error: str = ""
    head: bytes = b""               # first bytes of the first game file inside (zip only)

    def games(self) -> list:
        return [m for m in self.members if ext_of(m.name) not in NOT_GAMES and not m.name.endswith(("/", "\\"))
                and not (m.size == 0 and not ext_of(m.name))]


def seven_zip() -> str | None:
    for p in SEVEN_ZIP:
        if os.path.isfile(p):
            return p
    return None


def list_zip(path: Path) -> Archive:
    try:
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            arc = Archive("zip", [Member(i.filename, i.file_size, f"{i.CRC:08X}") for i in infos])
            games = [i for i in infos if ext_of(i.filename) not in NOT_GAMES]
            if games:
                try:
                    with z.open(games[0]) as f:
                        arc.head = f.read(0x8000 + 512 + 64 if ext_of(games[0].filename) in (".sms", ".bin") else 512)
                except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
                    arc.error = f"can't unpack: {exc}"
            return arc
    except (OSError, zipfile.BadZipFile) as exc:
        return Archive("zip", error=f"not a readable zip: {exc}")


def list_7z(path: Path) -> Archive:
    exe = seven_zip()
    if not exe:
        return Archive("7z", error="7-Zip not installed: contents not checked")
    try:
        out = subprocess.run([exe, "l", "-slt", "-ba", str(path)], capture_output=True, timeout=60,
                             creationflags=(NO_WINDOW | BELOW_NORMAL) if sys.platform == "win32" else 0)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Archive("7z", error=f"7-Zip failed: {exc}")
    if out.returncode != 0:
        return Archive("7z", error="not a readable 7z")
    arc = Archive("7z")
    block: dict = {}
    for line in out.stdout.decode("utf-8", "replace").splitlines() + [""]:
        if not line.strip():
            if block.get("Path") and block.get("Folder", "-") != "+" and not block.get("Attributes", "").startswith("D"):
                arc.members.append(Member(block["Path"], int(block.get("Size") or 0), (block.get("CRC") or "").upper()))
            block = {}
            continue
        k, _, v = line.partition(" = ")
        block[k.strip()] = v.strip()
    return arc


def archive_kind(head: bytes) -> str:
    if head[:4] == b"PK\x03\x04" or head[:4] == b"PK\x05\x06":
        return "zip"
    if head[:6] == b"7z\xbc\xaf\x27\x1c":
        return "7z"
    return ""


# -- text companions (.cue / .gdi / .m3u) -------------------------------------------------------

CUE_FILE = re.compile(r'^\s*FILE\s+"?(.+?)"?\s+\w+\s*$', re.I | re.M)


def cue_files(text: str) -> list:
    return [m.group(1) for m in CUE_FILE.finditer(text)]


def gdi_files(text: str) -> list:
    out = []
    for line in text.splitlines()[1:]:
        m = re.match(r'^\s*\d+\s+\d+\s+\d+\s+\d+\s+(".*?"|\S+)', line)
        if m:
            out.append(m.group(1).strip('"'))
    return out


def m3u_files(text: str) -> list:
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def read_text(path: Path, limit: int = 65536) -> str:
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def system_name(sid: str) -> str:
    s = BY_ID.get(sid)
    return s.short if s else sid
