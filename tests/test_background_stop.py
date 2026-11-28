"""The background picture work ends and is waited for (manager, 2026-11-28: test_demo_games / test_hide_system's folders went while a
label file was still being written): ArtCache.stop drops the waiting labels, waits for the one under way (label, shell, cart, its cache
file), ends the start-up preparation and saves the shape pictures' sizes now instead of on their timer. App.run calls it before the end."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, shapes  # noqa: E402


class LoaderStop(unittest.TestCase):
    def test_waits_for_the_job_under_way_and_drops_the_rest(self):
        started, release, done = threading.Event(), threading.Event(), []

        def work(name):
            started.set()
            release.wait(5)
            done.append(name)
            return pygame.Surface((2, 2))
        loader = art.LabelLoader(work)
        loader.request(("a",))
        self.assertTrue(started.wait(5))
        for name in "bcdef":
            loader.request((name,))
        threading.Timer(0.2, release.set).start()
        t = time.monotonic()
        self.assertTrue(loader.stop(5.0))
        self.assertGreaterEqual(time.monotonic() - t, 0.1)         # it waited for "a"
        time.sleep(0.1)
        self.assertLessEqual(len(done), 2)                          # at most "a" and the other worker's one; the rest dropped
        self.assertIn("a", done)
        self.assertFalse(loader.busy)
        loader.request(("g",))                                      # stopped: no new jobs
        time.sleep(0.1)
        self.assertNotIn("g", done)

    def test_a_stuck_job_ends_the_wait_at_the_timeout(self):
        hold = threading.Event()
        self.addCleanup(hold.set)
        loader = art.LabelLoader(lambda name: hold.wait(10))
        loader.request(("a",))
        time.sleep(0.05)
        t = time.monotonic()
        self.assertFalse(loader.stop(0.2))
        self.assertLess(time.monotonic() - t, 2)


class CacheStop(unittest.TestCase):
    def test_the_preparation_ends(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        c = art.ArtCache(cache_dir=Path(tmp.name) / "labels")
        c.start_prep([])                                            # nothing to do: it rests
        time.sleep(0.05)
        self.assertTrue(c._prep_thread.is_alive())
        self.assertTrue(c.stop(5.0))
        self.assertFalse(c._prep_thread.is_alive())

    def test_shape_sizes_are_saved_now_and_no_timer_is_left(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        file = Path(tmp.name) / "cache" / "picture_sizes.json"
        self.addCleanup(shapes.use_disk_cache, None)
        shapes.use_disk_cache(file)
        pic = Path(tmp.name) / "p.png"
        pygame.image.save(pygame.Surface((7, 5)), str(pic))
        shapes._keep_on_disk(pic, pic.stat(), (7, 5))
        timer = shapes._DISK["timer"]
        self.assertIsNotNone(timer)
        art.ArtCache().stop(2.0)
        self.assertTrue(file.is_file())
        self.assertIsNone(shapes._DISK["timer"])
        timer.join(1)
        self.assertFalse(timer.is_alive())

    def test_the_app_stops_it_before_the_end(self):
        src = Path(__file__).resolve().parent.parent.joinpath("cartshelf", "app.py").read_text(encoding="utf-8")
        run = src[src.index("    def run(self):"):]
        run = run[:run.index("pygame.quit()")]
        self.assertIn("self.renderer.art.stop(", run)


if __name__ == "__main__":
    unittest.main()
