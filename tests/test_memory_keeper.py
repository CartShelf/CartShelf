"""CartShelf's memory while it is used and at rest (memory_keeper.py)."""
import os
import unittest
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import art, tilt3d  # noqa: E402
from cartshelf.memory_keeper import Keeper  # noqa: E402


class KeeperTest(unittest.TestCase):
    def setUp(self):
        self.mb, self.trims, self.rss = 500.0, 0, iter(range(1000, 0, -10))
        self.art = art.ArtCache()
        self.addCleanup(self.art.stop)
        self.addCleanup(tilt3d.set_lean, False)

        def trim():
            self.trims += 1
            return True
        self.k = Keeper(self.art, available=lambda: self.mb, trim=trim, rss=lambda: next(self.rss))

    def run_for(self, start, secs, resting):
        for n in range(int(secs * 2)):
            self.k.tick(start + n / 2, resting)
            if self.k.thread is not None:
                self.k.thread.join()
        return start + secs

    def test_once_a_rest_and_not_again_before_it_was_used(self):
        t = self.run_for(0.0, 30, False)
        self.assertEqual(self.trims, 0)
        with self.assertLogs("cartshelf.memory_keeper", "INFO") as logs:
            t = self.run_for(t, 600, True)
        self.assertEqual(self.trims, 1)
        self.assertIn("at rest", logs.output[0])
        t = self.run_for(t, 5, False)
        self.run_for(t, 60, True)
        self.assertEqual(self.trims, 2)

    def test_a_rest_with_nothing_to_hand_back_says_so(self):
        self.k.rss = lambda: 236.0
        with self.assertLogs("cartshelf.memory_keeper", "INFO") as logs:
            self.run_for(0.0, 60, True)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("236 MB, nothing to hand back (at rest", logs.output[0])

    def test_a_short_rest_does_nothing(self):
        self.run_for(0.0, 2, True)
        self.assertEqual(self.trims, 0)

    def test_little_memory_left_keeps_half_until_there_is_enough_for_a_while(self):
        pic = pygame.Surface((4, 4))
        for n in range(160):
            self.art.base[n] = pic
        for n in range(260):
            self.art.scaled[n] = pic
        t = self.run_for(0.0, 20, False)
        self.assertEqual((len(self.art.base), self.trims), (160, 0))
        self.mb = 120.0
        t = self.run_for(t, 50, False)
        self.assertEqual((len(self.art.base), len(self.art.scaled), self.trims), (80, 130, 1))
        self.assertEqual(next(iter(self.art.base)), 80)            # the oldest went
        self.assertTrue(tilt3d._lean[0])
        self.mb = 200.0                                            # (its own pictures gone made this: no going back and forth)
        t = self.run_for(t, 300, False)
        self.assertTrue(self.art.lean)
        self.mb = 400.0
        t = self.run_for(t, 30, False)
        self.assertTrue(self.art.lean)
        self.run_for(t, 60, False)
        self.assertFalse(self.art.lean or tilt3d._lean[0])

    def test_turned_pictures_too(self):
        with mock.patch.dict(tilt3d._angles, clear=True), mock.patch.object(tilt3d, "_cache", type(tilt3d._cache)()):
            for n in range(tilt3d.LIMIT):
                tilt3d._cache[(n, 1, 2)] = None
            tilt3d.set_lean(True)
            self.assertEqual(len(tilt3d._cache), tilt3d.LIMIT // 2)

    def test_no_meminfo_no_change(self):
        self.mb = None
        self.run_for(0.0, 60, False)
        self.assertFalse(self.art.lean)


if __name__ == "__main__":
    unittest.main()
