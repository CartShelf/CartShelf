"""Atari Lynx (missing-systems group 4, 2026-11-30): its shelf (Knulli's lynx, also ES-DE's atarilynx folder) on every build.
Made-up files only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import badges, library, menus, scraper, sorting, systems
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)
from cartshelf.consoles import STAND_IN
from cartshelf.pc import demo_games, emulator_list
from cartshelf.pc import emulators as em
from cartshelf.pc import rom_places
from romtools import identify


class LynxTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("lynx", [s.id for s in systems.for_build(build)], build)
        s = systems.BY_ID["lynx"]
        self.assertEqual(set(s.extensions), {".lnx", ".lyx", ".bll", ".o", ".zip", ".7z"})
        self.assertEqual((s.media, s.folders), ("lynx", ("atarilynx",)))     # its own card (owner's pick A, 2026-12-01)
        self.assertNotIn("lynx", STAND_IN)                                   # and its own console icon
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("carts/lynx.png", "consoles_drawn/lynx.png", "shells/lynx.json", "console_shells/lynx.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("lynx", badges.COLOURS)
        self.assertIn("lynx", demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["lynx"], "Atari - Lynx")
        self.assertEqual(sorting.RELEASE_YEARS["lynx"], 1989)
        self.assertEqual(rom_places.systems_in("Atari Lynx"), {"lynx"})
        self.assertEqual((identify.FOLDER_ALIASES["atarilynx"], identify.systems_for_ext(".lnx")), ("lynx", ["lynx"]))
        self.assertNotIn(".lnx", identify.OTHER_EXTS)
        self.assertEqual(emulator_list.BY_ID["MEDNAFEN"].plays["lynx"], "-force_module lynx %ROM%")
        self.assertIn("lynx", dict(menus.SYSTEM_GROUPS)["Computers & handhelds"])

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("lynx")], ["handy", "mednafen_lynx"])
        self.assertIn("handy", cores.NAMES)

    def test_both_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            for rel in ("lynx/California Games (USA).lnx", "atarilynx/Chips Challenge (USA).lnx"):
                (roms / rel).parent.mkdir(parents=True, exist_ok=True)
                (roms / rel).write_bytes(b"x")
            lib = library.scan(roms, Path(tmp, "labels"))
        self.assertEqual(sorted(g.key for g in lib["lynx"]),
                         ["lynx:California Games (USA).lnx", "lynx:atarilynx/Chips Challenge (USA).lnx"])


class PcTests(unittest.TestCase):
    def test_handy_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with mock.patch.dict(os.environ, {"APPDATA": str(base), "ProgramFiles": str(base / "PF")}):
                for rel in ("RetroArch/retroarch.exe", "RetroArch/cores/handy_libretro.dll"):
                    p = base / "EmuDeck" / "Emulators" / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"")
                table = em.Table.builtin()
                finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
                self.assertTrue(em.resolve(table, "lynx", base / "a.lnx", finder).argv[2].endswith("handy_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
