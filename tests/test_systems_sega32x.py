"""Sega 32X (missing-systems group 2, 2026-11-30): its shelf on every build, PicoDrive / ares, ROM Tools knows its header.
Made-up files only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import badges, menus, scraper, sorting, systems
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)
from cartshelf.consoles import STAND_IN
from cartshelf.pc import demo_games, emulator_list
from cartshelf.pc import emulators as em
from cartshelf.pc import rom_places
from romtools import identify


class Sega32xTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("sega32x", [s.id for s in systems.for_build(build)], build)
        s = systems.BY_ID["sega32x"]
        self.assertEqual(set(s.extensions), {".32x", ".chd", ".smd", ".bin", ".md", ".zip", ".7z"})
        self.assertEqual(s.media, "s32x")                                  # its own cart (owner's pick A, 2026-12-01)
        self.assertNotIn("sega32x", STAND_IN)                               # and its own console icon
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("carts/s32x.png", "consoles_drawn/sega32x.png", "shells/s32x.json", "console_shells/sega32x.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("sega32x", badges.COLOURS)
        self.assertIn("sega32x", demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["sega32x"], "Sega - 32X")
        self.assertNotIn("sega32x", scraper.DISC_SYSTEMS)
        self.assertEqual(sorting.RELEASE_YEARS["sega32x"], 1994)
        self.assertEqual(rom_places.systems_in("Sega 32X"), {"sega32x"})
        self.assertEqual(rom_places.systems_in("Genesis"), {"megadrive"})          # still the Genesis
        self.assertEqual(identify.FOLDER_ALIASES["32x"], "sega32x")
        self.assertEqual(emulator_list.BY_ID["ARES"].plays["sega32x"], '--fullscreen --system "Mega 32X" %ROM%')
        self.assertIn("sega32x", dict(menus.SYSTEM_GROUPS)["Sega"])
        self.assertLessEqual(len(dict(menus.SYSTEM_GROUPS)["Sega"]), menus.GROUP_MAX)

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("sega32x")], ["picodrive"])

    def test_rom_tools_reads_the_32x_header(self):
        head = bytearray(0x200)
        head[0x100:0x110] = b"SEGA 32X        "
        self.assertEqual(identify.sniff(bytes(head))[0], "sega32x")
        head[0x100:0x110] = b"SEGA GENESIS    "
        self.assertEqual(identify.sniff(bytes(head))[0], "megadrive")
        self.assertEqual(identify.systems_for_ext(".32x"), ["sega32x"])
        self.assertNotIn(".32x", identify.OTHER_EXTS)


class PcTests(unittest.TestCase):
    def test_picodrive_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with mock.patch.dict(os.environ, {"APPDATA": str(base), "ProgramFiles": str(base / "PF")}):
                for rel in ("RetroArch/retroarch.exe", "RetroArch/cores/picodrive_libretro.dll"):
                    p = base / "EmuDeck" / "Emulators" / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"")
                table = em.Table.builtin()
                finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
                self.assertTrue(em.resolve(table, "sega32x", base / "a.32x", finder).argv[2].endswith("picodrive_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
