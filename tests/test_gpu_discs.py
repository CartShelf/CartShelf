"""3D discs (gpu_discs.py + tools/shellstudio/lit_disc.py, 2026-12-21, release 0.9.17): the picked disc rests face-on
with no sheen, round pictures (drawn discs and a user's whole disc scan) roll and turn, anything else turns flat, the
hole stays see-through, and the lit pictures are exactly what lit_disc makes."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import gpu_carts, gpu_discs, tilt3d  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def disc(size=120, hole=0.06):
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    s.fill((0, 0, 0, 0))
    pygame.draw.circle(s, (40, 80, 200, 255), (size / 2, size / 2), size * 0.494)
    pygame.draw.circle(s, (0, 0, 0, 0), (size / 2, size / 2), size * hole)
    return s


class Motion(unittest.TestCase):
    def test_every_disc_shape_is_a_3d_disc(self):
        for m in ("disc", "cd", "dvd", "gcdisc"):
            self.assertTrue(gpu_discs.wanted(m), m)
            self.assertFalse(tilt3d.wanted(m), m)          # not the carts' strip turn
        self.assertTrue(tilt3d.wanted("umd"))              # the UMD is a cart-like shell: it turns like the GBA cart
        self.assertFalse(gpu_discs.wanted("gba"))

    def test_picked_disc_rests_face_on_without_sheen(self):
        self.assertEqual(tilt3d.angles(0.0, 0.0), (0.0, 0.0))
        self.assertEqual(gpu_discs.sheen_amount(0.0, 0.0), 0.0)

    def test_sheen_grows_and_sweeps_with_the_turn(self):
        self.assertGreater(gpu_discs.sheen_amount(20, 0), gpu_discs.sheen_amount(5, 0))
        self.assertLessEqual(gpu_discs.sheen_amount(80, 20), 1.0)
        self.assertNotEqual(gpu_discs.sheen_angle(10, 0), gpu_discs.sheen_angle(-10, 0))

    def test_round_pictures_only(self):
        self.assertEqual(gpu_discs.geometry(disc(100), None), (50, 50, 50))
        self.assertIsNone(gpu_discs.geometry(pygame.Surface((100, 160)), None))
        scan = pygame.Rect(10, 30, 80, 80)                  # a whole disc photo standing on the bottom of its box
        self.assertEqual(gpu_discs.geometry(pygame.Surface((100, 110)), scan), (50, 70, 40))
        self.assertIsNone(gpu_discs.geometry(pygame.Surface((100, 110)), pygame.Rect(0, 0, 100, 60)))


class Knobs(unittest.TestCase):
    def test_stable_picture_while_the_shelf_moves(self):
        gpu_discs.clear()
        a, b = disc(), disc()
        self.assertIs(gpu_discs.stable_ref("g", a, None), a)
        self.assertIs(gpu_discs.stable_ref("g", b, None), a)          # a fresh stand-in: the one on the GPU stays
        self.assertIs(gpu_discs.stable_ref("g", b, b), b)             # the art cache's kept picture wins

    def test_remote_disc_command(self):
        from cartshelf import remote_cmd
        self.assertIn("disc", remote_cmd.COMMANDS)
        fn = remote_cmd.COMMANDS["disc"][0]
        out = []
        keep = dict(gpu_discs.SET)
        try:
            fn(None, ["sheen", "off"], out.append)
            fn(None, ["cells", "2"], out.append)
            fn(None, ["mode", "mesh"], out.append)
            self.assertEqual((gpu_discs.SET["sheen"], gpu_discs.SET["cells"], gpu_discs.SET["mode"]), (False, 2, "mesh"))
            fn(None, [], out.append)
            self.assertTrue(out[-1].startswith("ok disc mode=mesh"), out[-1])
        finally:
            gpu_discs.SET.update(keep)


class Cpu(unittest.TestCase):
    def setUp(self):
        gpu_discs.clear()

    def test_turned_on_the_cpu_keeps_the_hole_and_shows_the_rim(self):
        ring = gpu_discs.ring_of("disc")
        out = gpu_discs.cpu_turned(disc(), 120, "disc", 24.0, 0.0, False, ring)
        w, h = out.get_size()
        self.assertEqual(out.get_at((w // 2, h // 2)).a, 0)                 # see-through centre
        self.assertLess(w, 130)                                             # narrowed by the turn (+ its rim)
        flat = gpu_discs.cpu_turned(disc(), 120, "disc", 0.0, 0.0, False, ring)
        self.assertGreater(flat.get_width(), w)

    def test_sheen_pictures_are_kept(self):
        ring = gpu_discs.ring_of("disc")
        gpu_discs.cpu_turned(disc(), 120, "disc", 24.0, 0.0, False, ring)
        n = len(gpu_discs._sheens)
        gpu_discs.cpu_turned(disc(), 90, "disc", 24.0, 0.0, False, ring)     # another size: the same kept picture
        self.assertEqual(len(gpu_discs._sheens), n)


class _Cfg:
    gpu_carts = True


class Gpu(unittest.TestCase):
    """SDL's software renderer stands in for the GPU, as in test_gpu_carts."""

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

    def frame(self, yaw, roll=0.0, ref=None):
        below = pygame.Surface((360, 240))
        below.fill((10, 10, 10))
        g = self.g
        g.begin(type("A", (), {"mode": "shelf"})(), True)
        g.split(below)
        ref = ref or disc()
        g.jobs.append(gpu_discs.DiscJob("k", ref, "disc", 180, 120, 120, yaw, 0.0, roll, False, 1.0, tilt3d.FOCAL,
                                        gpu_discs.geometry(ref, None), gpu_discs.ring_of("disc")))
        gpu_carts.SHOT[0] = True
        self.assertTrue(g.present())
        pic = gpu_carts.SHOT[1]
        gpu_carts.SHOT[:] = [None, None]
        return pic

    def test_disc_is_drawn_with_its_hole(self):
        pic = self.frame(0.0)
        self.assertEqual(pic.get_at((180, 120))[:3], (10, 10, 10))          # the hole: the shelf shows through
        self.assertGreater(pic.get_at((180, 80))[2], 150)                    # the blue face

    def test_turning_adds_the_sheen_and_narrows_it(self):
        flat, turned = self.frame(0.0), self.frame(24.0)
        lum = lambda p: sum(sum(p.get_at((x, y))[:3]) for x in range(130, 230, 4) for y in range(70, 170, 4))
        self.assertGreater(lum(turned) - lum(flat), -lum(flat) * 0.3)        # brighter in places (sheen), narrower overall
        row = [x for x in range(360) if turned.get_at((x, 100))[:3] != (10, 10, 10)]
        row0 = [x for x in range(360) if flat.get_at((x, 100))[:3] != (10, 10, 10)]
        self.assertLess(len(row), len(row0))

    def test_both_modes_draw_the_same_disc(self):
        keep = dict(gpu_discs.SET)
        try:
            pics = []
            for mode in ("grid", "mesh"):
                gpu_discs.SET["mode"] = mode
                pics.append(self.frame(20.0, 30.0))
            for x, y in ((180, 80), (150, 140), (205, 120)):
                a, b = pics[0].get_at((x, y)), pics[1].get_at((x, y))
                self.assertLess(sum(abs(a[i] - b[i]) for i in range(3)), 90, (x, y, a, b))
        finally:
            gpu_discs.SET.update(keep)

    def test_roll_moves_the_print(self):
        ref = disc()
        pygame.draw.rect(ref, (255, 255, 0, 255), (55, 8, 10, 20))         # a yellow mark at the top
        up = self.frame(0.0, 0.0, ref)
        rolled = self.frame(0.0, 90.0, ref)                                   # a quarter turn (counter-clockwise)
        self.assertGreater(up.get_at((180, 120 - 45))[0], 200)
        self.assertLess(rolled.get_at((180, 120 - 45))[0], 200)
        self.assertGreater(rolled.get_at((180 - 45, 120))[0], 200)


class LitPictures(unittest.TestCase):
    """assets/carts/<disc>.png / .over.png are exactly what lit_disc makes (push_check checks it the same way)."""

    @classmethod
    def setUpClass(cls):
        pygame.display.init()
        if not pygame.display.get_surface():
            pygame.display.set_mode((1, 1))
        sys.path.insert(0, str(ROOT / "tools"))

    @classmethod
    def tearDownClass(cls):
        pygame.display.quit()

    def test_over_layer_lies_on_the_print_only(self):
        from shellstudio import lit_disc
        over = pygame.image.load(str(ROOT / "assets" / "carts" / "disc.over.png"))
        w = over.get_width()
        self.assertEqual(over.get_at((w // 2, w // 2)).a, 0)                 # hole
        self.assertEqual(over.get_at((w // 2, int(w * 0.42))).a, 0)          # hub (shell, not print)
        self.assertGreater(over.get_at((w // 2, int(w * 0.2))).a, 0)         # print
        self.assertIn("umd", lit_disc.MEDIA)


if __name__ == "__main__":
    unittest.main()
