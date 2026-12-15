"""Button setup on the handheld: hold START 2 s to leave it (owner's pick, 2026-12-06, beta batch 2; wizard_hold.py).
The random-press run found only a keyboard key could leave it. A hold keeps the old buttons and saves nothing; a short
START press still maps; the optional steps' waits and the keyboard's cancel work as before."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import ui, wizard_hold  # noqa: E402
from cartshelf.app import App, Wizard  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.state import State  # noqa: E402

OLD = {"h0:up": "up", "h0:down": "down", "h0:left": "left", "h0:right": "right", "b0": "a", "b1": "b", "b2": "x",
       "b3": "y", "b4": "l", "b5": "r", "b6": "l2", "b7": "r2", "b8": "select", "b9": "start", "b10": "menu"}
START = 9


def down(button):
    return pygame.event.Event(pygame.JOYBUTTONDOWN, button=button, instance_id=0, joy=0)


def up(button):
    return pygame.event.Event(pygame.JOYBUTTONUP, button=button, instance_id=0, joy=0)


class HoldStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "A.nes").write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"
        self.app = App(load_config(str(roms), str(self.data), dry_run=True, windowed=True, profile="rg34xx-sp"),
                       headless=True)
        self.app.state.joy_map = dict(OLD)
        self.app.input.joy_map = dict(OLD)
        self.app.state.save()
        self.saved = (self.data / "state.json").read_bytes()
        self.t = 1000.0

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def at(self, s):
        self.t += s
        self.app.update(1 / 60, self.t)

    def tap(self, button, hold=0.1):
        self.app.wizard_event(down(button), self.t)
        self.at(hold)
        if self.app.wizard is not None:                     # (as App.handle: the setup's events only while it is on)
            self.app.wizard_event(up(button), self.t)
        self.at(0.3)                                        # past the step's 0.25 s of ignored presses

    def assert_kept(self):
        self.assertEqual(self.app.state.joy_map, OLD)
        self.assertEqual(self.app.input.joy_map, OLD)
        self.assertEqual((self.data / "state.json").read_bytes(), self.saved)     # nothing saved
        self.assertEqual(State.load(self.data / "state.json").joy_map, OLD)

    # -- a 2 s hold leaves --------------------------------------------------------------------------

    def test_holding_start_two_seconds_cancels_and_keeps_the_old_buttons(self):
        self.app.start_wizard()
        self.tap(0)                                          # UP set in the new map ...
        self.assertEqual(self.app.wizard.step, 1)
        self.app.wizard_event(down(START), self.t)
        self.at(1.0)
        self.assertIsNotNone(self.app.wizard)
        self.at(wizard_hold.HOLD_S - 1.0)
        self.assertIsNone(self.app.wizard)
        self.assertEqual(self.app.toast[0], "Button setup cancelled")
        self.assert_kept()                                   # ... and dropped: the old map stays
        self.assertEqual(self.app.input.actions(up(START), self.t), [])    # its release after: a plain let-go, no START

    def test_a_hold_also_works_once_start_is_set_and_in_trigger_setup(self):
        self.app.start_trigger_setup()
        self.assertTrue(wizard_hold.can_cancel(self.app, self.app.wizard))
        self.app.wizard_event(down(START), self.t)          # START is in the kept part of the map: no L2 from it
        self.at(wizard_hold.HOLD_S)
        self.assertIsNone(self.app.wizard)
        self.assert_kept()

    def test_the_new_start_button_cancels_too(self):
        self.app.state.joy_map, self.app.input.joy_map = {}, {}
        self.app.start_wizard()
        wz = self.app.wizard
        self.assertFalse(wizard_hold.can_cancel(self.app, wz))     # no map at all: no START known yet (no hint)
        for i, (name, _, _) in enumerate(wz.steps):
            if name == "start":
                break
            self.tap(20 + i)
        self.tap(START)
        self.assertEqual(wz.map[f"b{START}"], "start")
        self.assertTrue(wizard_hold.can_cancel(self.app, wz))
        self.app.wizard_event(down(START), self.t)          # on the last step (MENU)
        self.at(wizard_hold.HOLD_S + 0.1)
        self.assertIsNone(self.app.wizard)
        self.assertEqual(self.app.state.joy_map, {})

    # -- a short press still maps -------------------------------------------------------------------

    def test_a_short_start_press_still_maps_when_let_go(self):
        self.app.start_wizard()
        wz = self.app.wizard
        self.app.wizard_event(down(START), self.t)
        self.at(wizard_hold.HOLD_S - 0.2)
        self.assertEqual((wz.step, wz.map.get(f"b{START}")), (0, None))   # waits for its release
        self.app.wizard_event(up(START), self.t)
        self.assertEqual((wz.step, wz.map[f"b{START}"]), (1, "up"))
        self.at(wizard_hold.HOLD_S + 1)
        self.assertIs(self.app.wizard, wz)                  # let go: no cancel later

    def test_a_whole_setup_with_start_tapped_saves_as_before(self):
        self.app.start_wizard()
        wz = self.app.wizard
        new = {}
        for i, (name, _, _) in enumerate(list(wz.steps)):
            b = START if name == "start" else 30 + i
            new[f"b{b}"] = name
            self.tap(b)
        self.assertIsNone(self.app.wizard)
        self.assertEqual(self.app.toast[0], "Buttons saved")
        self.assertEqual(self.app.state.joy_map, new)
        self.assertEqual(State.load(self.data / "state.json").joy_map, new)

    def test_a_start_press_in_the_quiet_moment_is_still_ignored(self):
        self.app.start_wizard()
        wz = self.app.wizard
        self.app.wizard_event(down(0), self.t)
        self.app.wizard_event(up(0), self.t)
        self.assertEqual(wz.step, 1)
        self.app.wizard_event(down(START), self.t + 0.1)    # within 0.25 s of the last step
        self.app.wizard_event(up(START), self.t + 0.5)
        self.assertEqual(wz.step, 1)
        self.assertNotIn(f"b{START}", wz.map)
        self.assertIsNone(wz.held)

    def test_other_buttons_map_at_once_as_before(self):
        self.app.start_wizard()
        wz = self.app.wizard
        self.app.wizard_event(down(0), self.t)
        self.assertEqual((wz.step, wz.map["b0"]), (1, "up"))
        self.assertIsNone(wz.held)

    # -- the waits and the keyboard ------------------------------------------------------------------

    def test_optional_steps_still_skip_after_their_wait(self):
        self.app.start_wizard()
        wz = self.app.wizard
        x = next(i for i, s in enumerate(wz.steps) if s[0] == "x")
        for i in range(x):
            self.tap(40 + i)
        self.assertEqual(wz.step, x)
        self.at(Wizard.SKIP_AFTER + 0.1)
        self.assertEqual(wz.step, x + 1)                    # Y now
        self.at(Wizard.SKIP_AFTER + 0.1)
        self.assertEqual(wz.step, x + 2)

    def test_an_optional_step_waits_while_start_is_down(self):
        self.app.start_wizard()
        wz = self.app.wizard
        x = next(i for i, s in enumerate(wz.steps) if s[0] == "x")
        for i in range(x):
            self.tap(40 + i)
        self.at(Wizard.SKIP_AFTER - 1.0)
        self.app.wizard_event(down(START), self.t)
        self.at(1.5)                                         # its wait is over, but START is down
        self.assertEqual(wz.step, x)
        self.app.wizard_event(up(START), self.t)            # a short press: X is START's button
        self.assertEqual((wz.step, wz.map[f"b{START}"]), (x + 1, "x"))

    def test_the_last_optional_step_still_ends_the_setup(self):
        self.app.start_wizard()
        wz = self.app.wizard
        for i in range(len(wz.steps) - 1):
            self.tap(START if wz.steps[wz.step][0] == "start" else 40 + i)
        self.assertEqual(wz.steps[wz.step][0], "menu")
        self.at(Wizard.SKIP_AFTER + 0.1)
        self.assertIsNone(self.app.wizard)
        self.assertEqual(self.app.toast[0], "Buttons saved")

    def test_a_keyboard_key_still_cancels(self):
        self.app.start_wizard()
        self.tap(0)
        self.app.wizard_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode=""), self.t)
        self.assertIsNone(self.app.wizard)
        self.assertEqual(self.app.toast[0], "Button setup cancelled")
        self.assert_kept()

    # -- the hint ------------------------------------------------------------------------------------

    def card(self, step=0, build=None):
        """The texts drawn for Button setup at that step (on that build)."""
        drawn = []
        real = ui.font

        class Spy:
            def __init__(self, f):
                self.f = f

            def render(self, text, *a, **k):
                drawn.append(text)
                return self.f.render(text, *a, **k)

            def __getattr__(self, name):
                return getattr(self.f, name)

        self.app.start_wizard()
        self.app.wizard.step = step
        with mock.patch.object(ui, "font", lambda *a, **k: Spy(real(*a, **k))),                 mock.patch.object(self.app, "build", build or self.app.build):
            self.app.renderer.draw(self.app.canvas, self.app)
        return drawn

    def test_the_handheld_card_says_hold_start_in_place_of_the_keyboard(self):
        self.assertEqual(self.app.build, "lite")
        drawn = self.card()
        self.assertIn("Press", drawn)   # the button is its symbol now (button_symbols.py)
        self.assertEqual(drawn.count(wizard_hold.HINT), 1)
        self.assertNotIn("Any key on a keyboard cancels setup.", drawn)
        x = next(i for i, s in enumerate(self.app.wizard.steps) if s[0] == "x")
        drawn = self.card(x)                                 # an optional step: its wait line, and the hint under the bar
        self.assertIn("Not on your device? Wait and it is skipped.", drawn)
        self.assertEqual(drawn.count(wizard_hold.HINT), 1)

    def test_the_pc_card_keeps_the_keyboard_line(self):
        drawn = self.card(build="pc")
        self.assertIn("Any key on a keyboard cancels setup.", drawn)
        self.assertEqual(drawn.count(wizard_hold.HINT), 1)  # (a pad with a START known: the hint under it)

    def test_no_start_known_no_hint(self):
        self.app.state.joy_map, self.app.input.joy_map = {}, {}
        drawn = self.card()
        self.assertIn("Press", drawn)   # the button is its symbol now (button_symbols.py)
        self.assertNotIn(wizard_hold.HINT, drawn)           # nothing to hold yet: no promise on screen
        self.assertIn("Any key on a keyboard cancels setup.", drawn)    # (as before)

    # -- the order on release, and a button mash ---------------------------------------------------------

    def test_a_release_after_two_seconds_is_never_a_mapping_even_before_the_frame_checks(self):
        self.app.start_wizard()
        wz = self.app.wizard
        self.app.wizard_event(down(START), self.t)
        self.app.wizard_event(up(START), self.t + wizard_hold.HOLD_S + 0.05)   # a slow frame: no update in between
        self.assertIsNone(self.app.wizard)
        self.assertNotIn(f"b{START}", wz.map)
        self.assertEqual(wz.step, 0)
        self.assertEqual(self.app.toast[0], "Button setup cancelled")
        self.assert_kept()

    def test_a_hold_after_a_button_mash_leaves_with_the_old_map(self):
        """As the random-press run (seed 100 p767, seed 10 p1367): presses and START taps in a jumble, then a 2 s hold."""
        import random
        for seed in (100, 10):
            rng = random.Random(seed)
            self.app.start_wizard()
            wz = self.app.wizard
            for _ in range(60):
                if wz.step >= len(wz.steps) - 3:            # (not to the end: there it saves, as before)
                    break
                b = rng.choice([0, 1, 2, 3, 8, START, START, 11, 12])
                self.app.wizard_event(down(b), self.t)
                self.at(rng.choice([0.02, 0.05, 0.1, 0.4]))
                if self.app.wizard is not None:
                    self.app.wizard_event(up(b), self.t)
                self.at(rng.choice([0.0, 0.03, 0.2]))
            self.assertIs(self.app.wizard, wz, seed)
            self.assertGreater(wz.step, 1, seed)             # it did map some of the mash
            self.app.wizard_event(down(START), self.t)
            for _ in range(int(wizard_hold.HOLD_S * 60) + 2):
                self.at(1 / 60)
            self.assertIsNone(self.app.wizard, seed)
            self.app.input.actions(up(START), self.t)       # its release, after: to the shelf
            self.assertIsNone(self.app.wizard, seed)
            self.assert_kept()


if __name__ == "__main__":
    unittest.main()
