"""library.scan sources, LinkGame and systems.for_build (PC/Lite split step 3, 2026-11-22)."""
import dataclasses
import tempfile
import unittest
from pathlib import Path

from cartshelf import launcher, library, library_cache, systems
from cartshelf.library import Game, LinkGame


class SourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.roms = Path(tmp.name, "roms")
        (self.roms / "gba").mkdir(parents=True)
        (self.roms / "gba" / "A.gba").write_bytes(b"")
        self.labels = Path(tmp.name, "labels")

    def steam(self):
        sys_ = next(s for s in systems.PC_SYSTEMS if s.id == "steam")
        return {"steam": [LinkGame(sys_, Path("C:/Games/X"), "X", None, "steam:70", uri="steam://rungameid/70")]}

    def test_no_sources_is_the_old_scan(self):
        lib = library.scan(self.roms, self.labels)
        self.assertEqual(list(lib), ["gba"])

    def test_source_games_are_added(self):
        lib = library.scan(self.roms, self.labels, sources=[self.steam])
        self.assertEqual(sorted(lib), ["gba", "steam"])
        self.assertEqual(launcher.plan(None, lib["steam"][0]), [launcher.OPEN_URI, "steam://rungameid/70"])

    def test_failing_source_is_skipped(self):
        def broken():
            raise ValueError("bad vdf")
        lib = library.scan(self.roms, self.labels, sources=[broken, self.steam])
        self.assertEqual(sorted(lib), ["gba", "steam"])

    def test_game_fields_and_cache_format_unchanged(self):
        # the handheld's library.json must stay readable: Game itself gained nothing
        self.assertEqual([f.name for f in dataclasses.fields(Game)],
                         ["system", "path", "title", "label", "key", "label_kind", "choices", "year", "video"])
        self.assertEqual(library_cache.FIELDS[-1], "video")

    def test_pc_consoles_scanned_only_when_asked(self):
        (self.roms / "gc").mkdir()
        (self.roms / "gc" / "B.rvz").write_bytes(b"")
        (self.roms / "switch" / "Some Dlc").mkdir(parents=True)
        (self.roms / "switch" / "C.nsp").write_bytes(b"")
        (self.roms / "switch" / "Some Dlc" / "D.nsp").write_bytes(b"")
        self.assertEqual(sorted(library.scan(self.roms, self.labels)), ["gba"])
        lib = library.scan(self.roms, self.labels, systems=systems.for_build("pc"))
        self.assertEqual(sorted(lib), ["gba", "gc", "switch"])
        self.assertEqual([g.path.name for g in lib["switch"]], ["C.nsp"])   # DLC folders skipped

    def test_ps3_folder_is_one_game(self):
        # ES-DE's "directories interpreted as files": a disc kept as a folder named "<name>.ps3" (user guide)
        disc = self.roms / "ps3" / "Big Game.ps3" / "PS3_GAME" / "USRDIR"
        disc.mkdir(parents=True)
        (disc / "EBOOT.BIN").write_bytes(b"")
        (self.roms / "ps3" / "Other.iso").write_bytes(b"")
        lib = library.scan(self.roms, self.labels, systems=systems.for_build("pc"))
        games = {g.path.name: g for g in lib["ps3"]}
        self.assertEqual(sorted(games), ["Big Game.ps3", "Other.iso"])
        self.assertTrue(games["Big Game.ps3"].path.is_dir())
        self.assertEqual(games["Big Game.ps3"].title, "Big Game")

    def test_builds(self):
        self.assertEqual(systems.for_build("lite"), systems.SYSTEMS)
        pc = [s.id for s in systems.for_build("pc")]
        self.assertEqual(pc[:3], ["steam", "epic", "minecraft"])
        self.assertTrue(set(s.id for s in systems.SYSTEMS) - {"ports"} <= set(pc))
        self.assertNotIn("ports", pc)                      # PortMaster: handheld only
        self.assertIn("ports", [s.id for s in systems.for_build("lite")])
        self.assertFalse({"steam", "epic", "minecraft"} & set(systems.BY_ID))
        self.assertEqual(pc[-8:], ["ps2", "gc", "wii", "wiiu", "ps3", "n3ds", "switch", "xbox"])   # + 3DS (2026-11-22)
        self.assertFalse({"ps2", "gc", "switch"} & {s.id for s in systems.for_build("lite")})

    def test_android_build(self):
        """A4 (Android session, 2026-11-23): the PC's list minus the store shelves; the handheld's list unchanged."""
        android = [s.id for s in systems.for_build("android")]
        pc = [s.id for s in systems.for_build("pc")]
        self.assertEqual(android, [i for i in pc if i not in ("steam", "epic", "minecraft", "riot")])
        self.assertNotIn("ports", android)
        self.assertIn("n3ds", android)
        self.assertEqual(systems.for_build("lite"), systems.SYSTEMS)
        self.assertEqual(systems.for_build("anything-else"), systems.SYSTEMS)


if __name__ == "__main__":
    unittest.main()
