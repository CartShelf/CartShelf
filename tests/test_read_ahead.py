"""read_ahead: the last loading's files, read early at the next start."""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import read_ahead  # noqa: E402


class ReadAhead(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        (self.dir / "carts").mkdir()
        self.addCleanup(read_ahead._run.__setitem__, 0, None)
        read_ahead._run[0] = None
        (self.dir / read_ahead.ON).touch()

    def test_reads_what_was_written_and_passes_over_what_is_gone(self):
        (self.dir / "library.json").write_bytes(b"x" * 1000)
        (self.dir / "carts" / "b.cart").write_bytes(b"y" * 600_000)
        read_ahead.write(self.dir, ["library.json", "carts/gone.cart", "carts/b.cart"])
        self.assertEqual(read_ahead._read(str(self.dir), threading.Event()), 601_000)

    def test_nothing_outside_the_folder(self):
        (self.dir / "out").write_bytes(b"x" * 10)
        read_ahead.write(self.dir / "carts", ["../out", str(self.dir / "out")])
        self.assertEqual(read_ahead._read(str(self.dir / "carts"), threading.Event()), 0)

    def test_stops_when_told_and_at_its_limit(self):
        (self.dir / "a").write_bytes(b"x" * 3_000_000)
        read_ahead.write(self.dir, ["a", "a"])
        done = threading.Event()
        done.set()
        self.assertEqual(read_ahead._read(str(self.dir), done), read_ahead.PIECE)
        with mock.patch.object(read_ahead, "MOST_MB", 1):
            self.assertEqual(read_ahead._read(str(self.dir), threading.Event()), 1 << 20)

    def test_the_same_list_is_not_written_again(self):
        read_ahead.write(self.dir, ["a"])
        f = self.dir / read_ahead.NAME
        at = f.stat().st_mtime_ns, f.stat().st_ino
        read_ahead.write(self.dir, ["a"])
        self.assertEqual((f.stat().st_mtime_ns, f.stat().st_ino), at)
        read_ahead.write(self.dir, ["b"])
        self.assertEqual(f.read_text(), "b\n")
        self.assertEqual([p.name for p in self.dir.iterdir() if p.suffix == ".part"], [])
        read_ahead.write(self.dir / "missing", ["a"])         # (no folder: nothing happens)

    def test_once_a_run_and_not_with_little_memory(self):
        with mock.patch.object(read_ahead, "_available_kb", return_value=100_000):
            self.assertFalse(read_ahead.start(self.dir / "cache"))
        with mock.patch.object(read_ahead, "_available_kb", return_value=600_000):
            self.assertTrue(read_ahead.start(self.dir / "cache"))
            self.assertFalse(read_ahead.start(self.dir / "cache"))
        read_ahead.stop()

    def test_off_without_its_file_in_the_data_folder(self):
        self.addCleanup(read_ahead._said.__setitem__, 0, read_ahead._said[0])
        with mock.patch.object(read_ahead, "_available_kb", return_value=600_000):
            (self.dir / read_ahead.ON).unlink()
            self.assertFalse(read_ahead.start(self.dir / "cache"))
            self.assertIn("off", read_ahead.said())
            (self.dir / read_ahead.ON).touch()
            self.assertTrue(read_ahead.start(self.dir / "cache"))
        read_ahead.stop()

    def test_it_imports_nothing_of_cartshelfs(self):
        """It runs before the program is read."""
        import subprocess
        out = subprocess.run([sys.executable, "-c", "import sys; from cartshelf import read_ahead; print([m for m in sys.modules if m.startswith("
                              "('cartshelf.', 'pygame'))])"], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent).stdout
        self.assertEqual(out.strip(), "['cartshelf.read_ahead']")


if __name__ == "__main__":
    unittest.main()
