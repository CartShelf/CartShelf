"""app_icon (owner, 2026-11-23: a walnut icon instead of the snake): drawing, the .ico, the Windows entry point."""
import io
import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import app_icon  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))


def pixels(s):
    return pygame.image.tostring(s, "RGBA")


class DrawTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.display.init()
        pygame.display.set_mode((1, 1))

    def test_every_size_both_icons(self):
        for n in app_icon.SIZES:
            own, helper = app_icon.draw(n), app_icon.draw(n, helper=True)
            for s in (own, helper):
                self.assertEqual(s.get_size(), (n, n))
                self.assertLess(s.get_at((0, 0))[3], 200, n)                 # rounded corner
                self.assertGreaterEqual(s.get_at((n // 2, n // 10))[3], 250, n)   # solid (shrinking rounds 1-2 off)
            a, b = pixels(own), pixels(helper)
            changed = sum(a[i:i + 4] != b[i:i + 4] for i in range(0, len(a), 4))
            self.assertGreater(changed, n * n * 0.08, f"{n}: the helper must look different")

    def test_small_sizes_are_crisp(self):
        s = app_icon.draw(16)
        for x, colour in ((3, 0), (6, 1), (9, 2), (12, 3)):                  # four plain coloured cases, no blur
            self.assertEqual(tuple(s.get_at((x, 10)))[:3], app_icon.CASES[colour])
        h = app_icon.draw(16, helper=True)
        for n, x, y in ((16, 6, 5), (20, 7, 6), (24, 7, 8), (32, 10, 11)):    # owner's T2: the second case is green
            self.assertEqual(tuple(app_icon.draw(n, helper=True).get_at((x, y)))[:3], app_icon.CASES[2], n)
        self.assertEqual(tuple(h.get_at((8, 11)))[:3], app_icon.GOLD)
        self.assertEqual(tuple(h.get_at((11, 10)))[:3], app_icon.INK)        # the arrow's stem

    def test_the_ui_scale_does_not_change_it(self):
        from cartshelf import scale
        before = [pixels(app_icon.draw(n)) for n in (16, 32)]
        with mock.patch.object(scale, "S", 1.5):
            self.assertEqual([pixels(app_icon.draw(n)) for n in (16, 32)], before)
            self.assertEqual(app_icon.draw(64, True).get_size(), (64, 64))


class IcoTests(unittest.TestCase):
    def test_sizes_and_pictures(self):
        for helper in (False, True):
            data = app_icon.ico(helper)
            self.assertEqual(struct.unpack_from("<HHH", data, 0), (0, 1, len(app_icon.SIZES)))
            end = 6 + 16 * len(app_icon.SIZES)
            for i, n in enumerate(app_icon.SIZES):
                w, h, _, _, planes, bpp, size, at = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
                self.assertEqual((w or 256, h or 256, planes, bpp, at), (n, n, 1, 32, end))
                pic, end = data[at:at + size], at + size
                if n == 256:
                    s = pygame.image.load(io.BytesIO(pic), "icon.png")
                    self.assertEqual(pixels(s), pixels(app_icon.draw(n, helper)))
                else:
                    self.assertEqual(struct.unpack_from("<Iii", pic, 0), (40, n, n * 2))
                    self.assertEqual(pic[40:40 + n * n * 4], pygame.image.tostring(app_icon.draw(n, helper), "BGRA", True))
            self.assertEqual(end, len(data))

    def test_build_tools_write_it(self):
        import tempfile
        import make_windows_demo as demo
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp, "a.ico")
            demo.icon(p)
            own = p.read_bytes()
            demo.icon(p, helper=True)
            self.assertNotEqual(own, p.read_bytes())
            self.assertEqual(own, app_icon.ico())


class WindowTests(unittest.TestCase):
    def test_icon_before_every_window_and_never_fails(self):
        calls = []
        with mock.patch.object(pygame.display, "set_mode",
                               side_effect=lambda *a, **k: calls.append(("mode", a, k)) or "w"), \
                mock.patch.object(pygame.display, "set_icon", side_effect=lambda s: calls.append(("icon", s.get_size()))):
            app_icon.use_window_icon()
            self.assertEqual(calls, [])                              # nothing opened yet
            self.assertEqual(pygame.display.set_mode((5, 5), flags=0), "w")
            pygame.display.set_mode((6, 6))                          # again: display.quit() forgets the icon
            self.assertEqual(calls, [("icon", (32, 32)), ("mode", ((5, 5),), {"flags": 0}),
                                     ("icon", (32, 32)), ("mode", ((6, 6),), {})])
        with mock.patch.object(pygame.display, "set_mode", return_value="w"), \
                mock.patch.object(pygame.display, "set_icon", side_effect=pygame.error("no")):
            app_icon.use_window_icon()
            self.assertEqual(pygame.display.set_mode((5, 5)), "w")

    def test_sizes_for_every_scaling(self):
        for n, want in ((16, 16), (20, 20), (24, 24), (28, 32), (32, 32), (40, 40), (56, 64), (96, 128), (300, 256)):
            self.assertEqual(app_icon.best_size(n), want)
        with mock.patch.object(sys, "platform", "linux"):
            self.assertFalse(app_icon._sized_icons({}))
        with mock.patch.object(pygame.display, "get_driver", return_value="dummy"):
            self.assertFalse(app_icon._sized_icons({}))              # headless: no window to ask

    def test_app_id_only_from_python_on_windows(self):
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertFalse(app_icon.use_app_id())
        with mock.patch.object(sys, "platform", "linux"):
            self.assertFalse(app_icon.use_app_id())

    @unittest.skipUnless(sys.platform == "win32", "Windows window icon")
    def test_windows_shows_ours_not_the_snake(self):
        """A hidden real window: what Windows reports as its icon is our drawing."""
        code = """
import ctypes, os, sys
os.environ["SDL_WINDOWS_DPI_AWARENESS"] = "permonitorv2"
sys.path.insert(0, sys.argv[1])
import pygame
from ctypes import wintypes as w
from cartshelf import app_icon
app_icon.use_window_icon()
pygame.display.init(); pygame.display.set_mode((64, 64), pygame.HIDDEN)
hwnd = pygame.display.get_wm_info()["window"]; u, g, p = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.c_void_p
u.SendMessageW.restype = g.CreateCompatibleDC.restype = g.CreateDIBSection.restype = p
u.SendMessageW.argtypes = [p, w.UINT, p, p]
import struct
good, dpi = [], u.GetDpiForWindow(p(hwnd))
for kind, metric in ((0, 49), (1, 11)):
    n = u.GetSystemMetricsForDpi(metric, dpi); drawn = app_icon.best_size(n)
    icon = u.SendMessageW(hwnd, 0x7F, kind, 0)
    dc, bits = g.CreateCompatibleDC(None), p()
    head = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, n, -n, 1, 32, 0, 0, 0, 0, 0, 0))
    bmp = g.CreateDIBSection(p(dc), head, 0, ctypes.byref(bits), None, 0)
    g.SelectObject(p(dc), p(bmp)); u.DrawIconEx(p(dc), 0, 0, p(icon), n, n, 0, None, 3)
    raw = ctypes.string_at(bits, n * n * 4); want = pygame.image.tostring(app_icon.draw(drawn), "BGRA")
    # exact when Windows asks for a size we draw; a shrunk one only has to be there
    solid = [i for i in range(0, len(want), 4) if want[i + 3] == 255] if drawn == n else []
    same = sum(max(abs(raw[i + k] - want[i + k]) for k in range(3)) <= 3 for i in solid)
    print("kind", kind, "size", n, "drawn", drawn, "same", same, "of", len(solid))
    good.append(bool(icon) and (same > 0.97 * len(solid) if solid else any(raw)))
sys.exit(0 if all(good) else 1)
"""
        env = {k: v for k, v in os.environ.items() if k != "SDL_VIDEODRIVER"}
        env["SDL_AUDIODRIVER"] = "dummy"
        r = subprocess.run([sys.executable, "-c", code, str(ROOT)], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_only_the_windows_entry_point_uses_it(self):
        text = (ROOT / "tools" / "pc_main.py").read_text(encoding="utf-8")
        self.assertLess(text.index("app_icon.use_window_icon()"), text.index("main.main()"))
        self.assertIn("app_icon.use_app_id()", text)
        for f in [ROOT / "main.py", *(ROOT / "cartshelf").rglob("*.py")]:
            if f.name != "app_icon.py":
                self.assertNotIn("app_icon", f.read_text(encoding="utf-8"), f.name)
        import make_port
        self.assertTrue(make_port.skipped(Path("cartshelf/app_icon.py")))   # not in the handheld's package


if __name__ == "__main__":
    unittest.main()
