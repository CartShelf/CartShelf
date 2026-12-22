"""Helper threads carry their names in the system (top -H) and `threads` reports their share of a core."""
import sys
import threading
import time
import unittest
from pathlib import Path

from cartshelf import remote_cmd, thread_names


@unittest.skipUnless(sys.platform.startswith("linux"), "thread names in /proc: Linux only")
class ThreadNames(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._spin, name="labels-0-long-name", daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.stop.set)

    def _spin(self):
        while not self.stop.is_set():
            sum(range(2000))

    def _comm(self, tid):
        return Path(f"/proc/self/task/{tid}/comm").read_text().strip()

    def test_a_thread_gets_its_name_cut_to_15(self):
        self.assertTrue(thread_names.tag(self.thread))
        self.assertEqual(self._comm(self.thread.native_id), "labels-0-long-n")

    def test_the_main_thread_keeps_its_name(self):
        main = threading.main_thread()
        before = self._comm(main.native_id)
        self.assertFalse(thread_names.tag(main))
        self.assertEqual(self._comm(main.native_id), before)

    def test_threads_command_counts_since_the_last_ask(self):
        remote_cmd._THREADS.clear()
        self.addCleanup(remote_cmd._THREADS.clear)
        said = []
        remote_cmd._threads(None, [], said.append)
        self.assertIn("counting from now", said[-1])
        time.sleep(0.4)
        remote_cmd._threads(None, [], said.append)
        self.assertRegex(said[-1], r"^ok threads over .* s: .*labels-0-long-name \d+%")
        remote_cmd._threads(None, ["x"], said.append)
        self.assertTrue(said[-1].startswith("error"))


if __name__ == "__main__":
    unittest.main()
