"""Volume / brightness pop-up: the watcher, with fake files instead of the device's."""
import sys
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import osd  # noqa: E402


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.held = Path(self.tmp.name) / "volume-button.held"
        self.light = [100]
        self.volume = [50]
        self.bright = [40]
        self.key = [None]          # what volume-button was asked to do, as key_kind reports it
        self.asked = 0

        def get_volume():
            self.asked += 1
            return self.volume[0]
        self.w = osd.LevelWatcher(get_volume, lambda: self.bright[0], held=self.held,
                                  backlight=lambda: self.light[0], which=lambda: self.key[0])
        self.state = {}

    def tearDown(self):
        self.tmp.cleanup()

    def press(self, key):
        self.key[0] = key
        self.held.write_text("")   # what /usr/bin/volume-button does

    def write(self, text, ns):
        """Older Knulli's held file: a number while a key is down, "0" from the release on."""
        self.held.write_text(text + "\n")
        os.utime(self.held, ns=(ns, ns))

    def old_knulli(self):
        self.write("0", 10 ** 9)
        self.state = self.w._seed()
        self.w.sleep = lambda s: None
        now = [100.0]
        p = mock.patch.object(osd.time, "monotonic", lambda: now[0])
        p.start()
        self.addCleanup(p.stop)
        return now

    def steps(self, now, secs, cards):
        for _ in range(int(secs / 0.05)):
            now[0] += 0.05
            self.w.step(self.state)
            if self.w.latest and (not cards or cards[-1] != self.w.latest[0]):
                cards.append(self.w.latest[0])

    def test_older_knulli_no_volume_card_after_a_held_brightness_key(self):
        now, cards = self.old_knulli(), []
        self.steps(now, 0.5, cards)
        self.assertEqual(cards, [])
        self.key[0] = "brightness"
        self.write("18073", 2 * 10 ** 9)
        for n in range(20):
            self.light[0] += 5
            self.bright[0] = 40 + n
            self.steps(now, 0.15, cards)
        self.steps(now, 2.0, cards)                # still held, the light at its end
        self.key[0] = None
        self.write("0", 3 * 10 ** 9)
        self.steps(now, 5.0, cards)
        self.assertEqual(cards, ["brightness"])

    def test_older_knulli_a_volume_key_and_a_tap_between_two_checks(self):
        now, cards = self.old_knulli(), []
        self.key[0], self.volume[0] = "volume", 55
        self.write("400", 2 * 10 ** 9)
        self.steps(now, 0.3, cards)
        self.key[0] = None
        self.write("0", 3 * 10 ** 9)
        self.steps(now, 5.0, cards)
        self.assertEqual((cards, self.w.latest[1]), (["volume"], 55))
        self.volume[0] = 60
        self.write("0", 4 * 10 ** 9)               # down and up again before the next check
        self.steps(now, 1.0, cards)
        self.assertEqual((cards, self.w.latest[1]), (["volume"], 60))
        shown = self.w.latest
        self.steps(now, 5.0, cards)
        self.assertEqual(self.w.latest, shown)

    def test_nothing_happens_without_keys(self):
        for _ in range(3):
            self.w.step(self.state)
        self.assertIsNone(self.w.latest)
        self.assertEqual(self.asked, 0)          # volume is only asked for after a press

    def test_volume_key_shows_volume(self):
        self.w.step(self.state)
        self.volume[0] = 55
        self.press("volume")
        self.w.step(self.state)
        self.assertEqual(self.w.latest[:2], ("volume", 55))

    def test_function_volume_shows_brightness_even_before_the_screen_changes(self):
        # 2026-11-19 bug: the backlight fades in later, so the volume bar showed instead
        self.w.step(self.state)
        self.bright[0] = 45
        self.press("brightness")
        self.w.step(self.state)
        self.assertEqual(self.w.latest[:2], ("brightness", 45))
        self.assertEqual(self.asked, 0)
        self.light[0] = 120                      # the fade arrives a moment later
        self.w.step(self.state)
        self.assertEqual(self.w.latest[0], "brightness")

    def test_popup_fades(self):
        now = time.monotonic()
        self.assertEqual(osd.alpha(("volume", 5, now), now + 0.5), 1.0)
        self.assertTrue(0 < osd.alpha(("volume", 5, now), now + osd.SHOW + osd.FADE / 2) < 1)
        self.assertEqual(osd.alpha(("volume", 5, now), now + osd.SHOW + osd.FADE + 0.01), 0.0)
        self.assertEqual(osd.alpha(None, now), 0.0)

    def test_brightness_follows_the_backlight_and_never_jumps(self):
        # 2026-11-20: knulli-brightness answers nothing while it fades, and the bar jumped
        # to a default 80%. The level now comes from the backlight itself.
        w = osd.LevelWatcher(lambda: 50, lambda: None, held=self.held,
                             backlight=lambda: self.light[0], which=lambda: self.key[0],
                             light_percent=lambda: self.light[0] * 100 // 255)
        state = {}
        self.light[0] = 102                      # 40 %
        w.step(state)
        self.key[0] = "brightness"
        self.held.write_text("")
        w.step(state)
        seen = [w.latest[1]]
        for raw in (110, 118, 127, 135):         # the fade, while the key is held
            self.light[0] = raw
            w.step(state)
            seen.append(w.latest[1])
        self.assertEqual(w.latest[0], "brightness")
        self.assertEqual(seen, sorted(seen))    # only ever goes up, step by step
        self.assertNotIn(80, seen)
        self.assertEqual(seen[-1], 135 * 100 // 255)

    def test_volume_key_waking_a_dimmed_screen_shows_volume_not_brightness(self):
        # Knulli undims the screen when a key wakes it: that's not a brightness change
        self.w.step(self.state)
        self.volume[0] = 55
        self.light[0] = 200                      # undim, at the same moment as the press
        self.press("volume")
        self.w.step(self.state)
        self.light[0] = 255
        self.w.step(self.state)
        self.assertEqual(self.w.latest[:2], ("volume", 55))


    def test_unknown_press_that_dims_the_screen_shows_brightness_not_volume(self):
        # 2026-11-21, owner: the volume bar kept showing when changing brightness. The
        # brightness program often ends before the check, so the kind can't be read.
        self.state["volume"] = 50
        self.w.step(self.state)
        self.press(None)                         # can't tell: volume-button already gone
        self.w.step(self.state)
        self.assertIsNone(self.w.latest)         # no guess
        self.light[0] = 90                       # the backlight fades a moment later
        self.w.step(self.state)
        self.assertEqual(self.w.latest[0], "brightness")
        self.held.unlink()                       # key let go
        for _ in range(3):
            self.w.step(self.state)
        self.assertEqual(self.w.latest[0], "brightness")

    def test_unknown_press_that_changes_the_volume_shows_volume(self):
        self.state["volume"] = 50
        self.w.step(self.state)
        self.volume[0] = 55
        self.press(None)
        self.w.step(self.state)
        self.assertEqual(self.w.latest[:2], ("volume", 55))

    def test_unknown_press_that_changes_nothing_shows_volume_after_a_moment(self):
        # e.g. volume up at 100 %: nothing changes, it's still the volume key
        self.state["volume"] = 100
        self.volume[0] = 100
        self.w.step(self.state)
        self.press(None)
        self.w.step(self.state)
        self.assertIsNone(self.w.latest)
        self.state["unsure_until"] = 0           # the wait is over
        self.w.step(self.state)
        self.assertEqual(self.w.latest[:2], ("volume", 100))

    def wake_by_an_unknown_press(self, own):
        self.state["volume"] = 100
        self.volume[0] = 100
        self.w.own_light = lambda: own
        self.w.step(self.state)
        self.light[0] = 10
        self.press(None)
        self.w.step(self.state)
        for level in (30, 50, 70):               # the light on its way back from idle (idle_light.py)
            self.light[0] = self.bright[0] = level
            self.w.step(self.state)

    def test_a_volume_key_that_wakes_from_idle_shows_no_brightness(self):
        # 2026-12-22: CartShelf's own light coming back was taken for the brightness key
        self.wake_by_an_unknown_press(own=True)
        self.assertIsNone(self.w.latest)
        self.state["unsure_until"] = 0
        self.w.step(self.state)
        self.assertEqual(self.w.latest[:2], ("volume", 100))

    def test_the_same_press_with_the_light_changed_by_the_key_does(self):
        self.wake_by_an_unknown_press(own=False)
        self.assertEqual(self.w.latest[:2], ("brightness", 70))

    def test_a_known_brightness_key_shows_its_card_while_the_light_comes_back(self):
        self.w.own_light = lambda: True
        self.w.step(self.state)
        self.press("brightness")
        self.w.step(self.state)
        self.assertEqual(self.w.latest[0], "brightness")

    def quick_tap(self, change=None):
        """An unrecognised press, let go before it is told: the light changes (change) or nothing does."""
        self.state["volume"] = self.volume[0] = 100
        self.w.step(self.state)
        self.press(None)
        self.w.step(self.state)
        self.held.unlink()
        self.w.step(self.state)
        if change is None:
            self.state["unsure_until"] = 0
        else:
            self.light[0] = self.bright[0] = change
        self.w.step(self.state)

    def test_a_quick_brightness_tap_is_not_followed_for_good(self):
        # 2026-12-22: every idle and wake after such a tap showed the brightness card, whatever button woke it
        self.quick_tap(change=40)
        self.assertEqual(self.w.latest[:2], ("brightness", 40))
        self.light[0] = self.bright[0] = 45                     # still fading in: followed
        self.w.step(self.state)
        self.assertEqual(self.w.latest[:2], ("brightness", 45))
        self.assertGreater(self.state["follow_until"], 0)
        self.state["follow_until"] = 0                          # the fade is over
        self.w.step(self.state)
        self.w.latest = None
        for level in (10, 20, 30, 45):                          # idle, then the light back with a D-pad press
            self.light[0] = self.bright[0] = level
            self.w.step(self.state)
        self.assertIsNone(self.w.latest)
        self.assertFalse(self.w.active(self.state, time.monotonic()))

    def test_a_quick_volume_tap_ends_too(self):
        self.quick_tap()
        self.assertEqual(self.w.latest[:2], ("volume", 100))
        self.w.latest = None
        self.assertFalse(self.w.active(self.state, time.monotonic() + self.w.VOLUME_FOLLOW + 0.1))

    def test_a_new_card_is_logged_once_with_its_reason(self):
        with self.assertLogs("cartshelf.osd", "INFO") as got:
            self.quick_tap(change=40)
            self.light[0] = self.bright[0] = 45
            self.w.step(self.state)
        self.assertEqual(len(got.output), 1)
        self.assertIn("brightness card: 40 % (the light changed after a press)", got.output[0])


class StuckKeyTests(unittest.TestCase):
    """SP 1, 2026-12-22: a volume key's release was lost and Knulli's volume-button repeated for two hours."""

    def setUp(self):
        self.freed, self.down = [], True
        self.w = osd.LevelWatcher(lambda: 50, lambda: 50, held=Path("none"), let_go=lambda: self.freed.append(1),
                                  key_down=lambda: self.down)

    def hold(self, state, start, secs, stamp):
        for i in range(int(secs * 10)):
            state["stamp"] = stamp
            self.w._let_stuck_go(state, start + i / 10)

    def test_no_key_down_is_let_go_soon_and_once(self):
        self.down = False
        with self.assertLogs("cartshelf.osd", "WARNING"):
            self.hold({}, 100.0, 3, 7)
        self.assertEqual(len(self.freed), 1)
        state = {}
        with self.assertLogs("cartshelf.osd", "WARNING"):
            self.hold(state, 100.0, 60, 7)
        self.assertEqual(len(self.freed), 2)

    def test_the_last_resort_when_the_kernel_doesnt_say(self):
        self.down, state = None, {}
        self.hold(state, 100.0, 14, 7)
        self.assertEqual(self.freed, [])
        with self.assertLogs("cartshelf.osd", "WARNING"):
            self.hold(state, 114.0, 5, 7)
        self.assertEqual(len(self.freed), 1)

    def test_a_real_hold_or_many_presses_are_left_alone(self):
        state = {}
        self.hold(state, 100.0, 12, 7)
        self.hold(state, 112.0, 1, None)
        for n in range(8, 20):
            self.hold(state, 100.0 + n * 10, 10, n)
        self.assertEqual(self.freed, [])

    def test_the_kernels_answer(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(osd.volume_key_down(d))
            for n in (0, 1):
                (Path(d) / f"event{n}").write_bytes(b"")
            calls = []

            def ioctl(fd, code, bits, key=None):
                calls.append(code)
                if key is not None and len(calls) % 2 == 0:
                    bits[key // 8] |= 1 << key % 8
            self.assertIs(osd.volume_key_down(d, ioctl), False)
            for key, want in ((114, True), (115, True), (116, False), (113, False)):
                self.assertIs(osd.volume_key_down(d, lambda *a, k=key: ioctl(*a, k)), want, key)

            def refused(*a):
                raise OSError
            self.assertIsNone(osd.volume_key_down(d, refused))


class LeftBehindTests(unittest.TestCase):
    """2026-12-22, on older Knulli: the held file stayed after a press, and the light was followed for minutes. The same order
    of presses, idle and wake on a made-up clock, with CartShelf's real idle_light and each step of its fade."""

    def setUp(self):
        from cartshelf import idle_light, screensaver
        self.ss = screensaver
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now, self.pct, self.n = 1000.0, 20, 0
        self.held = Path(tmp.name) / "held"
        self.kind = "brightness"
        for m in (osd, idle_light):
            p = mock.patch.object(m, "time", mock.Mock(monotonic=lambda: self.now, sleep=lambda s: None))
            p.start()
            self.addCleanup(p.stop)
        self.light = idle_light.IdleLight(mock.Mock(live_brightness=lambda: self.pct, set_backlight=self.set_light),
                                          mock.Mock(data_dir=tmp.name, idle_backlight=10))
        self.asked = 0
        self.w = osd.LevelWatcher(self.volume, lambda: self.pct, held=self.held, backlight=lambda: self.pct,
                                  which=lambda: self.kind, light_percent=lambda: self.pct, sleep=lambda s: None,
                                  key_up=Path(tmp.name) / "up")
        self.w.own_light = self.light.moving
        self.state = self.w._seed()
        self.cards = []
        post = self.w._post
        self.w._post = lambda kind, value, why: (self.cards.append((kind, value)), post(kind, value, why))

    def volume(self):
        self.asked += 1
        return 50

    def set_light(self, percent):
        self.pct = percent
        self.w.step(self.state)                 # the watcher's thread looks in the middle of it
        return True

    def run_for(self, seconds, step=1 / 30):
        end = self.now + seconds
        while self.now < end:
            self.now += step
            self.light.tick(self.now)
            self.w.step(self.state)

    def tap(self, level, leave=True):
        self.n += 1
        self.held.write_text("")
        os.utime(self.held, ns=(self.n * 10 ** 9,) * 2)
        self.pct = level
        self.w.step(self.state)
        self.run_for(0.12)
        if not leave:
            self.held.unlink()

    def idle_and_wake(self):
        self.cards.clear()
        self.light.on_change(self.ss.OFF, "idle")
        self.assertEqual(self.pct, 10)
        self.run_for(20)
        self.light.on_change("idle", self.ss.OFF)
        self.run_for(20)
        self.assertEqual(self.pct, 35)
        self.assertEqual(self.cards, [])

    def presses(self, leave):
        self.tap(15, leave)
        self.run_for(14)
        for level in (20, 25, 30, 35):
            self.tap(level, leave)
        self.assertEqual(self.cards[-1], ("brightness", 35))

    def test_idle_and_wake_after_quick_taps_show_no_card(self):
        for leave in (True, False):
            for kind in ("brightness", None, "volume"):
                with self.subTest(leave=leave, kind=kind):
                    self.kind = "brightness"
                    self.presses(leave)
                    if kind != "brightness":
                        self.kind = kind
                        self.tap(35, leave)
                    self.run_for(60)
                    self.assertFalse(self.w.active(self.state, self.now))
                    for _ in range(3):
                        self.idle_and_wake()

    def test_even_an_idle_right_after_a_press_shows_no_card(self):
        for kind in ("brightness", None):
            for wait in (0.0, 0.3, 0.6, 1.0, 1.45):
                with self.subTest(kind=kind, wait=wait):
                    self.kind = kind
                    self.tap(35)
                    self.run_for(wait)
                    self.cards.clear()
                    self.light.on_change(self.ss.OFF, "idle")
                    self.run_for(0.2)
                    self.light.on_change("idle", self.ss.OFF)
                    self.run_for(5)
                    self.assertNotIn("brightness", [k for k, _v in self.cards])

    def test_a_press_after_a_file_left_behind_still_shows_its_card(self):
        self.presses(True)
        self.run_for(60)
        self.cards.clear()
        self.tap(40)
        self.assertEqual(self.cards[-1], ("brightness", 40))

    def test_a_long_hold_is_followed_to_its_end(self):
        self.tap(40)
        for level in range(45, 101, 5):
            self.pct = level
            self.run_for(0.15)
            self.assertEqual(self.w.latest[:2], ("brightness", level))

    def test_a_volume_key_s_file_left_behind_is_not_asked_about_for_good(self):
        self.kind = "volume"
        self.tap(20)
        self.run_for(5)
        self.asked = 0
        self.run_for(60)
        self.assertEqual(self.asked, 0)

    def test_a_brightness_key_during_the_way_back_shows_where_it_ends(self):
        self.pct = 35
        self.light.on_change(self.ss.OFF, "idle")
        self.run_for(5)
        self.light.on_change("idle", self.ss.OFF)
        self.tap(self.pct)
        self.run_for(1)
        self.assertEqual(self.w.latest[:2], ("brightness", 35))

    def test_a_file_there_at_the_start_or_after_a_game_is_no_press(self):
        self.tap(20)
        self.cards.clear()
        self.state = self.w._seed()
        self.run_for(5)
        self.assertEqual(self.cards, [])


class KeyKindTests(unittest.TestCase):
    def test_brightness_mark_from_volume_key_sh(self):
        with tempfile.TemporaryDirectory() as tmp:
            mark, uptime = Path(tmp) / "mark", Path(tmp) / "uptime"
            uptime.write_text("1234.56 999.0\n")
            self.assertFalse(osd.brightness_marked(mark, uptime))      # no mark
            mark.write_text("123420\n")                                 # 0.36 s ago
            self.assertTrue(osd.brightness_marked(mark, uptime))
            mark.write_text("123000\n")                                 # 4.56 s ago
            self.assertFalse(osd.brightness_marked(mark, uptime))

    def test_recognises_cartshelfs_volume_key_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            (proc / "77").mkdir()
            (proc / "77" / "cmdline").write_bytes(bytes([0]).join(
                [b"/bin/sh", b"/userdata/system/retroshelf/volume-key.sh", b"briup", b""]))  # RENAME-STEP2
            self.assertEqual(osd.key_kind(proc), "brightness")

    def test_reads_volume_buttons_argument(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            self.assertIsNone(osd.key_kind(proc))
            (proc / "self").mkdir()
            other = proc / "12"
            other.mkdir()
            (other / "cmdline").write_bytes(bytes([0]).join([b"python3", b"main.py", b""]))
            self.assertIsNone(osd.key_kind(proc))
            for arg, kind in ((b"briup", "brightness"), (b"bridown", "brightness"),
                              (b"volup", "volume"), (b"voldown", "volume")):
                vb = proc / "345"
                vb.mkdir(exist_ok=True)
                (vb / "cmdline").write_bytes(bytes([0]).join([b"/bin/bash", b"/usr/bin/volume-button", arg, b""]))
                self.assertEqual(osd.key_kind(proc), kind, arg)
            # brightness and volume scripts both running (MENU + volume): brightness wins
            (proc / "345" / "cmdline").write_bytes(bytes([0]).join([b"/bin/bash", b"/usr/bin/volume-button", b"volup", b""]))
            (proc / "346").mkdir()
            (proc / "346" / "cmdline").write_bytes(bytes([0]).join([b"/bin/bash", b"/usr/bin/volume-button", b"briup", b""]))
            self.assertEqual(osd.key_kind(proc), "brightness")


if __name__ == "__main__":
    unittest.main()
