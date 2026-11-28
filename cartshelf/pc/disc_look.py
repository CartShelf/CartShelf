"""What a CD / DVD image is, from a few of its sectors (stage 2b, owner 2026-11-25: "extension alone never decides .iso / .bin"). Read only, at most some KB
of a file; never unpacks, never raises.

An ISO 9660 disc (also as a raw 2352-byte .bin) lists its root folder: PlayStation discs have SYSTEM.CNF (BOOT2 = PS2, BOOT = PS1), PSP discs PSP_GAME,
PS3 discs PS3_GAME. Not games: a Windows installer (SOURCES + BOOTMGR, or EFI with SOURCES), a Linux one (CASPER, ISOLINUX, LIVE, ARCH, BOOT with
GRUB), a film (VIDEO_TS, BDMV, AUDIO_TS)."""
from __future__ import annotations

import struct

SECTOR = 2048
RAW, SYNC = 2352, b"\x00" + b"\xff" * 10 + b"\x00"
NOT_GAMES = {"video_ts": "a film", "bdmv": "a film", "audio_ts": "a film", "casper": "Linux", "isolinux": "Linux", "live": "Linux", "arch": "Linux"}


class _Disc:
    def __init__(self, f):
        self.f = f
        f.seek(0)
        head = f.read(16 + 24)
        self.raw = head[:12] == SYNC
        if self.raw:                                          # mode 1: data at 16, mode 2 form 1: at 24
            self.skip = 24 if head[15:16] == b"\x02" else 16
        else:
            self.skip = 0

    def sector(self, n: int, count: int = 1) -> bytes:
        out = b""
        for k in range(count):
            if self.raw:
                self.f.seek((n + k) * RAW + self.skip)
            else:
                self.f.seek((n + k) * SECTOR)
            out += self.f.read(SECTOR)
        return out

    def root(self) -> dict | None:
        """name (lower, without ;1) -> (sector, size, is a folder); None = no ISO 9660 here."""
        pvd = self.sector(16)
        if pvd[1:6] != b"CD001" or pvd[0] != 1:
            return None
        rec = pvd[156:156 + 34]
        where, size = struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0]
        data = self.sector(where, min(4, max(1, (size + SECTOR - 1) // SECTOR)))
        out, i = {}, 0
        while i < len(data):
            n = data[i]
            if n == 0:                                        # the rest of this sector is empty
                i = (i // SECTOR + 1) * SECTOR
                continue
            if i + 33 > len(data):
                break
            name_len = data[i + 32]
            name = data[i + 33:i + 33 + name_len].decode("latin-1").lower().split(";")[0]
            if name not in ("\x00", "\x01") and name:
                out[name.rstrip(".")] = (struct.unpack_from("<I", data, i + 2)[0], struct.unpack_from("<I", data, i + 10)[0], bool(data[i + 25] & 2))
            i += n
        return out


def look(path) -> tuple:
    """(system id or None, why not / what it is). ("psx", "") / ("ps2", "") / ("psp", "") / ("ps3", ""); (None, "Windows") = surely not a game;
    (None, "") = can't tell."""
    try:
        with open(path, "rb") as f:
            disc = _Disc(f)
            names = disc.root()
            if names is None:
                return None, ""
            if "psp_game" in names or "umd_data.bin" in names:
                return "psp", ""
            if "ps3_game" in names or "ps3_disc.sfb" in names:
                return "ps3", ""
            if "system.cnf" in names:
                where, size, _ = names["system.cnf"]
                text = disc.sector(where, 1)[:min(size, SECTOR)].decode("latin-1", "replace").upper()
                if "BOOT2" in text:
                    return "ps2", ""
                if "BOOT" in text:
                    return "psx", ""
            if "bootmgr" in names or "sources" in names and ("boot" in names or "efi" in names):
                return None, "Windows"
            for name, what in NOT_GAMES.items():
                if name in names:
                    return None, what
            if "efi" in names and "boot" in names and ("sources" in names or "grub" in names):
                return None, "an installer"
    except (OSError, ValueError, struct.error, IndexError):
        return None, ""
    return None, ""


def chd_kind(path) -> str:
    """A CHD's metadata tags (MAME's chd.h: v5 header, metadata offset at 48): "gd" (a GD-ROM: Dreamcast), "cd", "dvd", or "" (not a CHD, or can't tell).
    Only the headers of the metadata are read, never a hunk of the disc."""
    try:
        with open(path, "rb") as f:
            head = f.read(124)
            if head[:8] != b"MComprHD" or len(head) < 64:
                return ""
            version = struct.unpack_from(">I", head, 12)[0]
            where = struct.unpack_from(">Q", head, 48 if version == 5 else 36)[0] if version in (3, 4, 5) else 0
            for _ in range(16):                              # (a chain that goes round: 16 looks, then no more)
                if where == 0:
                    break
                f.seek(where)
                entry = f.read(16)
                if len(entry) < 16:
                    break
                tag = entry[:4]
                if tag == b"CHGD":
                    return "gd"
                if tag == b"DVD ":
                    return "dvd"
                if tag in (b"CHCD", b"CHTR", b"CHT2"):
                    return "cd"
                where = struct.unpack_from(">Q", entry, 8)[0]
    except (OSError, ValueError, struct.error):
        return ""
    return ""


def zip_names(path, most: int = 2000) -> list:
    """The names a ZIP lists (its central directory, entry by entry: at most `most` are read, however many it has), never unpacked; [] = not a ZIP
    or broken. ZIP64 too (its end record says where the directory is)."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2)
            back = min(size, 22 + 0xFFFF)
            f.seek(size - back)
            tail = f.read(back)
            at = tail.rfind(b"PK\x05\x06")
            if at < 0 or len(tail) < at + 22:
                return []
            where = struct.unpack_from("<I", tail, at + 16)[0]
            if where == 0xFFFFFFFF and at >= 20 and tail[at - 20:at - 16] == b"PK\x06\x07":
                f.seek(struct.unpack_from("<Q", tail, at - 12)[0])
                end64 = f.read(56)
                if end64[:4] != b"PK\x06\x06" or len(end64) < 56:
                    return []
                where = struct.unpack_from("<Q", end64, 48)[0]
            f.seek(where)
            out = []
            while len(out) < most:
                head = f.read(46)
                if len(head) < 46 or head[:4] != b"PK\x01\x02":
                    break
                flags, n, extra, note = struct.unpack_from("<H", head, 8)[0], *struct.unpack_from("<HHH", head, 28)
                raw = f.read(n)
                f.seek(extra + note, 1)
                name = raw.decode("utf-8" if flags & 0x800 else "cp437", "replace")
                if not name.endswith("/"):
                    out.append(name)
            return out
    except (OSError, ValueError, struct.error):
        return []


# -- cartridges: what their own header says (public descriptions of each console's ROM header; only the first 64 KB are read) --------------------------

LOGO_GB = bytes.fromhex("ceed6666cc0d000b")          # the first bytes of the logo every Game Boy game carries at 0x104
LOGO_GBA = bytes.fromhex("24ffae51699aa221")         # ... every GBA game at 0x04, every DS game at 0xC0
CD_SYNC = bytes.fromhex("00" + "ff" * 10 + "00")      # how a raw CD sector begins


def cart_of(path) -> str | None:
    """The system a cartridge ROM is, from its header; None = not one of these, or can't tell (a .zip, a PC Engine game: they have none)."""
    try:
        with open(path, "rb") as f:
            head = f.read(0x10000)
            size = f.seek(0, 2)
    except (OSError, ValueError):
        return None
    if len(head) < 16 or head[:12] == CD_SYNC:
        return None                                       # (a CD's raw sector: a disc, not a cartridge)
    if head[:4] == b"NES\x1a":
        return "nes"
    if head[:4] in (bytes.fromhex("80371240"), bytes.fromhex("37804012"), bytes.fromhex("40123780")):
        return "n64"
    if len(head) > 0x200 and head[0x100:0x104] == b"NCSD":
        return "n3ds"
    if head[0xC0:0xC8] == LOGO_GBA and head[4:12] != LOGO_GBA:
        return "nds"
    if head[4:12] == LOGO_GBA and len(head) > 0xB2 and head[0xB2] == 0x96:
        return "gba"
    if len(head) > 0x143 and head[0x104:0x10C] == LOGO_GB:
        return "gbc" if head[0x143] in (0x80, 0xC0) else "gb"
    if len(head) > 0x104 and head[0x100:0x104] == b"SEGA":
        return "megadrive"
    for at in (0x7FF0, 0x3FF0, 0x1FF0):
        if len(head) >= at + 16 and head[at:at + 8] == b"TMR SEGA":
            region = head[at + 15] >> 4
            return "gamegear" if region in (5, 6, 7) else "mastersystem" if region in (3, 4) else None
    return _snes(head, size)


def _snes(head: bytes, size: int) -> str | None:
    """A SNES game's internal header (LoROM at 0x7FC0, HiROM at 0xFFC0; after a 512-byte copier header when there is one): its checksum and the
    checksum's complement add up to 0xFFFF."""
    skip = 512 if size % 1024 == 512 else 0
    for at in (0x7FC0, 0xFFC0):
        a = at + skip
        if len(head) >= a + 0x20:
            check, comp = int.from_bytes(head[a + 0x1E:a + 0x20], "little"), int.from_bytes(head[a + 0x1C:a + 0x1E], "little")
            if check ^ comp == 0xFFFF and check not in (0, 0xFFFF) and all(32 <= c < 127 for c in head[a:a + 21]):
                return "snes"
    return None


# -- RAR: the names it lists (RAR 5 and RAR 4 headers; never unpacked, nothing encrypted is read) -----------------------------------------------------------

def _vint(data: bytes, i: int) -> tuple:
    n, shift = 0, 0
    while i < len(data):
        b = data[i]
        i += 1
        n |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return n, i
        if shift > 63:
            break
    raise ValueError("vint")


def rar_names(path) -> list:
    """The file names in a RAR (5 or 4) whose headers aren't encrypted; [] = not a RAR, encrypted, or broken. At most 2000 names, 64 MB walked."""
    out = []
    try:
        with open(path, "rb") as f:
            sig = f.read(8)
            if sig == b"Rar!\x1a\x07\x01\x00":
                while len(out) < 2000 and f.tell() < (64 << 20):
                    start = f.tell()
                    head = f.read(16)
                    if len(head) < 7:
                        break
                    size, i = _vint(head, 4)
                    block = head + f.read(max(0, size - (len(head) - i)))
                    body = block[i:i + size]
                    kind, j = _vint(body, 0)
                    flags, j = _vint(body, j)
                    extra = data = 0
                    if flags & 1:
                        extra, j = _vint(body, j)
                    if flags & 2:
                        data, j = _vint(body, j)
                    if kind == 4:                                       # archive encryption: names can't be read
                        return []
                    if kind == 2:                                       # a file: flags, unpacked size, attributes, [time], [crc], method, os, name
                        fflags, j = _vint(body, j)
                        _, j = _vint(body, j)
                        _, j = _vint(body, j)
                        if fflags & 2:
                            j += 4
                        if fflags & 4:
                            j += 4
                        _, j = _vint(body, j)
                        _, j = _vint(body, j)
                        n, j = _vint(body, j)
                        if not fflags & 1:                              # (not a folder)
                            out.append(body[j:j + n].decode("utf-8", "replace"))
                    if kind == 5:                                       # the end
                        break
                    f.seek(start + i + size + data)
            elif sig[:7] == b"Rar!\x1a\x07\x00":
                f.seek(7)
                while len(out) < 2000 and f.tell() < (64 << 20):
                    head = f.read(7)
                    if len(head) < 7:
                        break
                    kind, flags, hsize = head[2], int.from_bytes(head[3:5], "little"), int.from_bytes(head[5:7], "little")
                    rest = f.read(max(0, hsize - 7))
                    if kind == 0x73 and flags & 0x80:                   # the archive's headers are encrypted
                        return []
                    add = int.from_bytes(rest[0:4], "little") if flags & 0x8000 and len(rest) >= 4 else 0
                    if kind == 0x74 and len(rest) >= 25:
                        n = int.from_bytes(rest[19:21], "little")
                        at = 25 + (8 if flags & 0x100 else 0)
                        name = rest[at:at + n].split(b"\0")[0]
                        if not (flags & 0xE0) == 0xE0:                   # (not a folder)
                            out.append(name.decode("utf-8" if flags & 0x200 else "latin-1", "replace"))
                    if kind == 0x7B or hsize < 7:
                        break
                    f.seek(add, 1)
    except (OSError, ValueError, IndexError):
        return out
    return out


# -- 7z: the names in its header (7-Zip's DOC/7zFormat.txt). The header may itself be packed (LZMA or LZMA2, as 7-Zip writes it): only the header is
# unpacked then, at most 16 MB of it; no file of the archive is. An encrypted header (AES): [] --------------------------------------------------------

SEVEN = b"7z\xbc\xaf\x27\x1c"
MOST_HEADER = 16 << 20


class _Bytes:
    def __init__(self, data: bytes):
        self.data, self.i = data, 0

    def byte(self) -> int:
        if self.i >= len(self.data):
            raise ValueError("7z: short")
        self.i += 1
        return self.data[self.i - 1]

    def take(self, n: int) -> bytes:
        if n < 0 or self.i + n > len(self.data):
            raise ValueError("7z: short")
        self.i += n
        return self.data[self.i - n:self.i]

    def number(self) -> int:
        first, mask = self.byte(), 0x80
        for n in range(8):
            if not first & mask:
                low = int.from_bytes(self.take(n), "little")
                return low | (first & (mask - 1)) << (8 * n)
            mask >>= 1
        return int.from_bytes(self.take(8), "little")

    def bits(self, n: int) -> list:
        out, b, mask = [], 0, 0
        for _ in range(n):
            if not mask:
                b, mask = self.byte(), 0x80
            out.append(bool(b & mask))
            mask >>= 1
        return out

    def defined(self, n: int) -> list:
        return [True] * n if self.byte() else self.bits(n)


def _streams(b: _Bytes) -> dict:
    """A StreamsInfo: {"pack_pos", "pack_sizes", "folders": [{"coders": [(id, props)], "sizes": [..]}]} (the parts the names need; the rest skipped)."""
    out = {"pack_pos": 0, "pack_sizes": [], "folders": [], "folder_crc": []}
    while True:
        kind = b.byte()
        if kind == 0x00:
            return out
        if kind == 0x06:                                   # PackInfo
            out["pack_pos"], n = b.number(), b.number()
            while True:
                k = b.byte()
                if k == 0x00:
                    break
                if k == 0x09:
                    out["pack_sizes"] = [b.number() for _ in range(n)]
                elif k == 0x0A:
                    have = b.defined(n)
                    b.take(4 * sum(have))
                else:
                    raise ValueError("7z: pack info")
        elif kind == 0x07:                                 # UnpackInfo
            if b.byte() != 0x0B:
                raise ValueError("7z: folders")
            n = b.number()
            if n > 10000 or b.byte() != 0:
                raise ValueError("7z: folders")
            for _ in range(n):
                coders, outs, ins = [], 0, 0
                for _ in range(b.number()):
                    flag = b.byte()
                    ident = b.take(flag & 0x0F)
                    i, o = (b.number(), b.number()) if flag & 0x10 else (1, 1)
                    props = b.take(b.number()) if flag & 0x20 else b""
                    coders.append((ident, props))
                    ins, outs = ins + i, outs + o
                for _ in range(outs - 1):
                    b.number(), b.number()
                if ins - (outs - 1) > 1:
                    for _ in range(ins - (outs - 1)):
                        b.number()
                out["folders"].append({"coders": coders, "outs": outs, "sizes": []})
            if b.byte() != 0x0C:
                raise ValueError("7z: sizes")
            for f in out["folders"]:
                f["sizes"] = [b.number() for _ in range(f["outs"])]
            while True:
                k = b.byte()
                if k == 0x00:
                    break
                if k == 0x0A:
                    out["folder_crc"] = b.defined(len(out["folders"]))
                    b.take(4 * sum(out["folder_crc"]))
                else:
                    raise ValueError("7z: unpack info")
        elif kind == 0x08:                                 # SubStreamsInfo: how many files each folder holds (skipped over)
            counts = [1] * len(out["folders"])
            k = b.byte()
            if k == 0x0D:
                counts = [b.number() for _ in out["folders"]]
                k = b.byte()
            if k == 0x09:
                for c in counts:
                    for _ in range(max(0, c - 1)):
                        b.number()
                k = b.byte()
            while k != 0x00:
                if k != 0x0A:
                    raise ValueError("7z: sub streams")
                known = out["folder_crc"] or [False] * len(counts)
                total = sum(c for c, crc in zip(counts, known) if not (c == 1 and crc))   # (a folder of one file whose CRC is known has none here)
                have = b.defined(total)
                b.take(4 * sum(have))
                k = b.byte()
        else:
            raise ValueError("7z: streams")


def _unpack_header(f, streams: dict) -> bytes:
    """The packed header, unpacked: one folder, one LZMA or LZMA2 coder (what 7-Zip writes); anything else (AES: encrypted names, BCJ ...): ValueError."""
    import lzma
    if len(streams["folders"]) != 1 or len(streams["folders"][0]["coders"]) != 1 or not streams["pack_sizes"]:
        raise ValueError("7z: header coders")
    ident, props = streams["folders"][0]["coders"][0]
    size, packed = streams["folders"][0]["sizes"][-1], streams["pack_sizes"][0]
    if size > MOST_HEADER or packed > MOST_HEADER:
        raise ValueError("7z: header too big")
    if ident == b"\x03\x01\x01" and len(props) == 5:
        d = props[0]
        lc, lp, pb = d % 9, d // 9 % 5, d // 45
        filters = [{"id": lzma.FILTER_LZMA1, "lc": lc, "lp": lp, "pb": pb, "dict_size": int.from_bytes(props[1:5], "little")}]
    elif ident == b"\x21" and len(props) == 1 and props[0] <= 40:
        d = props[0]
        filters = [{"id": lzma.FILTER_LZMA2, "dict_size": 0xFFFFFFFF if d == 40 else (2 | d & 1) << (d // 2 + 11)}]
    else:
        raise ValueError("7z: header coder")
    f.seek(32 + streams["pack_pos"])
    data = f.read(packed)
    try:
        got = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=filters).decompress(data, max_length=size)
    except lzma.LZMAError as exc:
        raise ValueError("7z: header") from exc
    if len(got) < size:
        raise ValueError("7z: header short")
    return got[:size]


def sevenz_names(path, most: int = 2000) -> list:
    """The file names a 7z lists (not its folders); [] = not a 7z, an encrypted header, or broken. At most `most`."""
    import zlib
    try:
        with open(path, "rb") as f:
            start = f.read(32)
            if len(start) < 32 or start[:6] != SEVEN:
                return []
            offset, size, crc = struct.unpack_from("<QQI", start, 12)
            if size == 0 or size > MOST_HEADER:
                return []
            f.seek(32 + offset)
            head = f.read(size)
            if len(head) != size or zlib.crc32(head) != crc:
                return []
            for _ in range(4):                                 # (a packed header may say "packed" again: a few times at most)
                b = _Bytes(head)
                kind = b.byte()
                if kind == 0x01:
                    return _names(b, most)
                if kind != 0x17:
                    return []
                head = _unpack_header(f, _streams(b))
    except (OSError, ValueError, struct.error, IndexError, MemoryError):
        return []
    return []


def _names(b: _Bytes, most: int) -> list:
    """The Header (after its 0x01): the FilesInfo's names, without the folders."""
    k = b.byte()
    if k == 0x02:                                              # ArchiveProperties
        while True:
            t = b.byte()
            if t == 0:
                break
            b.take(b.number())
        k = b.byte()
    if k == 0x03:                                              # AdditionalStreamsInfo
        _streams(b)
        k = b.byte()
    if k == 0x04:                                              # MainStreamsInfo
        _streams(b)
        k = b.byte()
    if k != 0x05:
        return []
    n = b.number()
    if n > 10_000_000:
        return []
    names, empty, empty_file, attrs = [], [False] * n, [], [None] * n
    while True:
        t = b.byte()
        if t == 0x00:
            break
        data = _Bytes(b.take(b.number()))
        if t == 0x0E:
            empty = data.bits(n)
        elif t == 0x0F:
            empty_file = data.bits(sum(empty))
        elif t == 0x11:
            if data.byte() != 0:
                return []
            names = data.data[data.i:].decode("utf-16-le", "replace").split("\0")[:n]
        elif t == 0x15:
            have = data.defined(n)
            if data.byte() != 0:
                return []
            for i in range(n):
                if have[i]:
                    attrs[i] = int.from_bytes(data.take(4), "little")
    out, e = [], 0
    for i, name in enumerate(names):
        folder = False
        if empty[i]:
            folder = not (e < len(empty_file) and empty_file[e])
            e += 1
        if attrs[i] is not None and attrs[i] & 0x10:
            folder = True
        if not folder and name:
            out.append(name.replace("\\", "/"))
            if len(out) >= most:
                break
    return out
