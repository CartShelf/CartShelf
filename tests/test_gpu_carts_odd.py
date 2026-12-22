"""One odd cart must not turn the graphics chip off (gpu_carts.py): a disc picture that isn't quite square or centred is
drawn (SDL refuses texture positions outside 0..1), one cart that can't be drawn goes to the CPU alone, and only
several of them turn the chip off."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

from cartshelf import gpu_carts, gpu_discs, tilt3d  # noqa: E402

BACK = (10, 10, 10)
TOO_BRIGHT = (999, 999, 999)      # an edge colour no vertex can hold: this cart can't be drawn
BOXES = ((0, 2, 196, 194), (2, 0, 194, 196), (0, 0, 196, 190), (0, 1, 195, 195), (5, 9, 180, 187), (0, 0, 196, 196))


def photo(size, box):
    """A disc photo: an opaque oval filling `box`, clear elsewhere."""
    s = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.ellipse(s, (40, 80, 200, 255), box)
    return s


def soft_gpu():
    env = {"CARTSHELF_GPU_CARTS": "1", "CARTSHELF_GPU_CARTS_SOFT": "1"}
    return mock.patch.dict(os.environ, env)


class _Cfg:
    gpu_carts = True


class _Screen(unittest.TestCase):
    """SDL's software renderer stands in for the graphics chip, as in test_gpu_carts."""

    def setUp(self):
        env = soft_gpu()
        env.start()
        self.addCleanup(env.stop)
        pygame.display.init()
        self.addCleanup(pygame.display.quit)
        try:
            pygame.display.set_mode((360, 240), pygame.SCALED)
        except pygame.error as exc:
            self.skipTest(f"no SCALED screen here: {exc}")
        self.g = gpu_carts.GpuCarts()
        if not self.g.attach(_Cfg()):
            self.skipTest(f"no SDL renderer here: {self.g.why}")
        self.addCleanup(self.g._forget)
        self.addCleanup(gpu_carts.SHOT.__setitem__, slice(None), [None, None])

    def frame(self, *jobs):
        """(shown by the chip, the picture) of one frame with these jobs."""
        below = pygame.Surface((360, 240))
        below.fill(BACK)
        self.g.begin(type("A", (), {"mode": "shelf"})(), True)
        self.g.split(below)
        for job in jobs:
            if isinstance(job, tuple):
                self.g.cart(*job)
            else:
                self.g.jobs.append(job)
        gpu_carts.SHOT[:] = [True, None]
        return self.g.present(None), gpu_carts.SHOT[1]


def disc_job(ref, geo, yaw=0.0, roll=0.0, x=180, ring="disc", key="disc"):
    return gpu_discs.DiscJob(key, ref, "disc", x, 120, 120, yaw, 0.0, roll, False, 1.0, tilt3d.FOCAL, geo,
                             gpu_discs.ring_of(ring) if ring else None)


def cart_job(key, x=60.0, edge=(90, 90, 90)):
    ref = pygame.Surface((80, 60), pygame.SRCALPHA)
    ref.fill((200, 40, 40, 255))
    return (key, ref, 0.12, [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)], edge, x, 120.0, 70.0, 20.0, 0.0,
            False, 1.0, tilt3d.FOCAL)


class DiscPictures(_Screen):
    def test_discs_off_centre_or_not_quite_square(self):
        for mode in ("grid", "mesh"):
            for box in BOXES:
                for yaw, roll in ((0.0, 0.0), (0.0, 37.0), (24.0, 0.0), (-18.0, 200.0)):
                    with self.subTest(mode=mode, box=box, yaw=yaw, roll=roll), mock.patch.dict(gpu_discs.SET, mode=mode):
                        ref = photo((196, 196), box)
                        geo = gpu_discs.geometry(ref, pygame.Rect(box))
                        shown, pic = self.frame(disc_job(ref, geo, yaw, roll))
                        self.assertTrue(shown, self.g.why)
                        self.assertFalse(self.g.bad)
                        self.assertGreater(pic.get_at((180, 90))[2], 100)

    def test_the_grid_asks_for_nothing_outside_the_picture(self):
        """The cause itself, not the safety net under it."""
        real, seen = self.g._geometry, []

        def look(tex, buf, n, idx):
            if tex is not None:
                seen.extend(gpu_carts._VERTEX.unpack_from(buf, i * gpu_carts._VERTEX.size)[6:] for i in range(n))
            return real(tex, buf, n, idx)
        with mock.patch.object(self.g, "_geometry", look):
            for box in BOXES:
                ref = photo((196, 196), box)
                self.frame(disc_job(ref, gpu_discs.geometry(ref, pygame.Rect(box)), 0.0, 12.0))
        self.assertTrue(seen)
        self.assertTrue(all(0.0 <= u <= 1.0 and 0.0 <= v <= 1.0 for u, v in seen))

    def test_the_picture_is_cut_not_squeezed(self):
        """The rows of a picture 2 px off centre stay where they are: an even picture has its middle in the middle."""
        ref = photo((196, 196), (0, 2, 196, 194))
        pygame.draw.rect(ref, (255, 255, 0, 255), (90, 91, 16, 16))        # yellow, round the disc's centre (98, 99)
        _, pic = self.frame(disc_job(ref, (98, 99, 98)))
        rows = [y for y in range(240) if pic.get_at((180, y))[0] > 128]
        self.assertAlmostEqual((rows[0] + rows[-1] + 1) / 2, 120 + 120 / 196, delta=1.0)

    def test_a_photo_that_is_not_round_is_only_its_picture(self):
        ref = pygame.Surface((120, 80), pygame.SRCALPHA)
        ref.fill((40, 80, 200, 255))
        for yaw in (0.0, 24.0):
            shown, pic = self.frame(disc_job(ref, (60.0, 40.0, 60.0), yaw, ring=None))
            self.assertTrue(shown, self.g.why)
            self.assertFalse(self.g.bad)
            for y in (70, 170):                                             # no rim and no shine above or below it
                self.assertTrue(all(pic.get_at((x, y))[:3] == BACK for x in range(360)), (yaw, y))
            self.assertGreater(pic.get_at((180, 120))[2], 150)


class OneCart(_Screen):
    def test_positions_just_outside_are_drawn_all_the_same(self):
        ref = photo((196, 196), (0, 0, 196, 196))
        real = gpu_carts._VERTEX

        class Over:                      # a job whose texture positions go past the picture
            key = "over"

            def __call__(self, gpu):
                buf = bytearray(real.size * 4)
                for i, (x, y) in enumerate(((120, 60), (240, 60), (240, 180), (120, 180))):
                    real.pack_into(buf, i * real.size, x, y, 255, 255, 255, 255,
                                   (x - 120) / 120 * 1.01 - 0.005, (y - 60) / 120 * 1.005102)
                gpu._geometry(gpu._texture("over", ref), buf, 4, gpu._quad_index(1))
        shown, pic = self.frame(Over())
        self.assertTrue(shown, self.g.why)
        self.assertFalse(self.g.bad)
        self.assertGreater(pic.get_at((180, 120))[2], 150)

    def test_one_cart_that_fails_leaves_the_others_on_the_chip(self):
        broken, fine = cart_job("odd", 60.0, edge=TOO_BRIGHT), cart_job("fine", 260.0)
        with self.assertLogs(gpu_carts.log, "WARNING") as logs:
            shown, pic = self.frame(broken, fine)
        self.assertTrue(shown, self.g.why)
        self.assertTrue(self.g.ren)
        self.assertEqual(set(self.g.bad), {"odd"})
        self.assertGreater(pic.get_at((260, 120))[0], 150)
        self.assertEqual(len(logs.output), 1)
        self.assertFalse(self.g.takes("odd"))
        self.assertTrue(self.g.takes("fine"))
        self.assertIn("1 cart", self.g.state())

    def test_several_that_fail_turn_the_chip_off(self):
        with self.assertLogs(gpu_carts.log, "WARNING"):
            shown, _ = self.frame(*(cart_job(f"c{n}", edge=TOO_BRIGHT) for n in range(gpu_carts.BAD_MOST + 1)))
        self.assertFalse(shown)
        self.assertIsNone(self.g.ren)
        self.assertIn("off after an error", self.g.why)

    def test_a_chip_that_refuses_every_cart_is_turned_off(self):
        sdl = self.g.sdl

        class Broken:
            def __getattr__(self, name):
                return (lambda *a: -1) if name == "SDL_RenderGeometry" else getattr(sdl, name)
        self.addCleanup(setattr, self.g, "sdl", sdl)
        self.g.sdl = Broken()
        with self.assertLogs(gpu_carts.log, "WARNING"):
            shown, _ = self.frame(*(cart_job(f"c{n}") for n in range(gpu_carts.BAD_MOST + 1)))
        self.assertFalse(shown)
        self.assertIsNone(self.g.ren)

    def test_a_cart_failure_asked_for_happens_once(self):
        self.g.fail = "cart"
        with self.assertLogs(gpu_carts.log, "WARNING"):
            self.assertTrue(self.frame(cart_job("a", 60.0), cart_job("b", 260.0))[0])
        self.assertTrue(self.frame(cart_job("b", 260.0))[0])
        self.assertEqual(set(self.g.bad), {"a"})

    def test_a_new_screen_tries_them_again(self):
        self.g.bad["odd"] = "x"
        self.g.attach(_Cfg())
        self.assertTrue(self.g.takes("odd"))


class OnTheShelf(unittest.TestCase):
    """The real App: a shelf of made-up disc games whose photos are off centre, scrolled from end to end."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        (base / "roms/psx").mkdir(parents=True)
        photos = base / "data/cartphotos/psx"
        photos.mkdir(parents=True)
        pygame.init()
        for n in range(7):
            (base / f"roms/psx/Made Up Disc {n}.chd").write_bytes(b"x")
            box = BOXES[n % len(BOXES)]
            pygame.image.save(photo((196, 196), box) if n != 3 else photo((196, 130), (0, 0, 196, 130)),
                              str(photos / f"Made Up Disc {n}.png"))
        from cartshelf.app import App
        from cartshelf.config import load_config
        env = soft_gpu()
        env.start()
        self.addCleanup(env.stop)
        cfg = load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1, profile="rg34xx-sp")
        self.app = App(cfg, headless=True)
        self.addCleanup(pygame.quit)
        self.addCleanup(gpu_carts.GPU.lost)
        cfg.gpu_carts, cfg.fullscreen = True, True
        real = pygame.display.set_mode

        def set_mode(size=(0, 0), flags=0, *a, **k):
            return real((cfg.width, cfg.height), flags & pygame.SCALED)
        with mock.patch("cartshelf.app.on_device", return_value=True), mock.patch("pygame.display.set_mode", set_mode):
            try:
                self.app._open_display()
            except pygame.error as exc:
                self.skipTest(f"no SCALED screen here: {exc}")
        if not gpu_carts.GPU.ren:
            self.skipTest(f"no SDL renderer here: {gpu_carts.GPU.why}")

    def browse(self, frames=420):
        app = self.app
        app.opening = None
        app.enter_shelf([s.id for s in app.shelves].index("psx"))
        for n in range(frames):
            if n >= 120 and n % 30 == 0:
                app.set_index((app.index + 1) % len(app.shelf.games))
            app.toast = None
            app.update(1 / 60, n / 60)
            app.render()
            app.present()

    def test_a_long_browse_stays_on_the_chip(self):
        before = gpu_carts.GPU.stats["frames"]
        self.browse()
        self.assertTrue(gpu_carts.GPU.ren, gpu_carts.GPU.why)
        self.assertFalse(gpu_carts.GPU.bad)
        self.assertGreater(gpu_carts.GPU.stats["frames"], before + 20)

    def test_a_cart_left_to_the_cpu_is_still_on_the_shelf(self):
        from cartshelf import shelf_fx
        cpu, chip = [], []
        real_cpu, real_chip = shelf_fx._cpu_disc, shelf_fx._gpu_disc
        with mock.patch.object(shelf_fx, "_cpu_disc", lambda r, g, *a: (cpu.append(g.key), real_cpu(r, g, *a))[1]), \
                mock.patch.object(shelf_fx, "_gpu_disc", lambda r, c, g, *a: (chip.append(g.key), real_chip(r, c, g, *a))[1]):
            self.app.opening = None
            self.app.enter_shelf([s.id for s in self.app.shelves].index("psx"))
            key = self.app.shelf.games[1].key
            gpu_carts.GPU.bad[key] = "a test"
            self.browse()
        self.assertIn(key, cpu)
        self.assertNotIn(key, chip)
        self.assertTrue(chip)
        self.assertTrue(gpu_carts.GPU.ren)


if __name__ == "__main__":
    unittest.main()
