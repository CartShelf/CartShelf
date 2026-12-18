"""Screensaver logic: idle timer, dim / blank, wake, busy, slideshow timing. Fake clock, no pygame."""
import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import screensaver as ss  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def adv(self, s):
        self.t += s


def arts(n):
    return [ss.Art(Path(f"a{i}.png"), f"Game {i}", "GBA") for i in range(n)]


class DimTests(unittest.TestCase):
    def setUp(self):
        self.c = Clock()
        self.log = []
        self.s = ss.Saver(ss.DIM, 3, 60, self.c, on_change=lambda a, b: self.log.append((a, b)))

    def run_for(self, seconds, busy=False):
        for _ in range(int(seconds)):
            self.c.adv(1)
            self.s.update(busy)

    def test_dims_after_idle_then_blanks(self):
        self.run_for(179)
        self.assertEqual(self.s.state, ss.OFF)
        self.run_for(1)
        self.assertEqual(self.s.state, ss.DIM)
        self.run_for(59)
        self.assertEqual(self.s.state, ss.DIM)
        self.run_for(1)
        self.assertEqual(self.s.state, ss.BLANK)
        self.assertEqual(self.log, [(ss.OFF, ss.DIM), (ss.DIM, ss.BLANK)])

    def test_blank_never_stays_dim(self):
        self.s.set_options(blank_s=0)
        self.run_for(3000)
        self.assertEqual(self.s.state, ss.DIM)

    def test_input_resets_timer(self):
        self.run_for(170)
        self.assertFalse(self.s.note_input())     # not active: not swallowed
        self.run_for(170)
        self.assertEqual(self.s.state, ss.OFF)

    def test_any_press_wakes_and_is_swallowed_once(self):
        self.run_for(200)
        self.assertTrue(self.s.active)
        self.assertTrue(self.s.note_input())
        self.assertEqual(self.s.state, ss.OFF)
        self.assertFalse(self.s.note_input())
        self.run_for(179)
        self.assertEqual(self.s.state, ss.OFF)    # timer restarted from the wake

    def test_wake_from_blank(self):
        self.run_for(300)
        self.assertEqual(self.s.state, ss.BLANK)
        self.assertTrue(self.s.note_input())

    def test_off_setting_never_starts(self):
        self.s.set_options(minutes=0)
        self.run_for(5000)
        self.assertEqual(self.s.state, ss.OFF)
        self.assertIsNone(self.s.fps_cap())

    def test_turning_off_while_active_wakes(self):
        self.run_for(200)
        self.s.set_options(minutes=0)
        self.assertEqual(self.s.state, ss.OFF)

    def test_busy_blocks_and_wakes_without_swallow(self):
        self.run_for(10000, busy=True)
        self.assertEqual(self.s.state, ss.OFF)
        self.run_for(200)
        self.assertTrue(self.s.active)
        self.s.update(busy=True)                  # a game starts launching
        self.assertEqual(self.s.state, ss.OFF)
        self.run_for(179)
        self.assertEqual(self.s.state, ss.OFF)    # idle counts from the busy end

    def test_fps_caps_are_low_on_battery(self):
        self.run_for(200)
        self.assertEqual(self.s.fps_cap(), 10)
        self.run_for(100)
        self.assertEqual(self.s.fps_cap(), 4)

    def test_longest_setting_ends_before_knulli_suspend(self):
        self.assertLess((max(ss.MINUTE_CHOICES)) * 60 + max(ss.BLANK_CHOICES), 15 * 60)

    def test_no_slideshow_on_handheld_mode(self):
        s = ss.Saver(ss.DIM, 1, 60, self.c, art=arts(5))
        self.assertIsNone(s.slideshow)


class OptionTests(unittest.TestCase):
    def test_snap_and_defaults(self):
        s = ss.Saver(ss.DIM, 4, 70, Clock())
        self.assertIn(s.minutes, ss.MINUTE_CHOICES)
        self.assertIn(s.blank_s, ss.BLANK_CHOICES)
        self.assertEqual(ss.nearest("junk", ss.MINUTE_CHOICES, 3), 3)

    def test_from_config_defaults_per_build(self):
        lite = ss.from_config(SimpleNamespace(profile="rg34xx-sp"))
        pc = ss.from_config(SimpleNamespace(profile="pc", screensaver_style="art"), art=arts(3))
        self.assertEqual((lite.mode, lite.minutes, lite.blank_s), (ss.DIM, 3, 0))      # the spotlight: never black (owner 2026-12-18)
        self.assertEqual((pc.mode, pc.minutes), (ss.SHOW, 5))
        self.assertIsNotNone(pc.slideshow)
        pc = ss.from_config(SimpleNamespace(profile="pc"), art=arts(3))                  # the lamp (owner, 2026-11-25)
        self.assertEqual((pc.mode, pc.minutes, pc.blank_s, pc.slideshow), (ss.DIM, 5, 600, None))

    def test_from_config_saved_values(self):
        s = ss.from_config(SimpleNamespace(profile="rg34xx-sp", screensaver_minutes=10, screensaver_blank_s=120, screensaver_style="dim"))
        self.assertEqual((s.minutes, s.blank_s), (10, 120))
        s = ss.from_config(SimpleNamespace(profile="rg34xx-sp", screensaver_minutes=10, screensaver_blank_s=120))   # saved before 0.9.14
        self.assertEqual((s.minutes, s.blank_s), (10, 0))
        s = ss.from_config(SimpleNamespace(profile="pc", screensaver_minutes=10, screensaver_blank_s=120, screensaver_dark_m=30))
        self.assertEqual((s.minutes, s.blank_s), (10, 1800))

    def test_handheld_looks(self):
        def look(**kw):
            return ss.lite_look(SimpleNamespace(**kw)), ss.lite_blank(SimpleNamespace(**kw))
        self.assertEqual(look(), ("spot", 0))
        self.assertEqual(look(screensaver_style="lamp", screensaver_blank_s=60), ("spot", 0))
        self.assertEqual(look(screensaver_style="dim", screensaver_blank_s=0), ("dim", 0))
        self.assertEqual(look(screensaver_style="dim", screensaver_blank_s=60), ("dark60", 60))
        self.assertEqual(look(screensaver_style="dim", screensaver_blank_s=45), ("dark30", 30))
        self.assertEqual([v for v, _ in ss.LITE_LOOKS], ["spot", "dim"] + [f"dark{s}" for s in ss.BLANK_CHOICES if s])

    def test_labels(self):
        self.assertEqual(ss.minute_label(0), "Off")
        self.assertEqual(ss.minute_label(1), "1 minute")
        self.assertEqual(ss.blank_label(30), "30 seconds")
        self.assertEqual(ss.blank_label(120), "2 minutes")


class SlideshowTests(unittest.TestCase):
    def test_timing_and_crossfade(self):
        sh = ss.Slideshow(arts(4), random.Random(1))
        f = sh.frame(0)
        self.assertEqual(f.veil, 1.0)
        self.assertIsNone(f.nxt)
        mid = sh.frame(ss.HOLD - ss.FADE / 2)
        self.assertIsNotNone(mid.nxt)
        self.assertAlmostEqual(mid.fade, 0.5)
        after = sh.frame(ss.HOLD + 1)
        self.assertIs(after.cur, mid.nxt)
        self.assertEqual(sh.frame(ss.HOLD * 3).veil, 0.0)

    def test_reproducible_and_covers_all(self):
        a = ss.Slideshow(arts(6), random.Random(7))
        b = ss.Slideshow(arts(6), random.Random(7))
        seq = [a.slide(i).art.path for i in range(6)]
        self.assertEqual(seq, [b.slide(i).art.path for i in range(6)])
        self.assertEqual(len(set(seq)), 6)

    def test_no_repeat_across_reshuffle(self):
        sh = ss.Slideshow(arts(3), random.Random(3))
        seq = [sh.slide(i).art.path for i in range(60)]
        self.assertTrue(all(x != y for x, y in zip(seq, seq[1:])))

    def test_drop_and_empty(self):
        sh = ss.Slideshow(arts(2), random.Random(2))
        sh.drop(Path("a0.png"))
        self.assertTrue(all(sh.slide(i).art.path == Path("a1.png") for i in range(5)))
        sh.drop(Path("a1.png"))
        self.assertFalse(sh)
        self.assertIsNone(sh.frame(5))

    def test_saver_show_falls_back_to_dim_without_art(self):
        c = Clock()
        s = ss.Saver(ss.SHOW, 1, 60, c, art=())
        c.adv(61)
        s.update()
        self.assertEqual(s.state, ss.DIM)
        c2 = Clock()
        s2 = ss.Saver(ss.SHOW, 1, 60, c2, art=arts(2), rng=random.Random(1))
        c2.adv(61)
        s2.update()
        self.assertEqual(s2.state, ss.SHOW)
        self.assertIsNotNone(s2.frame())
        c2.adv(100)
        s2.update()
        self.assertEqual(s2.state, ss.SHOW)       # the show never blanks

    def test_collect_art(self):
        g = lambda t, ch, label=None: SimpleNamespace(title=t, choices=ch, label=label,
                                                      system=SimpleNamespace(name="GBA"))
        games = [g("A", (("label", Path("x.png")), ("box", Path("y.JPG")))),
                 g("B", (), Path("z.png")), g("C", (), None), g("D", (("label", Path("v.mp4")),)),
                 g("E", (("label", Path("x.png")),))]
        got = ss.collect_art(games)
        self.assertEqual([a.path.name for a in got], ["x.png", "y.JPG", "z.png"])
        self.assertEqual(got[0].system, "GBA")
        many = [g(str(i), (), Path(f"{i}.png")) for i in range(500)]
        self.assertEqual(len(ss.collect_art(many, 50, random.Random(1))), 50)


if __name__ == "__main__":
    unittest.main()
