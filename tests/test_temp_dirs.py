"""tests/temp_dirs.py: a test's own temp folder goes even while a background writer still adds files to it (the WinError 145 teardown
flakes of test_cart_shuffle, test_welcome and test_trash_pages, full suites 2026-11-30 to 2026-12-04)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import temp_dirs  # noqa: E402


class Remove(unittest.TestCase):
    def folder(self):
        d = Path(tempfile.mkdtemp(prefix="cs-temp-dirs-test-"))
        self.addCleanup(lambda: os.path.exists(d) and temp_dirs.shutil.rmtree(d, ignore_errors=True))
        (d / "data" / "cache").mkdir(parents=True)
        for i in range(30):
            (d / "data" / "cache" / f"old{i}.json").write_text("x")
        return d

    def test_gone_while_a_writer_still_adds_files(self):
        d = self.folder()
        stop = threading.Event()

        def writer():          # (as an App's cache writer: one more file in data/cache while the folder is being removed)
            i = 0
            end = time.monotonic() + 0.6
            while time.monotonic() < end and not stop.is_set():
                try:
                    (d / "data" / "cache" / f"new{i}.json").write_text("x")
                except OSError:
                    pass
                i += 1
                time.sleep(0.005)
        t = threading.Thread(target=writer, daemon=True)
        t.start()
        self.addCleanup(t.join, 5)
        self.addCleanup(stop.set)
        time.sleep(0.05)
        self.assertTrue(temp_dirs.remove(d, wait=10))
        self.assertFalse(d.exists())

    def test_a_read_only_file_goes_too(self):
        d = self.folder()
        f = d / "data" / "cache" / "old0.json"
        os.chmod(f, 0o444)
        self.assertTrue(temp_dirs.remove(d, wait=5))
        self.assertFalse(d.exists())

    def test_one_that_stays_held_is_left_with_a_line_never_an_error(self):
        d = self.folder()
        err = []

        def held(path, ignore_errors=False, onerror=None):     # (always "not empty"; ignore_errors swallows it, as shutil's does)
            if not ignore_errors:
                raise OSError(145, "The directory is not empty")
        with mock.patch.object(temp_dirs.shutil, "rmtree", side_effect=held) as rm, \
                mock.patch.object(temp_dirs.sys.stderr, "write", side_effect=err.append), \
                mock.patch.object(temp_dirs, "STEP", 0.01):
            self.assertFalse(temp_dirs.remove(d, wait=0.2))
        self.assertGreater(rm.call_count, 3)                          # tried again, not once
        self.assertTrue(d.exists())
        self.assertEqual(len(err), 1)
        self.assertIn(str(d), err[0])
        self.assertIn("left for the system's temp cleanup", err[0])

    def test_already_gone_is_fine(self):
        d = self.folder()
        temp_dirs.shutil.rmtree(d)
        self.assertTrue(temp_dirs.remove(d, wait=1))


class Own(unittest.TestCase):
    def test_a_new_folder_named_after_the_test_removed_after_the_later_cleanups(self):
        order = []
        inner = unittest.TestCase("run")
        with mock.patch.object(inner, "id", return_value="tests.test_x.Case.test_something"):
            d = temp_dirs.own(inner)
        self.assertTrue(d.is_dir())
        self.assertTrue(d.name.startswith("cs-test_something-"))
        (d / "data").mkdir()
        inner.addCleanup(lambda: order.append(("writer stopped", d.exists())))   # registered later: runs first
        inner.doCleanups()
        self.assertEqual(order, [("writer stopped", True)])
        self.assertFalse(d.exists())

    def test_one_a_late_writer_made_again_goes_as_the_run_ends(self):
        made = []
        with mock.patch.object(temp_dirs, "_MADE", made), mock.patch.object(temp_dirs.atexit, "register") as reg:
            a, b = unittest.TestCase("run"), unittest.TestCase("run")
            da, db = temp_dirs.own(a), temp_dirs.own(b)
            self.assertEqual(reg.call_count, 1)                      # (registered once, with the first folder)
            a.doCleanups()
            b.doCleanups()
            (da / "data" / "cache" / "launcher_icons").mkdir(parents=True)     # a writer after the test removed it
            (da / "data" / "cache" / "launcher_icons" / "x.png").write_bytes(b"x")
            self.assertEqual(temp_dirs.sweep(), [str(da)])
            self.assertFalse(da.exists() or db.exists())
            self.assertEqual(made, [])

    def test_two_tests_never_share_one(self):
        a, b = unittest.TestCase("run"), unittest.TestCase("run")
        da, db = temp_dirs.own(a), temp_dirs.own(b)
        self.assertNotEqual(da, db)
        a.doCleanups()
        b.doCleanups()
        self.assertFalse(da.exists() or db.exists())


if __name__ == "__main__":
    unittest.main()
