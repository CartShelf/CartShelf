"""RetroArch MENU + button shortcuts as Knulli's hotkey_<button> options (cartshelf/shortcuts.py)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import shortcuts as sc  # noqa: E402


class Conf:
    def __init__(self, **lines):
        self.d = dict(lines)

    def get(self, key, default=""):
        return self.d.get(key, default)

    def set(self, key, value):
        if value in (None, ""):
            self.d.pop(key, None)
        else:
            self.d[key] = value
        return True


GAME = SimpleNamespace(system=SimpleNamespace(id="snes"), path=Path("/userdata/roms/snes/Boss (USA).zip"))


class Shortcuts(unittest.TestCase):
    def test_defaults_are_knullis(self):
        b = sc.effective(Conf(), "game", GAME)
        self.assertEqual(sc.words(b, "save"), "Y")
        self.assertEqual(sc.words(b, "slot"), "Up / Down")
        self.assertEqual(sc.words(b, "rewind"), "Left")
        self.assertFalse(any(sc.changed(b, r) for r, _, _ in sc.ROWS))

    def test_keys_per_scope(self):
        self.assertEqual(sc.prefix("all"), "global.")
        self.assertEqual(sc.prefix("system", GAME), "snes.")
        self.assertEqual(sc.prefix("game", GAME), 'snes["Boss (USA).zip"].')

    def test_game_over_system_over_global(self):
        conf = Conf(**{"global.hotkey_left": "l2", "snes.hotkey_left": "r2", 'snes["Boss (USA).zip"].hotkey_y': "pageup"})
        b = sc.effective(conf, "game", GAME)
        self.assertEqual(b["rewind"], "r2")
        self.assertEqual(b["save_state"], "pageup")
        self.assertEqual(sc.effective(conf, "all")["rewind"], "l2")

    def test_l1_r1_options_are_hotkey_l1_r1(self):
        """configgen reads hotkey_l1 / hotkey_r1 for the actions on pageup / pagedown (values stay pageup / pagedown)."""
        self.assertEqual(sc.option("pageup"), "hotkey_l1")
        self.assertEqual(sc.option("pagedown"), "hotkey_r1")
        self.assertEqual(sc.option("left"), "hotkey_left")
        b = sc.effective(Conf(**{"global.hotkey_l1": "left"}), "all")       # screenshot moved onto Left: rewind loses it
        self.assertEqual(b["screenshot"], "left")
        self.assertIsNone(b["rewind"])

    def test_something_stays_on_start(self):
        """configgen crashes (KeyError 'start') with nothing on START (SP 4): Quit to R2 puts the AI service there."""
        conf = Conf()
        b = sc.assign(conf, "quit", "r2", "game", GAME)
        self.assertEqual(b["exit_emulator"], "r2")
        self.assertEqual(b["ai_service"], "start")
        self.assertEqual(conf.get('snes["Boss (USA).zip"].hotkey_r1'), "start")
        sc.assign(conf, "quit", "start", "game", GAME)                 # back: the extra line goes
        self.assertNotIn('snes["Boss (USA).zip"].hotkey_r1', conf.d)
        self.assertEqual(conf.d, {})

    def test_knullis_conflict_rule(self):
        """configgen: the action that was on the new button loses it (rewind to Y: no save state)."""
        b = sc.resolve({"left": "y"})
        self.assertEqual(b["rewind"], "y")
        self.assertIsNone(b["save_state"])

    def test_assign_writes_one_line_and_rings(self):
        conf = Conf()
        b = sc.assign(conf, "rewind", "l2", "system", GAME)
        self.assertEqual(conf.d, {"snes.hotkey_left": "l2"})
        self.assertEqual(b["rewind"], "l2")
        self.assertTrue(sc.changed(b, "rewind"))
        self.assertIsNone(b["shader_prev"])     # Knulli drops what L2 did (shader back), as ES would

    def test_assign_swaps(self):
        conf = Conf()
        b = sc.assign(conf, "rewind", "y", "game", GAME)
        self.assertEqual((b["rewind"], b["save_state"]), ("y", "left"))
        self.assertEqual(sc.effective(conf, "game", GAME)["save_state"], "left")

    def test_back_to_default_clears_the_line(self):
        conf = Conf()
        sc.assign(conf, "rewind", "l2", "game", GAME)
        sc.assign(conf, "rewind", "left", "game", GAME)
        self.assertEqual(conf.d, {})

    def test_game_back_to_systems_choice(self):
        conf = Conf(**{"snes.hotkey_left": "l2"})
        sc.assign(conf, "rewind", "r2", "game", GAME)
        self.assertEqual(sc.effective(conf, "game", GAME)["rewind"], "r2")
        sc.assign(conf, "rewind", "l2", "game", GAME)
        self.assertEqual(conf.d, {"snes.hotkey_left": "l2"})

    def test_slot_pair(self):
        conf = Conf()
        b = sc.assign(conf, "slot", ("pageup", "pagedown"), "all")
        self.assertEqual(sc.words(b, "slot"), "L1 / R1")
        self.assertEqual(sc.taken_by_pair(b, "rewind", "pageup"), "Change slot")

    def test_reset(self):
        conf = Conf(**{"snes.hotkey_left": "l2", "snes.hotkey_y": "x", "global.hotkey_b": "select"})
        sc.reset(conf, "system", GAME)
        self.assertEqual(conf.d, {"global.hotkey_b": "select"})


if __name__ == "__main__":
    unittest.main()
