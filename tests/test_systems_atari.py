"""Atari 2600 and 7800 (missing-systems group 2, 2026-11-30): their shelves on every build, emulators and folder names.
Made-up files only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import badges, library, scraper, sorting, systems
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)
from cartshelf.consoles import STAND_IN
from cartshelf.pc import demo_games, emulator_list
from cartshelf.pc import emulators as em
from cartshelf.pc import rom_places
from romtools import identify


class AtariTests(unittest.TestCase):
    def test_on_every_build_with_their_own_art(self):
        for build in ("lite", "pc", "android"):
            ids = [s.id for s in systems.for_build(build)]
            self.assertIn("atari2600", ids, build)
            self.assertIn("atari7800", ids, build)
        a26, a78 = systems.BY_ID["atari2600"], systems.BY_ID["atari7800"]
        self.assertEqual(set(a26.extensions), {".a26", ".bin", ".zip", ".7z"})
        self.assertEqual(set(a78.extensions), {".a78", ".bin", ".zip", ".7z"})
        self.assertEqual((a26.media, a78.media), ("atari", "atari"))      # one Atari cart for both (owner's pick A, 2026-11-30)
        from pathlib import Path
        root = Path(systems.__file__).resolve().parent.parent / "assets"
        self.assertTrue((root / "carts" / "atari.png").is_file())
        for sid in ("atari2600", "atari7800"):
            self.assertNotIn(sid, STAND_IN)                                 # their own drawn console icons
            self.assertTrue((root / "consoles_drawn" / f"{sid}.png").is_file())
            self.assertIn(sid, badges.COLOURS)
            self.assertIn(sid, demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        from cartshelf import menus
        self.assertLessEqual({"atari2600", "atari7800"}, set(dict(menus.SYSTEM_GROUPS)["Arcade & more"]))
        self.assertEqual((scraper.LIBRETRO_SYSTEMS["atari2600"], scraper.LIBRETRO_SYSTEMS["atari7800"]),
                         ("Atari - 2600", "Atari - 7800"))
        self.assertEqual((sorting.RELEASE_YEARS["atari2600"], sorting.RELEASE_YEARS["atari7800"]), (1977, 1986))
        self.assertEqual(rom_places.systems_in("Atari 2600 roms"), {"atari2600"})
        self.assertEqual(rom_places.systems_in("Atari 7800"), {"atari7800"})
        self.assertEqual((identify.FOLDER_ALIASES["atari2600"], identify.FOLDER_ALIASES["a7800"]), ("atari2600", "atari7800"))
        self.assertEqual(identify.systems_for_ext(".a26"), ["atari2600"])     # ours now, not "another system's file"
        self.assertNotIn(".a78", identify.OTHER_EXTS)

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("atari2600")], ["stella"])
        self.assertEqual([c.core for c in android_emulators.choices("atari7800")], ["prosystem"])
        self.assertIn("stella", cores.NAMES)
        self.assertIn("prosystem", cores.NAMES)

    def test_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            for rel in ("atari2600/Pitfall (USA).a26", "atari7800/Joust (USA).a78", "atari7800/notes.txt"):
                (roms / rel).parent.mkdir(parents=True, exist_ok=True)
                (roms / rel).write_bytes(b"x")
            lib = library.scan(roms, Path(tmp, "labels"))
        self.assertEqual([g.title for g in lib["atari2600"]], ["Pitfall"])
        self.assertEqual([g.title for g in lib["atari7800"]], ["Joust"])


class PcTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")})
        env.start()
        self.addCleanup(env.stop)

    def finder(self, cores=(), places=None):
        for rel in ("RetroArch/retroarch.exe",) + tuple(f"RetroArch/cores/{c}_libretro.dll" for c in cores):
            p = self.base / "EmuDeck" / "Emulators" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        table = em.Table.builtin()
        return table, em.Finder(table, which=lambda name: None, places=places or (lambda name: []))

    def test_cores(self):
        table, finder = self.finder(("stella", "prosystem"))
        rom = self.base / "a.a26"
        self.assertTrue(em.resolve(table, "atari2600", rom, finder).argv[2].endswith("stella_libretro.dll"))
        self.assertTrue(em.resolve(table, "atari7800", rom, finder).argv[2].endswith("prosystem_libretro.dll"))

    def test_standalones(self):
        stella = self.base / "Emus" / "Stella.exe"
        stella.parent.mkdir(parents=True)
        stella.write_bytes(b"")
        table, finder = self.finder(places=lambda name: [stella] if name == "STELLA" else [])
        rom = self.base / "roms" / "atari2600" / "Pitfall (USA).a26"
        launch = em.resolve(table, "atari2600", rom, finder)
        self.assertEqual((launch.argv, launch.label), ([str(stella), str(rom)], "Stella (Standalone)"))
        self.assertIn("atari2600", emulator_list.BY_ID["ARES"].plays)

    def test_7800_mame_standalone(self):
        mame = self.base / "Emus" / "mame.exe"
        mame.parent.mkdir(parents=True)
        mame.write_bytes(b"")
        table, finder = self.finder(places=lambda name: [mame] if name == "MAME" else [])
        roms = self.base / "roms"
        rom = roms / "atari7800" / "Joust (USA).a78"
        launch = em.resolve(table, "atari7800", rom, finder, roms_dir=roms)
        self.assertEqual(launch.argv[3:], ["a7800", "-cart", str(rom)])


if __name__ == "__main__":
    unittest.main()
