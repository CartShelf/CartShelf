"""Quick start (library_cache) on the PC build: store and newer-console games survive the round trip
(2026-11-22); the handheld's file format is unchanged."""
import json
import tempfile
import unittest
from pathlib import Path

from cartshelf import library_cache, systems
from cartshelf.library import Game, LinkGame


def system(sid):
    return next(s for s in (*systems.SYSTEMS, *systems.PC_SYSTEMS, *systems.PC_EMU_SYSTEMS) if s.id == sid)


class QuickStartPcTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "cache" / "library.json"
        self.roms, self.labels = Path(tmp.name) / "roms", Path(tmp.name) / "labels"

    def test_round_trip(self):
        art = Path("C:/Steam/appcache/librarycache/70/library_600x900.jpg")
        lib = {"steam": [LinkGame(system("steam"), Path("C:/Games/HL"), "Half-Life", art, "steam:70", "art",
                                  (("art", art),), uri="steam://rungameid/70")],
               "gc": [Game(system("gc"), self.roms / "gc" / "A.rvz", "A", None, "gc:A.rvz")],
               "gba": [Game(system("gba"), self.roms / "gba" / "B.gba", "B", None, "gba:B.gba")]}
        library_cache.save(self.path, lib, self.roms, self.labels)
        back = library_cache.load(self.path, self.roms, self.labels)
        self.assertIsNotNone(back)
        self.assertIsInstance(back["steam"][0], LinkGame)
        self.assertEqual(back["steam"][0].uri, "steam://rungameid/70")
        self.assertEqual(back["steam"][0].label, art)
        self.assertEqual(type(back["gc"][0]), Game)
        self.assertEqual(library_cache.signature(back), library_cache.signature(lib))

    def test_handheld_file_has_no_uri(self):
        lib = {"gba": [Game(system("gba"), self.roms / "gba" / "B.gba", "B", None, "gba:B.gba")]}
        library_cache.save(self.path, lib, self.roms, self.labels)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn("uri", data["systems"]["gba"][0])
        self.assertEqual(data["version"], library_cache.VERSION)

    def test_a_changed_link_counts_as_a_change(self):
        a = LinkGame(system("epic"), Path("C:/E/G"), "G", None, "epic:G", uri="x://1")
        b = LinkGame(system("epic"), Path("C:/E/G"), "G", None, "epic:G", uri="x://2")
        self.assertNotEqual(library_cache.signature({"epic": [a]}), library_cache.signature({"epic": [b]}))


if __name__ == "__main__":
    unittest.main()
