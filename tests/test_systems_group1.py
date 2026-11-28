"""Missing-systems group 1 (owner approved, 2026-11-22): Game Gear and Sega CD on the handheld and the PC.
Extensions are Knulli's (SP operator read es_systems.cfg, 2026-11-22) plus .zip / .7z. Made-up folders only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import library, scraper, sorting, systems
from cartshelf.pc import emulators as em


class SystemTests(unittest.TestCase):
    def test_on_every_build(self):
        for build in ("lite", "pc", "android"):
            ids = [s.id for s in systems.for_build(build)]
            self.assertIn("gamegear", ids, build)
            self.assertIn("segacd", ids, build)
        self.assertEqual(systems.SYSTEMS[-1].id, "ports")     # Ports stays last on the handheld

    def test_knulli_extensions(self):
        gg, scd = systems.BY_ID["gamegear"], systems.BY_ID["segacd"]
        self.assertEqual(set(gg.extensions), {".gg", ".bin", ".zip", ".7z"})
        self.assertEqual(set(scd.extensions), {".cue", ".iso", ".chd", ".m3u", ".zip", ".7z"})
        self.assertEqual(scd.folders, ("megacd",))             # ES-DE's name; Knulli has segacd only
        self.assertEqual((gg.media, scd.media), ("sms", "cd"))  # stand-in shapes until their own exist

    def test_sources_and_years(self):
        for sid in ("gamegear", "segacd"):
            self.assertIn(sid, scraper.SS_SYSTEMS)
            self.assertIn(sid, scraper.TGDB_PLATFORMS)
            self.assertIn(sid, scraper.LIBRETRO_SYSTEMS)
            self.assertIn(sid, sorting.RELEASE_YEARS)
        self.assertIn("segacd", scraper.DISC_SYSTEMS)
        self.assertNotIn("gamegear", scraper.DISC_SYSTEMS)

    def test_megacd_folder_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            for rel in ("gamegear/Sonic (USA).gg", "segacd/A (USA).cue", "megacd/B (Europe).chd"):
                (roms / rel).parent.mkdir(parents=True, exist_ok=True)
                (roms / rel).write_bytes(b"")
            lib = library.scan(roms, Path(tmp, "labels"))
            self.assertEqual([g.path.name for g in lib["gamegear"]], ["Sonic (USA).gg"])
            self.assertEqual(sorted(g.path.name for g in lib["segacd"]), ["A (USA).cue", "B (Europe).chd"])


class PcEmulatorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")})
        env.start()
        self.addCleanup(env.stop)

    def finder(self, *cores):
        for rel in ("RetroArch/retroarch.exe",) + tuple(f"RetroArch/cores/{c}_libretro.dll" for c in cores):
            p = self.base / "EmuDeck" / "Emulators" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        table = em.Table.builtin()
        return table, em.Finder(table, which=lambda name: None)

    def test_genesis_plus_gx_first(self):
        table, finder = self.finder("genesis_plus_gx", "gearsystem", "picodrive")
        for sid, rom in (("gamegear", "G.gg"), ("segacd", "S.cue")):
            L = em.resolve(table, sid, self.base / sid / rom, finder)
            self.assertEqual(L.argv[1], "-L")
            self.assertTrue(L.argv[2].endswith("genesis_plus_gx_libretro.dll"), sid)

    def test_second_cores(self):
        table, finder = self.finder("gearsystem", "picodrive")
        self.assertTrue(em.resolve(table, "gamegear", self.base / "G.gg", finder).argv[2].endswith(
            "gearsystem_libretro.dll"))
        self.assertTrue(em.resolve(table, "segacd", self.base / "S.cue", finder).argv[2].endswith(
            "picodrive_libretro.dll"))


if __name__ == "__main__":
    unittest.main()
