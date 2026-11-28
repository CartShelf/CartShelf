"""pc/taskbar_slide.py (prototype): a made-up taskbar. Nothing of Windows is asked or set."""
import unittest
from types import SimpleNamespace

from cartshelf import display_mode
from cartshelf.pc import taskbar_slide as ts

AREA = (2, 2, 2558, 1438)                     # auto-hide: the whole display, 2 px short
OUT, IN = (0, 1392, 2560, 1440), (0, 1438, 2560, 1486)


class Covers(unittest.TestCase):
    def test_only_a_bar_that_is_out_at_the_bottom(self):
        for bar, want in ((OUT, 46), (IN, 0), ((0, 1415, 2560, 1463), 23), (None, 0), ((0, 0, 2560, 48), 0), ((0, 0, 48, 1440), 0), ((2512, 0, 2560, 1440), 0),
                          ((2560, 1392, 5120, 1440), 0), ((0, 1000, 2560, 1440), 0), ((-2560, 1392, 0, 1440), 0),
                          ((1300, 1392, 3860, 1440), 0), ((0, 1300, 2560, 1348), 0)):
            self.assertEqual(ts.covers(bar, AREA), want, bar)


class Sliding(unittest.TestCase):
    def test_up_and_down(self):
        s = ts.Slide()
        self.assertEqual((s.lift(0.0), s.moving(0.0)), (0, False))
        s.to(46, 1.0)
        got = [s.lift(1.0 + k * ts.SLIDE_S / 10) for k in range(11)]
        self.assertEqual((got[0], got[-1]), (0, 46))
        self.assertEqual(got, sorted(got))
        self.assertFalse(s.moving(1.001 + ts.SLIDE_S))
        s.to(0, 2.0)
        mid = s.lift(2.0 + ts.SLIDE_S / 3)
        self.assertTrue(0 < mid < 46 - 46 / 3)                                  # (eased: most of the way at first)
        s.to(46, 2.0 + ts.SLIDE_S / 3)                # turned round half way: no jump
        self.assertEqual(s.lift(2.0 + ts.SLIDE_S / 3), mid)

    def test_the_same_goal_again_doesn_t_start_anew(self):
        s = ts.Slide()
        s.to(46, 1.0)
        half = s.lift(1.0 + ts.SLIDE_S / 2)
        s.to(46, 1.0 + ts.SLIDE_S / 2)
        self.assertGreaterEqual(s.lift(1.0 + ts.SLIDE_S / 2 + 0.01), half)
        self.assertFalse(s.moving(1.001 + ts.SLIDE_S))

    def test_calm_is_at_once(self):
        s = ts.Slide()
        s.to(46, 1.0, calm=True)
        self.assertEqual((s.lift(1.0), s.moving(1.0)), (46, False))


class Follows(unittest.TestCase):
    def setUp(self):
        self.asked, self.bars, self.hides = [], [IN], True
        self.setting = []
        self.f = ts.Follower(SimpleNamespace(taskbars=lambda: self.asked.append(1) or self.bars, auto_hides=lambda: self.setting.append(1) or self.hides))
        self.addCleanup(ts.SLIDE.__setitem__, 0, True)

    def run_to(self, t0, t1):
        t, out = t0, []
        while t <= t1:
            self.f.tick(AREA, t)
            out.append(self.f.slide.lift(t))
            t += 1 / 60
        return out

    def test_out_and_in_again(self):
        self.assertEqual(set(self.run_to(10, 11)), {0})
        self.bars = [OUT]
        got = self.run_to(11.01, 12)
        self.assertEqual(got[-1], 46)
        self.assertLessEqual(max(b - a for a, b in zip(got, got[1:])), 14)          # smooth
        self.bars = [IN]
        self.assertEqual(self.run_to(12.01, 13)[-1], 0)

    def test_asked_seldom_and_not_at_all_without_auto_hide(self):
        self.run_to(10, 20)
        self.assertLessEqual(len(self.asked), 102)
        self.assertLessEqual(len(self.setting), 3)                                # the setting: seldom
        self.asked.clear()
        self.hides, self.bars = False, [OUT]
        self.f.hides_next = 0
        self.assertEqual(set(self.run_to(30, 32)), {0})
        self.assertEqual(self.asked, [])

    def test_the_fixed_one(self):
        ts.SLIDE[0] = False
        self.assertEqual(set(self.run_to(10, 11)), {48})                             # hidden or out: it stands there
        self.bars = [OUT]
        self.assertEqual(set(self.run_to(11, 12)), {48})
        self.bars = [(0, 0, 48, 1440)]                                               # at the side: no
        self.f.slide = ts.Slide()
        self.assertEqual(set(self.run_to(13, 14)), {0})


class Drawn(unittest.TestCase):
    def test_where_the_picture_is(self):
        x, y, w, h = display_mode.viewport_for((2556, 1436), (1280, 720), True, 46)
        self.assertEqual((y, y + h), (0, 1436 - 46))
        self.assertLess(w, 2553)
        self.assertEqual(display_mode.viewport_for((2556, 1436), (1280, 720), True), (1, 0, 2553, 1436))
        self.assertEqual(display_mode.viewport_for((2556, 1436), (1280, 720), False, 46), (1, 0, 2553, 1436))


if __name__ == "__main__":
    unittest.main()
