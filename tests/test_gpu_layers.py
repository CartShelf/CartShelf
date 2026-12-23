"""The whole moving picture put together by the graphics chip (gpu_layers.py): each frame is shown both ways, on the
canvas as always and as a list of blits, and must be the same picture. SDL's software renderer stands in for the chip."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

from cartshelf import anim, config, gpu_carts, gpu_layers, motion, remote_cmd  # noqa: E402

GPU = gpu_carts.GPU
SYSTEMS = {"gba": ".gba", "n64": ".z64", "psx": ".chd", "ports": ".sh"}


def apart(a, b) -> tuple:
    """(the largest difference of a pixel's channel, how many pixels differ by more than 6)."""
    d = a.convert(24)
    d.blit(b.convert(24), (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    e = b.convert(24)
    e.blit(a.convert(24), (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    d.blit(e, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    far = pygame.mask.from_threshold(d, (0, 0, 0), (7, 7, 7, 255))
    data = pygame.image.tobytes(d, "RGB")
    return max(data), d.get_width() * d.get_height() - far.count()


class Shelf(unittest.TestCase):
    SIZE = (640, 480) if os.environ.get("CARTSHELF_TEST_SMALL") == "1" else (720, 480)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        for sid, ext in SYSTEMS.items():
            (base / "roms" / sid).mkdir(parents=True)
            for n in range(9):
                (base / "roms" / sid / f"Made Up {n}{ext}").write_bytes(b"x")
        env = mock.patch.dict(os.environ, {"CARTSHELF_GPU_CARTS": "1", "CARTSHELF_GPU_CARTS_SOFT": "1"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CARTSHELF_GPU_LAYERS", None)
        keep = mock.patch.object(gpu_layers, "KEEP", str(base / "keep"))
        keep.start()
        self.addCleanup(keep.stop)
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1, profile="rg34xx-sp")
        cfg.width, cfg.height = self.SIZE
        self.app = app = App(cfg, headless=True)
        self.addCleanup(pygame.quit)
        self.addCleanup(GPU.lost)
        for box, value in ((gpu_layers.SET, None), (gpu_layers.CHECK, None), (gpu_layers.LAST, False), (gpu_layers._off_until, 0.0),
                           (gpu_layers._kept, None)):
            box[0] = value
            self.addCleanup(box.__setitem__, 0, value)
        gpu_layers.STATS.update(gpu_layers.STATS0)
        app.build = "lite"
        cfg.gpu_carts, cfg.fullscreen = True, True
        real = pygame.display.set_mode

        def set_mode(size=(0, 0), flags=0, *a, **k):
            return real(self.SIZE, flags & pygame.SCALED)
        with mock.patch("cartshelf.app.on_device", return_value=True), mock.patch("pygame.display.set_mode", set_mode):
            try:
                app._open_display()
            except pygame.error as exc:
                self.skipTest(f"no SCALED screen here: {exc}")
        if not GPU.ren:
            self.skipTest(f"no SDL renderer here: {GPU.why}")
        self.now, self.n = 1000.0, 0
        p = mock.patch.object(motion, "now", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        app.saver.clock = lambda: self.now
        app.opening = None
        app.renderer.clock_text = lambda: "12:34"            # (no minute turning between the two pictures of a frame)
        self.open("gba")

    def open(self, sid, at=3):
        app = self.app
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        app.set_index(at)
        self.frames(120)

    def update(self):
        app = self.app
        self.now += 1 / 60
        self.n += 1
        app.toast = app.whats_new = None
        app.update(1 / 60, self.n / 60)

    def frame(self):
        self.update()
        self.show()

    def show(self):
        self.app.render()
        self.layers = GPU.layers
        self.app.present()

    def frames(self, n):
        for _ in range(n):
            self.frame()

    def shot(self, on):
        gpu_layers.SET[0] = on
        gpu_carts.SHOT[:] = [True, None]
        self.show()
        pic = gpu_carts.SHOT[1] or self.app.canvas.copy()
        gpu_carts.SHOT[:] = [None, None]
        return pic

    def both(self, frames, least, far=60):
        """Each frame both ways; at least `least` of them by the chip, all of them the same picture."""
        chip = 0
        gpu_layers.CHECK[0] = {"frames": 0, "pictures": 0, "wrong": 0}
        for k in range(frames):
            self.update()
            old = self.shot(False)
            self.assertIsNone(self.layers)
            new = self.shot(True)
            chip += self.layers is not None
            worst, wrong = apart(old, new)
            if wrong > far:
                out = os.environ.get("CARTSHELF_TEST_OUT")
                if out:
                    pygame.image.save(old, f"{out}/{self.id()}-{k}-old.png")
                    pygame.image.save(new, f"{out}/{self.id()}-{k}-new.png")
            self.assertLessEqual(wrong, far, f"frame {k}: {wrong} pixels, worst {worst}")
        self.assertEqual(gpu_layers.STATS["refused"], 0, gpu_layers._said)
        self.assertGreaterEqual(chip, least)
        self.assertEqual(gpu_layers.CHECK[0]["wrong"], 0, gpu_layers.CHECK[0])
        gpu_layers.CHECK[0] = None

    def test_scrolling_every_shape(self):
        for sid in SYSTEMS:
            with self.subTest(sid):
                self.open(sid)
                self.app.set_index(4)
                self.both(8, 6)
                self.app.set_index(6)
                self.both(10, 8)

    LOOKS = ("wall off", "wall stationary", "wall sliding", "desk off", "desk sliding", "gradient")

    def test_scrolling_on_every_background(self):
        for name in self.LOOKS:
            with self.subTest(name):
                self.look(name)
                self.frames(10)
                self.app.set_index(self.app.index + 1 if self.app.index < 6 else 2)
                self.both(8, 6)

    def test_the_systems_page_on_every_background(self):
        app = self.app
        app.mode = "home"
        for name in self.LOOKS:
            with self.subTest(name):
                self.look(name)
                self.frames(60)
                app.home_i = (app.home_i + 1) % len(app.shelves)
                self.both(8, 5)

    def look(self, name):
        theme = self.app.theme
        theme.scene, _, shelf = name.partition(" ")
        if theme.scene == "wall":
            theme.wall_shelf = shelf
        elif shelf:
            theme.desk_shelf = shelf
        self.app.renderer.reset_theme()

    def test_the_notices_that_stay_over_the_moving_shelf(self):
        """The art download's pill, the >_ chip, "don't power off": they can stay for minutes, and none keeps the chip off the shelf
        (SP 6 2026-12-23: the pill did, for as long as art was downloading)."""
        from types import SimpleNamespace as Is
        app = self.app
        job = Is(progress=Is(done=3, total=9, finished=False))
        remote = lambda **k: Is(latest=k)
        cases = {"pill": {"job": job}, "pill, nothing yet": {"job": Is(progress=Is(done=0, total=0, finished=False))}, "ssh": {"remote": remote(ssh=1)},
                 "busy": {"remote": remote(busy=True)}, "all": {"remote": remote(ssh=1, busy=True), "job": job}}
        for name, state in cases.items():
            for sid in ("gba", "ports"):
                with self.subTest(name, shelf=sid):
                    self.open(sid, 2)
                    with mock.patch.multiple(app, create=True, **state):
                        app.set_index(6)
                        self.both(12, 8)

    def test_a_message_and_the_level_cards_lie_over_the_carts(self):
        """The chip draws the frames with a message or a level card too, and lays them over the carts (which it draws last otherwise)."""
        import time
        app = self.app
        real, since = self.update, time.monotonic() - 5
        for kind in ("volume", "brightness", None):
            def update():
                real()
                app.toast = ("Sort: Release year", time.monotonic() + 9) if kind != "brightness" else None
            with self.subTest(kind):
                self.open("gba", 2)
                with mock.patch.object(self, "update", update), mock.patch("cartshelf.osd.SHOW", 600), \
                        mock.patch.object(app, "level_popup", (kind, 40, since) if kind else None, create=True), \
                        mock.patch.object(type(app.renderer), "TOAST_AT", (260, 200)):       # (in the middle of a cart)
                    app.set_index(6)
                    chip = 0
                    for k in range(12):
                        self.update()
                        old, new = self.shot(False), self.shot(True)
                        chip += self.layers is not None
                        self.assertGreater(len(GPU.jobs), 0)
                        for rect in ((0, 0, self.SIZE[0], 70),) + (((324, 212, 26, 14),) if app.toast else ()):     # the card; the message's solid part
                            self.assertLessEqual(apart(old.subsurface(rect), new.subsurface(rect))[1], 10, (k, rect))
                    self.assertGreaterEqual(chip, 8)
                self.assertEqual(gpu_layers.STATS["refused"], 0, gpu_layers._said)
        app.toast = None

    def test_the_first_scroll_is_drawn_behind_the_loading_screen(self):
        """preload.first_scroll: the first press finds the chip's pictures there; nothing of it is seen, nothing stays."""
        from cartshelf import preload
        app = self.app

        def scroll():
            before, got = gpu_layers.STATS["upload_kb"], app.index
            app.cam = got + 0.8                       # (one step to the left just began)
            for _ in range(8):
                app.update(1 / 60, 0)
                app.render()
                app.present()
            return gpu_layers.STATS["upload_kb"] - before

        def shelf():
            app.enter_shelf([s.id for s in app.shelves].index("gba"))
            app.state.positions["gba"] = 4
            app.cam, app.shelf_t, app.toast, app.opening = 4.0, 1.0, None, None
            gpu_layers.lost()
        shelf()
        cold = scroll()
        self.assertGreater(cold, 1000)
        shelf()
        app.canvas.fill((10, 90, 30))                  # the loading screen
        gpu_carts.SHOT[:] = [True, None]
        self.addCleanup(gpu_carts.SHOT.__setitem__, slice(None), [None, None])
        with mock.patch.object(preload, "SCROLL_S", 60):
            self.assertGreater(preload.first_scroll(app), 8)
        self.assertEqual((app.index, app.cam, GPU.covered, GPU.layers), (4, 4.0, False, None))
        self.assertEqual(apart(gpu_carts.SHOT[1], app.canvas)[1], 0)
        self.assertEqual(app.canvas.get_at((300, 200))[:3], (10, 90, 30))
        app.state.positions["gba"] = 3
        self.assertLess(scroll(), cold / 4)
        with mock.patch.object(app.cfg, "gpu_layers", False):
            self.assertEqual(preload.first_scroll(app), 0)

    def test_the_systems_page(self):
        app = self.app
        app.mode = "home"
        self.frames(60)
        app.home_i = (app.home_i + 1) % len(app.shelves)
        self.both(12, 8)

    def test_without_the_bar(self):
        self.app.theme.bar_mode = "off"
        self.app.renderer.reset_theme()
        self.frames(30)
        self.app.set_index(5)
        self.both(10, 8)

    def test_another_shelf_and_its_name(self):
        app = self.app
        app.on_action("down")
        self.both(40, 8)

    def test_a_launch_and_back(self):
        app = self.app
        app.cfg.animations = True
        for kind in ("insert", "eject"):
            app.fx.clear()
            app.fx.add(kind, app.t, 0.9, key=app.game.key)
            self.both(50, 40)

    def test_a_favourite_hops(self):
        app = self.app
        app.state.toggle_favorite(app.game.key)
        app.fx.add("hop", app.t, anim.HOP, key=app.game.key)
        self.both(25, 20)

    def test_the_night_light(self):
        app = self.app
        app.cfg.warmth = 60
        self.frames(5)
        app.set_index(5)
        self.both(10, 8)

    def test_a_filtered_shelf_and_menu_held(self):
        app = self.app
        app.set_index(5)
        with mock.patch("cartshelf.filters.chip_text", return_value="Favorites"), \
                mock.patch.object(app, "menu_held", mock.Mock(stage=lambda now: "symbol", busy=lambda now: False)):
            self.both(10, 8)

    # -- the canvas is right whenever something reads it ---------------------------------------------------------------------

    def test_on_by_default_and_off_in_the_settings(self):
        self.assertTrue(config.Config.gpu_layers)
        self.app.cfg.gpu_layers = False
        self.assertFalse(gpu_layers.on(self.app.cfg))
        self.frames(5)
        gpu_layers.STATS.update(gpu_layers.STATS0)
        self.app.set_index(5)
        self.frames(5)
        self.assertIsNone(self.layers)
        self.assertEqual(gpu_layers.STATS["frames"], 0)

    def test_at_rest_the_canvas_has_the_picture(self):
        gpu_layers.SET[0] = True
        self.app.set_index(5)
        self.frame()
        self.assertTrue(gpu_layers.LAST[0])
        self.frames(150)
        self.assertFalse(gpu_layers.LAST[0])
        self.assertIsNone(self.layers)

    def test_never_at_rest_on_a_picture_of_the_chip(self):
        r = self.app.redraw
        gpu_layers.LAST[0] = True
        r.settle, r.art_due = 0, False
        with mock.patch("cartshelf.redraw.live", return_value=None):
            self.assertIsNotNone(r.plan(self.app, [], False))

    def test_a_menu_over_the_moving_shelf(self):
        gpu_layers.SET[0] = True
        self.app.set_index(6)
        self.frames(3)
        self.app.on_action("start")
        self.frame()
        self.assertIsNone(self.layers)
        self.assertFalse(gpu_layers.LAST[0])

    # -- trouble ----------------------------------------------------------------------------------------------------------

    def test_what_it_cannot_take_is_drawn_on_the_canvas(self):
        self.app.set_index(6)
        self.update()
        old = self.shot(False)
        with mock.patch.object(self.app.renderer, "_demo_note", lambda c, app: pygame.draw.circle(c, (0, 0, 0), (0, 0), 1)):
            new = self.shot(True)
        self.assertIsNone(self.layers)
        self.assertLessEqual(apart(old, new)[1], 60)
        self.assertEqual(gpu_layers.STATS["refused"], 1)
        self.shot(True)
        self.assertIsNone(self.layers)                       # (left alone for a while)

    def test_an_error_of_the_chip_shows_the_same_frame_from_the_canvas(self):
        self.app.set_index(6)
        self.update()
        old = self.shot(False)
        with mock.patch.object(gpu_layers, "play", side_effect=pygame.error("no")):
            new = self.shot(True)
        self.assertLessEqual(apart(old, new)[1], 60)
        self.assertFalse(gpu_layers.on(self.app.cfg))        # off for the rest of the run ...
        self.assertTrue(GPU.ren)                             # ... and the carts go on as before

    def test_a_new_screen_starts_afresh(self):
        gpu_layers.SET[0] = True
        self.app.set_index(6)
        self.frames(4)
        self.assertTrue(gpu_layers.TEX.have)
        GPU.lost()
        self.assertFalse(gpu_layers.TEX.have)
        self.frames(3)                                       # (no renderer: the canvas)
        self.assertIsNone(self.layers)

    def test_pictures_do_not_pile_up(self):
        gpu_layers.SET[0] = True
        with mock.patch.object(gpu_layers, "KEPT_MB", 6):
            for k in range(8):
                self.app.set_index(k)
                self.frames(12)
            self.assertLess(gpu_layers.TEX.bytes, 9 * 1048576)
        self.assertLessEqual(gpu_layers.TEX.spares, gpu_layers.SPARE_MOST)

    def test_small_pictures_share_a_sheet(self):
        """The shadows' pieces in a few goes; a sheet ends with its last picture, and each picture is still the right one."""
        T = gpu_layers.TEX
        pics = [pygame.Surface((20 + n, 12), pygame.SRCALPHA) for n in range(20)]
        for n, p in enumerate(pics):
            p.fill((10 * n, 255 - 10 * n, 90, 255))
        c = gpu_layers.Layers(self.SIZE)
        c.fill((0, 0, 0))
        for n, p in enumerate(pics):
            c.blit(p, (30 * (n % 10), 40 * (n // 10)))
        T.clear()                                                # (the shelf's own are gone from this count)
        for k in range(gpu_layers.SHEET_WAIT + gpu_layers.SHEET_SEEN + 2):
            gpu_layers.STATS.update(gpu_layers.STATS0)
            gpu_layers.play(GPU, c)
        self.assertEqual((gpu_layers.STATS["runs"], gpu_layers.STATS["uploads"]), (1, 0))
        screen = GPU.read_screen()
        for n, p in enumerate(pics):
            self.assertLessEqual(max(abs(a - b) for a, b in zip(screen.get_at((30 * (n % 10) + 19, 40 * (n // 10) + 11))[:3], p.get_at((0, 0)))), 1)
        self.assertEqual(len({id(k.on) for k in T.have.values()}), 1)
        del pics, p, c
        import gc
        gc.collect()
        T.begin(GPU)
        self.assertEqual((len(T.have), T.bytes, T.small), (0, 0, set()))

    def test_a_picture_changed_after_it_was_drawn_is_noticed(self):
        pic = pygame.Surface((20, 20), pygame.SRCALPHA)
        gpu_layers.CHECK[0] = {"frames": 0, "pictures": 0, "wrong": 0}
        for _ in range(2):
            layers = gpu_layers.Layers(self.SIZE)
            layers.blit(pic, (5, 5))
            GPU.take(layers, self.app.canvas)
            self.assertTrue(GPU.present())
            pic.fill((255, 0, 0, 255))
        self.assertEqual(gpu_layers.CHECK[0]["wrong"], 1)

    def test_remote_command(self):
        out = []
        self.app.cfg.gpu_layers = False
        run = remote_cmd.COMMANDS["layers"][0]
        run(self.app, ["on"], out.append)
        self.assertTrue(gpu_layers.on(self.app.cfg))
        run(self.app, ["off"], out.append)
        self.assertFalse(gpu_layers.on(self.app.cfg))
        run(self.app, ["on", "keep"], out.append)
        gpu_layers.SET[0] = gpu_layers._kept[0] = None       # (CartShelf started again after a game)
        self.assertTrue(gpu_layers.on(self.app.cfg))
        run(self.app, ["off"], out.append)
        gpu_layers.SET[0] = gpu_layers._kept[0] = None
        self.assertFalse(gpu_layers.on(self.app.cfg))
        run(self.app, [], out.append)
        run(self.app, ["what"], out.append)
        self.assertEqual([o.split()[0] for o in out], ["ok"] * 5 + ["error"])


class Blits(unittest.TestCase):
    """Layers cuts and places a blit as pygame does."""

    def test_same_as_pygame(self):
        pygame.display.init()
        self.addCleanup(pygame.quit)
        src = pygame.Surface((40, 30), pygame.SRCALPHA)
        for x in range(40):
            for y in range(30):
                src.set_at((x, y), (x * 6, y * 8, 90, 255))
        for at in ((5, 5), (-7.6, 3.9), (85.5, 60.2), (-50, 0), (20, -29)):
            for clip in (None, (10, 8, 30, 20)):
                for area in (None, (4, 5, 20, 20), (-5, -5, 30, 60)):
                    a, b = pygame.Surface((100, 70)), pygame.Surface((100, 70))
                    layers = gpu_layers.Layers((100, 70))
                    for c in (a, layers):
                        c.set_clip(clip)
                        c.blit(src.subsurface((2, 3, 30, 25)), at, area)
                    for pic, x, y, part, *_ in layers.ops:
                        b.blit(pic, (x, y), part)
                    a.set_clip(None)
                    self.assertEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB"), (at, clip, area))


if __name__ == "__main__":
    unittest.main()
