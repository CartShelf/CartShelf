"""PC: the window fits beside the taskbar on a small screen too (owner's OK of the picture, 2026-11-24). Made-up desktops only."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import display_mode  # noqa: E402
from cartshelf.app import App  # noqa: E402

FRAME = (8, 31, 8, 8)                    # Windows 11 at 100 %


def desk(w, h, bar=48, frame=FRAME, k=1):
    return (0, 0, w, h - bar * k), tuple(x * k for x in frame)


class Sizes(unittest.TestCase):
    def size(self, w, h, work="same", sharp=True, scale=1, draw=1.5):
        app = SimpleNamespace(cfg=SimpleNamespace(width=1280, height=720, draw_scale=draw, sharp_scaling=sharp, window_scale=scale), _keep_on=None)
        work = desk(w, h) if work == "same" else work
        with mock.patch.object(pygame.display, "get_desktop_sizes", return_value=[(w, h)]), mock.patch.object(display_mode, "_work", return_value=work):
            s = App.window_scale(app)
        return int(1280 * s), int(720 * s)

    def test_small_screens(self):
        for (w, h), want in (((1366, 768), (1200, 675)), ((1280, 800), (1264, 711)), ((1280, 720), (1120, 630)), ((1024, 768), (1008, 567))):
            for sharp in (True, False):
                got = self.size(w, h, sharp=sharp)
                self.assertEqual(got, want, (w, h, sharp))
                self.assertEqual(got[0] * 9, got[1] * 16)
                self.assertLessEqual((got[0] + 16, got[1] + 39 + 48), (w, h))
                self.assertLessEqual(got[1] + 39 + 48, h)

    def test_always_exactly_sixteen_to_nine(self):
        for k in range(40, 80):
            got = self.size(1366, 768, ((0, 0, 16 * k + 18, 9 * k + 41), FRAME))
            self.assertEqual(got, (16 * k, 9 * k))

    def test_where_it_fits_nothing_changes(self):
        for w, h in ((1440, 900), (1600, 900), (1920, 1080), (1920, 1200), (2560, 1440), (2560, 1600), (2880, 1800), (3840, 2160), (3440, 1440)):
            for work in (desk(w, h), desk(w, h, k=1.5 if h >= 1080 else 1), desk(w, h, k=2 if h >= 1440 else 1)):
                for sharp in (True, False):
                    for scale in (1, 2):
                        self.assertEqual(self.size(w, h, work, sharp, scale), self.size(w, h, None, sharp, scale), (w, h, work))

    def test_a_tall_taskbar_or_one_at_the_side(self):
        self.assertEqual(self.size(1366, 768, desk(1366, 768, bar=96)), (1120, 630))
        self.assertEqual(self.size(1366, 768, ((120, 0, 1366, 768), FRAME)), (1216, 684))

    def test_never_less_than_half_and_not_the_handheld_s_canvas(self):
        self.assertEqual(self.size(300, 200), (640, 360))
        self.assertEqual(self.size(1366, 768, draw=1.0), (1280, 720))


class TwoDisplays(unittest.TestCase):
    """A 1366x768 laptop (the main one) and a 4K screen beside it: the window follows the display it goes on (UI's read)."""
    FOUR = (1, (1366, 0, 3840, 2160))

    def work(self, on=None):
        return desk(1366, 768) if on is None else ((1366, 0, 1366 + 3840, 2160 - 96), tuple(2 * x for x in FRAME))

    def test_the_size(self):
        for on, want in ((None, (1200, 675)), (self.FOUR, (3072, 1728))):
            app = SimpleNamespace(cfg=SimpleNamespace(width=1280, height=720, draw_scale=1.5, sharp_scaling=True, window_scale=1), _keep_on=on)
            with mock.patch.object(pygame.display, "get_desktop_sizes", return_value=[(1366, 768), (3840, 2160)]), \
                    mock.patch.object(display_mode, "_work", side_effect=self.work):
                s = App.window_scale(app)
            self.assertEqual((int(1280 * s), int(720 * s)), want)

    def test_the_place(self):
        with mock.patch.object(display_mode, "_work", side_effect=self.work):
            self.assertEqual(display_mode.corner_for((1200, 675), (1366, 768)), (83, 34))
            self.assertIsNone(display_mode.corner_for((3072, 1728), (3840, 2160), self.FOUR))             # its own middle: fine
            x, y = display_mode.corner_for((3600, 1960), (3840, 2160), self.FOUR)
        self.assertGreaterEqual(x, 1366)
        self.assertGreaterEqual(y, 62)

    def test_both_ways_of_opening_ask_for_that_display(self):
        pygame.display.init()
        self.addCleanup(pygame.display.quit)
        with mock.patch.dict(os.environ), mock.patch.object(display_mode, "corner_for", return_value=None) as asked, \
                mock.patch.object(pygame.display, "set_mode"), mock.patch.object(pygame.mouse, "set_visible"):
            display_mode.open_window("windowed", (3072, 1728), on=self.FOUR)
            self.assertEqual(asked.call_args.args, ((3072, 1728), (3840, 2160), self.FOUR))
            win = SimpleNamespace(size=None, position=None, minimum_size=(1280, 720))
            asked.reset_mock()
            with mock.patch.object(pygame.display, "get_driver", return_value="windows"), mock.patch.object(display_mode, "_window_object", return_value=win), \
                    mock.patch.object(display_mode, "_renderer_of", return_value=SimpleNamespace(logical_size=None)), \
                    mock.patch.object(display_mode, "gpu_shown"), mock.patch.dict(os.environ, {"CARTSHELF_GPU": "1"}):
                self.assertIsNotNone(display_mode.open_gpu("windowed", (3072, 1728), (1280, 720), True, on=self.FOUR))
            self.assertEqual(asked.call_args.args, ((3072, 1728), (3840, 2160), self.FOUR))
            self.assertEqual(win.position, (1366 + 384, 216))                # (the place as before)


class Places(unittest.TestCase):
    def test_all_of_the_window_lies_beside_the_taskbar(self):
        for w, h, size in ((1366, 768, (1200, 675)), (1280, 800, (1264, 711)), (1280, 720, (1120, 630))):
            work, frame = desk(w, h)
            with mock.patch.object(display_mode, "_work", return_value=(work, frame)):
                x, y = display_mode.corner_for(size, (w, h)) or ((w - size[0]) // 2, (h - size[1]) // 2)
            self.assertGreaterEqual((x - 8, y - 31), (0, 0))
            self.assertGreaterEqual(y - 31, 0)
            self.assertLessEqual(x + size[0] + 8, work[2])
            self.assertLessEqual(y + size[1] + 8, work[3])

    def test_the_middle_where_that_is_fine_or_nothing_is_known(self):
        with mock.patch.object(display_mode, "_work", return_value=desk(1920, 1080)):
            self.assertIsNone(display_mode.corner_for((1536, 864), (1920, 1080)))
        with mock.patch.object(display_mode, "_work", return_value=None):
            self.assertIsNone(display_mode.corner_for((1280, 720), (1280, 720)))
            self.assertIsNone(display_mode.room())

    def test_a_window_that_can_t_fit_keeps_its_title_bar(self):
        with mock.patch.object(display_mode, "_work", return_value=desk(800, 400)):
            self.assertEqual(display_mode.corner_for((1280, 720), (800, 400)), (8, 31))

    def test_headless_it_is_not_asked(self):
        pygame.display.init()
        self.addCleanup(pygame.display.quit)
        with mock.patch("cartshelf.pc.desk_win.work_of", return_value=desk(1366, 768), create=True) as asked:
            self.assertIsNone(display_mode._work())
        asked.assert_not_called()

    def test_the_cpu_way_opens_there_too(self):
        pygame.display.init()
        self.addCleanup(pygame.display.quit)
        keep = {k: os.environ.get(k) for k in ("SDL_VIDEO_WINDOW_POS", "SDL_VIDEO_CENTERED")}

        def back():
            for k, v in keep.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v
        self.addCleanup(back)
        with mock.patch.object(display_mode, "corner_for", return_value=(88, 33)):
            display_mode.open_window("windowed", (1200, 675))
            self.assertEqual(os.environ["SDL_VIDEO_WINDOW_POS"], "88,33")
            display_mode.open_window("fullscreen", (1200, 675))
            self.assertNotIn("SDL_VIDEO_WINDOW_POS", os.environ)
        with mock.patch.object(display_mode, "corner_for", return_value=None):
            display_mode.open_window("windowed", (1200, 675))
            self.assertNotIn("SDL_VIDEO_WINDOW_POS", os.environ)
            self.assertEqual(os.environ["SDL_VIDEO_CENTERED"], "1")

    def test_the_gpu_way(self):
        pygame.display.init()
        self.addCleanup(pygame.display.quit)
        for target, small in (((1200, 675), True), ((1536, 864), False)):
            win = SimpleNamespace(size=None, position=None, minimum_size=(1280, 720))
            with mock.patch.object(pygame.display, "get_driver", return_value="windows"), mock.patch.object(display_mode, "_window_object", return_value=win), \
                    mock.patch.object(display_mode, "_renderer_of", return_value=SimpleNamespace(logical_size=None)), mock.patch.object(display_mode, "gpu_shown"), \
                    mock.patch.object(display_mode, "desktop_size", return_value=(1366, 768) if small else (1920, 1080)), \
                    mock.patch.object(display_mode, "_work", return_value=desk(1366, 768) if small else desk(1920, 1080)), \
                    mock.patch.dict(os.environ, {"SDL_RENDER_SCALE_QUALITY": "linear", "CARTSHELF_GPU": "1"}):
                got = display_mode.open_gpu("windowed", target, (1280, 720), True)
            self.assertIsNotNone(got)
            self.assertEqual(win.size, target)
            self.assertEqual(win.minimum_size, (1, 1) if small else (1280, 720))
            self.assertEqual(win.position, (83, 34) if small else (192, 108))


@unittest.skipUnless(sys.platform == "win32", "Windows")
class Windows(unittest.TestCase):
    def test_the_real_one_answers_sensibly(self):
        from cartshelf.pc import desk_win
        got = desk_win.work_of()
        self.assertIsNotNone(got)
        (l, t, r, b), frame = got
        for m in desk_win.Desk().monitors():
            x, y, x2, y2 = m.rect
            self.assertEqual(desk_win.work_of((x, y, x2 - x, y2 - y))[0], m.work)
        self.assertIsNone(desk_win.work_of((-99999, 5, 10, 10)))             # a display that is gone: not known
        self.assertTrue(r > l and b > t)
        self.assertTrue(all(0 < x < 200 for x in frame), frame)
        self.assertGreater(frame[1], frame[3])                          # the title bar is on top


if __name__ == "__main__":
    unittest.main()
