"""The handheld's last moments (cartshelf/ending.py): background work is told to end, and pygame is never taken down under a busy thread."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cartshelf import ending


class Ending(unittest.TestCase):
    def setUp(self):
        self.addCleanup(ending.TERM.__setitem__, 0, False)
        self.addCleanup(ending.SKIP.__setitem__, 0, False)

    def run_beside(self, target, name="work"):
        t = threading.Thread(target=target, name=name, daemon=True)
        t.start()
        time.sleep(0.05)
        return t

    def test_busy_names_only_threads_that_work(self):
        go, end = threading.Event(), [False]
        self.addCleanup(go.set)

        def works():
            while not end[0]:
                sum(range(500))
        idle = self.run_beside(go.wait, "waits")
        looks = self.run_beside(lambda: time.sleep(1), "levels")
        t = self.run_beside(works, "loads")
        got = ending.busy(0.05)
        self.assertIn("loads", got)
        self.assertNotIn("waits", got)
        self.assertNotIn("levels", got)
        end[0] = True
        t.join(2)
        self.assertNotIn("loads", ending.busy(0.05))
        self.assertTrue(idle.is_alive() and looks.is_alive())

    def test_it_waits_only_a_moment(self):
        self.run_beside(lambda: time.sleep(3), "stuck")
        start = time.monotonic()
        self.assertIn("stuck", ending.busy(0.1))
        self.assertLess(time.monotonic() - start, 1.0)

    def test_jobs_are_told_to_end(self):
        art, poster = SimpleNamespace(_cancel=threading.Event()), SimpleNamespace(_cancel=threading.Event())
        loader = mock.Mock()
        ending.stop(SimpleNamespace(job=art, poster_pick=SimpleNamespace(job=poster), preload=loader))
        self.assertTrue(art._cancel.is_set() and poster._cancel.is_set())
        loader.stop.assert_called_once_with()
        ending.stop(SimpleNamespace(job=None, poster_pick=None, preload=None))      # nothing runs: nothing happens

    def test_the_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "handoff" / "closing"
            with mock.patch.dict(os.environ):
                os.environ.pop("CARTSHELF_HANDOFF", None)
                ending.note(tmp, 75)
                self.assertFalse(path.exists())                  # not started by the start loop
                os.environ["CARTSHELF_HANDOFF"] = "1"
                ending.note(tmp, 75)
                self.assertEqual(path.read_text(), "75\n")
                ending.TERM[0] = True
                ending.note(tmp, 0)
                self.assertEqual(path.read_text(), "143\n")

    def test_a_stopped_download_never_keeps_cartshelf_open_for_a_game(self):
        """Its thread's name must not be one of those a game start waits for (handoff.busy): it may hang on the net for a while."""
        from cartshelf import handoff
        from cartshelf.scraper import ScrapeJob
        accounts = SimpleNamespace(ss_use=False, tgdb_ready=False, sgdb_key="")
        with tempfile.TemporaryDirectory() as tmp:
            job = ScrapeJob([], Path(tmp), accounts, auto=True)
        self.assertNotIn(job.name, handoff.JOB_THREADS)
        job.run = lambda: time.sleep(0.5)
        job.start()
        job.cancel()
        self.assertIsNone(handoff.busy(SimpleNamespace(job=job)))
        job.join()

    def test_the_app_saves_before_the_note(self):
        src = Path(__file__).resolve().parent.parent.joinpath("cartshelf", "app.py").read_text(encoding="utf-8")
        run = src[src.index("    def run(self):"):]
        run = run[:run.index("pygame.quit()\n")]
        order = [run.index(x) for x in ("self.state.save()", "ending.stop(self)", '"warmth"', "ending.note(", "self.stop_video()",
                                        "self.renderer.art.stop(", "ending.busy()")]
        self.assertEqual(order, sorted(order))


if __name__ == "__main__":
    unittest.main()
