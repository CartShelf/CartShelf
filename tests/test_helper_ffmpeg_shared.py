"""The Scrape Helper installed inside CartShelf's folder shares CartShelf's bundled ffmpeg (no second copy)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scrapehelper import formatter  # noqa: E402


class SharedFfmpegTests(unittest.TestCase):
    def test_finds_the_copy_one_folder_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "RetroShelf"  # RENAME-STEP2
            helper = app / "ScrapeHelper"
            (app / "ffmpeg").mkdir(parents=True)
            helper.mkdir()
            (app / "ffmpeg" / "ffmpeg.exe").write_bytes(b"x")
            exe = helper / "ScrapeHelper.exe"
            exe.write_bytes(b"x")
            with mock.patch.object(formatter.sys, "executable", str(exe)), \
                    mock.patch.object(formatter.sys, "argv", [str(exe)]), \
                    mock.patch.object(formatter.sys, "_MEIPASS", str(helper / "_internal"), create=True):
                self.assertEqual(Path(formatter.find_ffmpeg()), app / "ffmpeg" / "ffmpeg.exe")

    def test_its_own_copy_still_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = Path(tmp) / "ScrapeHelper"
            (helper / "ffmpeg").mkdir(parents=True)
            (helper / "ffmpeg" / "ffmpeg.exe").write_bytes(b"x")
            exe = helper / "ScrapeHelper.exe"
            exe.write_bytes(b"x")
            with mock.patch.object(formatter.sys, "executable", str(exe)), \
                    mock.patch.object(formatter.sys, "argv", [str(exe)]), \
                    mock.patch.object(formatter.sys, "_MEIPASS", str(helper / "_internal"), create=True):
                self.assertEqual(Path(formatter.find_ffmpeg()), helper / "ffmpeg" / "ffmpeg.exe")


if __name__ == "__main__":
    unittest.main()
