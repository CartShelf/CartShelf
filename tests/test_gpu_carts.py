"""Turned carts drawn by the GPU (gpu_carts.py, 2026-12-20 prototype). SDL's software renderer stands in for the GPU
(CARTSHELF_GPU_CARTS_SOFT=1): same calls, same layers. Off unless asked for; the CPU turn (tilt3d) is the reference."""
import os
import unittest
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import gpu_carts, tilt3d  # noqa: E402


class _Cfg:
    gpu_carts = False


class GpuCartsOff(unittest.TestCase):
    def test_off_unless_asked(self):
        old = os.environ.pop("CARTSHELF_GPU_CARTS", None)
        try:
            self.assertFalse(gpu_carts.wanted(_Cfg()))
            g = gpu_carts.GpuCarts()
            self.assertFalse(g.attach(_Cfg()))
            self.assertFalse(g.present())            # nothing to show: pygame.display.flip as always
        finally:
            if old is not None:
                os.environ["CARTSHELF_GPU_CARTS"] = old

    def test_not_set_means_on_on_knulli_only(self):
        old = os.environ.pop("CARTSHELF_GPU_CARTS", None)
        cfg = _Cfg()
        cfg.gpu_carts = None
        keep = gpu_carts.KNULLI_CONF
        try:
            gpu_carts.KNULLI_CONF = __file__                  # a file that is there: "Knulli"
            self.assertTrue(gpu_carts.wanted(cfg))
            gpu_carts.KNULLI_CONF = "/nowhere/knulli.conf"
            self.assertFalse(gpu_carts.wanted(cfg))
            cfg.gpu_carts = False                             # config.json's own choice wins
            gpu_carts.KNULLI_CONF = __file__
            self.assertFalse(gpu_carts.wanted(cfg))
        finally:
            gpu_carts.KNULLI_CONF = keep
            if old is not None:
                os.environ["CARTSHELF_GPU_CARTS"] = old

    def test_env_wins_over_config(self):
        cfg = _Cfg()
        cfg.gpu_carts = True
        os.environ["CARTSHELF_GPU_CARTS"] = "0"
        try:
            self.assertFalse(gpu_carts.wanted(cfg))
        finally:
            del os.environ["CARTSHELF_GPU_CARTS"]


class GpuCartsDrawn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["CARTSHELF_GPU_CARTS"] = "1"
        os.environ["CARTSHELF_GPU_CARTS_SOFT"] = "1"
        pygame.display.init()
        cls.screen = pygame.display.set_mode((360, 240), pygame.SCALED)
        cls.g = gpu_carts.GpuCarts()
        cls.ok = cls.g.attach(_Cfg())

    @classmethod
    def tearDownClass(cls):
        cls.g._forget()
        del os.environ["CARTSHELF_GPU_CARTS"], os.environ["CARTSHELF_GPU_CARTS_SOFT"]
        pygame.display.quit()

    def setUp(self):
        if not self.ok:
            self.skipTest(f"no SDL renderer here: {self.g.why}")

    def _cart(self):
        s = pygame.Surface((120, 80), pygame.SRCALPHA)
        s.fill((0, 0, 0, 0))
        pygame.draw.rect(s, (220, 40, 40, 255), s.get_rect(), border_radius=8)
        return s

    def _frame(self, yaw, mode="layer", decal=None, fade=0.0):
        class App:
            mode = "shelf"
        c = self.screen
        c.fill((20, 30, 120))
        self.g.mode = mode
        self.g.begin(App(), True)
        self.g.active = True
        above = self.g.split(c)
        if mode == "layer":
            self.assertIsNot(above, c)
            self.assertIs(self.g.after(c), above)    # what draws after the games goes on the layer above
        else:
            self.assertIs(above, c)                  # decal: everything stays on the canvas, the carts go over it
            self.assertIs(self.g.after(c), c)
        ref = self._cart()
        self.g.cart("k", ref, tilt3d.MEDIA["gba"], tilt3d._outline(ref, ("k", False)), (200, 40, 40),
                    180, 120, 120, yaw, 0.0, False, 1.0, tilt3d.FOCAL, decal)
        self.g.fade(fade)
        pygame.draw.rect(above, (255, 255, 255, 255), (170, 110, 20, 20))   # a "title" over the cart
        gpu_carts.SHOT[0] = True
        self.assertTrue(self.g.present())
        shot, gpu_carts.SHOT[1] = gpu_carts.SHOT[1], None
        return ref, shot

    def test_layers_in_order(self):
        _, shot = self._frame(20.0)
        self.assertEqual(shot.get_at((180, 120))[:3], (255, 255, 255))   # above layer over the cart
        r, g, b = shot.get_at((150, 120))[:3]
        self.assertGreater(r, 150)                                        # the cart, on the GPU
        self.assertEqual(shot.get_at((5, 5))[:3], (20, 30, 120))          # the canvas below

    def test_same_shape_as_the_cpu_turn(self):
        ref, shot = self._frame(24.0)
        cpu = tilt3d._turn(ref, "k", "gba", 24, 0)                         # the CPU path's own turn of the same cart
        cpu = cpu.subsurface(cpu.get_bounding_rect())
        cpu_mask = pygame.mask.from_surface(cpu, 127)
        gpu = pygame.mask.Mask(shot.get_size())
        for y in range(shot.get_height()):
            for x in range(shot.get_width()):
                r, g, b, _ = shot.get_at((x, y))
                if r > 60 and b < 100:                                     # cart red / its darker edge (not the blue, not white)
                    gpu.set_at((x, y))
        box = gpu.get_bounding_rects()[0]
        self.assertLessEqual(abs(box.w - cpu.get_width()), 3)
        self.assertLessEqual(abs(box.h - cpu.get_height()), 3)
        both = cpu_mask.overlap_area(gpu, (-box.x, -box.y))
        union = cpu_mask.count() + gpu.count() - both
        self.assertGreater(both / union, 0.9)                              # (the white "title" square is ~3 % of it)

    def test_decal_mode_carts_over_the_canvas(self):
        _, shot = self._frame(20.0, mode="decal")
        r, g, b = shot.get_at((180, 120))[:3]
        self.assertGreater(r, 150)                   # the cart covers what the canvas has there (the "title" square)
        self.assertLess(g, 100)
        self.assertEqual(shot.get_at((5, 5))[:3], (20, 30, 120))

    def test_a_sticker_turns_with_the_cart(self):
        d = pygame.Surface((120 + 20, 80 + 20), pygame.SRCALPHA)
        d.fill((0, 0, 0, 0))
        pygame.draw.circle(d, (250, 220, 0, 255), (10 + 100, 10 + 20), 12)   # a star sticker near the top right corner
        _, flat = self._frame(0.0001, mode="decal", decal=(d, 10))
        _, turned = self._frame(28.0, mode="decal", decal=(d, 10))

        def yellow(shot):
            pts = [(x, y) for y in range(0, 240, 2) for x in range(0, 360, 2)
                   if shot.get_at((x, y))[0] > 200 and shot.get_at((x, y))[1] > 180 and shot.get_at((x, y))[2] < 80]
            return pts
        a, b = yellow(flat), yellow(turned)
        self.assertTrue(a and b)
        ax = sum(p[0] for p in a) / len(a)
        bx = sum(p[0] for p in b) / len(b)
        self.assertAlmostEqual(ax, 120 + 100, delta=1.5)                  # where the flat cart has it (cart left 120 + 100)
        self.assertNotAlmostEqual(ax, bx, delta=1)                         # moved with the turn (~2.6 px at 28 degrees)

    def test_the_rehearsal_behind_the_loading_screen_shows_only_the_canvas(self):
        self.screen.fill((20, 30, 120))
        self.g.mode, before = "decal", self.g.stats["frames"]
        drawn = []
        with mock.patch.object(self.g, "_draw_cart", lambda *a, d=self.g._draw_cart: (drawn.append(a[0]), d(*a))):
            gpu_carts.SHOT[0] = True
            self.assertTrue(self.g.rehearse(self.screen, [self._cart(), self._cart()]))
        shot, gpu_carts.SHOT[1] = gpu_carts.SHOT[1], None
        self.assertEqual({shot.get_at((x, y))[:3] for x in range(0, 360, 5) for y in range(0, 240, 5)}, {(20, 30, 120)})
        self.assertEqual(self.g.stats["frames"] - before, self.g.ring + 1)
        self.assertEqual(len(drawn), 2 * (self.g.ring + 1))
        self.assertFalse(self.g.split_done or self.g.covered or self.g.jobs or self.g.bad)
        self._frame(20.0)                                                 # and the next real frame is as ever

    def test_the_launch_veil_darkens_gpu_carts(self):
        _, shot = self._frame(20.0, mode="decal", fade=0.8)
        self.assertLess(shot.get_at((150, 120))[0], 80)

    def test_a_closed_screen_is_never_drawn_on(self):
        class App:
            mode = "shelf"
        g = gpu_carts.GpuCarts()
        self.assertTrue(g.attach(_Cfg()))
        g._win_id = 999999                     # (as if the window had gone: a game started, the display closed)
        g.begin(App(), True)
        self.assertFalse(g.active)
        self.assertIsNone(g.ren)
        self.assertFalse(g.present())

    def test_vsync_is_set_after_a_gpu_swap_and_off_for_cpu_frames(self):
        g = self.g
        g.vs_pref, g._vs_now, g._vs_tries = "gpu", None, 0
        asked = []
        real = g.vsync
        g.vsync = lambda on=None: (asked.append(on), real(on))[1]
        try:
            self._frame(10.0, mode="decal")                     # a GPU frame: on, asked after its swap
            self.assertEqual(asked[:1], [True])
            if g._vs_now is None:
                self.skipTest("this renderer doesn't report vsync")
            self.assertTrue(g._vs_now)
            asked.clear()
            g.begin(type("A", (), {"mode": "home"})(), True)   # a CPU frame: pygame's flip, unsynced as before
            self.assertFalse(g.present())
            self.assertEqual(asked, [False])
            self.assertFalse(g._vs_now)
        finally:
            del g.vsync
            g.vs_pref = "gpu"

    def test_a_refused_vsync_is_retried_a_few_times_only(self):
        g = gpu_carts.GpuCarts()
        g.ren, calls = 1, []
        def refuse(on=None):
            calls.append(on)
            raise pygame.error("no current context")
        g.vsync = refuse
        for _ in range(40):
            g._pace(True)
        self.assertEqual(len(calls), 30)
        self.assertIsNone(g._vs_now)

    def test_the_canvas_goes_to_textures_in_turn(self):
        g = self.g
        g.ring = 2
        self._frame(10.0, mode="decal")
        self._frame(12.0, mode="decal")
        self.assertTrue({"below0", "below1"} <= set(g._layer))
        a, b = g._layer["below0"][0], g._layer["below1"][0]
        self.assertNotEqual(a, b)
        _, shot = self._frame(14.0, mode="decal")
        self.assertEqual(shot.get_at((5, 5))[:3], (20, 30, 120))   # each turn's texture holds this frame's canvas

    def test_an_error_in_the_frame_itself_turns_it_off_for_good(self):
        class App:
            mode = "shelf"
        g = gpu_carts.GpuCarts()
        self.assertTrue(g.attach(_Cfg()))
        g.begin(App(), True)
        g.split(self.screen)
        g.cart("x", self._cart(), 0.1, [(0, 0)], (1, 1, 1), 0, 0, 10, 10.0, 0.0, False, 1.0, 3.2)
        g._upload = lambda *a, **k: (_ for _ in ()).throw(pygame.error("boom"))      # (one cart's: test_gpu_carts_odd.py)
        self.assertFalse(g.present())
        self.assertIsNone(g.ren)


if __name__ == "__main__":
    unittest.main()
