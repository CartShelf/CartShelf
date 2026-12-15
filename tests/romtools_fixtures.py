"""Tiny fake ROMs with real-looking headers, for the ROM Tools tests and demos (no real games:
every file is a few KB of zeros with just the header bytes a system's check looks at)."""
from __future__ import annotations

import zipfile
from pathlib import Path

GB_LOGO = bytes.fromhex("CEED6666CC0D000B03730083000C000D0008111F8889000E")
GBA_LOGO = bytes.fromhex("24FFAE51699AA2213D84820A84E409AD")


def nes(seed=0) -> bytes:
    return b"NES\x1a" + bytes([2, 1]) + bytes(10) + bytes([seed]) * 4096


def gb(cgb=0, seed=0) -> bytes:
    b = bytearray(0x8000)
    b[0x104:0x104 + len(GB_LOGO)] = GB_LOGO
    b[0x143] = cgb
    b[0x200] = seed
    return bytes(b)


def gba(seed=0) -> bytes:
    b = bytearray(0x4000)
    b[0x04:0x04 + len(GBA_LOGO)] = GBA_LOGO
    b[0xB2] = 0x96
    b[0x200] = seed
    return bytes(b)


def nds(seed=0) -> bytes:
    b = bytearray(0x4000)
    b[0xC0:0xC0 + len(GBA_LOGO)] = GBA_LOGO
    b[0x200] = seed
    return bytes(b)


def n64(seed=0) -> bytes:
    return b"\x80\x37\x12\x40" + bytes([seed]) * 4096


def md(seed=0) -> bytes:
    b = bytearray(0x1000)
    b[0x100:0x110] = b"SEGA MEGA DRIVE "
    b[0x200] = seed
    return bytes(b)


def snes(seed=0) -> bytes:
    b = bytearray(0x10000)
    hdr = 0x7FC0
    b[hdr:hdr + 21] = b"FAKE SNES GAME       "
    chk = 0x1234 + seed
    comp = chk ^ 0xFFFF
    b[hdr + 0x1C], b[hdr + 0x1D] = comp & 0xFF, comp >> 8
    b[hdr + 0x1E], b[hdr + 0x1F] = chk & 0xFF, chk >> 8
    return bytes(b)


def psx_bin(seed=0) -> bytes:
    b = bytearray(17 * 2352)
    off = 16 * 2352 + 24
    b[off] = 1
    b[off + 1:off + 6] = b"CD001"
    b[off + 8:off + 8 + 11] = b"PLAYSTATION"
    b[0] = seed
    return bytes(b)


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def zipped(path: Path, inner: str, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(inner, data)
    return path


def make_library(root: Path) -> Path:
    """A small library with the kinds of problems the 11-21 clean-up found."""
    r = root / "roms"
    write(r / "gba" / "Pokemon - Emerald Version (USA, Europe).gba", gba(1))
    zipped(r / "gba" / "Pokemon - Emerald Version (USA, Europe).zip", "Pokemon - Emerald Version (USA, Europe).gba", gba(1))
    write(r / "gba" / "Super Metroid (Japan, USA) (En,Ja).sfc", snes(2))
    write(r / "snes" / "Super Metroid (Japan, USA) (En,Ja).sfc", snes(2))
    write(r / "gba" / "Kirby - Nightmare in Dream Land (USA).gba", gba(3))
    write(r / "gba" / "Kirby - Nightmare in Dream Land (Europe).gba", gba(4))
    write(r / "gb" / "Tetris (World) (Rev 1).gb", gb(0, 5))
    write(r / "gb" / "Pokemon - Crystal Version (USA).gb", gb(0xC0, 6))      # GBC-only game in gb/
    write(r / "nes" / "Castlevania (USA).nes", nes(7))
    zipped(r / "nes" / "Castlevania (USA).zip", "Castlevania (USA).nes", nes(7))
    zipped(r / "nds" / "New Super Mario Bros. (USA).zip", "New Super Mario Bros. (USA).nds", nds(8))
    zipped(r / "n64" / "Dr. Mario 64 (USA).zip", "Dr. Mario 64 (USA).z64", n64(9))
    write(r / "n64" / "Kirby 64 - The Crystal Shards (USA).z64", n64(10))
    write(r / "megadrive" / "Sonic The Hedgehog (USA, Europe).md", md(11))
    write(r / "psp" / "Fake PSP Game (USA).7z", b"7z\xbc\xaf\x27\x1c" + bytes(64))
    d = r / "psx"
    write(d / "Final Fantasy VII (USA) (Disc 1).bin", psx_bin(12))
    write(d / "Final Fantasy VII (USA) (Disc 2).bin", psx_bin(13))
    (d / "Final Fantasy VII (USA) (Disc 1).cue").write_text(
        'FILE "Final Fantasy VII (USA) (Disc 1).bin" BINARY\n  TRACK 01 MODE2/2352\n', encoding="utf-8")
    (d / "Final Fantasy VII (USA) (Disc 2).cue").write_text(
        'FILE "Final Fantasy VII (USA) (Disc 2).bin" BINARY\n  TRACK 01 MODE2/2352\n', encoding="utf-8")
    (d / "Crash Bandicoot (USA).cue").write_text(
        'FILE "Crash Bandicoot (USA).bin" BINARY\n  TRACK 01 MODE2/2352\n', encoding="utf-8")
    write(r / "ports" / "Celeste.sh", b"#!/bin/bash\necho hi\n")
    write(r / "ports" / "celeste" / "gamedata" / "big.bin", bytes(64))
    write(r / "ports" / "Majora's Mask (PC).sh", b"#!/bin/bash\n")
    write(r / "gba" / "readme.txt", b"hi")
    (r / "gba" / "gamelist.xml").write_text(
        "<gameList><game><path>./Pokemon - Emerald Version (USA, Europe).gba</path><name>Pokemon Emerald</name>"
        "<image>./images/emerald.png</image></game>"
        "<game><path>./Gone Game (USA).gba</path><name>Gone</name></game></gameList>", encoding="utf-8")
    write(r / "gba" / "images" / "emerald.png", b"\x89PNG\r\n\x1a\n" + bytes(32))
    write(r / "amiga" / "Some Disk.adf", bytes(64))
    (root / "bios").mkdir(parents=True, exist_ok=True)
    write(root / "bios" / "scph5501.bin", bytes(16))
    (root / "system" / "cartshelf").mkdir(parents=True, exist_ok=True)   # (a card not moved yet: test_card_data_folder)
    return root


def make_source(root: Path) -> Path:
    """A download folder: loose files, one in a system-named folder, one odd one."""
    write(root / "Metroid Fusion (USA).gba", gba(20))
    zipped(root / "Super Mario World (USA).zip", "Super Mario World (USA).sfc", snes(21))
    write(root / "snes" / "Chrono Trigger (USA).sfc", snes(22))
    write(root / "Mystery Game.bin", md(23))
    write(root / "Tetris (World) (Rev 1).gb", gb(0, 5))     # already in the library
    write(root / "Some Mini Game (USA).min", bytes(64))   # a system CartShelf doesn't have (Game Gear is in since group 1)
    write(root / "Broken Download (USA).zip", b"PK" + bytes(200))   # zip start, no directory
    d = root / "Legend of Dragoon, The (USA)"
    for i in (1, 2):
        write(d / f"Legend of Dragoon, The (USA) (Disc {i}).bin", psx_bin(30 + i))
        (d / f"Legend of Dragoon, The (USA) (Disc {i}).cue").write_text(
            f'FILE "Legend of Dragoon, The (USA) (Disc {i}).bin" BINARY\n  TRACK 01 MODE2/2352\n', encoding="utf-8")
    return root
