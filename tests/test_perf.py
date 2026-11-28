"""perf.log recorder tests."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import perf  # noqa: E402
from cartshelf.perf import Perf, stats  # noqa: E402


class PerfTests(unittest.TestCase):
    def test_summary_line_has_latency_and_slow_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "perf.log"
            p = Perf(path)
            p.press(10.0)
            p.frame(10.01, 10.02, True, lambda: "shelf gba, moving")       # 10 ms, 20 ms after press
            p.frame(10.03, 10.09, True, lambda: "shelf gba, moving")       # 60 ms: slow
            p.frame(10.10, 10.105, False, lambda: "still")
            p.flush(11.0)
            text = path.read_text(encoding="utf-8")
            self.assertIn("CartShelf started", text)
            self.assertIn("2 moving frames", text)
            self.assertIn("press->screen avg 20 ms", text)
            self.assertIn("slow 60 ms: shelf gba, moving", text)
            self.assertIn("idle frames 1", text)

    def test_quiet_window_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "perf.log"
            p = Perf(path)
            before = path.read_text(encoding="utf-8")
            p.frame(1.0, 1.001, False, lambda: "still")
            p.flush(2.0)
            self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_stats(self):
        self.assertEqual(stats([]), (0.0, 0.0, 0.0))
        self.assertEqual(stats([1, 2, 3])[2], 3)


class PartTests(unittest.TestCase):
    """The named parts of a slow frame (Android, 2026-11-23): nothing changes for a frame without any."""
    def line(self, parts):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d, mock.patch.object(perf, "cpu_mhz", lambda: None):
            p = perf.Perf(Path(d) / "perf.log")
            at = 100.0
            with mock.patch.object(perf.time, "perf_counter", lambda: clock[0]):
                clock = [at]
                p.begin(at)
                for name, ms in parts:
                    clock[0] += ms / 1000
                    p.part(name)
                p.frame(at, at + 0.06, True, lambda: "shelf gba, still")
                got = p.slow[-1][1]
                kept = len(p._parts)
                p.begin(at + 1)
                self.assertEqual(p._parts, [])
            return got, kept

    def test_no_part_no_change(self):
        self.assertEqual(self.line([])[0], "shelf gba, still")

    def test_parts_are_named_and_cleared(self):
        self.assertEqual(self.line([("", 5), ("plan", 12), ("save", 30)]), ("shelf gba, still, parts plan 12 save 30 ms", 2))

    def test_no_growth(self):
        self.assertEqual(self.line([("x", 0)] * 100)[1], 20)

    def test_only_android_uses_it(self):
        source = (Path(perf.__file__).parent / "app.py").read_text(encoding="utf-8")
        self.assertIn('part = self.perf.part if self.build == "android" else (lambda name: None)', source)
        self.assertEqual(source.count("self.perf.part"), 2)          # launch (above) and Android's return event
        for w in re.findall(r'\bpart\("([^"]*)"\)', source):
            self.assertIn(w, ("", "plan", "save", "start", "shelves", "resume", "access"))


if __name__ == "__main__":
    unittest.main()
