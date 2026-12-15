"""PC: a second CartShelf start brings the first one's window forward and quits (manager's pick A, 2026-11-25). Found by
our window class and title, never by its process. Fake Windows calls only: no window is opened here."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf.pc import running, single  # noqa: E402
from test_pc_running import FakeKernel  # noqa: E402


class FakeUser32:
    def __init__(self, found=0x1234, ex=0, iconic=False, allowed=True, appears_after=0):
        self.found, self.ex, self.iconic, self.allowed = found, ex, iconic, allowed
        self.appears_after, self.asked, self.calls = appears_after, 0, []

    def FindWindowW(self, cls, title):
        self.calls.append(("find", cls, title))
        self.asked += 1
        return self.found if self.asked > self.appears_after else 0

    def GetWindowLongPtrW(self, h, index):
        assert index == -20
        return self.ex

    def IsIconic(self, h):
        return self.iconic

    def ShowWindow(self, h, how):
        self.calls.append(("show", how))
        self.iconic = False

    def SetForegroundWindow(self, h):
        self.calls.append(("front", h))
        return self.allowed

    def MessageBoxW(self, h, text, title, flags):
        self.calls.append(("message", text))
        return 1


class SecondStartTests(unittest.TestCase):
    def test_the_first_window_comes_forward_and_this_start_quits(self):
        u = FakeUser32()
        self.assertTrue(single.on_second_start(u))
        self.assertEqual(u.calls, [("find", "SDL_app", "CartShelf"), ("front", 0x1234)])

    def test_a_minimised_one_is_restored_first(self):
        u = FakeUser32(iconic=True)
        single.on_second_start(u)
        self.assertEqual(u.calls[1:], [("show", single.SW_RESTORE), ("front", 0x1234)])

    def test_background_mode_stays_behind_everything(self):
        u = FakeUser32(ex=single.TOOL | 0x8)
        self.assertTrue(single.on_second_start(u))
        self.assertEqual(single.front(u, 0x1234), "background")
        self.assertNotIn(("front", 0x1234), u.calls)
        self.assertFalse([c for c in u.calls if c[0] == "show"])

    def test_windows_refuses_the_focus(self):
        self.assertEqual(single.front(FakeUser32(allowed=False), 0x1234), "flashed")

    def test_the_first_one_still_opening_its_window(self):
        u, slept = FakeUser32(appears_after=5), []
        self.assertEqual(single.first_window(u, sleep=slept.append), 0x1234)
        self.assertEqual(len(slept), 5)

    def test_no_window_at_all_still_quits(self):
        u = FakeUser32(found=0)
        with mock.patch.object(single.time, "monotonic", side_effect=[0.0, 0.0, 1.0, 5.0]):
            self.assertIsNone(single.first_window(u, sleep=lambda s: None))
        u = FakeUser32(found=0)
        with mock.patch.object(single, "first_window", return_value=None):
            self.assertTrue(single.on_second_start(u))

    def test_b_and_c_are_one_word(self):
        u = FakeUser32()
        self.assertTrue(single.on_second_start(u, mode="say"))
        self.assertEqual(u.calls, [("message", single.SAID)])
        u = FakeUser32()
        self.assertFalse(single.on_second_start(u, mode="allow"))
        self.assertEqual(u.calls, [])

    def test_nothing_about_processes(self):
        text = (ROOT / "cartshelf" / "pc" / "single.py").read_text(encoding="utf-8")
        for word in ("GetWindowThreadProcessId", "OpenProcess", "EnumWindows", "tasklist", "pid"):
            self.assertNotIn(word, text)


class WhoIsSecondTests(unittest.TestCase):
    def tearDown(self):
        running._HELD.clear()
        running._SECOND[0] = False

    def test_the_second_start_knows(self):
        k = FakeKernel()
        k.error = 0
        running.hold(k.ask())
        self.assertFalse(running.second())
        running._HELD.clear()
        k.error = running.ALREADY                       # the name was there already
        running.hold(k.ask())
        self.assertTrue(running.second())

    def test_main_asks_only_on_the_pc_and_after_holding(self):
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        pc = src[src.index('== "pc":'):src.index("else:\n        _fault_log(")]
        self.assertLess(pc.index("running.hold()"), pc.index("running.second()"))
        self.assertLess(pc.index("single.on_second_start()"), pc.index("crash_log.run("))
        self.assertIn("return 0", pc[pc.index("single.on_second_start()"):pc.index("crash_log.run(")])
        before = src[:src.index('== "pc":')]
        self.assertIn('single_instance(cfg.data_dir / "cartshelf.lock")', before)      # the handheld's lock
        self.assertLess(src.index("args.selftest"), src.index("running.hold()"))           # the self-test isn't a second start


if __name__ == "__main__":
    unittest.main()
