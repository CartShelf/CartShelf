"""Licence pass for the public 0.9 beta (2026-11-25): CartShelf is GPL-3.0-or-later, and each Windows build carries the texts
CREDITS.md promises. Nothing is built here: the copying is tried on a scratch folder with stand-in source files."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import licence_texts  # noqa: E402

GPL3_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"   # gnu.org's gpl-3.0.txt


def text(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


class OwnLicenceTests(unittest.TestCase):
    def test_license_is_the_gpl_3_word_for_word(self):
        self.assertEqual(hashlib.sha256(text(ROOT / "LICENSE")).hexdigest(), GPL3_SHA256)

    def test_credits_says_gpl_3_and_no_longer_all_rights_reserved(self):
        credits = (ROOT / "CREDITS.md").read_text(encoding="utf-8")
        self.assertIn("either version 3 of the License, or (at your option)\nany later version (GPL-3.0-or-later)", credits.replace("\r\n", "\n"))
        self.assertNotIn("all rights reserved", credits)

    def test_credits_names_every_part_a_windows_build_carries(self):
        credits = (ROOT / "CREDITS.md").read_text(encoding="utf-8")
        for part in ("Python 3.11", "OpenSSL", "PyInstaller", "pygame-ce", "SDL2", "libjpeg", "FreeType",
                     "freesansbold.ttf", "FFmpeg", "Tcl/Tk", "VCRUNTIME140.dll", "multimedia_keys.conf", "ES-DE",
                     "Wikidata", "Texts not included yet"):
            self.assertIn(part, credits)

    def test_the_handheld_zip_carries_license(self):
        import make_port
        self.assertIn("LICENSE", make_port.APP_ITEMS)


class CopyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        (self.t / "py").mkdir()
        (self.t / "py" / "LICENSE.txt").write_text("PSF and friends", encoding="utf-8")
        (self.t / "COPYING.txt").write_text("GPL-2.0 + bootloader exception", encoding="utf-8")
        self.out = self.t / "build"
        self.out.mkdir()

    def test_a_build_gets_license_and_the_licenses_folder(self):
        written = licence_texts.add(self.out, Path("python.exe"), base=self.t / "py", copying=self.t / "COPYING.txt",
                                    pygame={"pygame-ce-LGPL-2.1.txt": b"LGPL"}, extra={"LICENSE.wavpack.txt": b"BSD"})
        self.assertEqual(sorted(p.relative_to(self.out).as_posix() for p in written),
                         ["LICENSE.txt", "licenses/LICENSE.wavpack.txt", "licenses/PyInstaller-COPYING.txt",
                          "licenses/Python-LICENSE.txt", "licenses/pygame-ce/pygame-ce-LGPL-2.1.txt"])
        self.assertEqual(text(self.out / "LICENSE.txt"), text(ROOT / "LICENSE"))
        self.assertEqual((self.out / "licenses" / "Python-LICENSE.txt").read_text(encoding="utf-8"), "PSF and friends")

    def fake_sdist(self, names):
        import io
        import tarfile
        p = self.t / "pygame_ce-2.5.8.tar.gz"
        with tarfile.open(p, "w:gz") as t:
            for n in names:
                data = f"text of {n}".encode()
                info = tarfile.TarInfo("pygame_ce-2.5.8/" + n)
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
        return p

    def test_pygame_texts_come_from_the_source_archive(self):
        got = licence_texts.pygame_texts(self.fake_sdist(list(licence_texts.PYGAME_TEXTS)), sha256=None)
        self.assertEqual(sorted(got), sorted(licence_texts.PYGAME_TEXTS.values()))
        self.assertEqual(got["LICENSE.sdl2.txt"], b"text of docs/licenses/LICENSE.sdl2.txt")

    def test_pygame_archive_missing_text_other_hash_or_none_stops(self):
        some = self.fake_sdist(["docs/LGPL.txt"])
        for sdist, sha in ((some, None), (some, licence_texts.PYGAME_SDIST_SHA256), (self.t / "none.tar.gz", None)):
            with self.assertRaises(SystemExit):
                licence_texts.pygame_texts(sdist, sha256=sha)

    def test_extra_texts_need_every_one_with_its_hash(self):
        for name in licence_texts.EXTRA_TEXTS:
            (self.t / name).write_bytes(b"x")
        self.assertEqual(sorted(licence_texts.extra_texts(self.t, check=False)), sorted(licence_texts.EXTRA_TEXTS))
        with self.assertRaises(SystemExit):
            licence_texts.extra_texts(self.t)                              # other hashes
        (self.t / "LICENSE.wavpack.txt").unlink()
        with self.assertRaises(SystemExit):
            licence_texts.extra_texts(self.t, check=False)                 # one missing

    def test_the_real_extra_texts_when_they_are_here(self):
        if not licence_texts.EXTRA_DIR.is_dir():
            self.skipTest("no licence-texts folder on this PC")
        self.assertEqual(len(licence_texts.extra_texts()), 3)

    def test_the_real_pygame_archive_when_it_is_here(self):
        if not licence_texts.PYGAME_SDIST.is_file():
            self.skipTest("no pygame-ce source archive on this PC")
        self.assertEqual(len(licence_texts.pygame_texts()), len(licence_texts.PYGAME_TEXTS))

    def test_a_missing_text_stops_the_build_and_writes_nothing(self):
        for base, copying in ((self.t / "nowhere", self.t / "COPYING.txt"), (self.t / "py", None)):
            with mock.patch.object(licence_texts, "pyinstaller_copying", return_value=None):
                with self.assertRaises(SystemExit):
                    licence_texts.add(self.out, Path("python.exe"), base=base, copying=copying, pygame={}, extra={})
            self.assertEqual(list(self.out.iterdir()), [])

    def test_both_windows_builds_call_it(self):
        for name in ("make_pc.py", "make_scrape_helper.py"):
            src = (ROOT / "tools" / name).read_text(encoding="utf-8")
            self.assertIn("licence_texts.add(", src, name)
            self.assertIn("LICENSE.txt", src, name)                 # the README points at it

    def test_the_real_build_python_has_both_texts(self):
        """On this PC's build Python (dist/demo-build/venv-3.11.9), when it is there: the lookups find real files."""
        py = ROOT / "dist" / "demo-build" / "venv-3.11.9" / "Scripts" / "python.exe"
        if not py.is_file():
            self.skipTest("no build venv on this PC")
        self.assertTrue((licence_texts.python_base(py) / "LICENSE.txt").is_file())
        copying = licence_texts.pyinstaller_copying(py)
        self.assertTrue(copying and copying.is_file())
        self.assertIn("bootloader", copying.read_text(encoding="utf-8", errors="replace").lower())


if __name__ == "__main__":
    unittest.main()
