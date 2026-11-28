"""Volume / brightness pop-up: the watcher, with fake files instead of the device's."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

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
