"""display_mode.plan_for (PC speed fix 1, 2026-11-22): which windows the GPU scales and how, matching App.present's CPU
look case by case. Pure: no window is opened."""
import unittest

from cartshelf import display_mode as dm

C = (1280, 720)


class PlanTests(unittest.TestCase):
    def test_same_size_needs_no_scaling(self):
        self.assertIsNone(dm.plan_for((1280, 720), C, True))
        self.assertIsNone(dm.plan_for((1280, 720), C, False))

    def test_sharp_whole_number_is_gpu_nearest(self):
        p = dm.plan_for((2560, 1440), C, True)          # 1440p full screen: exactly 2x
        self.assertEqual((p["kind"], p["quality"], p["logical"]), ("direct", "nearest", C))
        p = dm.plan_for((3840, 2160), C, True)          # 4K: exactly 3x
        self.assertEqual((p["kind"], p["quality"]), ("direct", "nearest"))

    def test_sharp_with_a_border_stays_on_the_cpu(self):
        # 2.1x: a whole-number 2x step fills 95 %, so today it's crisp with a thin black border: keep that exact
        self.assertIsNone(dm.plan_for((2688, 1512), C, True))

    def test_sharp_falls_back_to_smooth_like_present_does(self):
        # 2880x1800 (16:10): 2 / 2.25 = 89 %: filled since 2026-11-23 (owner), a 2x step and the rest smooth
        p = dm.plan_for((2880, 1800), C, True)
        self.assertEqual((p["kind"], p["n"], p["logical"]), ("mid", 2, (2560, 1440)))
        self.assertEqual(dm.viewport_for((2880, 1800), p["logical"]), (0, 90, 2880, 1620))      # only thin bars above and below
        # 1080p: 1.5x, a 1x step would fill 67 %: App.present smooths it; so does the GPU
        p = dm.plan_for((1920, 1080), C, True)
        self.assertEqual((p["kind"], p["quality"], p["logical"]), ("direct", "linear", C))

    def test_smooth_at_two_or_more_keeps_the_whole_number_step(self):
        p = dm.plan_for((3072, 1728), C, False)         # the owner's window on 4K at 150 %: 2.4x
        self.assertEqual((p["kind"], p["n"], p["quality"], p["logical"]), ("mid", 2, "linear", (2560, 1440)))
        p = dm.plan_for((3072, 1728), C, True)          # sharp on, but 2 / 2.4 = 83 %: the same smooth look
        self.assertEqual((p["kind"], p["n"]), ("mid", 2))

    def test_smooth_below_two_is_one_linear_stretch(self):
        p = dm.plan_for((1536, 864), C, False)
        self.assertEqual((p["kind"], p["quality"], p["logical"]), ("direct", "linear", C))

    def test_852_canvas_on_1440p_window_is_sharp_2x(self):
        p = dm.plan_for((1704, 960), (852, 480), True)
        self.assertEqual((p["kind"], p["quality"], p["logical"]), ("direct", "nearest", (852, 480)))


if __name__ == "__main__":
    unittest.main()
