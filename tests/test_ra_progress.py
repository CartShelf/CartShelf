"""RetroAchievements data layer (ra_progress.py): fake API, fake ROM files, no real key ever.

Expected hashes are worked out here with plain hashlib from the rcheevos rules, so a test failing
means ra_progress strays from those rules (or the rules were copied wrong in both places: the rules
are listed in ra_progress's docstring with where they came from)."""
import hashlib
import json
import logging
import struct
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import ra_progress as ra  # noqa: E402

KEY = "FAKEKEY0123456789abcdefFAKEKEY00"   # a made-up key: tests check it never leaks


def md5(*parts) -> str:
    h = hashlib.md5()
    for p in parts:
        h.update(p)
    return h.hexdigest()


# -- a tiny ISO9660 writer (just what rcheevos' reader walks) -----------------------

def _dirrec(name: bytes, lba: int, size: int, is_dir: bool) -> bytes:
    rec = bytearray(33 + len(name) + (1 - len(name) % 2))   # padded to an even length
    struct.pack_into("<I", rec, 2, lba)
    struct.pack_into(">I", rec, 6, lba)
    struct.pack_into("<I", rec, 10, size)
    struct.pack_into(">I", rec, 14, size)
    rec[25] = 2 if is_dir else 0
    rec[32] = len(name)
    rec[33:33 + len(name)] = name
    rec[0] = len(rec)
    return bytes(rec)


def make_iso(files: dict) -> bytes:
    """files: {"DIR\\NAME;1": bytes} (one directory level is enough here)."""
    sectors = {}
    next_lba = [20]

    def alloc(data: bytes) -> int:
        lba = next_lba[0]
        n = max(1, (len(data) + 2047) // 2048)
        for i in range(n):
            sectors[lba + i] = data[i * 2048:(i + 1) * 2048].ljust(2048, b"\0")
        next_lba[0] += n
        return lba

    tree = {}
    for path, data in files.items():
        parts = path.split("\\")
        node = tree
        for d in parts[:-1]:
            node = node.setdefault(d, {})
        node[parts[-1]] = data

    def write_dir(node) -> tuple:
        recs = b"".join([_dirrec(b"\0", 0, 2048, True), _dirrec(b"\1", 0, 2048, True)])
        for name, val in node.items():
            if isinstance(val, dict):
                lba, size = write_dir(val)
                recs += _dirrec(name.encode(), lba, size, True)
            else:
                recs += _dirrec(name.encode(), alloc(val), len(val), False)
        return alloc(recs.ljust(2048, b"\0")), 2048

    root_lba, root_size = write_dir(tree)
    pvd = bytearray(2048)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    struct.pack_into("<H", pvd, 128, 2048)
    pvd[156:156 + 34] = _dirrec(b"\0", root_lba, root_size, True)[:34]
    sectors[16] = bytes(pvd)
    out = bytearray(2048 * next_lba[0])
    for lba, data in sectors.items():
        out[lba * 2048:(lba + 1) * 2048] = data
    return bytes(out)


def to_raw_mode2(iso: bytes) -> bytes:
    """2048-byte sectors -> raw 2352-byte MODE2 sectors (sync, header, 8-byte subheader, data, EDC)."""
    out = bytearray()
    for i in range(len(iso) // 2048):
        sector = bytearray(2352)
        sector[0:12] = ra.SYNC
        sector[15] = 2
        sector[24:24 + 2048] = iso[i * 2048:(i + 1) * 2048]
        out += sector
    return bytes(out)


def to_raw_mode1(iso: bytes) -> bytes:
    out = bytearray()
    for i in range(len(iso) // 2048):
        sector = bytearray(2352)
        sector[0:12] = ra.SYNC
        sector[15] = 1
        sector[16:16 + 2048] = iso[i * 2048:(i + 1) * 2048]
        out += sector
    return bytes(out)


def psx_exe(code: bytes) -> bytes:
    head = bytearray(2048)
    head[0:8] = b"PS-X EXE"
    struct.pack_into("<I", head, 28, len(code))
    return bytes(head) + code


def gc_disc(sections: list, apploader=(0x1000, 0x80), dol_at=0x40000, size=0x60000) -> tuple:
    """A minimal GameCube disc: magic, apploader sizes, a DOL with `sections` [(offset, bytes)]. Returns
    (image, the rcheevos hash computed straight from the rule)."""
    img = bytearray(size)
    for i in range(len(img) // 4096):
        img[i * 4096] = i & 0xFF                                 # every 4 KiB differs a little
    img[0:6] = b"GALE01"
    img[0x1C:0x20] = bytes([0xC2, 0x33, 0x9F, 0x3D])
    struct.pack_into(">I", img, 0x420, dol_at)
    struct.pack_into(">II", img, 0x2454, *apploader)
    table = bytearray(0xD8)
    for ix, (off, data) in enumerate(sections):
        if data is None:
            continue
        struct.pack_into(">I", table, ix * 4, off)
        struct.pack_into(">I", table, 0x90 + ix * 4, len(data))
        img[off:off + len(data)] = data
    img[dol_at:dol_at + 0xD8] = table
    header = 0x2440 + 0x20 + apploader[0] + apploader[1]
    want = md5(bytes(img[:min(header, 1 << 20)]), *[d for _, d in sections if d])
    return bytes(img), want


def to_ciso(img: bytes, block=0x8000) -> bytes:
    """Dolphin's CISO: "CISO", block size, a block map; all-zero blocks left out."""
    head = bytearray(0x8000)
    head[0:4] = b"CISO"
    struct.pack_into("<I", head, 4, block)
    body = bytearray()
    for i in range(0, len(img), block):
        part = img[i:i + block].ljust(block, b"\0")
        if any(part):
            head[8 + i // block] = 1
            body += part
    return bytes(head) + bytes(body)


def sega_iso(magic=b"SEGADISCSYSTEM  ") -> bytes:
    iso = bytearray(make_iso({"ABS.TXT;1": b"x"}))
    iso[0:16] = magic
    iso[16:512] = bytes((i * 7) & 0xFF for i in range(496))
    return bytes(iso)


def pce_track(title=b"MY GAME TITLE", first=4, count=3, sectors=10) -> tuple:
    """A PC Engine CD data track (2048-byte sectors) and its rcheevos hash."""
    data = bytearray(2048 * sectors)
    for i in range(sectors):
        data[i * 2048:(i + 1) * 2048] = bytes([(i * 11 + 1) & 0xFF]) * 2048
    head = bytearray(2048)
    head[0:3] = first.to_bytes(3, "big")
    head[3] = count
    head[32:32 + 23] = b"PC Engine CD-ROM SYSTEM"
    head[106:128] = title.ljust(22, b" ")
    data[2048:4096] = head
    want = md5(bytes(head[106:128]), *[bytes(data[(first + i) * 2048:(first + i + 1) * 2048]) for i in range(count)])
    return bytes(data), want


def dc_track(base=45000, exe=b"\x55" * 5000, boot=b"1ST_READ.BIN", exe_lba=None) -> tuple:
    """GD-ROM track 3 (2048-byte sectors, ISO9660 with disc-absolute LBAs) + the rcheevos hash."""
    iso = bytearray(make_iso({boot.decode() + ";1": exe}))
    ip = bytearray(b"SEGA SEGAKATANA " + bytes(240))
    ip[96:96 + 16] = boot.ljust(16, b" ")
    iso[0:256] = ip
    # make_iso wrote track-relative LBAs: shift every directory record by `base`
    pvd = 16 * 2048
    root = struct.unpack_from("<I", iso, pvd + 156 + 2)[0]
    struct.pack_into("<I", iso, pvd + 156 + 2, root + base)
    pos = root * 2048
    while iso[pos]:
        lba = struct.unpack_from("<I", iso, pos + 2)[0]
        name = bytes(iso[pos + 33:pos + 33 + iso[pos + 32]])
        if name.startswith(boot):
            struct.pack_into("<I", iso, pos + 2, (exe_lba if exe_lba is not None else lba + base))
        else:
            struct.pack_into("<I", iso, pos + 2, lba + base)
        pos += iso[pos]
    return bytes(iso), md5(bytes(ip), exe)


# -- fake network -------------------------------------------------------------------

class FakeRA:
    """Answers like the documented API. `users` = valid user names; one key works."""

    def __init__(self, progress=None, lists=None, camel=False):
        self.progress = progress or []
        self.lists = lists or {}
        self.camel = camel
        self.calls = []
        self.offline = False
        self.status_override = None
        self.details = {}           # GetGameInfoAndUserProgress answers by game id

    def __call__(self, url):
        if self.offline:
            raise ra.RAError("RetroAchievements unreachable (timeout)")
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        endpoint = parts.path.rsplit("/", 1)[-1][4:-4]
        self.calls.append((endpoint, q))
        if self.status_override:
            return self.status_override
        if q.get("y") != KEY:
            return 401, b'{"message":"Unauthenticated."}', {}
        if endpoint == "GetUserProfile":
            if q.get("u", "").lower() != "player1":
                return 200, b"{}", {}
            return 200, json.dumps({"User": "Player1", "TotalPoints": 1234}).encode(), {}
        if endpoint == "GetUserCompletionProgress":
            c, o = int(q.get("c", 100)), int(q.get("o", 0))
            page = self.progress[o:o + c]
            if self.camel:
                page = [{k[0].lower() + k[1:].replace("ID", "Id"): v for k, v in r.items()} for r in page]
                return 200, json.dumps({"count": len(page), "total": len(self.progress), "results": page}).encode(), {}
            return 200, json.dumps({"Count": len(page), "Total": len(self.progress), "Results": page}).encode(), {}
        if endpoint == "GetGameList":
            assert q.get("f") == "1" and q.get("h") == "1"
            return 200, json.dumps(self.lists.get(int(q["i"]), [])).encode(), {}
        if endpoint == "GetGameInfoAndUserProgress" and int(q.get("g", 0)) in self.details:
            return 200, json.dumps(self.details[int(q["g"])]).encode(), {}
        return 404, b"", {}


def prog(gid, earned, total, kind="", hc=0, title="Game"):
    return {"GameID": gid, "Title": title, "ConsoleID": 7, "MaxPossible": total, "NumAwarded": earned,
            "NumAwardedHardcore": hc, "HighestAwardKind": kind}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        ra.activate(None)

    def tearDown(self):
        ra.activate(None)
        self.tmp.cleanup()

    def write(self, name, data: bytes) -> Path:
        p = self.dir / "roms" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p


# -- hashing ------------------------------------------------------------------------

class HashRules(Base):
    def test_whole_file_systems(self):
        data = bytes(range(256)) * 300
        for sid in ("gb", "gbc", "gba", "megadrive", "mastersystem", "c64"):
            self.assertEqual(ra.rom_hash(self.write(f"{sid}.bin", data), sid), md5(data), sid)

    def test_nes_header_skipped_only_with_magic(self):
        body = b"\x11" * 40960
        self.assertEqual(ra.rom_hash(self.write("a.nes", b"NES\x1a" + b"\0" * 12 + body), "nes"), md5(body))
        self.assertEqual(ra.rom_hash(self.write("b.fds", b"FDS\x1a" + b"\0" * 12 + body), "nes"), md5(body))
        self.assertEqual(ra.rom_hash(self.write("c.nes", body), "nes"), md5(body))

    def test_snes_512_header_by_size(self):
        body = b"\x22" * 8192 * 4
        self.assertEqual(ra.rom_hash(self.write("a.sfc", b"\xff" * 512 + body), "snes"), md5(body))
        self.assertEqual(ra.rom_hash(self.write("b.sfc", body), "snes"), md5(body))
        odd = body + b"\x01" * 100            # % 8192 == 100: no skip
        self.assertEqual(ra.rom_hash(self.write("c.sfc", odd), "snes"), md5(odd))

    def test_pce_bit_test_header(self):
        body = b"\x33" * 131072
        self.assertEqual(ra.rom_hash(self.write("a.pce", b"\0" * 512 + body), "pcengine"), md5(body))
        self.assertEqual(ra.rom_hash(self.write("b.pce", body), "pcengine"), md5(body))

    def test_n64_byte_orders_give_the_z64_hash(self):
        z64 = b"\x80\x37\x12\x40" + bytes(range(256)) * 1024 + b"\x00\x00\x00\x0f"
        v64 = bytearray(z64)
        v64[0::2], v64[1::2] = z64[1::2], z64[0::2]
        n64 = bytearray(len(z64))
        for i in range(0, len(z64), 4):
            n64[i:i + 4] = z64[i:i + 4][::-1]
        want = md5(z64)
        self.assertEqual(bytes(v64[:1]), b"\x37")
        self.assertEqual(bytes(n64[:1]), b"\x40")
        self.assertEqual(ra.rom_hash(self.write("a.z64", z64), "n64"), want)
        self.assertEqual(ra.rom_hash(self.write("a.v64", bytes(v64)), "n64"), want)
        self.assertEqual(ra.rom_hash(self.write("a.n64", bytes(n64)), "n64"), want)
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(self.write("junk.z64", b"\x12" * 64), "n64")

    def test_n64_swaps_across_chunk_borders(self):
        v64 = bytes([0x37, 0x80]) + bytes((i * 7) & 255 for i in range(ra.CHUNK * 2 + 38))
        z = bytearray(len(v64))
        z[0::2], z[1::2] = v64[1::2], v64[0::2]
        self.assertEqual(ra.rom_hash(self.write("b.v64", v64), "n64"), md5(bytes(z)))

    def _nds(self, supercard=False):
        rom = bytearray(0x8000)
        struct.pack_into("<I", rom, 0x20, 0x4000)
        struct.pack_into("<I", rom, 0x2C, 0x800)
        struct.pack_into("<I", rom, 0x30, 0x5000)
        struct.pack_into("<I", rom, 0x3C, 0x400)
        struct.pack_into("<I", rom, 0x68, 0x7F00)        # icon runs past the end: zero padded
        rom[0:12] = b"FAKEGAMENAME"
        rom[0x4000:0x4800] = b"\x09" * 0x800
        rom[0x5000:0x5400] = b"\x07" * 0x400
        rom[0x7F00:0x8000] = b"\x0c" * 0x100
        want = md5(bytes(rom[:0x160]), b"\x09" * 0x800, b"\x07" * 0x400, b"\x0c" * 0x100 + b"\0" * 0x900)
        if supercard:
            pre = bytearray(512)
            pre[0:4] = b"\x2e\x00\x00\xea"
            pre[0xB0:0xB4] = b"\x44\x46\x96\x00"
            rom = pre + rom
        return bytes(rom), want

    def test_nds_layout(self):
        rom, want = self._nds()
        self.assertEqual(ra.rom_hash(self.write("a.nds", rom), "nds"), want)

    def test_nds_supercard_skip(self):
        rom, want = self._nds(supercard=True)
        self.assertEqual(ra.rom_hash(self.write("b.nds", rom), "nds"), want)

    def test_zip_uses_the_biggest_inner_file(self):
        body = b"\x44" * 4096
        z = self.dir / "roms" / "g.zip"
        z.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
            f.writestr("readme.txt", b"hi")
            f.writestr("game.nes", b"NES\x1a" + b"\0" * 12 + body)
        self.assertEqual(ra.rom_hash(z, "nes"), md5(body))
        rom, want = self._nds()
        z2 = self.dir / "roms" / "d.zip"
        with zipfile.ZipFile(z2, "w", zipfile.ZIP_DEFLATED) as f:
            f.writestr("game.nds", rom)
        self.assertEqual(ra.rom_hash(z2, "nds"), want)

    def test_psx_iso_bin_cue_and_m3u_agree(self):
        code = b"\x55" * 5000
        cnf = b"BOOT = cdrom:\\SLUS_123.45;1\r\nTCB = 4\r\n"
        iso = make_iso({"SYSTEM.CNF;1": cnf, "SLUS_123.45;1": psx_exe(code) + b"\xee" * 3000})
        want = md5(b"SLUS_123.45", psx_exe(code))          # PS-X EXE size: code + 2048, not the dir size
        self.assertEqual(ra.rom_hash(self.write("g.iso", iso), "psx"), want)
        raw = to_raw_mode2(iso)
        self.write("g.bin", raw)
        cue = self.write("g.cue", b'FILE "g.bin" BINARY\r\n  TRACK 01 MODE2/2352\r\n    INDEX 01 00:00:00\r\n')
        self.assertEqual(ra.rom_hash(cue, "psx"), want)
        self.assertEqual(ra.rom_hash(self.dir / "roms" / "g.bin", "psx"), want)   # raw, no cue: sync detected
        m3u = self.write("g.m3u", b"# disc list\r\n\r\ng.cue\r\ng2.cue\r\n")
        self.assertEqual(ra.rom_hash(m3u, "psx"), want)

    def test_psx_falls_back_to_psx_exe(self):
        code = b"\x66" * 100
        iso = make_iso({"PSX.EXE;1": psx_exe(code)})
        self.assertEqual(ra.rom_hash(self.write("h.iso", iso), "psx"), md5(b"PSX.EXE", psx_exe(code)))

    def test_psx_boot_name_parsing(self):
        self.assertEqual(ra._psx_boot_name(b"BOOT=cdrom:\\\\SCES_000.01;1\n"), "SCES_000.01")
        self.assertEqual(ra._psx_boot_name(b"BOOTX\nBOOT = SLPS_001.02\n"), "SLPS_001.02")
        self.assertIsNone(ra._psx_boot_name(b"TCB=4\n"))

    def test_psp_iso_and_pbp(self):
        sfo, eboot = b"\x00PSF" + b"\x01" * 300, b"~PSP" + b"\x02" * 9000
        iso = make_iso({"PSP_GAME\\PARAM.SFO;1": sfo, "PSP_GAME\\SYSDIR\\EBOOT.BIN;1": eboot})
        self.assertEqual(ra.rom_hash(self.write("p.iso", iso), "psp"), md5(sfo, eboot))
        pbp = b"\x00PBP" + b"\x03" * 1000
        self.assertEqual(ra.rom_hash(self.write("p.pbp", pbp), "psp"), md5(pbp))
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(self.write("q.iso", make_iso({"OTHER.BIN;1": b"x"})), "psp")

    def test_game_gear_is_the_whole_file(self):
        data = bytes(range(256)) * 520
        self.assertEqual(ra.rom_hash(self.write("g.gg", data), "gamegear"), md5(data))
        self.assertEqual(ra.console_for("gamegear", Path("g.gg")), 15)

    def test_sega_cd_first_512_bytes_after_the_magic(self):
        iso = sega_iso()
        want = md5(iso[:512])
        self.assertEqual(ra.rom_hash(self.write("s.iso", iso), "segacd"), want)
        self.write("s.bin", bytes(to_raw_mode1(iso)))
        cue = self.write("s.cue", b'FILE "s.bin" BINARY\r\n  TRACK 01 MODE1/2352\r\n    INDEX 01 00:00:00\r\n'
                                  b'  TRACK 02 AUDIO\r\n')
        self.assertEqual(ra.rom_hash(cue, "segacd"), want)
        self.assertEqual(ra.rom_hash(self.write("t.iso", sega_iso(b"SEGA SEGASATURN ")), "segacd"),
                         md5(sega_iso(b"SEGA SEGASATURN ")[:512]))
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(self.write("u.iso", sega_iso(b"NOT A SEGA DISC.")), "segacd")
        self.assertEqual(ra.console_for("segacd", Path("s.cue")), 9)

    def test_ps2_boot2_name_and_file(self):
        elf = b"\x7fELF" + bytes((i * 5) & 0xFF for i in range(7000))
        cnf = b"BOOT2 = cdrom0:\\SLUS_200.00;1\r\nVER = 1.00\r\nVMODE = NTSC\r\n"
        iso = make_iso({"SYSTEM.CNF;1": cnf, "SLUS_200.00;1": elf})
        want = md5(b"SLUS_200.00", elf)                         # the whole file: no PS-X EXE size fix-up
        self.assertEqual(ra.rom_hash(self.write("p2.iso", iso), "ps2"), want)
        self.assertEqual(ra._psx_boot_name(cnf, b"BOOT2", b"cdrom0:"), "SLUS_200.00")
        self.assertIsNone(ra._psx_boot_name(b"BOOT = cdrom:\\X;1\n", b"BOOT2", b"cdrom0:"))
        ps1 = make_iso({"SYSTEM.CNF;1": b"BOOT = cdrom:\\SLUS_1.00;1\r\n", "SLUS_1.00;1": psx_exe(b"x")})
        with self.assertRaises(ra.Unsupported):                 # a PS1 disc in the PS2 folder: no guess
            ra.rom_hash(self.write("p1.iso", ps1), "ps2")

    def test_ps2_blank_system_cnf_is_damage(self):
        iso = make_iso({"SYSTEM.CNF;1": bytes(57), "SLUS_200.00;1": b"x"})
        with self.assertRaises(ValueError):
            ra.rom_hash(self.write("blank.iso", iso), "ps2")

    def test_gamecube_iso_and_ciso_agree(self):
        sections = [(0x44000, b"\x11" * 3000), (0, None), (0x46000, b"\x22" * 0x9000)] + [(0, None)] * 4 + \
                   [(0x50000, b"\x33" * 100)]                  # text 0, 2; data 7
        img, want = gc_disc(sections)
        self.assertEqual(ra.rom_hash(self.write("g.iso", img), "gc"), want)
        self.assertEqual(ra.rom_hash(self.write("g.gcm", img), "gc"), want)
        self.assertEqual(ra.rom_hash(self.write("g.ciso", to_ciso(img)), "gc"), want)
        self.assertEqual(ra.rom_hash(self.write("h.ciso", to_ciso(img, 0x4000)), "gc"), want)

    def test_gamecube_header_capped_at_1_mib(self):
        img, want = gc_disc([(0x150000, b"\x44" * 500)], apploader=(0x180000, 0x10), dol_at=0x140000, size=0x160000)
        self.assertEqual(ra.rom_hash(self.write("big.iso", img), "gc"), want)

    def test_gamecube_refuses_what_it_cannot_read(self):
        img, _ = gc_disc([(0x44000, b"\x11" * 30)])
        bad = bytearray(img)
        bad[0x1C] = 0
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(self.write("nomagic.iso", bytes(bad)), "gc")
        for name in ("a.rvz", "b.gcz", "c.wbfs", "d.7z"):
            with self.assertRaises(ra.Unsupported, msg=name):
                ra.rom_hash(self.write(name, img), "gc")
        cut = bytearray(img)
        struct.pack_into(">I", cut, 0x40000, 0x5F000)            # section runs past the end
        struct.pack_into(">I", cut, 0x40000 + 0x90, 0x10000)
        with self.assertRaises(ValueError):
            ra.rom_hash(self.write("cut.iso", bytes(cut)), "gc")

    def test_pc_engine_cd_cue_one_bin_and_separate_bins(self):
        track, want = pce_track()
        audio = b"\x07" * 2352 * 30
        raw = bytearray()
        for i in range(len(track) // 2048):
            sec = bytearray(2352)
            sec[0:12] = ra.SYNC
            sec[15] = 1
            sec[16:16 + 2048] = track[i * 2048:(i + 1) * 2048]
            raw += sec
        self.write("pce/one.bin", audio + bytes(raw))
        cue = self.write("pce/one.cue", b'FILE "one.bin" BINARY\r\n  TRACK 01 AUDIO\r\n    INDEX 01 00:00:00\r\n'
                                        b'  TRACK 02 MODE1/2352\r\n    INDEX 00 00:00:00\r\n    INDEX 01 00:00:30\r\n')
        self.assertEqual(ra.rom_hash(cue, "pcenginecd"), want)
        self.write("pce/t1.bin", audio)
        self.write("pce/t2.bin", bytes(raw))
        cue2 = self.write("pce/two.cue", b'FILE "t1.bin" BINARY\r\n  TRACK 01 AUDIO\r\n    INDEX 01 00:00:00\r\n'
                                         b'FILE "t2.bin" BINARY\r\n  TRACK 02 MODE1/2352\r\n    INDEX 01 00:00:00\r\n')
        self.assertEqual(ra.rom_hash(cue2, "pcenginecd"), want)
        tracks = ra._cue_tracks(cue2)
        self.assertEqual([(t["number"], t["lba"]) for t in tracks], [(1, 0), (2, 30)])
        self.assertEqual(ra.console_for("pcenginecd", cue), 76)
        m3u = self.write("pce/g.m3u", b"two.cue\n")
        self.assertEqual(ra.rom_hash(m3u, "pcenginecd"), want)

    def test_pc_engine_cd_gameexpress_boot_bin_and_refusals(self):
        boot = b"\x42" * 3000
        iso = make_iso({"BOOT.BIN;1": boot})
        self.write("pce/ge.iso", iso)
        cue = self.write("pce/ge.cue", b'FILE "ge.iso" BINARY\r\n  TRACK 01 MODE1/2048\r\n    INDEX 01 00:00:00\r\n')
        self.assertEqual(ra.rom_hash(cue, "pcenginecd"), md5(boot))
        self.write("pce/no.iso", make_iso({"OTHER.BIN;1": b"x"}))
        cue = self.write("pce/no.cue", b'FILE "no.iso" BINARY\r\n  TRACK 01 MODE1/2048\r\n    INDEX 01 00:00:00\r\n')
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(cue, "pcenginecd")
        with self.assertRaises(ra.Unsupported):                  # raw .iso / .bin: rcheevos needs the track list
            ra.rom_hash(self.dir / "roms" / "pce" / "ge.iso", "pcenginecd")
        only_audio = self.write("pce/a.cue", b'FILE "ge.iso" BINARY\r\n  TRACK 01 AUDIO\r\n    INDEX 01 00:00:00\r\n')
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(only_audio, "pcenginecd")
        missing = self.write("pce/m.cue", b'FILE "gone.bin" BINARY\r\n  TRACK 01 AUDIO\r\n    INDEX 01 00:00:00\r\n'
                                          b'FILE "t2.bin" BINARY\r\n  TRACK 02 MODE1/2352\r\n    INDEX 01 00:00:00\r\n')
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(missing, "pcenginecd")

    def test_dreamcast_gdi(self):
        track3, want = dc_track()
        low = self.write("dc/track01.bin", to_raw_mode1(make_iso({"README.TXT;1": b"low density"})))
        self.write("dc/track02.raw", b"\x01" * 2352 * 10)
        self.write("dc/track03.bin", to_raw_mode1(track3))
        gdi = self.write("dc/Game.gdi", b"3\r\n1 0 4 2352 track01.bin 0\r\n2 600 0 2352 track02.raw 0\r\n"
                                        b'3 45000 4 2352 "track03.bin" 0\r\n')
        self.assertEqual(ra.rom_hash(gdi, "dreamcast"), want)
        self.assertEqual(low.stat().st_size % 2352, 0)
        names = self.write("dc/Spaces.gdi", b"3\n1 0 4 2352 track01.bin 0\n2 600 0 2352 track02.raw 0\n"
                                            b"3 45000 4 2352 track03.bin 0\n")
        self.assertEqual(ra.rom_hash(names, "dreamcast"), want)
        m3u = self.write("dc/Game.m3u", b"Game.gdi\n")
        self.assertEqual(ra.rom_hash(m3u, "dreamcast"), want)

    def test_dreamcast_boot_file_in_the_last_track(self):
        exe = b"\x66" * 7000
        track3, want = dc_track(exe=exe, exe_lba=200000)
        self.write("dc2/t3.bin", track3)                  # the record points at 200000: past track 3's end
        last = bytearray(2048 * 10)
        last[0:len(exe)] = exe
        self.write("dc2/t5.bin", bytes(last))
        gdi = self.write("dc2/G.gdi", b"5\n1 0 4 2048 t3.bin 0\n2 600 0 2352 t2.raw 0\n3 45000 4 2048 t3.bin 0\n"
                                       b"4 100000 0 2352 t4.raw 0\n5 200000 4 2048 t5.bin 0\n")
        self.assertEqual(ra.rom_hash(gdi, "dreamcast"), want)

    def test_dreamcast_refusals(self):
        track3, _ = dc_track()
        bad = bytearray(track3)
        bad[0:16] = b"NOT A DC DISC..."
        self.write("dc3/t3.bin", bytes(bad))
        gdi = self.write("dc3/G.gdi", b"1\n3 45000 4 2048 t3.bin 0\n")
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(gdi, "dreamcast")
        for name in ("a.cdi", "b.cue", "c.chd", "d.7z"):
            with self.assertRaises(ra.Unsupported, msg=name):
                ra.rom_hash(self.write("dc3/" + name, b"x" * 64), "dreamcast")
        gone = self.write("dc3/Gone.gdi", b"1\n3 45000 4 2048 missing.bin 0\n")
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(gone, "dreamcast")

    def test_unsupported_is_said_not_guessed(self):
        cases = [("a.chd", "dreamcast"), ("b.7z", "gba"), ("c.cso", "psp"), ("d.p8.png", "pico8"),
                 ("e.cue", "dreamcast"), ("f.cue", "pcenginecd"), ("g.sh", "ports"), ("h.wbfs", "wii")]
        for name, sid in cases:
            with self.assertRaises(ra.Unsupported, msg=name):
                ra.rom_hash(self.write(name, b"x" * 64), sid)
        z = self.dir / "roms" / "inner7z.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("game.7z", b"7z")
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(z, "gba")
        with self.assertRaises(ra.Unsupported):
            ra.rom_hash(self.write("gb.m3u", b"x.gb\n"), "gb")   # rcheevos reads m3u only for disc-ish systems

    def test_reads_stay_small(self):
        """Low memory on the SP: no read bigger than CHUNK (DS header / icon reads are tiny)."""
        biggest = []
        real = ra._Rom.read

        def spy(self, n):
            biggest.append(n)
            return real(self, n)
        ra._Rom.read = spy
        try:
            ra.rom_hash(self.write("big.gba", b"\x01" * (ra.CHUNK * 3 + 5)), "gba")
        finally:
            ra._Rom.read = real
        self.assertLessEqual(max(biggest), ra.CHUNK)


# -- credentials --------------------------------------------------------------------

class Credentials(Base):
    def test_save_keeps_other_accounts_and_load_reads_back(self):
        path = self.dir / "accounts.json"
        path.write_text(json.dumps({"ss_user": "someone", "tgdb_key": "t"}), encoding="utf-8")
        ra.save_credentials(path, " Player1 ", KEY + "\n")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["ss_user"], "someone")
        self.assertEqual(data["tgdb_key"], "t")
        self.assertEqual(ra.load_credentials(path), ("Player1", KEY))
        ra.save_credentials(path, "", "")
        self.assertEqual(ra.load_credentials(path), ("", ""))
        self.assertNotIn("ra_key", json.loads(path.read_text(encoding="utf-8")))

    def test_missing_or_broken_file(self):
        self.assertEqual(ra.load_credentials(self.dir / "nope.json"), ("", ""))
        bad = self.dir / "accounts.json"
        bad.write_text("{not json", encoding="utf-8")
        with self.assertLogs("cartshelf.ra_progress", "ERROR"):
            self.assertEqual(ra.load_credentials(bad), ("", ""))
        with self.assertRaises(ra.RAError):
            ra.save_credentials(bad, "u", "k")          # never wipes other accounts
        self.assertEqual(bad.read_text(encoding="utf-8"), "{not json")


# -- the API ------------------------------------------------------------------------

class Api(Base):
    def test_profile_ok_and_errors(self):
        net = FakeRA()
        self.assertEqual(ra.test_profile("Player1", KEY, get=net), (True, "Signed in as Player1 (1234 points)"))
        ok, text = ra.test_profile("Player1", "wrong", get=net)
        self.assertFalse(ok)
        self.assertIn("Web API key not accepted", text)
        ok, text = ra.test_profile("Nobody", KEY, get=net)
        self.assertEqual((ok, text), (False, "No RetroAchievements user called Nobody"))
        self.assertFalse(ra.test_profile("", KEY, get=net)[0])
        net.offline = True
        ok, text = ra.test_profile("Player1", KEY, get=net)
        self.assertFalse(ok)
        self.assertIn("unreachable", text)

    def test_key_never_in_logs_errors_or_repr(self):
        net = FakeRA()
        net.status_override = (500, b'{"error":"boom ' + KEY.encode() + b'"}', {})
        client = ra.RAClient("Player1", KEY, get=net, sleep=lambda s: None)
        with self.assertLogs("cartshelf.ra_progress", "DEBUG") as logs:
            with self.assertRaises(ra.RAError) as err:
                client.call("GetUserProfile", u="Player1")
            net.status_override = (200, b'{"error":"bad thing ' + KEY.encode() + b'"}', {})
            with self.assertRaises(ra.RAError) as err2:
                client.call("GetUserProfile", u="Player1")
        for text in (*logs.output, str(err.exception), str(err2.exception), repr(client)):
            self.assertNotIn(KEY, text)
            self.assertNotIn("&y=", text)
            self.assertNotIn("?y=", text)
        self.assertIn("***", str(err2.exception))
        # the real http_get's network error text has no URL either
        with self.assertRaises(ra.RAError) as err3:
            ra.http_get("http://127.0.0.1:9/API/API_X.php?y=" + KEY, timeout=0.5)
        self.assertNotIn(KEY, str(err3.exception))
        self.assertNotIn("127.0.0.1", str(err3.exception))

    def test_polite_pace_and_429_backoff(self):
        now = [100.0]
        slept = []

        def sleep(s):
            slept.append(s)
            now[0] += s
        answers = [(429, b"", {"Retry-After": "7"}), (200, b"{}", {}), (200, b"{}", {})]
        client = ra.RAClient("u", KEY, get=lambda url: answers.pop(0), clock=lambda: now[0], sleep=sleep,
                             min_interval=1.5)
        client.call("GetUserProfile", u="u")
        self.assertEqual(slept, [7, ])                # Retry-After honoured; the retry was already past the pace
        client.call("GetUserProfile", u="u")
        self.assertAlmostEqual(slept[-1], 1.5)        # back-to-back calls wait min_interval
        client2 = ra.RAClient("u", KEY, get=lambda url: (429, b"", {"Retry-After": "9999"}),
                              clock=lambda: now[0], sleep=sleep)
        with self.assertRaises(ra.RAError):
            client2.call("GetUserProfile", u="u")
        self.assertLessEqual(max(slept), ra.MAX_RETRY_AFTER)

    def test_fetch_progress_pages_and_awards(self):
        rows = [prog(i, i % 5, 10) for i in range(1, 1201)]
        rows[0] = prog(1, 10, 10, "mastered", hc=10)
        rows[1] = prog(2, 10, 10, "completed")
        rows[2] = prog(3, 4, 10, "beaten-hardcore")
        rows[3] = prog(4, 4, 10, "beaten-softcore")
        rows[4] = prog(5, 1, 10, "something-new")
        net = FakeRA(progress=rows)
        store = ra.RAStore(self.dir)
        client = ra.RAClient("Player1", KEY, get=net, sleep=lambda s: None)
        games = ra.fetch_progress(client, store)
        self.assertEqual(len(games), 1200)
        self.assertEqual([c[1]["o"] for c in net.calls], ["0", "500", "1000"])
        self.assertTrue(all(c[1]["c"] == "500" for c in net.calls))
        self.assertEqual(games["1"]["award"], "mastered")
        self.assertEqual(games["1"]["earned_hc"], 10)
        self.assertEqual(games["2"]["award"], "completed")
        self.assertEqual(games["3"]["award"], "beaten")
        self.assertEqual(games["4"]["award"], "beaten")
        self.assertEqual((games["5"]["award"], games["5"]["kind"]), ("none", "something-new"))
        saved = json.loads((self.dir / "achievements" / "progress.json").read_text())
        self.assertEqual(saved["user"], "Player1")
        self.assertNotIn(KEY, (self.dir / "achievements" / "progress.json").read_text())

    def test_camel_case_answers_read_too(self):
        net = FakeRA(progress=[prog(9, 3, 12, "beaten-hardcore")], camel=True)
        games = ra.fetch_progress(ra.RAClient("Player1", KEY, get=net, sleep=lambda s: None), ra.RAStore(self.dir))
        self.assertEqual((games["9"]["earned"], games["9"]["total"], games["9"]["award"]), (3, 12, "beaten"))

    def test_game_detail_saved_sorted_and_per_user(self):
        net = FakeRA()
        net.details[5] = {"Title": "G", "achievements": [      # camelCase, and a list instead of a dict: both read
            {"id": 2, "title": "B", "description": "b", "points": 10, "displayOrder": 2, "dateEarned": "2026-01-02 03:04:05"},
            {"id": 1, "title": "A", "description": "a", "points": 5, "displayOrder": 1,
             "dateEarnedHardcore": "2026-01-01 00:00:00", "dateEarned": "2026-01-01 00:00:00"}, "junk"]}
        store = ra.RAStore(self.dir)
        rows = ra.fetch_game_detail(ra.RAClient("Player1", KEY, get=net, sleep=lambda s: None), store, 5)
        self.assertEqual([(r["title"], r["earned"], r["hardcore"]) for r in rows],
                         [("A", "2026-01-01", True), ("B", "2026-01-02", False)])
        self.assertEqual(store.load_game("player1", 5)["achievements"], rows)
        self.assertEqual(store.load_game("Someone", 5), {})                 # another user's list is never shown
        self.assertIsNotNone(store.game_age("Player1", 5))
        self.assertNotIn(KEY, store._game_path(5).read_text(encoding="utf-8"))
        with self.assertRaises(ra.RAError):
            ra.fetch_game_detail(ra.RAClient("Player1", KEY, get=net, sleep=lambda s: None), store, 6)   # 404

    def test_game_list_hashes(self):
        net = FakeRA(lists={7: [{"ID": 11, "Title": "A", "NumAchievements": 30, "Hashes": ["AB" * 16, "cd" * 16]},
                               {"ID": 12, "Title": "B", "NumAchievements": 5, "Hashes": ["bad"]}]})
        hashes = ra.fetch_game_list(ra.RAClient("Player1", KEY, get=net, sleep=lambda s: None),
                                    ra.RAStore(self.dir), 7)
        self.assertEqual(hashes, {"ab" * 16: 11, "cd" * 16: 11})


# -- end to end: job, cache, offline, progress_for ---------------------------------------

def game(key, path, sid):
    return SimpleNamespace(key=key, path=path, system=SimpleNamespace(id=sid))


class EndToEnd(Base):
    def setUp(self):
        super().setUp()
        self.mastered = self.write("nes/Mastered.nes", b"\x01" * 4096)
        self.unplayed = self.write("nes/Unplayed.nes", b"\x02" * 4096)
        self.hack = self.write("nes/Hack.nes", b"\x03" * 4096)
        self.gb = self.write("gbc/OldGB.gb", b"\x04" * 4096)          # a GB game in the GBC folder
        self.chd = self.write("dreamcast/Disc.chd", b"\x05" * 4096)
        self.p8 = self.write("pico8/cart.p8.png", b"\x06" * 64)
        self.games = [game("nes:Mastered.nes", self.mastered, "nes"), game("nes:Unplayed.nes", self.unplayed, "nes"),
                      game("nes:Hack.nes", self.hack, "nes"), game("gbc:OldGB.gb", self.gb, "gbc"),
                      game("dreamcast:Disc.chd", self.chd, "dreamcast"), game("pico8:cart.p8.png", self.p8, "pico8")]
        self.net = FakeRA(
            progress=[prog(100, 40, 40, "mastered", hc=40)],
            lists={7: [{"ID": 100, "Title": "M", "NumAchievements": 40, "Hashes": [md5(b"\x01" * 4096)]},
                       {"ID": 101, "Title": "U", "NumAchievements": 25, "Hashes": [md5(b"\x02" * 4096)]}],
                   4: [{"ID": 200, "Title": "G", "NumAchievements": 8, "Hashes": [md5(b"\x04" * 4096)]}]})
        acc = self.dir / "accounts.json"
        ra.save_credentials(acc, "Player1", KEY)
        self.acc = acc

    def run_job(self, **kw):
        job = ra.start(self.games, self.dir, self.acc, get=self.net, min_interval=0, pause_s=0,
                       file_pause_s=0, **kw)
        job.join(10)
        self.assertTrue(job.done)
        return job

    def test_full_run_then_offline_then_no_refetch(self):
        job = self.run_job()
        self.assertEqual(job.status, "up to date", job.errors)
        self.assertEqual(ra.progress_for("nes:Mastered.nes"), (40, 40, "mastered"))
        self.assertEqual(ra.progress_for("nes:Unplayed.nes"), (0, 25, "none"))
        self.assertIsNone(ra.progress_for("nes:Hack.nes"))
        self.assertEqual(ra.progress_for("gbc:OldGB.gb"), (0, 8, "none"))    # matched through GB's list
        self.assertIsNone(ra.progress_for("dreamcast:Disc.chd"))
        self.assertIsNone(ra.progress_for("not:a-game"))
        self.assertEqual(ra.match_status("nes:Hack.nes"), "unmatched")
        self.assertEqual(ra.match_status("dreamcast:Disc.chd"), "unsupported")
        self.assertEqual(ra.match_status("pico8:cart.p8.png"), "pending")     # not an RA system: never hashed
        self.assertEqual(ra.match_status("not:a-game"), "pending")
        summary = ra._active.summary([g.key for g in self.games[:5]])
        self.assertEqual(summary, {"matched": 3, "unmatched": 1, "unsupported": 1, "error": 0, "pending": 0})
        endpoints = sorted(c[0] for c in self.net.calls)
        self.assertEqual(endpoints, ["GetGameList", "GetGameList", "GetGameList", "GetUserCompletionProgress"])
        self.assertEqual(sorted(int(c[1]["i"]) for c in self.net.calls if c[0] == "GetGameList"), [4, 6, 7])
        for f in (self.dir / "achievements").rglob("*.json"):
            self.assertNotIn(KEY, f.read_text())

        # offline: a fresh start (new RAProgress from disk) shows the same numbers; nothing re-hashed
        self.net.offline = True
        self.net.calls.clear()
        ra.activate(None)
        job = self.run_job(force=True)
        self.assertEqual(job.hashed, 0)
        self.assertIn("showing saved numbers", job.status)
        self.assertEqual(ra.progress_for("nes:Mastered.nes"), (40, 40, "mastered"))

        # online again, not forced: caches are fresh, so no calls at all
        self.net.offline = False
        job = self.run_job()
        self.assertEqual(self.net.calls, [])
        self.assertEqual(job.hashed, 0)

    def test_changed_file_is_rehashed(self):
        self.run_job()
        time.sleep(0.01)
        self.hack.write_bytes(b"\x02" * 4096)               # now the same dump as "Unplayed"
        job = self.run_job()
        self.assertEqual(job.hashed, 1)
        self.assertEqual(ra.progress_for("nes:Hack.nes"), (0, 25, "none"))

    def test_unsupported_from_older_rules_is_retried_once(self):
        """A game cached as "unsupported" before its system got a hash method (PS2 / GameCube, 2026-11-28) is
        hashed again after the update; today's "unsupported" answers are not retried every run."""
        self.run_job()
        store = ra.RAStore(self.dir)
        hashes = store.load_hashes()
        sig = hashes["dreamcast:Disc.chd"]["sig"]
        hashes["nes:Hack.nes"] = {"sig": hashes["nes:Hack.nes"]["sig"], "hash": "", "status": "unsupported",
                                  "why": "old"}                 # written by the first version (no "rules")
        store.save_hashes(hashes)
        job = self.run_job()
        self.assertEqual(job.hashed, 1)
        self.assertEqual(ra.match_status("nes:Hack.nes"), "unmatched")
        self.assertEqual(store.load_hashes()["dreamcast:Disc.chd"]["sig"], sig)
        self.assertEqual(store.load_hashes()["dreamcast:Disc.chd"]["rules"], ra.HASH_RULES)
        job = self.run_job()
        self.assertEqual(job.hashed, 0)                          # Dreamcast's current "unsupported" stays put

    def test_bad_key_keeps_cache_and_says_why(self):
        self.run_job()
        ra.save_credentials(self.acc, "Player1", "wrong-key")
        job = self.run_job(force=True)
        self.assertTrue(any("did not accept" in e for e in job.errors))
        self.assertEqual(ra.progress_for("nes:Mastered.nes"), (40, 40, "mastered"))

    def test_other_users_progress_is_not_shown(self):
        self.run_job()
        ra.save_credentials(self.acc, "Player2", KEY)
        self.net.offline = True
        ra.start(self.games, self.dir, self.acc, get=self.net).join(10)
        self.assertEqual(ra.progress_for("nes:Mastered.nes"), (0, 40, "none"))   # matched, but not Player2's numbers

    def test_no_key_hashes_but_calls_nothing(self):
        ra.save_credentials(self.acc, "", "")
        job = ra.start(self.games, self.dir, self.acc, get=self.net)
        job.join(10)
        self.assertEqual(self.net.calls, [])
        self.assertEqual(ra.match_status("nes:Hack.nes"), "unmatched")   # hashed; no lists cached yet
        self.assertIsNone(ra.progress_for("nes:Mastered.nes"))

    def test_cancel_stops_quickly(self):
        big = self.write("gba/Big.gba", b"\x07" * (ra.CHUNK * 40))
        progress = ra.RAProgress(ra.RAStore(self.dir))
        job = ra.ProgressJob([game("gba:Big.gba", big, "gba")], progress, None, pause_s=0.01)
        job.start()
        time.sleep(0.05)
        job.cancel()
        job.join(5)
        self.assertFalse(job.is_alive())
        self.assertEqual(job.status, "stopped")

    def test_damaged_cache_is_ignored(self):
        (self.dir / "achievements").mkdir(parents=True, exist_ok=True)
        (self.dir / "achievements" / "hashes.json").write_text("{broken", encoding="utf-8")
        (self.dir / "achievements" / "progress.json").write_text("[]", encoding="utf-8")
        with self.assertLogs("cartshelf.ra_progress", "WARNING"):
            job = self.run_job()
        self.assertEqual(ra.progress_for("nes:Mastered.nes"), (40, 40, "mastered"))
        self.assertEqual(job.status, "up to date")

    def test_ui_lookups_never_touch_disk(self):
        self.run_job()
        real = Path.read_text
        Path.read_text = lambda *a, **k: (_ for _ in ()).throw(AssertionError("disk read in a lookup"))
        try:
            for _ in range(3):
                ra.progress_for("nes:Mastered.nes")
                ra.match_status("nes:Hack.nes")
        finally:
            Path.read_text = real


class Imports(unittest.TestCase):
    def test_no_heavy_or_pc_imports(self):
        import re
        src = Path(ra.__file__).read_text(encoding="utf-8")
        mods = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", src, re.M))
        allowed = {"__future__", "hashlib", "json", "logging", "os", "struct", "threading", "time",
                   "urllib.error", "urllib.parse", "urllib.request", "zipfile", "pathlib", "."}
        self.assertLessEqual(mods, allowed, mods - allowed)

if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    unittest.main()
