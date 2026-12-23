"""The graphics chip's frames while something changes the whole screen (gpu_carts.py, ui._shade_over): the rows above the carts are
always this frame's (a strip at the top flashed after the idle spotlight, 2026-12-22), and the carts are dark with the rest."""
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

from cartshelf import anim, gpu_carts, handoff, lamp, motion, remote_cmd  # noqa: E402
from cartshelf import screensaver as ss  # noqa: E402

GPU = gpu_carts.GPU


class Shelf(unittest.TestCase):
    SIZE = (640, 480)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        (base / "roms/gba").mkdir(parents=True)
        for n in range(7):
            (base / f"roms/gba/Made Up {n}.gba").write_bytes(b"x")
        env = mock.patch.dict(os.environ, {"CARTSHELF_GPU_CARTS": "1", "CARTSHELF_GPU_CARTS_SOFT": "1"})
        env.start()
        self.addCleanup(env.stop)
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1, profile="rg34xx-sp")
        cfg.width, cfg.height = self.SIZE
        self.app = app = App(cfg, headless=True)
        self.addCleanup(pygame.quit)
        self.addCleanup(GPU.lost)
        self.addCleanup(setattr, gpu_carts, "CHECK", None)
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
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        app.set_index(2)
        self.frames(200)
        self.assertTrue(self.gpu, "a shelf at rest is a frame of the chip (its turned neighbours)")

    def frame(self):
        app = self.app
        self.now += 1 / 60
        self.n += 1
        app.toast = app.whats_new = None
        app.update(1 / 60, self.n / 60)
        app.render()
        self.gpu = GPU.split_done
        app.present()

    def frames(self, n):
        for _ in range(n):
            self.frame()

    def check(self, *args):
        out = []
        remote_cmd.COMMANDS["gpu"][0](self.app, ["check", *args], out.append)
        return out[0]

    def shown(self):
        gpu_carts.SHOT[:] = [True, None]
        self.frame()
        pic = gpu_carts.SHOT[1] if self.gpu else self.app.canvas.copy()
        gpu_carts.SHOT[:] = [None, None]
        return pic

    def idle(self):
        self.app.saver.last_input = self.now - self.app.saver.minutes * 60 + 1
        self.frames(60)

    def test_the_top_is_right_from_the_spotlight_to_the_next_games(self):
        self.check("1")
        self.idle()
        self.frames(90)
        self.assertIsNotNone(self.app.lamp)
        self.app.saver.note_input()
        for n in range(90):
            if n in (4, 40):
                self.app.set_index(self.app.index + 1)
            self.frame()
        self.assertIsNone(self.app.lamp)
        self.assertGreater(gpu_carts.CHECK["frames"], 60)
        self.assertEqual(gpu_carts.CHECK["wrong"], 0, self.check())

    def test_whatever_changes_up_there_is_shown_in_the_same_frame(self):
        """Not only the spotlight: a sign drawn on the finished canvas, blinking."""
        real, self.sign = self.app._draw_filters, False

        def sign():
            real()
            if self.sign:
                self.app.canvas.fill((250, 250, 250), (40, 8, 200, 24))
        self.app._draw_filters = sign
        self.check("1")
        for n in range(60):
            self.sign = n % 7 < 3
            self.frame()
        self.assertEqual((gpu_carts.CHECK["frames"], gpu_carts.CHECK["wrong"]), (60, 0), self.check())

    def test_the_check_sees_an_old_strip(self):
        """The check itself: rows that are not compared are found wrong."""
        self.check("1")
        with mock.patch.object(gpu_carts.ctypes, "string_at", lambda a, n: b"0" * n):
            self.frames(3)
            self.app._draw_filters = lambda: self.app.canvas.fill((250, 250, 250), (40, 8, 200, 24))
            self.frames(5)
        self.assertGreater(gpu_carts.CHECK["wrong"], 0)
        self.assertIn("frames wrong", self.check())
        self.check("0")
        self.assertIsNone(gpu_carts.CHECK)

    def test_rows_that_stay_are_still_not_sent_again(self):
        before = GPU.stats["band_rows"]
        self.frames(20)
        self.assertGreater(GPU.stats["band_rows"], before)

    def test_the_neighbours_go_dark_with_the_rest(self):
        light = self.shown()
        self.idle()
        self.frames(90)
        dark = self.shown()
        self.assertFalse(self.gpu)
        w, h = self.SIZE
        spots = [(x, y) for x in (w - 12, 12) for y in range(h // 2, h * 5 // 8, 6)]
        self.assertGreater(sum(sum(light.get_at(p)[:3]) for p in spots), 0)
        for p in spots:
            self.assertLessEqual(max(dark.get_at(p)[:3]), max(light.get_at(p)[:3]) * 0.3 + 6, p)

    def test_the_neighbours_are_turned_from_the_spotlights_first_frame(self):
        """The CPU takes over without a frame of flat carts: their turns are made in the seconds before."""
        self.app.saver.last_input = self.now - self.app.saver.minutes * 60 + lamp.AHEAD / 2
        self.frames(20)
        self.assertTrue(self.gpu)
        from cartshelf import tilt3d
        with mock.patch.object(tilt3d, "_turn", side_effect=AssertionError("a turn made under the spotlight")):
            while self.app.saver.state == ss.OFF:
                self.frame()
            self.frames(5)
        self.assertFalse(self.gpu)

    def test_the_carts_do_not_stand_in_front_of_what_covers_the_shelf(self):
        app = self.app
        for name, value in (("switcher", object()), ("_held", object()), ("opening", object()), ("filter_pick", {"sel": 0}), ("code_entry", object())):
            with self.subTest(name), mock.patch.object(app, name, value, create=True):
                self.assertTrue(app.renderer._shade_over(app))
        self.assertFalse(app.renderer._shade_over(app))
        with mock.patch.object(app, "menu_held", mock.Mock(stage=lambda now: "overlay")):
            self.assertTrue(app.renderer._shade_over(app))
        with mock.patch.object(app, "menu_held", mock.Mock(stage=lambda now: "symbol")):
            self.assertFalse(app.renderer._shade_over(app))

    def test_the_picture_kept_after_a_game_covers_the_carts_until_the_eject(self):
        """The nearly black picture from before the game lay under the neighbours: they stood alone on it (2026-12-22)."""
        app = self.app
        app.cfg.animations = True
        dark = pygame.Surface(self.SIZE)
        dark.fill((2, 2, 2))
        app._held = handoff.Hold(dark, self.now, eject=(app.game.key, anim.EJECT[anim.kind_of(app.game.system.media)]))
        with mock.patch.object(handoff, "READY_FRAMES", 6):
            for _ in range(6):
                pic = self.shown()
                self.assertFalse(self.gpu)
                self.assertEqual(pygame.transform.average_color(pic)[:3], (2, 2, 2))
        for _ in range(200):
            self.frame()
        self.assertIsNone(app._held)
        self.assertTrue(self.gpu, "back on the chip after it")


class Shelf720(Shelf):
    SIZE = (720, 480)


if __name__ == "__main__":
    unittest.main()
