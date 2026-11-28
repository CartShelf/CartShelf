"""A damaged games card must never stop CartShelf (2026-11-21: exFAT damage made
Path.is_file() raise "[Errno 5] Input/output error" in roms/nds/media/labels, the library
scan stopped and CartShelf exited 6 s into start-up)."""
import errno
import logging
import os
import pathlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import library, safe_fs  # noqa: E402


class DamagedCardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.roms = base / "roms"
        self.labels = base / "data" / "labels"
        for sid, names in (("nds", ["Animal Crossing.nds", "Other.nds"]), ("gba", ["Cart.gba"])):
            (self.roms / sid).mkdir(parents=True)
            for n in names:
                (self.roms / sid / n).write_bytes(b"x")
        bad = self.roms / "nds" / "media" / "labels"
        bad.mkdir(parents=True)
        (bad / "Animal Crossing.png").write_bytes(b"x")
        self.bad = str(bad)
        safe_fs._warned.clear()
        real_is_file = pathlib.Path.is_file

        def is_file(p, *a, **k):          # the damaged folder: every check fails like EIO
            if str(p).startswith(self.bad):
                raise OSError(errno.EIO, "Input/output error", str(p))
            return real_is_file(p, *a, **k)
        real_scandir = os.scandir

        def scandir(p):                   # ...and so does listing it (what the card really did)
            if str(p).startswith(self.bad):
                raise OSError(errno.EIO, "Input/output error", str(p))
            return real_scandir(p)
        self.patch = mock.patch.object(pathlib.Path, "is_file", is_file)
        self.patch.start()
        # 2026-11-21: the scan now lists each picture folder once (library.Listing) instead of
        # checking every possible picture with is_file, so the listing must fail too
        self.patch2 = mock.patch.object(os, "scandir", scandir)
        self.patch2.start()

    def tearDown(self):
        self.patch2.stop()
        self.patch.stop()
        self.tmp.cleanup()

    def test_games_are_still_found_and_one_warning_per_folder(self):
        with self.assertLogs("cartshelf.safe_fs", logging.WARNING) as logs:
            found = library.scan(self.roms, self.labels)
        self.assertEqual(sorted(g.title for g in found["nds"]), ["Animal Crossing", "Other"])
        self.assertIn("gba", found)
        self.assertEqual(len([r for r in logs.records if self.bad in r.getMessage()]), 1)

    def test_a_folder_that_cant_be_listed_is_skipped(self):
        real_scandir = os.scandir

        def scandir(p):
            if str(p).endswith("nds"):
                raise OSError(errno.EIO, "Input/output error", str(p))
            return real_scandir(p)
        with mock.patch.object(os, "scandir", scandir):
            found = library.scan(self.roms, self.labels)
        self.assertNotIn("nds", found)                 # its games are lost...
        self.assertIn("gba", found)                    # ...the rest are not

    def test_cartshelf_starts(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(self.roms), str(Path(self.tmp.name) / "data"), dry_run=True,
                          windowed=True, scale=1)
        app = App(cfg, headless=True)
        app.render()
        self.assertTrue(any(s.id == "nds" for s in app.shelves))
        import pygame
        pygame.quit()


if __name__ == "__main__":
    unittest.main()
