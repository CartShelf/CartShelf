"""ES-DE downloaded_media and gamelists as PC-only label / title sources (PC/Lite split step 13, 2026-11-22)."""
import tempfile
import unittest
from pathlib import Path

from cartshelf import library


class EsdeMediaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b = Path(tmp.name)
        self.roms, self.labels = b / "roms", b / "data" / "labels"
        (self.roms / "gba" / "sub").mkdir(parents=True)
        (self.roms / "gba" / "Game One.gba").write_bytes(b"")
        (self.roms / "gba" / "sub" / "Two.gba").write_bytes(b"")
        self.media = b / "downloaded_media"
        for rel in ("gba/covers/Game One.png", "gba/labels/sub/Two.jpg", "gba/videos/sub/Two.mp4"):
            (self.media / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.media / rel).write_bytes(b"x")
        self.lists = b / "gamelists"
        (self.lists / "gba").mkdir(parents=True)
        (self.lists / "gba" / "gamelist.xml").write_text(
            '<?xml version="1.0"?>\n<alternativeEmulator><label>mGBA</label></alternativeEmulator>\n'
            '<gameList><game><path>./Game One.gba</path><name>Game One: Deluxe</name></game></gameList>\n',
            encoding="utf-8")
        self.addCleanup(self.clear)

    def clear(self):
        library.EXTRA_MEDIA[:] = []
        library.EXTRA_GAMELISTS[:] = []

    def games(self):
        return {g.path.name: g for g in library.scan(self.roms, self.labels)["gba"]}

    def test_handheld_ignores_es_de(self):
        g = self.games()
        self.assertIsNone(g["Game One.gba"].label)
        self.assertIsNone(g["Two.gba"].video)
        self.assertEqual(g["Game One.gba"].title, "Game One")

    def test_pc_reads_es_de(self):
        library.EXTRA_MEDIA[:] = [self.media]
        library.EXTRA_GAMELISTS[:] = [self.lists]
        g = self.games()
        self.assertEqual((g["Game One.gba"].label_kind, g["Game One.gba"].label.name), ("art", "Game One.png"))
        self.assertEqual(g["Game One.gba"].title, "Game One: Deluxe")
        self.assertEqual((g["Two.gba"].label_kind, g["Two.gba"].label.name), ("label", "Two.jpg"))
        self.assertEqual(g["Two.gba"].video.name, "Two.mp4")          # ES-DE's video snap
        self.assertIsNone(g["Game One.gba"].video)

    def test_own_gamelist_wins(self):
        (self.roms / "gba" / "gamelist.xml").write_text(
            '<gameList><game><path>./Game One.gba</path><name>Local Name</name></game></gameList>', encoding="utf-8")
        library.EXTRA_GAMELISTS[:] = [self.lists]
        self.assertEqual(self.games()["Game One.gba"].title, "Local Name")


if __name__ == "__main__":
    unittest.main()
