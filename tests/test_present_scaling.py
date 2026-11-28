"""App.present (project B step 0, 2026-11-22): with sharp scaling off, a window 2x or more the canvas gets a
whole-number nearest step first, then a smooth step for the rest; sharp scaling and small windows as before."""
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf.app import App  # noqa: E402


def frame(w=852, h=480):
    s = pygame.Surface((w, h))
    for x in range(0, w, 3):                      # fine stripes: any scaling difference shows
        pygame.draw.line(s, (255, 255, 255) if x % 2 else (200, 40, 40), (x, 0), (x, h))
    pygame.draw.circle(s, (40, 200, 90), (w // 2, h // 2), 60)
    return s


class PresentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    # (no pygame.quit() afterwards: it would leave art's cached fonts dead for the next test module)

    def present(self, win_size, sharp, canvas=(852, 480), build="", back=None):
        app = SimpleNamespace(back=back, _gpu=None, canvas=frame(*canvas), window=pygame.Surface(win_size),
                              cfg=SimpleNamespace(width=canvas[0], height=canvas[1], sharp_scaling=sharp), build=build)
        App._present(app)                  # (present() itself only adds the PC's GPU watch)
        return app

    def test_project_b_canvas_on_1080p_fills_the_screen_even_with_sharp_scaling(self):
        """B9 (2026-11-22): 1280x720 on 1080p is 1.5x; a whole-number 1x step would leave a wide border, so
        sharp scaling falls back to the smooth path there; on 1440p (exactly 2x) it stays sharp."""
        app = self.present((1920, 1080), sharp=True, canvas=(1280, 720))
        want = pygame.transform.smoothscale(app.canvas, (1920, 1080))
        self.assertTrue(self.same(app.window, want))
        app = self.present((2560, 1440), sharp=True, canvas=(1280, 720))
        self.assertTrue(self.same(app.window, pygame.transform.scale(app.canvas, (2560, 1440))))

    def test_the_pc_fills_a_16_10_screen(self):
        """Owner, 2026-11-23: no border all round on 2880x1800 (2 / 2.25 = 89 %); elsewhere as before; 95 % stays crisp."""
        C = (1280, 720)
        app = self.present((2880, 1800), sharp=True, canvas=C, build="pc")
        want = pygame.transform.smoothscale(pygame.transform.scale(app.canvas, (2560, 1440)), (2880, 1620))
        self.assertTrue(self.same(self.placed(app, (2880, 1620)), want))
        self.assertEqual(app._shown, (0, 90, 2880, 1620))
        app = self.present((2880, 1800), sharp=True, canvas=C)                      # not the PC
        self.assertEqual(app._shown, (160, 180, 2560, 1440))
        for size, shown in (((2560, 1600), (0, 80, 2560, 1440)), ((2688, 1512), (64, 36, 2560, 1440)), ((3840, 2160), (0, 0, 3840, 2160))):
            app = self.present(size, sharp=True, canvas=C, build="pc")
            self.assertEqual(app._shown, shown)
            self.assertTrue(self.same(self.placed(app, shown[2:]), pygame.transform.scale(app.canvas, shown[2:])))

    def test_the_pointer_follows(self):
        from cartshelf import pointer
        app = self.present((2880, 1800), sharp=True, canvas=(1280, 720), build="pc")
        for at, want in (((0, 90), (0, 0)), ((1440, 900), (640, 360)), ((2879, 1709), (1279, 719)), ((5, 89), None), ((5, 1710), None)):
            self.assertEqual(pointer.to_canvas(at, app._shown, (1280, 720)), want)

    LOW = (((2880, 1704), (0, 84, 2880, 1620)), ((2880, 1798), (0, 178, 2880, 1620)), ((2560, 1392), (42, 0, 2475, 1392)), ((1366, 720), (43, 0, 1280, 720)),
           ((2560, 1440), (0, 0, 2560, 1440)), ((2688, 1512), (64, 72, 2560, 1440)), ((1280, 1024), (0, 304, 1280, 720)))

    def test_the_background_mode_stands_on_the_bottom_edge(self):
        """Owner, 2026-11-24: "how come the bottom ui has a gap between it and the task bar?" """
        back = SimpleNamespace(on=True, lift=lambda: 0, edge=lambda c: (10, 60, 200))
        for size, want in self.LOW:
            app = self.present(size, sharp=True, canvas=(1280, 720), build="pc", back=back)
            x, y, w, h = app._shown or (0, 0, *size)
            self.assertLessEqual(max(abs(p - q) for p, q in zip((x, y, w, h), want)), 1, size)
            self.assertEqual(y + h, size[1], size)                                                  # nothing below
            plain = self.present(size, sharp=True, canvas=(1280, 720), build="pc")
            px, py, pw, ph = plain._shown or (0, 0, *size)
            self.assertEqual((x, w, h), (px, pw, ph), size)                                         # only higher or lower
            self.assertTrue(self.same(app.window.subsurface((x, y, w, h)), plain.window.subsurface((px, py, pw, ph))), size)
            if y:
                self.assertEqual({tuple(app.window.get_at((i, j)))[:3] for i in (0, size[0] // 2, size[0] - 1) for j in (0, y - 1)}, {(10, 60, 200)}, size)

    def test_it_stands_on_a_taskbar_that_is_out(self):
        """Whole: nothing of it goes off the screen (UI's review); it ends where the taskbar begins."""
        back = SimpleNamespace(on=True, lift=lambda: 46, edge=lambda c: (10, 60, 200))
        for size, sharp in (((2880, 1704), True), ((2560, 1440), True), ((1280, 720), True), ((2880, 1704), False), ((1920, 1080), False)):
            app = self.present(size, sharp=sharp, canvas=(1280, 720), build="pc", back=back)
            x, y, w, h = app._shown
            self.assertGreaterEqual(y, 0, size)
            self.assertEqual(y + h, size[1] - 46, size)
            self.assertLessEqual(abs(w / h - 1280 / 720), 0.01, size)
            self.assertEqual(tuple(app.window.get_at((size[0] // 2, size[1] - 10)))[:3], (10, 60, 200), size)     # under it: the edge colour

    def test_the_gpu_is_told_when_it_goes_up(self):
        from unittest import mock
        from cartshelf import display_mode as dm
        seen = []
        plan = {"logical": (2560, 1440), "renderer": SimpleNamespace(set_viewport=lambda r: seen.append(tuple(r)))}
        with mock.patch.object(pygame.display, "get_window_size", return_value=(2880, 1704)):
            got = [dm.gpu_shown(plan, True, lift)[1] for lift in (0, 0, 46, 46, 0)]
        self.assertEqual(got, [84, 84, 84 - 46 + 46 * 0, 84 - 46, 84][:2] + [dm.viewport_for((2880, 1704), (2560, 1440), True, 46)[1]] * 2 + [84])
        x, y, w, h = dm.viewport_for((2880, 1704), (2560, 1440), True, 46)
        self.assertEqual(y + h, 1704 - 46)
        x, y, w, h = dm.viewport_for((2560, 1440), (2560, 1440), True, 46)
        self.assertEqual((y, y + h, w < 2560), (0, 1394, True))
        self.assertEqual(len(seen), 3)

    def test_off_it_is_in_the_middle_again(self):
        back = SimpleNamespace(on=False, edge=lambda c: self.fail("asked"))
        app = self.present((2880, 1704), sharp=True, canvas=(1280, 720), build="pc", back=back)
        self.assertEqual(app._shown, (0, 42, 2880, 1620))

    def test_the_pointer_follows_it_down(self):
        from cartshelf import pointer
        app = self.present((2880, 1704), sharp=True, canvas=(1280, 720), build="pc", back=SimpleNamespace(on=True, lift=lambda: 0, edge=lambda c: (0, 0, 0)))
        for at, want in (((0, 84), (0, 0)), ((1440, 894), (640, 360)), ((2879, 1703), (1279, 719)), ((5, 83), None)):
            self.assertEqual(pointer.to_canvas(at, app._shown, (1280, 720)), want)

    def test_the_gpu_s_place_is_the_same(self):
        from unittest import mock
        from cartshelf import display_mode as dm
        seen = []
        plan = {"logical": (2560, 1440), "renderer": SimpleNamespace(set_viewport=lambda r: seen.append(tuple(r)))}
        with mock.patch.object(pygame.display, "get_window_size", return_value=(2880, 1704)):
            got = [dm.gpu_shown(plan, low) for low in (False, False, True, True, False)]
        self.assertEqual(got, [(0, 42, 2880, 1620)] * 2 + [(0, 84, 2880, 1620)] * 2 + [(0, 42, 2880, 1620)])
        self.assertEqual(seen, [(0, 42, 2880, 1620), (0, 84, 2880, 1620), (0, 42, 2880, 1620)])       # told when it changes only
        for size, want in self.LOW:
            x, y, w, h = dm.viewport_for(size, (1280, 720), True)
            self.assertEqual(y + h, size[1])
            self.assertEqual(dm.viewport_for(size, (1280, 720)), (x, (size[1] - h) // 2, w, h))

    def test_the_gpu_is_told_in_the_background_mode_only(self):
        from unittest import mock
        from cartshelf import display_mode as dm
        for back, low in ((None, False), (SimpleNamespace(on=False), False), (SimpleNamespace(on=True, lift=lambda: 0, edge=lambda c: (1, 2, 3)), True)):
            app = SimpleNamespace(canvas=frame(1280, 720), window=None, cfg=SimpleNamespace(width=1280, height=720, sharp_scaling=True), build="pc", back=back,
                                  _gpu={"kind": "direct", "renderer": SimpleNamespace(draw_color=None)})
            app.window = app.canvas
            with mock.patch.object(dm, "gpu_shown", return_value=(0, 0, 1, 1)) as told, mock.patch.object(pygame.display, "flip"):
                App._present(app)
            self.assertEqual(told.call_args.args[1:], (low, 0))

    def placed(self, app, size):
        ww, wh = app.window.get_size()
        return app.window.subsurface(((ww - size[0]) // 2, (wh - size[1]) // 2, *size))

    def same(self, a, b):
        return pygame.image.tobytes(a, "RGB") == pygame.image.tobytes(b, "RGB")

    def test_smooth_on_1080p_is_nearest_2x_then_smooth(self):
        app = self.present((1920, 1080), sharp=False)
        size = (int(852 * 2.25), 1080)
        mid = pygame.transform.scale(app.canvas, (1704, 960))
        want = pygame.transform.smoothscale(mid, size)
        self.assertTrue(self.same(self.placed(app, size), want))
        self.assertFalse(self.same(want, pygame.transform.smoothscale(app.canvas, size)))   # not the old look

    def test_sharp_is_unchanged(self):
        app = self.present((1920, 1080), sharp=True)
        want = pygame.transform.scale(app.canvas, (1704, 960))
        self.assertTrue(self.same(self.placed(app, (1704, 960)), want))

    def test_small_windows_stay_one_smooth_step(self):
        app = self.present((1280, 720), sharp=False)             # 1.5x: below 2, as before
        size = (int(852 * 1.5), 720)
        self.assertTrue(self.same(self.placed(app, size), pygame.transform.smoothscale(app.canvas, size)))

    def test_same_size_window_is_a_plain_copy(self):
        app = self.present((852, 480), sharp=False)
        self.assertTrue(self.same(app.window, app.canvas))


class WindowSizeTests(unittest.TestCase):
    """App.window_scale (B9 follow-up, owner 2026-11-22): the PC's 1280x720 canvas opens its window at the
    largest size within WINDOW_FILL of the desktop (smooth-scaled), not a whole-number step (1280 or 2560 on
    1440p); a canvas drawn at 1x keeps the old whole-number rule."""

    def scale_for(self, desktop, width, height, draw_scale, sharp=True, want=2):
        from unittest import mock
        app = SimpleNamespace(cfg=SimpleNamespace(width=width, height=height, draw_scale=draw_scale,
                                                  sharp_scaling=sharp, window_scale=want))
        with mock.patch.object(pygame.display, "get_desktop_sizes", return_value=[desktop]):
            return App.window_scale(app)

    def test_1440p_opens_big(self):
        s = self.scale_for((2560, 1440), 1280, 720, 1.5)
        self.assertEqual((int(1280 * s), int(720 * s)), (2048, 1152))     # 80% of the screen

    def test_1080p_opens_at_a_sensible_size(self):
        s = self.scale_for((1920, 1080), 1280, 720, 1.5)
        self.assertEqual((int(1280 * s), int(720 * s)), (1536, 864))

    def test_drawn_at_one_keeps_whole_numbers(self):
        self.assertEqual(self.scale_for((2560, 1440), 852, 480, 1.0), 2)      # 1704 x 960, as before
        self.assertEqual(self.scale_for((1920, 1080), 720, 480, 1.0), 2)


if __name__ == "__main__":
    unittest.main()
