"""Virtual Boy (missing-systems group 4, 2026-11-30): its shelf on every build. Made-up files only."""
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


class VirtualBoyTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("virtualboy", [s.id for s in systems.for_build(build)], build)
        s = systems.BY_ID["virtualboy"]
        self.assertEqual(set(s.extensions), {".vb", ".vboy", ".zip", ".7z"})
        self.assertEqual(s.media, "vb")                                    # its own cart (owner's pick A, 2026-12-01)
        self.assertNotIn("virtualboy", STAND_IN)                             # and its own console icon
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("carts/vb.png", "consoles_drawn/virtualboy.png", "shells/vb.json", "console_shells/virtualboy.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("virtualboy", badges.COLOURS)
        self.assertIn("virtualboy", demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["virtualboy"], "Nintendo - Virtual Boy")
        self.assertEqual(sorting.RELEASE_YEARS["virtualboy"], 1995)
        self.assertEqual(rom_places.systems_in("Virtual Boy"), {"virtualboy"})
        self.assertEqual((identify.FOLDER_ALIASES["vb"], identify.systems_for_ext(".vb")), ("virtualboy", ["virtualboy"]))
        self.assertNotIn(".vb", identify.OTHER_EXTS)
        self.assertEqual(emulator_list.BY_ID["MEDNAFEN"].plays["virtualboy"], "-force_module vb %ROM%")
        group = dict(menus.SYSTEM_GROUPS)["Computers & handhelds"]
        self.assertEqual(group, ("c64", "pico8", "dos", "scummvm", "lynx", "wswanc", "virtualboy"))
        self.assertLessEqual(len(group), menus.GROUP_MAX)

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("virtualboy")], ["mednafen_vb"])
        self.assertIn("mednafen_vb", cores.NAMES)

    def test_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            (roms / "virtualboy").mkdir(parents=True)
            (roms / "virtualboy" / "Wario Land (USA).vb").write_bytes(b"x")
            lib = library.scan(roms, Path(tmp, "labels"))
        self.assertEqual([g.title for g in lib["virtualboy"]], ["Wario Land"])


class PcTests(unittest.TestCase):
    def test_beetle_vb_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with mock.patch.dict(os.environ, {"APPDATA": str(base), "ProgramFiles": str(base / "PF")}):
                for rel in ("RetroArch/retroarch.exe", "RetroArch/cores/mednafen_vb_libretro.dll"):
                    p = base / "EmuDeck" / "Emulators" / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"")
                table = em.Table.builtin()
                finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
                self.assertTrue(em.resolve(table, "virtualboy", base / "a.vb", finder).argv[2].endswith("mednafen_vb_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
