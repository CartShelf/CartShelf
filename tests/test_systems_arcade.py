"""Arcade (missing-systems group 2, plan of record A, 2026-11-22; built 2026-11-30): the fbneo and mame shelves, their
titles from short codes (arcade_names), BIOS sets hidden, the PC's emulators and folder names. Made-up files only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import library, menus, scraper, systems
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)
from cartshelf.pc import emulators as em
from cartshelf.pc import rom_places
from romtools import identify

NAMES = """<game><mamename>zapper</mamename><realname>Zapper &amp; Co (World 910522)</realname></game>
<game><mamename>zapperj</mamename><realname>Zapper &amp; Co (Japan)</realname></game>
<game><mamename>lonely</mamename><realname>Lonely Game (Rev 2)</realname></game>
"""
BIOSES = "<bios>odd_bios</bios>"
DEVICES = "<device>some_dev</device>"


def files(root: Path, *rels):
    for rel in rels:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"PK")


class SystemTests(unittest.TestCase):
    def test_two_shelves_on_every_build(self):
        for build in ("lite", "pc", "android"):
            ids = [s.id for s in systems.for_build(build)]
            self.assertIn("fbneo", ids, build)
            self.assertIn("mame", ids, build)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")       # Ports stays last on the handheld

    def test_shape_extensions_and_folders(self):
        fbneo, mame = systems.BY_ID["fbneo"], systems.BY_ID["mame"]
        self.assertEqual((fbneo.media, mame.media), ("pcb", "pcb"))        # the arcade game board (ec1d946)
        self.assertEqual((set(fbneo.extensions), set(mame.extensions)), ({".zip", ".7z"}, {".zip", ".7z"}))
        self.assertEqual(set(fbneo.folders), {"fba", "cps1", "cps2", "cps3", "cps"})
        self.assertEqual(mame.folders, ("arcade",))

    def test_art_sources_and_menu_group(self):
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["fbneo"], "FBNeo - Arcade Games")
        self.assertEqual(scraper.LIBRETRO_SYSTEMS["mame"], "MAME")
        self.assertNotIn("fbneo", scraper.DISC_SYSTEMS)
        self.assertLessEqual({"fbneo", "mame"}, set(dict(menus.SYSTEM_GROUPS)["Arcade & more"]))
        for _, members in menus.SYSTEM_GROUPS:
            self.assertLessEqual(len(members), menus.GROUP_MAX)


class ScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.roms = self.base / "roms"
        saved = list(library.ARCADE_LISTS)
        self.addCleanup(lambda: library.ARCADE_LISTS.__setitem__(slice(None), saved))
        library.ARCADE_LISTS[:] = []

    def scan(self):
        return library.scan(self.roms, self.base / "labels")

    def titles(self, lib, sid):
        return {g.key: g.title for g in lib.get(sid, [])}

    def test_titles_from_the_table_the_own_list_and_the_code(self):
        files(self.roms, "fbneo/sf2.zip", "fbneo/dkong.zip", "fbneo/zzqx.7z")
        got = self.titles(self.scan(), "fbneo")
        self.assertEqual(got, {"fbneo:sf2.zip": "Street Fighter II", "fbneo:dkong.zip": "Donkey Kong",
                               "fbneo:zzqx.7z": "ZZQX"})

    def test_gamelist_name_wins_unless_it_repeats_the_code(self):
        files(self.roms, "mame/sf2.zip", "mame/galaga.zip")
        (self.roms / "mame" / "gamelist.xml").write_text(
            "<gameList><game><path>./sf2.zip</path><name>My Street Fighter</name></game>"
            "<game><path>./galaga.zip</path><name>galaga</name></game></gameList>", encoding="utf-8")
        got = self.titles(self.scan(), "mame")
        self.assertEqual(got["mame:sf2.zip"], "My Street Fighter")
        self.assertEqual(got["mame:galaga.zip"], "Galaga")

    def test_bios_sets_hidden_and_extra_folders_keep_their_own_keys(self):
        files(self.roms, "fbneo/neogeo.zip", "fbneo/qsound.zip", "fbneo/mslug.zip", "cps2/sf2.zip", "fbneo/sf2.zip",
              "arcade/pacman.zip", "arcade/neogeo.zip")
        lib = self.scan()
        self.assertEqual(sorted(self.titles(lib, "fbneo")), ["fbneo:cps2/sf2.zip", "fbneo:mslug.zip", "fbneo:sf2.zip"])
        self.assertEqual(self.titles(lib, "mame"), {"mame:arcade/pacman.zip": "Pac-Man"})

    def test_a_bios_file_the_user_titled_stays(self):
        files(self.roms, "fbneo/neogeo.zip")
        (self.roms / "fbneo" / "gamelist.xml").write_text(
            "<gameList><game><path>./neogeo.zip</path><name>Neo Geo test menu</name></game></gameList>", encoding="utf-8")
        self.assertEqual(self.titles(self.scan(), "fbneo"), {"fbneo:neogeo.zip": "Neo Geo test menu"})

    def test_names_list_on_this_machine(self):
        mame = self.base / "ES-DE" / "resources" / "MAME"
        mame.mkdir(parents=True)
        (mame / "mamenames.xml").write_text(NAMES, encoding="utf-8")
        (mame / "mamebioses.xml").write_text(BIOSES, encoding="utf-8")
        (mame / "mamedevices.xml").write_text(DEVICES, encoding="utf-8")
        library.ARCADE_LISTS[:] = [mame / "mamenames.xml", mame / "mamebioses.xml", mame / "mamedevices.xml"]
        files(self.roms, "mame/zapper.zip", "mame/zapperj.zip", "mame/lonely.zip", "mame/odd_bios.zip", "mame/some_dev.zip")
        got = self.titles(self.scan(), "mame")
        self.assertEqual(got, {"mame:zapper.zip": "Zapper & Co (World 910522)",     # clones keep their tags
                               "mame:zapperj.zip": "Zapper & Co (Japan)",
                               "mame:lonely.zip": "Lonely Game"})                  # tags dropped when alone

    def test_other_systems_keep_file_name_titles(self):
        files(self.roms, "snes/sf2.zip")
        self.assertEqual(self.titles(self.scan(), "snes"), {"snes:sf2.zip": "sf2"})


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

    def test_cores_in_order(self):
        table, finder = self.finder(("fbneo", "mame2003_plus", "mame"))
        self.assertTrue(em.resolve(table, "fbneo", self.base / "sf2.zip", finder).argv[2].endswith("fbneo_libretro.dll"))
        self.assertTrue(em.resolve(table, "mame", self.base / "sf2.zip", finder).argv[2].endswith(
            "mame2003_plus_libretro.dll"))
        for core in ("mame2003_plus", "mame"):                     # only FinalBurn Neo left: mame sets go to it
            (self.base / "EmuDeck" / "Emulators" / "RetroArch" / "cores" / f"{core}_libretro.dll").unlink()
        table, finder = self.finder(("fbneo",))
        self.assertTrue(em.resolve(table, "mame", self.base / "sf2.zip", finder).argv[2].endswith("fbneo_libretro.dll"))

    def standalone(self, exe_name):
        exe = self.base / "Emus" / exe_name.split(".")[0] / exe_name
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        return exe

    def test_standalone_mame_gets_the_set_name_and_where_the_sets_are(self):
        exe = self.standalone("mame.exe")
        table, finder = self.finder(places=lambda name: [exe] if name == "MAME" else [])
        roms = self.base / "roms"
        rom = roms / "arcade" / "sf2.zip"
        launch = em.resolve(table, "mame", rom, finder, roms_dir=roms)
        self.assertEqual(launch.argv, [str(exe), "-rompath", f"{rom.parent}\\;{roms}\\mame", "sf2"])
        self.assertEqual((launch.cwd, launch.label), (str(exe.parent), "MAME (Standalone)"))

    def test_standalones_found_by_es_de_rules_and_named(self):
        from cartshelf.pc import emulator_list
        self.assertEqual(emulator_list.BY_ID["MAME"].plays, {})            # named only: their commands give a set name
        self.assertEqual(emulator_list.BY_ID["FINALBURN-NEO"].exes, ("fbneo64.exe", "fbneo.exe"))
        self.assertIn("path:mame.exe", em.DEFAULT_FIND["MAME"])
        self.assertIn("path:fbneo64.exe", em.DEFAULT_FIND["FINALBURN-NEO"])

    def test_their_icon_and_colours(self):
        from cartshelf import badges
        from cartshelf.consoles import SHARED, STAND_IN
        root = Path(__file__).resolve().parents[1]
        for sid in ("fbneo", "mame"):
            self.assertEqual(SHARED[sid], "arcade")                  # the arcade cabinet is their own icon (owner 2026-12-01)
            self.assertNotIn(sid, STAND_IN)
            self.assertTrue((root / "assets" / "consoles_drawn" / "arcade.png").is_file())
            self.assertIn(sid, badges.COLOURS)

    def test_standalone_finalburn_neo(self):
        exe = self.standalone("fbneo64.exe")
        table, finder = self.finder(places=lambda name: [exe] if name == "FINALBURN-NEO" else [])
        for sid in ("fbneo", "mame"):
            launch = em.resolve(table, sid, self.base / "roms" / sid / "mslug.zip", finder)
            self.assertEqual(launch.argv, [str(exe), "mslug"], sid)
            self.assertEqual(launch.label, "FinalBurn Neo (Standalone)")

    def test_nothing_installed_names_what_to_install(self):
        table, finder = self.finder()
        with self.assertRaises(em.Missing) as got:
            em.resolve(table, "fbneo", self.base / "sf2.zip", finder)
        self.assertIn("Install", str(got.exception))

    def test_folder_names(self):
        self.assertEqual(rom_places.systems_in("CPS2 roms"), {"fbneo"})
        self.assertEqual(rom_places.systems_in("FinalBurn Neo"), {"fbneo"})
        self.assertEqual(rom_places.systems_in("Arcade"), {"mame"})
        self.assertEqual(rom_places.systems_in("MAME 2003 Plus"), {"mame"})

    def test_setup_reads_esde_names_list_only_when_there(self):
        from cartshelf import pc
        from cartshelf.pc.esde import Install
        es = self.base / "ES-DE-app"
        data = self.base / "ES-DE"
        data.mkdir()
        cfg = mock.Mock(data_dir=self.base / "data", roms_dir=self.base / "roms")
        saved = list(library.ARCADE_LISTS)
        self.addCleanup(lambda: library.ARCADE_LISTS.__setitem__(slice(None), saved))
        quiet = [mock.patch("cartshelf.pc.steam_trailers.configure"), mock.patch("cartshelf.pc.epic_covers.configure"),
                 mock.patch("cartshelf.pc.emulator_places.warm"), mock.patch("cartshelf.pc.icons.refresh"),
                 mock.patch("cartshelf.pc.esde_install", return_value=Install(es, data)),
                 mock.patch("cartshelf.pc.esde.folders", return_value=(self.base / "none", self.base / "none2"))]
        for p in quiet:
            p.start()
            self.addCleanup(p.stop)
        pc.setup(cfg)
        self.assertEqual(library.ARCADE_LISTS, [])
        (es / "resources" / "MAME").mkdir(parents=True)
        (es / "resources" / "MAME" / "mamenames.xml").write_text(NAMES, encoding="utf-8")
        pc.setup(cfg)
        self.assertEqual([p.name for p in library.ARCADE_LISTS], ["mamenames.xml", "mamebioses.xml", "mamedevices.xml"])


class OtherBuildTests(unittest.TestCase):
    @needs_android
    def test_android_cores(self):
        from cartshelf.android import emulators as android_emulators
        self.assertEqual([c.core for c in android_emulators.choices("fbneo")], ["fbneo"])
        self.assertEqual([c.core for c in android_emulators.choices("mame")], ["mame2003_plus", "fbneo"])

    def test_rom_tools_folder_names(self):
        for folder, sid in (("fbneo", "fbneo"), ("fba", "fbneo"), ("cps1", "fbneo"), ("cps3", "fbneo"),
                            ("mame", "mame"), ("arcade", "mame")):
            self.assertEqual(identify.FOLDER_ALIASES[folder], sid)


if __name__ == "__main__":
    unittest.main()
