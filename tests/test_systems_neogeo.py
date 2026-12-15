"""Neo Geo (missing-systems group 2, 2026-11-30): its own shelf on every build; its sets are short codes, so the arcade titles
apply and neogeo.zip (the BIOS) is hidden. Made-up files only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import arcade_names, badges, library, menus, scraper, sorting, systems
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)
from cartshelf.consoles import STAND_IN
from cartshelf.pc import demo_games
from cartshelf.pc import emulators as em
from cartshelf.pc import rom_places
from romtools import identify


class NeoGeoTests(unittest.TestCase):
    def test_on_every_build_with_its_own_art(self):
        for build in ("lite", "pc", "android"):
            self.assertIn("neogeo", [s.id for s in systems.for_build(build)], build)
        ng = systems.BY_ID["neogeo"]
        self.assertEqual((ng.media, set(ng.extensions)), ("neogeo", {".zip", ".7z"}))     # its own cart (owner's pick A, 2026-11-30)
        self.assertNotIn("neogeo", STAND_IN)                                                # and its own console icon
        root = Path(__file__).resolve().parent.parent / "assets"
        for f in ("carts/neogeo.png", "consoles_drawn/neogeo.png", "shells/neogeo.json", "console_shells/neogeo.json"):
            self.assertTrue((root / f).is_file(), f)
        self.assertIn("neogeo", badges.COLOURS)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")

    def test_lists(self):
        self.assertIn("neogeo", arcade_names.SYSTEMS)
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["neogeo"], "SNK - Neo Geo")
        self.assertEqual(sorting.RELEASE_YEARS["neogeo"], 1990)
        self.assertIn("neogeo", dict(menus.SYSTEM_GROUPS)["Arcade & more"])
        self.assertIn("neogeo", demo_games.GAMES)
        self.assertEqual(identify.FOLDER_ALIASES["neogeo"], "neogeo")
        self.assertEqual(rom_places.systems_in("Neo Geo MVS"), {"neogeo"})
        self.assertEqual(rom_places.systems_in("neogeo roms"), {"neogeo"})

    @needs_android
    def test_android_lists(self):
        from cartshelf.android import cores, emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("neogeo")], ["fbneo", "geolith"])
        self.assertIn("geolith", cores.NAMES)

    def test_titles_and_the_bios_hidden(self):
        saved = list(library.ARCADE_LISTS)
        self.addCleanup(lambda: library.ARCADE_LISTS.__setitem__(slice(None), saved))
        library.ARCADE_LISTS[:] = []
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            (roms / "neogeo").mkdir(parents=True)
            for name in ("neogeo.zip", "mslug.zip", "zzqx.zip"):
                (roms / "neogeo" / name).write_bytes(b"PK")
            lib = library.scan(roms, Path(tmp, "labels"))
        self.assertEqual({g.key: g.title for g in lib["neogeo"]},
                         {"neogeo:mslug.zip": "Metal Slug", "neogeo:zzqx.zip": "ZZQX"})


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

    def test_fbneo_first_then_geolith(self):
        table, finder = self.finder(("fbneo", "geolith"))
        self.assertTrue(em.resolve(table, "neogeo", self.base / "mslug.zip", finder).argv[2].endswith("fbneo_libretro.dll"))
        (self.base / "EmuDeck" / "Emulators" / "RetroArch" / "cores" / "fbneo_libretro.dll").unlink()
        table, finder = self.finder(("geolith",))
        self.assertTrue(em.resolve(table, "neogeo", self.base / "mslug.zip", finder).argv[2].endswith("geolith_libretro.dll"))

    def test_standalone_mame_looks_in_the_neogeo_folder(self):
        exe = self.base / "Emus" / "mame" / "mame.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        table, finder = self.finder(places=lambda name: [exe] if name == "MAME" else [])
        roms = self.base / "roms"
        rom = roms / "neogeo" / "mslug.zip"
        launch = em.resolve(table, "neogeo", rom, finder, roms_dir=roms)
        self.assertEqual(launch.argv[-1], "mslug")
        self.assertTrue(launch.argv[2].endswith("neogeo"), launch.argv)


if __name__ == "__main__":
    unittest.main()
