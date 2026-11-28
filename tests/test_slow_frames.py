"""Diagnostics: the scroll tests' slowest frames, only when asked for (manager, 2026-11-22)."""
import contextlib
import gc
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import diagnostics as d  # noqa: E402


class SlowFramesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.real = (pygame.transform.smoothscale, pygame.image.load, list(gc.callbacks))
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CARTSHELF_SLOW_FRAMES", None)
        self.n = 0

        def render():
            self.n += 1
            if self.n == 4:                      # the slow frame: a picture is made
                pygame.transform.smoothscale(pygame.Surface((40, 40)), (20, 30))
                time.sleep(0.08)
        self.app = SimpleNamespace(cfg=SimpleNamespace(data_dir=Path(self.tmp.name)), mode="home", home_i=0,
                                   shelves=[SimpleNamespace(id="gba")], update=lambda *a: None, render=render,
                                   present=lambda: None)

    def put_back(self):
        self.assertEqual((pygame.transform.smoothscale, pygame.image.load, list(gc.callbacks)), self.real)

    def run_scroll(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(pygame.event, "pump"):
            render, total = d.scroll_frames(self.app, pygame, 8, None)
        self.assertEqual((len(render), len(total)), (8, 8))
        self.put_back()
        return out.getvalue()

    def test_off_by_default_nothing_is_patched_or_printed(self):
        with mock.patch.object(d, "SlowFrames", side_effect=AssertionError("watched")):
            self.assertEqual(self.run_scroll(), "")

    def test_on_by_the_environment_or_a_file(self):
        flag = self.app.cfg.data_dir / "slow_frames"
        self.assertFalse(d.slow_frames_wanted(self.app.cfg))
        flag.write_text("", encoding="utf-8")
        self.assertTrue(d.slow_frames_wanted(self.app.cfg))
        flag.unlink()
        os.environ["CARTSHELF_SLOW_FRAMES"] = "1"
        self.assertTrue(d.slow_frames_wanted(self.app.cfg))

    def test_the_slowest_frame_is_named_with_its_picture_and_place(self):
        os.environ["CARTSHELF_SLOW_FRAMES"] = "1"
        lines = self.run_scroll().splitlines()
        self.assertTrue(lines[0].startswith("slowest 5 of 8 frames"), lines[0])
        self.assertTrue(lines[1].startswith("  frame 3: "), lines[1])
        self.assertIn("Systems page at gba, 1 pictures", lines[1])
        self.assertIn("smoothscale 20x30 test_slow_frames.py:", lines[2])
        self.assertIn("seen ", lines[3])
        self.assertIn("test_slow_frames.py", lines[3])
        self.assertEqual(sum(ln.startswith("  frame ") for ln in lines), 5)

    def test_everything_is_put_back_when_a_frame_fails(self):
        os.environ["CARTSHELF_SLOW_FRAMES"] = "1"
        self.app.render = mock.Mock(side_effect=ValueError)
        with self.assertRaises(ValueError):
            d.scroll_frames(self.app, pygame, 2, None)
        self.put_back()


class OpenAllTests(unittest.TestCase):
    """The "All Games straight after a console shelf" line (manager, 2026-11-23)."""
    def test_it_opens_the_console_shelf_first_then_all_games(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as tmp:
            for sid in ("gb", "nes"):
                (Path(tmp) / "roms" / sid).mkdir(parents=True)
                for n in ("Alpha", "Bravo"):
                    (Path(tmp) / "roms" / sid / f"{n}.zip").write_bytes(b"x")
            cfg = load_config(str(Path(tmp) / "roms"), str(Path(tmp) / "data"), dry_run=True, windowed=True)
            cfg.all_games_shelf = True
            app = App(cfg, headless=True)
            self.addCleanup(pygame.quit)
            opened, enter = [], app.enter_shelf
            app.enter_shelf = lambda i: (opened.append(app.shelves[i].id), enter(i))[1]
            out = io.StringIO()
            with mock.patch.object(d, "BENCH_SCALE", 0.05), contextlib.redirect_stdout(out):
                d.bench_open_all(app, pygame)
            self.assertEqual(opened[1:], ["all"])
            self.assertIn(opened[0], ("gb", "nes"))
            self.assertIn(f"opening 'all' straight after '{opened[0]}'", out.getvalue())
            self.assertIn("40 frames: avg", out.getvalue())
            app.shelves = [s for s in app.shelves if s.id != "all"]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                d.bench_open_all(app, pygame)
            self.assertIn("skipped", out.getvalue())


if __name__ == "__main__":
    unittest.main()
