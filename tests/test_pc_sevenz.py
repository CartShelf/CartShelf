"""Stage 2: a 7z's list of names from its header (pc/disc_look.sevenz_names), never a file of it unpacked. The archives are made here, laid out as
7-Zip's 7zFormat.txt says (plain header; header packed with LZMA or LZMA2; folders, empty files, attributes); nothing of this PC is read."""
import lzma
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf.pc import disc_look, rom_places as rp  # noqa: E402
from tests import test_pc_not_sure  # noqa: E402

Base = test_pc_not_sure.Sorted.__mro__[1]


def num(n: int) -> bytes:
    """7z's NUMBER."""
    for k in range(8):
        if n < 1 << (7 * (k + 1)):
            high = n >> (8 * k)
            return bytes([(0xFF00 >> k) & 0xFF | high]) + (n & ((1 << (8 * k)) - 1)).to_bytes(k, "little")
    return b"\xff" + n.to_bytes(8, "little")


def bits(values) -> bytes:
    out, b, k = bytearray(), 0, 0
    for v in values:
        b |= (0x80 >> k) if v else 0
        k += 1
        if k == 8:
            out.append(b)
            b, k = 0, 0
    if k:
        out.append(b)
    return bytes(out)


def prop(kind: int, data: bytes) -> bytes:
    return bytes([kind]) + num(len(data)) + data


def header(files, folders=(), empty_files=(), attrs=False, streams=True, bcj2=False, marked=()) -> bytes:
    """files: names with content (one LZMA2 folder holding them all); folders: folder names; empty_files: names of 0-byte files."""
    names = list(files) + list(empty_files) + list(folders)
    h = b"\x01"
    if streams and files:
        sizes = [10 + i for i in range(len(files))]
        h += b"\x04"
        h += b"\x06" + num(0) + num(1) + b"\x09" + num(sum(sizes) // 2) + b"\x00"
        if bcj2:                                                                     # one coder of 4 streams in, 1 out (as BCJ2): its packed streams listed
            h += b"\x07\x0b" + num(1) + b"\x00" + num(1) + b"\x34\x03\x03\x01\x1b" + num(4) + num(1) + num(1) + b"\x00"
            h += num(0) + num(1) + num(2) + num(3) + b"\x0c" + num(sum(sizes)) + b"\x00"
        else:
            h += b"\x07\x0b" + num(1) + b"\x00" + num(1) + b"\x21\x21" + num(1) + b"\x18" + b"\x0c" + num(sum(sizes)) + b"\x00"
        h += b"\x08\x0d" + num(len(files)) + b"\x09" + b"".join(num(s) for s in sizes[:-1]) + b"\x0a\x01" + bytes(4 * len(files)) + b"\x00"
        h += b"\x00"
    h += b"\x05" + num(len(names))
    empty = [False] * len(files) + [True] * (len(empty_files) + len(folders))
    if any(empty):
        h += prop(0x0E, bits(empty))
        h += prop(0x0F, bits([True] * len(empty_files) + [False] * len(folders)))
    h += prop(0x19, bytes(3))                                                         # (kDummy: padding 7-Zip writes)
    h += prop(0x11, b"\x00" + b"".join(n.encode("utf-16-le") + b"\0\0" for n in names))
    if attrs:
        h += prop(0x15, b"\x01\x00" + b"".join(struct.pack("<I", 0x10 if n in folders or n in marked else 0x20) for n in names))
    return h + b"\x00\x00"


def archive(head: bytes, packed: bytes = b"") -> bytes:
    """Signature header, the packed data, then `head` as the next header."""
    start = struct.pack("<QQI", len(packed), len(head), zlib.crc32(head))
    return b"7z\xbc\xaf\x27\x1c\x00\x04" + struct.pack("<I", zlib.crc32(start)) + start + packed + head


def encoded(head: bytes, coder="lzma", data_first=b"x" * 7) -> bytes:
    """The header packed as 7-Zip packs it: an EncodedHeader saying where the packed header lies and how to unpack it."""
    if coder == "lzma":
        lc, lp, pb, dic = 3, 0, 2, 1 << 16
        packed = lzma.compress(head, lzma.FORMAT_RAW, filters=[{"id": lzma.FILTER_LZMA1, "lc": lc, "lp": lp, "pb": pb, "dict_size": dic}])
        ident, props = b"\x03\x01\x01", bytes([(pb * 5 + lp) * 9 + lc]) + struct.pack("<I", dic)
    else:
        packed = lzma.compress(head, lzma.FORMAT_RAW, filters=[{"id": lzma.FILTER_LZMA2, "dict_size": 1 << 16}])
        ident, props = b"\x21", b"\x08"                                                 # 8: (2 | 0) << (4 + 11) = 64 KB
    flag = len(ident) | 0x20
    enc = b"\x17" + b"\x06" + num(len(data_first)) + num(1) + b"\x09" + num(len(packed)) + b"\x00"
    enc += b"\x07\x0b" + num(1) + b"\x00" + num(1) + bytes([flag]) + ident + num(len(props)) + props + b"\x0c" + num(len(head))
    enc += b"\x0a\x01" + struct.pack("<I", zlib.crc32(head)) + b"\x00\x00"
    return archive(enc, data_first + packed)


class Names(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def put(self, name, data) -> Path:
        p = self.base / name
        p.write_bytes(data)
        return p

    def names(self, data, **k):
        return disc_look.sevenz_names(self.put("a.7z", data), **k)

    def test_numbers(self):
        for n in (0, 1, 0x7F, 0x80, 0x3FFF, 0x4000, 1 << 20, 1 << 40, (1 << 56) - 1, 1 << 60):
            self.assertEqual(disc_look._Bytes(num(n)).number(), n, n)

    def test_plain_header(self):
        h = header(["Amber Coast.sfc", "sub\\Birch.gba"], folders=["sub"], empty_files=["empty.nes"])
        self.assertEqual(self.names(archive(h)), ["Amber Coast.sfc", "sub/Birch.gba", "empty.nes"])
        self.assertEqual(self.names(archive(header(["a.nes"], folders=["d"], attrs=True))), ["a.nes"])
        self.assertEqual(self.names(archive(header(["a.nes", "b.nes", "c.nes"])), most=2), ["a.nes", "b.nes"])
        self.assertEqual(self.names(archive(header(["only.n64"], streams=False))), ["only.n64"])
        self.assertEqual(self.names(archive(header(["a.nes", "b.sfc"], bcj2=True))), ["a.nes", "b.sfc"])
        self.assertEqual(self.names(archive(header(["a.nes", "dir"], attrs=True, marked=["dir"]))), ["a.nes"])     # a folder only its attribute says

    def test_packed_header(self):
        h = header([f"{i}.nes" for i in range(300)], folders=["x"])
        for coder in ("lzma", "lzma2"):
            self.assertEqual(self.names(encoded(h, coder)), [f"{i}.nes" for i in range(300)], coder)

    def test_what_it_says_no_to(self):
        good = archive(header(["a.nes"]))
        bad_crc = bytearray(good)
        bad_crc[-3] ^= 1
        aes = bytearray(encoded(header(["a.nes"]), "lzma"))
        i = aes.index(b"\x03\x01\x01")
        aes[i:i + 3] = b"\x06\xf1\x07"                                                       # (7zAES's id begins so: an encrypted header)
        for name, data in (("not a 7z", b"PK\x03\x04" + bytes(40)), ("short", good[:20]), ("crc", bytes(bad_crc)), ("aes", bytes(aes)),
                           ("header past the end", good[:-4]), ("huge", good[:20] + struct.pack("<QQI", 0, 1 << 40, 0)),
                           ("empty header", archive(b"")), ("names elsewhere", archive(header(["a.nes"]).replace(b"\x11" + num(13) + b"\x00", b"\x11" + num(13) + b"\x01")))):
            self.assertEqual(self.names(data), [], name)
        start = archive(b"\x02")
        self.assertEqual(self.names(start), [])
        self.assertEqual(disc_look.sevenz_names(self.base / "none.7z"), [])

    def test_a_packed_header_too_big(self):
        h = header([f"{i}.nes" for i in range(300)])                                    # (it packs smaller than it is: the unpacked size is what is capped)
        data = bytearray(encoded(h, "lzma2"))
        with unittest.mock.patch.object(disc_look, "MOST_HEADER", len(h) - 1):
            self.assertEqual(self.names(bytes(data)), [])

    def test_what_it_holds(self):
        for names, want in ((["Amber.sfc"], "snes"), (["a.gba", "readme.txt"], "gba"), (["a.sfc", "b.gba"], None)):
            self.assertEqual(rp.what_disc(self.put("x.7z", encoded(header(names)))), (want, ""), names)


class InAFolder(Base):
    def test_found_by_what_it_holds(self):
        self.put("roms/stuff/Fern Gate.7z", encoded(header(["Fern Gate.sfc"])))
        self.put("roms/stuff/locked.7z", b"7z\xbc\xaf\x27\x1c" + bytes(40))
        self.assertEqual(self.found(), {"snes": ["Fern Gate.7z"]})
        self.assertEqual([e[0].name for e in rp.SEEN["unsure"]], ["locked.7z"])


del Base

import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
