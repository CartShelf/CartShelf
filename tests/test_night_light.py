"""The night light's tint (night_light.py, 2026-12-21): the graphics chip's way and the CPU's give the old tint's picture (the reference:
canvas.fill(tint, BLEND_RGB_MULT)), once, never twice. SDL's software renderer stands in for the GPU, as in test_gpu_carts."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import gpu_carts, handoff, night_light, tilt3d  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

W50 = (255, 235, 210)            # App.warmth_tint() at 50


class _Cfg:
    gpu_carts = True


def scene(c) -> None:
    """Every level of every channel, and some shapes."""
    w, h = c.get_size()
    for x in range(w):
        v = x * 255 // (w - 1)
        pygame.draw.line(c, (v, 255 - v, (v * 7) % 256), (x, 0), (x, h))
    pygame.draw.circle(c, (255, 255, 255), (w // 3, h // 2), h // 5)
    pygame.draw.circle(c, (0, 0, 0), (w // 2, h // 2), h // 6)


def old_tint(surf, rgb):
    out = surf.copy()
    out.fill(rgb, special_flags=pygame.BLEND_RGB_MULT)
    return out


def furthest(a, b) -> int:
    """The largest difference of any channel of any pixel."""
    x, y = pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB")
    return max(abs(p - q) for p, q in zip(x, y))


class OnTheCpu(unittest.TestCase):
    def setUp(self):
        self.addCleanup(night_light.WAY.__setitem__, 0, None)

    def test_each_way_gives_the_old_picture(self):
        for way in ("sdl", "fill", None):
            for rgb in (W50, (255, 216, 165), (255, 251, 246)):
                s = pygame.Surface((301, 40), 0, 32)
                scene(s)
                want = old_tint(s, rgb)
                night_light.WAY[0] = way
                night_light.tint(s, rgb)
                self.assertLessEqual(furthest(s, want), 1, (way, rgb))

    def test_sdl_does_it_here(self):
        if night_light._lib() is None:
            self.skipTest("SDL not reached")
        self.assertTrue(night_light._by_sdl(pygame.Surface((64, 8), 0, 32), W50))

    def test_a_part_of_a_surface_leaves_the_rest(self):
        s = pygame.Surface((60, 40), 0, 32)
        s.fill((200, 200, 200))
        night_light.WAY[0] = "sdl"
        night_light.tint(s.subsurface((10, 10, 20, 20)), (255, 128, 0))
        self.assertEqual(s.get_at((9, 15))[:3], (200, 200, 200))
        self.assertEqual(s.get_at((30, 15))[:3], (200, 200, 200))
        self.assertEqual(s.get_at((15, 15))[2], 0)

    def test_without_sdl_pygame_does_it(self):
        s = pygame.Surface((32, 8), 0, 32)
        s.fill((200, 200, 200))
        want = old_tint(s, W50)
        night_light.WAY[0] = "sdl"
        with mock.patch.object(night_light, "_lib", return_value=None):
            night_light.tint(s, W50)
        self.assertEqual(furthest(s, want), 0)


class OnTheRenderer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"CARTSHELF_GPU_CARTS": "1", "CARTSHELF_GPU_CARTS_SOFT": "1"})
        cls.env.start()
        pygame.display.init()
        try:
            cls.screen = pygame.display.set_mode((360, 240), pygame.SCALED)
        except pygame.error as exc:                 # (classic pygame's dummy driver has no renderer)
            cls.env.stop()
            raise unittest.SkipTest(f"no SDL renderer here: {exc}")
        cls.g = gpu_carts.GpuCarts()
        cls.ok = cls.g.attach(_Cfg())

    @classmethod
    def tearDownClass(cls):
        cls.g._forget()
        cls.g.lost()
        cls.env.stop()
        pygame.display.quit()

    def setUp(self):
        if not self.ok:
            self.skipTest(f"no SDL renderer here: {self.g.why}")
        self.addCleanup(gpu_carts.SHOT.__setitem__, slice(None), [None, None])

    def _shot(self, show):
        gpu_carts.SHOT[:] = [True, None]
        self.assertTrue(show())
        return gpu_carts.SHOT[1]

    def test_the_shown_frame_is_the_old_picture_and_the_canvas_stays_plain(self):
        scene(self.screen)
        plain = self.screen.copy()
        shot = self._shot(lambda: self.g.show(self.screen, W50))
        self.assertLessEqual(furthest(shot, old_tint(plain, W50)), 1)
        self.assertEqual(furthest(self.screen, plain), 0)

    def _cart_frame(self, tint):
        self.screen.fill((180, 200, 220))
        self.g.mode = "decal"
        self.g.begin(SimpleNamespace(mode="shelf"), True)
        self.g.split(self.screen)
        ref = pygame.Surface((120, 80), pygame.SRCALPHA)
        ref.fill((220, 210, 200, 255))
        self.g.cart("k", ref, tilt3d.MEDIA["gba"], tilt3d._outline(ref, ("k", False)), (200, 200, 200),
                    180, 120, 120, 20.0, 0.0, False, 1.0, tilt3d.FOCAL)
        return self._shot(lambda: self.g.present(tint))

    def test_a_turned_cart_gets_the_tint_too(self):
        plain, warm = self._cart_frame(None), self._cart_frame(W50)
        self.assertNotEqual(plain.get_at((180, 120))[:3], plain.get_at((5, 5))[:3])     # (the cart is there)
        self.assertLessEqual(furthest(warm, old_tint(plain, W50)), 1)

    def test_the_renderer_is_left_as_it_was(self):
        """pygame's flip clears with the draw colour; gpu_discs' triangles use the draw blend mode."""
        import ctypes
        self.g.sdl.SDL_SetRenderDrawBlendMode(self.g.ren, 1)
        self.g.show(self.screen, W50)
        got = ctypes.c_int()
        self.g.sdl.SDL_GetRenderDrawBlendMode(self.g.ren, ctypes.byref(got))
        self.assertEqual(got.value, 1)


class InTheApp(unittest.TestCase):
    """The whole App on an SDL renderer: what is shown, against the same frame untinted with the old tint put on it."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"CARTSHELF_GPU_CARTS": "1", "CARTSHELF_GPU_CARTS_SOFT": "1"})
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        for n in range(5):
            (roms / "gba").mkdir(parents=True, exist_ok=True)
            (roms / "gba" / f"Game {n}.gba").write_bytes(b"x")
        cfg = load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, scale=1)
        self.app = app = App(cfg, headless=True)
        self.addCleanup(pygame.display.quit)
        try:
            app.window = app.canvas = pygame.display.set_mode((cfg.width, cfg.height), pygame.SCALED)
        except pygame.error as exc:
            self.skipTest(f"no SDL renderer here: {exc}")
        app._gpu = None
        self.addCleanup(gpu_carts.GPU.lost)
        self.addCleanup(gpu_carts.SHOT.__setitem__, slice(None), [None, None])
        self.addCleanup(night_light.WAY.__setitem__, 0, None)
        if not gpu_carts.GPU.attach(_Cfg()):
            self.skipTest(f"no SDL renderer here: {gpu_carts.GPU.why}")
        app.opening = app.toast = None
        self.still()

    def still(self):
        for _ in range(60):
            self.app.update(1 / 30, 0)
            self.app.render()

    def open_shelf(self):
        """GBA: the carts beside the picked one are turned, so the GPU draws them (the Systems page has none)."""
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))
        self.still()

    def shown(self, warmth):
        self.app.cfg.warmth = warmth
        gpu_carts.SHOT[:] = [True, None]
        self.app.render()
        self.app.present()
        return gpu_carts.SHOT[1] if gpu_carts.SHOT[1] is not None else self.app.canvas.copy()

    def test_the_systems_page_as_the_old_tint(self):
        plain = self.shown(0)
        self.assertLessEqual(furthest(self.shown(50), old_tint(plain, W50)), 1)

    def test_the_shelf_as_the_old_tint(self):
        self.open_shelf()
        plain = self.shown(0)
        warm = self.shown(50)
        self.assertEqual(self.app._tint_due, W50)                     # on the GPU, not on the canvas
        self.assertLessEqual(furthest(warm, old_tint(plain, W50)), 1)

    def test_a_moving_frame_as_the_old_tint(self):
        """The cart turning past on the GPU: tinted like the rest (0.9.17 drew it untinted over the tinted canvas)."""
        self.open_shelf()
        self.app.set_index(self.app.index + 1)
        for _ in range(4):
            self.app.update(1 / 60, 0)
        plain = self.shown(0)
        frames = gpu_carts.GPU.stats["frames"]
        warm = self.shown(50)
        self.assertGreater(gpu_carts.GPU.stats["frames"], frames)     # (it was a GPU frame)
        self.assertLessEqual(furthest(warm, old_tint(plain, W50)), 1)

    def test_the_rows_above_the_carts_follow_a_change_at_once(self):
        """They are kept on the GPU between frames (gpu_carts.band_top): not with the tint of another way or level."""
        self.open_shelf()
        plain = self.shown(0)
        top = pygame.Rect(0, 0, plain.get_width(), 60)
        for way, warmth in (("fill", 50), (None, 50), ("sdl", 50), ("fill", 0), (None, 50)):
            night_light.WAY[0] = way
            for _ in range(3):
                got = self.shown(warmth)
                want = old_tint(plain, W50) if warmth else plain
                self.assertLessEqual(furthest(got.subsurface(top), want.subsurface(top)), 1, (way, warmth))

    def test_shown_again_is_not_tinted_again(self):
        first = self.shown(100)
        gpu_carts.SHOT[:] = [True, None]
        self.app.present()
        self.assertEqual(furthest(gpu_carts.SHOT[1], first), 0)

    def test_no_pixel_work_on_the_canvas(self):
        with mock.patch.object(night_light, "tint") as cpu:
            self.shown(50)
        cpu.assert_not_called()

    def test_the_renderer_goes_between_drawing_and_showing(self):
        plain = self.shown(0)
        self.app.cfg.warmth = 50
        self.app.render()
        gpu_carts.GPU.lost()
        self.app.present()
        want = old_tint(plain, W50)
        self.assertLessEqual(furthest(self.app.canvas, want), 1)
        self.app.present()                                            # the same frame again: not twice
        self.assertLessEqual(furthest(self.app.canvas, want), 1)

    def test_without_a_renderer_the_canvas_gets_it(self):
        plain = self.shown(0)
        gpu_carts.GPU.lost()
        self.app.cfg.warmth = 50
        self.app.render()
        self.assertIsNone(self.app._tint_due)
        self.assertLessEqual(furthest(self.app.canvas, old_tint(plain, W50)), 1)

    def test_a_page_drawn_once(self):
        """App._render_still keeps a page's picture: tinted or not, as the way that shows it needs."""
        page = {"version": 0, "draw": lambda c: scene(c)}
        self.app.page = page
        plain = self.shown(0)
        want = old_tint(plain, W50)
        for _ in range(2):                                            # drawn, then copied
            self.assertLessEqual(furthest(self.shown(50), want), 1)
        night_light.WAY[0] = "fill"
        for _ in range(2):
            self.shown(50)
            self.assertEqual(furthest(self.app.canvas, want), 0)
        night_light.WAY[0] = None
        self.assertLessEqual(furthest(self.shown(50), want), 1)

    def test_the_picture_kept_for_after_a_game_has_the_tint(self):
        plain = self.shown(0)
        self.shown(50)
        self.assertLessEqual(furthest(handoff.screen_left(self.app), old_tint(plain, W50)), 1)
        self.assertEqual(furthest(self.app.canvas, plain), 0)

    def test_after_a_game_the_kept_picture_is_not_tinted_twice(self):
        self.shown(50)
        kept = handoff.screen_left(self.app).copy()
        self.app._held = handoff.Hold(kept, 0.0)
        self.app.render()
        self.assertIsNone(self.app._tint_due)
        self.assertEqual(furthest(self.app.canvas, kept), 0)

    def test_the_loading_picture_is_tinted_once(self):
        self.open_shelf()
        game = self.app.game
        self.app.cfg.warmth = 0
        self.app.loading_frame(game)
        plain = self.app.canvas.copy()
        self.shown(50)                                                # (a frame whose tint waited for the GPU)
        self.app.loading_frame(game)
        self.assertIsNone(self.app._tint_due)
        self.assertLessEqual(furthest(self.app.canvas, old_tint(plain, W50)), 1)

    def test_the_remote_command(self):
        from cartshelf import remote_cmd
        said = []

        def ask(*args):
            remote_cmd._warmth(self.app, list(args), said.append)
            return said[-1]
        self.assertEqual(ask("50"), "ok warmth 50")
        self.app.render()
        self.assertIn("on=gpu", ask())
        self.assertEqual(ask("way", "fill"), "ok warmth way fill")
        self.app.render()
        self.assertIn("on=canvas", ask("status"))
        self.assertIn("fill=", ask("time"))
        self.assertTrue(ask("101").startswith("error"))
        self.assertEqual(ask("way", "auto"), "ok warmth way auto")


if __name__ == "__main__":
    unittest.main()
