"""The clock (owner's screenshot 2026-11-26: ":12" bottom left just after midnight): one leading zero dropped, the hour never lost."""
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.ui import Renderer  # noqa: E402


def clock(at: str, h24: bool) -> str:
    r = Renderer.__new__(Renderer)
    r.cfg = SimpleNamespace(clock_24h=h24)
    when = time.strptime(at, "%H:%M")
    real = time.strftime
    with mock.patch("cartshelf.ui.time.strftime", lambda fmt: real(fmt, when)):
        return r.clock_text()


class ClockTextTests(unittest.TestCase):
    def test_24h(self):
        for at, want in (("00:16", "0:16"), ("00:00", "0:00"), ("09:05", "9:05"), ("10:00", "10:00"), ("21:40", "21:40")):
            self.assertEqual(clock(at, True), want, at)

    def test_12h(self):
        for at, want in (("00:16", "12:16 AM"), ("09:05", "9:05 AM"), ("12:30", "12:30 PM"), ("21:40", "9:40 PM")):
            self.assertEqual(clock(at, False), want, at)


if __name__ == "__main__":
    unittest.main()
