"""pc/pause.py (owner, 2026-11-23): when the PC's CartShelf may rest. Made-up windows; no real window is looked at."""
import unittest
from types import SimpleNamespace
from unittest import mock

from cartshelf.pc import pause

ME = 1


class Fake:
    """Windows front to back: {handle: (rect, flags)}; ME is ours."""

    def __init__(self, windows, focus=None):
        self.w, self.order, self.focus, self.looks = dict(windows), list(windows), focus, 0

    def flag(self, h, name):
        return name in self.w[h][1]

    def foreground(self):
        self.looks += 1
        return self.focus

    def minimised(self, h):
        return self.flag(h, "min")

    def cloaked(self, h):
        return self.flag(h, "cloaked")

    def visible(self, h):
        return not self.flag(h, "invisible")

    def solid(self, h):
        return not self.flag(h, "glass")

    def rect(self, h):
        return self.w[h][0]

    def above(self, h):
        return reversed(self.order[:self.order.index(h)])


MINE, FULL = ((0, 0, 100, 60), ()), (0, 0, 200, 100)


def watch(windows, focus=None, mode="hidden"):
    return pause.Watch(SimpleNamespace(pause_when=mode), ME, api=Fake(windows, focus))


class GeometryTests(unittest.TestCase):
    def test_covered(self):
        me = (0, 0, 100, 60)
        self.assertFalse(pause.covered(me, []))
        self.assertTrue(pause.covered(me, [(0, 0, 100, 60)]))
        self.assertTrue(pause.covered(me, [(0, 0, 50, 60), (50, 0, 100, 60)]))       # two side by side
        self.assertFalse(pause.covered(me, [(0, 0, 50, 60), (51, 0, 100, 60)]))      # a one-pixel gap
        self.assertFalse(pause.covered(me, [(0, 0, 100, 59)]))
        self.assertTrue(pause.covered(me, [(-9, -9, 60, 40), (40, -9, 109, 40), (-9, 30, 109, 69)]))

    def test_subtract_never_loses_area(self):
        def area(rs):
            return sum((r - x) * (b - t) for x, t, r, b in rs)
        me = (0, 0, 10, 10)
        for cut in ((2, 2, 5, 5), (-5, 3, 4, 20), (0, 0, 10, 1), (20, 20, 30, 30), (3, -3, 6, 30)):
            inside = max(0, min(10, cut[2]) - max(0, cut[0])) * max(0, min(10, cut[3]) - max(0, cut[1]))
            self.assertEqual(area(pause.subtract(me, cut)), 100 - inside, cut)


class DecideTests(unittest.TestCase):
    def test_hidden_mode(self):
        self.assertTrue(watch({2: (FULL, ()), ME: MINE}, focus=2).paused(0))          # behind a full-screen game
        self.assertTrue(watch({ME: ((0, 0, 100, 60), ("min",))}).paused(0))
        self.assertTrue(watch({ME: ((0, 0, 100, 60), ("cloaked",))}).paused(0))       # another virtual desktop
        self.assertFalse(watch({2: ((10, 10, 50, 50), ()), ME: MINE}, focus=2).paused(0))   # part of it shows

    def test_a_game_on_another_monitor_never_pauses_it(self):
        self.assertFalse(watch({2: ((1000, 0, 3000, 1500), ()), ME: MINE}, focus=2).paused(0))
        spread = ((900, 0, 1100, 60), ())                                             # ours lies across both
        self.assertFalse(watch({2: ((1000, 0, 3000, 1500), ()), ME: spread}, focus=2).paused(0))

    def test_focus_always_runs_except_minimised(self):
        self.assertFalse(watch({2: (FULL, ()), ME: MINE}, focus=ME).paused(0))
        self.assertTrue(watch({ME: ((0, 0, 100, 60), ("min",))}, focus=ME).paused(0))

    def test_what_does_not_cover(self):
        for flags in (("glass",), ("invisible",), ("min",), ("cloaked",)):
            self.assertFalse(watch({2: (FULL, flags), ME: MINE}, focus=9).paused(0), flags)
        self.assertFalse(watch({ME: MINE, 2: (FULL, ())}, focus=2).paused(0))         # behind us

    def test_unfocused_and_never(self):
        self.assertTrue(watch({ME: MINE}, focus=2, mode="unfocused").paused(0))
        self.assertFalse(watch({ME: MINE}, focus=ME, mode="unfocused").paused(0))
        for windows in ({2: (FULL, ()), ME: MINE}, {ME: ((0, 0, 100, 60), ("min",))}):
            self.assertFalse(watch(windows, focus=2, mode="never").paused(0))

    def test_setting(self):
        self.assertEqual(pause.mode_of(SimpleNamespace()), "hidden")                  # on by default
        self.assertEqual(pause.mode_of(SimpleNamespace(pause_when="nonsense")), "hidden")


class WatchTests(unittest.TestCase):
    def test_looks_are_rare_and_an_event_looks_at_once(self):
        w = watch({2: (FULL, ()), ME: MINE}, focus=2)
        self.assertTrue(w.paused(10.0))
        w.api.focus = ME                                   # the owner came back ...
        self.assertTrue(w.paused(10.5))                    # ... between looks
        w.look_now()                                       # the focus event
        self.assertFalse(w.paused(10.5))
        n = w.api.looks
        for i in range(40):
            w.paused(10.51 + i * 0.01)
        self.assertEqual(w.api.looks, n)

    def test_any_trouble_means_running(self):
        w = watch({2: (FULL, ()), ME: MINE}, focus=2)
        with mock.patch.object(w.api, "above", side_effect=OSError):
            self.assertFalse(w.paused(0))
        self.assertFalse(pause.Watch(SimpleNamespace(), lambda: None, api=Fake({ME: MINE})).paused(0))
        with mock.patch.object(pause.sys, "platform", "linux"):
            w = pause.Watch(SimpleNamespace(), ME)
        self.assertIsNone(w.api)
        self.assertFalse(w.paused(0))
        with mock.patch.object(pause, "_Win32", side_effect=OSError), mock.patch.object(pause.sys, "platform", "win32"):
            self.assertFalse(pause.Watch(SimpleNamespace(), ME).paused(0))

    def test_no_titles_or_processes_are_read(self):
        import inspect
        text = inspect.getsource(pause._Win32)
        for call in ("GetWindowText", "OpenProcess", "ReadProcessMemory", "GetWindowThreadProcessId", "SendMessage"):
            self.assertNotIn(call, text)


if __name__ == "__main__":
    unittest.main()
