"""The wall's big blurs kept on disk between starts (SP perf.log 2026-11-27: 887 ms in blur at start): the same pixels as a fresh blur,
read back instead of made; small ones and builds without the source are never kept. Only the start-up wall's (owner, 2026-11-28: "Just
cache it once"): the disk is used until start_done (START_FRAMES frames or the first press), the files that start didn't use go then,
and at most BLUR_MB are kept (older starts' first; one that doesn't fit is not written)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import wall_scene  # noqa: E402


def layer(w=400, h=200):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.polygon(s, (0, 0, 0, 255), [(40, 20), (90, 20), (180, 170), (130, 170)])
    return s


class Scene(unittest.TestCase):
    def test_a_second_start_draws_the_same_wall(self):
        """A house wall with its real shelf, drawn at a first start (blurs made, kept) and a second (blurs read): the same pixels."""
        from cartshelf import rom_setup
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "snes").mkdir(parents=True)
        for n in ("Alpha.sfc", "Bravo.sfc"):
            (base / "roms" / "snes" / n).write_bytes(b"x")
        self.addCleanup(wall_scene.keep_blurs_in, None)
        clock = mock.patch("time.strftime", lambda f, *a: "12:34")    # the bar's clock: one minute for both starts
        clock.start()
        self.addCleanup(clock.stop)
        shots = []
        for _ in range(2):
            wall_scene.forget()
            with mock.patch.object(rom_setup, "candidates", lambda: []):
                app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
            app.theme.scene, app.theme.wall_shelf = "wall", "sliding"
            app.renderer.reset_theme()
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index("snes"))
            app.toast = None
            app.render()
            shots.append(pygame.image.tobytes(app.canvas, "RGB"))
            files = sorted(p.name for p in (base / "data" / "cache" / "blur").glob("*.rsc"))
            self.assertTrue(files)                                  # the start-up wall's, kept at the first start, read at the second
            if len(shots) == 2:                                     # (it may open where the first left off: one view more)
                self.assertLessEqual(set(first), set(files))
            first = files
        self.assertEqual(shots[0], shots[1])

    def test_the_app_ends_the_start_up_window(self):
        from cartshelf import rom_setup
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "snes").mkdir(parents=True)
        (base / "roms" / "snes" / "Alpha.sfc").write_bytes(b"x")
        self.addCleanup(wall_scene.keep_blurs_in, None)
        for press in (False, True):
            with mock.patch.object(rom_setup, "candidates", lambda: []):
                app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
            self.assertTrue(wall_scene._START["open"])
            app.on_action("right")                                  # a press before anything is drawn keeps the window open
            self.assertTrue(wall_scene._START["open"])
            app.render()
            if press:
                app.on_action("right")
            else:
                for _ in range(wall_scene.START_FRAMES - 1):
                    app.render()
            self.assertFalse(wall_scene._START["open"])


class Kept(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "cache" / "blur"
        self.dir.parent.mkdir(parents=True)
        wall_scene.keep_blurs_in(self.dir)
        self.addCleanup(wall_scene.keep_blurs_in, None)

    def test_the_same_pixels_read_back_not_made(self):
        fresh = wall_scene._blur(layer(), 12)
        first = wall_scene.blur(layer(), 12)
        self.assertEqual(len(list(self.dir.glob("*.rsc"))), 1)
        with mock.patch.object(wall_scene, "_blur", side_effect=AssertionError("blurred again")):
            again = wall_scene.blur(layer(), 12)
        for got in (first, again):
            self.assertEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(fresh, "RGBA"))
            self.assertEqual(got.get_size(), fresh.get_size())
        a = pygame.Surface((400, 200)); a.fill((120, 110, 90))
        b = pygame.Surface((400, 200)); b.fill((120, 110, 90))
        for target, src in ((a, fresh), (b, again)):
            s = src.copy()
            s.fill((255, 255, 255, 140), special_flags=pygame.BLEND_RGBA_MULT)
            target.blit(s, (0, 0))
        self.assertEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB"))

    def test_another_picture_radius_or_source_is_another_file(self):
        wall_scene.blur(layer(), 12)
        wall_scene.blur(layer(), 14)
        wall_scene.blur(layer(401, 200), 12)
        self.assertEqual(len(list(self.dir.glob("*.rsc"))), 3)
        with mock.patch.object(wall_scene, "_SOURCE", ["changed"]):
            wall_scene.blur(layer(), 12)
        self.assertEqual(len(list(self.dir.glob("*.rsc"))), 4)

    def test_small_ones_frozen_builds_and_no_folder_are_never_kept(self):
        wall_scene.blur(layer(100, 100), 8)
        with mock.patch.object(wall_scene, "_SOURCE", [""]):
            wall_scene.blur(layer(), 12)
        wall_scene.keep_blurs_in(None)
        wall_scene.blur(layer(), 12)
        self.assertEqual(list(self.dir.glob("*.rsc")) if self.dir.exists() else [], [])

    def test_a_damaged_file_is_made_again(self):
        wall_scene.blur(layer(), 12)
        f = next(self.dir.glob("*.rsc"))
        f.write_bytes(b"short")
        got = wall_scene.blur(layer(), 12)
        self.assertEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(wall_scene._blur(layer(), 12), "RGBA"))

    def files(self):
        return sorted(p.name for p in self.dir.glob("*.rsc"))

    def test_at_most_blur_mb_older_starts_go_first_only_ours(self):
        mine = self.dir / "notes.txt"
        self.dir.mkdir(exist_ok=True)
        mine.write_text("x")
        two = 2.5 * 400 * 200 * 4 / (1024 * 1024)                    # room for two layers' blurs
        with mock.patch.object(wall_scene, "BLUR_MB", two):
            for r in (10, 11, 12):                                  # one start: the third doesn't fit, the first two stay
                wall_scene.blur(layer(), r)
            self.assertEqual(len(self.files()), 2)
            this = self.files()
            wall_scene.keep_blurs_in(self.dir)                      # the next start: another wall
            wall_scene.blur(layer(), 13)
            wall_scene.blur(layer(), 14)
            self.assertEqual(len(self.files()), 2)
            self.assertFalse(set(this) & set(self.files()))         # the older start's went first
        self.assertTrue(mine.exists())

    def test_start_done_keeps_only_what_this_start_used(self):
        wall_scene.blur(layer(), 10)
        wall_scene.blur(layer(), 11)
        wall_scene.start_done()
        self.assertEqual(len(self.files()), 2)                      # this start's: both stay
        wall_scene.keep_blurs_in(self.dir)                          # the next start draws one of them again, and a new one
        names = sorted(wall_scene._blur_file(layer(), r).name for r in (11, 12))
        wall_scene.blur(layer(), 11)
        wall_scene.blur(layer(), 12)
        wall_scene.start_done()
        self.assertEqual(self.files(), names)

    def test_a_start_that_blurred_nothing_leaves_the_files(self):
        wall_scene.blur(layer(), 10)
        wall_scene.start_done()
        wall_scene.keep_blurs_in(self.dir)                          # no wall at this start (or its blurs still in memory)
        wall_scene.start_done()
        self.assertEqual(len(self.files()), 1)

    def test_after_start_up_no_disk_at_all(self):
        wall_scene.blur(layer(), 10)
        wall_scene.start_done()
        before = self.files()
        fresh = wall_scene._blur(layer(), 12)
        got = wall_scene.blur(layer(), 12)                          # not kept
        with mock.patch("pathlib.Path.read_bytes", side_effect=AssertionError("read the card")):
            again = wall_scene.blur(layer(), 10)                    # not read: made again
        self.assertEqual(self.files(), before)
        self.assertEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(fresh, "RGBA"))
        self.assertEqual(pygame.image.tobytes(again, "RGBA"), pygame.image.tobytes(wall_scene._blur(layer(), 10), "RGBA"))
        wall_scene.start_done()                                     # twice: nothing more


if __name__ == "__main__":
    unittest.main()
