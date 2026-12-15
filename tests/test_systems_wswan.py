"""WonderSwan / Color (missing-systems group 4, 2026-11-30): one shelf (Knulli's wswanc, its wswan folder and ES-DE's
wonderswan / wonderswancolor folders) on every build. Made-up files only."""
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


class WonderSwanTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("wswanc", [s.id for s in systems.for_build(build)], build)
        s = systems.BY_ID["wswanc"]
        self.assertEqual(set(s.extensions), {".ws", ".wsc", ".pc2", ".zip", ".7z"})
        self.assertEqual((s.media, s.folders), ("wsc", ("wswan", "wonderswan", "wonderswancolor")))   # its own cart (2026-12-01)
        self.assertNotIn("wswanc", STAND_IN)                                 # and its own console icon
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("carts/wsc.png", "consoles_drawn/wswanc.png", "shells/wsc.json", "console_shells/wswanc.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("wswanc", badges.COLOURS)
        self.assertIn("wswanc", demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["wswanc"], "Bandai - WonderSwan Color")
        self.assertEqual(sorting.RELEASE_YEARS["wswanc"], 1999)
        self.assertEqual(rom_places.systems_in("WonderSwan Color"), {"wswanc"})
        self.assertEqual(identify.FOLDER_ALIASES["wonderswan"], "wswanc")
        self.assertEqual((identify.systems_for_ext(".ws"), identify.systems_for_ext(".wsc")), (["wswanc"], ["wswanc"]))
        self.assertEqual(emulator_list.BY_ID["MEDNAFEN"].plays["wswanc"], "-force_module wswan %ROM%")
        self.assertIn("wswanc", emulator_list.BY_ID["MESEN"].plays)
        self.assertIn("wswanc", dict(menus.SYSTEM_GROUPS)["Computers & handhelds"])

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("wswanc")], ["mednafen_wswan"])
        self.assertIn("mednafen_wswan", cores.NAMES)

    def test_all_folders_one_shelf(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            for rel in ("wswanc/Final Fantasy (Japan).wsc", "wswan/Gunpey (Japan).ws", "wonderswan/Klonoa (Japan).ws"):
                (roms / rel).parent.mkdir(parents=True, exist_ok=True)
                (roms / rel).write_bytes(b"x")
            lib = library.scan(roms, Path(tmp, "labels"))
        self.assertEqual(sorted(g.title for g in lib["wswanc"]), ["Final Fantasy", "Gunpey", "Klonoa"])


class PcTests(unittest.TestCase):
    def test_beetle_cygne_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with mock.patch.dict(os.environ, {"APPDATA": str(base), "ProgramFiles": str(base / "PF")}):
                for rel in ("RetroArch/retroarch.exe", "RetroArch/cores/mednafen_wswan_libretro.dll"):
                    p = base / "EmuDeck" / "Emulators" / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"")
                table = em.Table.builtin()
                finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
                self.assertTrue(em.resolve(table, "wswanc", base / "a.wsc", finder).argv[2].endswith("mednafen_wswan_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
