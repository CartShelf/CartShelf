"""Background passes give way to the screen (background_work.py)."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf import art, background_work, library, scraper  # noqa: E402
from cartshelf.background_work import Breather  # noqa: E402


class FakeTime:
    """A clock whose sleeps are free; `cpu` is this thread's processor time."""

    def __init__(self):
        self.cpu, self.slept = 0.0, []

    def thread_time(self):
        return self.cpu

    def sleep(self, s):
        self.slept.append(s)


class BreatherTest(unittest.TestCase):
    def setUp(self):
        self.t = FakeTime()
        p = mock.patch.object(background_work, "time", self.t)
        p.start()
        self.addCleanup(p.stop)

    def test_it_rests_after_a_few_ms_of_work(self):
        b = Breather()
        for _ in range(40):
            b()
            self.t.cpu += 0.001
        self.assertEqual(set(self.t.slept), {background_work.REST_S})
        self.assertIn(len(self.t.slept), (9, 10))            # every 4 ms of work

    def test_waiting_for_the_card_is_no_work(self):
        b = Breather()
        for _ in range(40):
            b()
        self.assertEqual(self.t.slept, [])

    def test_it_waits_while_the_shelf_scrolls(self):
        left = [5]

        def moving():
            left[0] -= 1
            return left[0] >= 0
        Breather(moving)()
        self.assertEqual(self.t.slept, [background_work.LOOK_S] * 5)

    def test_a_long_scroll_holds_it_up_only_so_long(self):
        b = Breather(lambda: True, most=1.0)
        for _ in range(5):
            b()
        self.assertAlmostEqual(sum(self.t.slept), 1.0, delta=0.06)

    def test_the_end_stops_the_waiting(self):
        Breather(lambda: True, lambda: True)()
        self.assertEqual(self.t.slept, [])


class Passes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def cache(self, n):
        c = art.ArtCache(cache_dir=self.base / "labels")
        self.addCleanup(c.stop)
        return c, [SimpleNamespace(key=f"gba:{i}", title=str(i)) for i in range(n)]

    def wait(self, ok, secs=5.0):
        end = time.monotonic() + secs
        while not ok() and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(ok())

    def test_the_preparation_takes_every_game_once_the_coming_ones_first(self):
        c, games = self.cache(300)
        seen = []
        with mock.patch.object(c, "_label_args", side_effect=lambda g: seen.append(g.key)), mock.patch.object(c, "_tidy_labels"):
            c._prep_near = games[200:203]
            c.start_prep(games)
            self.wait(lambda: c._labels_tidied)
        self.assertEqual(seen[:4], ["gba:200", "gba:201", "gba:202", "gba:0"])
        self.assertEqual(sorted(seen), sorted(g.key for g in games))

    def test_a_new_size_prepares_them_all_again(self):
        c, games = self.cache(20)
        seen = []
        with mock.patch.object(c, "_label_args", side_effect=lambda g: seen.append(g.key)), mock.patch.object(c, "_tidy_labels"):
            c.start_prep(games)
            self.wait(lambda: len(seen) == 20)
            c._prep_done = set()
            self.wait(lambda: len(seen) == 40)

    def test_the_tidying_waits_while_the_shelf_scrolls(self):
        c, games = self.cache(5)
        c._breathe = Breather(c._scrolling)
        with mock.patch.object(art, "SCROLL_S", 0.3), \
                mock.patch.object(c, "_shaped", side_effect=lambda g: [g]), mock.patch.object(c, "_label_args", return_value=None) as looked:
            c.scrolled = time.monotonic()
            t = threading.Thread(target=c._today_files, args=(games,))
            t.start()
            time.sleep(0.1)
            self.assertEqual(looked.call_count, 0)
            t.join(5)
            self.assertEqual(looked.call_count, 5)

    def test_the_scan_and_the_look_up_breathe_between_games(self):
        roms = self.base / "roms"
        (roms / "gba").mkdir(parents=True)
        for i in range(6):
            (roms / "gba" / f"Toy {i}.gba").write_bytes(b"x")
        breaths = []
        lib = library.scan(roms, self.base / "labels", breathe=lambda: breaths.append(1))
        self.assertEqual((len(lib["gba"]), len(breaths)), (6, 12))             # (the folder, then the games)
        acc = mock.Mock(ss_use=False, ss_ready=False, tgdb_ready=False)
        job = scraper.ScrapeJob(lib["gba"], self.base / "labels", acc, get=lambda *a, **k: (404, b""), pause=0)
        job.breathe = lambda: breaths.append(2)
        job.run()
        self.assertEqual(breaths.count(2), 6)


if __name__ == "__main__":
    unittest.main()
