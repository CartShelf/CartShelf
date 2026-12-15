"""tools/signed_zips.py: after signing, the Windows zips are made again from their folders, with the builders' layout
(one top folder, every file), and the zip from before is replaced, never kept beside the new one."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import signed_zips  # noqa: E402


class RezipTest(unittest.TestCase):
    def test_layout_and_replace(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "CartShelf-PC"
            (folder / "_internal").mkdir(parents=True)
            (folder / "CartShelf.exe").write_bytes(b"MZ signed")
            (folder / "_internal" / "python311.dll").write_bytes(b"MZ")
            zip_path = Path(d) / "CartShelf-PC.zip"
            with zipfile.ZipFile(zip_path, "w") as z:
                z.writestr("CartShelf/CartShelf.exe", b"MZ unsigned")
                z.writestr("CartShelf/old.txt", b"gone")
            self.assertEqual(signed_zips.rezip(folder, zip_path, "CartShelf", 9), 2)
            with zipfile.ZipFile(zip_path) as z:
                self.assertEqual(sorted(z.namelist()), ["CartShelf/CartShelf.exe", "CartShelf/_internal/python311.dll"])
                self.assertEqual(z.read("CartShelf/CartShelf.exe"), b"MZ signed")

    def test_missing_folder(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                signed_zips.rezip(Path(d) / "nope", Path(d) / "x.zip", "X", None)
            self.assertFalse((Path(d) / "x.zip").exists())


if __name__ == "__main__":
    unittest.main()
