"""Sega Saturn (missing-systems group 2, 2026-11-30): its shelf on every build, a disc system, the Sega menu group.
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


class SaturnTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("saturn", [s.id for s in systems.for_build(build)], build)
        sat = systems.BY_ID["saturn"]
        self.assertEqual(set(sat.extensions), {".cue", ".ccd", ".m3u", ".chd", ".iso", ".mds", ".zip", ".7z"})
        self.assertEqual(sat.media, "cd")
        self.assertNotIn("saturn", STAND_IN)                                 # its own console icon (owner's pick A, 2026-12-01)
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("consoles_drawn/saturn.png", "console_shells/saturn.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("saturn", badges.COLOURS)
        self.assertIn("saturn", demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["saturn"], "Sega - Saturn")
        self.assertIn("saturn", scraper.DISC_SYSTEMS)
        self.assertEqual(sorting.RELEASE_YEARS["saturn"], 1994)
        self.assertEqual(rom_places.systems_in("Sega Saturn"), {"saturn"})
        self.assertEqual(identify.FOLDER_ALIASES["saturn"], "saturn")
        self.assertEqual(emulator_list.BY_ID["MEDNAFEN"].plays["saturn"], "-force_module ss %ROM%")

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("saturn")], ["yabasanshiro", "mednafen_saturn"])
        self.assertIn("yabasanshiro", cores.NAMES)

    def test_menu_groups_keep_seven_at_most(self):
        groups = dict(menus.SYSTEM_GROUPS)
        self.assertIn("saturn", groups["Sega"])
        self.assertLessEqual({"pcengine", "pcenginecd"}, set(groups["PlayStation & more"]))
        grouped = [sid for _, members in menus.SYSTEM_GROUPS for sid in members]
        self.assertEqual(len(grouped), len(set(grouped)))
        self.assertLessEqual(set(grouped), {s.id for s in systems.SYSTEMS})
        for _, members in menus.SYSTEM_GROUPS:
            self.assertLessEqual(len(members), menus.GROUP_MAX)

    def test_m3u_discs_are_one_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            (roms / "saturn").mkdir(parents=True)
            for name in ("Panzer (Disc 1).cue", "Panzer (Disc 2).cue", "Nights (USA).chd"):
                (roms / "saturn" / name).write_bytes(b"x")
            (roms / "saturn" / "Panzer.m3u").write_text("Panzer (Disc 1).cue\nPanzer (Disc 2).cue\n", encoding="utf-8")
            lib = library.scan(roms, Path(tmp, "labels"))
        self.assertEqual(sorted(g.path.name for g in lib["saturn"]), ["Nights (USA).chd", "Panzer.m3u"])


class PcTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")})
        env.start()
        self.addCleanup(env.stop)

    def test_cores_in_order(self):
        for rel in ("RetroArch/retroarch.exe", "RetroArch/cores/kronos_libretro.dll", "RetroArch/cores/yabasanshiro_libretro.dll"):
            p = self.base / "EmuDeck" / "Emulators" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        table = em.Table.builtin()
        finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
        self.assertTrue(em.resolve(table, "saturn", self.base / "a.cue", finder).argv[2].endswith("kronos_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
