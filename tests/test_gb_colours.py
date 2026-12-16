"""Game Boy colours on the GB / GBC / GBA per-system pages (2026-12-16): the knulli.conf keys Knulli's
configgen reads (libretroOptions.py): gb.gb_colorization (Gambatte), gbc.gbc_color_correction (Gambatte) +
gbc.color_correction (mGBA), gba.retroarchcore.mgba_color_correction (mGBA, written OFF when off)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import menus  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402


class GbColoursTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "knulli.conf"
        self.path.write_text("# comment\ngb.integerscale=1\n", encoding="utf-8")
        self.conf = BatoceraConf(self.path)
        self.app = SimpleNamespace(device=SimpleNamespace(conf=self.conf))

    def tearDown(self):
        self.tmp.cleanup()

    def row(self, sid):
        rows = menus.screen_colours(self.app, sid)
        self.assertEqual(len(rows), 1)
        return rows[0]

    def lines(self):
        return [l for l in self.path.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]

    def test_other_systems_get_no_row(self):
        for sid in ("nes", "snes", "nds", "psx"):
            self.assertEqual(menus.screen_colours(self.app, sid), [])

    def test_gb_palette(self):
        item = self.row("gb")
        self.assertEqual(item.get(), "")                       # Default (green) = no key
        item.set("GB - Pocket")
        self.assertIn("gb.gb_colorization=GB - Pocket", self.lines())
        self.assertEqual(self.conf.get("gb.gb_colorization"), "GB - Pocket")
        item.set("")
        self.assertEqual(self.lines(), ["gb.integerscale=1"])
        # every value is one Knulli's configgen accepts (es_features.yml choices)
        for value, _ in menus.GB_PALETTES:
            self.assertTrue(value == "" or value.startswith(("GB - ", "GBC - ")), value)

    def test_gb_keeps_a_palette_set_elsewhere(self):
        self.conf.set("gb.gb_colorization", "SGB - 1A")
        self.assertIn(("SGB - 1A", "SGB - 1A"), self.row("gb").options)

    def test_gbc_lcd_colours_sets_both_cores(self):
        item = self.row("gbc")
        self.assertFalse(item.get())
        item.set(True)
        self.assertIn("gbc.gbc_color_correction=always", self.lines())
        self.assertIn("gbc.color_correction=GBC", self.lines())
        self.assertTrue(self.row("gbc").get())
        item.set(False)
        self.assertEqual(self.lines(), ["gb.integerscale=1"])

    def test_gba_lcd_colours_writes_off_explicitly(self):
        item = self.row("gba")
        self.assertFalse(item.get())
        item.set(True)
        self.assertIn("gba.retroarchcore.mgba_color_correction=GBA", self.lines())
        self.assertTrue(self.row("gba").get())
        item.set(False)
        self.assertIn("gba.retroarchcore.mgba_color_correction=OFF", self.lines())
        self.assertFalse(self.row("gba").get())


if __name__ == "__main__":
    unittest.main()
