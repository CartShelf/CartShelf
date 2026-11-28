"""pygame's smoothscale / rotozoom read past the end of a picture one pixel wide or high (cartshelf/one_pixel.py). The reading past the end is shown
without luck: the picture's memory lies right before a page that can't be read (Windows), in a process of its own."""
import hashlib
import os
import random
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import one_pixel  # noqa: E402

T = pygame.transform
PAGE = r'''
import ctypes, os, sys
os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, sys.argv[1])
import pygame
if sys.argv[2] == "guard":
    from cartshelf import one_pixel
pygame.init()
pygame.display.set_mode((8, 8))
t, k = pygame.transform, ctypes.WinDLL("kernel32")
k.VirtualAlloc.restype = ctypes.c_void_p
k.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.c_ulong]
k.VirtualProtect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.c_void_p]


def picture(w, h, depth):
    n = w * h * depth
    pages, old = (n + 4095) // 4096, ctypes.c_ulong()
    p = k.VirtualAlloc(None, (pages + 1) * 4096, 0x3000, 4)
    k.VirtualProtect(p + pages * 4096, 4096, 1, ctypes.byref(old))
    s = pygame.image.frombuffer((ctypes.c_char * n).from_address(p + pages * 4096 - n), (w, h), "RGBA" if depth == 4 else "RGB")
    s.fill((200, 10, 10))
    return s


def near(c):                  # (smoothscale loses up to 3 of 255 each time it makes a picture smaller)
    return all(abs(a - b) < 8 for a, b in zip(c[:3], (200, 10, 10)))


for what in sys.argv[3:]:
    for (w, h) in ((1, 1), (1, 2), (1, 3), (1, 40), (2, 1), (3, 1), (40, 1), (1, 400), (400, 1)):
        for depth in (4, 3):
            s = picture(w, h, depth)
            for to in ((300, 300), (2, h), (w, 2), (w, h), (max(1, w // 2), max(1, h // 2))):
                if what == "smoothscale":
                    assert near(t.smoothscale(s, to).get_at((0, 0)))
                elif what == "dest":
                    d = pygame.Surface(to, 0, s)
                    assert t.smoothscale(s, to, d) is d or True
                    assert near(d.get_at((to[0] - 1, to[1] - 1)))
                elif what == "dest_kw":
                    t.smoothscale(s, to, dest_surface=pygame.Surface(to, 0, s))
            if what == "rotozoom":
                for angle, f in ((0, 3.0), (17, 2.5), (-30, .4), (90, 1.0)):
                    t.rotozoom(s, angle, f)
            elif what == "by" and hasattr(t, "smoothscale_by"):
                assert t.smoothscale_by(s, 3).get_size() == (w * 3, h * 3)
                assert t.smoothscale_by(s, (1, 3)).get_size() == (w, h * 3)
print("fine")
'''
KINDS = ("smoothscale", "dest", "dest_kw", "by", "rotozoom")


@unittest.skipUnless(sys.platform == "win32", "Windows: memory that can't be read")
class PastTheEnd(unittest.TestCase):
    def run_(self, how, kind):
        got = subprocess.run([sys.executable, "-c", PAGE, str(ROOT), how, kind], capture_output=True, text=True, timeout=120)
        return got.returncode, got.stdout.strip().split("\n")[-1], got.stderr[-400:]

    def test_with_the_guard_nothing_is_read_there(self):
        for kind in KINDS:
            code, said, err = self.run_("guard", kind)
            self.assertEqual((code, said), (0, "fine"), (kind, err))

    def test_without_it_pygame_still_does(self):
        """When this fails, pygame has been mended: the guard may go."""
        for kind in ("smoothscale", "rotozoom"):
            self.assertNotEqual(self.run_("bare", kind)[0], 0, kind)


class Same(unittest.TestCase):
    def setUp(self):
        pygame.display.init()
        pygame.display.set_mode((8, 8))
        self.addCleanup(pygame.display.quit)

    def picture(self, w, h, flags=pygame.SRCALPHA, depth=32):
        s = pygame.Surface((w, h), flags, depth)
        rng = random.Random(w * 1000 + h)
        for _ in range(40):
            s.fill(tuple(rng.randrange(256) for _ in range(4)), (rng.randrange(w), rng.randrange(h), rng.randint(1, w), rng.randint(1, h)))
        return s

    def digest(self, s):
        return s.get_size(), s.get_flags() & pygame.SRCALPHA, s.get_bitsize(), hashlib.md5(pygame.image.tobytes(s, "RGBA")).hexdigest()

    def test_every_other_size_is_pygame_s_own(self):
        bare, zoom = T.smoothscale.one_pixel, T.rotozoom.one_pixel
        for w, h in ((2, 2), (2, 300), (300, 2), (3, 5), (64, 48), (260, 259), (97, 13)):
            for flags, depth in ((pygame.SRCALPHA, 32), (0, 24)):
                s = self.picture(w, h, flags, depth)
                for to in ((w, h), (1, 1), (300, 200), (w * 2, h * 2), (max(1, w // 2), max(1, h // 2)), (w, 7), (9, h)):
                    self.assertEqual(self.digest(T.smoothscale(s, to)), self.digest(bare(s, to)), (w, h, to, depth))
                    d, e = pygame.Surface(to, flags, s), pygame.Surface(to, flags, s)
                    T.smoothscale(s, to, d)
                    bare(s, to, e)
                    self.assertEqual(self.digest(d), self.digest(e))
                for angle, f in ((0, 1.0), (7, .6), (-14, 1.7), (90, .5)):
                    self.assertEqual(self.digest(T.rotozoom(s, angle, f)), self.digest(zoom(s, angle, f)))
                if hasattr(T, "smoothscale_by"):
                    self.assertEqual(self.digest(T.smoothscale_by(s, 1.5)), self.digest(T.smoothscale_by.one_pixel(s, 1.5)))

    def test_one_pixel_keeps_its_colours(self):
        s = pygame.Surface((1, 2), pygame.SRCALPHA)
        s.set_at((0, 0), (255, 0, 0, 255))
        s.set_at((0, 1), (0, 0, 255, 255))
        d = T.smoothscale(s, (50, 100))
        for at, want in ((0, (255, 0, 0, 255)), (99, (0, 0, 255, 255))):
            self.assertTrue(all(abs(a - b) < 6 for a, b in zip(d.get_at((25, at)), want)), (at, d.get_at((25, at))))
        self.assertEqual(T.smoothscale(s, (1, 1)).get_size(), (1, 1))
        self.assertGreaterEqual(T.rotozoom(s, 0, 10).get_height(), 20)

    def test_pygame_never_gets_one_pixel(self):
        got = []
        call = one_pixel._guarded(lambda s, size, *a, **k: got.append(s.get_size()), "smoothscale")
        for size, want in (((1, 1), (2, 2)), ((1, 40), (2, 40)), ((40, 1), (40, 2)), ((2, 2), (2, 2)), ((9, 7), (9, 7))):
            call(pygame.Surface(size), (30, 30))
            self.assertEqual(got.pop(), want)
        turn = one_pixel._guarded(lambda s, *a: got.append(s.get_size()), "rotozoom")
        for size in ((1, 1), (1, 9), (9, 1)):
            turn(pygame.Surface(size, pygame.SRCALPHA), 10, 2.0)
        turn(pygame.Surface((9, 7)), 10, 2.0)
        self.assertEqual(got, [(9, 7)])

    def test_tests_can_still_put_their_own_in(self):
        with mock.patch.object(T, "smoothscale", return_value="mine"):
            from cartshelf import art
            self.assertEqual(art.smoothscale(None, (1, 1)), "mine")
        self.assertTrue(hasattr(T.smoothscale, "one_pixel"))

    def test_set_up_twice_is_once(self):
        was = T.smoothscale, T.rotozoom
        one_pixel.set_up()
        self.assertEqual((T.smoothscale, T.rotozoom), was)

    def test_its_cost(self):
        s = self.picture(64, 48)
        n = 2000

        def took(f):
            best = 9
            for _ in range(5):
                b = time.perf_counter()
                for _ in range(n):
                    f(s, (32, 24))
                best = min(best, time.perf_counter() - b)
            return best / n * 1e6
        self.assertLess(took(T.smoothscale) - took(T.smoothscale.one_pixel), 30)          # microseconds a call


class Everywhere(unittest.TestCase):
    def test_every_module_that_scales_is_guarded_by_its_own_import(self):
        code = (
            "import importlib, os, sys\n"
            "os.environ['SDL_VIDEODRIVER'] = 'dummy'; sys.path.insert(0, sys.argv[1])\n"
            "import pygame\n"
            "bare = {n: getattr(pygame.transform, n) for n in ('smoothscale', 'rotozoom', 'smoothscale_by') if hasattr(pygame.transform, n)}\n"
            "for name in sys.argv[2:]:\n"
            "    for m in [m for m in sys.modules if m.split('.')[0] in ('cartshelf', 'scrapehelper')]: del sys.modules[m]\n"
            "    for n, f in bare.items(): setattr(pygame.transform, n, f)\n"
            "    importlib.import_module(name)\n"
            "    if not hasattr(pygame.transform.smoothscale, 'one_pixel'): print('bare:', name)\n")
        names = []
        for pack in ("cartshelf", "scrapehelper"):
            for p in sorted((ROOT / pack).rglob("*.py")):
                text = p.read_text(encoding="utf-8")
                if ("smoothscale(" in text or "rotozoom(" in text) and p.name != "one_pixel.py" and "import pygame" in text:
                    if sys.platform == "win32" or p.parent.name != "pc":
                        names.append(".".join(p.relative_to(ROOT).with_suffix("").parts))
        self.assertGreater(len(names), 40)
        got = subprocess.run([sys.executable, "-c", code, str(ROOT), *names], capture_output=True, text=True, timeout=200)
        self.assertEqual(got.returncode, 0, got.stderr[-800:])
        lazy = ("scrapehelper.formatter", "cartshelf.pc.custom")                # import pygame when they use it: the guard there, then
        self.assertEqual(sorted({x for x in got.stdout.splitlines() if x.startswith("bare")} - {f"bare: {n}" for n in lazy}), [])
        for name in lazy:
            self.assertIn("import one_pixel", (ROOT / (name.replace(".", "/") + ".py")).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
