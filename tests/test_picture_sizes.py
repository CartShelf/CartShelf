"""Shape pictures' sizes kept on disk between starts (SP perf.log 2026-11-27: up to 7.6 s on the main thread, opening 138 new pictures):
a known file is never opened again; a changed one is; a damaged cache is an empty one; saving happens off the frame."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import shapes  # noqa: E402


class Sizes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.cache = self.dir / "cache" / "picture_sizes.json"
        self.addCleanup(shapes.use_disk_cache, None)
        self.addCleanup(shapes._sizes.clear)
        shapes._sizes.clear()

    def pic(self, name, size):
        p = self.dir / name
        pygame.image.save(pygame.Surface(size), str(p))
        return p

    def restart(self):
        shapes._sizes.clear()
        shapes.use_disk_cache(self.cache)

    def test_known_after_a_restart_without_opening_the_file(self):
        shapes.use_disk_cache(self.cache)
        a, b = self.pic("hero.png", (64, 30)), self.pic("square.jpg", (40, 40))
        self.assertEqual((shapes.picture_size(a), shapes.picture_size(b)), ((64, 30), (40, 40)))
        shapes.save_disk_cache()
        self.assertEqual(sorted(json.loads(self.cache.read_text(encoding="utf-8"))), sorted([str(a), str(b)]))
        self.restart()
        with mock.patch("builtins.open", side_effect=AssertionError("opened")), mock.patch.object(pygame.image, "load", side_effect=AssertionError("loaded")):
            self.assertEqual((shapes.picture_size(a), shapes.picture_size(b)), ((64, 30), (40, 40)))

    def test_a_changed_file_is_read_again(self):
        shapes.use_disk_cache(self.cache)
        a = self.pic("logo.png", (20, 10))
        shapes.picture_size(a)
        shapes.save_disk_cache()
        st = os.stat(a)
        self.pic("logo.png", (80, 10))
        os.utime(a, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        self.restart()
        self.assertEqual(shapes.picture_size(a), (80, 10))

    def test_a_damaged_or_odd_cache_is_empty(self):
        a = self.pic("hero.png", (64, 30))
        self.cache.parent.mkdir(parents=True)
        for body in ("{not json", "[1, 2]", json.dumps({str(a): [1, 2]}), json.dumps({str(a): ["x", 1, 2, 3]})):
            self.cache.write_text(body, encoding="utf-8")
            self.restart()
            self.assertEqual(shapes.picture_size(a), (64, 30))

    def test_saved_by_a_timer_never_by_the_caller(self):
        shapes.use_disk_cache(self.cache)
        started = []
        with mock.patch("threading.Timer") as timer:
            timer.return_value.start = lambda: started.append(1)
            shapes.picture_size(self.pic("a.png", (8, 8)))
            shapes.picture_size(self.pic("b.png", (9, 9)))
        self.assertEqual(started, [1])                 # one timer for a burst of new pictures
        self.assertFalse(self.cache.exists())          # nothing written by the caller itself
        shapes.save_disk_cache()
        self.assertTrue(self.cache.exists())

    def test_without_a_cache_file_as_before(self):
        shapes.use_disk_cache(None)
        self.assertEqual(shapes.picture_size(self.pic("a.png", (8, 6))), (8, 6))
        shapes.save_disk_cache()


if __name__ == "__main__":
    unittest.main()
