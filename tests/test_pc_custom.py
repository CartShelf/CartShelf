"""The user's own shelves and programs on the PC build (pc/custom.py, 2026-11-22). Made-up files only;
nothing is started."""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import launcher, systems  # noqa: E402
from cartshelf.pc import custom  # noqa: E402


class DataTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.data = self.base / "data"
        self.prog = self.base / "Programs" / "Photo Editor.exe"
        self.prog.parent.mkdir(parents=True)
        self.prog.write_bytes(b"MZ")
        # never read real program icons in these tests
        p = mock.patch.object(custom, "program_icon", lambda path: None)
        p.start()
        self.addCleanup(p.stop)

    def test_shelves_and_programs_round_trip(self):
        sid = custom.add_shelf(self.data, "  Apps ")
        self.assertEqual(sid, "user-u1")
        key = custom.add_program(self.data, sid, f'"{self.prog}"')
        self.assertEqual(key, "user-u1:p1")
        g = custom.games(self.data)[sid][0]
        self.assertEqual((g.title, g.uri, g.system.name, g.system.media), ("Photo Editor", str(self.prog), "Apps", "plain"))
        custom.rename_program(self.data, key, "Photoshop")
        custom.rename_shelf(self.data, sid, "Creative")
        g = custom.games(self.data)[sid][0]
        self.assertEqual((g.title, g.system.name), ("Photoshop", "Creative"))
        custom.remove_program(self.data, key)
        self.assertEqual(custom.games(self.data)[sid], [])
        self.assertTrue(self.prog.is_file())          # the program itself is never touched
        custom.remove_shelf(self.data, sid)
        self.assertEqual(custom.systems(self.data), ())

    def test_ids_stay_unique(self):
        a = custom.add_shelf(self.data, "A")
        custom.add_shelf(self.data, "B")
        custom.remove_shelf(self.data, a)
        self.assertEqual(custom.add_shelf(self.data, "C"), "user-u1")   # a free id is reused
        self.assertEqual(sorted(s.id for s in custom.systems(self.data)), ["user-u1", "user-u2"])

    def test_bad_programs_refused(self):
        sid = custom.add_shelf(self.data, "Apps")
        notes = self.base / "notes.txt"
        notes.write_text("x", encoding="utf-8")
        with self.assertRaises(ValueError):
            custom.add_program(self.data, sid, notes)                     # not a program
        with self.assertRaises(ValueError):
            custom.add_program(self.data, sid, self.base / "gone.exe")    # not there
        with self.assertRaises(ValueError):
            custom.add_shelf(self.data, "   ")

    def test_damaged_file_is_never_overwritten(self):
        custom.path_for(self.data).parent.mkdir(parents=True, exist_ok=True)
        custom.path_for(self.data).write_text("{oops", encoding="utf-8")
        self.assertEqual(custom.systems(self.data), ())
        with self.assertRaises(ValueError):
            custom.add_shelf(self.data, "Apps")
        self.assertEqual(custom.path_for(self.data).read_text(encoding="utf-8"), "{oops")

    def test_missing_program_is_a_message(self):
        sid = custom.add_shelf(self.data, "Apps")
        custom.add_program(self.data, sid, self.prog)
        g = custom.games(self.data)[sid][0]
        self.assertEqual(launcher.plan(None, g), [launcher.OPEN_URI, str(self.prog)])
        self.prog.unlink()
        cmd = launcher.plan(None, g)
        self.assertEqual(cmd[0], launcher.NO_EMULATOR)
        self.assertIn("program not found", cmd[1])

    def test_store_links_are_not_file_paths(self):
        for uri in ("steam://rungameid/70", "com.epicgames.launcher://apps/x?action=launch",
                    r"shell:AppsFolder\x!Minecraft"):
            self.assertFalse(launcher._is_file_link(uri), uri)
        self.assertTrue(launcher._is_file_link(r"C:\Program Files\x.exe"))
        self.assertTrue(launcher._is_file_link(r"\\server\share\x.exe"))

    def test_handheld_has_none_of_this(self):
        self.assertFalse(any(custom.is_user_shelf(s.id) for s in systems.for_build("lite")))


class FitTests(unittest.TestCase):
    """The icon always fits INSIDE the label with padding: never cropped, any shape (owner, 2026-11-22)."""

    def setUp(self):
        pygame.init()

    def check(self, iw, ih):
        icon = pygame.Surface((iw, ih), pygame.SRCALPHA)
        icon.fill((255, 0, 0, 255))
        w, h = 408, 600
        out = custom.fit_inside(icon, (w, h))
        self.assertEqual(out.get_size(), (w, h))
        pad = round(min(w, h) * custom.PAD)
        red = pygame.mask.from_threshold(out, (255, 0, 0, 255), (8, 8, 8, 255)).get_bounding_rects()
        self.assertEqual(len(red), 1, (iw, ih))
        r = red[0]
        self.assertTrue(pygame.Rect(pad, pad, w - 2 * pad, h - 2 * pad).contains(r), (iw, ih, r))   # inside padding
        self.assertTrue(r.w >= w - 2 * pad - 2 or r.h >= h - 2 * pad - 2, (iw, ih, r))           # as big as fits
        self.assertLessEqual(abs(r.centerx - w // 2), 1)
        self.assertLessEqual(abs(r.centery - h // 2), 1)
        self.assertAlmostEqual(r.w / r.h, iw / ih, delta=max(0.06, 2 * iw / ih / min(r.w, r.h)))   # shape kept
        self.assertEqual(out.get_at((2, 2))[:3], custom.LABEL_BG)

    def test_square(self):
        self.check(256, 256)

    def test_wide(self):          # Explorer-like, and much wider
        self.check(256, 200)
        self.check(400, 40)

    def test_tall(self):
        self.check(40, 400)

    def test_odd_and_tiny(self):
        self.check(37, 53)
        self.check(3, 3)

    def test_label_shape_matches_the_deck_label(self):
        from cartshelf.art import label_size
        w, h = label_size("port")
        self.assertAlmostEqual(custom.label_shape(), w / h, delta=0.01)


class ShortcutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def lnk(self, target: Path, icon: Path | None) -> Path:
        """A minimal Windows shortcut (MS-SHLLINK): LinkInfo with a local base path, optional IconLocation."""
        flags = 0x02 | 0x80 | (0x40 if icon else 0)
        header = struct.pack("<I16sI", 0x4C, bytes(16), flags) + bytes(76 - 24)
        base = str(target).encode("mbcs" if os.name == "nt" else "latin-1") + b"\0"
        info = struct.pack("<IIIIIII", 0x1C + len(base), 0x1C, 1, 0, 0x1C, 0, 0) + base
        strings = b""
        if icon:
            s = str(icon)
            strings = struct.pack("<H", len(s)) + s.encode("utf-16-le")
        p = self.base / "x.lnk"
        p.write_bytes(header + info + strings)
        return p

    def test_target_path_is_read(self):
        exe = self.base / "App" / "app.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"MZ")
        self.assertEqual(custom.lnk_icon_source(self.lnk(exe, None)), exe)

    def test_icon_location_wins(self):
        exe, ico = self.base / "app.exe", self.base / "app.ico"
        exe.write_bytes(b"MZ")
        ico.write_bytes(b"\0")
        self.assertEqual(custom.lnk_icon_source(self.lnk(exe, ico)), ico)

    def test_garbage_is_none(self):
        p = self.base / "bad.lnk"
        p.write_bytes(b"not a shortcut")
        self.assertIsNone(custom.lnk_icon_source(p))

    def test_url_icon(self):
        ico = self.base / "site.ico"
        ico.write_bytes(b"\0")
        url = self.base / "site.url"
        url.write_text(f"[InternetShortcut]\nURL=https://example.org\nIconFile={ico}\n", encoding="utf-8")
        self.assertEqual(custom.url_icon_source(url), ico)


if __name__ == "__main__":
    unittest.main()
