"""CHD v5 reader (cartshelf/chd.py) and CHD hashing for RetroAchievements (ra_progress.py).

Synthetic CHDs come from a small writer here that follows the format independently (map types,
Huffman tree, per-hunk crc16, CD codecs with stripped sync/ECC, CHT2 metadata). The real check
against chdman-made files (the owner's PS1 CHDs, made with chdman 0.270: cdlz / cdzl / cdfl) runs
only where those files exist."""
import binascii
import hashlib
import lzma
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from cartshelf import chd, ra_progress as ra  # noqa: E402
from test_ra_progress import make_iso, md5, psx_exe  # noqa: E402

REAL_PS1_CHDS = Path(__import__("os").environ.get("RETROSHELF_TEST_CHDS", "no-such-folder"))
FRAMES_PER_HUNK = 8
HUNK = FRAMES_PER_HUNK * chd.FRAME


# -- the reference (scalar, straight from ECMA-130's loops) ECC, to check the vectorised one --------

def ecc_reference(sec: bytearray) -> None:
    f = [((i << 1) ^ (0x11D if i & 0x80 else 0)) & 0xFF for i in range(256)]
    b = [0] * 256
    for i in range(256):
        b[i ^ f[i]] = i
    header = bytes(sec[12:16])
    if sec[15] == 2:
        sec[12:16] = b"\0\0\0\0"

    def run(major_count, minor_count, major_mult, minor_inc, out):
        size = major_count * minor_count
        for major in range(major_count):
            index = (major >> 1) * major_mult + (major & 1)
            a = x = 0
            for _ in range(minor_count):
                t = sec[12 + index]
                index += minor_inc
                if index >= size:
                    index -= size
                a ^= t
                x ^= t
                a = f[a]
            a = b[f[a] ^ x]
            sec[out + major] = a
            sec[out + major + major_count] = a ^ x
    run(86, 24, 2, 86, 2076)          # P
    run(52, 43, 86, 88, 2076 + 172)   # Q
    sec[12:16] = header


# -- a minimal CHD v5 writer --------------------------------------------------------------------

class BitWriter:
    def __init__(self):
        self.bits = []

    def write(self, value, n):
        for i in range(n - 1, -1, -1):
            self.bits.append((value >> i) & 1)

    def bytes(self):
        out = bytearray((len(self.bits) + 7) // 8)
        for i, bit in enumerate(self.bits):
            if bit:
                out[i >> 3] |= 0x80 >> (i & 7)
        return bytes(out)


def lzma_raw(data):
    return lzma.compress(data, format=lzma.FORMAT_RAW,
                         filters=[{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 16, "lc": 3, "lp": 0, "pb": 2}])


def deflate_raw(data):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return c.compress(data) + c.flush()


def cd_compress(tag, hunk: bytes, ecc_frames=()):
    """MAME chd_cd_compressor's layout: ECC flags, base length, base (sectors), subcode."""
    base, sub = bytearray(), bytearray()
    flags = bytearray((FRAMES_PER_HUNK + 7) // 8)
    for i in range(FRAMES_PER_HUNK):
        frame = bytearray(hunk[i * chd.FRAME:(i + 1) * chd.FRAME])
        sector = frame[:chd.SECTOR]
        if i in ecc_frames:
            flags[i // 8] |= 1 << (i % 8)
            sector[0:12] = b"\0" * 12
            sector[2076:2352] = b"\0" * 276
        base += sector
        sub += frame[chd.SECTOR:]
    if tag == b"cdlz":
        cbase = lzma_raw(bytes(base))
    elif tag == b"cdzl":
        cbase = deflate_raw(bytes(base))
    else:
        cbase = b"\x00" * 10            # "FLAC": never decoded by the reader
    return bytes(flags) + struct.pack(">H", len(cbase)) + cbase + deflate_raw(bytes(sub))


def write_chd(path: Path, hunks: list, codecs=(b"cdlz", b"cdzl", b"cdfl", b"\0\0\0\0"), meta=(),
              hunkbytes=HUNK, unitbytes=chd.FRAME, parent=False, version=5, damage=None):
    """hunks: list of (kind, payload) with kind "c0".."c3" (payload = (original, compressed)),
    "none" (payload original), "self" (payload = hunk number), "self0"."""
    body = bytearray()
    first = 124
    entries = []                         # (type, length, offset, crc) as stored after conversion
    bw = BitWriter()
    for _ in range(16):
        bw.write(4, 4)                   # every code 4 bits long: code value == compression type
    types = []
    last_self = 0
    for kind, payload in hunks:
        if kind.startswith("c"):
            original, comp = payload
            t = int(kind[1])
            entries.append((t, len(comp), first + len(body), binascii.crc_hqx(original, 0xFFFF)))
            body += comp
        elif kind == "none":
            t = 4
            entries.append((4, hunkbytes, first + len(body), binascii.crc_hqx(payload, 0xFFFF)))
            body += payload
        elif kind == "self":
            t = 5
            last_self = payload
            entries.append((5, 0, payload, 0))
        elif kind == "self0":
            t = 9
            entries.append((5, 0, last_self, 0))
        types.append(t)
    for t in types:
        bw.write(t, 4)
    lengthbits, selfbits = 24, 16
    for (t, length, off, crc), raw_t in zip(entries, types):
        if raw_t <= 3:
            bw.write(length, lengthbits)
            bw.write(crc, 16)
        elif raw_t == 4:
            bw.write(crc, 16)
        elif raw_t == 5:
            bw.write(off, selfbits)
    mapdata = bw.bytes()
    rawmap = b"".join(bytes([t]) + length.to_bytes(3, "big") + off.to_bytes(6, "big") + struct.pack(">H", crc)
                      for t, length, off, crc in entries)
    mapoffset = first + len(body)
    maphead = (struct.pack(">I", len(mapdata)) + first.to_bytes(6, "big") +
               struct.pack(">H", binascii.crc_hqx(rawmap, 0xFFFF)) + bytes([lengthbits, selfbits, 0, 0]))
    metaoffset = mapoffset + 16 + len(mapdata)
    metablob = bytearray()
    for i, (tag, data) in enumerate(meta):
        nxt = metaoffset + len(metablob) + 16 + len(data) if i < len(meta) - 1 else 0
        metablob += tag + b"\x00" + len(data).to_bytes(3, "big") + struct.pack(">Q", nxt) + data
    head = bytearray(124)
    head[0:8] = b"MComprHD"
    struct.pack_into(">II", head, 8, 124, version)
    for i, c in enumerate(codecs):
        head[16 + 4 * i:20 + 4 * i] = c
    struct.pack_into(">QQQII", head, 32, len(hunks) * hunkbytes, mapoffset, metaoffset if meta else 0,
                     hunkbytes, unitbytes)
    if parent:
        head[104:124] = b"\x01" * 20
    blob = bytearray(bytes(head) + bytes(body) + maphead + mapdata + bytes(metablob))
    if damage is not None:
        blob[damage] ^= 0xFF
    path.write_bytes(bytes(blob))
    return path


def cht2(track, kind, frames):
    return (b"CHT2", f"TRACK:{track} TYPE:{kind} SUBTYPE:NONE FRAMES:{frames} PREGAP:0 PGTYPE:MODE1 "
                     f"PGSUB:RW POSTGAP:0".encode() + b"\0")


def raw_mode2_sectors(iso: bytes, with_ecc=True) -> list:
    out = []
    for i in range(len(iso) // 2048):
        s = bytearray(2352)
        s[0:12] = chd.SYNC
        s[12:15] = bytes([0, 2, i & 0xFF])
        s[15] = 2
        s[24:24 + 2048] = iso[i * 2048:(i + 1) * 2048]
        if with_ecc:
            ecc_reference(s)
        out.append(bytes(s))
    return out


def cd_hunks(sectors: list, plan=None) -> list:
    """Pack 2352-byte sectors into 8-frame hunks (96-byte subcode = a pattern), codec per `plan`."""
    frames = [s + bytes([(i * 3) & 0xFF]) * 96 for i, s in enumerate(sectors)]
    while len(frames) % FRAMES_PER_HUNK:
        frames.append(bytes(chd.FRAME))
    hunks = []
    for h in range(len(frames) // FRAMES_PER_HUNK):
        original = b"".join(frames[h * 8:(h + 1) * 8])
        kind = (plan or {}).get(h, "c0" if h % 2 == 0 else "c1")
        if kind == "none":
            hunks.append(("none", original))
        else:
            tag = (b"cdlz", b"cdzl", b"cdfl")[int(kind[1])]
            ecc = tuple(i for i in range(8) if original[i * chd.FRAME:i * chd.FRAME + 12] == chd.SYNC)
            hunks.append((kind, (original, cd_compress(tag, original, ecc))))
    return hunks


class ChdBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def ps1(self):
        code = bytes((i * 13) & 0xFF for i in range(30000))
        iso = make_iso({"SYSTEM.CNF;1": b"BOOT = cdrom:\\SLUS_999.99;1\r\n", "SLUS_999.99;1": psx_exe(code)})
        return iso, md5(b"SLUS_999.99", psx_exe(code))


class Ecc(unittest.TestCase):
    def test_vectorised_ecc_matches_the_reference(self):
        for mode in (1, 2):
            for seed in range(4):
                s = bytearray(((i * (seed + 7)) ^ (i >> 3)) & 0xFF for i in range(2352))
                s[0:12] = chd.SYNC
                s[15] = mode
                a, b = bytearray(s), bytearray(s)
                chd.ecc_generate(a)
                ecc_reference(b)
                self.assertEqual(a, b, (mode, seed))
                self.assertEqual(a[:2076], s[:2076])     # only the ECC bytes change


class Reader(ChdBase):
    def test_map_types_codecs_and_tracks(self):
        iso, _ = self.ps1()
        sectors = raw_mode2_sectors(iso)
        hunks = cd_hunks(sectors, plan={1: "none"})
        n_data = len(hunks)
        hunks += [("self", 0), ("self0", None)]           # two copies of hunk 0 as an "audio" track
        frames = len(sectors)
        padded = frames + (-frames % 4)
        path = write_chd(self.dir / "g.chd", hunks,
                         meta=[cht2(1, "MODE2_RAW", frames), cht2(2, "AUDIO", 2 * HUNK // chd.FRAME + (n_data * 8 - padded))])
        with chd.Chd(path) as c:
            self.assertEqual([t.number for t in c.tracks], [1, 2])
            self.assertEqual(c.tracks[1].start, padded)
            t1 = c.data_track()
            self.assertEqual((t1.number, t1.kind, t1.frames, t1.data_offset), (1, "MODE2_RAW", frames, 24))
            r = chd.TrackReader(c, t1)
            for lba in range(frames):
                self.assertEqual(r.sector(lba), iso[lba * 2048:(lba + 1) * 2048], lba)
            self.assertEqual(r.sector(frames), b"")
            self.assertEqual(c.hunk(n_data), c.hunk(0))      # SELF
            self.assertEqual(c.hunk(n_data + 1), c.hunk(0))  # SELF_0 (last self again)
            self.assertEqual(c.hunk(0)[:12], chd.SYNC)       # sync + ECC rebuilt, crc16 checked

    def test_damage_and_unsupported_are_told_apart(self):
        iso, _ = self.ps1()
        hunks = cd_hunks(raw_mode2_sectors(iso))
        meta = [cht2(1, "MODE2_RAW", len(iso) // 2048)]
        good = write_chd(self.dir / "ok.chd", hunks, meta=meta)
        size = good.stat().st_size
        bad = write_chd(self.dir / "bad.chd", hunks, meta=meta, damage=200)        # inside hunk 0's data
        with chd.Chd(bad) as c, self.assertRaises(chd.ChdError):
            c.hunk(0)
        badmap = write_chd(self.dir / "badmap.chd", hunks, meta=meta, damage=size - 16 - len(meta[0][1]) - 3)
        with self.assertRaises(chd.ChdError):
            chd.Chd(badmap)
        with self.assertRaises(chd.ChdUnsupported):
            chd.Chd(write_chd(self.dir / "parent.chd", hunks, meta=meta, parent=True))
        with self.assertRaises(chd.ChdUnsupported):
            chd.Chd(write_chd(self.dir / "v4.chd", hunks, meta=meta, version=4))
        (self.dir / "junk.chd").write_bytes(b"x" * 200)
        with self.assertRaises(chd.ChdError):
            chd.Chd(self.dir / "junk.chd")
        (self.dir / "short.chd").write_bytes(good.read_bytes()[:150])
        with self.assertRaises(chd.ChdError):
            chd.Chd(self.dir / "short.chd")
        flac = cd_hunks(raw_mode2_sectors(iso), plan={0: "c2"})
        with chd.Chd(write_chd(self.dir / "flac.chd", flac, meta=meta)) as c, self.assertRaises(chd.ChdUnsupported):
            c.hunk(0)

    def test_rle_runs_in_the_type_stream(self):
        """Type stream with RLE_SMALL / RLE_LARGE repeats, as chdman writes for long same-codec runs."""
        original = bytes(HUNK)
        comp = cd_compress(b"cdzl", original)
        bw = BitWriter()
        for _ in range(16):
            bw.write(4, 4)
        bw.write(1, 4)                                   # hunk 0: codec 1
        bw.write(chd.RLE_SMALL, 4)
        bw.write(1, 4)                                   # 2 + 1 = 3 more
        bw.write(chd.RLE_LARGE, 4)
        bw.write(1, 4)
        bw.write(2, 4)                                   # 2 + 16 + 16 + 2 = 36 more
        total = 1 + (1 + 3) + (1 + 36)                 # each RLE symbol is a hunk itself plus its repeats
        for _ in range(total):
            bw.write(len(comp), 24)
            bw.write(binascii.crc_hqx(original, 0xFFFF), 16)
        mapdata = bw.bytes()
        rawmap = b"".join(bytes([1]) + len(comp).to_bytes(3, "big") + (124 + i * len(comp)).to_bytes(6, "big") +
                          struct.pack(">H", binascii.crc_hqx(original, 0xFFFF)) for i in range(total))
        body = comp * total
        mapoffset = 124 + len(body)
        maphead = (struct.pack(">I", len(mapdata)) + (124).to_bytes(6, "big") +
                   struct.pack(">H", binascii.crc_hqx(rawmap, 0xFFFF)) + bytes([24, 16, 0, 0]))
        head = bytearray(124)
        head[0:8] = b"MComprHD"
        struct.pack_into(">II", head, 8, 124, 5)
        head[16:24] = b"cdlzcdzl"
        struct.pack_into(">QQQII", head, 32, total * HUNK, mapoffset, 0, HUNK, chd.FRAME)
        path = self.dir / "rle.chd"
        path.write_bytes(bytes(head) + body + maphead + mapdata)
        with chd.Chd(path) as c:
            self.assertEqual(c.hunkcount, total)
            self.assertEqual(set(c.kind), {1})
            self.assertEqual(c.hunk(total - 1), original)

    def test_pause_is_called_while_reading_a_big_map(self):
        calls = []
        original = bytes(HUNK)
        hunks = [("none", original)] + [("self", 0)] * 9000
        path = write_chd(self.dir / "big.chd", hunks)
        with chd.Chd(path, pause=lambda: calls.append(1)) as c:
            self.assertEqual(c.hunkcount, 9001)
        self.assertGreaterEqual(len(calls), 4)


class Hashing(ChdBase):
    def test_ps1_chd_hash_equals_the_iso_hash(self):
        iso, want = self.ps1()
        path = write_chd(self.dir / "g.chd", cd_hunks(raw_mode2_sectors(iso)),
                         meta=[cht2(1, "MODE2_RAW", len(iso) // 2048)])
        self.assertEqual(ra.rom_hash(path, "psx"), want)
        iso_path = self.dir / "g.iso"
        iso_path.write_bytes(iso)
        self.assertEqual(ra.rom_hash(iso_path, "psx"), want)
        m3u = self.dir / "g.m3u"
        m3u.write_text("g.chd\n", encoding="utf-8")
        self.assertEqual(ra.rom_hash(m3u, "psx"), want)

    def test_mode1_cooked_track(self):
        iso, want = self.ps1()
        sectors = [iso[i * 2048:(i + 1) * 2048] + bytes(304) for i in range(len(iso) // 2048)]   # 2048 data + pad
        path = write_chd(self.dir / "c.chd", cd_hunks(sectors), meta=[cht2(1, "MODE1", len(sectors))])
        self.assertEqual(ra.rom_hash(path, "psx"), want)

    def test_psp_dvd_chd(self):
        sfo, eboot = b"\x00PSF" + b"\x01" * 300, b"~PSP" + bytes(range(256)) * 40
        iso = make_iso({"PSP_GAME\\PARAM.SFO;1": sfo, "PSP_GAME\\SYSDIR\\EBOOT.BIN;1": eboot})
        hb = 2048 * 2
        iso += bytes(-len(iso) % hb)
        hunks = []
        for h in range(len(iso) // hb):
            part = iso[h * hb:(h + 1) * hb]
            hunks.append(("c0", (part, deflate_raw(part))) if h % 2 else ("c1", (part, lzma_raw(part))))
        path = write_chd(self.dir / "p.chd", hunks, codecs=(b"zlib", b"lzma", b"\0\0\0\0", b"\0\0\0\0"),
                         meta=[(b"DVD ", b"")], hunkbytes=hb, unitbytes=2048)
        self.assertEqual(ra.rom_hash(path, "psp"), md5(sfo, eboot))
        zstd = write_chd(self.dir / "z.chd", hunks, codecs=(b"zstd", b"zstd", b"\0\0\0\0", b"\0\0\0\0"),
                         meta=[(b"DVD ", b"")], hunkbytes=hb, unitbytes=2048)
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(zstd, "psp")

    def test_ps2_dvd_chd_and_sega_cd_chd(self):
        elf = b"\x7fELF" + bytes((i * 3) & 0xFF for i in range(9000))
        iso = make_iso({"SYSTEM.CNF;1": b"BOOT2 = cdrom0:\\SLES_500.00;1\r\n", "SLES_500.00;1": elf})
        hb = 2048 * 2
        iso += bytes(-len(iso) % hb)
        hunks = [("c0", (iso[h * hb:(h + 1) * hb], deflate_raw(iso[h * hb:(h + 1) * hb])))
                 for h in range(len(iso) // hb)]
        path = write_chd(self.dir / "ps2.chd", hunks, codecs=(b"zlib", b"\0\0\0\0", b"\0\0\0\0", b"\0\0\0\0"),
                         meta=[(b"DVD ", b"")], hunkbytes=hb, unitbytes=2048)
        self.assertEqual(ra.rom_hash(path, "ps2"), md5(b"SLES_500.00", elf))
        sega = bytearray(make_iso({"A.TXT;1": b"a"}))
        sega[0:16] = b"SEGADISCSYSTEM  "
        sega[16:512] = b"\x5a" * 496
        sectors = [bytes(sega[i * 2048:(i + 1) * 2048]) + bytes(304) for i in range(len(sega) // 2048)]
        path = write_chd(self.dir / "scd.chd", cd_hunks(sectors), meta=[cht2(1, "MODE1", len(sectors))])
        self.assertEqual(ra.rom_hash(path, "segacd"), md5(bytes(sega[:512])))

    def test_pc_engine_cd_chd_reads_the_first_data_track(self):
        from test_ra_progress import pce_track
        track, want = pce_track(title=b"CHD TITLE", first=3, count=2, sectors=8)
        audio = [b"\x09" * 2352] * 16
        data = [track[i * 2048:(i + 1) * 2048] + bytes(304) for i in range(len(track) // 2048)]
        path = write_chd(self.dir / "pce.chd", cd_hunks(audio + data),
                         meta=[cht2(1, "AUDIO", 16), cht2(2, "MODE1", len(data))])
        self.assertEqual(ra.rom_hash(path, "pcenginecd"), want)

    def test_damaged_chd_is_an_error_not_unsupported(self):
        iso, _ = self.ps1()
        hunks = cd_hunks(raw_mode2_sectors(iso))
        meta = [cht2(1, "MODE2_RAW", len(iso) // 2048)]
        with chd.Chd(write_chd(self.dir / "ok.chd", hunks, meta=meta)) as c:
            where = c.offset[16 // 8] + 20                  # inside the hunk holding sector 16 (the PVD)
        path = write_chd(self.dir / "d.chd", hunks, meta=meta, damage=where)
        with self.assertRaises(ValueError):
            ra.rom_hash(path, "psx")
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(write_chd(self.dir / "na.chd", cd_hunks(raw_mode2_sectors(iso))), "psx")   # no track list

    def test_no_lzma_module_means_unsupported_not_a_crash(self):
        iso, _ = self.ps1()
        path = write_chd(self.dir / "g.chd", cd_hunks(raw_mode2_sectors(iso), plan={h: "c0" for h in range(99)}),
                         meta=[cht2(1, "MODE2_RAW", len(iso) // 2048)])
        saved = chd.lzma
        chd.lzma = None
        try:
            with self.assertRaises(ra.Unsupported):
                ra.rom_hash(path, "psx")
        finally:
            chd.lzma = saved

    @unittest.skipUnless(REAL_PS1_CHDS.is_dir() and any(REAL_PS1_CHDS.glob("*.chd")),
                         "no chdman-made PS1 CHDs on this machine")
    def test_real_chdman_files(self):
        """Every hunk read is crc16-checked, so this proves the reader against real chdman output."""
        names = []
        real = ra._psx_boot_name
        ra._psx_boot_name = lambda cnf: names.append(real(cnf)) or names[-1]
        try:
            for path in sorted(REAL_PS1_CHDS.glob("*.chd"))[:3]:
                h = ra.rom_hash(path, "psx")
                self.assertRegex(h, r"^[0-9a-f]{32}$")
        finally:
            ra._psx_boot_name = real
        for n in names:
            self.assertRegex(n or "", r"(?i)^([A-Z0-9_]+\\)?[A-Z]{4}_\d{3}\.\d{2}$")


if __name__ == "__main__":
    unittest.main()
