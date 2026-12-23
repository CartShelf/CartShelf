"""knulli_pads: Knulli's es_input.cfg read into CartShelf's button map (2026-12-15)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        # every Anbernic pad has the same GUID: the RG35XX SP must get its own entry, not the RG SP's
        m = knulli_pads.match("19000000010000000100000000010000", "Anbernic RG35XX-SP Controller", (self.system,))
        self.assertEqual(m["b0"], "a")
        self.assertNotIn("b3", m)
        # a pad with that GUID and a name nobody lists: the entries differ, so Button setup runs
        self.assertIsNone(knulli_pads.match("19000000010000000100000000010000", "Anbernic RG40XX Controller", (self.system,)))

    def test_x_and_y_put_right(self):
        name = "Anbernic RG35XX-SP Controller"
        at = SYSTEM.index(name)
        wrong = SYSTEM[:at] + SYSTEM[at:].replace('<input name="select" type="button" id="6" value="1" />', """<input name="x" type="button" id="6" value="1" />
    <input name="y" type="button" id="5" value="1" /><input name="select" type="button" id="9" value="1" />""", 1)
        self.system.write_text(wrong, encoding="utf-8")
        m = knulli_pads.match("", name, (self.system,))
        self.assertEqual((m["b5"], m["b6"], m["b0"], m["b9"]), ("x", "y", "a", "select"))
        # another pad with the same numbers, and an entry that is right already: as they are
        self.assertEqual(knulli_pads.match("", "Anbernic RG34XX-SP Controller", (self.system,))["b6"], "x")
        self.system.write_text(wrong.replace('"x" type="button" id="6"', '"q" type="button" id="6"').replace('"y" type="button" id="5"', '"x" type="button" id="5"')
                               .replace('"q" type="button" id="6"', '"y" type="button" id="6"'), encoding="utf-8")
        self.assertEqual(knulli_pads.match("", name, (self.system,))["b5"], "x")
        # the user's own file: someone pressed the buttons
        self.user.write_text(wrong, encoding="utf-8")
        with mock.patch.object(knulli_pads, "USER_FILE", self.user):
            self.assertEqual(knulli_pads.match("", name, (self.user,))["b6"], "x")

    def test_a_saved_map_is_put_right_once(self):
        pad = mock.Mock()
        pad.get_name.return_value = "Anbernic RG35XX-SP Controller"
        saved = {"b3": "a", "b4": "b", "b5": "y", "b6": "x"}
        now = knulli_pads.mend(saved, [pad])
        self.assertEqual(now, {"b3": "a", "b4": "b", "b5": "x", "b6": "y"})
        self.assertIsNone(knulli_pads.mend(now, [pad]))
        self.assertIsNone(knulli_pads.mend(saved, [pad, pad]))
        pad.get_name.return_value = "Anbernic RG34XX-SP Controller"
        self.assertIsNone(knulli_pads.mend(saved, [pad]))

    def test_a_swap_made_on_purpose_stays(self):
        """Button setup with X and Y swapped gives the very map the old version took from the wrong entry: it is never swapped back."""
        from types import SimpleNamespace
        from cartshelf.app import App
        from cartshelf.state import State
        pad = mock.Mock()
        pad.get_name.return_value = "Anbernic RG35XX-SP Controller"
        path = Path(self.system).parent / "state.json"
        wrong, right = {"b3": "a", "b4": "b", "b5": "y", "b6": "x"}, {"b3": "a", "b4": "b", "b5": "x", "b6": "y"}

        def start(pads=(pad,)):
            app = SimpleNamespace(state=State.load(path), input=SimpleNamespace(joy_map={}, joysticks=list(pads)))
            return App._mend_buttons(app), State.load(path)
        State(joy_map=dict(wrong), path=path).save()                # as an earlier version left it
        self.assertFalse(start((pad, pad))[1].xy_right)             # two pads: not looked at yet
        done, state = start()
        self.assertEqual((done, state.joy_map, state.xy_right), (True, right, True))
        state.joy_map = dict(wrong)                                 # swapped on purpose
        state.save()
        for _ in range(3):
            done, state = start()
            self.assertEqual((done, state.joy_map), (False, wrong))
        State(joy_map=dict(right), path=path).save()                # pressed the right way round in an earlier version: left alone,
        self.assertEqual(start()[1].joy_map, right)                 # and settled too
        state = State.load(path)
        self.assertTrue(state.xy_right)

    def test_button_setup_settles_it(self):
        from types import SimpleNamespace
        from cartshelf.app import App
        from cartshelf.state import State
        path = Path(self.system).parent / "state.json"
        wrong = {"b3": "a", "b4": "b", "b5": "y", "b6": "x"}
        app = SimpleNamespace(wizard=SimpleNamespace(step=0, steps=[("x", "X")], map=dict(wrong)), pads=None, state=State(path=path),
                              input=SimpleNamespace(joy_map={}), notify=lambda *_: None)
        App._wizard_next(app, 0.0)
        state = State.load(path)
        self.assertEqual((state.joy_map, state.xy_right), (wrong, True))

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
