"""heat_guard.py (idle on the menu and dangerously hot: sleep) and cpu_boost's rest cap (2026-12-17)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import cpu_boost, heat_guard  # noqa: E402
from cartshelf.heat_guard import CHECK_S, HOT_READS, IDLE_S, Guard  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class GuardTests(unittest.TestCase):
    def make(self, soc=50.0, battery=None, suspending=False):
        self.clock, self.slept, self.temp = Clock(), [], {"soc": soc, "bat": battery}
        return Guard(True, read_soc=lambda: self.temp["soc"], read_battery=lambda: self.temp["bat"],
                     sleep=lambda: self.slept.append(self.clock.t), suspending=lambda: suspending, clock=self.clock)

    def run_for(self, g, seconds, idle=IDLE_S + 1, on_menu=True):
        hits = 0
        end = self.clock.t + seconds
        while self.clock.t < end:
            hits += g.tick(idle, on_menu)
            self.clock.t += 0.5
        return hits

    def test_normal_temperatures_never_sleep(self):
        g = self.make(soc=68.0, battery=44.0)       # the hardest game legs, a warm charging battery
        self.assertEqual(self.run_for(g, 600), 0)

    def test_too_hot_and_idle_on_the_menu_sleeps_after_two_looks(self):
        g = self.make(soc=heat_guard.SOC_C + 1)
        self.run_for(g, CHECK_S * (HOT_READS - 1) - 1)
        self.assertEqual(self.slept, [])
        self.run_for(g, CHECK_S + 1)
        self.assertEqual(len(self.slept), 1)
        self.run_for(g, heat_guard.AFTER_WAKE_S - 5)  # not again straight after the wake
        self.assertEqual(len(self.slept), 1)

    def test_hot_battery_sleeps(self):
        g = self.make(soc=50.0, battery=heat_guard.BATTERY_C + 0.5)
        self.run_for(g, CHECK_S * HOT_READS + 1)
        self.assertEqual(len(self.slept), 1)

    def test_one_odd_reading_never_sleeps(self):
        g = self.make(soc=90.0)
        g.tick(IDLE_S + 1, True)
        self.temp["soc"] = 50.0
        self.run_for(g, 120)
        self.assertEqual(self.slept, [])

    def test_never_while_pressed_recently_or_in_a_game(self):
        g = self.make(soc=95.0)
        self.assertEqual(self.run_for(g, 120, idle=IDLE_S - 1), 0)
        self.assertEqual(self.run_for(g, 120, on_menu=False), 0)
        self.assertEqual(self.slept, [])

    def test_not_when_a_suspend_is_under_way(self):
        g = self.make(soc=95.0, suspending=True)
        self.run_for(g, 120)
        self.assertEqual(self.slept, [])

    def test_off_does_nothing(self):
        g = Guard(False, read_soc=lambda: 99.0, read_battery=lambda: None, sleep=lambda: 1 / 0)
        self.assertFalse(g.tick(999, True))


class ReadTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def test_zone0_millidegrees(self):
        z = self.dir / "thermal" / "thermal_zone0"
        z.mkdir(parents=True)
        (z / "temp").write_text("56750\n")
        self.assertAlmostEqual(heat_guard.soc_temp(self.dir / "thermal"), 56.75)
        self.assertIsNone(heat_guard.soc_temp(self.dir / "none"))

    def test_battery_tenths_and_no_sensor(self):
        bat = self.dir / "power" / "axp2202-battery"
        bat.mkdir(parents=True)
        (bat / "type").write_text("Battery\n")
        (bat / "temp").write_text("312\n")
        self.assertAlmostEqual(heat_guard.battery_temp(self.dir / "power"), 31.2)
        (bat / "temp").write_text("0\n")
        self.assertIsNone(heat_guard.battery_temp(self.dir / "power"))
        (bat / "temp").unlink()
        self.assertIsNone(heat_guard.battery_temp(self.dir / "power"))


class RestCapTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.policy = self.dir / "policy0"
        self.policy.mkdir()
        (self.policy / "scaling_min_freq").write_text("480000\n")
        (self.policy / "scaling_max_freq").write_text("1512000\n")
        (self.policy / "scaling_available_frequencies").write_text("480000 720000 816000 1008000 1200000 1512000 \n")
        hook = mock.patch.object(cpu_boost.atexit, "register")
        hook.start()
        self.addCleanup(hook.stop)
        env = mock.patch.dict(os.environ, {cpu_boost.ENV: ""})
        env.start()
        self.addCleanup(env.stop)

    def boost(self):
        return cpu_boost.Boost(True, policy=self.policy, mark=self.dir / "mark", top_mark=self.dir / "top")

    def top(self):
        return int((self.policy / "scaling_max_freq").read_text())

    def test_rest_caps_and_a_press_lifts_before_the_floor(self):
        b = self.boost()
        b.rest(True)
        self.assertEqual(self.top(), 816000)
        self.assertEqual((self.dir / "top").read_text(), "1512000")
        b.on_input(100.0)
        self.assertEqual(self.top(), 1512000)
        self.assertEqual(int((self.policy / "scaling_min_freq").read_text()), cpu_boost.FLOOR_KHZ)
        self.assertFalse((self.dir / "top").exists())

    def test_drop_lifts_and_someone_elses_value_stays(self):
        b = self.boost()
        b.rest(True)
        b.drop()
        self.assertEqual(self.top(), 1512000)
        b.rest(True)
        (self.policy / "scaling_max_freq").write_text("1200000\n")     # a game's clock script, say
        b.rest(False)
        self.assertEqual(self.top(), 1200000)

    def left_over(self, b):
        """A port started outside CartShelf while it rests: its clock script notes our cap as the normal maximum, CartShelf lets go,
        the port ends and puts the cap back."""
        b.rest(True)
        noted = self.top()
        b.rest(True, game=True)
        self.assertEqual(self.top(), 1512000)
        (self.policy / "scaling_max_freq").write_text(f"{noted}\n")
        b.rest(False)
        b.on_input(100.0)
        self.assertEqual(self.top(), 816000)                 # nobody's any more: a press doesn't lift it

    def test_a_cap_a_port_put_back_is_cleared_when_the_menu_rests(self):
        b = self.boost()
        self.left_over(b)
        b.drop()                                             # (the press is over)
        with self.assertLogs("cartshelf.cpu_boost", "WARNING"):
            b.rest(True)
        self.assertEqual(self.top(), 816000)                 # the menu's own cap now ...
        b.on_input(200.0)
        self.assertEqual(self.top(), 1512000)                # ... so a press lifts it

    def test_a_cap_a_port_put_back_is_lifted_before_the_next_game(self):
        b = self.boost()
        self.left_over(b)
        with self.assertLogs("cartshelf.cpu_boost", "WARNING"):
            b.for_game()
        self.assertEqual(self.top(), 1512000)

    def test_the_same_after_a_restart_goes_by_the_cpus_own_maximum(self):
        for own, want in ((1704000, 1512000), (1416000, 1416000)):       # RG SP (never over stock), RG35XX SP
            (self.policy / "scaling_max_freq").write_text("816000\n")
            (self.policy / "cpuinfo_max_freq").write_text(f"{own}\n")
            b = self.boost()
            with self.assertLogs("cartshelf.cpu_boost", "WARNING"):
                b.for_game()
            self.assertEqual(self.top(), want)

    def test_before_a_game_only_our_own_step_counts_as_left_over(self):
        (self.policy / "cpuinfo_max_freq").write_text("1704000\n")
        for top in (1200000, 720000, 1512000):
            (self.policy / "scaling_max_freq").write_text(f"{top}\n")
            self.boost().for_game()
            self.assertEqual(self.top(), top)
        (self.policy / "scaling_max_freq").write_text("816000\n")
        b = self.boost()
        b.rest(False, game=True)                             # a game runs beside CartShelf: its clocks
        b.for_game()
        self.assertEqual(self.top(), 816000)
        cpu_boost.Boost(False, policy=self.policy, mark=self.dir / "mark", top_mark=self.dir / "top").for_game()
        self.assertEqual(self.top(), 816000)                 # not this handheld

    def test_a_resting_menus_own_cap_is_off_before_a_game(self):
        b = self.boost()
        b.rest(True)
        b.for_game()
        self.assertEqual(self.top(), 1512000)
        self.assertFalse((self.dir / "top").exists())

    def test_already_low_is_left_alone_and_a_crash_is_put_back(self):
        (self.policy / "scaling_max_freq").write_text("720000\n")
        b = self.boost()
        b.rest(True)
        self.assertEqual(self.top(), 720000)
        self.assertIsNone(b.top_saved)
        (self.policy / "scaling_max_freq").write_text("816000\n")
        (self.dir / "top").write_text("1512000")
        self.boost()
        self.assertEqual(self.top(), 1512000)


if __name__ == "__main__":
    unittest.main()
