"""tools/release_files.py: the release's version-free copies and their SHA-256 files, all four or none."""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import release_files  # noqa: E402

FOUR = sorted(["CartShelf-PC.zip", "CartShelf-PC.zip.sha256", "CartShelf-PC-Setup.exe", "CartShelf-PC-Setup.exe.sha256"])


class ReleaseFilesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        self.zip, self.setup, self.out = d / "CartShelf-PC.zip", d / "CartShelf-PC-Setup-9.9.9.exe", d / "release"
        self.pack(["CartShelf/CartShelf.exe", "CartShelf/README.txt"])
        self.setup.write_bytes(b"the installer")
        self.age(self.zip, 100)
        self.age(self.setup, 50)
        patch = mock.patch.object(release_files.make_pc, "scan", return_value=True)
        self.scan = patch.start()
        self.addCleanup(patch.stop)

    def pack(self, names):
        with zipfile.ZipFile(self.zip, "w") as z:
            for n in names:
                z.writestr(n, "x")

    def age(self, path, seconds_ago):
        t = 1_700_000_000 - seconds_ago
        os.utime(path, (t, t))

    def write(self):
        return release_files.write(self.zip, self.setup, self.out)

    def left(self):
        return sorted(p.name for p in self.out.iterdir()) if self.out.is_dir() else []

    def stale(self):
        self.out.mkdir(exist_ok=True)
        for name in FOUR:
            (self.out / name).write_text("from the release before", encoding="utf-8")

    def test_four_files_with_names_that_never_change(self):
        sums = self.write()
        self.assertEqual(self.left(), FOUR)
        for name, source in (("CartShelf-PC.zip", self.zip), ("CartShelf-PC-Setup.exe", self.setup)):
            self.assertEqual((self.out / name).read_bytes(), source.read_bytes())
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            self.assertEqual(sums[name], digest)
            self.assertEqual((self.out / (name + ".sha256")).read_bytes(), f"{digest}  {name}\n".encode())   # sha256sum -c
        self.assertTrue(self.setup.is_file())            # the versioned installer stays
        self.scan.assert_called_once_with(self.zip)

    def refuses(self, words):
        self.stale()
        with self.assertRaises(release_files.Refused) as caught:
            self.write()
        self.assertIn(words, str(caught.exception))
        self.assertEqual(self.left(), [])                # nothing old is left to be uploaded by mistake

    def test_no_installer_of_this_version(self):
        self.setup.unlink()
        self.refuses("no installer of this version")

    def test_no_zip(self):
        self.zip.unlink()
        self.refuses("no zip")

    def test_an_installer_older_than_the_zip(self):
        self.age(self.setup, 200)
        self.refuses("older than")

    def test_a_build_with_ffmpeg_never_goes_out(self):
        self.pack(["CartShelf/CartShelf.exe", "CartShelf/ffmpeg/ffmpeg.exe"])
        self.age(self.zip, 100)
        self.refuses("ffmpeg folder")

    def test_a_zip_that_fails_the_scan(self):
        self.scan.return_value = False
        self.refuses("failed its scan")

    def test_a_copy_that_breaks_leaves_nothing(self):
        self.stale()
        with mock.patch.object(release_files.shutil, "copyfile", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.write()
        self.assertEqual([n for n in self.left() if not n.endswith(".part")], [])

    def test_the_command_looks_for_this_version(self):
        with mock.patch.object(release_files, "write", return_value={}) as write:
            self.assertEqual(release_files.main(), 0)
        zip_path, setup, out, handheld = write.call_args[0]
        self.assertEqual(handheld, release_files.make_pc.DIST / "cartshelf.zip")
        self.assertEqual(zip_path, release_files.make_pc.ZIP)
        self.assertEqual(setup.name, f"CartShelf-PC-Setup-{release_files.version()}.exe")
        self.assertEqual((setup.parent.name, out.name), ("installer", "release"))


    # -- the handheld's zip (CartShelf's own update downloads it; 2026-12-01) --
    def handheld(self, version):
        h = self.zip.parent / "cartshelf.zip"
        with zipfile.ZipFile(h, "w") as z:
            z.writestr("cartshelf/app/cartshelf/__init__.py", f'__version__ = "{version}"' + chr(10))
        return h

    def test_six_files_with_the_handheld_zip(self):
        h = self.handheld("9.9.9")
        with mock.patch.object(release_files, "version", return_value="9.9.9"):
            sums = release_files.write(self.zip, self.setup, self.out, h)
        self.assertEqual(self.left(), sorted(FOUR + ["cartshelf.zip", "cartshelf.zip.sha256"]))
        digest = hashlib.sha256(h.read_bytes()).hexdigest()
        self.assertEqual(sums["cartshelf.zip"], digest)
        self.assertEqual((self.out / "cartshelf.zip.sha256").read_bytes(), (f"{digest}  cartshelf.zip" + chr(10)).encode())

    def test_a_handheld_zip_of_another_version_or_none(self):
        for h in (self.handheld("1.0.0"), self.zip.parent / "missing.zip"):
            with self.subTest(h=h.name):
                self.stale()
                with mock.patch.object(release_files, "version", return_value="9.9.9"):
                    with self.assertRaises(release_files.Refused):
                        release_files.write(self.zip, self.setup, self.out, h)
                self.assertEqual(self.left(), [])

    def test_a_test_build_is_refused(self):
        h = self.handheld("9.9.9")
        with zipfile.ZipFile(h, "a") as z:
            z.writestr("cartshelf/app/cartshelf/test_build.txt", "rc2\n")
        self.assertTrue(release_files.is_test_build(h))
        with mock.patch.object(release_files, "version", return_value="9.9.9"), \
                self.assertRaisesRegex(release_files.Refused, "test build"):
            release_files.write(self.zip, self.setup, self.out, h)

    def test_the_handheld_asset_is_what_the_update_downloads(self):
        sys.path.insert(0, str(ROOT))
        from cartshelf import self_update
        self.assertEqual(release_files.HANDHELD_NAME, self_update.ASSET)


if __name__ == "__main__":
    unittest.main()
