"""tools/make_pc.py never touches the current build while its CartShelf.exe runs, and swaps a finished
build in whole or not at all (2026-11-22, after a build removed files from under a running copy)."""
import hashlib
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import make_pc  # noqa: E402


def make_build(folder: Path, marker: str) -> None:
    (folder / "_internal").mkdir(parents=True)
    (folder / "CartShelf.exe").write_text(marker, encoding="utf-8")
    (folder / "_internal" / "lib.pyd").write_text(marker, encoding="utf-8")
    (folder / "README.txt").write_text(marker, encoding="utf-8")


class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        self.out, self.new = d / "CartShelf-PC", d / "CartShelf-PC.new"
        self.zip, self.new_zip = d / "CartShelf-PC.zip", d / "CartShelf-PC.zip.new"
        make_build(self.out, "old")
        make_build(self.new, "new")
        self.zip.write_text("old zip", encoding="utf-8")
        self.new_zip.write_text("new zip", encoding="utf-8")

    def swap(self):
        make_pc.swap(self.new, self.new_zip, self.out, self.zip)

    def marker(self):
        return (self.out / "CartShelf.exe").read_text(encoding="utf-8")

    def test_exe_running_reads_the_write_lock(self):
        self.assertFalse(make_pc.exe_running(self.out / "CartShelf.exe"))
        self.assertFalse(make_pc.exe_running(self.out / "missing.exe"))
        with mock.patch("builtins.open", side_effect=PermissionError(13, "in use")):
            self.assertTrue(make_pc.exe_running(self.out / "CartShelf.exe"))

    def test_every_file_beside_the_code_is_packed(self):
        """PyInstaller takes the .py files by itself; whats_new.json was left out until 2026-12-23."""
        with mock.patch.object(make_pc.demo, "run") as run, mock.patch.object(make_pc.demo, "version_info", return_value=[]), \
                mock.patch.object(make_pc, "BUILD", self.out.parent / "build"):
            make_pc.freeze(Path("python"))
        packed = [str(a) for a in run.call_args[0][0]]
        folder = make_pc.ROOT / "cartshelf"
        for f in folder.rglob("*"):
            if f.is_file() and f.suffix not in (".py", ".pyc", ".key") and "android" not in f.parts:
                self.assertIn(f"{f}{make_pc.os.pathsep}{f.parent.relative_to(make_pc.ROOT).as_posix()}", packed)

    def test_swap_replaces_whole(self):
        self.swap()
        self.assertEqual(self.marker(), "new")
        self.assertEqual((self.out / "_internal" / "lib.pyd").read_text(encoding="utf-8"), "new")
        self.assertEqual(self.zip.read_text(encoding="utf-8"), "new zip")
        self.assertFalse(self.new.exists())
        self.assertFalse(self.out.with_name(self.out.name + ".old").exists())

    def test_running_build_is_left_exactly_as_it_was(self):
        with mock.patch.object(make_pc, "exe_running", return_value=True):
            with self.assertRaises(make_pc.Busy):
                self.swap()
        self.assertEqual(self.marker(), "old")
        self.assertEqual(sorted(p.name for p in self.out.rglob("*")), ["CartShelf.exe", "README.txt", "_internal",
                                                                      "lib.pyd"])
        self.assertTrue(self.new.exists())   # the new build waits
        self.assertEqual(self.zip.read_text(encoding="utf-8"), "old zip")

    def test_folder_in_use_cannot_be_renamed_so_nothing_changes(self):
        real = Path.rename

        def rename(path, target):
            if path == self.out:
                raise PermissionError(5, "Access is denied")
            return real(path, target)
        with mock.patch.object(Path, "rename", rename):
            with self.assertRaises(make_pc.Busy):
                self.swap()
        self.assertEqual(self.marker(), "old")
        self.assertEqual(self.zip.read_text(encoding="utf-8"), "old zip")

    def test_failed_move_puts_the_current_build_back(self):
        real = Path.rename

        def rename(path, target):
            if path == self.new:
                raise OSError("disk full")
            return real(path, target)
        with mock.patch.object(Path, "rename", rename):
            with self.assertRaises(OSError):
                self.swap()
        self.assertEqual(self.marker(), "old")

    def test_main_refuses_before_building(self):
        with mock.patch.object(make_pc, "exe_running", return_value=True), \
                mock.patch.object(make_pc.demo, "venv_python") as venv, \
                mock.patch.object(sys, "argv", ["make_pc.py"]):
            self.assertEqual(make_pc.main(), make_pc.BUSY)
        venv.assert_not_called()


class ExcludeTests(unittest.TestCase):
    def frozen(self) -> list:
        built = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(make_pc.demo, "run", lambda cmd, cwd=None: built.append([str(x) for x in cmd])), \
                mock.patch.object(make_pc, "BUILD", Path(tmp.name) / "build"):
            make_pc.freeze(Path("python"))
        return built[0]

    def test_the_exe_says_what_it_is_and_is_not_packed(self):
        from cartshelf import __version__
        cmd = self.frozen()
        self.assertIn("--noupx", cmd)
        text = Path(cmd[cmd.index("--version-file") + 1]).read_text(encoding="utf-8")
        for words in ("'CartShelf game shelf'", f"'{__version__}'", "'CartShelf.exe'", "filevers=("):
            self.assertIn(words, text)
        nums = tuple(int(x) for x in re.search(r"filevers=\(([\d, ]+)\)", text).group(1).split(","))
        self.assertEqual((len(nums), ".".join(map(str, nums[:3]))), (4, __version__))
        compile(text, "version", "eval")                                # (PyInstaller evaluates it)

    def test_the_helper_s_too(self):
        text = (make_pc.ROOT / "tools" / "make_scrape_helper.py").read_text(encoding="utf-8")
        self.assertIn('"--noupx"', text)
        self.assertIn("demo.version_info(", text)

    def test_a_version_with_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = make_pc.demo.version_info(Path(tmp) / "v", "X", "x", "1.0rc2")
            self.assertIn("filevers=(1, 0, 2, 0)", Path(args[1]).read_text(encoding="utf-8"))

    def test_android_package_never_frozen_into_the_pc_exe(self):
        cmd = self.frozen()
        self.assertIn("cartshelf.android", [cmd[i + 1] for i, x in enumerate(cmd) if x == "--exclude-module"])


class FfmpegBundleTests(unittest.TestCase):
    """The PC build carries the LGPL shared ffmpeg unchanged (Steam trailers), never a GPL build."""

    def fake_dl(self, root: Path, build: str) -> Path:
        b = root / build / "bin"
        b.mkdir(parents=True)
        for name in ("ffmpeg.exe", "ffplay.exe", "ffprobe.exe", "avcodec-63.dll", "avformat-63.dll",
                     "avutil-61.dll", "swscale-10.dll"):
            (b / name).write_bytes(b"x")
        (b / "ffmpeg.exe").write_bytes(b"\x00FFmpeg version n9.0.2-61-gd59078794d-20261121\x00Copyright")
        (root / build / "LICENSE.txt").write_text("GNU LESSER GENERAL PUBLIC LICENSE", encoding="utf-8")
        return root

    def test_copies_ffmpeg_dlls_licence_and_source_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            dl = self.fake_dl(Path(tmp, "dl"), "ffmpeg-n9.0-latest-win64-lgpl-shared-9.0")
            out = Path(tmp, "out")
            out.mkdir()
            make_pc.add_ffmpeg(out, make_pc.ffmpeg_build(dl))
            names = sorted(f.name for f in (out / "ffmpeg").iterdir())
            self.assertEqual(names, ["GPL-3.0.txt", "LICENSE.txt", "SOURCE.txt", "avcodec-63.dll", "avformat-63.dll",
                                     "avutil-61.dll", "ffmpeg.exe", "swscale-10.dll"])   # no ffplay / ffprobe
            src = (out / "ffmpeg" / "SOURCE.txt").read_text(encoding="utf-8")
            self.assertIn("https://github.com/FFmpeg/FFmpeg/tree/d59078794d", src)
            self.assertIn("FFmpeg n9.0.2-61-gd59078794d, unchanged: BtbN's win64 LGPL shared build of 2026-11-21", src)
            self.assertIn("(LICENSE.txt)", src)
            self.assertNotIn("{", src)
            gpl = (out / "ffmpeg" / "GPL-3.0.txt").read_bytes()
            self.assertEqual(hashlib.sha256(gpl.replace(b"\r\n", b"\n")).hexdigest(),          # the text as gnu.org has it
                             "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986")
            self.assertEqual(gpl.count(b"\n"), gpl.count(b"\r\n"))

    def test_the_licence_under_another_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            dl = self.fake_dl(Path(tmp, "dl"), "ffmpeg-n9.0-latest-win64-lgpl-shared-9.0")
            out = Path(tmp, "out")
            out.mkdir()
            make_pc.demo.ffmpeg_texts(out, make_pc.ffmpeg_build(dl), "FFMPEG-LICENSE.txt")
            self.assertEqual(sorted(f.name for f in out.iterdir()), ["FFMPEG-LICENSE.txt", "GPL-3.0.txt", "SOURCE.txt"])
            self.assertIn("(FFMPEG-LICENSE.txt)", (out / "SOURCE.txt").read_text(encoding="utf-8"))

    def test_a_build_on_a_release_s_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ffmpeg.exe").write_bytes(b"\x00n9.0.2-20261130\x00")
            self.assertEqual(make_pc.demo.ffmpeg_version(Path(tmp)), ("n9.0.2", "n9.0.2", "2026-11-30"))

    def test_without_a_version_or_a_licence_nothing_is_built(self):
        for odd in (lambda b: (b / "ffmpeg.exe").write_bytes(b"x"), lambda b: (b.parent / "LICENSE.txt").unlink()):
            with tempfile.TemporaryDirectory() as tmp:
                dl = self.fake_dl(Path(tmp, "dl"), "ffmpeg-n9.0-latest-win64-lgpl-shared-9.0")
                b = make_pc.ffmpeg_build(dl)
                odd(b)
                out = Path(tmp, "out")
                out.mkdir()
                with self.assertRaises((SystemExit, OSError)):
                    make_pc.add_ffmpeg(out, b)

    def test_the_other_builders_lay_the_same_texts_beside_it(self):
        for name in ("make_windows_demo.py", "make_scrape_helper.py"):
            text = (Path(make_pc.__file__).parent / name).read_text(encoding="utf-8")
            self.assertIn("ffmpeg_texts(dest, ", text.replace("def ffmpeg_texts(dest: ", ""), name)

    def test_refuses_a_gpl_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            dl = self.fake_dl(Path(tmp, "dl"), "ffmpeg-n9.0-latest-win64-gpl-shared-9.0")
            with self.assertRaises(SystemExit):
                make_pc.ffmpeg_build(dl)

    def test_no_download_folder_means_no_ffmpeg(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(make_pc.ffmpeg_build(Path(tmp)))
            out = Path(tmp, "out")
            out.mkdir()
            make_pc.add_ffmpeg(out, None)
            self.assertFalse((out / "ffmpeg").exists())


if __name__ == "__main__":
    unittest.main()
