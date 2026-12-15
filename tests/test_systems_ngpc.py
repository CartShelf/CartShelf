"""Neo Geo Pocket / Color (missing-systems group 2, 2026-11-30): one shelf (Knulli's ngpc, also ES-DE's ngp folder) on every
build. Made-up files only."""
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


class NgpcTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("ngpc", [s.id for s in systems.for_build(build)], build)
        s = systems.BY_ID["ngpc"]
        self.assertEqual(set(s.extensions), {".ngc", ".ngp", ".zip", ".7z"})
        self.assertEqual((s.media, s.folders), ("ngpc", ("ngp",)))          # its own cart (owner's pick A, 2026-12-01)
        self.assertNotIn("ngpc", STAND_IN)                                   # and its own console icon
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("carts/ngpc.png", "consoles_drawn/ngpc.png", "shells/ngpc.json", "console_shells/ngpc.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("ngpc", badges.COLOURS)
        self.assertIn("ngpc", demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["ngpc"], "SNK - Neo Geo Pocket Color")
        self.assertEqual(sorting.RELEASE_YEARS["ngpc"], 1999)
        self.assertEqual(rom_places.systems_in("Neo Geo Pocket Color"), {"ngpc"})
        self.assertEqual(rom_places.systems_in("Neo Geo"), {"neogeo"})              # the big one stays the big one
        self.assertEqual((identify.FOLDER_ALIASES["ngp"], identify.systems_for_ext(".ngc")), ("ngpc", ["ngpc"]))
        self.assertNotIn(".ngp", identify.OTHER_EXTS)
        self.assertEqual(emulator_list.BY_ID["MEDNAFEN"].plays["ngpc"], "-force_module ngp %ROM%")
        self.assertIn("ngpc", dict(menus.SYSTEM_GROUPS)["Arcade & more"])

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("ngpc")], ["mednafen_ngp", "race"])
        self.assertIn("race", cores.NAMES)

    def test_both_folders_one_shelf(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            for rel in ("ngpc/Metal Slug 2nd Mission (World).ngc", "ngp/King of Fighters R-1 (Japan).ngp"):
                (roms / rel).parent.mkdir(parents=True, exist_ok=True)
                (roms / rel).write_bytes(b"x")
            lib = library.scan(roms, Path(tmp, "labels"))
        self.assertEqual(sorted(g.key for g in lib["ngpc"]),
                         ["ngpc:Metal Slug 2nd Mission (World).ngc", "ngpc:ngp/King of Fighters R-1 (Japan).ngp"])


class PcTests(unittest.TestCase):
    def test_neopop_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with mock.patch.dict(os.environ, {"APPDATA": str(base), "ProgramFiles": str(base / "PF")}):
                for rel in ("RetroArch/retroarch.exe", "RetroArch/cores/mednafen_ngp_libretro.dll", "RetroArch/cores/race_libretro.dll"):
                    p = base / "EmuDeck" / "Emulators" / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"")
                table = em.Table.builtin()
                finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
                self.assertTrue(em.resolve(table, "ngpc", base / "a.ngc", finder).argv[2].endswith("mednafen_ngp_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
