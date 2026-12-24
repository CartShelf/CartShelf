"""layer.probe: does this handheld have a free hardware layer for the in-game menu? (owner 2026-12-15: "so that it works right
away, first try" on other Anbernics; asked at the first setup and again when the board / screen changes.) Against the pretend
display engine of test_ingame_layer, for the known H700 screens."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cartshelf.ingame import layer  # noqa: E402
from tests.test_ingame_layer import FakeKernel  # noqa: E402


class Probe(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.addCleanup(layer.SCREEN.__setitem__, 0, None)
        self.fb = os.path.join(self.d.name, "fb0")
        os.mkdir(self.fb)
        self.model = os.path.join(self.d.name, "model")
        self.saved = os.path.join(self.d.name, layer.SAVED_NAME)

    def device(self, model, fb, panel=None, rotate=0):
        """`fb` = fb0's visible mode; `panel` = what the screen layer reads back (default: the same)."""
        Path(self.model).write_bytes(model.encode() + b"\0")
        Path(self.fb, "modes").write_text("U:%dx%dp-60\n" % fb)
        Path(self.fb, "rotate").write_text("%d\n" % rotate)
        k = FakeKernel()
        k.screen = panel or fb
        return k

    def ask(self, k):
        return layer.probe(kernel=k, fb_sys=self.fb, saved=self.saved, models=(self.model,))

    def test_known_screens(self):
        for model, fb in (("Anbernic RG35XX-SP", (640, 480)), ("Anbernic RG35XX H", (640, 480)), ("Anbernic RG40XX V", (640, 480)),
                          ("Anbernic RG CubeXX", (720, 720)), ("Anbernic RG34XX-SP", (720, 480))):
            with self.subTest(model):
                k = self.device(model, fb)
                got = self.ask(k)
                self.assertTrue(got["ok"], got)
                self.assertEqual((got["w"], got["h"]), fb)
                self.assertFalse(k.on)                       # the test opening ends off ...
                self.assertTrue(k.all_back())               # ... and gives everything back
                self.assertTrue(all(f["enable"] for f in k.shown))

    def test_a_rotated_panel_uses_fb0(self):
        k = self.device("Anbernic RG28XX", (640, 480), panel=(480, 640))     # a portrait panel turned in software
        got = self.ask(k)
        self.assertFalse(got["ok"])
        self.assertIn("rotated or scaled", got["why"])
        self.assertNotIn("alloc", k.names())                 # nothing taken, nothing shown
        k = self.device("Anbernic RG28XX", (640, 480), rotate=1)
        os.remove(self.saved)
        self.assertIn("rotated", self.ask(k)["why"])

    def test_the_layer_in_use_or_refused_uses_fb0(self):
        k = self.device("Anbernic RG35XX-SP", (640, 480))
        k.on = True                                          # someone else has ch0 lyr0
        self.assertFalse(self.ask(k)["ok"])
        self.assertFalse(os.path.exists(self.saved))         # (not kept: only this once)
        k = self.device("Anbernic RG35XX-SP", (640, 480))
        k.fail = {"set_on"}
        got = self.ask(k)
        self.assertFalse(got["ok"])
        self.assertFalse(k.on)
        self.assertTrue(k.all_back())

    def test_a_no_for_want_of_memory_is_never_kept(self):
        """SP 4: one failed memory request on 2026-12-19 kept the menu on fb0 until 12-24."""
        k = self.device("Anbernic RG34XX-SP", (720, 480))
        key = layer.fingerprint(self.fb, (self.model,))
        Path(self.saved).write_text(json.dumps({"ok": False, "why": "ION alloc of 1384448 bytes failed", "key": key}))
        k.fail = {"alloc"}
        got = self.ask(k)                                    # the old answer isn't believed: asked, and no memory again
        self.assertFalse(got["ok"])
        self.assertIn("ION alloc", got["why"])
        self.assertFalse(os.path.exists(self.saved))
        self.assertTrue(self.ask(self.device("Anbernic RG34XX-SP", (720, 480)))["ok"])        # memory is there: yes, and kept
        self.assertTrue(json.loads(Path(self.saved).read_text())["ok"])

    def test_a_no_about_the_screen_is_kept(self):
        self.ask(self.device("Anbernic RG28XX", (640, 480), panel=(480, 640)))
        k = self.device("Anbernic RG28XX", (640, 480), panel=(480, 640))
        self.assertFalse(self.ask(k)["ok"])
        self.assertEqual(k.log, [])                          # the saved answer

    def test_no_display_engine(self):
        got = layer.probe(fb_sys=self.fb, saved=self.saved, disp=os.path.join(self.d.name, "none"), models=(self.model,))
        self.assertFalse(got["ok"])

    def test_saved_per_board_and_screen(self):
        k = self.device("Anbernic RG35XX-SP", (640, 480))
        self.assertTrue(self.ask(k)["ok"])
        self.assertTrue(json.loads(Path(self.saved).read_text())["ok"])
        k2 = self.device("Anbernic RG35XX-SP", (640, 480))
        self.ask(k2)
        self.assertEqual(k2.log, [])                         # the same board + screen: the saved answer, no probe
        k3 = self.device("Anbernic RG CubeXX", (720, 720))   # the card moved to another handheld: asked again
        got = self.ask(k3)
        self.assertEqual((got["w"], got["h"]), (720, 720))
        self.assertNotEqual(k3.log, [])
        layer.forget(self.saved)                             # a later failure: asked again
        self.assertFalse(os.path.exists(self.saved))


if __name__ == "__main__":
    unittest.main()
