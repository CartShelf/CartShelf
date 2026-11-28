"""The library's own walk of the ROM folder (manager, 2026-11-25): links and junctions are followed on purpose
(roms/gc -> another drive), a loop is walked once, a file only in the cloud is listed but never read, and an odd entry
costs only itself. Real junctions and a real OFFLINE attribute, on temporary folders only (Windows)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import library
from cartshelf.systems import BY_ID

WIN = sys.platform == "win32"


def junction(link: Path, target: Path) -> None:
    import _winapi
    _winapi.CreateJunction(str(target), str(link))


def set_offline(p: Path, on: bool) -> None:
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.SetFileAttributesW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
    attrs = 0x1000 if on else 0x80                       # FILE_ATTRIBUTE_OFFLINE / NORMAL
    if not k.SetFileAttributesW(str(p), attrs):
        raise OSError(ctypes.get_last_error(), "SetFileAttributesW")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.roms = self.base / "roms"
        self.roms.mkdir()

    def walk(self, folder, recursive=True):
        return sorted(os.path.normcase(str(p)) for p in library._walk(folder, recursive))


@unittest.skipUnless(WIN, "junctions and file attributes: Windows")
class Links(Base):
    def test_a_junction_to_another_folder_is_followed(self):
        elsewhere = self.base / "D_Games" / "SNES"
        elsewhere.mkdir(parents=True)
        (elsewhere / "Alpha.sfc").write_bytes(b"x")
        junction(self.roms / "snes", elsewhere)
        self.addCleanup(os.rmdir, self.roms / "snes")
        games = library.scan_system(BY_ID["snes"], self.roms, self.base / "labels")
        self.assertEqual([g.title for g in games], ["Alpha"])

    def test_a_loop_is_walked_once(self):
        snes = self.roms / "snes"
        (snes / "sub").mkdir(parents=True)
        (snes / "Alpha.sfc").write_bytes(b"x")
        (snes / "sub" / "Bravo.sfc").write_bytes(b"x")
        junction(snes / "sub" / "back", snes)               # sub/back -> snes: a loop
        self.addCleanup(os.rmdir, snes / "sub" / "back")
        junction(snes / "again", snes / "sub")               # a second way into sub
        self.addCleanup(os.rmdir, snes / "again")
        got = self.walk(snes)
        self.assertEqual(len(got), 2, got)                   # each file once, however many ways lead to it
        games = library.scan_system(BY_ID["snes"], self.roms, self.base / "labels")
        self.assertEqual(sorted(g.title for g in games), ["Alpha", "Bravo"])

    def test_a_cloud_only_playlist_and_gamelist_are_listed_never_read(self):
        psx = self.roms / "psx"
        psx.mkdir()
        for n in ("Game (Disc 1).chd", "Game (Disc 2).chd"):
            (psx / n).write_bytes(b"x")
        m3u = psx / "Game.m3u"
        m3u.write_text("Game (Disc 1).chd\nGame (Disc 2).chd\n", encoding="utf-8")
        gl = psx / "gamelist.xml"
        gl.write_text("<gameList><game><path>./Game.m3u</path><name>Named Here</name></game></gameList>", encoding="utf-8")
        before = sorted(g.title for g in library.scan_system(BY_ID["psx"], self.roms, self.base / "labels"))
        self.assertEqual(before, ["Named Here"])                                   # (read while it is on the disk)
        for f in (m3u, gl):
            set_offline(f, True)
            self.addCleanup(set_offline, f, False)
        self.assertTrue(library.cloud_only(m3u))
        opened = []
        real_open = open

        def watch(file, *a, **k):
            if os.path.normcase(str(file)) in {os.path.normcase(str(m3u)), os.path.normcase(str(gl))}:
                opened.append(file)
            return real_open(file, *a, **k)
        with mock.patch("builtins.open", watch), mock.patch("io.open", watch):
            games = library.scan_system(BY_ID["psx"], self.roms, self.base / "labels")
        self.assertEqual(opened, [])
        self.assertIn(os.path.normcase(str(m3u)), {os.path.normcase(str(g.path)) for g in games})   # its name is still listed

    def test_an_odd_entry_costs_only_itself(self):
        snes = self.roms / "snes"
        snes.mkdir()
        (snes / "Alpha.sfc").write_bytes(b"x")
        (snes / "Bravo.sfc").write_bytes(b"x")
        real = os.path.realpath

        def odd(p, *a, **k):
            if str(p).endswith("broken"):
                raise OSError("odd")
            return real(p, *a, **k)
        (snes / "broken").mkdir()
        (snes / "broken" / "Lost.sfc").write_bytes(b"x")
        with mock.patch.object(os.path, "realpath", odd):
            got = [Path(p).name for p in self.walk(snes)]
        self.assertEqual(sorted(got), ["alpha.sfc", "bravo.sfc", "lost.sfc"])  # (no real path: walked as before)


class Anywhere(Base):
    def test_cloud_only_is_false_for_a_plain_file_and_a_missing_one(self):
        f = self.roms / "a.sfc"
        f.write_bytes(b"x")
        self.assertFalse(library.cloud_only(f))
        self.assertFalse(library.cloud_only(self.roms / "nothing.sfc"))

    def test_the_walk_is_as_before_without_links(self):
        (self.roms / "snes" / "a" / "b" / "c").mkdir(parents=True)
        for rel in ("x.sfc", "a/y.sfc", "a/b/z.sfc", "a/b/c/deep.sfc"):
            (self.roms / "snes" / rel).write_bytes(b"x")
        got = [Path(p).name for p in self.walk(self.roms / "snes")]
        self.assertEqual(sorted(got), ["x.sfc", "y.sfc", "z.sfc"])               # MAX_DEPTH = 2, as ever
        self.assertEqual(sorted(Path(p).name for p in self.walk(self.roms / "snes", recursive=False)), ["x.sfc"])


if __name__ == "__main__":
    unittest.main()
