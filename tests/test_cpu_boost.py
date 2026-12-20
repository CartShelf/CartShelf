"""cpu_boost.py: the short CPU floor after a still screen (RG SP only, manager-approved option A, 2026-12-06)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import cpu_boost  # noqa: E402
from cartshelf.cpu_boost import FLOOR_KHZ, HOLD_S, STILL_S, Boost  # noqa: E402


class BoostTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.policy = self.dir / "policy0"
        self.policy.mkdir()
        (self.policy / "scaling_min_freq").write_text("480000\n")
        (self.policy / "scaling_max_freq").write_text("1512000\n")
        self.mark = self.dir / "mark"
        hook = mock.patch.object(cpu_boost.atexit, "register")      # (no real exit hooks from tests)
        self.atexit = hook.start()
        self.addCleanup(hook.stop)
        env = mock.patch.dict(os.environ, {cpu_boost.ENV: ""})
        env.start()
        self.addCleanup(env.stop)

    def boost(self, enabled=True, **kw):
        return Boost(enabled, policy=self.policy, mark=self.mark, **kw)

    def min(self) -> int:
        return int((self.policy / "scaling_min_freq").read_text())

    def test_first_press_after_a_still_screen_raises_then_idle_drops(self):
        b = self.boost()
        b.on_input(10.0)
        self.assertEqual(self.min(), FLOOR_KHZ)
        self.assertEqual(self.mark.read_text(), "480000")      # noted before the write
        b.tick(10.0 + HOLD_S - 0.01)
        self.assertEqual(self.min(), FLOOR_KHZ)
        b.on_input(11.0)                                       # held presses keep it
        b.tick(11.0 + HOLD_S - 0.01)
        self.assertEqual(self.min(), FLOOR_KHZ)
        b.tick(11.0 + HOLD_S)
        self.assertEqual(self.min(), 480000)
        self.assertFalse(self.mark.exists())
        self.atexit.assert_called_once()

    def test_kept_while_the_press_still_moves_things(self):
        b = self.boost()
        b.on_input(10.0)
        b.tick(10.0 + HOLD_S + 1, busy=True)
        self.assertEqual(self.min(), FLOOR_KHZ)
        b.tick(10.0 + HOLD_S + 1.1)
        self.assertEqual(self.min(), 480000)

    def test_quick_presses_after_the_drop_raise_only_after_a_still_screen(self):
        b = self.boost()
        b.on_input(10.0)
        b.drop()
        b.on_input(10.0 + STILL_S / 2)                         # not after a still screen
        self.assertEqual(self.min(), 480000)
        b.on_input(10.0 + STILL_S / 2 + STILL_S)
        self.assertEqual(self.min(), FLOOR_KHZ)

    def test_drop_is_safe_any_time_and_puts_back_the_value_it_had(self):
        (self.policy / "scaling_min_freq").write_text("720000\n")
        b = self.boost()
        b.drop()                                               # nothing raised: nothing written
        self.assertEqual(self.min(), 720000)
        b.on_input(5.0)
        b.drop()
        b.drop()
        self.assertEqual(self.min(), 720000)

    def test_never_lowers_a_higher_minimum_or_passes_the_maximum(self):
        (self.policy / "scaling_min_freq").write_text("1200000\n")
        b = self.boost()
        b.on_input(5.0)
        self.assertFalse(b.raised)
        self.assertEqual(self.min(), 1200000)
        (self.policy / "scaling_min_freq").write_text("480000\n")
        (self.policy / "scaling_max_freq").write_text("816000\n")
        b2 = self.boost()
        b2.on_input(5.0)
        self.assertEqual(self.min(), 816000)

    def test_off_by_the_kill_switch_or_off_device(self):
        with mock.patch.dict(os.environ, {cpu_boost.ENV: "off"}):
            b = self.boost()
        b.on_input(5.0)
        self.assertEqual(self.min(), 480000)
        b2 = self.boost(enabled=False)
        b2.on_input(5.0)
        self.assertEqual(self.min(), 480000)

    def test_a_floor_left_by_a_crash_is_put_back_at_the_next_start(self):
        (self.policy / "scaling_min_freq").write_text(f"{FLOOR_KHZ}\n")
        self.mark.write_text("480000")
        with self.assertLogs("cartshelf.cpu_boost", "WARNING"):
            self.boost()
        self.assertEqual(self.min(), 480000)
        self.assertFalse(self.mark.exists())

    def test_an_unwritable_minimum_turns_it_off_quietly(self):
        b = Boost(True, policy=self.dir / "missing", mark=self.mark)
        with self.assertLogs("cartshelf.cpu_boost", "WARNING"):
            b.on_input(5.0)
        self.assertFalse(b.enabled)
        self.assertFalse(b.raised)
        b.on_input(10.0)                                       # off for the rest of the run
        b.tick(20.0)
        b.drop()

    def max(self) -> int:
        return int((self.policy / "scaling_max_freq").read_text())

    def test_hands_off_every_clock_while_a_game_runs_beside_it(self):
        """SP 4 2026-12-19 (HK leg, 69 C stop): a game's presses reached CartShelf and pinned / lifted its clocks."""
        (self.policy / "scaling_available_frequencies").write_text("480000 792000 1008000 1512000\n")
        b = Boost(True, policy=self.policy, mark=self.mark, top_mark=self.dir / "top")
        b.rest(True)
        self.assertEqual(self.max(), 792000)                   # the rest cap on a still menu
        b.rest(False, game=True)                               # a game is seen: ours goes back once
        self.assertEqual(self.max(), 1512000)
        (self.policy / "scaling_max_freq").write_text("792000\n")    # the port's own heat step
        for t in (20.0, 20.1, 25.0, 30.0):
            b.on_input(t)
            b.tick(t + HOLD_S)
            b.rest(True, game=True)
        self.assertEqual((self.min(), self.max()), (480000, 792000))
        b.rest(False)                                          # the game is gone: as before
        b.on_input(40.0)
        self.assertEqual(self.min(), 792000)                   # (the floor, never above the maximum)

    def test_a_floor_raised_just_before_a_game_is_seen_goes_back_once(self):
        b = self.boost()
        b.on_input(10.0)
        self.assertEqual(self.min(), FLOOR_KHZ)
        b.rest(False, game=True)
        self.assertEqual(self.min(), 480000)
        self.assertFalse(self.mark.exists())

    def test_for_app_is_on_only_for_the_sp_on_the_device(self):
        class Cfg:
            profile = "rg34xx-sp"
        with mock.patch("cartshelf.config.on_device", return_value=False):
            self.assertFalse(cpu_boost.for_app(Cfg()).enabled)
        Cfg.profile = "pc"
        with mock.patch("cartshelf.config.on_device", return_value=True):
            self.assertFalse(cpu_boost.for_app(Cfg()).enabled)


if __name__ == "__main__":
    unittest.main()
