"""P3 B (manager 2026-12-05): the label cache's old files are tidied on the preparation's own thread, not in start_prep. On the
SP's cold boot start_prep's two listings of the cache folder were most of the 1.3 s "prep" start-up step (it ran on the main
thread, before the first frame; after a game, 20 s later, also on the main thread). A .part file one of this run's label threads
is writing is left alone."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import art  # noqa: E402


class Tidy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "labels"
        self.dir.mkdir()
        self.c = art.ArtCache(cache_dir=self.dir)
        self.addCleanup(lambda: setattr(self.c, "paused", False))     # (shell_store.PAUSED is a module's)
        self.addCleanup(self.c.stop, 5.0)

    def files(self, old: float):
        """An old v1 copy, a kept picture, half-written files: another run's, this process's old one, this run's fresh one."""
        pid = os.getpid()
        names = {"png": "a" * 32 + ".png", "rsc": "b" * 32 + ".rsc", "other": f"{'c' * 32}.{pid + 1}-7.part",
                 "mine_old": f"{'d' * 32}.{pid}-7.part", "mine_now": f"{'e' * 32}.{pid}-7.part"}
        for key, name in names.items():
            (self.dir / name).write_bytes(b"x")
        for key in ("png", "other", "mine_old"):
            os.utime(self.dir / names[key], (old, old))
        return names

    def test_only_what_no_one_uses_goes(self):
        names = self.files(self.c._born - 3600)
        self.c._tidy_old_files()
        left = {p.name for p in self.dir.iterdir()}
        self.assertEqual(left, {names["rsc"], names["mine_now"]})       # the kept picture, and the .part being written now

    def test_start_prep_reads_nothing_of_the_folder_itself(self):
        seen, real = [], os.scandir

        def scandir(path):
            seen.append(threading.current_thread().name)
            return real(path)
        self.files(self.c._born - 3600)
        with mock.patch("cartshelf.art.os.scandir", scandir), mock.patch.object(Path, "glob", side_effect=AssertionError("glob")):
            self.c.start_prep([])                                         # (the caller: the main thread, before the first frame)
            end = time.monotonic() + 5
            while not seen and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual(seen, ["art-prep"])                              # once, on the preparation's thread

    def test_it_waits_while_a_game_runs(self):
        names = self.files(self.c._born - 3600)
        self.c.paused = True
        self.c.start_prep([])
        time.sleep(0.3)
        self.assertTrue((self.dir / names["png"]).exists())                # a game keeps the card
        self.c.paused = False
        end = time.monotonic() + 5
        while (self.dir / names["png"]).exists() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertFalse((self.dir / names["png"]).exists())

    def test_no_folder_is_fine(self):
        c = art.ArtCache(cache_dir=self.dir / "missing")
        c._tidy_old_files()
        self.assertFalse((self.dir / "missing").exists())


if __name__ == "__main__":
    unittest.main()
