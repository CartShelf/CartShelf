"""ScummVM (missing-systems group 4, 2026-11-30): its shelf on every build, a game = its folder's .scummvm file, titled by
the folder; the menus' 5th group and the PC colour page's "Newer consoles" row. Made-up files only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import badges, library, menus, scraper, systems
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)
from cartshelf.consoles import STAND_IN
from cartshelf.pc import demo_games
from cartshelf.pc import emulators as em
from cartshelf.pc import rom_places
from romtools import identify


class ScummvmTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("scummvm", [s.id for s in systems.for_build(build)], build)
        s = systems.BY_ID["scummvm"]
        self.assertEqual(set(s.extensions), {".scummvm", ".svm", ".squashfs"})
        self.assertEqual(s.media, "floppy")
        self.assertNotIn("scummvm", STAND_IN)                                    # its own console icon (owner OK, 2026-12-01)
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("consoles_drawn/scummvm.png", "console_shells/scummvm.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("scummvm", badges.COLOURS)
        self.assertIn("scummvm", demo_games.GAMES)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["scummvm"], "ScummVM")
        self.assertEqual(rom_places.systems_in("ScummVM games"), {"scummvm"})
        self.assertEqual(identify.FOLDER_ALIASES["scummvm"], "scummvm")

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("scummvm")], ["scummvm"])
        self.assertEqual(cores.NAMES["scummvm"], "ScummVM")

    def test_a_game_is_its_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            game = roms / "scummvm" / "Broken Sword"
            game.mkdir(parents=True)
            for name in ("sword1.scummvm", "SWORD.CLU", "MUSIC.DAT"):
                (game / name).write_bytes(b"x")
            (roms / "scummvm" / "monkey.squashfs").write_bytes(b"x")
            lib = library.scan(roms, Path(tmp, "labels"))
        got = {g.key: g.title for g in lib["scummvm"]}
        self.assertEqual(got, {"scummvm:Broken Sword/sword1.scummvm": "Broken Sword", "scummvm:monkey.squashfs": "monkey"})

    def test_the_fifth_group(self):
        groups = dict(menus.SYSTEM_GROUPS)
        self.assertEqual(groups["Computers & handhelds"][:4], ("c64", "pico8", "dos", "scummvm"))
        self.assertEqual(groups["PlayStation & more"], ("psx", "psp", "pcengine", "pcenginecd", "ports"))
        for _, members in menus.SYSTEM_GROUPS:
            self.assertLessEqual(len(members), menus.GROUP_MAX)


class PcTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")})
        env.start()
        self.addCleanup(env.stop)

    def test_standalone_in_the_games_folder_with_its_short_name(self):
        exe = self.base / "EmuDeck" / "Emulators" / "ScummVM" / "scummvm.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        table = em.Table.builtin()
        finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
        rom = self.base / "roms" / "scummvm" / "Broken Sword" / "sword1.scummvm"
        launch = em.resolve(table, "scummvm", rom, finder)
        self.assertEqual((launch.argv, launch.cwd, launch.label), ([str(exe), "sword1"], str(rom.parent), "ScummVM (Standalone)"))

    def test_core_first(self):
        for rel in ("RetroArch/retroarch.exe", "RetroArch/cores/scummvm_libretro.dll"):
            p = self.base / "EmuDeck" / "Emulators" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        table = em.Table.builtin()
        finder = em.Finder(table, which=lambda name: None, places=lambda name: [])
        self.assertTrue(em.resolve(table, "scummvm", self.base / "a.scummvm", finder).argv[2].endswith("scummvm_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
