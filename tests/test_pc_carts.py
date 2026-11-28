"""Stage 2d: cartridge games told by their own header when the folder's name says nothing, and the names a RAR lists (never unpacked). Made-up files of
a few KB in a temporary folder; nothing of this PC is read."""
import os
import struct
import unittest
import zlib

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf.pc import disc_look, rom_places as rp  # noqa: E402
from tests import test_pc_not_sure  # noqa: E402

Base = test_pc_not_sure.Sorted.__mro__[1]           # (its made-up ROM folder; that file takes its own Base away)


def at(size: int, *parts) -> bytes:
    """`size` zero bytes with (offset, bytes) written in."""
    b = bytearray(size)
    for off, data in parts:
        b[off:off + len(data)] = data
    return bytes(b)


def snes(base: int, copier=False) -> bytes:
    title = b"AMBER COAST          "
    check = 0x1234
    body = at(0x10000, (base, title), (base + 0x1C, struct.pack("<HH", check ^ 0xFFFF, check)))
    return (bytes(512) if copier else b"") + body


def sega8(region: int) -> bytes:
    return at(0x8000, (0x7FF0, b"TMR SEGA"), (0x7FFF, bytes([region << 4 | 0xC])))


CARTS = {
    "nes": at(0x4010, (0, b"NES\x1a")),
    "n64": at(0x1000, (0, bytes.fromhex("80371240"))),
    "n64 v64": at(0x1000, (0, bytes.fromhex("37804012"))),
    "n64 n64": at(0x1000, (0, bytes.fromhex("40123780"))),
    "n3ds": at(0x4000, (0x100, b"NCSD")),
    "nds": at(0x4000, (0xC0, disc_look.LOGO_GBA)),
    "gba": at(0x4000, (4, disc_look.LOGO_GBA), (0xB2, b"\x96")),
    "gb": at(0x8000, (0x104, disc_look.LOGO_GB)),
    "gbc": at(0x8000, (0x104, disc_look.LOGO_GB), (0x143, b"\x80")),
    "gbc only": at(0x8000, (0x104, disc_look.LOGO_GB), (0x143, b"\xc0")),
    "megadrive": at(0x4000, (0x100, b"SEGA MEGA DRIVE ")),
    "mastersystem": sega8(4),
    "mastersystem jp": sega8(3),
    "gamegear": sega8(6),
    "gamegear 5": sega8(5),
    "gamegear 7": sega8(7),
    "snes": snes(0x7FC0),
    "snes hi": snes(0xFFC0),
    "snes copier": snes(0x7FC0, copier=True),
}


def rar5(*names, encrypted=False, folder=None) -> bytes:
    def vint(n):
        out = bytearray()
        while True:
            out.append(n & 0x7F | (0x80 if n > 0x7F else 0))
            n >>= 7
            if not n:
                return bytes(out)

    def block(body: bytes, data: bytes = b"") -> bytes:
        head = vint(len(body)) + body
        return struct.pack("<I", zlib.crc32(head)) + head + data

    out = b"Rar!\x1a\x07\x01\x00"
    if encrypted:
        out += block(vint(4) + vint(0) + vint(0) + vint(0) + vint(0) + bytes(32))
    out += block(vint(1) + vint(0) + vint(0))
    for n in names + ((folder,) if folder else ()):
        data = b"x" * 40
        raw = n.encode("utf-8")
        fflags = 1 if n == folder else 4
        body = vint(2) + vint(2) + vint(len(data)) + vint(fflags) + vint(1) + vint(0x20) + (b"\0" * 4 if fflags & 4 else b"") + vint(0) + vint(0) + vint(len(raw)) + raw
        out += block(body, data)
    return out + block(vint(5) + vint(0) + vint(0))


def rar4(*names, encrypted=False, folder=None) -> bytes:
    out = b"Rar!\x1a\x07\x00" + struct.pack("<HBHH", 0, 0x73, 0x80 if encrypted else 0, 13) + bytes(6)
    for n in names + ((folder,) if folder else ()):
        raw, data = n.encode("latin-1"), b"y" * 30
        flags = 0x8000 | (0xE0 if n == folder else 0)
        rest = struct.pack("<IIBIIBBHI", len(data), len(data), 2, 0, 0, 20, 0x30, len(raw), 0x20) + raw
        out += struct.pack("<HBHH", 0, 0x74, flags, 7 + len(rest)) + rest + data
    return out + struct.pack("<HBHH", 0, 0x7B, 0x4000, 7)


class Headers(Base):
    def test_each_console(self):
        for name, data in CARTS.items():
            self.assertEqual(disc_look.cart_of(self.put(f"c/{name}.bin", data)), name.split()[0], name)

    def test_not_a_cartridge(self):
        sync = bytes.fromhex("00" + "ff" * 10 + "00")
        bad = snes(0x7FC0)
        for name, data in (("zero", bytes(0x10000)), ("tiny", b"NES"), ("cd", sync + CARTS["megadrive"][12:]), ("sega 8 bit region 1", sega8(1)),
                           ("snes no title", at(0x10000, (0x7FC0 + 0x1C, struct.pack("<HH", 0xEDCB, 0x1234)))),
                           ("snes sum wrong", bad[:0x7FC0 + 0x1C] + b"\0\0" + bad[0x7FC0 + 0x1E:]),
                           ("snes sum 0", at(0x10000, (0x7FC0, b"AMBER COAST          "), (0x7FC0 + 0x1C, b"\xff\xff\0\0"))),
                           ("gba logo no 96", at(0x4000, (4, disc_look.LOGO_GBA))), ("gba and ds logo", at(0x4000, (4, disc_look.LOGO_GBA), (0xC0, disc_look.LOGO_GBA)))):
            self.assertIsNone(disc_look.cart_of(self.put(f"c/{name}.bin", data)), name)
        self.assertIsNone(disc_look.cart_of(self.base / "nothing.bin"))

    def test_a_folder_whose_name_says_nothing(self):
        for name in ("nes", "gba", "gbc", "megadrive", "snes", "gamegear", "n64"):
            self.put(f"roms/stuff/{name}.bin", CARTS[name])
        self.put("roms/stuff/Pocket.gb", CARTS["gb"])
        self.put("roms/stuff/Tide.gg", CARTS["gamegear"])
        self.put("roms/stuff/disc.bin", CARTS["nes"])
        self.put("roms/stuff/disc.cue", b'FILE "disc.bin" BINARY')                     # its .cue speaks for it: not looked at as a cartridge
        self.put("roms/stuff/blank.bin", bytes(0x8000))
        got = self.found()
        self.assertEqual(got, {"nes": ["nes.bin"], "gba": ["gba.bin"], "gbc": ["gbc.bin"], "megadrive": ["megadrive.bin"], "snes": ["snes.bin"],
                               "gamegear": ["Tide.gg", "gamegear.bin"], "n64": ["n64.bin"], "gb": ["Pocket.gb"]})
        self.assertEqual(sorted(e[0].name for e in rp.SEEN["unsure"]), ["blank.bin"])                     # (disc.bin: its .cue, as ever)

    def test_a_named_folder_isn_t_overruled_by_a_header(self):
        self.put("roms/Mega Drive roms/a.bin", CARTS["snes"])
        self.assertNotIn("snes", self.found())

    def test_in_a_named_folder_the_header_must_agree(self):
        self.put("roms/SNES roms/Amber.bin", CARTS["snes"])                              # (.bin isn't a SNES file: the header says it is one)
        self.put("roms/SNES roms/Other.bin", CARTS["nes"])
        self.assertEqual(self.found(), {"snes": ["Amber.bin"]})
        self.assertEqual([e[0].name for e in rp.SEEN["unsure"]], ["Other.bin"])


class Rar(Base):
    def test_names(self):
        for make in (rar5, rar4):
            self.assertEqual(disc_look.rar_names(self.put("a.rar", make("Amber Coast.sfc", "readme.txt", folder="docs"))), ["Amber Coast.sfc", "readme.txt"], make)
            self.assertEqual(disc_look.rar_names(self.put("b.rar", make("a.nes", encrypted=True))), [], make)
            self.assertEqual(rp.what_disc(self.put("c.rar", make("x.gba"))), ("gba", ""), make)
            self.assertEqual(rp.what_disc(self.put("d.rar", make("x.gba", "y.nes"))), (None, ""), make)
        for name, data in (("e.rar", b"Rar!\x1a\x07\x01\x00\xff\xff"), ("f.rar", b"nothing at all"), ("g.rar", b"Rar!\x1a\x07\x00\0\0\x74\0\0\x03\0")):
            self.assertEqual(disc_look.rar_names(self.put(name, data)), [], name)
        self.assertEqual(disc_look.rar_names(self.put("h.rar", rar5(*[f"{i}.nes" for i in range(2100)]))), [f"{i}.nes" for i in range(2000)])

    def test_in_a_folder(self):
        self.put("roms/stuff/Fern Gate.rar", rar5("Fern Gate.sfc"))
        self.put("roms/stuff/Old.rar", rar4("Old.nes"))
        self.put("roms/stuff/locked.rar", rar5("x.sfc", encrypted=True))
        self.assertEqual(self.found(), {"snes": ["Fern Gate.rar"], "nes": ["Old.rar"]})
        self.assertEqual([e[0].name for e in rp.SEEN["unsure"]], ["locked.rar"])


del Base


if __name__ == "__main__":
    unittest.main()
