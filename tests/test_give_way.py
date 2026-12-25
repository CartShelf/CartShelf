"""give_way.py: a computing thread hands over quickly while the poster picker works, and as usual afterwards."""
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import give_way  # noqa: E402


class GiveWayTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        sys.setswitchinterval(0.005)

    def test_quick_until_the_last_one_is_done_even_after_an_error(self):
        with give_way.working():
            with self.assertRaises(ValueError):
                with give_way.working():
                    raise ValueError
            self.assertLess(sys.getswitchinterval(), 0.001)
        self.assertAlmostEqual(sys.getswitchinterval(), 0.005)

    def test_large_pictures_memory_goes_back_while_it_works(self):
        from unittest import mock
        from cartshelf import game_memory
        with mock.patch.object(game_memory, "large_apart") as apart:
            with give_way.working():
                with give_way.working():
                    self.assertEqual(apart.call_args_list, [mock.call(True)])
            self.assertEqual(apart.call_args_list, [mock.call(True), mock.call(False)])

    def test_many_threads_leave_it_as_it_was(self):
        def work():
            for _ in range(50):
                with give_way.working():
                    pass
        threads = [threading.Thread(target=work) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertAlmostEqual(sys.getswitchinterval(), 0.005)

    def test_a_shorter_setting_stays(self):
        sys.setswitchinterval(0.00005)
        with give_way.working():
            self.assertLess(sys.getswitchinterval(), 0.00006)

    def test_the_pickers_work_runs_inside_it(self):
        from types import SimpleNamespace as N
        from cartshelf import poster_pick
        seen, was = [], poster_pick.survey
        self.addCleanup(setattr, poster_pick, "survey", was)
        poster_pick.survey = lambda *a, **k: seen.append(sys.getswitchinterval()) or []
        flow = N(_gen=0, game=None, styles=[], style_sel=0, stage="style", looking=None, later={}, cart=False, job=None, fetched=None)
        poster_pick._look(N(cfg=N(data_dir=None)), flow)
        flow.looking.join(5)
        self.assertLess(seen[0], 0.001)
        for _ in range(100):
            if sys.getswitchinterval() > 0.004:
                break
            time.sleep(0.01)
        self.assertAlmostEqual(sys.getswitchinterval(), 0.005)


if __name__ == "__main__":
    unittest.main()
