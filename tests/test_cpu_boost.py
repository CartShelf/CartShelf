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
        self.stat = self.dir / "stat"
        self.self_stat = self.dir / "self_stat"
        self.load(0, 0)

    def load(self, busy: int, own: int):
        """The fake /proc/stat (everyone's busy ticks) and /proc/self/stat (CartShelf's utime + stime)."""
        self.stat.write_text(f"cpu  {busy} 0 0 999999 0 0 0 0 0 0\ncpu0 0 0 0 0 0 0 0 0 0 0\n")
        self.self_stat.write_text(f"123 (python3 x) S 1 1 1 0 -1 0 0 0 0 0 {own} 0 0 0 20 0 9 0 1 1 1\n")

    def boost(self, enabled=True, **kw):
        kw.setdefault("stat", self.stat)
        kw.setdefault("self_stat", self.self_stat)
        kw.setdefault("policy", self.policy)
        return Boost(enabled, mark=self.mark, **kw)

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
        b = self.boost(policy=self.dir / "missing")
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
        b = self.boost(top_mark=self.dir / "top")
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
        b.rest(False)                                          # the game is gone ...
        b.on_input(40.0)
        self.assertEqual(self.min(), 480000)                   # ... but the maximum it lowered is someone else's: no floor
        (self.policy / "scaling_max_freq").write_text("1512000\n")
        b.on_input(50.0)
        self.assertEqual(self.min(), FLOOR_KHZ)

    def test_a_floor_raised_just_before_a_game_is_seen_goes_back_once(self):
        b = self.boost()
        b.on_input(10.0)
        self.assertEqual(self.min(), FLOOR_KHZ)
        b.rest(False, game=True)
        self.assertEqual(self.min(), 480000)
        self.assertFalse(self.mark.exists())

    # -- 2026-12-20, SP 6 Fields of Mistria leg: a game rest.py can't see (box64 from /userdata/system, an SSH script) ----------

    def busy_for(self, b, start: float, cores: float, own_cores: float = 0.0, secs: float = 2.0):
        """Ticks b through `secs` while others use `cores` of a core (and CartShelf `own_cores` more)."""
        hz = cpu_boost.Boost.HZ
        t = start
        busy = int(self.stat.read_text().split()[1])             # (carries on from the counters there now)
        own = int(self.self_stat.read_text().rsplit(")", 1)[1].split()[11])
        while t <= start + secs + 1e-9:
            self.load(busy, own)
            b.tick(t)
            t += cpu_boost.LOAD_EVERY
            busy += int((cores + own_cores) * hz * cpu_boost.LOAD_EVERY)
            own += int(own_cores * hz * cpu_boost.LOAD_EVERY)
        self.load(busy, own)
        return t

    def test_no_floor_while_another_program_works_the_cpu(self):
        b = self.boost()
        t = self.busy_for(b, 0.0, cores=1.5)
        b.on_input(t)
        self.assertFalse(b.raised)
        self.busy_for(b, t, cores=1.5)                           # (still working) a later press after a still screen
        b.on_input(t + 2 + STILL_S)
        self.assertFalse(b.raised)
        self.assertEqual(self.min(), 480000)

    def test_cartshelf_own_work_and_a_quiet_system_still_get_the_floor(self):
        b = self.boost()
        t = self.busy_for(b, 0.0, cores=0.2, own_cores=1.0)      # pipewire etc. + our own frames
        b.on_input(t)
        self.assertEqual(self.min(), FLOOR_KHZ)

    def test_a_floor_goes_back_when_a_program_starts_working_after_the_press(self):
        b = self.boost()
        b.on_input(0.0)
        self.assertEqual(self.min(), FLOOR_KHZ)
        for i in range(4):                                       # held presses (the game's, reaching CartShelf too)
            self.load(i * 100, 0)
            b.on_input(i * 0.5)
            b.tick(i * 0.5)
        self.assertEqual(self.min(), 480000)
        self.assertFalse(self.mark.exists())

    def test_no_rest_cap_beside_a_working_program_and_one_set_is_lifted(self):
        (self.policy / "scaling_available_frequencies").write_text("480000 792000 1008000 1512000\n")
        b = self.boost(top_mark=self.dir / "top")
        self.busy_for(b, 0.0, cores=1.0)
        b.rest(True)
        self.assertEqual(self.max(), 1512000)
        b2 = self.boost(top_mark=self.dir / "top2")
        self.load(0, 0)
        b2.rest(True)
        self.assertEqual(self.max(), 792000)
        self.busy_for(b2, 10.0, cores=1.0)
        self.assertEqual(self.max(), 1512000)

    def test_no_floor_under_someone_elses_maximum(self):
        (self.policy / "cpuinfo_max_freq").write_text("1512000\n")
        b = self.boost()
        (self.policy / "scaling_max_freq").write_text("1200000\n")     # a port's heat step, after CartShelf started
        with self.assertLogs("cartshelf.cpu_boost", "INFO") as logs:
            b.on_input(5.0)
        self.assertEqual(self.min(), 480000)
        self.assertIn("lowered the maximum to 1200000", logs.output[0])
        (self.policy / "scaling_max_freq").write_text("1512000\n")
        b.on_input(10.0)
        self.assertEqual(self.min(), FLOOR_KHZ)

    def test_a_device_whose_normal_maximum_is_under_the_hardwares_still_gets_the_floor(self):
        """SP 6 2026-12-20: scaling_max_freq sits under cpuinfo_max_freq on its own; no press raised the floor."""
        (self.policy / "cpuinfo_max_freq").write_text("1800000\n")
        (self.policy / "scaling_max_freq").write_text("1512000\n")
        b = self.boost()
        b.on_input(5.0)
        self.assertEqual(self.min(), FLOOR_KHZ)

    def test_why_a_press_raised_nothing_is_logged(self):
        b = self.boost()
        t = self.busy_for(b, 0.0, cores=1.5)
        with self.assertLogs("cartshelf.cpu_boost", "INFO") as logs:
            b.on_input(t)
        self.assertTrue(any("another program is working" in line for line in logs.output))

    def test_our_own_rest_cap_does_not_block_the_floor(self):
        (self.policy / "cpuinfo_max_freq").write_text("1512000\n")
        (self.policy / "scaling_available_frequencies").write_text("480000 792000 1008000 1512000\n")
        b = self.boost(top_mark=self.dir / "top")
        b.rest(True)
        self.assertEqual(self.max(), 792000)
        b.on_input(5.0)                                          # lifts the cap first, then the floor
        self.assertEqual((self.min(), self.max()), (FLOOR_KHZ, 1512000))

    def test_drop_leaves_a_minimum_someone_else_set_later(self):
        b = self.boost()
        b.on_input(5.0)
        (self.policy / "scaling_min_freq").write_text("792000\n")     # a port's own launcher wrote it
        b.drop()
        self.assertEqual(self.min(), 792000)
        self.assertFalse(self.mark.exists())
        self.assertFalse(b.raised)

    def test_counter_jumps_are_not_counted(self):
        """SP 6 2026-12-20: "others 649.65 of a core" when a game died (cores going offline / online move /proc/stat's sum)."""
        b = self.boost()
        t = self.busy_for(b, 0.0, cores=0.1)
        self.load(10 ** 7, 0)                                    # a leap
        b.tick(t)
        self.assertFalse(b.others_busy())
        self.assertLess(b.others, 4)
        self.load(100, 0)                                        # a fall
        b.tick(t + 0.5)
        self.assertFalse(b.others_busy())
        t = self.busy_for(b, t + 1.0, cores=0.1)
        b.on_input(t)
        self.assertEqual(self.min(), FLOOR_KHZ)

    def test_unreadable_load_counts_as_quiet(self):
        b = self.boost(stat=self.dir / "nope")
        b.tick(0.0)
        b.tick(1.0)
        b.on_input(2.0)
        self.assertEqual(self.min(), FLOOR_KHZ)

    # -- put back after every game (2026-12-23) ---------------------------------------------------------------------------------

    def clocks(self, low=None, top=None):
        if low is not None:
            (self.policy / "scaling_min_freq").write_text(f"{low}\n")
        if top is not None:
            (self.policy / "scaling_max_freq").write_text(f"{top}\n")
        return self.min(), int((self.policy / "scaling_max_freq").read_text())

    def test_a_games_own_clocks_go_back_after_it(self):
        b = self.boost()
        b.on_input(10.0)                                       # our own floor is never taken for the normal minimum
        b.for_game()
        self.assertEqual(b.game_note.read_text(), "480000 1512000")
        self.clocks(1008000, 1200000)
        b.game_over()
        self.assertEqual(self.clocks(), (480000, 1512000))
        self.assertFalse(b.game_note.exists())
        self.clocks(1008000)                                   # no game was noted: nothing touched
        b.game_over()
        self.assertEqual(self.min(), 1008000)

    def test_killed_during_a_game_the_resting_menu_puts_them_back(self):
        self.boost().for_game()
        self.clocks(1008000, 1200000)
        b = self.boost()                                       # the next CartShelf: the game may still run, nothing yet
        self.assertEqual(self.clocks(), (1008000, 1200000))
        b.for_game()                                           # another game first: the note still holds the right values
        self.assertEqual(b.game_note.read_text(), "480000 1512000")
        b.rest(True, game=True)
        self.assertEqual(self.clocks(), (1008000, 1200000))
        b.rest(True)
        self.assertEqual(self.clocks(), (480000, cpu_boost.REST_TOP_KHZ))       # and the rest cap fits
        b.on_input(50.0)
        self.assertEqual(self.clocks(), (FLOOR_KHZ, 1512000))
        self.assertFalse(b.game_note.exists())

    def test_a_minimum_left_by_a_game_from_outside_goes_back_at_rest(self):
        b = self.boost()
        self.clocks(1008000)
        self.assertEqual(self.boost().normal.read_text(), "480000 1512000")     # (a later start doesn't take it for normal)
        b.rest(True)
        self.assertEqual(self.clocks(), (480000, cpu_boost.REST_TOP_KHZ))

    def test_a_left_minimum_is_not_noted_as_right_before_a_game(self):
        b = self.boost()
        self.clocks(1008000)
        b.for_game()
        b.game_over()
        self.assertEqual(self.clocks(), (480000, 1512000))

    def test_a_minimum_set_since_power_on_is_someones_choice(self):
        self.clocks(792000)
        b = self.boost()
        b.rest(True)
        b.for_game()
        b.game_over()
        self.assertEqual(self.clocks(), (792000, 1512000))

    def test_nothing_goes_back_beside_a_working_program(self):
        b = self.boost()
        self.clocks(1008000)
        b.others_busy(0.0)
        self.load(100 * cpu_boost.Boost.HZ, 0)
        with mock.patch.object(b, "_sane", return_value=True):
            b.others_busy(2.0)
            b.rest(True)
        self.assertEqual(self.min(), 1008000)

    # Two CartShelves at once can't happen (main.single_instance is held before the App and its Boost exist, until the process is
    # gone: test_a_second_cartshelf_ends_before_it_touches_a_clock). If it ever did, the one that lives on clears up at rest.

    def test_two_overlapping_starts_the_killed_ones_floor_goes_at_rest(self):
        old = self.boost()
        new = self.boost()                                     # started, its clean-up done ...
        old.on_input(10.0)                                     # ... then the old one raises the floor, and is killed: no drop()
        self.assertEqual(self.min(), FLOOR_KHZ)
        new.on_input(20.0)                                     # already that high: not the new one's, so never its to lower
        new.tick(30.0)
        self.assertEqual(self.min(), FLOOR_KHZ)
        new.rest(True)
        self.assertEqual(self.clocks(), (480000, cpu_boost.REST_TOP_KHZ))
        new.on_input(70.0)
        new.tick(80.0)
        self.assertEqual(self.clocks(), (480000, 1512000))     # floor and cap work as ever again

    def test_two_overlapping_starts_the_killed_ones_cap_goes_too(self):
        old = self.boost()
        new = self.boost()
        old.rest(True)                                         # the old one caps after the new one's clean-up, and is killed
        new.rest(True)
        self.assertEqual(self.clocks(), (480000, cpu_boost.REST_TOP_KHZ))
        new.on_input(70.0)
        self.assertEqual(self.clocks(), (FLOOR_KHZ, 1512000))

    def test_a_start_during_the_others_press_never_takes_the_floor_for_normal(self):
        old = self.boost()
        old.on_input(10.0)
        new = self.boost()                                     # (its clean-up puts the noted minimum back)
        self.assertEqual((self.min(), new.normal.read_text()), (480000, "480000 1512000"))
        old.drop()
        self.assertEqual(self.clocks(), (480000, 1512000))

    def test_a_second_cartshelf_ends_before_it_touches_a_clock(self):
        import main
        lock = self.dir / "cartshelf.lock"
        first = main.single_instance(lock)
        if first is None:
            self.skipTest("no file locks here")
        try:
            self.assertIs(main.single_instance(lock), False)
        finally:
            first.close()
        second = main.single_instance(lock)                    # free only once the first is gone
        self.assertTrue(second)
        second.close()
        source = (Path(main.__file__)).read_text(encoding="utf-8")
        self.assertLess(source.index("return ALREADY_RUNNING"), source.index("from cartshelf.app import App"))

    def test_off_the_device_nothing_is_noted(self):
        b = self.boost(enabled=False)
        b.for_game()
        self.assertFalse(b.game_note.exists() or b.normal.exists())

    # -- the warm cap: a gentler clock while a warm handheld loads (SP 4, 2026-12-28) --

    def warm(self, temp, **kw):
        (self.policy / "scaling_available_frequencies").write_text("480000 792000 1008000 1200000 1416000 1512000\n")
        self.temp = temp
        return self.boost(read_temp=lambda: self.temp, **kw)

    def max(self) -> int:
        return int((self.policy / "scaling_max_freq").read_text())

    def test_warm_loading_is_capped_until_the_shelf_is_up_and_cooled(self):
        b = self.warm(65.0)
        b.loading(10.0)
        self.assertEqual(self.max(), 1008000)
        self.assertEqual(b.warm_mark.read_text(), "1512000 1008000")
        self.temp = 58.0
        b.loading(14.0)                                        # still loading: stays, cooler or not
        self.assertEqual(self.max(), 1008000)
        self.temp = 61.0
        b.tick(16.0)
        self.assertEqual(self.max(), 1008000)
        self.temp = 59.9
        b.tick(17.5)
        self.assertEqual(self.max(), 1512000)
        self.assertFalse(b.warm_mark.exists())
        self.temp = 66.0
        b.tick(30.0)                                           # only loading sets it, never a shelf in use
        self.assertEqual(self.max(), 1512000)

    def test_a_cool_or_unreadable_chip_loads_at_full_speed_and_warming_up_meanwhile_counts(self):
        for temp in (61.9, None):
            b = self.warm(temp)
            b.loading(10.0)
            self.assertEqual(self.max(), 1512000)
        b = self.warm(60.0)
        b.loading(10.0)
        self.temp = 63.0
        b.loading(10.5)                                        # (looked at once a second)
        self.assertEqual(self.max(), 1512000)
        b.loading(11.0)
        self.assertEqual(self.max(), 1008000)

    def test_a_chip_that_stays_warm_gets_its_clock_back_after_a_while(self):
        b = self.warm(65.0)
        b.loading(10.0)
        b.tick(20.0)
        b.tick(20.0 + cpu_boost.WARM_MOST_S - 1)
        self.assertEqual(self.max(), 1008000)
        b.tick(20.0 + cpu_boost.WARM_MOST_S)
        self.assertEqual(self.max(), 1512000)

    def test_the_frame_from_before_the_game_doesnt_count_as_the_shelf_being_up(self):
        b = self.warm(65.0)
        b.loading(130.0)
        b.loading(133.0)
        b.tick(10.0)                                           # the frame that started the game two minutes ago ends now
        b.tick(133.1)
        b.tick(134.2)
        self.assertEqual(self.max(), 1008000)
        self.temp = 59.0
        b.tick(136.0)
        self.assertEqual(self.max(), 1512000)

    def test_a_press_keeps_the_warm_cap_and_still_gets_its_floor(self):
        b = self.warm(65.0)
        b.loading(10.0)
        b.on_input(12.0)
        self.assertEqual((self.min(), self.max()), (FLOOR_KHZ, 1008000))
        b.tick(12.0 + HOLD_S)
        self.assertEqual((self.min(), self.max()), (480000, 1008000))

    def test_the_rest_cap_over_the_warm_cap(self):
        for cooled_at_rest in (False, True):
            with self.subTest(cooled_at_rest=cooled_at_rest):
                b = self.warm(65.0)
                b.loading(10.0)
                b.rest(True)
                self.assertEqual(self.max(), 792000)
                if cooled_at_rest:
                    self.temp = 55.0
                    b.tick(40.0)
                    self.assertEqual(self.max(), 792000)
                    self.assertEqual(b.top_mark.read_text(), "1512000")
                b.on_input(41.0)
                self.assertEqual(self.max(), 1512000 if cooled_at_rest else 1008000)
                b.drop()
                self.assertEqual((self.min(), self.max()), (480000, 1512000))

    def test_a_game_exit_or_sleep_lifts_it_and_the_games_note_has_the_real_maximum(self):
        b = self.warm(65.0)
        b.loading(10.0)
        b.for_game()
        self.assertEqual(self.max(), 1512000)
        self.assertEqual(b.game_note.read_text(), "480000 1512000")
        self.atexit.assert_called_with(b.drop)
        b.game_over()
        b.loading(12.0)                                        # stay open: loading again after the game
        self.assertEqual(self.max(), 1008000)
        b.rest(False, game=True)                               # a game from outside
        self.assertEqual(self.max(), 1512000)

    def test_a_killed_cartshelfs_warm_cap_is_taken_over_and_ends(self):
        self.warm(65.0).loading(10.0)
        b = self.warm(65.0)
        self.assertEqual(self.pair(b.normal)[1], 1512000)
        b.loading(20.0)
        self.assertEqual(self.max(), 1008000)
        self.temp = 50.0
        b.tick(25.0)
        self.assertEqual(self.max(), 1512000)

    def pair(self, path):
        return tuple(int(x) for x in path.read_text().split())

    def test_someone_elses_maximum_is_left_alone(self):
        b = self.warm(65.0)
        (self.policy / "scaling_max_freq").write_text("792000")
        b.loading(10.0)
        self.assertEqual(self.max(), 792000)
        (self.policy / "scaling_max_freq").write_text("1512000")
        b.loading(12.0)
        (self.policy / "scaling_max_freq").write_text("1200000")
        b.drop()
        self.assertEqual(self.max(), 1200000)

    def test_the_test_note_turns_it_off_or_moves_it(self):
        for word, want in (("off", 1512000), ("1200000", 1200000), ("rubbish", 1512000)):
            with self.subTest(word=word):
                b = self.warm(65.0)
                b.warm_test.write_text(word)
                b.loading(10.0)
                self.assertEqual(self.max(), want)
                b.drop()

    def test_off_the_device_it_never_looks(self):
        b = self.boost(enabled=False, read_temp=lambda: self.fail("looked"))
        b.loading(10.0)
        self.assertEqual(self.max(), 1512000)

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
