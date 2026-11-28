"""A change that can't be saved says so, once per failure streak (owner's pick, 2026-11-23)."""
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import desk, safe_fs  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class SaveFailedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        (Path(self.tmp.name) / "roms" / "nes").mkdir(parents=True)
        (Path(self.tmp.name) / "roms" / "nes" / "A.nes").write_bytes(b"x")
        self.app = App(load_config(str(Path(self.tmp.name) / "roms"), str(self.data), dry_run=True, windowed=True),
                       headless=True)
        self.addCleanup(pygame.quit)
        self.forget()
        self.addCleanup(self.forget)
        self.told = []
        p = mock.patch.object(self.app, "notify", side_effect=lambda text, *a: self.told.append(text))
        p.start()
        self.addCleanup(p.stop)
        self.saves = {"theme": (self.data / "theme.json", self.app.theme.save),
                      "state": (self.data / "state.json", self.app.state.save),
                      "desk": (desk.path_for(self.data), lambda: desk.save(desk.path_for(self.data), []))}

    def forget(self):
        for x in (safe_fs._failing, safe_fs._lost, safe_fs._blocked, safe_fs._damaged, safe_fs.SAYS):
            x.clear()
        safe_fs.TELL[0] = False

    def frame(self):
        self.app.update(1 / 60, 1.0)

    def block(self, path):
        """Really unwritable, on Windows and Linux (root too, as on the SP): a folder stands where the file goes."""
        path.unlink(missing_ok=True)
        path.mkdir()
        (path / "x").write_text("x", encoding="utf-8")

    def free(self, path):
        (path / "x").unlink()
        path.rmdir()

    def test_each_file_says_it_once_per_streak(self):
        for name, (path, save) in self.saves.items():
            self.told.clear()
            self.block(path)
            with mock.patch("time.sleep"):
                for _ in range(5):                      # a slider: five saves, one message
                    save()
                    self.frame()
            # the stickers' file is read before it is written: that it can't be read is said too, once (safe_fs.CANT_READ, 2026-11-23)
            also = ["Can't read: desk stickers", "".join(safe_fs.CANT_READ[1:])] if name == "desk" else []
            self.assertEqual(self.told, [safe_fs.SAVE_FAILED, *also], name)
            self.free(path)
            save()                                      # it works again ...
            self.frame()
            self.assertEqual(len(self.told), 1 + len(also), name)
            self.assertTrue(path.is_file(), name)
            self.told.clear()
            self.block(path)
            with mock.patch("time.sleep"):
                save()                                  # ... and fails anew: a new streak
            self.frame()
            self.frame()
            self.assertEqual(self.told, [safe_fs.SAVE_FAILED, *also], name)
            self.free(path)
            save()

    def test_two_files_failing_together_say_it_once(self):
        for name in ("theme", "state"):
            self.block(self.saves[name][0])
        with mock.patch("time.sleep"):
            self.saves["theme"][1]()
            self.saves["state"][1]()
        self.frame()
        self.assertEqual(self.told, [safe_fs.SAVE_FAILED])
        for name in ("theme", "state"):
            self.free(self.saves[name][0])

    @unittest.skipUnless(os.name == "nt", "a read-only file stops a replace on Windows only")
    def test_a_read_only_file_on_windows(self):
        path, save = self.saves["theme"]
        save()
        os.chmod(path, stat.S_IREAD)
        try:
            with mock.patch("time.sleep"):
                save()
            self.frame()
            self.assertEqual(self.told, [safe_fs.SAVE_FAILED])
        finally:
            os.chmod(path, stat.S_IWRITE)

    def test_all_fine_says_nothing(self):
        for _, save in self.saves.values():
            save()
            self.frame()
        self.assertEqual(self.told, [])


if __name__ == "__main__":
    unittest.main()
