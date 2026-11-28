"""UI's review of stage 2 (2026-11-25): links, junctions, hidden files and cloud-only (OneDrive online-only) files in the ROM folders are neither gone into
nor opened; a time cap; one odd file doesn't cost the others; a ZIP's list is read only as far as needed. Made-up files in a temporary folder; a real
junction and a real OFFLINE attribute where Windows allows it, the cloud's RECALL_* attributes faked (they can't be set by hand)."""
import builtins
import ctypes
import io
import os
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf.pc import disc_look, rom_places as rp  # noqa: E402
from tests import test_pc_not_sure  # noqa: E402

Base = test_pc_not_sure.Sorted.__mro__[1]
GC = b"GALE01" + bytes(0x16) + bytes.fromhex("c2339f3d") + bytes(0x40)
NES = b"NES\x1a" + bytes(32)
RECALL_ON_DATA_ACCESS, RECALL_ON_OPEN, OFFLINE, HIDDEN = 0x400000, 0x40000, 0x1000, 0x2


class Away(Base):
    def setUp(self):
        super().setUp()
        self.opened = []
        real = builtins.open

        def watch(f, *a, **k):
            self.opened.append(Path(f).name if isinstance(f, (str, os.PathLike)) else f)
            return real(f, *a, **k)
        p = mock.patch("builtins.open", watch)
        p.start()
        self.addCleanup(p.stop)

    def fake(self, *names, attr=RECALL_ON_DATA_ACCESS):
        """These files look as Windows shows an online-only OneDrive file."""
        real = rp._attributes
        return mock.patch.object(rp, "_attributes", lambda p: attr if Path(p).name in names else real(p))

    def test_cloud_only_files_are_not_opened(self):
        self.put("roms/stuff/Amber.iso", GC)
        self.put("roms/stuff/Birch.bin", NES)
        self.put("roms/stuff/Cloud.iso", GC)
        self.put("roms/stuff/Cloud2.zip", b"PK")
        self.put("roms/GameCube ISOs/Dew.iso", GC)                                  # a named folder: its files found by name, then looked at
        self.put("roms/GameCube ISOs/Ember.iso", GC)
        for attr in (RECALL_ON_DATA_ACCESS, RECALL_ON_OPEN, OFFLINE, HIDDEN, 0x400):
            self.opened.clear()
            with self.fake("Cloud.iso", "Cloud2.zip", "Ember.iso", attr=attr):
                got = self.found()
            self.assertEqual(got, {"gc": ["Amber.iso", "Dew.iso"], "nes": ["Birch.bin"]}, hex(attr))
            self.assertFalse({"Cloud.iso", "Cloud2.zip", "Ember.iso"} & set(self.opened), (hex(attr), self.opened))
            self.assertEqual(rp.SEEN["away"], 3)
            self.assertEqual(rp.SEEN["unsure"], [])
        self.assertIn("Amber.iso", self.opened)                                     # (the others are read: the watch works)

    def test_a_cloud_only_folder_is_not_gone_into(self):
        self.put("roms/OneDrive stuff/GameCube/Fig.iso", GC)
        self.put("roms/OneDrive stuff/Gale.iso", GC)
        with self.fake("OneDrive stuff", attr=RECALL_ON_OPEN | 0x10):
            self.assertEqual(self.found(), {})
        self.assertNotIn("Fig.iso", self.opened)
        self.assertNotIn("Gale.iso", self.opened)

    def test_a_named_folder_s_file_below_a_link(self):
        """library's own walk goes into a folder below; rom_places doesn't take what lies below a link or cloud folder."""
        self.put("roms/GameCube ISOs/deep/Hazel.iso", GC)
        self.put("roms/GameCube ISOs/Ivy.iso", GC)
        with self.fake("deep", attr=0x400 | 0x10):
            got = self.found()
        self.assertNotIn("Hazel.iso", got.get("gc", []))
        self.assertNotIn("Hazel.iso", self.opened)
        self.assertIn("Ivy.iso", got["gc"])

    @unittest.skipUnless(sys.platform == "win32", "a junction: Windows")
    def test_a_real_junction(self):
        import _winapi
        target = self.base / "elsewhere"
        self.put("elsewhere/GameCube ISOs/Juniper.iso", GC)
        self.put("elsewhere/Kelp.iso", GC)
        self.put("roms/stuff/Larch.iso", GC)
        (self.base / "roms").mkdir(exist_ok=True)
        _winapi.CreateJunction(str(target), str(self.base / "roms" / "linked"))
        self.assertTrue(rp._left(self.base / "roms" / "linked"))
        self.assertEqual(self.found(), {"gc": ["Larch.iso"]})
        self.assertFalse({"Juniper.iso", "Kelp.iso"} & set(self.opened))
        rp.set_folders(self.cfg, [self.base / "more"])
        self.put("more/x.txt")
        _winapi.CreateJunction(str(target), str(self.base / "more" / "GameCube"))
        self.assertEqual(self.found(), {"gc": ["Larch.iso"]})

    @unittest.skipUnless(sys.platform == "win32", "file attributes: Windows")
    def test_a_real_offline_file(self):
        p = self.put("roms/stuff/Moss.iso", GC)
        self.put("roms/stuff/Nettle.iso", GC)
        set_attr = ctypes.windll.kernel32.SetFileAttributesW
        if not set_attr(str(p), OFFLINE):
            self.skipTest("this drive doesn't keep OFFLINE")
        self.addCleanup(set_attr, str(p), 0x80)
        self.assertEqual(self.found(), {"gc": ["Nettle.iso"]})
        self.assertNotIn("Moss.iso", self.opened)
        self.assertEqual(rp.SEEN["away"], 1)

    def test_not_opened_is_said_on_the_page(self):
        rp.SEEN.update(away=4, late=True)
        self.addCleanup(rp.SEEN.update, {"away": 0, "late": False})
        app = mock.Mock()
        app.cfg = self.cfg
        labels = [i.label for i in rp.page(app).items]
        self.assertIn("Not opened", labels)
        self.assertIn("Still to look at", labels)


class Bounded(Base):
    def test_a_time_cap(self):
        for k in range(5):
            self.put(f"roms/stuff{k}/G{k}.iso", GC)
        ticks = iter([0] + [1] * 4 + [rp.MOST_S + 1] * 100)
        got = rp.games(self.cfg, clock=lambda: next(ticks))
        self.assertTrue(rp.SEEN["late"])
        self.assertEqual(len(got["gc"]), 3)        # the ROM folder's own top (looked at since 2026-11-28) and three folders in time, then no more
        rp.games(self.cfg)
        self.assertFalse(rp.SEEN["late"])

    def test_one_odd_file_costs_only_itself(self):
        self.put("roms/stuff/Olive.iso", GC)
        self.put("roms/stuff/Pine.iso", GC)
        self.put("roms/GameCube ISOs/Quince.iso", GC)
        self.put("roms/GameCube ISOs/Rowan.iso", GC)
        real = rp.what_disc

        def odd(p):
            if Path(p).name in ("Olive.iso", "Quince.iso"):
                raise RuntimeError("odd")
            return real(p)
        with mock.patch.object(rp, "what_disc", odd), self.assertLogs("cartshelf.pc.rom_places", "ERROR"):
            self.assertEqual(self.found(), {"gc": ["Pine.iso", "Rowan.iso"]})


class ZipList(unittest.TestCase):
    def make(self, names, zip64=False) -> Path:
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / "a.zip"
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for n in names:
                z.writestr(n, b"")
        p.write_bytes(b.getvalue())
        return p

    def test_names(self):
        p = self.make(["a.nes", "dir/", "dir/b.sfc", "Spiele Ü.gba"])
        self.assertEqual(disc_look.zip_names(p), ["a.nes", "dir/b.sfc", "Spiele Ü.gba"])
        self.assertEqual(disc_look.zip_names(p, most=1), ["a.nes"])
        data = p.read_bytes()
        p.write_bytes(data[:-10])
        self.assertEqual(disc_look.zip_names(p), [])
        p.write_bytes(b"PK\x05\x06" + bytes(18))
        self.assertEqual(disc_look.zip_names(p), [])

    def test_a_comment_after_the_end(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("c.n64", b"")
            z.comment = b"made up"
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.zip"
            p.write_bytes(b.getvalue())
            self.assertEqual(disc_look.zip_names(p), ["c.n64"])

    def test_only_as_far_as_needed_and_zip64(self):
        p = self.make([f"{i}.nes" for i in range(70000)])                           # > 65535 entries: a ZIP64 end record
        self.assertEqual(p.read_bytes()[-22 - 20:-22][:4], b"PK\x06\x07")
        reads = []
        real = builtins.open

        class Count:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()

            def read(self, n=-1):
                reads.append(n)
                return self.f.read(n)

            def __getattr__(self, name):
                return getattr(self.f, name)
        with mock.patch("builtins.open", lambda f, *a, **k: Count(real(f, *a, **k))):
            got = disc_look.zip_names(p)
        self.assertEqual(got, [f"{i}.nes" for i in range(2000)])
        self.assertLess(sum(reads), 0x20000 + 2000 * 60)
        data = bytearray(p.read_bytes())
        data[-22 + 16:-22 + 20] = bytes.fromhex("ffffffff")                                       # the old end record says "see the ZIP64 one" (as big ZIPs do)
        p.write_bytes(bytes(data))
        self.assertEqual(disc_look.zip_names(p, most=3), ["0.nes", "1.nes", "2.nes"])

    def test_extra_fields_and_notes(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for n in ("a.nes", "b.sfc"):
                i = zipfile.ZipInfo(n)
                i.extra = bytes.fromhex("99990400") + b"abcd"
                i.comment = b"a note"
                z.writestr(i, b"")
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "e.zip"
            p.write_bytes(b.getvalue())
            self.assertEqual(disc_look.zip_names(p), ["a.nes", "b.sfc"])


del Base


if __name__ == "__main__":
    unittest.main()
