"""knulli_pads: Knulli's es_input.cfg read into CartShelf's button map (2026-12-15)."""
import tempfile
import unittest
from pathlib import Path

from cartshelf import knulli_pads

# shaped like Batocera / Knulli's es_input.cfg (ids made up for the test)
SYSTEM = """<?xml version="1.0"?>
<inputList>
  <inputConfig type="keyboard" deviceName="Keyboard" deviceGUID="-1">
    <input name="a" type="key" id="13" value="1" />
  </inputConfig>
  <inputConfig type="joystick" deviceName="Anbernic RG34XX-SP Controller" deviceGUID="19000000010000000100000000010000">
    <input name="a" type="button" id="3" value="1" />
    <input name="b" type="button" id="4" value="1" />
    <input name="x" type="button" id="6" value="1" />
    <input name="y" type="button" id="5" value="1" />
    <input name="pageup" type="button" id="7" value="1" />
    <input name="pagedown" type="button" id="8" value="1" />
    <input name="l2" type="button" id="13" value="1" />
    <input name="r2" type="button" id="14" value="1" />
    <input name="select" type="button" id="9" value="1" />
    <input name="start" type="button" id="10" value="1" />
    <input name="hotkey" type="button" id="11" value="1" />
    <input name="up" type="hat" id="0" value="1" />
    <input name="right" type="hat" id="0" value="2" />
    <input name="down" type="hat" id="0" value="4" />
    <input name="left" type="hat" id="0" value="8" />
    <input name="joystick1up" type="axis" id="1" value="-1" />
  </inputConfig>
  <inputConfig type="joystick" deviceName="Anbernic RG35XX-SP Controller" deviceGUID="19000000010000000100000000010000">
    <input name="a" type="button" id="0" value="1" />
    <input name="b" type="button" id="1" value="1" />
    <input name="select" type="button" id="6" value="1" />
    <input name="start" type="button" id="7" value="1" />
    <input name="up" type="hat" id="0" value="1" />
    <input name="right" type="hat" id="0" value="2" />
    <input name="down" type="hat" id="0" value="4" />
    <input name="left" type="hat" id="0" value="8" />
  </inputConfig>
  <inputConfig type="joystick" deviceName="Half Pad" deviceGUID="aaaa">
    <input name="a" type="button" id="0" value="1" />
  </inputConfig>
</inputList>
"""


class KnulliPads(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.system = Path(self.dir.name) / "system.cfg"
        self.system.write_text(SYSTEM, encoding="utf-8")
        self.user = Path(self.dir.name) / "user.cfg"

    def tearDown(self):
        self.dir.cleanup()

    def test_signatures_and_names(self):
        m = knulli_pads.match("19000000010000000100000000010000", "Anbernic RG34XX-SP Controller", (self.system,))
        self.assertEqual(m["b3"], "a")
        self.assertEqual(m["b4"], "b")
        self.assertEqual(m["b7"], "l")
        self.assertEqual(m["b8"], "r")
        self.assertEqual(m["b11"], "menu")
        self.assertEqual(m["h0:up"], "up")
        self.assertEqual(m["h0:right"], "right")
        self.assertEqual(m["h0:down"], "down")
        self.assertEqual(m["h0:left"], "left")
        self.assertNotIn("a1:-", m)            # sticks aren't CartShelf actions

    def test_guid_case_and_name_fallback(self):
        m = knulli_pads.match("19000000010000000100000000010000".upper(), "Anbernic RG35XX-SP Controller", (self.system,))
        self.assertEqual(m["b0"], "a")
        self.assertIsNotNone(knulli_pads.match("ffff", "Anbernic RG34XX-SP Controller", (self.system,)))

    def test_shared_guid_goes_by_name(self):
        # every Anbernic pad has the same GUID: the RG35XX SP must get its own entry, not the RG34XX SP's
        m = knulli_pads.match("19000000010000000100000000010000", "Anbernic RG35XX-SP Controller", (self.system,))
        self.assertEqual(m["b0"], "a")
        self.assertNotIn("b3", m)
        # a pad with that GUID and a name nobody lists: the entries differ, so Button setup runs
        self.assertIsNone(knulli_pads.match("19000000010000000100000000010000", "Anbernic RG40XX Controller", (self.system,)))

    def test_no_sticks_still_complete(self):
        m = knulli_pads.match("", "Anbernic RG35XX-SP Controller", (self.system,))
        self.assertTrue(knulli_pads.complete(m))

    def test_unknown_or_incomplete_is_none(self):
        self.assertIsNone(knulli_pads.match("bbbb", "Some Pad", (self.system,)))
        self.assertIsNone(knulli_pads.match("aaaa", "Half Pad", (self.system,)))   # no D-pad / START: setup runs
        self.assertIsNone(knulli_pads.match("aaaa", "Half Pad", (Path(self.dir.name) / "missing.cfg",)))

    def test_user_file_first(self):
        self.user.write_text(SYSTEM.replace('name="a" type="button" id="3"', 'name="a" type="button" id="2"'),
                             encoding="utf-8")
        m = knulli_pads.match("19000000010000000100000000010000", "Anbernic RG34XX-SP Controller",
                              (self.user, self.system))
        self.assertEqual(m["b2"], "a")

    def test_broken_file(self):
        self.user.write_text("<inputList><inputConfig", encoding="utf-8")
        self.assertIsNone(knulli_pads.match("x", "y", (self.user,)))


if __name__ == "__main__":
    unittest.main()
