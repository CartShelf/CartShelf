"""A small read-only CHD (MAME "Compressed Hunks of Data", v5) reader in pure Python (2026-11-22).

Just enough for RetroAchievements hashing of CD images (ra_progress.py): open a .chd, read the
track list from its metadata, and read 2048-byte user-data sectors of a track. No writing, no
parent CHDs, no FLAC / zstd / Huffman hunk codecs (those raise ChdUnsupported).

Format, from MAME src/lib/util/chd.cpp + chdcodec.cpp (re-implemented from how they work):
  header v5 (124 bytes, big-endian): "MComprHD", length, version, 4 codec tags, logical bytes,
    map offset, metadata offset, hunk bytes, unit bytes, raw sha1, sha1, parent sha1.
  map: 16-byte head (compressed size, first data offset u48, map crc16, length / self / parent
    bit widths) then a bitstream: a Huffman tree (16 codes, max 8 bits, RLE-coded lengths) for the
    per-hunk compression types (with RLE repeats), then per hunk the packed length / crc16 / offset.
    The rebuilt 12-byte-per-hunk map is checked against the map crc16 (CRC-CCITT, init 0xFFFF).
  hunk types: 0-3 = codec 0-3, 4 = stored, 5 = copy of another hunk, 6 = parent (unsupported).
  CD codecs (cdlz / cdzl / cdfl): per hunk of N 2448-byte frames: ECC flag bits (N+7)/8 bytes,
    base length (2 bytes, 3 if the hunk is >= 64 KiB), base = N x 2352 sector bytes (LZMA raw,
    deflate raw, or FLAC), then N x 96 subcode bytes (deflate raw). Sync header / ECC were
    stripped where they regenerate; user data (what we hash) is stored as is, so we never rebuild ECC.
  Every decompressed hunk is checked against its crc16 from the map.
  CD metadata "CHT2" / "CHTR": "TRACK:1 TYPE:MODE2_RAW SUBTYPE:NONE FRAMES:n PREGAP:p PGTYPE:..."; each
    track's frames are padded to a multiple of 4 in the CHD.

Memory: the map is kept as compact arrays (~15 bytes per hunk: 36k hunks for a full CD = ~0.5 MB);
one decompressed hunk is cached (19,584 bytes for 8-frame CD hunks). Reads are lazy.
"""
from __future__ import annotations

import binascii
import operator
import struct
import zlib
from array import array

try:                       # some small Python builds leave out lzma: then cdlz / lzma hunks are "unsupported"
    import lzma
except ImportError:        # pragma: no cover (checked by a test that hides the module)
    lzma = None

FRAME = 2448          # CD frame in a CHD: 2352 sector bytes + 96 subcode
SECTOR = 2352
SUBCODE = 96
TRACK_PAD = 4

NONE, SELF, PARENT = 4, 5, 6
RLE_SMALL, RLE_LARGE, SELF_0, SELF_1, PARENT_SELF, PARENT_0, PARENT_1 = 7, 8, 9, 10, 11, 12, 13

CD_CODECS = {b"cdlz": "lzma", b"cdzl": "zlib", b"cdfl": "flac"}
PLAIN_CODECS = {b"lzma": "lzma", b"zlib": "zlib"}

# user data offset inside a stored sector, by CHD track type
DATA_OFFSET = {"MODE1": 0, "MODE1/2048": 0, "MODE1_RAW": 16, "MODE1/2352": 16, "MODE2_RAW": 24,
               "MODE2/2352": 24, "CDI/2352": 24, "MODE2_FORM1": 0, "MODE2/2048": 0, "MODE2": 8,
               "MODE2/2336": 8, "MODE2_FORM_MIX": 8}


SYNC = b"\x00" + b"\xff" * 10 + b"\x00"

# CD-ROM sector ECC (ECMA-130 annex A, as MAME cdrom.cpp ecc_generate does it): P parity = 86 vectors
# of 24 bytes, Q parity = 52 vectors of 43 bytes, over the bytes from offset 12; GF(2^8), poly 0x11D.
_ECC_F = bytes(((i << 1) ^ (0x11D if i & 0x80 else 0)) & 0xFF for i in range(256))
_ECC_B = bytearray(256)
for _i in range(256):
    _ECC_B[_i ^ _ECC_F[_i]] = _i
_ECC_B = bytes(_ECC_B)
ECC_P_OFFSET, ECC_P_NUM, ECC_P_COMP = 2076, 86, 24
ECC_Q_OFFSET, ECC_Q_NUM, ECC_Q_COMP = 2076 + 172, 52, 43
_P_LUT = [[12 + byte + 86 * i for i in range(ECC_P_COMP)] for byte in range(ECC_P_NUM)]
_Q_LUT = [[12 + 2 * ((44 * m + 43 * (byte >> 1)) % 1118) + (byte & 1) for m in range(ECC_Q_COMP)]
          for byte in range(ECC_Q_NUM)]


# All vectors of a pass are computed at once (whole-row XOR as big ints, the GF lookups as
# bytes.translate), so a sector costs ~70 C-level steps instead of ~4,500 Python ones: the
# background hash must not hold the GIL long enough to stutter the SP's UI thread.
_Q_GET = [operator.itemgetter(*[_Q_LUT[byte][m] for byte in range(ECC_Q_NUM)]) for m in range(ECC_Q_COMP)]


def _ecc_vectors(rows, n: int) -> tuple:
    f, b = _ECC_F, _ECC_B
    a = x = 0
    for row in rows:
        r = int.from_bytes(row, "little")
        a ^= r
        x ^= r
        a = int.from_bytes(a.to_bytes(n, "little").translate(f), "little")
    a = int.from_bytes(a.to_bytes(n, "little").translate(f), "little") ^ x
    a = int.from_bytes(a.to_bytes(n, "little").translate(b), "little")
    return a.to_bytes(n, "little"), (a ^ x).to_bytes(n, "little")


def ecc_generate(sec: bytearray, base: int = 0) -> None:
    """Fills in the P and Q ECC bytes of the 2352-byte sector at sec[base:]. Mode 2 (form 1) ECC is
    taken with the 4 header bytes as zero (ECMA-130 / Yellow Book); checked against real CHDs'
    hunk crc16s (2026-11-22: the PS1 CHDs only verify this way)."""
    s = sec[base:base + SECTOR]
    if s[15] == 2:
        s[12:16] = b"\0\0\0\0"
    p_rows = [bytes(s[12 + ECC_P_NUM * i:12 + ECC_P_NUM * (i + 1)]) for i in range(ECC_P_COMP)]
    p1, p2 = _ecc_vectors(p_rows, ECC_P_NUM)
    s[ECC_P_OFFSET:ECC_P_OFFSET + ECC_P_NUM] = p1
    s[ECC_P_OFFSET + ECC_P_NUM:ECC_P_OFFSET + 2 * ECC_P_NUM] = p2
    q_rows = [bytes(get(s)) for get in _Q_GET]
    q1, q2 = _ecc_vectors(q_rows, ECC_Q_NUM)
    sec[base + ECC_P_OFFSET:base + ECC_P_OFFSET + 2 * ECC_P_NUM] = p1 + p2
    sec[base + ECC_Q_OFFSET:base + ECC_Q_OFFSET + ECC_Q_NUM] = q1
    sec[base + ECC_Q_OFFSET + ECC_Q_NUM:base + ECC_Q_OFFSET + 2 * ECC_Q_NUM] = q2


class ChdError(Exception):
    """Damaged / not a CHD."""


class ChdUnsupported(ChdError):
    """A valid CHD using something this reader doesn't do (FLAC data hunk, parent CHD...)."""


class _Bits:
    """MSB-first bit reader (MAME bitstream_in); reading past the end gives zeros."""

    def __init__(self, data: bytes):
        self.data, self.pos, self.nbits = data, 0, len(data) * 8

    def read(self, n: int) -> int:
        if n == 0:
            return 0
        v = self.peek(n)
        self.pos += n
        return v

    def peek(self, n: int) -> int:
        start = self.pos >> 3
        shift = self.pos & 7
        need = (shift + n + 7) >> 3
        chunk = self.data[start:start + need]
        if len(chunk) < need:
            chunk = chunk + b"\0" * (need - len(chunk))
        return (int.from_bytes(chunk, "big") >> (need * 8 - shift - n)) & ((1 << n) - 1)

    @property
    def overflow(self) -> bool:
        return self.pos > self.nbits


class _Huffman:
    """MAME huffman_decoder<16, 8>: RLE-imported code lengths, MAME's canonical code order."""

    def __init__(self, bits: _Bits, numcodes: int = 16, maxbits: int = 8):
        self.maxbits = maxbits
        numbits = 5 if maxbits >= 16 else 4 if maxbits >= 8 else 3
        lengths = []
        while len(lengths) < numcodes:
            nb = bits.read(numbits)
            if nb != 1:
                lengths.append(nb)
                continue
            nb = bits.read(numbits)
            if nb == 1:
                lengths.append(1)
            else:
                rep = bits.read(numbits) + 3
                lengths.extend([nb] * rep)
        if len(lengths) != numcodes:
            raise ChdError("bad map huffman tree")
        histo = [0] * 33
        for n in lengths:
            if n > maxbits:
                raise ChdError("bad map huffman tree")
            histo[n] += 1
        start = 0
        for codelen in range(32, 0, -1):
            nxt = (start + histo[codelen]) >> 1
            if codelen != 1 and nxt * 2 != start + histo[codelen]:
                raise ChdError("bad map huffman tree")
            histo[codelen] = start
            start = nxt
        self.table = [None] * (1 << maxbits)
        for value, n in enumerate(lengths):
            if n == 0:
                continue
            code = histo[n]
            histo[n] += 1
            base = code << (maxbits - n)
            for i in range(1 << (maxbits - n)):
                self.table[base + i] = (value, n)

    def decode(self, bits: _Bits) -> int:
        entry = self.table[bits.peek(self.maxbits)]
        if entry is None:
            raise ChdError("bad map huffman code")
        bits.pos += entry[1]
        return entry[0]


class Track:
    def __init__(self, number: int, kind: str, frames: int, pregap: int, pgtype: str, start: int):
        self.number, self.kind, self.frames = number, kind, frames
        self.pregap, self.pgtype = pregap, pgtype
        self.start = start                      # first CHD frame of the track's own data
        self.data_offset = DATA_OFFSET.get(kind)

    @property
    def is_data(self) -> bool:
        return self.kind != "AUDIO"

    def __repr__(self):
        return f"Track({self.number}, {self.kind}, frames={self.frames}, start={self.start})"


class Chd:
    def __init__(self, path, pause=None):
        """pause(): called every few thousand map entries (a background job yields there)."""
        self.pause = pause
        self.f = open(path, "rb")
        try:
            self._open()
        except Exception:
            self.f.close()
            raise
        self._cache_n, self._cache = -1, b""

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _read_at(self, offset: int, n: int) -> bytes:
        self.f.seek(offset)
        data = self.f.read(n)
        if len(data) != n:
            raise ChdError("CHD is cut short")
        return data

    # -- header, map, metadata ----------------------------------------------------------

    def _open(self):
        head = self.f.read(124)
        if len(head) < 16 or head[:8] != b"MComprHD":
            raise ChdError("not a CHD file")
        version = struct.unpack(">I", head[12:16])[0]
        if version != 5:
            raise ChdUnsupported(f"CHD version {version} (only v5)")
        if len(head) < 124:
            raise ChdError("CHD header cut short")
        self.codecs = [head[16 + 4 * i:20 + 4 * i] for i in range(4)]
        (self.logical, self.mapoffset, self.metaoffset) = struct.unpack(">QQQ", head[32:56])
        self.hunkbytes, self.unitbytes = struct.unpack(">II", head[56:64])
        if any(head[104:124]):
            raise ChdUnsupported("CHD with a parent (needs another file)")
        if not self.hunkbytes or not self.unitbytes:
            raise ChdError("bad CHD header")
        self.hunkcount = (self.logical + self.hunkbytes - 1) // self.hunkbytes
        self._read_map()
        self.tracks = self._read_tracks()

    def _read_map(self):
        n = self.hunkcount
        self.kind = bytearray(n)
        self.length = array("I", bytes(4 * n))
        self.offset = array("Q", bytes(8 * n))
        self.crc = array("H", bytes(2 * n))
        if self.mapoffset == 0:
            raise ChdError("CHD has no map")
        mh = self._read_at(self.mapoffset, 16)
        mapbytes = struct.unpack(">I", mh[0:4])[0]
        firstoffs = int.from_bytes(mh[4:10], "big")
        mapcrc = struct.unpack(">H", mh[10:12])[0]
        lengthbits, selfbits, parentbits = mh[12], mh[13], mh[14]
        bits = _Bits(self._read_at(self.mapoffset + 16, mapbytes))
        huff = _Huffman(bits)
        last, rep = 0, 0
        kind = self.kind
        pause = self.pause
        for h in range(n):
            if pause and h & 4095 == 4095:
                pause()
            if rep > 0:
                kind[h] = last
                rep -= 1
                continue
            v = huff.decode(bits)
            if v == RLE_SMALL:
                kind[h] = last
                rep = 2 + huff.decode(bits)
            elif v == RLE_LARGE:
                kind[h] = last
                rep = 2 + 16 + (huff.decode(bits) << 4)
                rep += huff.decode(bits)
            else:
                kind[h] = last = v
        cur, last_self, last_parent = firstoffs, 0, 0
        rawmap = bytearray(12 * n)
        hb, ub = self.hunkbytes, self.unitbytes
        for h in range(n):
            if pause and h & 4095 == 4095:
                pause()
            k = kind[h]
            off, length, crc = cur, 0, 0
            if k <= 3:
                length = bits.read(lengthbits)
                cur += length
                crc = bits.read(16)
            elif k == NONE:
                length = hb
                cur += length
                crc = bits.read(16)
            elif k == SELF:
                off = last_self = bits.read(selfbits)
            elif k == PARENT:
                off = last_parent = bits.read(parentbits)
            elif k in (SELF_0, SELF_1):
                if k == SELF_1:
                    last_self += 1
                kind[h] = k = SELF
                off = last_self
            elif k == PARENT_SELF:
                kind[h] = k = PARENT
                off = last_parent = (h * hb) // ub
            elif k in (PARENT_0, PARENT_1):
                if k == PARENT_1:
                    last_parent += hb // ub
                kind[h] = k = PARENT
                off = last_parent
            else:
                raise ChdError(f"bad hunk type {k}")
            self.length[h], self.offset[h], self.crc[h] = length, off, crc
            struct.pack_into(">B", rawmap, 12 * h, k)
            rawmap[12 * h + 1:12 * h + 4] = length.to_bytes(3, "big")
            rawmap[12 * h + 4:12 * h + 10] = off.to_bytes(6, "big")
            struct.pack_into(">H", rawmap, 12 * h + 10, crc)
        if bits.overflow:
            raise ChdError("CHD map cut short")
        if binascii.crc_hqx(bytes(rawmap), 0xFFFF) != mapcrc:
            raise ChdError("CHD map checksum wrong (damaged file?)")

    def metadata(self):
        """[(tag bytes, data bytes)] in file order."""
        out, off, seen = [], self.metaoffset, set()
        while off and off not in seen and len(out) < 4096:
            seen.add(off)
            h = self._read_at(off, 16)
            tag = h[0:4]
            length = int.from_bytes(h[5:8], "big")
            nxt = struct.unpack(">Q", h[8:16])[0]
            out.append((tag, self._read_at(off + 16, length) if length else b""))
            off = nxt
        return out

    def _read_tracks(self) -> list:
        tracks, frame = [], 0
        self.dvd = False
        for tag, data in self.metadata():
            if tag == b"DVD ":
                self.dvd = True
                continue
            if tag not in (b"CHT2", b"CHTR"):
                continue
            fields = {}
            for word in data.rstrip(b"\0").decode("ascii", "replace").split():
                if ":" in word:
                    k, v = word.split(":", 1)
                    fields[k] = v
            try:
                frames = int(fields.get("FRAMES", "0"))
                pregap = int(fields.get("PREGAP", "0"))
                number = int(fields.get("TRACK", "0"))
            except ValueError:
                raise ChdError("bad CD track metadata") from None
            pgtype = fields.get("PGTYPE", "")
            # a "V..." pregap is stored in the CHD in front of the track's data
            start = frame + (pregap if pgtype.startswith("V") else 0)
            tracks.append(Track(number, fields.get("TYPE", ""), frames - (pregap if pgtype.startswith("V") else 0),
                                pregap, pgtype, start))
            frame += frames + ((TRACK_PAD - frames % TRACK_PAD) % TRACK_PAD)
        tracks.sort(key=lambda t: t.number)
        return tracks

    # -- hunks ------------------------------------------------------------------------------

    def hunk(self, n: int, _depth: int = 0) -> bytes:
        if n == self._cache_n:
            return self._cache
        if not 0 <= n < self.hunkcount:
            raise ChdError("hunk out of range")
        k = self.kind[n]
        if k == SELF:
            if _depth > 8:
                raise ChdError("CHD self-reference loop")
            data = self.hunk(self.offset[n], _depth + 1)
        elif k == PARENT:
            raise ChdUnsupported("CHD hunk needs the parent file")
        elif k == NONE:
            data = self._read_at(self.offset[n], self.hunkbytes)
        else:
            data = self._decompress(self.codecs[k], self._read_at(self.offset[n], self.length[n]))
            if binascii.crc_hqx(data, 0xFFFF) != self.crc[n]:
                raise ChdError(f"CHD hunk {n} checksum wrong (damaged file?)")
        if k == NONE and binascii.crc_hqx(data, 0xFFFF) != self.crc[n]:
            raise ChdError(f"CHD hunk {n} checksum wrong (damaged file?)")
        self._cache_n, self._cache = n, data
        return data

    def _decompress(self, tag: bytes, src: bytes) -> bytes:
        hb = self.hunkbytes
        if tag in CD_CODECS:
            frames = hb // FRAME
            clen_bytes = 2 if hb < 65536 else 3
            ecc_bytes = (frames + 7) // 8
            head = ecc_bytes + clen_bytes
            base_len = int.from_bytes(src[ecc_bytes:head], "big")
            base = _inflate_or_lzma(CD_CODECS[tag], src[head:head + base_len], frames * SECTOR, hb)
            sub = _raw_inflate(src[head + base_len:], frames * SUBCODE)
            out = bytearray(hb)
            for i in range(frames):
                out[i * FRAME:i * FRAME + SECTOR] = base[i * SECTOR:(i + 1) * SECTOR]
                out[i * FRAME + SECTOR:(i + 1) * FRAME] = sub[i * SUBCODE:(i + 1) * SUBCODE]
                if src[i // 8] & (1 << (i % 8)):
                    # sync header and ECC were dropped because they regenerate: rebuild them so the
                    # hunk crc16 (taken over the original bytes) can be checked
                    out[i * FRAME:i * FRAME + 12] = SYNC
                    ecc_generate(out, i * FRAME)
            return bytes(out)
        if tag in PLAIN_CODECS:
            return _inflate_or_lzma(PLAIN_CODECS[tag], src, hb, hb)
        name = tag.decode("ascii", "replace").strip("\0") or "?"
        raise ChdUnsupported(f"CHD codec {name} not supported here")

    def frame(self, f: int) -> bytes:
        """One 2448-byte CD frame by CHD frame number (or one hunkbytes-sized unit for DVDs)."""
        off = f * FRAME
        h, within = divmod(off, self.hunkbytes)
        data = self.hunk(h)
        if within + FRAME <= len(data):
            return data[within:within + FRAME]
        return (data[within:] + self.hunk(h + 1))[:FRAME]

    def data_track(self, number: int | None = None) -> Track:
        tracks = self.tracks
        if not tracks:
            raise ChdUnsupported("CHD has no CD track list (not a CD image)")
        if number is not None:
            for t in tracks:
                if t.number == number:
                    return t
            raise ChdError(f"no track {number}")
        for t in tracks:
            if t.is_data:
                return t
        raise ChdUnsupported("CHD has no data track")


def _inflate_or_lzma(kind: str, data: bytes, size: int, hunkbytes: int) -> bytes:
    if kind == "zlib":
        return _raw_inflate(data, size)
    if kind == "lzma":
        return _raw_lzma(data, size, hunkbytes)
    raise ChdUnsupported("CHD hunk uses FLAC (audio-style compression) for data")


def _raw_inflate(data: bytes, size: int) -> bytes:
    try:
        d = zlib.decompressobj(-15)
        out = d.decompress(data, size)
    except zlib.error as exc:
        raise ChdError(f"CHD deflate data damaged: {exc}") from None
    if len(out) < size:
        raise ChdError("CHD deflate data cut short")
    return out


def _lzma_dict_size(hunkbytes: int) -> int:
    # MAME: LzmaEncProps level 9 (64 MiB) shrunk to fit reduceSize = hunk bytes
    dict_size = 1 << 26
    for i in range(11, 31):
        if hunkbytes <= (2 << i):
            dict_size = min(dict_size, 2 << i)
            break
        if hunkbytes <= (3 << i):
            dict_size = min(dict_size, 3 << i)
            break
    return max(dict_size, 4096)


def _raw_lzma(data: bytes, size: int, hunkbytes: int) -> bytes:
    if lzma is None:
        raise ChdUnsupported("this Python has no lzma module (needed for cdlz / lzma CHD hunks)")
    filters = [{"id": lzma.FILTER_LZMA1, "dict_size": _lzma_dict_size(hunkbytes), "lc": 3, "lp": 0, "pb": 2}]
    try:
        d = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filters)
        out = d.decompress(data, size)
    except lzma.LZMAError as exc:
        raise ChdError(f"CHD LZMA data damaged: {exc}") from None
    if len(out) < size:
        raise ChdError("CHD LZMA data cut short")
    return out


class DvdReader:
    """2048-byte sectors of a DVD-type CHD (metadata "DVD "; PSP UMD images made with createdvd).
    Built from the format; NOT yet checked on a real PSP CHD (none on the owner's PC, 2026-11-22)."""

    def __init__(self, chd: Chd):
        if chd.hunkbytes % 2048:
            raise ChdUnsupported("DVD CHD with odd hunk size")
        self.chd = chd

    def sector(self, lba: int) -> bytes:
        off = lba * 2048
        if lba < 0 or off >= self.chd.logical:
            return b""
        h, within = divmod(off, self.chd.hunkbytes)
        return self.chd.hunk(h)[within:within + 2048]


class TrackReader:
    """2048-byte user-data sectors of one CD track (what ISO9660 / ra_progress._Disc wants)."""

    def __init__(self, chd: Chd, track: Track):
        if track.data_offset is None:
            raise ChdUnsupported(f"CD track type {track.kind} not readable")
        self.chd, self.track = chd, track

    def sector(self, lba: int) -> bytes:
        if lba < 0 or lba >= self.track.frames:
            return b""
        frame = self.chd.frame(self.track.start + lba)
        off = self.track.data_offset
        return frame[off:off + 2048]
