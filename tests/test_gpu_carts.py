"""Turned carts drawn by the GPU (gpu_carts.py, 2026-12-20 prototype). SDL's software renderer stands in for the GPU
(CARTSHELF_GPU_CARTS_SOFT=1): same calls, same layers. Off unless asked for; the CPU turn (tilt3d) is the reference."""
import os
import unittest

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

    def _frame(self, yaw):
        class App:
            mode = "shelf"
        c = self.screen
        c.fill((20, 30, 120))
        self.g.begin(App(), True)
        self.g.active = True
        above = self.g.split(c)
        self.assertIsNot(above, c)
        self.assertIs(self.g.after(c), above)        # what draws after the games goes on the layer above
        ref = self._cart()
        self.g.cart("k", ref, tilt3d.MEDIA["gba"], tilt3d._outline(ref, ("k", False)), (200, 40, 40),
                    180, 120, 120, yaw, 0.0, False, 1.0, tilt3d.FOCAL)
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

    def test_an_error_turns_it_off_for_good(self):
        class App:
            mode = "shelf"
        g = gpu_carts.GpuCarts()
        self.assertTrue(g.attach(_Cfg()))
        g.begin(App(), True)
        g.split(self.screen)
        g.cart("x", self._cart(), 0.1, [(0, 0)], (1, 1, 1), 0, 0, 10, 10.0, 0.0, False, 1.0, 3.2)
        g._geometry = lambda *a: (_ for _ in ()).throw(pygame.error("boom"))
        self.assertFalse(g.present())
        self.assertIsNone(g.ren)


if __name__ == "__main__":
    unittest.main()
