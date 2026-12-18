"""rest.InputWait: the resting wait blocks on the input devices instead of looking 25 times a second (2026-12-17)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import rest  # noqa: E402

class InputWaitTests(unittest.TestCase):
    """A fake /dev/input: FIFOs stand in for the event devices."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dev = Path(self.tmp.name)
        os.mkfifo(self.dev / "event0")
        self.writer = os.open(self.dev / "event0", os.O_RDWR | os.O_NONBLOCK)    # (RDWR: the FIFO never reads as closed)

    def tearDown(self):
        os.close(self.writer)
        self.tmp.cleanup()

    def test_blocks_the_whole_time_when_nothing_comes(self):
        w = rest.InputWait(str(self.dev), gap=0.0)
        t = time.monotonic()
        w.sleep(0.3)
        self.assertGreaterEqual(time.monotonic() - t, 0.28)
        self.assertFalse(w.broken)

    def test_a_press_ends_it_and_is_read_empty(self):
        w = rest.InputWait(str(self.dev), gap=0.0)
        w.sleep(0.01)                                   # lists the devices
        threading.Timer(0.05, lambda: os.write(self.writer, b"x" * 24)).start()
        t = time.monotonic()
        w.sleep(2.0)
        self.assertLess(time.monotonic() - t, 1.0)
        t = time.monotonic()
        w.sleep(0.2)                                    # our copy was read empty: no spin
        self.assertGreaterEqual(time.monotonic() - t, 0.18)

    def test_wake_ends_it(self):
        w = rest.InputWait(str(self.dev), gap=0.0)
        threading.Timer(0.05, rest.wake).start()
        t = time.monotonic()
        w.sleep(2.0)
        self.assertLess(time.monotonic() - t, 1.0)
        rest._WOKEN.clear()

    def test_a_stream_cannot_spin_it(self):
        w = rest.InputWait(str(self.dev), gap=0.05)
        os.write(self.writer, b"x" * 24)
        n, t = 0, time.monotonic()
        while time.monotonic() - t < 0.5:
            os.write(self.writer, b"x" * 24)
            w.sleep(1.0)
            n += 1
        self.assertLessEqual(n, 12)

    def test_no_folder_is_the_old_polling(self):
        self.assertFalse(rest.InputWait(str(self.dev / "missing")).ok())

    def test_wait_for_event_uses_it(self):
        pygame.init()
        try:
            pygame.event.clear()
            w = rest.InputWait(str(self.dev), gap=0.0)
            with mock.patch.object(w, "sleep", wraps=w.sleep) as sl:
                rest.wait_for_event(0.2, rest.POLL_REST_S, inputs=w)
            self.assertLessEqual(sl.call_count, 2)          # one long sleep, not 0.2 / 0.04 = 5 looks
        finally:
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
