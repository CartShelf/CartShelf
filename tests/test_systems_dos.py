"""DOS (missing-systems group 4, 2026-11-30): its shelf on every build; Knulli's "<game>.pc" / ".dos" folders are one game
each (never walked into), zips and disc images too. Made-up files only."""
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


class DosTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("dos", [s.id for s in systems.for_build(build)], build)
        s = systems.BY_ID["dos"]
        self.assertEqual(set(s.extensions), {".pc", ".dos", ".zip", ".squashfs", ".dosz", ".m3u", ".iso", ".cue", ".7z"})
        self.assertEqual(s.media, "floppy")
        self.assertEqual(library.DIR_GAMES["dos"], (".pc", ".dos"))
        self.assertNotIn("dos", STAND_IN)                                    # its own console icon (owner OK, 2026-12-01)
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("consoles_drawn/dos.png", "console_shells/dos.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("dos", badges.COLOURS)
        self.assertIn("dos", demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["dos"], "DOS")
        self.assertEqual(sorting.RELEASE_YEARS["dos"], 1981)
        self.assertEqual(rom_places.systems_in("DOS games"), {"dos"})
        self.assertEqual(identify.FOLDER_ALIASES["dos"], "dos")
        self.assertIn("dos", dict(menus.SYSTEM_GROUPS)["Computers & handhelds"])

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("dos")], ["dosbox_pure"])
        self.assertIn("dosbox_pure", cores.NAMES)

    def test_game_folders_are_one_game_each(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            game = roms / "dos" / "miniputt.pc"
            game.mkdir(parents=True)
            for name in ("dosbox.bat", "MP.EXE", "MP.DAT"):
                (game / name).write_bytes(b"x")
            (roms / "dos" / "Keen.dos").mkdir()
            (roms / "dos" / "Doom (1993).zip").write_bytes(b"PK")
            (roms / "dos" / "loose").mkdir()
            (roms / "dos" / "loose" / "GAME.EXE").write_bytes(b"x")       # not Knulli's layout: no game
            lib = library.scan(roms, Path(tmp, "labels"))
        got = {g.key: g.title for g in lib["dos"]}
        self.assertEqual(got, {"dos:miniputt.pc": "miniputt", "dos:Keen.dos": "Keen", "dos:Doom (1993).zip": "Doom"})


class PcTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")})
        env.start()
        self.addCleanup(env.stop)

    def test_staging_mounts_the_game_folder(self):
        exe = self.base / "Emus" / "dosbox.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        table = em.Table.builtin()
        finder = em.Finder(table, which=lambda name: None, places=lambda name: [exe] if name == "DOSBOX-STAGING" else [])
        rom = self.base / "roms" / "dos" / "miniputt.pc"
        launch = em.resolve(table, "dos", rom, finder)
        self.assertEqual((launch.argv, launch.cwd, launch.label), ([str(exe), str(rom)], str(rom.parent), "DOSBox Staging (Standalone)"))
        self.assertIn("dos", emulator_list.BY_ID["DOSBOX-X"].plays)

    def test_pure_core_first(self):
        for rel in ("RetroArch/retroarch.exe", "RetroArch/cores/dosbox_pure_libretro.dll"):
            p = self.base / "EmuDeck" / "Emulators" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        table = em.Table.builtin()
        finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
        self.assertTrue(em.resolve(table, "dos", self.base / "a.zip", finder).argv[2].endswith("dosbox_pure_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
